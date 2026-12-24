# Twiggy Genie — Implementation Plan & Traceability Checklist

## Phases
- **Phase 1: Foundation** — Repository structure, config, DB models, Alembic setup, idempotent dataset seeding (`seed_database.py`), auth (Argon2/bcrypt + JWT), `POST /api/eval/token`, health/readiness endpoints, Phase 1 tests.
- **Phase 2: Commerce & Guardrails** — `GuardrailService` (diet, allergens, budget, prompt injection defense, confirmation security), ETA calculator (Haversine + fallback), Restaurant/Dish search & ranking, Cart service, Order preview/placement/cancellation, Order lifecycle simulator + SSE, Phase 2 tests.
- **Phase 3: MCP Server** — Official Python MCP SDK Streamable HTTP at `/mcp`, Bearer auth middleware, 8 mandatory tools + 5 cart/history/preference tools, structured error codes, Phase 3 MCP integration & adversarial tests.
- **Phase 4: Genie Agent** — LangGraph stateful agent connected to `/mcp` via authenticated MCP client, multi-turn state machine, ask-vs-act policy, streaming responses, Phase 4 tests.
- **Phase 5: Frontend** — Next.js + TypeScript + Tailwind + shadcn-style UI, 3-column desktop / responsive mobile layout, streaming chat, food cards, live cart, checkout confirmation, live order tracking.
- **Phase 6: Evaluation & Hardening** — Evaluation runner (`run_evals.py`) for all 40 intents (agent-level + direct MCP/adversarial), JSON/CSV reports, real failure analysis & fix.
- **Phase 7: Bonus Features** — Preference memory, Hinglish support, voice ordering, contextual recommendations, group ordering.
- **Phase 8: Documentation & Delivery** — `README.md`, `ARCHITECTURE.md`, `API.md`, `MCP_SETUP.md`, `SECURITY.md`, final verification.

## Requirement Traceability Matrix
| ID | Requirement | Target Files | Status |
|---|---|---|---|
| M1 | Dataset ingestion & seeding | `scripts/seed_database.py`, `backend/app/models/` | Pending |
| M2 | Auth, profiles & `POST /api/eval/token` | `backend/app/auth/`, `backend/app/api/eval.py` | Pending |
| M3 | Commerce API & Order Simulator | `backend/app/services/`, `backend/app/simulator/` | Pending |
| M4 | MCP Server (`/mcp`, 8 mandatory tools) | `backend/app/mcp_server/` | Pending |
| M5 | Genie LangGraph Agent via MCP | `backend/app/agent/` | Pending |
| M6 | Evaluation Runner (40 intents) | `scripts/run_evals.py`, `evals/` | Pending |
| G1 | Deterministic Diet & Allergen Guardrails | `backend/app/guardrails/` | Pending |
| G2 | Budget & Confirmation Security | `backend/app/guardrails/`, `backend/app/services/order_service.py` | Pending |
| G3 | Prompt Injection & User Isolation | `backend/app/guardrails/`, `backend/app/auth/` | Pending |
| B1-B5 | Memory, Voice, Hinglish, Group, Context | `backend/app/services/`, `frontend/` | Pending |
