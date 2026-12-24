from typing import List, Literal, Optional
from pydantic import BaseModel, EmailStr, Field

DietType = Literal["veg", "jain", "eggetarian", "nonveg"]

CITY_DEFAULTS = {
    "Bengaluru": {"address": "MG Road, Bengaluru", "lat": 12.9716, "lng": 77.5946},
    "Mumbai": {"address": "Bandra West, Mumbai", "lat": 19.0596, "lng": 72.8295},
    "Delhi": {"address": "Connaught Place, New Delhi", "lat": 28.6315, "lng": 77.2167},
    "Hyderabad": {"address": "Banjara Hills, Hyderabad", "lat": 17.4156, "lng": 78.4347},
    "Chennai": {"address": "T. Nagar, Chennai", "lat": 13.0418, "lng": 80.2341},
    "Pune": {"address": "Koregaon Park, Pune", "lat": 18.5362, "lng": 73.8940},
}


class SignupRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=6, max_length=128)
    city: str = Field(default="Bengaluru")
    delivery_address: Optional[str] = None
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    default_budget: Optional[int] = Field(default=None, gt=0)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class EvalTokenRequest(BaseModel):
    diet: DietType = "veg"
    allergens: List[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    budget: Optional[int] = Field(default=None, gt=0)


class EvalTokenResponse(BaseModel):
    token: str


class ProfileUpdateRequest(BaseModel):
    city: Optional[str] = None
    delivery_address: Optional[str] = None
    lat: Optional[float] = None
    lng: Optional[float] = None
    diet: Optional[DietType] = None
    allergens: Optional[List[str]] = None
    default_budget: Optional[int] = Field(default=None, gt=0)
    cuisine_preferences: Optional[List[str]] = None
    spice_preference: Optional[int] = Field(default=None, ge=0, le=5)
    memory_enabled: Optional[bool] = None


class UserProfileResponse(BaseModel):
    city: str
    delivery_address: str
    lat: Optional[float]
    lng: Optional[float]
    diet: str
    allergens: List[str]
    default_budget_paise: Optional[int]
    cuisine_preferences: List[str]
    spice_preference: Optional[int]
    memory_enabled: bool


class UserMeResponse(BaseModel):
    id: str
    name: str
    email: Optional[str]
    is_eval_user: bool
    profile: UserProfileResponse
