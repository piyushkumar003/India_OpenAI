import secrets
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.security import get_current_user
from app.models import User

router = APIRouter(prefix="/api/group-orders", tags=["group-orders"])

# In-memory group order store (keyed by invite_token)
_GROUP_ORDERS: Dict[str, dict] = {}


class CreateGroupOrderRequest(BaseModel):
    title: str = "Team Lunch"
    invited_usernames: List[str] = Field(default_factory=list)


class AddGroupItemRequest(BaseModel):
    participant_name: str
    dish_id: str
    dish_name: str
    price_rupees: int
    quantity: int = Field(default=1, gt=0)


@router.post("")
def create_group_order(req: CreateGroupOrderRequest, current_user: User = Depends(get_current_user)):
    token = f"grp_{secrets.token_urlsafe(12)}"
    _GROUP_ORDERS[token] = {
        "invite_token": token,
        "title": req.title,
        "host_user_id": current_user.id,
        "host_name": current_user.name,
        "invited_usernames": req.invited_usernames,
        "items": [],
        "status": "OPEN",
    }
    return _GROUP_ORDERS[token]


@router.get("/{invite_token}")
def get_group_order(invite_token: str):
    grp = _GROUP_ORDERS.get(invite_token)
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    return grp


@router.post("/{invite_token}/items")
def add_group_item(invite_token: str, req: AddGroupItemRequest):
    grp = _GROUP_ORDERS.get(invite_token)
    if not grp:
        raise HTTPException(status_code=404, detail="Group order not found")
    if grp["status"] != "OPEN":
        raise HTTPException(status_code=400, detail="Group order is closed")
    grp["items"].append(req.model_dump())
    return grp
