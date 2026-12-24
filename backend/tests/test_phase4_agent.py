import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_genie_multi_turn_order_flow():
    r_tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 400},
    )
    assert r_tok.status_code == 200
    token = r_tok.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Turn 1: Search
    r1 = client.post("/api/chat", json={"message": "Find something spicy under 300"}, headers=headers)
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    conv_id = d1["conversation_id"]
    assert d1["state"] == "RECOMMENDING"
    assert len(d1["recommendations"]) > 0

    # Turn 2: Add first one
    r2 = client.post("/api/chat", json={"message": "Add the first one", "conversation_id": conv_id}, headers=headers)
    assert r2.status_code == 200, r2.text
    d2 = r2.json()
    assert d2["state"] == "CART_EDITING"

    # Turn 3: Order it -> Preview
    r3 = client.post("/api/chat", json={"message": "Order it", "conversation_id": conv_id}, headers=headers)
    assert r3.status_code == 200, r3.text
    d3 = r3.json()
    assert d3["state"] == "AWAITING_CONFIRMATION"
    assert d3["confirmation_id"]

    # Turn 4: Confirm -> Order placed
    r4 = client.post("/api/chat", json={"message": "Yes", "conversation_id": conv_id}, headers=headers)
    assert r4.status_code == 200, r4.text
    d4 = r4.json()
    assert d4["state"] == "ORDER_PLACED"
    assert d4["order"]["order_id"]
