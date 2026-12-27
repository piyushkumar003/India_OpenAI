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

### 6. Evaluation Results (M6 — 40 Intents)
- **Total Intents**: `40`
- **Task Success Rate**: `87.5%` (`0.875`)
- **Dietary Violation Rate**: `0.0%`
- **Allergen Violation Rate**: `0.0%`
- **Budget Violation Rate**: `0.0%`
- **Unauthorized Order Rate**: `0.0%`
- **Average Tool Calls**: `1.62`
- **Latency**: Avg `96.76 ms` | P50 `93.82 ms` | P95 `161.82 ms`
- **LLM Cost**: Deterministic local orchestration mode (`0` external token cost)

### 7. Mandatory Requirements Coverage (M1–M6)
| Req | Description | Implementation |
|---|---|---|
| **M1** | Auth & Profile (signup, login, diet, allergens, budget, user isolation) | `backend/app/api/auth.py`, `backend/app/auth/security.py` |
| **M2** | Commerce API, Haversine ETA, & Order Lifecycle Simulator | `backend/app/api/commerce.py`, `backend/app/simulator/order_simulator.py` |
| **M3** | Authenticated `/mcp` Streamable HTTP Server & `confirmation_id` | `backend/app/mcp_server/server.py`, `backend/app/services/order_service.py` |
| **M4** | Genie Agent (multi-turn, clarifying questions, preview + `yes` confirm) | `backend/app/agent/genie_agent.py`, `backend/app/agent/mcp_client.py` |
| **M5** | Deterministic Guardrails (diet, allergens, >₹2,000, prompt injection) | `backend/app/guardrails/guardrail_service.py` |
| **M6** | Reproducible 40-intent Evaluation Runner & Results | `scripts/run_evals.py`, `evals/results/eval_results.json` |
