from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agent.genie_agent import run_genie_turn
from app.agent.mcp_client import AuthenticatedMCPClient
from app.auth.security import get_current_user
from app.core.database import get_db
from app.models import Conversation, ConversationMessage, User

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    message: str
    conversation_id: Optional[str] = None


@router.post("/chat")
async def chat(
    req: ChatRequest,
    authorization: str = Header(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    from app.main import app as fastapi_app

    token = authorization.replace("Bearer ", "").strip()
    if req.conversation_id:
        conv = (
            db.query(Conversation)
            .filter(Conversation.id == req.conversation_id, Conversation.user_id == current_user.id)
            .first()
        )
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found")
    else:
        conv = Conversation(user_id=current_user.id, title=req.message[:60])
        db.add(conv)
        db.flush()

    # Load last assistant metadata for multi-turn state
    last_recs = None
    pending_conf = None
    pending_hv = False
    for m in reversed(conv.messages):
        if m.role == "assistant" and m.metadata_json:
            last_recs = m.metadata_json.get("recommendations", last_recs)
            pending_conf = m.metadata_json.get("confirmation_id", pending_conf)
            pending_hv = m.metadata_json.get("high_value_pending", pending_hv)
            break

    db.add(ConversationMessage(conversation_id=conv.id, role="user", content=req.message))
    db.commit()

    mcp_client = AuthenticatedMCPClient(base_url="http://testserver", token=token, asgi_app=fastapi_app)
    result = await run_genie_turn(
        user_message=req.message,
        mcp_client=mcp_client,
        last_recommendations=last_recs,
        pending_confirmation_id=pending_conf,
        pending_high_value=pending_hv,
    )

    conv.state = result["state"]
    db.add(
        ConversationMessage(
            conversation_id=conv.id,
            role="assistant",
            content=result["reply"],
            metadata_json=result,
        )
    )
    db.commit()

    return {"conversation_id": conv.id, **result}


@router.get("/conversations")
def list_conversations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    convs = (
        db.query(Conversation)
        .filter(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
        .all()
    )
    return {
        "conversations": [
            {"id": c.id, "title": c.title, "state": c.state, "updated_at": c.updated_at.isoformat()}
            for c in convs
        ]
    }
