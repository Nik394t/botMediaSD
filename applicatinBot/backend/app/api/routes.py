from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from functools import lru_cache

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel

from app.core.config import get_settings
from app.models.schemas import (
    AdminCreateUserRequest,
    AdminUpdateUserRequest,
    ApiMessage,
    AuthLoginRequest,
    AuthLoginResponse,
    AuthUserDTO,
    HealthResponse,
    RotationWeekDTO,
    SetHoldRequest,
    SetPartnerPartsRequest,
    SetPartnerRequest,
    SetRotationSlotRequest,
    UnassignedDecisionRequest,
    UpcomingWeekDTO,
    UserDTO,
)
from app.repositories.firestore_repo import FirestoreRepository
from app.services.firebase_client import FirebaseClient

router = APIRouter(prefix="/v1", tags=["v1"])


class AccessContext(BaseModel):
    is_api_key: bool = False
    user: AuthUserDTO | None = None

    @property
    def user_id(self) -> int | None:
        return self.user.user_id if self.user else None

    @property
    def is_admin(self) -> bool:
        return bool(self.user and self.user.role == "admin")


@lru_cache
def _firebase_client() -> FirebaseClient:
    settings = get_settings()
    return FirebaseClient(project_id=settings.firebase_project_id or None)


def _repo() -> FirestoreRepository:
    return FirestoreRepository(_firebase_client().db)


def _upcoming_sunday(d: date | None = None) -> date:
    d = d or datetime.now(timezone.utc).date()
    days_ahead = (6 - d.weekday()) % 7
    return d + timedelta(days=days_ahead)


def _week_id_from_date(d: date) -> str:
    iso = d.isocalendar()
    return f"{iso.year}-{iso.week:02d}"


def _parse_bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    value = authorization.strip()
    if not value:
        return None
    parts = value.split(" ", 1)
    if len(parts) != 2:
        return None
    if parts[0].lower() != "bearer":
        return None
    token = parts[1].strip()
    return token or None


def require_access(
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
) -> AccessContext:
    settings = get_settings()
    if settings.backend_api_key and x_api_key == settings.backend_api_key:
        return AccessContext(is_api_key=True, user=None)

    token = _parse_bearer_token(authorization)
    if token:
        user = _repo().resolve_session(token)
        if user:
            return AccessContext(is_api_key=False, user=user)

    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unauthorized")


def require_token_user(
    authorization: str | None = Header(default=None),
) -> AccessContext:
    token = _parse_bearer_token(authorization)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    user = _repo().resolve_session(token)
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return AccessContext(is_api_key=False, user=user)


def require_admin_or_api_key(ctx: AccessContext = Depends(require_access)) -> AccessContext:
    if ctx.is_api_key or ctx.is_admin:
        return ctx
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin access required")


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(
        status="ok",
        service=settings.app_name,
        timestamp_utc=datetime.now(timezone.utc),
    )


@router.post("/auth/login", response_model=AuthLoginResponse)
def auth_login(payload: AuthLoginRequest) -> AuthLoginResponse:
    settings = get_settings()
    auth_result = _repo().authenticate(
        login=payload.login,
        password=payload.password,
        session_days=settings.auth_session_days,
    )
    if not auth_result:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Неверный логин или пароль")
    token, user = auth_result
    return AuthLoginResponse(token=token, user=user)


@router.get("/auth/me", response_model=AuthUserDTO)
def auth_me(ctx: AccessContext = Depends(require_token_user)) -> AuthUserDTO:
    if not ctx.user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid session")
    return ctx.user


@router.post("/auth/logout", response_model=ApiMessage)
def auth_logout(
    ctx: AccessContext = Depends(require_token_user),
    authorization: str | None = Header(default=None),
) -> ApiMessage:
    _ = ctx
    token = _parse_bearer_token(authorization)
    if token:
        _repo().revoke_session(token)
    return ApiMessage(ok=True, message="Logged out")


@router.get("/admin/users", response_model=list[AuthUserDTO])
def admin_list_users(_: AccessContext = Depends(require_admin_or_api_key)) -> list[AuthUserDTO]:
    return _repo().list_auth_users()


