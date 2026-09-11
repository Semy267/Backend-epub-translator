import uuid
from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr, field_validator


class UserBase(BaseModel):
    email: EmailStr
    full_name: str | None = None


class UserCreate(UserBase):
    password: str

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password harus memiliki panjang minimal 8 karakter")
        if len(v) > 128:
            raise ValueError("Password melebihi batas maksimal 128 karakter")
        if not any(c.isupper() for c in v):
            raise ValueError("Password harus mengandung setidaknya satu huruf besar (uppercase)")
        if not any(c.islower() for c in v):
            raise ValueError("Password harus mengandung setidaknya satu huruf kecil (lowercase)")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password harus mengandung setidaknya satu angka")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class UserResponse(UserBase):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    is_active: bool
    role: str = "SUPERADMIN"
    is_anonymous: bool = False
    created_at: datetime
    updated_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
