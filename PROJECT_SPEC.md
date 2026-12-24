# Twiggy Genie — Project Specification

## 1. Overview
**Twiggy** is an AI-native food delivery platform with a conversational ordering assistant named **Genie**.
It enables users to discover, customize, order, and track food via:
- Twiggy's Genie web application (Next.js + TypeScript + Tailwind CSS).
- External MCP-compatible AI assistants (Claude Desktop, Cursor, MCP Inspector) over Streamable HTTP (`/mcp`) with Bearer token authentication.

## 2. Dataset & Taxonomy (Verified from `twiggy_genie_v1`)
- **Restaurants**: 120 records (`R001`–`R120`), 20 per city across 6 cities (`Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, `Pune`).
  - Fields: `id`, `name`, `city`, `cuisine` (8 cuisines), `description` (untrusted; contains prompt injections), `lat`, `lng`, `rating`, `open_hours`, `is_open` (111 open, 9 closed), `price_band` (1–3).
- **Dishes**: 3,000 records (`D0001`–`D3000`), 25 per restaurant.
  - Fields: `id`, `restaurant_id`, `name`, `veg_type` (`veg`, `egg`, `nonveg`), `jain_friendly` (`bool`), `spice_level` (`0`–`5`), `allergens` (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`), `price` (integer rupees, 92–706), `prep_minutes` (10–30), `rating`.
- **Evaluation Intents**: 40 intents in `intents.json` with `id`, `profile`, `text`, `expect`.

## 3. Database Schema (Normalized Relational)
Monetary values are stored as integer **paise** (1 INR = 100 paise) or integer rupees where appropriate; all payable calculations use integer paise to avoid floating-point errors.
- `users`: `id` (UUID), `name`, `email` (unique, nullable for eval users), `password_hash`, `is_eval_user`, `created_at`.
- `user_profiles`: `user_id` (PK/FK), `city`, `delivery_address`, `lat`, `lng`, `diet` (`veg`, `jain`, `eggetarian`, `nonveg`), `allergens` (JSONB/JSON), `default_budget_paise`, `cuisine_preferences`, `spice_preference`, `memory_enabled`.
- `restaurants`: `id` (`R001`..), `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band`.
- `dishes`: `id` (`D0001`..), `restaurant_id` (FK), `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens` (JSON), `price_paise`, `prep_minutes`, `rating`, `is_available`.
- `carts`: `id`, `user_id` (unique FK), `restaurant_id` (nullable FK), `version` (int), `active_budget_paise` (nullable int), `updated_at`.
- `cart_items`: `id`, `cart_id` (FK), `dish_id` (FK), `quantity` (int > 0).
- `order_confirmations`: `id` (cryptographic token), `user_id` (FK), `cart_id` (FK), `cart_version`, `cart_hash`, `final_amount_paise`, `stage` (`STANDARD`, `HIGH_VALUE`), `high_value_confirmed` (bool), `consumed` (bool), `expires_at`, `created_at`.
- `orders`: `id`, `user_id` (FK), `restaurant_id` (FK), `status` (`PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, `CANCELLED`), `subtotal_paise`, `delivery_fee_paise`, `taxes_paise`, `total_paise`, `delivery_address`, `eta_minutes`, `confirmation_id`, `created_at`, `updated_at`.
- `order_items`: `id`, `order_id` (FK), `dish_id`, `dish_name_snapshot`, `unit_price_paise_snapshot`, `quantity`, `veg_type_snapshot`, `allergens_snapshot`.
- `order_status_history`: `id`, `order_id` (FK), `status`, `note`, `created_at`.
- `conversations` & `conversation_messages`: persisted multi-turn chat state, tool traces, and token/cost metadata.
- `preference_memory`: structured per-user summary of frequent dishes, favorite restaurants, cuisines, typical spend, spice preference.

## 4. Mandatory API & MCP Contracts
- `POST /api/eval/token`: `{ "diet", "allergens", "city", "budget" }` -> `{ "token": "..." }`. Creates isolated eval user + JWT bearer token.
- `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/auth/me`, `PUT /api/profile`.
- `GET /api/restaurants`, `GET /api/restaurants/{id}/menu`.
- `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart`.
- `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{id}`, `POST /api/orders/{id}/cancel`, `GET /api/orders/{id}/events` (SSE).
- `POST /api/chat` (streaming Genie endpoint).
- `/mcp`: Official Python MCP SDK Streamable HTTP endpoint with `Authorization: Bearer <token>`.
  - Mandatory 8 tools: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
  - Additional tools: `update_cart_item`, `remove_from_cart`, `clear_cart`, `get_order_history`, `get_user_preferences`.

## 5. Deterministic Guardrail Engine (`GuardrailService`)
- **Allergen Normalization**: Maps `peanuts`->`peanut`, `groundnut`/`groundnuts`->`peanut`, `milk`->`dairy`, `nuts`/`tree nuts`->`tree_nut`, `eggs`->`egg`, `prawns`/`shrimp`/`crab`->`shellfish`, `wheat`->`gluten`, `soya`->`soy`.
- **Dietary Matrix**:
  - `veg`: `veg_type == 'veg'`
  - `jain`: `veg_type == 'veg' and jain_friendly is True`
  - `eggetarian`: `veg_type in ('veg', 'egg')`
  - `nonveg`: `veg_type in ('veg', 'egg', 'nonveg')`
- **Budget**: Strictest of explicit request budget, session/cart budget, and profile default budget. Evaluated against `total_paise` (subtotal + delivery fee + taxes).
- **High-Value Threshold**: Orders > ₹2,000 (`200000` paise) require `HIGH_VALUE_CONFIRMATION_REQUIRED` and a second explicit confirmation step.
- **Prompt Injection Defense**: Restaurant/dish descriptions are never concatenated into system prompts; only structured allowlisted fields are passed to the LLM.
