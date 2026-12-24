import math
from typing import Optional

from app.core.config import get_settings

settings = get_settings()


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lng2 - lng1)
    a = math.sin(dphi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_eta_minutes(
    prep_minutes: int,
    rest_lat: Optional[float],
    rest_lng: Optional[float],
    user_lat: Optional[float],
    user_lng: Optional[float],
) -> int:
    if rest_lat is not None and rest_lng is not None and user_lat is not None and user_lng is not None:
        dist_km = haversine_km(rest_lat, rest_lng, user_lat, user_lng)
        travel_minutes = math.ceil((dist_km / settings.DELIVERY_SPEED_KMH) * 60)
        travel_minutes = max(5, min(travel_minutes, 60))
    else:
        # Documented fallback when coordinates are unavailable
        travel_minutes = 15
    return prep_minutes + travel_minutes
