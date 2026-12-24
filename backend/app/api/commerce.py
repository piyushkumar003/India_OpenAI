import asyncio
import json
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from app.auth.security import get_current_user
from app.core.database import SessionLocal, get_db
from app.guardrails.guardrail_service import GuardrailError
from app.models import Order, User
from app.services import cart_service, catalog_service, order_service
from app.simulator.order_simulator import simulate_order_lifecycle

router = APIRouter(prefix="/api", tags=["commerce"])


def _handle_guardrail_error(e: GuardrailError):
    status_code = 404 if e.code == "NOT_FOUND" else 403 if e.code == "UNAUTHORIZED" else 400
    raise HTTPException(
        status_code=status_code,
        detail={"code": e.code, "message": e.message, "details": e.details},
    )


class AddCartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, gt=0)
    replace_cart: bool = False
    explicit_budget_rupees: Optional[int] = Field(default=None, gt=0)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., gt=0)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False


@router.get("/restaurants")
def search_restaurants(
    query: Optional[str] = None,
    cuisine: Optional[str] = None,
    city: Optional[str] = None,
    diet: Optional[str] = None,
    allergens: Optional[List[str]] = Query(default=None),
    max_price: Optional[int] = None,
    min_rating: Optional[float] = None,
    spice_level: Optional[int] = None,
    max_eta_minutes: Optional[int] = None,
    limit: int = Query(default=15, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    results = catalog_service.search_restaurants_and_dishes(
        db=db,
        user=current_user,
        query=query,
        cuisine=cuisine,
        city=city,
        diet=diet,
        allergens_to_exclude=allergens,
        max_price=max_price,
        min_rating=min_rating,
        spice_level=spice_level,
        max_eta_minutes=max_eta_minutes,
        limit=limit,
    )
    return {"results": results, "count": len(results)}


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    diet: Optional[str] = None,
    max_price: Optional[int] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return catalog_service.get_restaurant_menu(db, current_user, restaurant_id, diet, max_price)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.get("/cart")
def get_cart(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.view_cart(db, current_user)


@router.post("/cart/items")
def add_cart_item(
    req: AddCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cart_service.add_to_cart(
            db,
            current_user,
            dish_id=req.dish_id,
            quantity=req.quantity,
            replace_cart=req.replace_cart,
            explicit_budget_rupees=req.explicit_budget_rupees,
        )
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.patch("/cart/items/{dish_id}")
def update_cart_item(
    dish_id: str,
    req: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cart_service.update_cart_item(db, current_user, dish_id, req.quantity)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.delete("/cart/items/{dish_id}")
def remove_cart_item(
    dish_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return cart_service.remove_from_cart(db, current_user, dish_id)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.delete("/cart")
def clear_cart(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return cart_service.clear_cart(db, current_user)


@router.post("/orders/preview")
def preview_order(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        return order_service.preview_order(db, current_user)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.post("/orders")
async def place_order(
    req: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        order = order_service.place_order(
            db, current_user, req.confirmation_id, req.high_value_confirmed
        )
        asyncio.create_task(simulate_order_lifecycle(order["order_id"]))
        return order
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.get("/orders")
def list_orders(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return {"orders": order_service.get_order_history(db, current_user)}


@router.get("/orders/{order_id}")
def get_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return order_service.track_order(db, current_user, order_id)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.post("/orders/{order_id}/cancel")
def cancel_order(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return order_service.cancel_order(db, current_user, order_id)
    except GuardrailError as e:
        _handle_guardrail_error(e)


@router.get("/orders/{order_id}/events")
async def order_events(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        order_service.track_order(db, current_user, order_id)
    except GuardrailError as e:
        _handle_guardrail_error(e)

    async def event_generator():
        last_status = None
        for _ in range(60):
            s_db = SessionLocal()
            try:
                order = s_db.query(Order).filter(Order.id == order_id).first()
                if not order:
                    break
                if order.status != last_status:
                    last_status = order.status
                    yield {
                        "event": "status",
                        "data": json.dumps(order_service._format_order(order)),
                    }
                if order.status in ("DELIVERED", "CANCELLED"):
                    break
            finally:
                s_db.close()
            await asyncio.sleep(1.5)

    return EventSourceResponse(event_generator())