@router.post("/admin/users", response_model=AuthUserDTO)
def admin_create_user(
    payload: AdminCreateUserRequest,
    _: AccessContext = Depends(require_admin_or_api_key),
) -> AuthUserDTO:
    try:
        return _repo().create_auth_user(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.patch("/admin/users/{user_id}", response_model=AuthUserDTO)
def admin_update_user(
    user_id: int,
    payload: AdminUpdateUserRequest,
    _: AccessContext = Depends(require_admin_or_api_key),
) -> AuthUserDTO:
    try:
        return _repo().update_auth_user(user_id=user_id, req=payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("/users", response_model=list[UserDTO], dependencies=[Depends(require_access)])
def list_users() -> list[UserDTO]:
    return _repo().list_users()


@router.get("/weeks/upcoming", response_model=UpcomingWeekDTO, dependencies=[Depends(require_access)])
def upcoming_week() -> UpcomingWeekDTO:
    target = _upcoming_sunday()
    return UpcomingWeekDTO(week_id=_week_id_from_date(target), target_date_iso=target.isoformat())


@router.get("/rotations/{week_id}", response_model=RotationWeekDTO, dependencies=[Depends(require_access)])
def get_rotation(week_id: str) -> RotationWeekDTO:
    return _repo().get_rotation_week(week_id)


@router.post("/rotations/{week_id}/generate", response_model=RotationWeekDTO)
def generate_rotation(
    week_id: str,
    changed_by: int | None = None,
    ctx: AccessContext = Depends(require_access),
) -> RotationWeekDTO:
    effective_changed_by = changed_by if changed_by is not None else ctx.user_id
    return _repo().generate_rotation_week(week_id=week_id, changed_by=effective_changed_by)


@router.post("/rotations/slot", response_model=ApiMessage)
def set_rotation_slot(
    payload: SetRotationSlotRequest,
    ctx: AccessContext = Depends(require_access),
) -> ApiMessage:
    if payload.changed_by is None and ctx.user_id is not None:
        payload.changed_by = ctx.user_id
    try:
        _repo().set_rotation_slot(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ApiMessage(ok=True, message="Rotation slot updated")


@router.delete("/rotations/{week_id}/slots/{position}", response_model=ApiMessage, dependencies=[Depends(require_access)])
def clear_rotation_slot(week_id: str, position: str) -> ApiMessage:
    _repo().clear_rotation_slot(week_id, position)
    return ApiMessage(ok=True, message="Rotation slot cleared")


@router.post("/holds", response_model=ApiMessage)
def set_hold(payload: SetHoldRequest, ctx: AccessContext = Depends(require_access)) -> ApiMessage:
    if payload.set_by <= 0 and ctx.user_id is not None:
        payload.set_by = ctx.user_id
    _repo().set_hold(payload)
    return ApiMessage(ok=True, message="Hold updated")


@router.delete("/holds/{position}", response_model=ApiMessage, dependencies=[Depends(require_access)])
def clear_hold(position: str) -> ApiMessage:
    _repo().clear_hold(position)
    return ApiMessage(ok=True, message="Hold cleared")


@router.post("/partners", response_model=ApiMessage)
def set_partner(payload: SetPartnerRequest, ctx: AccessContext = Depends(require_access)) -> ApiMessage:
    if payload.set_by <= 0 and ctx.user_id is not None:
        payload.set_by = ctx.user_id
    try:
        _repo().set_partner(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ApiMessage(ok=True, message="Partner updated")


@router.post("/partners/parts", response_model=ApiMessage)
def set_partner_parts(payload: SetPartnerPartsRequest, ctx: AccessContext = Depends(require_access)) -> ApiMessage:
    if payload.set_by <= 0 and ctx.user_id is not None:
        payload.set_by = ctx.user_id
    try:
        _repo().set_partner_parts(payload)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return ApiMessage(ok=True, message="Partner parts updated")


@router.delete("/partners/{week_id}/{position}", response_model=ApiMessage, dependencies=[Depends(require_access)])
def clear_partner(week_id: str, position: str) -> ApiMessage:
    _repo().clear_partner(week_id, position)
    return ApiMessage(ok=True, message="Partner cleared")


@router.post("/unassigned-decisions", response_model=ApiMessage, dependencies=[Depends(require_access)])
def set_unassigned_decision(payload: UnassignedDecisionRequest) -> ApiMessage:
    _repo().upsert_unassigned_decision(payload)
    return ApiMessage(ok=True, message="Decision updated")
