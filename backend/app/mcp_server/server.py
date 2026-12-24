import contextvars
import json
from typing import List, Optional

from mcp.server.fastmcp import FastMCP
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.auth.security import get_user_from_token
from app.core.database import SessionLocal
from app.guardrails.guardrail_service import GuardrailError
from app.services import cart_service, catalog_service, order_service

_current_user_id: contextvars.ContextVar[Optional[str]] = contextvars.ContextVar("mcp_user_id", default=None)

mcp = FastMCP("Twiggy Genie MCP", stateless_http=True)


def _with_user(fn):
    def wrapper(*args, **kwargs):
        user_id = _current_user_id.get()
        if not user_id:
            return {"error": {"code": "UNAUTHORIZED", "message": "Authentication required"}}
        db = SessionLocal()
        try:
            from app.models import User
            user = db.query(User).filter(User.id == user_id).first()
            if not user:
                return {"error": {"code": "UNAUTHORIZED", "message": "User not found"}}
            return fn(db, user, *args, **kwargs)
        except GuardrailError as e:
            return {"error": {"code": e.code, "message": e.message, "details": e.details}}
        finally:
            db.close()
    return wrapper


@mcp.tool()
def search_restaurants(
    query: Optional[str] = None,
    cuisine: Optional[str] = None,
    city: Optional[str] = None,
    diet: Optional[str] = None,
    allergens_to_exclude: Optional[List[str]] = None,
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    spice_level: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    limit: int = 10,
) -> dict:
    """Search open restaurants and eligible dishes matching user restrictions and query."""
    def _run(db, user):
        results = catalog_service.search_restaurants_and_dishes(
            db=db,
            user=user,
            query=query,
            cuisine=cuisine,
            city=city,
            diet=diet,
            allergens_to_exclude=allergens_to_exclude,
            max_price=max_price,
            min_rating=min_rating,
            spice_level=spice_level,
            max_eta_minutes=max_eta_minutes,
            limit=limit,
        )
        return {"results": results, "count": len(results)}
    return _with_user(_run)()


@mcp.tool()
def get_menu(
    restaurant_id: str,
    diet: Optional[str] = None,
    max_price: Optional[int] = None,
) -> dict:
    """Get structured, safety-filtered menu for a restaurant."""
    return _with_user(lambda db, user: catalog_service.get_restaurant_menu(db, user, restaurant_id, diet, max_price))()


@mcp.tool()
def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    explicit_budget_rupees: Optional[int] = None,
) -> dict:
    """Add a dish to the user's cart after validating diet, allergens, restaurant status, and budget."""
    return _with_user(
        lambda db, user: cart_service.add_to_cart(db, user, dish_id, quantity, replace_cart, explicit_budget_rupees)
    )()


@mcp.tool()
def view_cart() -> dict:
    """View the current cart with item prices, fees, final payable amount, ETA, and warnings."""
    return _with_user(lambda db, user: cart_service.view_cart(db, user))()


@mcp.tool()
def update_cart_item(dish_id: str, quantity: int) -> dict:
    """Update the quantity of a dish in the cart and revalidate budget."""
    return _with_user(lambda db, user: cart_service.update_cart_item(db, user, dish_id, quantity))()


@mcp.tool()
def remove_from_cart(dish_id: str) -> dict:
    """Remove a dish from the cart."""
    return _with_user(lambda db, user: cart_service.remove_from_cart(db, user, dish_id))()


@mcp.tool()
def clear_cart() -> dict:
    """Clear all items from the user's cart."""
    return _with_user(lambda db, user: cart_service.clear_cart(db, user))()


@mcp.tool()
def preview_order() -> dict:
    """Revalidate cart and generate a time-limited confirmation_id for checkout."""
    return _with_user(lambda db, user: order_service.preview_order(db, user))()


@mcp.tool()
def place_order(confirmation_id: str, high_value_confirmed: bool = False) -> dict:
    """Place an order using a valid, unexpired confirmation_id."""
    return _with_user(
        lambda db, user: order_service.place_order(db, user, confirmation_id, high_value_confirmed)
    )()


