import asyncio
from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models import Order, OrderStatusHistory

settings = get_settings()

LIFECYCLE_STAGES = [
    ("ACCEPTED", "Restaurant accepted your order"),
    ("PREPARING", "Chef is preparing your food"),
    ("OUT_FOR_DELIVERY", "Delivery partner is on the way"),
    ("DELIVERED", "Order delivered (simulated)"),
]


async def simulate_order_lifecycle(order_id: str):
    """Advances an order through simulated lifecycle stages in PostgreSQL/SQLite."""
    for stage, note in LIFECYCLE_STAGES:
        await asyncio.sleep(settings.ORDER_STAGE_DURATION_SECONDS)
        db = SessionLocal()
        try:
            order = db.query(Order).filter(Order.id == order_id).first()
            if not order or order.status in ("CANCELLED", "DELIVERED"):
                break
            order.status = stage
            db.add(OrderStatusHistory(order_id=order.id, status=stage, note=note))
            db.commit()
        finally:
            db.close()
