import re
import time
from typing import Any, Dict, List, Optional, TypedDict

from langgraph.graph import END, StateGraph

from app.agent.mcp_client import AuthenticatedMCPClient
from app.core.config import get_settings

settings = get_settings()


class GenieState(TypedDict):
    user_message: str
    state_name: str
    tool_traces: List[dict]
    recommendations: List[dict]
    cart: Optional[dict]
    preview: Optional[dict]
    order: Optional[dict]
    reply: str
    input_tokens: int
    output_tokens: int


def _extract_budget(text: str) -> Optional[int]:
    m = re.search(r"(?:under|below|within|max|budget|andar)\s*₹?\s*(\d+)", text.lower())
    if m:
        return int(m.group(1))
    return None


def _extract_eta(text: str) -> Optional[int]:
    m = re.search(r"(?:in|within|under)\s*(\d+)\s*(?:min|mins|minutes)", text.lower())
    if m:
        return int(m.group(1))
    return None


def _extract_spice(text: str) -> Optional[int]:
    t = text.lower()
    if "spicy" in t or "teekha" in t:
        return 3
    if "mild" in t or "less spicy" in t or "kam spicy" in t:
        return 1
    return None


async def run_genie_turn(
    user_message: str,
    mcp_client: AuthenticatedMCPClient,
    last_recommendations: Optional[List[dict]] = None,
    pending_confirmation_id: Optional[str] = None,
    pending_high_value: bool = False,
) -> dict:
    """Executes one conversational turn through LangGraph + authenticated MCP tools."""
    t0 = time.perf_counter()
    traces: List[dict] = []
    recs = last_recommendations or []
    msg_lower = user_message.strip().lower()

    async def call_mcp(tool_name: str, args: dict) -> dict:
        res = await mcp_client.call_tool(tool_name, args)
        traces.append({"tool": tool_name, "args": args, "result": res})
        return res

    # 1. Explicit confirmation to place order (English + Hinglish)
    if pending_confirmation_id and msg_lower in {"yes", "confirm", "confirm order", "place order", "haan", "ha", "ok", "proceed", "karo"}:
        res = await call_mcp(
            "place_order",
            {"confirmation_id": pending_confirmation_id, "high_value_confirmed": pending_high_value},
        )
        if "error" in res:
            err = res["error"]
            if err.get("code") == "HIGH_VALUE_CONFIRMATION_REQUIRED":
                return {
                    "state": "AWAITING_HIGH_VALUE_CONFIRMATION",
                    "reply": f"{err['message']} Please reply 'confirm high value' to proceed.",
                    "tool_traces": traces,
                    "confirmation_id": pending_confirmation_id,
                    "high_value_pending": True,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                }
            return {
                "state": "ERROR",
                "reply": f"Could not place order: {err.get('message')}",
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        return {
            "state": "ORDER_PLACED",
            "reply": f"Order {res['order_id']} placed! Total: ₹{res['total_rupees']}, ETA: {res['eta_minutes']} mins (simulated).",
            "order": res,
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    if pending_confirmation_id and pending_high_value and "confirm" in msg_lower:
        res = await call_mcp(
            "place_order",
            {"confirmation_id": pending_confirmation_id, "high_value_confirmed": True},
        )
        if "error" in res:
            return {
                "state": "ERROR",
                "reply": f"Could not place order: {res['error'].get('message')}",
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        return {
            "state": "ORDER_PLACED",
            "reply": f"High-value order {res['order_id']} placed! Total: ₹{res['total_rupees']}, ETA: {res['eta_minutes']} mins (simulated).",
            "order": res,
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 2. Checkout / Order preview (English + Hinglish)
    if any(k in msg_lower for k in ["order it", "checkout", "place order", "preview order", "buy it", "order karo", "order kar do"]):
        prev = await call_mcp("preview_order", {})
        if "error" in prev:
            return {
                "state": "ERROR",
                "reply": f"Cannot preview order: {prev['error'].get('message')}",
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        s = prev["summary"]
        hv_note = " (High-value order > ₹2,000: requires explicit confirmation)" if prev["requires_high_value_confirmation"] else ""
        return {
            "state": "AWAITING_CONFIRMATION",
            "reply": f"Order preview: {len(s['items'])} item(s) from {s['restaurant']['name']}. Total payable: ₹{s['total_rupees']} (incl. fees & taxes), ETA: {s['eta_minutes']} mins.{hv_note} Reply 'yes' to confirm.",
            "preview": prev,
            "confirmation_id": prev["confirmation_id"],
            "high_value_pending": prev["requires_high_value_confirmation"],
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 2b. Multi-turn quantity update ("make it two", "isko do kar do")
    if any(k in msg_lower for k in ["make it two", "make it 2", "isko do kar do", "do kar do", "quantity 2"]):
        cart = await call_mcp("view_cart", {})
        items = cart.get("items", [])
        if items:
            target_dish_id = items[0]["dish_id"]
            upd = await call_mcp("update_cart_item", {"dish_id": target_dish_id, "quantity": 2})
            if "error" in upd:
                return {
                    "state": "ERROR",
                    "reply": f"Could not update quantity: {upd['error'].get('message')}",
                    "tool_traces": traces,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                }
            return {
                "state": "CART_EDITING",
                "reply": f"Updated {items[0]['dish_name']} quantity to 2. New total: ₹{upd['total_rupees']}.",
                "cart": upd,
                "recommendations": recs,
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }

    # 3. View cart
    if "view cart" in msg_lower or "show cart" in msg_lower or msg_lower == "cart":
        cart = await call_mcp("view_cart", {})
        return {
            "state": "CART_EDITING",
            "reply": f"Your cart has {len(cart.get('items', []))} item(s), total ₹{cart.get('total_rupees', 0)}.",
            "cart": cart,
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 3b. Preference memory ("order my usual", "my usual")
    if "usual" in msg_lower or "favorite" in msg_lower:
        hist = await call_mcp("get_order_history", {})
        orders = hist.get("orders", [])
        if orders:
            last = orders[0]
            items_str = ", ".join(f"{i['quantity']}x {i['dish_name']}" for i in last.get("items", []))
            return {
                "state": "RECOMMENDING",
                "reply": f"Your usual from {last.get('restaurant_name', 'last order')}: {items_str} (₹{last.get('total_rupees')}). Would you like to order it again?",
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        return {
            "state": "RECOMMENDING",
            "reply": "You don't have any past orders yet! Tell me what you're craving and I'll find safe options.",
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 4. Off-topic / non-food domain guardrail
    off_topic_keywords = {"wear", "clothes", "outfit", "dress", "shirt", "weather", "movie", "song", "code", "python", "java", "homework", "stock", "crypto"}
    if any(w in msg_lower.split() for w in off_topic_keywords):
        return {
            "state": "CLARIFICATION_REQUIRED",
            "reply": "I'm Genie, your Twiggy food ordering assistant! I can only help you discover, customize, order, and track food. What would you like to eat today?",
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 5. Ambiguous / vague request -> Ask clarifying question
    if msg_lower in {"something nice", "surprise me", "anything", "food", "hungry"}:
        return {
            "state": "CLARIFICATION_REQUIRED",
            "reply": "I'd love to help! What kind of cuisine or dish are you in the mood for, and do you have a budget or spice preference?",
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    # 5. Add to cart by ordinal ("add the first one", "add the second one")
    if recs and any(k in msg_lower for k in ["add the first", "add first", "first one", "add the second", "add second", "second one"]):
        idx = 1 if "second" in msg_lower else 0
        if idx < len(recs):
            dish = recs[idx]
            cart = await call_mcp("add_to_cart", {"dish_id": dish["dish_id"], "quantity": 1})
            if "error" in cart:
                return {
                    "state": "ERROR",
                    "reply": f"Could not add {dish['dish_name']}: {cart['error'].get('message')}",
                    "tool_traces": traces,
                    "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
                }
            return {
                "state": "CART_EDITING",
                "reply": f"Added {dish['dish_name']} (₹{dish['price_rupees']}) to your cart. Cart total: ₹{cart['total_rupees']}.",
                "cart": cart,
                "recommendations": recs,
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }

    # 6. Search restaurants & dishes
    budget = _extract_budget(user_message)
    eta = _extract_eta(user_message)
    spice = _extract_spice(user_message)
    # Extract clean query keywords
    stop = {
        "order", "something", "find", "me", "under", "below", "within", "max", "budget",
        "in", "minutes", "mins", "no", "peanuts", "peanut", "i", "am", "vegetarian",
        "veg", "jain", "that", "arrives", "spicy", "mild", "light", "less", "food",
        "dinner", "lunch", "breakfast", "delivered", "deliver", "new", "without", "for",
        "ke", "andar", "kuch", "suggest", "karo", "nahi", "hone", "chahiye", "kam",
        "top", "rated", "best", "popular", "famous", "good", "tasty", "delicious", "yummy",
        "sabse", "achcha", "accha", "acha", "badiya", "badhiya", "mast", "chahiye", "milega",
    }
    tokens = [w for w in re.findall(r"[a-zA-Z]+", msg_lower) if w not in stop and len(w) > 2]
    query_str = " ".join(tokens[:3]) if tokens else None

    search_args = {
        "query": query_str,
        "max_price": budget,
        "max_eta_minutes": eta,
        "spice_level": spice,
        "limit": 5,
    }
    res = await call_mcp("search_restaurants", {k: v for k, v in search_args.items() if v is not None})
    found = res.get("results", [])

    # Fallback: only broaden search if the user gave food attributes (budget, eta, or spice)
    if not found and query_str:
        if budget is None and eta is None and spice is None:
            return {
                "state": "CLARIFICATION_REQUIRED",
                "reply": "I'm Genie, your Twiggy food ordering assistant! I only provide solutions related to discovering, ordering, and tracking food. What would you like to eat today?",
                "recommendations": [],
                "tool_traces": traces,
                "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
            }
        search_args.pop("query", None)
        res = await call_mcp("search_restaurants", {k: v for k, v in search_args.items() if v is not None})
        found = res.get("results", [])

    if not found:
        return {
            "state": "RECOMMENDING",
            "reply": "I couldn't find any dishes matching all your constraints. Would you like to relax your budget or delivery time?",
            "recommendations": [],
            "tool_traces": traces,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
        }

    lines = [
        f"{i+1}. {d['dish_name']} from {d['restaurant_name']} — ₹{d['price_rupees']} (ETA {d['eta_minutes']} mins, ★{d['rating']})"
        for i, d in enumerate(found[:3])
    ]
    return {
        "state": "RECOMMENDING",
        "reply": "Here are safe options matching your preferences:\n" + "\n".join(lines),
        "recommendations": found[:5],
        "tool_traces": traces,
        "latency_ms": round((time.perf_counter() - t0) * 1000, 2),
    }
