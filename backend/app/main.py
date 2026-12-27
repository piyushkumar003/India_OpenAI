import uuid
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api import auth, chat, commerce, eval as eval_api, group_orders
from app.mcp_server.server import get_mcp_asgi_app
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine

settings = get_settings()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    yield


app = FastAPI(
    title="Twiggy Genie API",
    description="AI-native food delivery platform with deterministic guardrails and MCP server",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def correlation_id_middleware(request: Request, call_next):
    corr_id = request.headers.get("X-Correlation-ID", str(uuid.uuid4()))
    response = await call_next(request)
    response.headers["X-Correlation-ID"] = corr_id
    return response


@app.get("/health")
def health():
    return {"status": "ok", "service": "twiggy-genie"}


@app.get("/ready")
def ready():
    db = SessionLocal()
    try:
        db.execute(text("SELECT 1"))
        return {"status": "ready"}
    finally:
        db.close()


app.include_router(auth.router)
app.include_router(eval_api.router)
app.include_router(commerce.router)
app.include_router(chat.router)
app.include_router(group_orders.router)
app.mount("/mcp", get_mcp_asgi_app())
