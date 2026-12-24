import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def test_mcp_requires_auth():
    r = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert r.status_code == 401


def test_mcp_tools_discovery_and_end_to_end():
    r_tok = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanuts"], "city": "Bengaluru", "budget": 600},
    )
    assert r_tok.status_code == 200
    token = r_tok.json()["token"]
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
    }

    # Initialize
    r_init = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "pytest-mcp", "version": "1.0"},
            },
        },
    )
    assert r_init.status_code == 200, r_init.text

    # List tools
    r_list = client.post(
        "/mcp",
        headers=headers,
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
    )
    assert r_list.status_code == 200, r_list.text
    body = r_list.text
    if "data:" in body:
        # Parse SSE data line
        for line in body.splitlines():
            if line.startswith("data:"):
                data = json.loads(line[len("data:"):].strip())
                break
    else:
        data = r_list.json()

    tool_names = {t["name"] for t in data["result"]["tools"]}
    mandatory = {
        "search_restaurants",
        "get_menu",
        "add_to_cart",
        "view_cart",
        "preview_order",
        "place_order",
        "track_order",
        "cancel_order",
    }
    assert mandatory.issubset(tool_names), f"Missing mandatory tools: {mandatory - tool_names}"

    # Call get_menu on R001
    r_menu = client.post(
        "/mcp",
        headers=headers,
        json={
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "get_menu", "arguments": {"restaurant_id": "R001"}},
        },
    )
    assert r_menu.status_code == 200
    assert "D0001" in r_menu.text or "dishes" in r_menu.text
