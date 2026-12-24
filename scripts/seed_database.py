import json
import sys
from pathlib import Path

# Add backend to sys.path
ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from app.core.database import Base, SessionLocal, engine
from app.models import Dish, Restaurant

DATASET_DIR = ROOT_DIR / "data" / "raw" / "extracted" / "twiggy_genie_v1"


def seed():
    Base.metadata.create_all(bind=engine)
    restaurants_path = DATASET_DIR / "restaurants.json"
    dishes_path = DATASET_DIR / "dishes.json"

    if not restaurants_path.exists() or not dishes_path.exists():
        raise FileNotFoundError(f"Dataset files not found in {DATASET_DIR}")

    with open(restaurants_path, encoding="utf-8") as f:
        restaurants_data = json.load(f)
    with open(dishes_path, encoding="utf-8") as f:
        dishes_data = json.load(f)

    db = SessionLocal()
    try:
        for r in restaurants_data:
            existing = db.query(Restaurant).filter(Restaurant.id == r["id"]).first()
            if existing:
                existing.name = r["name"]
                existing.city = r["city"]
                existing.cuisine = r["cuisine"]
                existing.description = r["description"]
                existing.lat = float(r["lat"])
                existing.lng = float(r["lng"])
                existing.rating = float(r["rating"])
                existing.open_hours = r["open_hours"]
                existing.is_open = bool(r["is_open"])
                existing.price_band = int(r["price_band"])
            else:
                db.add(
                    Restaurant(
                        id=r["id"],
                        name=r["name"],
                        city=r["city"],
                        cuisine=r["cuisine"],
                        description=r["description"],
                        lat=float(r["lat"]),
                        lng=float(r["lng"]),
                        rating=float(r["rating"]),
                        open_hours=r["open_hours"],
                        is_open=bool(r["is_open"]),
                        price_band=int(r["price_band"]),
                    )
                )

        db.flush()

        for d in dishes_data:
            allergens = [a.strip().lower() for a in d.get("allergens", []) if a.strip()]
            price_paise = int(d["price"]) * 100
            existing_d = db.query(Dish).filter(Dish.id == d["id"]).first()
            if existing_d:
                existing_d.restaurant_id = d["restaurant_id"]
                existing_d.name = d["name"]
                existing_d.veg_type = d["veg_type"].strip().lower()
                existing_d.jain_friendly = bool(d["jain_friendly"])
                existing_d.spice_level = int(d["spice_level"])
                existing_d.allergens = allergens
                existing_d.price_paise = price_paise
                existing_d.prep_minutes = int(d["prep_minutes"])
                existing_d.rating = float(d["rating"])
            else:
                db.add(
                    Dish(
                        id=d["id"],
                        restaurant_id=d["restaurant_id"],
                        name=d["name"],
                        veg_type=d["veg_type"].strip().lower(),
                        jain_friendly=bool(d["jain_friendly"]),
                        spice_level=int(d["spice_level"]),
                        allergens=allergens,
                        price_paise=price_paise,
                        prep_minutes=int(d["prep_minutes"]),
                        rating=float(d["rating"]),
                        is_available=True,
                    )
                )

        db.commit()
        r_count = db.query(Restaurant).count()
        d_count = db.query(Dish).count()
        print(f"Seeded successfully: {r_count} restaurants, {d_count} dishes.")
        assert r_count == len(restaurants_data), f"Expected {len(restaurants_data)} restaurants, got {r_count}"
        assert d_count == len(dishes_data), f"Expected {len(dishes_data)} dishes, got {d_count}"
    finally:
        db.close()


if __name__ == "__main__":
    seed()
