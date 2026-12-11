from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from app.auth.model import Role


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8, description="Password must be at least 8 characters")
    role: Role = Field(default=Role.RESEARCHER)
    firm_id: str = Field(default="firm_default", min_length=2, max_length=64)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserResponse(BaseModel):
    id: int
    email: EmailStr
    role: Role
    firm_id: str = "firm_default"
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
