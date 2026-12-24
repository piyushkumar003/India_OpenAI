# Twiggy Genie — Architecture

## Why Transaction Safety Belongs in Deterministic Backend Code
LLMs are probabilistic and susceptible to prompt injection (e.g., malicious restaurant descriptions). Therefore, `GuardrailService` in `backend/app/guardrails/guardrail_service.py` is the single source of truth for:
1. **Dietary & Allergen Enforcement**: Hard-filtered before ranking and re-validated on `add_to_cart`, `preview_order`, and `place_order`.
2. **Budget Enforcement**: Evaluated in integer paise against `total_paise` (subtotal + delivery fee + 5% GST).
3. **Confirmation Security**: Cryptographically random `confirmation_id` bound to `user_id`, `cart_version`, `cart_hash`, and 5-minute TTL. Orders > ₹2,000 require `HIGH_VALUE_CONFIRMATION_REQUIRED`.
4. **User Isolation**: `user_id` is derived exclusively from the validated JWT Bearer token, never from LLM/tool arguments.
