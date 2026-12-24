import time
import uuid
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.auth.security import create_access_token, hash_password
from app.core.database import get_db
from app.models import User, UserProfile
from app.schemas.auth import CITY_DEFAULTS, EvalTokenRequest, EvalTokenResponse

router = APIRouter(prefix="/api/eval", tags=["eval"])

# Simple in-memory sliding-window rate limiter: 120 requests per 60s per IP
_RATE_LIMIT_WINDOW = 60.0
_RATE_LIMIT_MAX = 120
_ip_hits: dict[str, deque[float]] = defaultdict(deque)


def _check_rate_limit(client_ip: str):
    now = time.monotonic()
    q = _ip_hits[client_ip]
    while q and now - q[0] > _RATE_LIMIT_WINDOW:
        q.popleft()
    if len(q) >= _RATE_LIMIT_MAX:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded for evaluation token creation",
        )
    q.append(now)


@router.post("/token", response_model=EvalTokenResponse)
def create_eval_token(
    req: EvalTokenRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    client_ip = request.client.host if request.client else "unknown"
    _check_rate_limit(client_ip)

    city_info = CITY_DEFAULTS.get(req.city, CITY_DEFAULTS["Bengaluru"])
    eval_id = str(uuid.uuid4())
    user = User(
        id=eval_id,
        name=f"Eval User {eval_id[:8]}",
        email=None,
        password_hash=hash_password(str(uuid.uuid4())),
        is_eval_user=True,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        city=req.city,
        delivery_address=city_info["address"],
        lat=city_info["lat"],
        lng=city_info["lng"],
        diet=req.diet,
        allergens=[a.strip().lower() for a in req.allergens if a.strip()],
        default_budget_paise=req.budget * 100 if req.budget else None,
        memory_enabled=False,
    )
    db.add(profile)
    db.commit()

    token = create_access_token(user.id, is_eval=True)
    return EvalTokenResponse(token=token)
