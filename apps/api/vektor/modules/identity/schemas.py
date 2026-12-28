import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Locale = Literal["en", "de", "ru"]
EducationLevel = Literal["school", "university", "vocational", "professional", "independent"]


def _password(value: str) -> str:
    if len(value) < 10:
        raise ValueError("password_too_short")
    if len(value) > 200:
        raise ValueError("password_too_long")
    return value


class RegisterIn(BaseModel):
    email: EmailStr
    password: str
    display_name: str = Field(min_length=1, max_length=80)
    interface_locale: Locale = "en"
    accept_terms: bool
    accept_privacy: bool
    confirm_age: bool
    accept_cookies: bool = False
    invite: str | None = Field(default=None, max_length=100)

    check_password = field_validator("password")(_password)

    @field_validator("display_name")
    @classmethod
    def strip_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("empty")
        return value


class CodeIn(BaseModel):
    challenge: uuid.UUID
    code: str = Field(min_length=6, max_length=6, pattern=r"^[0-9]{6}$")


class ResendIn(BaseModel):
    challenge: uuid.UUID


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class ProfileOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    display_name: str
    interface_locale: Locale
    learning_locale: str | None
    education_level: EducationLevel | None
    goal_text: str | None


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime
    profile: ProfileOut
    is_admin: bool = False


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    interface_locale: Locale | None = None
    learning_locale: str | None = Field(default=None, max_length=10)
    education_level: EducationLevel | None = None
    goal_text: str | None = Field(default=None, max_length=500)


class PasswordIn(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str

    check_password = field_validator("new_password")(_password)


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=200)


class SessionOut(BaseModel):
    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    current: bool
