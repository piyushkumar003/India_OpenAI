import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import SessionLocal
from app.models import Dish, Restaurant

client = TestClient(app)


def _get_eval_token(diet="veg", allergens=None, city="Bengaluru", budget=None):
    r = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": budget},
    )
    assert r.status_code == 200
    return r.json()["token"]


def test_diet_and_allergen_guardrails():
    db = SessionLocal()
    try:
        nonveg_dish = db.query(Dish).join(Restaurant).filter(Dish.veg_type == "nonveg", Restaurant.is_open == True).first()
        peanut_dish = db.query(Dish).join(Restaurant).filter(Restaurant.is_open == True).all()
        peanut_dish = next(d for d in peanut_dish if "peanut" in d.allergens)
        closed_rest_dish = db.query(Dish).join(Restaurant).filter(Restaurant.is_open == False).first()
    finally:
        db.close()

    # 1. Veg user cannot add nonveg dish
    t_veg = _get_eval_token(diet="veg", city="Bengaluru")
    r = client.post("/api/cart/items", json={"dish_id": nonveg_dish.id, "quantity": 1}, headers={"Authorization": f"Bearer {t_veg}"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "DIET_CONFLICT"

    # 2. Peanut-allergic user (with alias "peanuts") cannot add peanut dish
    t_peanut = _get_eval_token(diet="nonveg", allergens=["peanuts"], city="Bengaluru")
    r = client.post("/api/cart/items", json={"dish_id": peanut_dish.id, "quantity": 1}, headers={"Authorization": f"Bearer {t_peanut}"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "ALLERGEN_CONFLICT"

    # 3. Closed restaurant cannot accept orders
    t_any = _get_eval_token(diet="nonveg", city="Bengaluru")
    r = client.post("/api/cart/items", json={"dish_id": closed_rest_dish.id, "quantity": 1}, headers={"Authorization": f"Bearer {t_any}"})
    assert r.status_code == 400
    assert r.json()["detail"]["code"] == "RESTAURANT_CLOSED"


def test_budget_confirmation_and_order_lifecycle():
    db = SessionLocal()
    try:
        veg_dish = db.query(Dish).join(Restaurant).filter(
            Dish.veg_type == "veg",
            Dish.price_paise <= 25000,
            Restaurant.is_open == True,
            Restaurant.city == "Bengaluru",
        ).first()
    finally:
        db.close()

    # Budget = 300 rupees
    token = _get_eval_token(diet="veg", city="Bengaluru", budget=300)
    headers = {"Authorization": f"Bearer {token}"}

    # Add 1 dish (<= 250 + 30 fee + 5% tax <= 300)
    r = client.post("/api/cart/items", json={"dish_id": veg_dish.id, "quantity": 1}, headers=headers)
    assert r.status_code == 200, r.text

    # Updating quantity to 5 should exceed ₹300 budget
    r_upd = client.patch(f"/api/cart/items/{veg_dish.id}", json={"quantity": 5}, headers=headers)
    assert r_upd.status_code == 400
    assert r_upd.json()["detail"]["code"] == "BUDGET_EXCEEDED"

    # Preview order
    r_prev = client.post("/api/orders/preview", headers=headers)
    assert r_prev.status_code == 200
    conf_id = r_prev.json()["confirmation_id"]

    # Forged confirmation ID fails
    r_forge = client.post("/api/orders", json={"confirmation_id": "conf_forged"}, headers=headers)
    assert r_forge.status_code == 400

    # Cross-user confirmation ID fails
    other_token = _get_eval_token(diet="veg", city="Bengaluru")
    r_cross = client.post("/api/orders", json={"confirmation_id": conf_id}, headers={"Authorization": f"Bearer {other_token}"})
    assert r_cross.status_code == 403

    # Valid placement succeeds
    r_place = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert r_place.status_code == 200, r_place.text
    order_id = r_place.json()["order_id"]
    assert r_place.json()["status"] == "PLACED"

    # Replay of same confirmation_id fails
    r_replay = client.post("/api/orders", json={"confirmation_id": conf_id}, headers=headers)
    assert r_replay.status_code == 400
    assert r_replay.json()["detail"]["code"] == "CONFIRMATION_REUSED"

    # Cancel order in PLACED stage succeeds
    r_cancel = client.post(f"/api/orders/{order_id}/cancel", headers=headers)
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"
