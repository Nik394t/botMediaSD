from __future__ import annotations

import base64
import hashlib
import secrets
from datetime import date, datetime, timedelta, timezone

from app.models.schemas import (
    AdminCreateUserRequest,
    AdminUpdateUserRequest,
    AuthUserDTO,
    RotationSlotDTO,
    RotationWeekDTO,
    SetHoldRequest,
    SetPartnerPartsRequest,
    SetPartnerRequest,
    SetRotationSlotRequest,
    UnassignedDecisionRequest,
    UserDTO,
)

POSITIONS = [
    "Презентер",
    "Трансляция",
    "Atem Mini (оператор)",
    "Свет",
    "Камера 1",
    "Камера 2",
]


class FirestoreRepository:
    def __init__(self, db):
        self.db = db

    @staticmethod
    def _int_or_none(value) -> int | None:
        if value is None:
            return None
        try:
            return int(value)
        except Exception:
            return None

    @staticmethod
    def _date_from_week_id(week_id: str) -> date:
        year_str, week_str = week_id.split("-")
        year, week = int(year_str), int(week_str)
        return date.fromisocalendar(year, week, 7)

    @staticmethod
    def _week_id_from_date(d: date) -> str:
        iso = d.isocalendar()
        return f"{iso.year}-{iso.week:02d}"

    def _previous_week_id(self, week_id: str) -> str:
        return self._week_id_from_date(self._date_from_week_id(week_id) - timedelta(days=7))

    def _slots_ref(self, week_id: str):
        return self.db.collection("rotations").document(week_id).collection("slots")

    def _active_users(self) -> list[UserDTO]:
        users = self.list_users()
        return [u for u in users if u.is_active and u.role != "sound"]

    def _slot_map(self, week_id: str) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for doc in self._slots_ref(week_id).stream():
            payload = doc.to_dict() or {}
            pos = str(payload.get("position") or doc.id)
            result[pos] = payload
        return result

    def _partner_map(self, week_id: str) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for doc in self.db.collection("partners").where("week_id", "==", week_id).stream():
            payload = doc.to_dict() or {}
            pos = payload.get("position")
            if pos:
                result[str(pos)] = payload
        return result

    def _hold_map(self) -> dict[str, dict]:
        result: dict[str, dict] = {}
        for doc in self.db.collection("holds").stream():
            payload = doc.to_dict() or {}
            pos = payload.get("position")
            if pos:
                result[str(pos)] = payload
        return result

    def list_users(self) -> list[UserDTO]:
        docs = self.db.collection("users").stream()
        result: list[UserDTO] = []
        for doc in docs:
            data = doc.to_dict() or {}
            result.append(
                UserDTO(
                    user_id=int(data.get("user_id", doc.id)),
                    username=data.get("username"),
                    full_name=data.get("full_name"),
                    login=data.get("login"),
                    role=data.get("role", "media"),
                    is_active=bool(data.get("is_active", True)),
                )
            )
        return sorted(result, key=lambda x: x.user_id)

    def get_rotation_week(self, week_id: str) -> RotationWeekDTO:
        slot_docs = self._slot_map(week_id)
        partner_docs = self._partner_map(week_id)
        hold_docs = self._hold_map()

        all_positions = set(slot_docs.keys()) | set(partner_docs.keys()) | set(hold_docs.keys()) | set(POSITIONS)
        slots: list[RotationSlotDTO] = []
        for pos in all_positions:
            slot_payload = slot_docs.get(pos, {})
            partner_payload = partner_docs.get(pos, {})
            hold_payload = hold_docs.get(pos, {})
            slots.append(
                RotationSlotDTO(
                    position=pos,
                    user_id=self._int_or_none(slot_payload.get("user_id")),
                    partner_user_id=self._int_or_none(partner_payload.get("user_id")),
                    hold_remaining=self._int_or_none(hold_payload.get("remaining")),
                    primary_part=partner_payload.get("primary_part"),
                    partner_part=partner_payload.get("partner_part"),
                )
            )

        position_order = {p: idx for idx, p in enumerate(POSITIONS)}
        slots.sort(key=lambda s: (position_order.get(s.position, 999), s.position))
        return RotationWeekDTO(week_id=week_id, slots=slots)

    def generate_rotation_week(self, week_id: str, changed_by: int | None = None) -> RotationWeekDTO:
        active_users = self._active_users()
        active_ids = sorted({u.user_id for u in active_users})
        active_set = set(active_ids)
        holds = self._hold_map()
        prev_week_id = self._previous_week_id(week_id)
        prev_slots = self._slot_map(prev_week_id)

        assigned: dict[str, int | None] = {}
        used_ids: set[int] = set()

        # 1) Fixed assignments by active holds.
        for pos in POSITIONS:
            hold = holds.get(pos, {})
            hold_uid = self._int_or_none(hold.get("user_id"))
            hold_remaining = self._int_or_none(hold.get("remaining")) or 0
            if hold_uid is None or hold_uid not in active_set or hold_remaining <= 0 or hold_uid in used_ids:
                continue
            assigned[pos] = hold_uid
            used_ids.add(hold_uid)

        # 2) Deterministic candidate queue with week-based offset.
        queue: list[int] = []
        if active_ids:
            try:
                _, week_str = week_id.split("-")
                offset = int(week_str) % len(active_ids)
            except Exception:
                offset = 0
            queue = active_ids[offset:] + active_ids[:offset]

        # 3) Fill remaining positions with users not used in this week.
        for pos in POSITIONS:
            if pos in assigned:
                continue
            available = [uid for uid in queue if uid not in used_ids]
            if not available:
                assigned[pos] = None
                continue
            prev_uid = self._int_or_none((prev_slots.get(pos) or {}).get("user_id"))
            chosen = next((uid for uid in available if uid != prev_uid), available[0])
            assigned[pos] = chosen
            used_ids.add(chosen)

        slots_ref = self._slots_ref(week_id)
        now = datetime.now(timezone.utc)
        for idx, pos in enumerate(POSITIONS):
            uid = assigned.get(pos)
            slots_ref.document(pos).set(
                {
                    "week_id": week_id,
                    "position": pos,
                    "user_id": uid,
                    "serving_order": idx + 1,
                    "changed_by": changed_by,
                    "updated_at": now,
                },
                merge=True,
            )

        # 4) Safety: partner cannot be same as main on same position.
        partner_by_pos = self._partner_map(week_id)
        for pos, payload in partner_by_pos.items():
            main_uid = self._int_or_none(assigned.get(pos))
            partner_uid = self._int_or_none(payload.get("user_id"))
            if main_uid is not None and partner_uid == main_uid:
                self.clear_partner(week_id=week_id, position=pos)

        return self.get_rotation_week(week_id)

    def set_rotation_slot(self, req: SetRotationSlotRequest) -> None:
        slots_ref = self._slots_ref(req.week_id)
        now = datetime.now(timezone.utc)

        # A user can occupy only one main position per week.
        for doc in slots_ref.where("user_id", "==", req.user_id).stream():
            if doc.id == req.position:
                continue
            doc.reference.set(
                {
                    "week_id": req.week_id,
                    "position": doc.id,
                    "user_id": None,
                    "updated_at": now,
                },
                merge=True,
            )

        slots_ref.document(req.position).set(
            {
                "week_id": req.week_id,
                "position": req.position,
                "user_id": req.user_id,
                "serving_order": req.serving_order,
                "changed_by": req.changed_by,
                "updated_at": now,
            },
            merge=True,
        )

        # Partner must differ from main.
        partner_ref = self.db.collection("partners").document(f"{req.week_id}_{req.position}")
        partner_doc = partner_ref.get()
        if partner_doc.exists:
            partner_payload = partner_doc.to_dict() or {}
            if self._int_or_none(partner_payload.get("user_id")) == req.user_id:
                partner_ref.delete()

        # Keep hold owner in sync with replaced main user.
        hold_ref = self.db.collection("holds").document(req.position)
        hold_doc = hold_ref.get()
        if hold_doc.exists:
            hold_payload = hold_doc.to_dict() or {}
            if (self._int_or_none(hold_payload.get("remaining")) or 0) > 0:
                hold_ref.set({"user_id": req.user_id, "updated_at": now}, merge=True)

    def clear_rotation_slot(self, week_id: str, position: str) -> None:
        self._slots_ref(week_id).document(position).set(
            {
                "week_id": week_id,
                "position": position,
                "user_id": None,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    def set_hold(self, req: SetHoldRequest) -> None:
        self.db.collection("holds").document(req.position).set(
            {
                "position": req.position,
                "user_id": req.user_id,
                "remaining": req.remaining,
                "set_by": req.set_by,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    def clear_hold(self, position: str) -> None:
        self.db.collection("holds").document(position).delete()

    def set_partner(self, req: SetPartnerRequest) -> None:
        main_doc = self._slots_ref(req.week_id).document(req.position).get()
        main_payload = main_doc.to_dict() or {}
        main_uid = self._int_or_none(main_payload.get("user_id"))
        if main_uid is not None and main_uid == req.user_id:
            raise ValueError("Нельзя назначить напарником основного служителя")

        # Partner can't already be assigned as main on another position this week.
        for doc in self._slots_ref(req.week_id).where("user_id", "==", req.user_id).stream():
            payload = doc.to_dict() or {}
            if str(payload.get("position") or doc.id) != req.position:
                raise ValueError("Этот пользователь уже назначен на другую позицию")

        doc_id = f"{req.week_id}_{req.position}"
        now = datetime.now(timezone.utc)
        existing = self.db.collection("partners").document(doc_id).get()
        existing_payload = existing.to_dict() if existing.exists else {}
        self.db.collection("partners").document(doc_id).set(
            {
                "week_id": req.week_id,
                "position": req.position,
                "user_id": req.user_id,
                "set_by": req.set_by,
                "primary_part": existing_payload.get("primary_part"),
                "partner_part": existing_payload.get("partner_part"),
                "updated_at": now,
            },
            merge=True,
        )

    def set_partner_parts(self, req: SetPartnerPartsRequest) -> None:
        if req.primary_part and req.partner_part and req.primary_part == req.partner_part:
            raise ValueError("Части служения у основного и напарника должны различаться")
        doc_id = f"{req.week_id}_{req.position}"
        doc_ref = self.db.collection("partners").document(doc_id)
        doc = doc_ref.get()
        if not doc.exists:
            raise ValueError("Сначала назначьте напарника")
        doc_ref.set(
            {
                "week_id": req.week_id,
                "position": req.position,
                "primary_part": req.primary_part,
                "partner_part": req.partner_part,
                "set_by": req.set_by,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    def clear_partner(self, week_id: str, position: str) -> None:
        doc_id = f"{week_id}_{position}"
        self.db.collection("partners").document(doc_id).delete()

    def upsert_unassigned_decision(self, req: UnassignedDecisionRequest) -> None:
        doc_id = f"{req.week_id}_{req.user_id}"
        self.db.collection("unassigned_decisions").document(doc_id).set(
            {
                "week_id": req.week_id,
                "user_id": req.user_id,
                "status": req.status,
                "position": req.position,
                "decided_by": req.decided_by,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    # ---------- Auth ----------

    def _users_ref(self):
        return self.db.collection("users")

    def _sessions_ref(self):
        return self.db.collection("auth_sessions")

    @staticmethod
    def _normalize_login(login: str) -> str:
        return login.strip().lower()

    @staticmethod
    def _token_hash(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _hash_password(password: str) -> str:
        iterations = 210_000
        salt = secrets.token_bytes(16)
        digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"

    @staticmethod
    def _verify_password(password: str, stored_hash: str | None) -> bool:
        if not stored_hash:
            return False
        try:
            algo, iters, salt_b64, digest_b64 = stored_hash.split("$", 3)
            if algo != "pbkdf2_sha256":
                return False
            salt = base64.b64decode(salt_b64.encode())
            expected = base64.b64decode(digest_b64.encode())
            actual = hashlib.pbkdf2_hmac(
                "sha256",
                password.encode("utf-8"),
                salt,
                int(iters),
            )
            return secrets.compare_digest(actual, expected)
        except Exception:
            return False

    def _next_user_id(self) -> int:
        max_id = 1000
        for doc in self._users_ref().stream():
            data = doc.to_dict() or {}
            uid = self._int_or_none(data.get("user_id"))
            if uid is None:
                uid = self._int_or_none(doc.id)
            if uid is not None and uid > max_id:
                max_id = uid
        return max_id + 1

    def _to_auth_user(self, data: dict) -> AuthUserDTO:
        uid = self._int_or_none(data.get("user_id"))
        if uid is None:
            raise ValueError("Invalid user_id in auth record")
        login = str(data.get("login") or "").strip()
        if not login:
            raise ValueError("Auth login is empty")
        return AuthUserDTO(
            user_id=uid,
            login=login,
            full_name=data.get("full_name"),
            username=data.get("username"),
            role=str(data.get("role") or "media"),
            is_active=bool(data.get("is_active", True)),
        )

    def get_auth_user_by_login(self, login: str) -> dict | None:
        login_lower = self._normalize_login(login)
        docs = self._users_ref().where("login_lower", "==", login_lower).limit(1).stream()
        for doc in docs:
            payload = doc.to_dict() or {}
            payload["user_id"] = self._int_or_none(payload.get("user_id")) or self._int_or_none(doc.id)
            return payload
        return None

    def get_auth_user_by_id(self, user_id: int) -> AuthUserDTO | None:
        doc = self._users_ref().document(str(user_id)).get()
        if not doc.exists:
            return None
        payload = doc.to_dict() or {}
        payload["user_id"] = self._int_or_none(payload.get("user_id")) or user_id
        if not payload.get("login"):
            return None
        return self._to_auth_user(payload)

    def create_session(self, user_id: int, days: int) -> str:
        token = secrets.token_urlsafe(48)
        token_hash = self._token_hash(token)
        now = datetime.now(timezone.utc)
        expires_at = now + timedelta(days=max(1, days))
        self._sessions_ref().document(token_hash).set(
            {
                "user_id": user_id,
                "token_hash": token_hash,
                "created_at": now,
                "expires_at": expires_at,
                "revoked": False,
            },
            merge=True,
        )
        return token

    def revoke_session(self, token: str) -> None:
        token_hash = self._token_hash(token)
        self._sessions_ref().document(token_hash).set(
            {
                "revoked": True,
                "updated_at": datetime.now(timezone.utc),
            },
            merge=True,
        )

    def resolve_session(self, token: str) -> AuthUserDTO | None:
        token_hash = self._token_hash(token)
        doc = self._sessions_ref().document(token_hash).get()
        if not doc.exists:
            return None
        payload = doc.to_dict() or {}
        if bool(payload.get("revoked", False)):
            return None

        expires_at = payload.get("expires_at")
        if isinstance(expires_at, datetime):
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=timezone.utc)
            if expires_at <= datetime.now(timezone.utc):
                return None

        user_id = self._int_or_none(payload.get("user_id"))
        if user_id is None:
            return None

        user = self.get_auth_user_by_id(user_id)
        if not user or not user.is_active:
            return None
        return user

    def authenticate(self, login: str, password: str, session_days: int) -> tuple[str, AuthUserDTO] | None:
        user_payload = self.get_auth_user_by_login(login)
        if not user_payload:
            return None
        if not bool(user_payload.get("is_active", True)):
            return None

        if not self._verify_password(password, user_payload.get("password_hash")):
            return None

        user = self._to_auth_user(user_payload)
        token = self.create_session(user.user_id, session_days)
        return token, user

    def list_auth_users(self) -> list[AuthUserDTO]:
        result: list[AuthUserDTO] = []
        for doc in self._users_ref().stream():
            payload = doc.to_dict() or {}
            payload["user_id"] = self._int_or_none(payload.get("user_id")) or self._int_or_none(doc.id)
            if not payload.get("login"):
                continue
            try:
                result.append(self._to_auth_user(payload))
            except ValueError:
                continue
        return sorted(result, key=lambda u: u.user_id)

    def create_auth_user(self, req: AdminCreateUserRequest) -> AuthUserDTO:
        normalized_login = self._normalize_login(req.login)
        existing = self.get_auth_user_by_login(normalized_login)
        if existing:
            raise ValueError("Логин уже используется")

        user_id = req.user_id or self._next_user_id()
        now = datetime.now(timezone.utc)
        payload = {
            "user_id": user_id,
            "login": req.login.strip(),
            "login_lower": normalized_login,
            "password_hash": self._hash_password(req.password),
            "full_name": req.full_name,
            "username": req.username,
            "role": req.role,
            "is_active": req.is_active,
            "updated_at": now,
            "created_at": now,
        }
        self._users_ref().document(str(user_id)).set(payload, merge=True)
        return self._to_auth_user(payload)

    def update_auth_user(self, user_id: int, req: AdminUpdateUserRequest) -> AuthUserDTO:
        doc_ref = self._users_ref().document(str(user_id))
        doc = doc_ref.get()
        if not doc.exists:
            raise ValueError("Пользователь не найден")

        current = doc.to_dict() or {}
        current["user_id"] = self._int_or_none(current.get("user_id")) or user_id
        if not current.get("login"):
            raise ValueError("У пользователя нет данных входа")

        update: dict = {"updated_at": datetime.now(timezone.utc)}
        if req.login is not None:
            normalized_login = self._normalize_login(req.login)
            existing = self.get_auth_user_by_login(normalized_login)
            if existing and int(existing.get("user_id")) != user_id:
                raise ValueError("Логин уже используется")
            update["login"] = req.login.strip()
            update["login_lower"] = normalized_login
        if req.password is not None:
            update["password_hash"] = self._hash_password(req.password)
        if req.full_name is not None:
            update["full_name"] = req.full_name
        if req.username is not None:
            update["username"] = req.username
        if req.role is not None:
            update["role"] = req.role
        if req.is_active is not None:
            update["is_active"] = req.is_active

        doc_ref.set(update, merge=True)

        merged = {**current, **update}
        return self._to_auth_user(merged)
