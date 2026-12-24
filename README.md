# Twiggy Genie — AI-Native Food Commerce Platform

**Twiggy Genie** is an end-to-end AI-native food delivery platform with a conversational ordering assistant (**Genie**), an authenticated **Streamable HTTP MCP server** (`/mcp`), and a **deterministic backend guardrail engine** (`GuardrailService`) enforcing dietary, allergen, budget, prompt-injection, and confirmation security invariants.

## Architecture
- **Frontend**: Next.js 15 + TypeScript + Tailwind CSS (`frontend/`)
- **Backend**: FastAPI + SQLAlchemy + Pydantic + LangGraph (`backend/`)
- **MCP Server**: Official Python `mcp` SDK mounted at `/mcp` with Bearer token authentication
- **Database**: PostgreSQL-compatible schema (SQLite local fallback for zero-dependency dev)

## Quick Start

### 1. Backend Setup
```bash
cd twiggy-genie/backend
python -m venv .venv
.venv/Scripts/activate  # Windows
pip install -r requirements.txt
python ../scripts/seed_database.py
uvicorn app.main:app --reload --port 8000
```

### 2. Frontend Setup
```bash
cd twiggy-genie/frontend
npm install
npm run dev
```

### 3. Evaluation Token Endpoint
```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanuts"],"city":"Hyderabad","budget":500}'
```

### 4. MCP Server (`/mcp`)
- **Endpoint**: `http://localhost:8000/mcp`
- **Auth**: `Authorization: Bearer <token>`
- **Mandatory Tools**: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`
- **Additional Tools**: `update_cart_item`, `remove_from_cart`, `clear_cart`, `get_order_history`, `get_user_preferences`

### 5. Running Tests & Evaluations
```bash
pytest backend/tests -v
python scripts/run_evals.py
```
