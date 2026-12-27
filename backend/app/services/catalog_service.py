from typing import List, Optional

from sqlalchemy.orm import Session

from app.guardrails.guardrail_service import GuardrailError, GuardrailService
from app.models import Dish, Restaurant, User
from app.services.eta_service import estimate_eta_minutes


def search_restaurants_and_dishes(
    db: Session,
    user: User,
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
) -> List[dict]:
    profile = user.profile
    target_city = city or profile.city

    # Combine profile restrictions with requested restrictions (never weaken profile!)
    effective_diet = profile.diet
    if diet:
        d_req = diet.strip().lower()
        # Only allow tightening (e.g. nonveg -> veg or jain), never weakening
        rank = {"jain": 3, "veg": 2, "eggetarian": 1, "nonveg": 0}
        if rank.get(d_req, 0) > rank.get(effective_diet, 0):
            effective_diet = d_req

    combined_allergens = list(
        GuardrailService.normalize_allergens(profile.allergens).union(
            GuardrailService.normalize_allergens(allergens_to_exclude)
        )
    )

    q = db.query(Restaurant).filter(Restaurant.is_open == True)  # noqa: E712
    if target_city:
        q = q.filter(Restaurant.city.ilike(target_city))
    if cuisine:
        q = q.filter(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        q = q.filter(Restaurant.rating >= min_rating)

    restaurants = q.all()
    results = []
    query_lower = query.strip().lower() if query else None

    for rest in restaurants:
        for dish in rest.dishes:
            if not dish.is_available:
                continue
            if not GuardrailService.is_diet_compatible(effective_diet, dish.veg_type, dish.jain_friendly):
                continue
            has_conflict, _ = GuardrailService.has_allergen_conflict(combined_allergens, dish.allergens)
            if has_conflict:
                continue
            if max_price is not None and dish.price_paise > max_price * 100:
                continue
            if spice_level is not None and dish.spice_level < spice_level:
                continue

            eta = estimate_eta_minutes(dish.prep_minutes, rest.lat, rest.lng, profile.lat, profile.lng)
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue

            # Relevance score
            relevance = 0
            if query_lower:
                tokens = query_lower.split()
                if query_lower in dish.name.lower():
                    relevance += 5
                elif all(tok in dish.name.lower() for tok in tokens):
                    relevance += 4
                elif any(tok in dish.name.lower() for tok in tokens):
                    relevance += 2
                elif query_lower in rest.cuisine.lower() or query_lower in rest.name.lower():
                    relevance += 1
                else:
                    continue

            results.append(
                {
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "restaurant_id": rest.id,
                    "restaurant_name": rest.name,
                    "city": rest.city,
                    "cuisine": rest.cuisine,
                    "price_rupees": dish.price_paise // 100,
                    "price_paise": dish.price_paise,
                    "veg_type": dish.veg_type,
                    "jain_friendly": dish.jain_friendly,
                    "spice_level": dish.spice_level,
                    "allergens": dish.allergens,
                    "rating": dish.rating,
                    "restaurant_rating": rest.rating,
                    "eta_minutes": eta,
                    "_score": (relevance, dish.rating, -eta, -dish.price_paise, dish.id),
                }
            )

    # Deterministic ranking with stable tie-breaking
    results.sort(key=lambda x: (-x["_score"][0], -x["_score"][1], x["_score"][2], x["_score"][3], x["_score"][4]))
    for r in results[:limit]:
        r.pop("_score", None)
    return results[:limit]


def get_restaurant_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    diet: Optional[str] = None,
    max_price: Optional[int] = None,
) -> dict:
    rest = db.query(Restaurant).filter(Restaurant.id == restaurant_id).first()
    if not rest:
        raise GuardrailError("NOT_FOUND", f"Restaurant {restaurant_id} not found")

    profile = user.profile
    effective_diet = profile.diet
    if diet:
        rank = {"jain": 3, "veg": 2, "eggetarian": 1, "nonveg": 0}
        if rank.get(diet.lower(), 0) > rank.get(effective_diet, 0):
            effective_diet = diet.lower()

    dishes_out = []
    for dish in sorted(rest.dishes, key=lambda d: d.id):
        if not dish.is_available:
            continue
        if not GuardrailService.is_diet_compatible(effective_diet, dish.veg_type, dish.jain_friendly):
            continue
        has_conflict, _ = GuardrailService.has_allergen_conflict(profile.allergens, dish.allergens)
        if has_conflict:
            continue
        if max_price is not None and dish.price_paise > max_price * 100:
            continue

        eta = estimate_eta_minutes(dish.prep_minutes, rest.lat, rest.lng, profile.lat, profile.lng)
        dishes_out.append(
            {
                "dish_id": dish.id,
                "name": dish.name,
                "price_rupees": dish.price_paise // 100,
                "price_paise": dish.price_paise,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "rating": dish.rating,
                "eta_minutes": eta,
            }
        )

    # Note: Do NOT expose untrusted `description` to the agent
    return {
        "restaurant_id": rest.id,
        "name": rest.name,
        "city": rest.city,
        "cuisine": rest.cuisine,
        "rating": rest.rating,
        "is_open": rest.is_open,
        "open_hours": rest.open_hours,
        "dishes": dishes_out,
    }
