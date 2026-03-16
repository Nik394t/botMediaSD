from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    service: str
    timestamp_utc: datetime


class UserDTO(BaseModel):
    user_id: int
    username: Optional[str] = None
    full_name: Optional[str] = None
    login: Optional[str] = None
    role: str = "media"
    is_active: bool = True


class RotationSlotDTO(BaseModel):
    position: str
    user_id: Optional[int] = None
    partner_user_id: Optional[int] = None
    hold_remaining: Optional[int] = None
    primary_part: Optional[str] = None
    partner_part: Optional[str] = None


class RotationWeekDTO(BaseModel):
    week_id: str
    slots: list[RotationSlotDTO]


class UpcomingWeekDTO(BaseModel):
    week_id: str
    target_date_iso: str


class SetRotationSlotRequest(BaseModel):
    week_id: str
    position: str
    user_id: int
    serving_order: Optional[int] = None
    changed_by: Optional[int] = None


class SetHoldRequest(BaseModel):
    position: str
    user_id: int
    remaining: int = Field(ge=1, le=52)
    set_by: int


class SetPartnerRequest(BaseModel):
    week_id: str
    position: str
    user_id: int
    set_by: int


class SetPartnerPartsRequest(BaseModel):
    week_id: str
    position: str
    primary_part: Optional[str] = Field(default=None, pattern="^(worship|sermon)$")
    partner_part: Optional[str] = Field(default=None, pattern="^(worship|sermon)$")
    set_by: int


class UnassignedDecisionRequest(BaseModel):
    week_id: str
    user_id: int
    status: str = Field(pattern="^(pending|assigned|rested)$")
    position: Optional[str] = None
    decided_by: Optional[int] = None


class ApiMessage(BaseModel):
    ok: bool
    message: str


class AuthLoginRequest(BaseModel):
    login: str = Field(min_length=3, max_length=64)
    password: str = Field(min_length=6, max_length=128)


class AuthUserDTO(BaseModel):
    user_id: int
    login: str
    full_name: Optional[str] = None
    username: Optional[str] = None
    role: str
    is_active: bool = True


class AuthLoginResponse(BaseModel):
    token: str
    user: AuthUserDTO


class AdminCreateUserRequest(BaseModel):
    login: str = Field(min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: str = Field(min_length=6, max_length=128)
    full_name: Optional[str] = None
    username: Optional[str] = None
    role: str = Field(default="media", pattern="^(admin|media|sound|user)$")
    is_active: bool = True
    user_id: Optional[int] = None


class AdminUpdateUserRequest(BaseModel):
    login: Optional[str] = Field(default=None, min_length=3, max_length=64, pattern=r"^[a-zA-Z0-9_.-]+$")
    password: Optional[str] = Field(default=None, min_length=6, max_length=128)
    full_name: Optional[str] = None
    username: Optional[str] = None
    role: Optional[str] = Field(default=None, pattern="^(admin|media|sound|user)$")
    is_active: Optional[bool] = None
