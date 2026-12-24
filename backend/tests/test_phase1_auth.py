import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app
from app.core.database import SessionLocal
from app.models import Dish, Restaurant

client = TestClient(app)


def test_health_and_ready():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"

    r2 = client.get("/ready")
    assert r2.status_code == 200
    assert r2.json()["status"] == "ready"


def test_dataset_seeded():
    db = SessionLocal()
    try:
        assert db.query(Restaurant).count() == 120
        assert db.query(Dish).count() == 3000
    finally:
        db.close()


def test_signup_login_and_profile():
    import uuid
    email = f"user_{uuid.uuid4().hex[:8]}@example.com"
    r = client.post(
        "/api/auth/signup",
        json={
            "name": "Aarav",
            "email": email,
            "password": "securepassword123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": ["peanuts"],
            "default_budget": 400,
        },
    )
    assert r.status_code == 201, r.text
    token = r.json()["access_token"]
    assert token

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    data = me.json()
    assert data["email"] == email
    assert data["profile"]["diet"] == "veg"
    assert data["profile"]["default_budget_paise"] == 40000

    # Login
    r_login = client.post("/api/auth/login", json={"email": email, "password": "securepassword123"})
    assert r_login.status_code == 200
    assert r_login.json()["access_token"]


def test_eval_token_contract_and_isolation():
    r1 = client.post(
        "/api/eval/token",
        json={"diet": "jain", "allergens": ["peanuts"], "city": "Hyderabad", "budget": 500},
    )
    assert r1.status_code == 200, r1.text
    t1 = r1.json()["token"]
    assert isinstance(t1, str) and len(t1) > 20

    r2 = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Mumbai", "budget": 300},
    )
    assert r2.status_code == 200
    t2 = r2.json()["token"]
    assert t1 != t2

    me1 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t1}"}).json()
    me2 = client.get("/api/auth/me", headers={"Authorization": f"Bearer {t2}"}).json()
    assert me1["id"] != me2["id"]
    assert me1["profile"]["diet"] == "jain"
    assert me1["profile"]["city"] == "Hyderabad"
    assert me2["profile"]["diet"] == "veg"
    assert me2["profile"]["city"] == "Mumbai"
