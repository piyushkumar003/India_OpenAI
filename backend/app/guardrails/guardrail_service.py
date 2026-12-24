import hashlib
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings

settings = get_settings()

ALLERGEN_ALIASES: Dict[str, str] = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "groundnut": "peanut",
    "groundnuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "lactose": "dairy",
    "cheese": "dairy",
    "butter": "dairy",
    "paneer": "dairy",
    "egg": "egg",
    "eggs": "egg",
    "gluten": "gluten",
    "wheat": "gluten",
    "soy": "soy",
    "soya": "soy",
    "soybean": "soy",
    "tree_nut": "tree_nut",
    "tree_nuts": "tree_nut",
    "tree nut": "tree_nut",
    "nuts": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
    "walnut": "tree_nut",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "crab": "shellfish",
    "lobster": "shellfish",
}

DIET_COMPATIBILITY: Dict[str, set] = {
    "veg": {"veg"},
    "jain": {"veg"},  # Also requires jain_friendly == True
    "eggetarian": {"veg", "egg"},
    "nonveg": {"veg", "egg", "nonveg"},
}


class GuardrailError(Exception):
    def __init__(self, code: str, message: str, details: Optional[dict] = None):
        self.code = code
        self.message = message
        self.details = details or {}
        super().__init__(message)


class GuardrailService:
    @staticmethod
    def normalize_allergen(allergen: str) -> str:
        key = allergen.strip().lower()
        return ALLERGEN_ALIASES.get(key, key)

    @classmethod
    def normalize_allergens(cls, allergens: Optional[List[str]]) -> set[str]:
        if not allergens:
            return set()
        return {cls.normalize_allergen(a) for a in allergens if a and a.strip()}

    @staticmethod
    def is_diet_compatible(user_diet: str, dish_veg_type: str, jain_friendly: bool) -> bool:
        diet = (user_diet or "veg").strip().lower()
        veg_type = (dish_veg_type or "").strip().lower()
        if diet == "jain":
            return veg_type == "veg" and bool(jain_friendly)
        allowed = DIET_COMPATIBILITY.get(diet, {"veg"})
        return veg_type in allowed

    @classmethod
    def has_allergen_conflict(cls, user_allergens: List[str], dish_allergens: List[str]) -> Tuple[bool, List[str]]:
        blocked = cls.normalize_allergens(user_allergens)
        if not blocked:
            return False, []
        dish_set = cls.normalize_allergens(dish_allergens)
        conflicts = sorted(blocked.intersection(dish_set))
        return len(conflicts) > 0, conflicts

    @staticmethod
    def compute_fees_paise(subtotal_paise: int) -> Tuple[int, int, int]:
        """Returns (delivery_fee_paise, taxes_paise, total_paise)."""
        if subtotal_paise <= 0:
            return 0, 0, 0
        delivery_fee_paise = 3000  # ₹30 flat delivery fee
        taxes_paise = (subtotal_paise * 5) // 100  # 5% GST
        total_paise = subtotal_paise + delivery_fee_paise + taxes_paise
        return delivery_fee_paise, taxes_paise, total_paise

    @staticmethod
    def strictest_budget_paise(*budgets: Optional[int]) -> Optional[int]:
        valid = [b for b in budgets if b is not None and b > 0]
        return min(valid) if valid else None

    @staticmethod
    def generate_confirmation_id() -> str:
        return f"conf_{secrets.token_urlsafe(24)}"

    @staticmethod
    def compute_cart_hash(
        restaurant_id: Optional[str],
        items: List[Tuple[str, int, int]],
        delivery_address: str,
    ) -> str:
        payload = {
            "restaurant_id": restaurant_id,
            "items": sorted([(d_id, qty, price) for d_id, qty, price in items]),
            "delivery_address": delivery_address.strip(),
        }
        raw = json.dumps(payload, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @staticmethod
    def confirmation_expiry() -> datetime:
        return datetime.now(timezone.utc) + timedelta(seconds=settings.CONFIRMATION_TTL_SECONDS)

    @staticmethod
    def requires_high_value_confirmation(total_paise: int) -> bool:
        return total_paise > settings.HIGH_VALUE_THRESHOLD_PAISE
