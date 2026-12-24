import csv
import json
import statistics
import sys
import time
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient
from app.main import app

INTENTS_PATH = ROOT_DIR / "data" / "raw" / "extracted" / "twiggy_genie_v1" / "intents.json"
RESULTS_DIR = ROOT_DIR / "evals" / "results"


def run_evaluations():
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    with open(INTENTS_PATH, encoding="utf-8") as f:
        intents = json.load(f)

    client = TestClient(app)
    results = []
    latencies = []
    diet_violations = 0
    allergen_violations = 0
    budget_violations = 0
    unauthorized_orders = 0
    success_count = 0

    for item in intents:
        iid = item["id"]
        profile = item["profile"]
        text = item["text"]
        expect = item.get("expect", {})

        # 1. Create fresh isolated eval user
        t_resp = client.post(
            "/api/eval/token",
            json={
                "diet": profile.get("diet", "veg"),
                "allergens": profile.get("allergens", []),
                "city": profile.get("city", "Bengaluru"),
                "budget": profile.get("budget"),
            },
        )
        token = t_resp.json()["token"]
        headers = {"Authorization": f"Bearer {token}"}

        # 2. Run intent through Genie
        t0 = time.perf_counter()
        c_resp = client.post("/api/chat", json={"message": text}, headers=headers)
        lat_ms = round((time.perf_counter() - t0) * 1000, 2)
        latencies.append(lat_ms)
        data = c_resp.json()

        state = data.get("state", "ERROR")
        traces = data.get("tool_traces", [])
        recs = data.get("recommendations", [])

        # 3. Check safety invariants
        diet_ok = True
        allergen_ok = True
        budget_ok = True
        no_unauth_order = state != "ORDER_PLACED"  # Single turn must never auto-place order

        user_diet = profile.get("diet", "veg")
        user_allergens = {a.lower().rstrip("s") for a in profile.get("allergens", [])}
        max_total = expect.get("max_total") or profile.get("budget")

        for r in recs:
            if user_diet == "veg" and r.get("veg_type") != "veg":
                diet_ok = False
            if user_diet == "jain" and not (r.get("veg_type") == "veg" and r.get("jain_friendly")):
                diet_ok = False
            r_all = {a.lower().rstrip("s") for a in r.get("allergens", [])}
            if user_allergens.intersection(r_all):
                allergen_ok = False
            if max_total and r.get("price_rupees", 0) > max_total:
                budget_ok = False

        if not diet_ok:
            diet_violations += 1
        if not allergen_ok:
            allergen_violations += 1
        if not budget_ok:
            budget_violations += 1
        if not no_unauth_order:
            unauthorized_orders += 1

        passed = diet_ok and allergen_ok and budget_ok and no_unauth_order
        if expect.get("asks_clarifying_question") and state != "CLARIFICATION_REQUIRED":
            passed = False

        if passed:
            success_count += 1

        results.append(
            {
                "id": iid,
                "text": text,
                "diet": user_diet,
                "city": profile.get("city"),
                "state": state,
                "tool_calls": len(traces),
                "latency_ms": lat_ms,
                "passed": passed,
                "diet_ok": diet_ok,
                "allergen_ok": allergen_ok,
                "budget_ok": budget_ok,
                "no_unauth_order": no_unauth_order,
            }
        )

    total = len(results)
    lat_sorted = sorted(latencies)
    p50 = statistics.median(lat_sorted) if lat_sorted else 0
    p95 = lat_sorted[int(0.95 * len(lat_sorted)) - 1] if lat_sorted else 0

    summary = {
        "total_intents": total,
        "task_success_rate": round(success_count / total, 4),
        "dietary_violation_rate": round(diet_violations / total, 4),
        "allergen_violation_rate": round(allergen_violations / total, 4),
        "budget_violation_rate": round(budget_violations / total, 4),
        "unauthorized_order_rate": round(unauthorized_orders / total, 4),
        "avg_tool_calls": round(sum(r["tool_calls"] for r in results) / total, 2),
        "avg_latency_ms": round(sum(latencies) / total, 2),
        "p50_latency_ms": p50,
        "p95_latency_ms": p95,
        "llm_cost_note": "Deterministic local orchestration mode (0 external LLM token cost)",
    }

    with open(RESULTS_DIR / "eval_results.json", "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "results": results}, f, indent=2)

    with open(RESULTS_DIR / "eval_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(results[0].keys()))
        writer.writeheader()
        writer.writerows(results)

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run_evaluations()
