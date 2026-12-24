from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.orm import Session

from app.guardrails.guardrail_service import GuardrailError, GuardrailService
from app.models import (
    Cart,
    Order,
    OrderConfirmation,
    OrderItem,
    OrderStatusHistory,
    Restaurant,
    User,
)
from app.services.cart_service import _build_cart_response, get_or_create_cart

CANCELLABLE_STAGES = {"PLACED", "ACCEPTED"}


def _validate_cart_for_checkout(db: Session, user: User, cart: Cart) -> dict:
    if not cart.items or not cart.restaurant_id:
        raise GuardrailError("EMPTY_CART", "Your cart is empty")

    rest = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first()
    if not rest or not rest.is_open:
        raise GuardrailError("RESTAURANT_CLOSED", "Restaurant is currently closed")

    profile = user.profile
    for ci in cart.items:
        dish = ci.dish
        if not dish.is_available:
            raise GuardrailError("DISH_UNAVAILABLE", f"{dish.name} is no longer available")
        if not GuardrailService.is_diet_compatible(profile.diet, dish.veg_type, dish.jain_friendly):
            raise GuardrailError("DIET_CONFLICT", f"{dish.name} conflicts with your {profile.diet} diet")
        has_conflict, conflicts = GuardrailService.has_allergen_conflict(profile.allergens, dish.allergens)
        if has_conflict:
            raise GuardrailError("ALLERGEN_CONFLICT", f"{dish.name} contains restricted allergens: {', '.join(conflicts)}")

    summary = _build_cart_response(db, user, cart)
    budget_paise = GuardrailService.strictest_budget_paise(
        profile.default_budget_paise, cart.active_budget_paise
    )
    if budget_paise is not None and summary["total_paise"] > budget_paise:
        raise GuardrailError(
            "BUDGET_EXCEEDED",
            f"Total ₹{summary['total_paise'] // 100} exceeds budget ₹{budget_paise // 100}",
        )
    return summary


def preview_order(db: Session, user: User) -> dict:
    cart = get_or_create_cart(db, user)
    summary = _validate_cart_for_checkout(db, user, cart)

    items_tuple = [(ci.dish_id, ci.quantity, ci.dish.price_paise) for ci in cart.items]
    cart_hash = GuardrailService.compute_cart_hash(
        cart.restaurant_id, items_tuple, user.profile.delivery_address
    )
    requires_hv = GuardrailService.requires_high_value_confirmation(summary["total_paise"])
    conf_id = GuardrailService.generate_confirmation_id()
    expires_at = GuardrailService.confirmation_expiry()

    conf = OrderConfirmation(
        id=conf_id,
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_hash=cart_hash,
        final_amount_paise=summary["total_paise"],
        stage="HIGH_VALUE" if requires_hv else "STANDARD",
        high_value_confirmed=False,
        consumed=False,
        expires_at=expires_at,
    )
    db.add(conf)
    db.commit()

    return {
        "confirmation_id": conf_id,
        "expires_at": expires_at.isoformat(),
        "requires_high_value_confirmation": requires_hv,
        "delivery_address": user.profile.delivery_address,
        "summary": summary,
    }