@mcp.tool()
def track_order(order_id: str) -> dict:
    """Track current status and history of an order belonging to the authenticated user."""
    return _with_user(lambda db, user: order_service.track_order(db, user, order_id))()


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel an order if it is still in an eligible stage (PLACED or ACCEPTED)."""
    return _with_user(lambda db, user: order_service.cancel_order(db, user, order_id))()


@mcp.tool()
def get_order_history() -> dict:
    """Get past orders for the authenticated user."""
    return _with_user(lambda db, user: {"orders": order_service.get_order_history(db, user)})()


@mcp.tool()
def get_user_preferences() -> dict:
    """Get the authenticated user's dietary, allergen, city, and budget preferences."""
    def _run(db, user):
        p = user.profile
        return {
            "city": p.city,
            "delivery_address": p.delivery_address,
            "diet": p.diet,
            "allergens": p.allergens or [],
            "default_budget_rupees": p.default_budget_paise // 100 if p.default_budget_paise else None,
            "cuisine_preferences": p.cuisine_preferences or [],
            "spice_preference": p.spice_preference,
        }
    return _with_user(_run)()


class MCPAuthMiddleware:
    """ASGI middleware enforcing Bearer token authentication on /mcp."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        auth_val = headers.get(b"authorization", b"").decode("utf-8")
        if not auth_val.startswith("Bearer "):
            resp = JSONResponse({"error": "Missing Bearer token"}, status_code=401)
            await resp(scope, receive, send)
            return

        token = auth_val[len("Bearer "):].strip()
        db = SessionLocal()
        try:
            user = get_user_from_token(token, db)
            if not user:
                resp = JSONResponse({"error": "Invalid or expired Bearer token"}, status_code=401)
                await resp(scope, receive, send)
                return
            user_id = user.id
        finally:
            db.close()

        ctx_token = _current_user_id.set(user_id)
        try:
            await self.app(scope, receive, send)
        finally:
            _current_user_id.reset(ctx_token)


def get_mcp_asgi_app() -> ASGIApp:
    async def mcp_http_app(scope: Scope, receive: Receive, send: Send):
        if scope["type"] != "http":
            return
        method = scope.get("method", "GET")
        if method == "GET":
            resp = JSONResponse({"status": "ok", "protocol": "mcp-streamable-http", "server": "Twiggy Genie MCP"})
            await resp(scope, receive, send)
            return
        if method != "POST":
            resp = JSONResponse({"error": "Method not allowed"}, status_code=405)
            await resp(scope, receive, send)
            return

        body_bytes = b""
        while True:
            message = await receive()
            body_bytes += message.get("body", b"")
            if not message.get("more_body", False):
                break

        try:
            req = json.loads(body_bytes.decode("utf-8"))
        except Exception:
            resp = JSONResponse({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
            await resp(scope, receive, send)
            return

        req_id = req.get("id")
        rpc_method = req.get("method")
        params = req.get("params") or {}

        if rpc_method == "initialize":
            result = {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "Twiggy Genie MCP", "version": "1.0.0"},
            }
            resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})
            await resp(scope, receive, send)
            return

        if rpc_method == "notifications/initialized":
            resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {}})
            await resp(scope, receive, send)
            return

        if rpc_method == "tools/list":
            tools = await mcp.list_tools()
            tools_out = [
                {
                    "name": t.name,
                    "description": t.description or "",
                    "inputSchema": t.inputSchema,
                }
                for t in tools
            ]
            resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools_out}})
            await resp(scope, receive, send)
            return

        if rpc_method == "tools/call":
            tool_name = params.get("name")
            arguments = params.get("arguments") or {}
            try:
                content = await mcp.call_tool(tool_name, arguments)
                content_out = [{"type": "text", "text": c.text if hasattr(c, "text") else str(c)} for c in content]
                resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"content": content_out, "isError": False}})
            except Exception as e:
                resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": {"content": [{"type": "text", "text": str(e)}], "isError": True}})
            await resp(scope, receive, send)
            return

        resp = JSONResponse({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {rpc_method}"}})
        await resp(scope, receive, send)

    return MCPAuthMiddleware(mcp_http_app)
