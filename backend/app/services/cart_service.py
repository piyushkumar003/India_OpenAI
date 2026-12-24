from typing import Optional

from sqlalchemy.orm import Session

from app.guardrails.guardrail_service import GuardrailError, GuardrailService
from app.models import Cart, CartItem, Dish, Restaurant, User
from app.services.eta_service import estimate_eta_minutes


def get_or_create_cart(db: Session, user: User) -> Cart:
    cart = db.query(Cart).filter(Cart.user_id == user.id).first()
    if not cart:
        cart = Cart(user_id=user.id, version=1)
        db.add(cart)
        db.flush()
    return cart


def _build_cart_response(db: Session, user: User, cart: Cart) -> dict:
    profile = user.profile
    items_out = []
    subtotal_paise = 0
    max_prep = 0
    rest = db.query(Restaurant).filter(Restaurant.id == cart.restaurant_id).first() if cart.restaurant_id else None

    for ci in cart.items:
        dish = ci.dish
        line_total = dish.price_paise * ci.quantity
        subtotal_paise += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        items_out.append(
            {
                "dish_id": dish.id,
                "dish_name": dish.name,
                "quantity": ci.quantity,
                "unit_price_paise": dish.price_paise,
                "unit_price_rupees": dish.price_paise // 100,
                "line_total_paise": line_total,
                "line_total_rupees": line_total // 100,
                "veg_type": dish.veg_type,
                "allergens": dish.allergens,
            }
        )

    delivery_fee_paise, taxes_paise, total_paise = GuardrailService.compute_fees_paise(subtotal_paise)
    eta_minutes = (
        estimate_eta_minutes(max_prep, rest.lat, rest.lng, profile.lat, profile.lng)
        if rest and items_out
        else 0
    )

    budget_paise = GuardrailService.strictest_budget_paise(
        profile.default_budget_paise, cart.active_budget_paise
    )
    warnings = []
    if budget_paise is not None and total_paise > budget_paise:
        warnings.append(
            f"Total ₹{total_paise // 100} exceeds active budget ₹{budget_paise // 100}"
        )
    if profile.allergens:
        warnings.append(
            "Catalogue allergen info cannot guarantee absence of kitchen cross-contamination."
        )

    return {
        "cart_id": cart.id,
        "version": cart.version,
        "restaurant": {
            "id": rest.id,
            "name": rest.name,
            "city": rest.city,
            "is_open": rest.is_open,
        }
        if rest
        else None,
        "items": items_out,
        "subtotal_paise": subtotal_paise,
        "delivery_fee_paise": delivery_fee_paise,
        "taxes_paise": taxes_paise,
        "total_paise": total_paise,
        "total_rupees": total_paise // 100,
        "budget_paise": budget_paise,
        "eta_minutes": eta_minutes,
        "warnings": warnings,
    }


def view_cart(db: Session, user: User) -> dict:
    cart = get_or_create_cart(db, user)
    return _build_cart_response(db, user, cart)


def add_to_cart(
    db: Session,
    user: User,
    dish_id: str,
    quantity: int = 1,
    replace_cart: bool = False,
    explicit_budget_rupees: Optional[int] = None,
) -> dict:
    if quantity <= 0:
        raise GuardrailError("INVALID_QUANTITY", "Quantity must be greater than 0")

    dish = db.query(Dish).filter(Dish.id == dish_id).first()
    if not dish:
        raise GuardrailError("NOT_FOUND", f"Dish {dish_id} not found")
    if not dish.is_available:
        raise GuardrailError("DISH_UNAVAILABLE", f"Dish {dish.name} is currently unavailable")

    rest = dish.restaurant
    if not rest.is_open:
        raise GuardrailError("RESTAURANT_CLOSED", f"Restaurant {rest.name} is currently closed")

    profile = user.profile
    if not GuardrailService.is_diet_compatible(profile.diet, dish.veg_type, dish.jain_friendly):
        raise GuardrailError(
            "DIET_CONFLICT",
            f"{dish.name} ({dish.veg_type}, jain={dish.jain_friendly}) is not compatible with your {profile.diet} diet",
        )

    has_conflict, conflicts = GuardrailService.has_allergen_conflict(profile.allergens, dish.allergens)
    if has_conflict:
        raise GuardrailError(
            "ALLERGEN_CONFLICT",
            f"{dish.name} contains restricted allergens: {', '.join(conflicts)}",
            {"conflicts": conflicts},
        )

    cart = get_or_create_cart(db, user)
    if explicit_budget_rupees is not None:
        exp_paise = explicit_budget_rupees * 100
        cart.active_budget_paise = GuardrailService.strictest_budget_paise(
            cart.active_budget_paise, exp_paise
        )

    if cart.restaurant_id and cart.restaurant_id != rest.id and cart.items:
        if not replace_cart:
            raise GuardrailError(
                "CART_RESTAURANT_CONFLICT",
                f"Your cart has items from {cart.restaurant.name}. Confirm before replacing with {rest.name}.",
            )
        for item in list(cart.items):
            db.delete(item)
        db.flush()
        cart.restaurant_id = rest.id

    if not cart.restaurant_id:
        cart.restaurant_id = rest.id

    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item:
        existing_item.quantity += quantity
    else:
        db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=quantity))

    db.flush()
    db.refresh(cart)

    # Check budget against total_paise
    summary = _build_cart_response(db, user, cart)
    budget_paise = GuardrailService.strictest_budget_paise(
        profile.default_budget_paise, cart.active_budget_paise
    )
    if budget_paise is not None and summary["total_paise"] > budget_paise:
        db.rollback()
        raise GuardrailError(
            "BUDGET_EXCEEDED",
            f"Adding {dish.name} brings total to ₹{summary['total_paise'] // 100}, exceeding your budget of ₹{budget_paise // 100}.",
            {"total_paise": summary["total_paise"], "budget_paise": budget_paise},
        )

    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, user, cart)


def update_cart_item(db: Session, user: User, dish_id: str, quantity: int) -> dict:
    if quantity <= 0:
        raise GuardrailError("INVALID_QUANTITY", "Quantity must be greater than 0")

    cart = get_or_create_cart(db, user)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if not item:
        raise GuardrailError("NOT_FOUND", f"Dish {dish_id} is not in your cart")

    item.quantity = quantity
    db.flush()
    db.refresh(cart)

    summary = _build_cart_response(db, user, cart)
    budget_paise = GuardrailService.strictest_budget_paise(
        user.profile.default_budget_paise, cart.active_budget_paise
    )
    if budget_paise is not None and summary["total_paise"] > budget_paise:
        db.rollback()
        raise GuardrailError(
            "BUDGET_EXCEEDED",
            f"Updating quantity brings total to ₹{summary['total_paise'] // 100}, exceeding budget ₹{budget_paise // 100}.",
            {"total_paise": summary["total_paise"], "budget_paise": budget_paise},
        )

    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, user, cart)


def remove_from_cart(db: Session, user: User, dish_id: str) -> dict:
    cart = get_or_create_cart(db, user)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if not item:
        raise GuardrailError("NOT_FOUND", f"Dish {dish_id} is not in your cart")

    db.delete(item)
    db.flush()
    db.refresh(cart)
    if not cart.items:
        cart.restaurant_id = None
    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, user, cart)


def clear_cart(db: Session, user: User) -> dict:
    cart = get_or_create_cart(db, user)
    for item in list(cart.items):
        db.delete(item)
    cart.restaurant_id = None
    cart.active_budget_paise = None
    cart.version += 1
    db.commit()
    db.refresh(cart)
    return _build_cart_response(db, user, cart)
