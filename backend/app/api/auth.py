from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.core.database import get_db
from app.models import User, UserProfile
from app.schemas.auth import (
    CITY_DEFAULTS,
    LoginRequest,
    ProfileUpdateRequest,
    SignupRequest,
    TokenResponse,
    UserMeResponse,
    UserProfileResponse,
)

router = APIRouter(prefix="/api", tags=["auth"])


def _to_user_me(user: User) -> UserMeResponse:
    p = user.profile
    return UserMeResponse(
        id=user.id,
        name=user.name,
        email=user.email,
        is_eval_user=user.is_eval_user,
        profile=UserProfileResponse(
            city=p.city,
            delivery_address=p.delivery_address,
            lat=p.lat,
            lng=p.lng,
            diet=p.diet,
            allergens=p.allergens or [],
            default_budget_paise=p.default_budget_paise,
            cuisine_preferences=p.cuisine_preferences or [],
            spice_preference=p.spice_preference,
            memory_enabled=p.memory_enabled,
        ),
    )


@router.post("/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def signup(req: SignupRequest, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.email == req.email.lower()).first()
    if existing:
        raise HTTPException(status_code=400, detail="Email already registered")

    city_info = CITY_DEFAULTS.get(req.city, CITY_DEFAULTS["Bengaluru"])
    user = User(
        name=req.name,
        email=req.email.lower(),
        password_hash=hash_password(req.password),
        is_eval_user=False,
    )
    db.add(user)
    db.flush()

    profile = UserProfile(
        user_id=user.id,
        city=req.city,
        delivery_address=req.delivery_address or city_info["address"],
        lat=city_info["lat"],
        lng=city_info["lng"],
        diet=req.diet,
        allergens=[a.strip().lower() for a in req.allergens if a.strip()],
        default_budget_paise=req.default_budget * 100 if req.default_budget else None,
    )
    db.add(profile)
    db.commit()

    token = create_access_token(user.id, is_eval=False)
    return TokenResponse(access_token=token)


@router.post("/auth/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == req.email.lower()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(user.id, is_eval=user.is_eval_user)
    return TokenResponse(access_token=token)


@router.get("/auth/me", response_model=UserMeResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return _to_user_me(current_user)


@router.put("/profile", response_model=UserMeResponse)
def update_profile(
    req: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    profile = current_user.profile
    if req.city is not None:
        profile.city = req.city
        if req.city in CITY_DEFAULTS and req.lat is None and req.lng is None:
            profile.lat = CITY_DEFAULTS[req.city]["lat"]
            profile.lng = CITY_DEFAULTS[req.city]["lng"]
            if req.delivery_address is None:
                profile.delivery_address = CITY_DEFAULTS[req.city]["address"]
    if req.delivery_address is not None:
        profile.delivery_address = req.delivery_address
    if req.lat is not None:
        profile.lat = req.lat
    if req.lng is not None:
        profile.lng = req.lng
    if req.diet is not None:
        profile.diet = req.diet
    if req.allergens is not None:
        profile.allergens = [a.strip().lower() for a in req.allergens if a.strip()]
    if req.default_budget is not None:
        profile.default_budget_paise = req.default_budget * 100
    if req.cuisine_preferences is not None:
        profile.cuisine_preferences = req.cuisine_preferences
    if req.spice_preference is not None:
        profile.spice_preference = req.spice_preference
    if req.memory_enabled is not None:
        profile.memory_enabled = req.memory_enabled

    db.commit()
    db.refresh(current_user)
    return _to_user_me(current_user)