def place_order(
    db: Session,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
) -> dict:
    if not confirmation_id:
        raise GuardrailError("CONFIRMATION_REQUIRED", "A valid confirmation_id is required to place an order")

    conf = db.query(OrderConfirmation).filter(OrderConfirmation.id == confirmation_id).first()
    if not conf:
        raise GuardrailError("CONFIRMATION_INVALID", "Invalid confirmation_id")
    if conf.user_id != user.id:
        raise GuardrailError("UNAUTHORIZED", "Confirmation does not belong to the authenticated user")
    if conf.consumed:
        raise GuardrailError("CONFIRMATION_REUSED", "This confirmation_id has already been used")

    now = datetime.now(timezone.utc)
    exp = conf.expires_at
    if exp.tzinfo is None:
        exp = exp.replace(tzinfo=timezone.utc)
    if now > exp:
        raise GuardrailError("CONFIRMATION_EXPIRED", "Confirmation has expired; please preview order again")

    cart = get_or_create_cart(db, user)
    if cart.version != conf.cart_version:
        raise GuardrailError("CART_CHANGED", "Cart was modified after preview; please preview order again")

    summary = _validate_cart_for_checkout(db, user, cart)
    items_tuple = [(ci.dish_id, ci.quantity, ci.dish.price_paise) for ci in cart.items]
    current_hash = GuardrailService.compute_cart_hash(
        cart.restaurant_id, items_tuple, user.profile.delivery_address
    )
    if current_hash != conf.cart_hash or summary["total_paise"] != conf.final_amount_paise:
        raise GuardrailError("CART_CHANGED", "Cart contents or prices changed after preview; please preview again")

    if conf.stage == "HIGH_VALUE" and not (high_value_confirmed or conf.high_value_confirmed):
        raise GuardrailError(
            "HIGH_VALUE_CONFIRMATION_REQUIRED",
            f"Order total ₹{summary['total_paise'] // 100} exceeds ₹2,000 and requires explicit high-value confirmation.",
        )

    # Atomically consume confirmation and create order
    conf.consumed = True
    order = Order(
        user_id=user.id,
        restaurant_id=cart.restaurant_id,
        status="PLACED",
        subtotal_paise=summary["subtotal_paise"],
        delivery_fee_paise=summary["delivery_fee_paise"],
        taxes_paise=summary["taxes_paise"],
        total_paise=summary["total_paise"],
        delivery_address=user.profile.delivery_address,
        eta_minutes=summary["eta_minutes"],
        confirmation_id=conf.id,
    )
    db.add(order)
    db.flush()

    for ci in cart.items:
        dish = ci.dish
        db.add(
            OrderItem(
                order_id=order.id,
                dish_id=dish.id,
                dish_name_snapshot=dish.name,
                unit_price_paise_snapshot=dish.price_paise,
                quantity=ci.quantity,
                veg_type_snapshot=dish.veg_type,
                allergens_snapshot=dish.allergens,
            )
        )

    db.add(OrderStatusHistory(order_id=order.id, status="PLACED", note="Order placed (simulated)"))

    # Clear cart
    for ci in list(cart.items):
        db.delete(ci)
    cart.restaurant_id = None
    cart.active_budget_paise = None
    cart.version += 1

    db.commit()
    db.refresh(order)

    return _format_order(order)


def _format_order(order: Order) -> dict:
    return {
        "order_id": order.id,
        "restaurant_id": order.restaurant_id,
        "restaurant_name": order.restaurant.name if order.restaurant else None,
        "status": order.status,
        "subtotal_paise": order.subtotal_paise,
        "delivery_fee_paise": order.delivery_fee_paise,
        "taxes_paise": order.taxes_paise,
        "total_paise": order.total_paise,
        "total_rupees": order.total_paise // 100,
        "delivery_address": order.delivery_address,
        "eta_minutes": order.eta_minutes,
        "created_at": order.created_at.isoformat(),
        "items": [
            {
                "dish_id": oi.dish_id,
                "dish_name": oi.dish_name_snapshot,
                "quantity": oi.quantity,
                "unit_price_paise": oi.unit_price_paise_snapshot,
            }
            for oi in order.items
        ],
        "status_history": [
            {
                "status": sh.status,
                "note": sh.note,
                "created_at": sh.created_at.isoformat(),
            }
            for sh in order.status_history
        ],
    }


def track_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise GuardrailError("NOT_FOUND", f"Order {order_id} not found")
    if order.user_id != user.id:
        raise GuardrailError("UNAUTHORIZED", "You do not have permission to view this order")
    return _format_order(order)


def get_order_history(db: Session, user: User) -> list[dict]:
    orders = (
        db.query(Order)
        .filter(Order.user_id == user.id)
        .order_by(Order.created_at.desc())
        .all()
    )
    return [_format_order(o) for o in orders]


def cancel_order(db: Session, user: User, order_id: str) -> dict:
    order = db.query(Order).filter(Order.id == order_id).first()
    if not order:
        raise GuardrailError("NOT_FOUND", f"Order {order_id} not found")
    if order.user_id != user.id:
        raise GuardrailError("UNAUTHORIZED", "You do not have permission to cancel this order")
    if order.status not in CANCELLABLE_STAGES:
        raise GuardrailError(
            "CANCELLATION_NOT_ALLOWED",
            f"Order cannot be cancelled in stage {order.status}. Cancellation is only allowed in {', '.join(sorted(CANCELLABLE_STAGES))}.",
        )
    order.status = "CANCELLED"
    db.add(OrderStatusHistory(order_id=order.id, status="CANCELLED", note="Cancelled by user"))
    db.commit()
    db.refresh(order)
    return _format_order(order)
