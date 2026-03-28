import asyncio
import json
import os
import random
import itertools
import re
from datetime import datetime, time, timedelta, date
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import (
    Column, Integer, String, Boolean, TIMESTAMP, Date, create_engine, Text
)
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import OperationalError
from sqlalchemy.sql import func
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.ext import (
    Application, ApplicationBuilder, CommandHandler, ContextTypes,
    MessageHandler, filters, CallbackContext, CallbackQueryHandler, ConversationHandler
)
from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CONFIG_DIR = BASE_DIR / "config"
DB_PATH = Path(os.getenv("DB_PATH", str(DATA_DIR / "user_data.db")))
BIRTHDAYS_PATH = CONFIG_DIR / "birthdays.json"
EXTRA_TRAINING_PATH = CONFIG_DIR / "extra_training.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
BOT_TOKEN = os.getenv("BOT_TOKEN")
TIMEZONE = os.getenv("TZ", "Europe/Moscow")
AUTO_END_DAY = int(os.getenv("AUTO_END_DAY", "6"))  # 0=Mon ... 6=Sun
AUTO_END_TIME = os.getenv("AUTO_END_TIME", "15:00")
ALLOW_ADMIN_ASSIGNMENTS = os.getenv("ALLOW_ADMIN_ASSIGNMENTS", "0").lower() in {"1", "true", "yes", "y"}

POSITIONS = [
    "Презентер",                # ProPresenter
    "Трансляция",               # OBS / онлайн‑трансляция
    "Atem Mini (оператор)",     # видеомикшер / переключение планов
    "Свет",                     # Sunlite
    "Камера 1",
    "Камера 2",
]

SLOTS_PER_WEEK = len(POSITIONS)

SERVICE_PART_WORSHIP = "worship"
SERVICE_PART_SERMON = "sermon"
SERVICE_PART_LABELS = {
    SERVICE_PART_WORSHIP: "Прославление",
    SERVICE_PART_SERMON: "Проповедь",
}
SERVICE_PART_TEXT = {
    SERVICE_PART_WORSHIP: "в первой половине служения на прославлении",
    SERVICE_PART_SERMON: "во второй половине служения на проповеди",
}

DEFAULT_NOTIFICATION_DAYS = "1,3"  # Monday, Wednesday
DEFAULT_NOTIFICATION_TIME = "12:00"

BIRTHDAY_TEXT_MALE = (
    "Дорогой {name}! Твой медиа‑помощник поздравляет с днём рождения. "
    "Пусть Господь укрепляет и ведёт тебя. (Чис. 6:24) 🙏"
)
BIRTHDAY_TEXT_FEMALE = (
    "Дорогая {name}! Твой медиа‑помощник поздравляет с днём рождения. "
    "Пусть Господь наполняет миром и радостью. (Чис. 6:24) 🙏"
)
BIRTHDAY_MESSAGES = [
    {"id": "m1", "text": "{name}! Господь да укрепит тебя. (Пс. 26:1)\n\n— Медиа бот"},
    {"id": "m2", "text": "{name}! Доверься Господу. (Притч. 3:5)\n\n— Медиа бот"},
    {"id": "m3", "text": "{name}! Служи Господу с радостью. (Пс. 99:2)\n\n— Медиа бот"},
    {"id": "m4", "text": "{name}! Господь мира да даст тебе мир. (2 Фес. 3:16)\n\n— Медиа бот"},
    {"id": "m5", "text": "{name}! Господь — пастырь твой. (Пс. 22:1)\n\n— Медиа бот"},
    {"id": "m6", "text": "{name}! Обновятся в силе. (Ис. 40:31)\n\n— Медиа бот"},
    {"id": "m7", "text": "{name}! Радуйся в Господе всегда. (Флп. 4:4)\n\n— Медиа бот"},
    {"id": "m8", "text": "{name}! Укрепи стопы мои на путях Твоих. (Пс. 16:5)\n\n— Медиа бот"},
    {"id": "m9", "text": "{name}! Начало мудрости — страх Господень. (Притч. 9:10)\n\n— Медиа бот"},
    {"id": "m10", "text": "{name}! Мир Божий да соблюдёт сердца ваши. (Флп. 4:7)\n\n— Медиа бот"},
    {"id": "m11", "text": "{name}! Свет лица Твоего над нами. (Пс. 4:7)\n\n— Медиа бот"},
    {"id": "m12", "text": "{name}! Любовь Божия излилась в сердца наши. (Рим. 5:5)\n\n— Медиа бот"},
    {"id": "m13", "text": "{name}! Не ослабеем, делая добро. (Гал. 6:9)\n\n— Медиа бот"},
    {"id": "m14", "text": "{name}! Блаженны чистые сердцем. (Мф. 5:8)\n\n— Медиа бот"},
    {"id": "m15", "text": "{name}! Утешайте друг друга. (1 Фес. 5:11)\n\n— Медиа бот"},
    {"id": "m16", "text": "{name}! Я научу тебя и буду руководить. (Пс. 31:8)\n\n— Медиа бот"},
    {"id": "m17", "text": "{name}! Господь — твердыня моя. (Пс. 17:3)\n\n— Медиа бот"},
    {"id": "m18", "text": "{name}! Труд ваш не тщетен. (1 Кор. 15:58)\n\n— Медиа бот"},
    {"id": "m19", "text": "{name}! Бог надежды да исполнит вас. (Рим. 15:13)\n\n— Медиа бот"},
    {"id": "m20", "text": "{name}! Он сохранит тебя от всякого зла. (Пс. 120:7)\n\n— Медиа бот"}
]

BIRTHDAY_FUND_CARD = "2200 7020 0739 3106"
BIRTHDAY_FUND_SBP = "+79512394712"
BIRTHDAY_FUND_BANK = "Тинькофф"
BIRTHDAY_FUND_NAME = "Арсений Б."

WEEKLY_BROADCASTS_PATH = CONFIG_DIR / "weekly_broadcasts.json"
WEEKDAY_LABELS = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
DEFAULT_WEEKLY_BROADCASTS = [
    {
        "id": "sat_evening",
        "name": "Субботнее напоминание",
        "day": 5,
        "time": "18:00",
        "audience": "all",
        "enabled": True,
        "text": (
            "Завтра воскресное служение. Отдохните сегодня и приходите готовыми служить. Благословений! 🙏"
        ),
    },
    {
        "id": "sat_early_arrival",
        "name": "Суббота — приехать к 09:00",
        "day": 5,
        "time": "20:00",
        "audience": "media",
        "enabled": True,
        "text": (
            "Напоминание: завтра приезжаем к 09:00, чтобы спокойно всё подготовить."
        ),
    },
    {
        "id": "sun_start_reminder",
        "name": "Воскресенье 09:00 — напоминание о старте",
        "day": 6,
        "time": "09:00",
        "audience": "media",
        "enabled": True,
        "text": "Не забудь нажать «Начать служение». 🙌",
    },
    {
        "id": "sun_11_encouragement",
        "name": "Воскресенье 11:00 — ободрение",
        "day": 6,
        "time": "11:00",
        "audience": "all",
        "enabled": True,
        "text": (
            "Команда, Господь да укрепит вас сегодня! «Господь — сила моя» (Исх. 15:2)."
        ),
    },
]

DEFAULT_EXTRA_TRAINING_TEXTS = {
    "Камера 1": (
        "Камера 1 — главный общий план.\n"
        "• Стабильный общий/полуобщий.\n"
        "• При упоминании экрана — общий, чтобы видно LED."
    ),
    "Камера 2": (
        "Камера 2 — ближние планы.\n"
        "• Прославление: детали/лица.\n"
        "• Проповедь: пастор крупнее, без лишних движений."
    ),
    "Atem Mini (оператор)": (
        "ATEM Mini — переключение по смыслу.\n"
        "• Общий по умолчанию; ключевые моменты — крупнее."
    ),
}

Base = declarative_base()

class User(Base):
    __tablename__ = "users"

    user_id = Column(Integer, primary_key=True)
    username = Column(String)
    full_name = Column(String)
    role = Column(String, default="user")
    notification_days = Column(String, default=DEFAULT_NOTIFICATION_DAYS)  # e.g., '1,3'
    notification_time = Column(String, default=DEFAULT_NOTIFICATION_TIME)  # 'HH:MM'
    is_active = Column(Boolean, default=True)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class Rotation(Base):
    __tablename__ = "rotations"

    id = Column(Integer, primary_key=True)
    week_id = Column(String)  # YYYY-WW
    user_id = Column(Integer)
    position = Column(String)
    serving_order = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class RotationLock(Base):
    __tablename__ = "rotation_locks"

    id = Column(Integer, primary_key=True)
    week_id = Column(String)  # YYYY-WW
    position = Column(String)
    user_id = Column(Integer)
    locked_by = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class RotationHold(Base):
    __tablename__ = "rotation_holds"

    id = Column(Integer, primary_key=True)
    position = Column(String, unique=True)
    user_id = Column(Integer)
    remaining = Column(Integer, default=0)
    set_by = Column(Integer)
    updated_at = Column(TIMESTAMP, server_default=func.current_timestamp(), onupdate=func.current_timestamp())

class RotationPair(Base):
    __tablename__ = "rotation_pairs"

    id = Column(Integer, primary_key=True)
    week_id = Column(String)  # YYYY-WW
    position = Column(String)
    partner_user_id = Column(Integer)
    primary_part = Column(String)  # worship/sermon
    partner_part = Column(String)  # worship/sermon
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class ServiceProgress(Base):
    __tablename__ = "service_progress"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    service_date = Column(Date)
    position = Column(String)
    completed_tasks = Column(Text)  # JSON list
    all_tasks = Column(Text)        # JSON list
    is_completed = Column(Boolean, default=False)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class ServiceHistory(Base):
    __tablename__ = "service_history"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    service_date = Column(Date)
    position = Column(String)
    status = Column(String)  # served/skipped_sick (legacy: assigned/rested/manual_override)

class Rsvp(Base):
    __tablename__ = "rsvp"

    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    week_id = Column(String)  # e.g., YYYY-WW (upcoming Sunday)
    status = Column(String, default="unknown")  # unknown/yes/no/sick
    responded_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class DutyPref(Base):
    __tablename__ = "duty_pref"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, unique=True)
    enabled = Column(Boolean, default=False)  # отмечен админом как участник дежурств по коморке

class DutyOrder(Base):
    __tablename__ = "duty_order"
    id = Column(Integer, primary_key=True)
    queue = Column(Text)  # JSON: список user_id в порядке очереди без повторов
    cursor = Column(Integer, default=0)  # индекс следующего дежурного
    updated_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class NotifyMsg(Base):
    __tablename__ = "notify_msg"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    week_id = Column(String)
    msg_type = Column(String)  # 'rsvp' | 'duty'
    msg_id = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class BdayMessageState(Base):
    __tablename__ = "bday_message_state"
    id = Column(Integer, primary_key=True)
    entry_id = Column(String, unique=True)
    used_ids = Column(Text)  # JSON: list of message ids already used
    updated_at = Column(TIMESTAMP, server_default=func.current_timestamp(), onupdate=func.current_timestamp())

class BotSetting(Base):
    __tablename__ = "bot_settings"
    id = Column(Integer, primary_key=True)
    key = Column(String, unique=True)
    value = Column(String)
    updated_at = Column(TIMESTAMP, server_default=func.current_timestamp(), onupdate=func.current_timestamp())

class FairnessReason(Base):
    __tablename__ = "fairness_reason"
    id = Column(Integer, primary_key=True)
    week_id = Column(String)
    user_id = Column(Integer)
    role = Column(String)  # 'served' | 'rested'
    reason = Column(Text)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

def get_admin_ids_all() -> list[int]:
    return list(set(load_admin_ids() + load_superadmin_ids()))

engine = create_engine(f"sqlite:///{DB_PATH}")
SessionLocal = sessionmaker(bind=engine)
Base.metadata.create_all(bind=engine)
with SessionLocal() as _s:
    if not _s.query(DutyOrder).first():
        _s.add(DutyOrder(queue=json.dumps([]), cursor=0))
        _s.commit()

def _get_setting(session, key: str, default: str) -> str:
    row = session.query(BotSetting).filter(BotSetting.key == key).first()
    return row.value if row and row.value is not None else default

def _set_setting(session, key: str, value: str) -> None:
    row = session.query(BotSetting).filter(BotSetting.key == key).first()
    if not row:
        row = BotSetting(key=key, value=value)
    else:
        row.value = value
    session.add(row)
    session.commit()


def week_id_from_date(d: date) -> str:
    return f"{d.isocalendar().year}-{d.isocalendar().week:02d}"


def date_from_week_id(wk_id: str) -> date:
    y_str, w_str = wk_id.split("-")
    y, w = int(y_str), int(w_str)
    return date.fromisocalendar(y, w, 7)


def format_date_ru(d: date) -> str:
    months = [
        "января", "февраля", "марта", "апреля", "мая", "июня",
        "июля", "августа", "сентября", "октября", "ноября", "декабря",
    ]
    return f"{d.day} {months[d.month-1]} {d.year}"


def _name_genitive(name: str, gender: Optional[str] = None) -> str:
    if not name:
        return name

    def _apply_case(src: str, dst: str) -> str:
        if not src:
            return dst
        if src.isupper():
            return dst.upper()
        if src[0].isupper():
            return dst.capitalize()
        return dst

    def _decline_female(word: str) -> str:
        irregular = {
            "любовь": "любови",
            "нинель": "нинели",
        }
        if word in irregular:
            return irregular[word]
        if word.endswith("ия"):
            return word[:-2] + "ии"
        if word.endswith("я"):
            return word[:-1] + "и"
        if word.endswith("а"):
            return word[:-1] + ("и" if word[-2:] and word[-2] in "гкхжчшщц" else "ы")
        if word.endswith("ь"):
            return word[:-1] + "и"
        return word

    def _decline_male(word: str) -> str:
        irregular = {
            "лев": "льва",
            "павел": "павла",
            "пётр": "петра",
            "петр": "петра",
        }
        if word in irregular:
            return irregular[word]
        if word.endswith("ий"):
            return word[:-2] + "ия"
        if word.endswith("й"):
            return word[:-1] + "я"
        if word.endswith("ь"):
            return word[:-1] + "я"
        if word.endswith("а") or word.endswith("я"):
            return _decline_female(word)
        if word.endswith(("о", "е", "э", "у", "ю", "и", "ы")):
            return word
        return word + "а"

    def _decline_word(word: str) -> str:
        if len(word) <= 1:
            return word
        if not re.search(r"[А-Яа-яЁё]", word):
            return word
        w = word.lower()
        if w.endswith(("оглы", "кызы")):
            return word
        if gender == "f":
            declined = _decline_female(w)
        elif gender == "m":
            declined = _decline_male(w)
        else:
            if w.endswith("ь") and w in {"любовь", "нинель"}:
                declined = _decline_female(w)
            elif w.endswith(("а", "я", "ия")):
                declined = _decline_female(w)
            else:
                declined = _decline_male(w)
        return _apply_case(word, declined)

    tokens = re.findall(r"[A-Za-zА-Яа-яЁё]+|[^A-Za-zА-Яа-яЁё]+", name)
    return "".join(_decline_word(t) if re.fullmatch(r"[A-Za-zА-Яа-яЁё]+", t) else t for t in tokens)


def upcoming_sunday(d: date | None = None) -> date:
    d = d or date.today()
    days_ahead = (6 - d.weekday()) % 7  # 6=Sunday
    return d + timedelta(days=days_ahead)


def last_sunday(d: date | None = None) -> date:
    d = d or date.today()
    return d - timedelta(days=(d.weekday() + 1) % 7)


def upcoming_week_id(d: date | None = None) -> str:
    return week_id_from_date(upcoming_sunday(d))

def previous_week_id(d: date | None = None) -> str:
    d = d or date.today()
    last_sunday = upcoming_sunday(d) - timedelta(days=7)
    return week_id_from_date(last_sunday)


def previous_week_id_from_week_id(wk_id: str) -> str:
    prev_date = date_from_week_id(wk_id) - timedelta(days=7)
    return week_id_from_date(prev_date)

def load_admin_ids() -> List[int]:
    admin_file = CONFIG_DIR / "admin_list.txt"
    if not admin_file.exists():
        return []
    ids = []
    for line in admin_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            ids.append(int(line))
        except ValueError:
            continue
    return ids


def save_admin_ids(ids: List[int]) -> None:
    admin_file = CONFIG_DIR / "admin_list.txt"
    header = "# Добавьте User ID администраторов (каждый с новой строки)"
    clean_ids = sorted(set(int(i) for i in ids))
    lines = [header] + [str(i) for i in clean_ids]
    admin_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def load_superadmin_ids() -> List[int]:
    sa_file = CONFIG_DIR / "superadmins.txt"
    if not sa_file.exists():
        return []
    ids = []
    for line in sa_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            ids.append(int(line))
        except ValueError:
            continue
    return ids


def load_instructions() -> Dict[str, List[str]]:
    path = CONFIG_DIR / "instructions.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_instructions(data: Dict[str, List[str]]) -> None:
    path = CONFIG_DIR / "instructions.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_full_instructions() -> dict:
    path = CONFIG_DIR / "full_instructions.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_full_instructions(data: dict) -> None:
    path = CONFIG_DIR / "full_instructions.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _default_extra_training() -> dict:
    positions: dict[str, dict] = {}
    for pos in POSITIONS:
        positions[pos] = {"enabled": False, "text": "", "images": [], "links": []}
    for pos, text in DEFAULT_EXTRA_TRAINING_TEXTS.items():
        if pos in positions:
            positions[pos] = {"enabled": True, "text": text, "images": [], "links": []}
    return {"positions": positions}


def load_extra_training() -> dict:
    if not EXTRA_TRAINING_PATH.exists():
        return _default_extra_training()
    try:
        raw = json.loads(EXTRA_TRAINING_PATH.read_text(encoding="utf-8"))
    except Exception:
        return _default_extra_training()
    if not isinstance(raw, dict):
        return _default_extra_training()
    positions_raw = raw.get("positions")
    if not isinstance(positions_raw, dict):
        positions_raw = {}
    data = _default_extra_training()
    for pos in POSITIONS:
        item = positions_raw.get(pos)
        if not isinstance(item, dict):
            continue
        text_val = item.get("text", data["positions"][pos].get("text", ""))
        if text_val is None:
            text_val = ""
        text = str(text_val)
        enabled = bool(item.get("enabled", data["positions"][pos].get("enabled", False)))
        images_val = item.get("images", data["positions"][pos].get("images", []))
        images: list[str] = []
        if isinstance(images_val, list):
            for img in images_val:
                s = str(img).strip()
                if s:
                    images.append(s)
        links_val = item.get("links", data["positions"][pos].get("links", []))
        links: list[dict] = []
        if isinstance(links_val, list):
            for ln in links_val:
                if isinstance(ln, dict):
                    label = str(ln.get("label") or "").strip()
                    url = str(ln.get("url") or "").strip()
                else:
                    label = ""
                    url = ""
                if label and url:
                    links.append({"label": label, "url": url})
        data["positions"][pos] = {"enabled": enabled, "text": text, "images": images, "links": links}
    return data


def save_extra_training(data: dict) -> None:
    EXTRA_TRAINING_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_birthdays() -> list[dict]:
    if not BIRTHDAYS_PATH.exists():
        return []
    try:
        raw = json.loads(BIRTHDAYS_PATH.read_text(encoding="utf-8"))
    except Exception:
        return []
    people = raw.get("people") if isinstance(raw, dict) else raw
    if not isinstance(people, list):
        return []
    normalized: list[dict] = []
    for i, p in enumerate(people):
        if not isinstance(p, dict):
            continue
        e = _normalize_birthday_entry(p)
        if not e.get("id"):
            e["id"] = f"bdx{i+1}"
        normalized.append(e)
    return normalized


def save_birthdays(people: list[dict]) -> None:
    payload = {"people": people}
    BIRTHDAYS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_weekly_broadcasts(items: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for raw in items:
        if not isinstance(raw, dict):
            continue
        bid = str(raw.get("id") or "").strip()
        name = str(raw.get("name") or bid or "Рассылка").strip()
        day = raw.get("day")
        time_str = str(raw.get("time") or "").strip()
        text = str(raw.get("text") or "").strip()
        audience = str(raw.get("audience") or "all").strip().lower()
        enabled = bool(raw.get("enabled", True))
        if not bid or not time_str or not text:
            continue
        try:
            day = int(day)
        except Exception:
            day = 0
        day = max(0, min(6, day))
        if audience not in {"all", "media", "admins"}:
            audience = "all"
        normalized.append({
            "id": bid,
            "name": name,
            "day": day,
            "time": time_str,
            "audience": audience,
            "enabled": enabled,
            "text": text,
        })
    return normalized


def load_weekly_broadcasts() -> list[dict]:
    if not WEEKLY_BROADCASTS_PATH.exists():
        save_weekly_broadcasts(DEFAULT_WEEKLY_BROADCASTS)
        return list(DEFAULT_WEEKLY_BROADCASTS)
    try:
        raw = json.loads(WEEKLY_BROADCASTS_PATH.read_text(encoding="utf-8"))
    except Exception:
        save_weekly_broadcasts(DEFAULT_WEEKLY_BROADCASTS)
        return list(DEFAULT_WEEKLY_BROADCASTS)
    items = raw.get("broadcasts") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        save_weekly_broadcasts(DEFAULT_WEEKLY_BROADCASTS)
        return list(DEFAULT_WEEKLY_BROADCASTS)
    normalized = _normalize_weekly_broadcasts(items)
    if not normalized:
        save_weekly_broadcasts(DEFAULT_WEEKLY_BROADCASTS)
        return list(DEFAULT_WEEKLY_BROADCASTS)
    existing_ids = {b.get("id") for b in normalized}
    added = False
    for d in DEFAULT_WEEKLY_BROADCASTS:
        if d.get("id") not in existing_ids:
            normalized.append(d)
            added = True
    if added:
        save_weekly_broadcasts(normalized)
    return normalized


def save_weekly_broadcasts(items: list[dict]) -> None:
    payload = {"broadcasts": items}
    WEEKLY_BROADCASTS_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_birthday_entry(entry: dict) -> dict:
    e = dict(entry)
    e.setdefault("id", "")
    e.setdefault("name", "")
    e.setdefault("day", 0)
    e.setdefault("month", 0)
    e.setdefault("year", None)
    e.setdefault("gender", "m")
    e.setdefault("exclude_admin_ids", [])
    e.setdefault("exclude_admin_usernames", [])
    e.setdefault("exclude_admin_names", [])
    try:
        e["day"] = int(e["day"])
    except Exception:
        e["day"] = 0
    try:
        e["month"] = int(e["month"])
    except Exception:
        e["month"] = 0
    try:
        e["year"] = int(e["year"]) if e["year"] is not None else None
    except Exception:
        e["year"] = None
    if e.get("gender") not in ("m", "f"):
        e["gender"] = "m"
    e["exclude_admin_ids"] = [int(x) for x in e.get("exclude_admin_ids", []) if str(x).isdigit()]
    e["exclude_admin_usernames"] = [str(x).lstrip("@") for x in e.get("exclude_admin_usernames", []) if str(x)]
    e["exclude_admin_names"] = [str(x) for x in e.get("exclude_admin_names", []) if str(x)]
    return e


def _next_bday_id(people: list[dict]) -> str:
    max_id = 0
    for p in people:
        pid = str(p.get("id", ""))
        if pid.startswith("bd") and pid[2:].isdigit():
            max_id = max(max_id, int(pid[2:]))
    return f"bd{max_id + 1}"


def _parse_bday_date(date_str: str) -> tuple[int, int, int | None] | None:
    m = re.match(r"^\s*(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?\s*$", date_str)
    if not m:
        return None
    day = int(m.group(1))
    month = int(m.group(2))
    year = int(m.group(3)) if m.group(3) else None
    try:
        date(2000, month, day)
    except Exception:
        return None
    return day, month, year


def _format_bday_date(entry: dict) -> str:
    day = entry.get("day", 0)
    month = entry.get("month", 0)
    year = entry.get("year")
    if year:
        return f"{day:02d}.{month:02d}.{year}"
    return f"{day:02d}.{month:02d}"


def _next_birthday_date(entry: dict, today: date) -> date | None:
    day = entry.get("day", 0)
    month = entry.get("month", 0)
    if not day or not month:
        return None
    year = today.year
    try:
        target = date(year, month, day)
    except Exception:
        return None
    if target < today:
        try:
            target = date(year + 1, month, day)
        except Exception:
            return None
    return target


def _birthday_age(entry: dict, target_date: date) -> int | None:
    year = entry.get("year")
    if not year:
        return None
    return target_date.year - int(year)

def _pick_birthday_message(session, entry: dict) -> str:
    entry_id = entry.get("id") or ""
    name = entry.get("name") or ""
    gender = entry.get("gender")
    used: list[str] = []
    row = session.query(BdayMessageState).filter(BdayMessageState.entry_id == entry_id).first()
    if row and row.used_ids:
        try:
            used = [str(x) for x in json.loads(row.used_ids) if str(x)]
        except Exception:
            used = []
    available = [m for m in BIRTHDAY_MESSAGES if m.get("id") not in used]
    if not available:
        used = []
        available = list(BIRTHDAY_MESSAGES)
    chosen = random.choice(available) if available else None
    if chosen:
        used.append(chosen.get("id"))
        if not row:
            row = BdayMessageState(entry_id=entry_id, used_ids="[]")
        row.used_ids = json.dumps(used, ensure_ascii=False)
        session.add(row)
        session.commit()
        return str(chosen.get("text", "")).format(
            name=name,
            name_gen=_name_genitive(name, gender),
        )
    return (BIRTHDAY_TEXT_FEMALE if gender == "f" else BIRTHDAY_TEXT_MALE).format(name=name)


def _is_admin_excluded_for_bday(entry: dict, admin_id: int, admin_user) -> bool:
    if admin_id in entry.get("exclude_admin_ids", []):
        return True
    name = (entry.get("name") or "").strip().lower()
    uname_list = {str(x).strip().lstrip("@").lower() for x in entry.get("exclude_admin_usernames", [])}
    name_list = {str(x).strip().lower() for x in entry.get("exclude_admin_names", [])}
    if admin_user:
        uname = (admin_user.username or "").lstrip("@").lower()
        full = (admin_user.full_name or "").strip().lower()
        if uname and uname in uname_list:
            return True
        if full and full in name_list:
            return True
        if name and full and full == name:
            return True
    return False


def is_superadmin(user_id: int) -> bool:
    return user_id in load_superadmin_ids()


def is_admin(user_id: int) -> bool:
    return user_id in load_admin_ids() or user_id in load_superadmin_ids()


def get_admin_ids_all() -> list[int]:
    return list(set(load_admin_ids() + load_superadmin_ids()))


def _remember_ui_message(context: ContextTypes.DEFAULT_TYPE, message) -> None:
    try:
        context.user_data["ui_prev"] = message.message_id
    except Exception:
        pass


async def _ui_update(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = None,
) -> None:
    query = update.callback_query
    if query and query.message:
        try:
            await query.edit_message_text(text=text, reply_markup=reply_markup, parse_mode=parse_mode)
            _remember_ui_message(context, query.message)
            return
        except Exception:
            try:
                sent = await query.message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
                _remember_ui_message(context, sent)
                return
            except Exception:
                return
    chat_id = update.effective_chat.id if update.effective_chat else None
    msg_id = context.user_data.get("ui_prev")
    if chat_id and msg_id:
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=msg_id,
                text=text,
                reply_markup=reply_markup,
                parse_mode=parse_mode
            )
            return
        except Exception:
            pass
    if update.message:
        sent = await update.message.reply_text(text, reply_markup=reply_markup, parse_mode=parse_mode)
        _remember_ui_message(context, sent)
        return
    if chat_id:
        sent = await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        _remember_ui_message(context, sent)


async def _delete_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    try:
        chat_id = update.effective_chat.id if update.effective_chat else update.message.chat_id
        await context.bot.delete_message(chat_id=chat_id, message_id=update.message.message_id)
    except Exception:
        pass


async def clear_chat_keep_ui(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id if update.effective_chat else None
    if not chat_id:
        return
    keep_id = None
    if update.callback_query and update.callback_query.message:
        keep_id = update.callback_query.message.message_id
    if keep_id:
        start = max(1, keep_id - 120)
        for mid in range(keep_id + 5, start - 1, -1):
            if mid == keep_id:
                continue
            try:
                await context.bot.delete_message(chat_id=chat_id, message_id=mid)
            except Exception:
                pass
    await _ui_update(
        update,
        context,
        "Чат очищен. Выберите действие:",
        reply_markup=_build_main_menu_kb(is_admin(update.effective_user.id))
    )

def _build_main_menu_kb(
    is_admin_flag: bool,
    extra_buttons: Optional[list[tuple[str, str]]] = None
) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="📋 Инструктаж", callback_data="menu:instr"),
            InlineKeyboardButton(text="⚙️ Настройки", callback_data="menu:settings"),
        ],
        [InlineKeyboardButton(text="▶️ Начать служение", callback_data="menu:start")],
    ]
    if extra_buttons:
        for label, cb in extra_buttons:
            rows.append([InlineKeyboardButton(text=label, callback_data=cb)])
    rows.append([InlineKeyboardButton(text="🧹 Очистить чат", callback_data="menu:clear_chat")])
    if not is_admin_flag:
        rows.append([InlineKeyboardButton(text="✉️ Написать админу", callback_data="menu:contact_admin")])
    if is_admin_flag:
        rows.append([InlineKeyboardButton(text="🛠 Админ‑панель", callback_data="menu:admin")])
    return InlineKeyboardMarkup(rows)


def _build_admin_menu_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="👥 Управление командой", callback_data="menu:team")],
        [InlineKeyboardButton(text="📊 Распределение мест", callback_data="menu:rotation_view")],
        [InlineKeyboardButton(text="🔄 Ручное изменение", callback_data="menu:manual_edit")],
        [InlineKeyboardButton(text="🧹 Дежурства (коморка)", callback_data="menu:duties")],
        [InlineKeyboardButton(text="📝 Редактор инструктажей", callback_data="menu:instr_editor")],
        [InlineKeyboardButton(text="📈 Статистика", callback_data="menu:stats")],
        [InlineKeyboardButton(text="✅ Подтверждения", callback_data="menu:rsvp_list")],
        [InlineKeyboardButton(text="🎂 Дни рождения", callback_data="menu:birthdays")],
        [InlineKeyboardButton(text="📣 Рассылки", callback_data="menu:broadcasts")],
        [InlineKeyboardButton(text="📆 Еженедельные рассылки", callback_data="menu:weekly_broadcasts")],
        [InlineKeyboardButton(text="🎓 Доп. обучение", callback_data="menu:extra_training")],
        [InlineKeyboardButton(text="🔄 Синхронизация", callback_data="menu:sync")],
        [InlineKeyboardButton(text="🏁 Конец служения", callback_data="menu:end_service")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:home")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_admin_contact_kb(session) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for aid in sorted(get_admin_ids_all()):
        label = _display_name(session, aid)
        rows.append([InlineKeyboardButton(text=label, callback_data=f"menu:contact_admin_pick:{aid}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:home")])
    return InlineKeyboardMarkup(rows)


def _build_broadcast_menu_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="✉️ Рассылка всем", callback_data="menu:broadcast_all")],
        [InlineKeyboardButton(text="✉️ Рассылка пользователю", callback_data="menu:broadcast_one")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")],
    ]
    return InlineKeyboardMarkup(rows)


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, note: Optional[str] = None) -> None:
    with SessionLocal() as session:
        user = register_user(update, session)
        extra_buttons: list[tuple[str, str]] = []
        try:
            wk_id = week_id_from_date(upcoming_sunday())
            assignment = _assignment_for_user(session, wk_id, user.user_id)
            if assignment and assignment.get("position") in POSITIONS:
                extra = load_extra_training()
                item = (extra.get("positions") or {}).get(assignment["position"], {})
                if isinstance(item, dict):
                    enabled = bool(item.get("enabled", False))
                    has_content = bool(str(item.get("text") or "").strip() or item.get("images"))
                    if enabled and has_content:
                        idx = POSITIONS.index(assignment["position"])
                        label = f"🎓 Доп. обучение: {assignment['position']}"
                        extra_buttons.append((label, f"menu:extra:{idx}"))
        except Exception:
            extra_buttons = []
        text = "Выберите действие:"
        if note:
            text = f"{note}\n\n{text}"
        await _ui_update(update, context, text, reply_markup=_build_main_menu_kb(user.role == "admin", extra_buttons))


async def show_admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    await _ui_update(update, context, "Админ‑панель: выберите раздел.", reply_markup=_build_admin_menu_kb())


async def handle_sync(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    script = BASE_DIR / "redeploy.sh"
    if not script.exists():
        await _ui_update(update, context, "Скрипт синхронизации не найден.", reply_markup=_build_admin_menu_kb())
        return
    await _ui_update(update, context, "Запускаю синхронизацию…", reply_markup=_build_admin_menu_kb())
    try:
        proc = await asyncio.create_subprocess_exec(
            "bash",
            str(script),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )
        out, err = await proc.communicate()
        out_text = (out or b"").decode("utf-8", errors="ignore")
        err_text = (err or b"").decode("utf-8", errors="ignore")
        tail = "\n".join((out_text + "\n" + err_text).strip().splitlines()[-15:]).strip()
        msg = f"Синхронизация завершена. Код: {proc.returncode}."
        if tail:
            msg += "\n\nПоследние строки:\n" + tail
        await _ui_update(update, context, msg, reply_markup=_build_admin_menu_kb())
    except Exception:
        await _ui_update(update, context, "Ошибка при синхронизации.", reply_markup=_build_admin_menu_kb())


async def show_broadcast_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    await _ui_update(update, context, "Раздел рассылок:", reply_markup=_build_broadcast_menu_kb())


async def on_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if data == "menu:home":
        await show_main_menu(update, context)
        return
    if data == "menu:admin":
        await show_admin_menu(update, context)
        return
    if data == "menu:instr":
        await handle_instruction(update, context)
        return
    if data == "menu:settings":
        await handle_settings(update, context)
        return
    if data == "menu:sync":
        await handle_sync(update, context)
        return
    if data == "menu:contact_admin":
        with SessionLocal() as session:
            user = register_user(update, session)
            if user.role == "admin":
                await _ui_update(update, context, "Эта функция доступна для обычных пользователей.", reply_markup=_build_main_menu_kb(True))
                return
            kb = _build_admin_contact_kb(session)
        await _ui_update(update, context, "Выберите администратора:", reply_markup=kb)
        return
    if data.startswith("menu:contact_admin_pick:"):
        try:
            admin_id = int(data.split(":")[2])
        except Exception:
            await query.answer("Неверный админ", show_alert=True)
            return
        context.user_data["admin_msg_to"] = admin_id
        await _ui_update(update, context, "Введите сообщение админу.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:home")]]))
        return
    if data == "menu:clear_chat":
        await clear_chat_keep_ui(update, context)
        return
    if data == "menu:start":
        await handle_start_service(update, context)
        return
    if data == "menu:extra_training":
        await handle_extra_training_admin_menu(update, context)
        return
    if data.startswith("menu:extra:") or data == "menu:extra":
        idx = None
        parts = data.split(":")
        if len(parts) >= 3:
            try:
                idx = int(parts[2])
            except Exception:
                idx = None
        await handle_extra_training(update, context, idx)
        return
    if data == "menu:team":
        await handle_team_manage(update, context)
        return
    if data == "menu:rotation_view":
        await handle_admin_rotation_view(update, context)
        return
    if data == "menu:manual_edit":
        await handle_admin_manual_edit(update, context)
        return
    if data == "menu:duties":
        await handle_admin_duties(update, context)
        return
    if data == "menu:birthdays":
        await handle_birthdays_admin(update, context)
        return
    if data == "menu:instr_editor":
        await handle_instructions_editor(update, context)
        return
    if data == "menu:stats":
        await cmd_stats(update, context)
        return
    if data == "menu:rsvp_list":
        await handle_admin_rsvp_list(update, context)
        return
    if data == "menu:end_service":
        await handle_end_service(update, context)
        return
    if data == "menu:broadcasts":
        await show_broadcast_menu(update, context)
        return
    if data == "menu:broadcast_all":
        await handle_broadcast_all(update, context)
        return
    if data == "menu:broadcast_one":
        await handle_broadcast_one(update, context)
        return
    if data == "menu:weekly_broadcasts":
        await handle_weekly_broadcasts_menu(update, context)
        return

import secrets

async def handle_broadcast_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    context.user_data["awaiting_bcall"] = True
    if update.message:
        context.user_data["bcall_skip_msg"] = update.message.message_id
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")],
    ])
    await _ui_update(update, context, "Отправьте текст рассылки одним сообщением.", reply_markup=kb)

async def handle_broadcast_one(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    context.user_data["awaiting_bcone"] = True
    if update.message:
        context.user_data["bcone_skip_msg"] = update.message.message_id
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")],
    ])
    await _ui_update(update, context,
        "Отправьте текст личного сообщения одним сообщением.\n\n"
        "После этого я предложу выбрать получателя из списка всех пользователей.",
        reply_markup=kb)

async def handle_broadcast_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    raw = update.message.text or ""
    if not context.user_data.get("awaiting_bcall"):
        return
    if context.user_data.get("bcall_skip_msg") == update.message.message_id:
        return
    text = raw.strip()
    if not text:
        await _ui_update(
            update,
            context,
            "Текст пуст. Попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")]])
        )
        return
    context.user_data.pop("awaiting_bcall", None)
    context.user_data.pop("bcall_skip_msg", None)
    payload_id = secrets.token_hex(4)
    context.chat_data[f"bcall:{payload_id}"] = text
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(text="✅ Отправить всем", callback_data=f"adm:bcall:{payload_id}"),
            InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel"),
        ],
    ])
    await _ui_update(update, context, "Предпросмотр рассылки всем:\n\n" + text + "\n\nОтправить?", reply_markup=kb)
    await _delete_user_message(update, context)

async def handle_broadcast_input_one(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    raw = update.message.text or ""
    if not context.user_data.get("awaiting_bcone"):
        return
    if context.user_data.get("bcone_skip_msg") == update.message.message_id:
        return
    text = raw.strip()
    if not text:
        await _ui_update(
            update,
            context,
            "Текст пуст. Попробуйте снова.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")]])
        )
        return
    context.user_data.pop("awaiting_bcone", None)
    context.user_data.pop("bcone_skip_msg", None)
    payload_id = secrets.token_hex(4)
    context.chat_data[f"bcall:{payload_id}"] = text
    PAGE_SIZE = 60  # users per page (2 per row => up to 30 rows)
    page = 0
    def build_page(rows_users: list[User], page: int) -> InlineKeyboardMarkup:
        start = page * PAGE_SIZE
        end = start + PAGE_SIZE
        subset = rows_users[start:end]
        rows: list[list[InlineKeyboardButton]] = []
        row: list[InlineKeyboardButton] = []
        for u in subset:
            display = u.full_name or u.username or str(u.user_id)
            label = display[:25]
            row.append(InlineKeyboardButton(text=label, callback_data=f"adm:bcone:{u.user_id}:{payload_id}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        total_pages = (max(1, (len(rows_users) + PAGE_SIZE - 1) // PAGE_SIZE))
        nav_row: list[InlineKeyboardButton] = []
        if page > 0:
            nav_row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:bcone_page:{payload_id}:{page-1}"))
        if (page + 1) < total_pages:
            nav_row.append(InlineKeyboardButton(text="➡️ Далее", callback_data=f"adm:bcone_page:{payload_id}:{page+1}"))
        if nav_row:
            rows.append(nav_row)
        rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")])
        return InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="Нет пользователей", callback_data="adm:bcancel")]])
    with SessionLocal() as session:
        users = session.query(User).order_by(User.full_name.asc()).all()
        kb = build_page(users, page)
    await _ui_update(update, context, "Кому отправить? Выберите пользователя:", reply_markup=kb)
    await _delete_user_message(update, context)


def _build_weekly_broadcasts_menu_kb(items: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    rows.append([InlineKeyboardButton(text="➕ Добавить рассылку", callback_data="wb:new")])
    for b in items:
        day_label = WEEKDAY_LABELS[b.get("day", 0)]
        status = "✅" if b.get("enabled", True) else "⏸"
        label = f"{status} {b.get('name')} — {day_label} {b.get('time')}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"wb:view:{b.get('id')}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(rows)


def _build_weekly_broadcast_detail_kb(item: dict) -> InlineKeyboardMarkup:
    bid = item.get("id")
    toggle_label = "✅ Включено" if item.get("enabled", True) else "⏸ Выключено"
    rows = [
        [
            InlineKeyboardButton(text="✏️ Название", callback_data=f"wb:edit_name:{bid}"),
            InlineKeyboardButton(text="👥 Аудитория", callback_data=f"wb:edit_aud:{bid}"),
        ],
        [
            InlineKeyboardButton(text="✏️ Текст", callback_data=f"wb:edit_text:{bid}"),
            InlineKeyboardButton(text="🕒 Время", callback_data=f"wb:edit_time:{bid}"),
        ],
        [
            InlineKeyboardButton(text="📅 День", callback_data=f"wb:edit_day:{bid}"),
            InlineKeyboardButton(text=toggle_label, callback_data=f"wb:toggle:{bid}"),
        ],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="wb:back")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_weekly_day_select_kb(bid: str, current_day: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for d, label in enumerate(WEEKDAY_LABELS):
        mark = "✅ " if d == current_day else ""
        row.append(InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"wb:set_day:{bid}:{d}"))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"wb:view:{bid}")])
    return InlineKeyboardMarkup(rows)

def _build_weekly_audience_kb(bid: str, current: str) -> InlineKeyboardMarkup:
    items = [
        ("all", "🌍 Всем"),
        ("media", "🎬 Только медиа"),
        ("admins", "⭐ Только админам"),
    ]
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for val, label in items:
        mark = "✅ " if current == val else ""
        row.append(InlineKeyboardButton(text=f"{mark}{label}", callback_data=f"wb:set_aud:{bid}:{val}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"wb:view:{bid}")])
    return InlineKeyboardMarkup(rows)
def _build_weekly_edit_back_kb(bid: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"wb:view:{bid}")]])


async def handle_weekly_broadcasts_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    items = load_weekly_broadcasts()
    await _ui_update(update, context, "Еженедельные рассылки: выберите для изменения.", reply_markup=_build_weekly_broadcasts_menu_kb(items))


async def on_weekly_broadcast_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if not is_admin(update.effective_user.id):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    if query.message:
        _remember_ui_message(context, query.message)
    items = load_weekly_broadcasts()

    if data == "wb:new":
        context.user_data.pop("weekly_edit", None)
        context.user_data["weekly_create"] = {"step": "name"}
        await _ui_update(
            update,
            context,
            "Новая рассылка: отправьте название (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="wb:back")]])
        )
        return

    if data == "wb:back":
        context.user_data.pop("weekly_edit", None)
        context.user_data.pop("weekly_create", None)
        await handle_weekly_broadcasts_menu(update, context)
        return

    if data.startswith("wb:view:"):
        context.user_data.pop("weekly_edit", None)
        context.user_data.pop("weekly_create", None)
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        day_label = WEEKDAY_LABELS[item.get("day", 0)]
        status = "включена" if item.get("enabled", True) else "выключена"
        text = (
            f"{item.get('name')}\n"
            f"Статус: {status}\n"
            f"День/время: {day_label} {item.get('time')}\n"
            f"Аудитория: {item.get('audience')}\n\n"
            f"{item.get('text')}"
        )
        await _ui_update(update, context, text, reply_markup=_build_weekly_broadcast_detail_kb(item))
        return

    if data.startswith("wb:toggle:"):
        bid = data.split(":")[2]
        for item in items:
            if item.get("id") == bid:
                item["enabled"] = not bool(item.get("enabled", True))
                save_weekly_broadcasts(items)
                await _ui_update(update, context, f"Статус обновлён.", reply_markup=_build_weekly_broadcast_detail_kb(item))
                return
        await query.answer("Рассылка не найдена", show_alert=True)
        return

    if data.startswith("wb:edit_text:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "text"}
        await _ui_update(update, context, "Отправьте новый текст рассылки (или 'отмена').", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_name:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "name"}
        await _ui_update(update, context, "Введите новое название (или 'отмена').", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_aud:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        await _ui_update(
            update,
            context,
            "Выберите аудиторию:",
            reply_markup=_build_weekly_audience_kb(bid, item.get("audience", "all"))
        )
        return

    if data.startswith("wb:edit_time:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "time"}
        await _ui_update(update, context, "Введите новое время в формате HH:MM (24ч) или 'отмена'.", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_day:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await query.answer("Рассылка не найдена", show_alert=True)
            return
        await _ui_update(update, context, "Выберите день недели:", reply_markup=_build_weekly_day_select_kb(bid, item.get("day", 0)))
        return

    if data.startswith("wb:set_day:"):
        _, _, bid, day_str = data.split(":")
        try:
            day_val = int(day_str)
        except Exception:
            await query.answer("Неверный день", show_alert=True)
            return
        for item in items:
            if item.get("id") == bid:
                item["day"] = max(0, min(6, day_val))
                save_weekly_broadcasts(items)
                await _ui_update(update, context, "День обновлён.", reply_markup=_build_weekly_broadcast_detail_kb(item))
                return
        await query.answer("Рассылка не найдена", show_alert=True)
        return

    if data.startswith("wb:set_aud:"):
        _, _, bid, aud = data.split(":")
        for item in items:
            if item.get("id") == bid:
                if aud not in {"all", "media", "admins"}:
                    await query.answer("Неверная аудитория", show_alert=True)
                    return
                item["audience"] = aud
                save_weekly_broadcasts(items)
                await _ui_update(update, context, "Аудитория обновлена.", reply_markup=_build_weekly_broadcast_detail_kb(item))
                return
        await query.answer("Рассылка не найдена", show_alert=True)
        return


async def handle_weekly_broadcast_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("weekly_edit") or {}
    bid = data.get("id")
    field = data.get("field")
    if not bid or field not in {"text", "time", "name"}:
        context.user_data.pop("weekly_edit", None)
        await handle_weekly_broadcasts_menu(update, context)
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("weekly_edit", None)
        await _ui_update(update, context, "Изменение отменено.", reply_markup=_build_weekly_broadcasts_menu_kb(load_weekly_broadcasts()))
        await _delete_user_message(update, context)
        return
    items = load_weekly_broadcasts()
    item = next((b for b in items if b.get("id") == bid), None)
    if not item:
        context.user_data.pop("weekly_edit", None)
        await handle_weekly_broadcasts_menu(update, context)
        return
    if field == "text":
        if not raw:
            await _ui_update(update, context, "Текст не может быть пустым. Отправьте новый текст или 'отмена'.", reply_markup=_build_weekly_edit_back_kb(bid))
            return
        item["text"] = raw
    if field == "name":
        if not raw:
            await _ui_update(update, context, "Название не может быть пустым. Отправьте новый текст или 'отмена'.", reply_markup=_build_weekly_edit_back_kb(bid))
            return
        item["name"] = raw
    if field == "time":
        m = re.match(r"^(\d{1,2}):(\d{2})$", raw)
        if not m:
            await _ui_update(update, context, "Неверный формат. Введите время как HH:MM или 'отмена'.", reply_markup=_build_weekly_edit_back_kb(bid))
            return
        hh = int(m.group(1))
        mm = int(m.group(2))
        if not (0 <= hh < 24 and 0 <= mm < 60):
            await _ui_update(update, context, "Неверное время. Используйте 24ч формат HH:MM.", reply_markup=_build_weekly_edit_back_kb(bid))
            return
        item["time"] = f"{hh:02d}:{mm:02d}"
    save_weekly_broadcasts(items)
    context.user_data.pop("weekly_edit", None)
    await _ui_update(update, context, "Изменение сохранено.", reply_markup=_build_weekly_broadcast_detail_kb(item))
    await _delete_user_message(update, context)


async def handle_weekly_broadcast_create_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("weekly_create") or {}
    step = data.get("step")
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("weekly_create", None)
        await handle_weekly_broadcasts_menu(update, context)
        await _delete_user_message(update, context)
        return
    if step == "name":
        if not raw:
            await _ui_update(
                update,
                context,
                "Название не может быть пустым. Отправьте название (или 'отмена').",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="wb:back")]])
            )
            return
        context.user_data["weekly_create"] = {"step": "text", "name": raw}
        await _ui_update(
            update,
            context,
            "Введите текст рассылки (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="wb:back")]])
        )
        await _delete_user_message(update, context)
        return
    if step == "text":
        name = data.get("name") or "Рассылка"
        if not raw:
            await _ui_update(
                update,
                context,
                "Текст не может быть пустым. Отправьте текст (или 'отмена').",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="wb:back")]])
            )
            return
        bid = f"custom_{secrets.token_hex(4)}"
        new_item = {
            "id": bid,
            "name": str(name),
            "day": 0,
            "time": "09:00",
            "audience": "all",
            "enabled": False,
            "text": raw,
        }
        items = load_weekly_broadcasts()
        items.append(new_item)
        save_weekly_broadcasts(items)
        context.user_data.pop("weekly_create", None)
        day_label = WEEKDAY_LABELS[new_item.get("day", 0)]
        status = "включена" if new_item.get("enabled", True) else "выключена"
        text = (
            f"{new_item.get('name')}\n"
            f"Статус: {status}\n"
            f"День/время: {day_label} {new_item.get('time')}\n"
            f"Аудитория: {new_item.get('audience')}\n\n"
            f"{new_item.get('text')}\n\n"
            "Настройте день/время/аудиторию и включите, когда будет готово."
        )
        await _ui_update(update, context, text, reply_markup=_build_weekly_broadcast_detail_kb(new_item))
        await _delete_user_message(update, context)
        return


def _build_extra_training_menu_kb(data: dict) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    positions = data.get("positions") if isinstance(data, dict) else {}
    if not isinstance(positions, dict):
        positions = {}
    for idx, pos in enumerate(POSITIONS):
        item = positions.get(pos, {}) if isinstance(positions, dict) else {}
        enabled = bool(item.get("enabled", False)) if isinstance(item, dict) else False
        status = "✅" if enabled else "⏸"
        rows.append([InlineKeyboardButton(text=f"{status} {pos}", callback_data=f"extra:view:{idx}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(rows)


def _build_extra_training_detail_kb(idx: int, item: dict) -> InlineKeyboardMarkup:
    toggle_label = "✅ Включено" if item.get("enabled", False) else "⏸ Выключено"
    rows = [
        [
            InlineKeyboardButton(text="✏️ Текст", callback_data=f"extra:edit_text:{idx}"),
            InlineKeyboardButton(text="🖼 Картинки", callback_data=f"extra:images:{idx}"),
        ],
        [InlineKeyboardButton(text="🔗 Ссылки", callback_data=f"extra:links:{idx}")],
        [InlineKeyboardButton(text=toggle_label, callback_data=f"extra:toggle:{idx}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="extra:menu")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_extra_training_images_kb(idx: int) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="🗑 Очистить картинки", callback_data=f"extra:images_clear:{idx}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_extra_training_links_kb(idx: int, links: list[dict]) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i, ln in enumerate(links):
        label = str(ln.get("label") or "").strip()
        if len(label) > 24:
            label = label[:24] + "…"
        rows.append([
            InlineKeyboardButton(text=f"✏️ {label or 'Ссылка'}", callback_data=f"extra:link_edit:{idx}:{i}"),
            InlineKeyboardButton(text="🗑", callback_data=f"extra:link_del:{idx}:{i}")
        ])
    rows.append([InlineKeyboardButton(text="➕ Добавить ссылку", callback_data=f"extra:link_add:{idx}")])
    if links:
        rows.append([InlineKeyboardButton(text="🧹 Очистить все", callback_data=f"extra:links_clear:{idx}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")])
    return InlineKeyboardMarkup(rows)


async def handle_extra_training_admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    data = load_extra_training()
    await _ui_update(update, context, "Доп. обучение: выберите позицию.", reply_markup=_build_extra_training_menu_kb(data))


async def on_extra_training_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    uid = update.effective_user.id
    if not is_admin(uid):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    if query.message:
        _remember_ui_message(context, query.message)
    data = query.data or ""

    def _get_item(idx: int) -> tuple[str, dict] | tuple[None, None]:
        if idx < 0 or idx >= len(POSITIONS):
            return None, None
        pos = POSITIONS[idx]
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        item = positions.get(pos) if isinstance(positions, dict) else {}
        if not isinstance(item, dict):
            item = {"enabled": False, "text": "", "images": []}
        return pos, item

    if data == "extra:menu":
        context.user_data.pop("extra_edit", None)
        context.user_data.pop("extra_images", None)
        context.user_data.pop("extra_link_edit", None)
        await handle_extra_training_admin_menu(update, context)
        return

    if data.startswith("extra:view:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        context.user_data.pop("extra_edit", None)
        context.user_data.pop("extra_images", None)
        context.user_data.pop("extra_link_edit", None)
        images = item.get("images") or []
        links = item.get("links") or []
        preview = str(item.get("text") or "").strip()
        if not preview:
            preview = "—"
        if len(preview) > 700:
            preview = preview[:700] + "…"
        status = "включено" if item.get("enabled", False) else "выключено"
        text = (
            f"Доп. обучение — {pos}\n"
            f"Статус: {status}\n"
            f"Картинки: {len(images)}\n\n"
            f"{preview}"
        )
        if links:
            text = text.replace("\n\n", f"\nСсылки: {len(links)}\n\n", 1)
        await _ui_update(update, context, text, reply_markup=_build_extra_training_detail_kb(idx, item))
        return

    if data.startswith("extra:toggle:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        item["enabled"] = not bool(item.get("enabled", False))
        positions[pos] = item
        cfg["positions"] = positions
        save_extra_training(cfg)
        await _ui_update(update, context, "Статус обновлён.", reply_markup=_build_extra_training_detail_kb(idx, item))
        return

    if data.startswith("extra:edit_text:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        context.user_data.pop("extra_images", None)
        context.user_data.pop("extra_link_edit", None)
        context.user_data["extra_edit"] = {"pos": pos, "idx": idx}
        current = str(item.get("text") or "").strip()
        preview = current if current else "—"
        if len(preview) > 700:
            preview = preview[:700] + "…"
        await _ui_update(
            update,
            context,
            f"Текущий текст ({pos}):\n\n{preview}\n\nОтправьте новый текст (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")]])
        )
        return

    if data.startswith("extra:images:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        context.user_data.pop("extra_edit", None)
        context.user_data.pop("extra_link_edit", None)
        context.user_data["extra_images"] = {"pos": pos, "idx": idx}
        images = item.get("images") or []
        await _ui_update(
            update,
            context,
            f"Картинки для {pos}: {len(images)}.\nОтправьте фото (можно несколько). Чтобы завершить, нажмите «Назад».",
            reply_markup=_build_extra_training_images_kb(idx)
        )
        return

    if data.startswith("extra:links:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        context.user_data.pop("extra_edit", None)
        context.user_data.pop("extra_images", None)
        context.user_data.pop("extra_link_edit", None)
        links = item.get("links") or []
        await _ui_update(
            update,
            context,
            f"Ссылки для {pos}: {len(links)}.\nДобавьте или измените ссылки.",
            reply_markup=_build_extra_training_links_kb(idx, links)
        )
        return

    if data.startswith("extra:link_add:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        context.user_data["extra_link_edit"] = {"pos": pos, "idx": idx, "mode": "add"}
        await _ui_update(
            update,
            context,
            "Добавить ссылку: отправьте «Название | ссылка» или просто ссылку (сохранится автоматически).",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:links:{idx}")]])
        )
        return

    if data.startswith("extra:link_edit:"):
        _, _, idx_str, link_idx_str = data.split(":")
        idx = int(idx_str)
        link_idx = int(link_idx_str)
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        links = item.get("links") or []
        if link_idx < 0 or link_idx >= len(links):
            await query.answer("Ссылка не найдена", show_alert=True)
            return
        ln = links[link_idx]
        current = f"{ln.get('label','')} | {ln.get('url','')}"
        context.user_data["extra_link_edit"] = {"pos": pos, "idx": idx, "mode": "edit", "link_idx": link_idx}
        await _ui_update(
            update,
            context,
            f"Текущая ссылка:\n{current}\n\nОтправьте новый вариант «Название | ссылка» или просто ссылку (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:links:{idx}")]])
        )
        return

    if data.startswith("extra:link_del:"):
        _, _, idx_str, link_idx_str = data.split(":")
        idx = int(idx_str)
        link_idx = int(link_idx_str)
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        links = item.get("links") or []
        if link_idx < 0 or link_idx >= len(links):
            await query.answer("Ссылка не найдена", show_alert=True)
            return
        links.pop(link_idx)
        item["links"] = links
        positions[pos] = item
        cfg["positions"] = positions
        save_extra_training(cfg)
        await _ui_update(
            update,
            context,
            f"Ссылки для {pos}: {len(links)}.",
            reply_markup=_build_extra_training_links_kb(idx, links)
        )
        return

    if data.startswith("extra:links_clear:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        item["links"] = []
        positions[pos] = item
        cfg["positions"] = positions
        save_extra_training(cfg)
        await _ui_update(
            update,
            context,
            f"Ссылки для {pos}: 0.",
            reply_markup=_build_extra_training_links_kb(idx, [])
        )
        return

    if data.startswith("extra:images_clear:"):
        idx = int(data.split(":")[2])
        pos, item = _get_item(idx)
        if not pos:
            await query.answer("Позиция не найдена", show_alert=True)
            return
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        item["images"] = []
        positions[pos] = item
        cfg["positions"] = positions
        save_extra_training(cfg)
        await _ui_update(
            update,
            context,
            f"Картинки для {pos}: 0.\nОтправьте фото (можно несколько). Чтобы завершить, нажмите «Назад».",
            reply_markup=_build_extra_training_images_kb(idx)
        )
        return


async def handle_extra_training(update: Update, context: ContextTypes.DEFAULT_TYPE, idx: Optional[int] = None) -> None:
    with SessionLocal() as session:
        user = register_user(update, session)
        position = None
        assigned_pos = None
        wk_id = week_id_from_date(upcoming_sunday())
        assignment = _assignment_for_user(session, wk_id, user.user_id)
        assigned_pos = assignment["position"] if assignment else None
        if idx is not None and 0 <= idx < len(POSITIONS):
            requested = POSITIONS[idx]
            if assigned_pos and requested != assigned_pos:
                await _ui_update(
                    update,
                    context,
                    "Доп. обучение доступно только для вашей назначенной позиции.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
                )
                return
            position = requested
        if not position:
            position = assigned_pos
        if not position:
            await _ui_update(
                update,
                context,
                "Доп. обучение недоступно: позиция не определена.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return
        extra = load_extra_training()
        item = (extra.get("positions") or {}).get(position, {})
        if not isinstance(item, dict) or not item.get("enabled", False):
            await _ui_update(
                update,
                context,
                f"Доп. обучение для позиции «{position}» сейчас отключено.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return
        text = str(item.get("text") or "").strip()
        images = item.get("images") or []
        links = item.get("links") or []
        if images:
            for fid in images:
                try:
                    await context.bot.send_photo(chat_id=user.user_id, photo=fid)
                except Exception:
                    pass
        if not text and not images:
            text = "Материал пока не добавлен."
        rows: list[list[InlineKeyboardButton]] = []
        if isinstance(links, list):
            for ln in links:
                label = str(ln.get("label") or "").strip()
                url = str(ln.get("url") or "").strip()
                if not label or not url:
                    continue
                rows.append([InlineKeyboardButton(text=label, url=url)])
        rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])
        await _ui_update(
            update,
            context,
            f"🎓 Доп. обучение — {position}\n\n{text}",
            reply_markup=InlineKeyboardMarkup(rows)
        )


async def handle_extra_training_text_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("extra_edit") or {}
    pos = data.get("pos")
    idx = data.get("idx")
    if not pos or idx is None:
        context.user_data.pop("extra_edit", None)
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("extra_edit", None)
        await _ui_update(update, context, "Изменение отменено.", reply_markup=InlineKeyboardMarkup([
            [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")]
        ]))
        await _delete_user_message(update, context)
        return
    if not raw:
        await _ui_update(
            update,
            context,
            "Текст не может быть пустым. Отправьте новый текст или 'отмена'.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")]])
        )
        return
    cfg = load_extra_training()
    positions = cfg.get("positions") if isinstance(cfg, dict) else {}
    if not isinstance(positions, dict):
        positions = {}
    item = positions.get(pos, {}) if isinstance(positions, dict) else {}
    if not isinstance(item, dict):
        item = {"enabled": False, "text": "", "images": []}
    item["text"] = raw
    positions[pos] = item
    cfg["positions"] = positions
    save_extra_training(cfg)
    context.user_data.pop("extra_edit", None)
    await _ui_update(update, context, "Текст сохранён.", reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:view:{idx}")]
    ]))
    await _delete_user_message(update, context)


async def handle_extra_training_photo(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("extra_images") or {}
    pos = data.get("pos")
    idx = data.get("idx")
    if not pos or idx is None:
        return
    if not update.message or not update.message.photo:
        return
    file_id = update.message.photo[-1].file_id
    if not file_id:
        return
    cfg = load_extra_training()
    positions = cfg.get("positions") if isinstance(cfg, dict) else {}
    if not isinstance(positions, dict):
        positions = {}
    item = positions.get(pos, {}) if isinstance(positions, dict) else {}
    if not isinstance(item, dict):
        item = {"enabled": False, "text": "", "images": []}
    images = item.get("images") or []
    if not isinstance(images, list):
        images = []
    images.append(file_id)
    item["images"] = images
    positions[pos] = item
    cfg["positions"] = positions
    save_extra_training(cfg)
    await _ui_update(
        update,
        context,
        f"Картинки для {pos}: {len(images)}.\nОтправьте ещё фото или нажмите «Назад».",
        reply_markup=_build_extra_training_images_kb(idx)
    )


async def handle_extra_training_link_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("extra_link_edit") or {}
    pos = data.get("pos")
    idx = data.get("idx")
    mode = data.get("mode")
    link_idx = data.get("link_idx")
    if not pos or idx is None or mode not in {"add", "edit"}:
        context.user_data.pop("extra_link_edit", None)
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("extra_link_edit", None)
        await _ui_update(
            update,
            context,
            "Изменение отменено.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:links:{idx}")]])
        )
        await _delete_user_message(update, context)
        return
    if "|" in raw:
        label, url = [p.strip() for p in raw.split("|", 1)]
    else:
        label, url = "", raw.strip()
    if not label or not url:
        if not url:
            await _ui_update(
                update,
                context,
                "Ссылка не может быть пустой. Формат: Название | https://example.com",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"extra:links:{idx}")]])
            )
            return
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url):
        url = "https://" + url
    if not label:
        parsed = urlparse(url)
        label = parsed.netloc or url
        if len(label) > 32:
            label = label[:32] + "…"
    cfg = load_extra_training()
    positions = cfg.get("positions") if isinstance(cfg, dict) else {}
    if not isinstance(positions, dict):
        positions = {}
    item = positions.get(pos, {}) if isinstance(positions, dict) else {}
    if not isinstance(item, dict):
        item = {"enabled": False, "text": "", "images": [], "links": []}
    links = item.get("links") or []
    if not isinstance(links, list):
        links = []
    if mode == "add":
        links.append({"label": label, "url": url})
    else:
        if link_idx is None or link_idx < 0 or link_idx >= len(links):
            await _ui_update(
                update,
                context,
                "Ссылка не найдена.",
                reply_markup=_build_extra_training_links_kb(idx, links)
            )
            context.user_data.pop("extra_link_edit", None)
            return
        links[link_idx] = {"label": label, "url": url}
    item["links"] = links
    positions[pos] = item
    cfg["positions"] = positions
    save_extra_training(cfg)
    context.user_data.pop("extra_link_edit", None)
    await _ui_update(
        update,
        context,
        "Ссылка сохранена.",
        reply_markup=_build_extra_training_links_kb(idx, links)
    )
    await _delete_user_message(update, context)

def eligible_active_users(session) -> list[User]:
    q = session.query(User).filter(User.is_active == True)
    q = q.filter(User.role != "sound")
    if not ALLOW_ADMIN_ASSIGNMENTS:
        q = q.filter(User.role != "admin")
    return q.all()


def eligible_active_user_ids(session) -> list[int]:
    return [u.user_id for u in eligible_active_users(session)]


def _rotation_lock_map(session, wk_id: str) -> dict[str, RotationLock]:
    rows = session.query(RotationLock).filter(RotationLock.week_id == wk_id).all()
    return {r.position: r for r in rows if r.position in POSITIONS}


def _locked_positions(session, wk_id: str) -> dict[str, int]:
    return {pos: row.user_id for pos, row in _rotation_lock_map(session, wk_id).items() if row.user_id}

def _rotation_hold_map(session) -> dict[str, RotationHold]:
    rows = session.query(RotationHold).filter(RotationHold.remaining > 0).all()
    return {r.position: r for r in rows if r.position in POSITIONS}


def _held_positions(session) -> dict[str, int]:
    return {pos: row.user_id for pos, row in _rotation_hold_map(session).items() if row.user_id}


def _set_position_hold(session, pos: str, user_id: int, remaining: int, set_by: int) -> None:
    if remaining <= 0:
        _clear_position_hold(session, pos)
        return
    row = session.query(RotationHold).filter(RotationHold.position == pos).first()
    if not row:
        row = RotationHold(position=pos, user_id=user_id, remaining=remaining, set_by=set_by)
    row.user_id = user_id
    row.remaining = remaining
    row.set_by = set_by
    session.add(row)
    session.commit()


def _sync_hold_user(session, pos: str, user_id: int) -> None:
    row = session.query(RotationHold).filter(RotationHold.position == pos).first()
    if not row:
        return
    row.user_id = user_id
    session.add(row)
    session.commit()


def _clear_position_hold(session, pos: str) -> None:
    session.query(RotationHold).filter(RotationHold.position == pos).delete()
    session.commit()


def _decrement_holds_after_service(session, wk_id: str) -> None:
    existing = session.query(NotifyMsg).filter(
        NotifyMsg.week_id == wk_id,
        NotifyMsg.msg_type == "hold_dec"
    ).first()
    if existing:
        return
    holds = session.query(RotationHold).filter(RotationHold.remaining > 0).all()
    for h in holds:
        h.remaining = max(0, int(h.remaining) - 1)
        if h.remaining <= 0:
            session.delete(h)
        else:
            session.add(h)
    session.add(NotifyMsg(user_id=0, week_id=wk_id, msg_type="hold_dec", msg_id=0))
    session.commit()


def _rotation_pair_map(session, wk_id: str) -> dict[str, RotationPair]:
    rows = session.query(RotationPair).filter(RotationPair.week_id == wk_id).all()
    return {r.position: r for r in rows if r.position in POSITIONS and r.partner_user_id}


def _rotation_pair_for_user(session, wk_id: str, uid: int) -> RotationPair | None:
    return session.query(RotationPair).filter(
        RotationPair.week_id == wk_id,
        RotationPair.partner_user_id == uid
    ).first()


def _assigned_user_ids(session, wk_id: str) -> set[int]:
    ids = {r.user_id for r in session.query(Rotation).filter(Rotation.week_id == wk_id).all() if r.user_id}
    ids.update({r.partner_user_id for r in session.query(RotationPair).filter(RotationPair.week_id == wk_id).all() if r.partner_user_id})
    return ids


def _service_part_label(part: Optional[str]) -> str:
    return SERVICE_PART_LABELS.get(part or "", "")


def _service_part_text(part: Optional[str]) -> str:
    return SERVICE_PART_TEXT.get(part or "", "")


def _assignment_for_user(session, wk_id: str, uid: int) -> dict | None:
    rot = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == uid).first()
    if rot and rot.position:
        pair = _rotation_pair_map(session, wk_id).get(rot.position)
        return {
            "position": rot.position,
            "partner_id": pair.partner_user_id if pair else None,
            "part": pair.primary_part if pair else None,
            "partner_part": pair.partner_part if pair else None,
            "is_partner": False,
        }
    pair = _rotation_pair_for_user(session, wk_id, uid)
    if pair and pair.position:
        primary = session.query(Rotation).filter(
            Rotation.week_id == wk_id,
            Rotation.position == pair.position
        ).first()
        return {
            "position": pair.position,
            "partner_id": primary.user_id if primary else None,
            "part": pair.partner_part,
            "partner_part": pair.primary_part,
            "is_partner": True,
        }
    return None


def _position_assignments_with_pairs(session, wk_id: str) -> list[dict]:
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
    pos_to_uid = {r.position: r.user_id for r in rows if r.position in POSITIONS}
    pair_map = _rotation_pair_map(session, wk_id)
    out: list[dict] = []
    for pos in POSITIONS:
        pair = pair_map.get(pos)
        out.append({
            "position": pos,
            "primary_uid": pos_to_uid.get(pos),
            "partner_uid": pair.partner_user_id if pair else None,
            "primary_part": pair.primary_part if pair else None,
            "partner_part": pair.partner_part if pair else None,
        })
    return out


def _build_assignment_message(
    session,
    wk_id: str,
    uid: int,
    include_rsvp: bool = False,
    include_arrival: bool = True,
) -> str | None:
    assignment = _assignment_for_user(session, wk_id, uid)
    if not assignment:
        return None
    name = _display_name(session, uid)
    date_ru = format_date_ru(date_from_week_id(wk_id))
    pos = assignment["position"]
    partner_id = assignment.get("partner_id")
    part_text = _service_part_text(assignment.get("part"))
    if partner_id:
        partner_name = _display_name(session, partner_id)
        text = (
            f"Привет, {name}! В это воскресенье, {date_ru}, ты служишь на позиции «{pos}» "
            f"в паре с {partner_name}."
        )
        if part_text:
            text += f"\nТвоя часть: {part_text}."
        else:
            text += "\nАдминистратор распределит части служения (прославление/проповедь)."
        if include_arrival:
            text += "\n\n⏰ Приезжай вовремя (к 9:00) и вместе с напарником помогите всё настроить."
    else:
        text = f"Привет, {name}! В это воскресенье, {date_ru}, ты служишь на позиции «{pos}»."
        if include_arrival:
            text += "\n\n⏰ Пожалуйста, постарайся приехать к 9:00, чтобы успеть всё настроить."
    if include_rsvp:
        text += "\nПодтверди, пожалуйста, сможешь ли ты служить."
    return text

def _carry_over_locks(session, wk_id: str) -> None:
    prev_wk_id = previous_week_id_from_week_id(wk_id)
    existing = {r.position for r in session.query(RotationLock).filter(RotationLock.week_id == wk_id).all()}
    prev_locks = session.query(RotationLock).filter(RotationLock.week_id == prev_wk_id).all()
    changed = False
    for lock in prev_locks:
        if not lock.user_id:
            continue
        if lock.position in existing:
            continue
        u = session.get(User, lock.user_id)
        if not u or not u.is_active:
            continue
        session.add(RotationLock(
            week_id=wk_id,
            position=lock.position,
            user_id=lock.user_id,
            locked_by=lock.locked_by
        ))
        changed = True
    if changed:
        session.commit()


def _set_position_lock(session, wk_id: str, pos: str, user_id: int, locked_by: int) -> None:
    row = session.query(RotationLock).filter(
        RotationLock.week_id == wk_id,
        RotationLock.position == pos
    ).first()
    if not row:
        row = RotationLock(week_id=wk_id, position=pos, user_id=user_id, locked_by=locked_by)
    else:
        row.user_id = user_id
        row.locked_by = locked_by
    session.add(row)
    session.commit()


def _clear_position_lock(session, wk_id: str, pos: str) -> None:
    session.query(RotationLock).filter(
        RotationLock.week_id == wk_id,
        RotationLock.position == pos
    ).delete()
    session.commit()


def register_user(update: Update, session) -> User:
    uid = update.effective_user.id
    user = session.get(User, uid)
    if user:
        if is_admin(uid) and user.role != "admin":
            user.role = "admin"
            session.commit()
        if user.role == "user":
            user.role = "media"
            session.commit()
        return user
    user = User(
        user_id=uid,
        username=update.effective_user.username,
        full_name=update.effective_user.full_name,
        role="admin" if is_admin(uid) else "media",
    )
    session.add(user)
    session.commit()
    return user


def get_last_sunday(d: date | None = None) -> date:
    d = d or date.today()
    return d + timedelta(days=(6 - d.weekday())) if d.weekday() <= 6 else d


def get_rest_weeks_for_user(user_id: int, session, up_to_date: date | None = None) -> int:
    up_to_date = up_to_date or date.today()
    last_service = session.query(ServiceHistory).filter(
        ServiceHistory.user_id == user_id,
        ServiceHistory.status == "served"
    ).order_by(ServiceHistory.service_date.desc()).first()
    if not last_service:
        return 99  # never served → maximum priority
    delta = up_to_date - last_service.service_date
    return max(0, delta.days // 7)


def get_last_week_serving_team(session, target_week_id: str) -> List[int]:
    prev_week_id = previous_week_id_from_week_id(target_week_id)
    prev_date = date_from_week_id(prev_week_id)
    rows = session.query(ServiceHistory).filter(
        ServiceHistory.service_date == prev_date,
        ServiceHistory.status == "served"
    ).all()
    return sorted({r.user_id for r in rows if r.user_id})


def generate_smart_rotation(
    all_user_ids: List[int],
    last_serving_team: List[int],
    session,
    target_date: date,
    slots: Optional[int] = None
) -> List[int]:
    slots = SLOTS_PER_WEEK if slots is None else max(0, slots)
    must_serve = [u for u in all_user_ids if u not in last_serving_team]

    remaining_slots = max(0, slots - len(must_serve))
    available_users = [u for u in last_serving_team if get_rest_weeks_for_user(u, session, target_date) >= 1]
    priority_users = sorted(available_users, key=lambda x: get_rest_weeks_for_user(x, session, target_date), reverse=True)

    selected = must_serve + priority_users[:remaining_slots]
    if len(selected) < slots:
        remaining = [u for u in all_user_ids if u not in selected]
        selected += remaining[: slots - len(selected)]

    return selected[:slots]


def _position_usage_counts(session, before_date: date) -> dict[int, dict[str, int]]:
    rows = session.query(ServiceHistory).filter(
        ServiceHistory.status == "served"
    ).all()
    seen: set[tuple[int, str, date]] = set()
    counts: dict[int, dict[str, int]] = {}
    for r in rows:
        if r.user_id is None:
            continue
        if not r.position or r.position not in POSITIONS:
            continue
        if r.service_date and r.service_date >= before_date:
            continue
        key = (r.user_id, r.position, r.service_date)
        if key in seen:
            continue
        seen.add(key)
        counts.setdefault(r.user_id, {})
        counts[r.user_id][r.position] = counts[r.user_id].get(r.position, 0) + 1
    return counts


def _assign_positions_balanced(
    team_ids: List[int],
    session,
    target_date: date,
    locked_positions: Optional[dict[str, int]] = None,
    last_pos_by_user: Optional[dict[int, str]] = None
) -> List[Tuple[Optional[int], str]]:
    locked_positions = locked_positions or {}
    last_pos_by_user = last_pos_by_user or {}
    locked_user_ids = {uid for uid in locked_positions.values() if uid}
    free_positions = [p for p in POSITIONS if p not in locked_positions]
    free_users = [uid for uid in team_ids if uid not in locked_user_ids]

    assignments: dict[str, Optional[int]] = {pos: locked_positions.get(pos) for pos in POSITIONS}
    if not free_positions or not free_users:
        return [(assignments.get(pos), pos) for pos in POSITIONS]

    if len(free_users) > len(free_positions):
        free_users = free_users[:len(free_positions)]

    if len(free_users) == 1:
        uid = free_users[0]
        last_pos = last_pos_by_user.get(uid)
        if last_pos in free_positions:
            assignments[last_pos] = uid
            return [(assignments.get(pos), pos) for pos in POSITIONS]

    counts = _position_usage_counts(session, target_date)
    same_pos_penalty = 1000

    best_perm: Optional[tuple[str, ...]] = None
    best_score: Optional[int] = None
    for perm in itertools.permutations(free_positions, len(free_users)):
        score = 0
        for uid, pos in zip(free_users, perm):
            score += counts.get(uid, {}).get(pos, 0)
            last_pos = last_pos_by_user.get(uid)
            if last_pos and last_pos in free_positions and last_pos == pos:
                score += same_pos_penalty
        if best_score is None or score < best_score:
            best_score = score
            best_perm = perm

    if best_perm:
        for uid, pos in zip(free_users, best_perm):
            assignments[pos] = uid

    return [(assignments.get(pos), pos) for pos in POSITIONS]


def assign_positions(
    team_ids: List[int],
    session=None,
    target_date: Optional[date] = None,
    locked_positions: Optional[dict[str, int]] = None,
    last_pos_by_user: Optional[dict[int, str]] = None
) -> List[Tuple[Optional[int], str]]:
    if session and target_date:
        return _assign_positions_balanced(team_ids, session, target_date, locked_positions, last_pos_by_user)
    return list(zip(team_ids, POSITIONS))


def _build_rotation_assignments(session, wk_id: str, target_date: date) -> List[Tuple[Optional[int], str]]:
    hold_map = _rotation_hold_map(session)
    for pos, hold in list(hold_map.items()):
        u = session.get(User, hold.user_id) if hold.user_id else None
        if not u or not u.is_active:
            _clear_position_hold(session, pos)
            hold_map.pop(pos, None)
    locked_positions = {pos: hold.user_id for pos, hold in hold_map.items() if hold.user_id}
    locked_user_ids = {uid for uid in locked_positions.values() if uid}
    all_user_ids = eligible_active_user_ids(session)
    for uid in locked_user_ids:
        if uid not in all_user_ids:
            all_user_ids.append(uid)
    pool = [uid for uid in all_user_ids if uid not in locked_user_ids]
    last_team = get_last_week_serving_team(session, wk_id)
    last_team = [uid for uid in last_team if uid in pool]
    slots_needed = max(0, SLOTS_PER_WEEK - len(locked_positions))
    team = generate_smart_rotation(pool, last_team, session, target_date, slots=slots_needed)
    prev_wk_id = previous_week_id_from_week_id(wk_id)
    prev_rows = session.query(Rotation).filter(Rotation.week_id == prev_wk_id).all()
    last_pos_by_user = {r.user_id: r.position for r in prev_rows if r.user_id}
    return assign_positions(
        team,
        session=session,
        target_date=target_date,
        locked_positions=locked_positions,
        last_pos_by_user=last_pos_by_user
    )


def save_rotation_with_history(session, wk_id: str, assignments: List[Tuple[int, str]], service_date: date) -> None:
    session.query(Rotation).filter(Rotation.week_id == wk_id).delete()
    for order, (uid_i, pos) in enumerate(assignments, start=1):
        u = session.get(User, uid_i) if uid_i is not None else None
        if u and (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
            session.add(Rotation(week_id=wk_id, user_id=None, position=pos, serving_order=order))
            continue
        session.add(Rotation(week_id=wk_id, user_id=uid_i, position=pos, serving_order=order))
        if uid_i is None:
            continue
    session.commit()


def _upsert_fairness_reasons(session, wk_id: str, service_date: date) -> None:
    session.query(FairnessReason).filter(FairnessReason.week_id == wk_id).delete()

    rotations = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
    assigned_ids = {r.user_id for r in rotations}
    eligible_ids = set(eligible_active_user_ids(session))

    def reason_for(uid: int, served: bool) -> str:
        rest_weeks = get_rest_weeks_for_user(uid, session, service_date)
        if served:
            if rest_weeks >= 1:
                return f"Служит: у него {rest_weeks} нед. без служения"
            return "Служит: в приоритете после прошлой недели"
        else:
            if rest_weeks == 0:
                return "Отдых: служил на прошлой неделе"
            return f"Отдых: очередь — есть {rest_weeks} нед. отдыха"

    for uid in sorted(eligible_ids):
        served = uid in assigned_ids
        session.add(FairnessReason(
            week_id=wk_id,
            user_id=uid,
            role='served' if served else 'rested',
            reason=reason_for(uid, served),
        ))
    session.commit()


async def send_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    text = (
        "Доступные команды:\n"
        "/start — открыть меню\n"
        "/id — показать ваш User ID\n"
        "/help — помощь\n"
        "/stats — статистика (админы)\n"
        "/force_rotate — принудительная ротация (админы)\n"
        "/preview_rotation — предпросмотр ротации (админы)\n"
    )
    await _ui_update(update, context, text, reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]
    ]))


async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await show_main_menu(update, context, note="Добро пожаловать в медиа-бот!")


async def cmd_id(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _ui_update(update, context, f"Ваш User ID: {update.effective_user.id}", reply_markup=InlineKeyboardMarkup([
        [InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]
    ]))


def _split_text_chunks(text: str, limit: int = 3500) -> list[str]:
    if len(text) <= limit:
        return [text]
    chunks: list[str] = []
    buf: list[str] = []
    acc = 0
    for para in text.split("\n\n"):
        if acc + len(para) + 2 > limit and buf:
            chunks.append("\n\n".join(buf))
            buf = [para]
            acc = len(para)
        else:
            buf.append(para)
            acc += len(para) + 2
    if buf:
        chunks.append("\n\n".join(buf))
    return chunks


def _build_instr_nav_kb(page: int, total: int, is_admin_flag: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instr:page:{page-1}"))
    if (page + 1) < total:
        nav.append(InlineKeyboardButton(text="Вперёд ➡️", callback_data=f"instr:page:{page+1}"))
    if nav:
        rows.append(nav)
    back_target = "menu:admin" if is_admin_flag else "menu:home"
    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data=back_target)])
    return InlineKeyboardMarkup(rows)


async def handle_instruction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        today = date.today()
        wk_id = week_id_from_date(today)
        with SessionLocal() as session:
            user = register_user(update, session)
            assignment = _assignment_for_user(session, wk_id, user.user_id)
            if not assignment:
                if user.role == "sound":
                    await _ui_update(update, context, "Если ты из звука — сделай хороший звук, и да пребудет с тобой Христос! 🙌", reply_markup=_build_instr_nav_kb(0, 1, False))
                    return
                text = (
                    "На это воскресенье у тебя нет назначенной позиции. "
                    "Твое служение сегодня — в зале: поклонение, Слово, молитва, причастие. "
                    "Благословений!"
                )
                await _ui_update(update, context, text, reply_markup=_build_instr_nav_kb(0, 1, False))
                return
            position = assignment["position"]
            try:
                data = load_full_instructions()  # type: ignore[name-defined]
            except Exception:
                data = {}
            common_txt = data.get("common", "") if isinstance(data, dict) else ""
            pos_txt = (data.get("positions", {}) if isinstance(data, dict) else {}).get(position, "")

            if not pos_txt and not common_txt:
                tasks = load_instructions().get(position, [])
                if tasks:
                    lines = [f"Инструктаж — {position}", ""]
                    for i, t in enumerate(tasks, 1):
                        lines.append(f"{i}. {t}")
                    await _ui_update(update, context, "\n".join(lines), reply_markup=_build_instr_nav_kb(0, 1, False))
                else:
                    await _ui_update(update, context, "Инструктаж для вашей позиции пока пуст.", reply_markup=_build_instr_nav_kb(0, 1, False))
                return

            parts = []
            if common_txt:
                parts.append("Для всех служителей по приходу:\n" + common_txt.strip())
            if pos_txt:
                parts.append(f"\n{position}:\n" + pos_txt.strip())
            text = "\n\n".join(parts)

            chunks = _split_text_chunks(text)
            context.user_data["instr_chunks"] = chunks
            context.user_data["instr_page"] = 0
            await _ui_update(update, context, chunks[0], reply_markup=_build_instr_nav_kb(0, len(chunks), False))
            return

    instructions = load_instructions()
    lines = ["Инструктажи по позициям (кратко):"]
    for pos in POSITIONS:
        tasks = instructions.get(pos, [])
        lines.append(f"\n• {pos}:")
        for i, t in enumerate(tasks, 1):
            lines.append(f"  {i}. {t}")
    lines.append("\nТипы пользователей: 🎬 Видео, 🎚 Звук, ⭐ Админ. Звукари не попадают в ротацию медиа, но участвуют в дежурствах и получают уведомления.")
    lines.append("(Полные инструкции доступны обычным пользователям по их позиции. При необходимости добавьте/обновите через редактор.)")
    text = "\n".join(lines)
    chunks = _split_text_chunks(text)
    context.user_data["instr_chunks"] = chunks
    context.user_data["instr_page"] = 0
    await _ui_update(update, context, chunks[0], reply_markup=_build_instr_nav_kb(0, len(chunks), True))


async def on_instruction_close(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if data.startswith("instr:page:"):
        try:
            page = int(data.split(":")[2])
        except Exception:
            return
        chunks = context.user_data.get("instr_chunks") or []
        if not isinstance(chunks, list) or not chunks:
            return
        page = max(0, min(page, len(chunks) - 1))
        context.user_data["instr_page"] = page
        await query.edit_message_text(
            chunks[page],
            reply_markup=_build_instr_nav_kb(page, len(chunks), is_admin(update.effective_user.id))
        )
        _remember_ui_message(context, query.message)
        return
    if is_admin(update.effective_user.id):
        await show_admin_menu(update, context)
    else:
        await show_main_menu(update, context)


def _build_settings_keyboard(days_selected: List[int], time_selected: str, is_admin_flag: bool, auto_day: int, auto_time: str) -> InlineKeyboardMarkup:
    day_labels = ["ПН","ВТ","СР","ЧТ","ПТ","СБ"]
    rows = []
    for i in range(0, 6, 3):
        row = []
        for d in range(i, min(i+3, 6)):
            mark = "✅" if d in days_selected else "⬜"
            row.append(InlineKeyboardButton(text=f"{mark} {day_labels[d]}", callback_data=f"set:day:{d}"))
        rows.append(row)
    time_row = [
        InlineKeyboardButton(text=("✅ " if time_selected == t else "") + t, callback_data=f"set:time:{t}")
        for t in ["09:00","10:00","12:00","18:00"]
    ]
    rows.append(time_row)
    if is_admin_flag:
        rows.append([InlineKeyboardButton(text="— Авто‑конец —", callback_data="set:noop")])
        day_labels7 = ["ПН","ВТ","СР","ЧТ","ПТ","СБ","ВС"]
        row = []
        for d in range(7):
            mark = "✅" if d == auto_day else "⬜"
            row.append(InlineKeyboardButton(text=f"{mark} {day_labels7[d]}", callback_data=f"set:auto_day:{d}"))
            if len(row) == 4:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
        time_row2 = [
            InlineKeyboardButton(text=("✅ " if auto_time == t else "") + t, callback_data=f"set:auto_time:{t}")
            for t in ["10:00","12:00","15:00","18:00","21:00"]
        ]
        rows.append(time_row2)
    rows.append([InlineKeyboardButton(text="💾 Сохранить", callback_data="set:save")])
    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(rows)


def _load_duty_queue(session) -> tuple[list[int], int]:
    row = session.query(DutyOrder).first()
    if not row:
        return [], 0
    try:
        q = json.loads(row.queue or "[]")
    except Exception:
        q = []
    cur = row.cursor or 0
    if cur < 0:
        cur = 0
    if q:
        cur = min(cur, len(q) - 1)
    else:
        cur = 0
    return q, cur


def _advance_duty_on_absence(session, absent_uid: int) -> Optional[int]:
    q, cur = _load_duty_queue(session)
    if not q:
        return None
    if q[cur] == absent_uid:
        cur = (cur + 1) % len(q)
        _save_duty_queue(session, q, cur)
        return q[cur]
    try:
        idx = q.index(absent_uid)
        if idx != cur:
            nxt = (cur + 1) % len(q)
            q[idx], q[nxt] = q[nxt], q[idx]
            _save_duty_queue(session, q, cur)
            return q[cur]
    except ValueError:
        pass
    return q[cur]


def _save_duty_queue(session, q: list[int], cur: int) -> None:
    row = session.query(DutyOrder).first()
    if not row:
        row = DutyOrder(queue=json.dumps(q), cursor=cur)
        session.add(row)
    else:
        row.queue = json.dumps(q)
        row.cursor = max(0, min(cur, max(0, len(q)-1)))
    session.commit()


def _ensure_duty_candidates(session) -> list[int]:
    users = session.query(User).filter(User.is_active == True).all()
    ids: list[int] = []
    for u in users:
        dp = session.query(DutyPref).filter(DutyPref.user_id == u.user_id).first()
        if not dp:
            dp = DutyPref(user_id=u.user_id, enabled=False)
            session.add(dp)
            session.commit()
        if dp.enabled:
            ids.append(u.user_id)
    return ids


def _sync_queue_with_enabled(session) -> tuple[list[int], int]:
    enabled = set(_ensure_duty_candidates(session))
    q, cur = _load_duty_queue(session)
    q_new = [uid for uid in q if uid in enabled]
    for uid in sorted(enabled - set(q_new)):
        q_new.append(uid)
    if not q_new:
        cur = 0
    else:
        cur = min(cur, len(q_new) - 1)
    _save_duty_queue(session, q_new, cur)
    return q_new, cur


def _build_duties_keyboard(session) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    enabled_ids = set(_ensure_duty_candidates(session))
    users = session.query(User).filter(User.is_active == True).order_by(User.full_name.asc()).all()
    for u in users:
        name = u.full_name or u.username or str(u.user_id)
        mark = "✅" if u.user_id in enabled_ids else "⬜"
        rows.append([InlineKeyboardButton(text=f"{mark} {name}", callback_data=f"duty:toggle:{u.user_id}")])
    rows.append([
        InlineKeyboardButton(text="📋 Показать очередь", callback_data="duty:show"),
        InlineKeyboardButton(text="➡️ Следующий", callback_data="duty:next"),
    ])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(rows)


def _format_duty_queue_preview(session) -> str:
    q, cur = _load_duty_queue(session)
    if not q:
        return "Очередь пуста. Отметьте участников и нажмите 'Перемешать очередь'."
    lines = ["Очередь дежурств (коморка):"]
    for i, uid in enumerate(q):
        name = _display_name(session, uid)
        ptr = " ← следующий" if i == cur else ""
        lines.append(f"{i+1}. {name}{ptr}")
    return "\n".join(lines)


async def handle_admin_duties(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        await _ui_update(
            update,
            context,
            "Участники дежурств по коморке: отметьте нужных и управляйте очередью.",
            reply_markup=_build_duties_keyboard(session)
        )

async def on_duty_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if not data.startswith("duty:"):
        return
    if query.message:
        _remember_ui_message(context, query.message)
    if not is_admin(update.effective_user.id):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    with SessionLocal() as session:
        if data.startswith("duty:toggle:"):
            uid = int(data.split(":")[2])
            rec = session.query(DutyPref).filter(DutyPref.user_id == uid).first()
            if not rec:
                rec = DutyPref(user_id=uid, enabled=True)
            else:
                rec.enabled = not rec.enabled
            session.add(rec)
            session.commit()
            _sync_queue_with_enabled(session)
            try:
                await query.edit_message_reply_markup(reply_markup=_build_duties_keyboard(session))
            except Exception:
                pass
            return
        if data == "duty:show":
            q, cur = _load_duty_queue(session)
            if not q:
                await query.edit_message_text("Очередь пуста. Отметьте участников для участия в дежурствах.", reply_markup=_build_duties_keyboard(session))
                return
            rows = []
            for i, uid in enumerate(q):
                name = _display_name(session, uid)
                ptr = " ← следующий" if i == cur else ""
                rows.append([InlineKeyboardButton(text=f"{i+1}. {name}{ptr}", callback_data=f"duty:pick:{i}")])
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="duty:back")])
            await query.edit_message_text("Очередь дежурств. Выберите участника, которому хотите задать номер:", reply_markup=InlineKeyboardMarkup(rows))
            return
        if data == "duty:back":
            try:
                await query.edit_message_text(_format_duty_queue_preview(session), reply_markup=_build_duties_keyboard(session))
            except Exception:
                pass
            return
        if data == "duty:next":
            q, cur = _load_duty_queue(session)
            if not q:
                await query.answer("Очередь пуста", show_alert=False)
                return
            cur = (cur + 1) % len(q)
            _save_duty_queue(session, q, cur)
            try:
                await query.edit_message_text(_format_duty_queue_preview(session), reply_markup=_build_duties_keyboard(session))
            except Exception:
                pass
            return
        if data.startswith("duty:pick:"):
            idx = int(data.split(":")[2])
            q, cur = _load_duty_queue(session)
            nums = list(range(1, len(q)+1))
            rows = []
            for i in range(0, len(nums), 5):
                row = []
                for n in nums[i:i+5]:
                    row.append(InlineKeyboardButton(text=str(n), callback_data=f"duty:setpos:{idx}:{n-1}"))
                rows.append(row)
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="duty:show")])
            await query.edit_message_text("Выберите новый номер для участника:", reply_markup=InlineKeyboardMarkup(rows))
            return
        if data.startswith("duty:setpos:"):
            _, _, idx_str, newpos_str = data.split(":")
            idx, newpos = int(idx_str), int(newpos_str)
            q, cur = _load_duty_queue(session)
            if 0 <= idx < len(q) and 0 <= newpos < len(q) and idx != newpos:
                q[idx], q[newpos] = q[newpos], q[idx]
                _save_duty_queue(session, q, cur)
            await query.edit_message_text(_format_duty_queue_preview(session), reply_markup=_build_duties_keyboard(session))
            return

def _build_settings_keyboard_for(uid: int, days_selected: List[int], time_selected: str) -> InlineKeyboardMarkup:
    day_labels = ["ПН","ВТ","СР","ЧТ","ПТ","СБ"]
    rows = []
    for i in range(0, 6, 3):
        row = []
        for d in range(i, min(i+3, 6)):
            mark = "✅" if d in days_selected else "⬜"
            row.append(InlineKeyboardButton(text=f"{mark} {day_labels[d]}", callback_data=f"setu:{uid}:day:{d}"))
        rows.append(row)
    time_row = [
        InlineKeyboardButton(text=("✅ " if time_selected == t else "") + t, callback_data=f"setu:{uid}:time:{t}")
        for t in ["09:00","10:00","12:00","18:00"]
    ]
    rows.append(time_row)
    rows.append([InlineKeyboardButton(text="💾 Сохранить", callback_data=f"setu:{uid}:save")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return InlineKeyboardMarkup(rows)


async def handle_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    with SessionLocal() as session:
        user = register_user(update, session)
        sel_days = [int(x) for x in (user.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
        sel_time = user.notification_time or DEFAULT_NOTIFICATION_TIME
        auto_day = int(_get_setting(session, "auto_end_day", str(AUTO_END_DAY)))
        auto_time = _get_setting(session, "auto_end_time", AUTO_END_TIME)
        await _ui_update(
            update,
            context,
            "Настройки: уведомления и авто‑конец.",
            reply_markup=_build_settings_keyboard(sel_days, sel_time, user.role == "admin", auto_day, auto_time),
        )


async def on_settings_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data
    if query.message:
        _remember_ui_message(context, query.message)
    with SessionLocal() as session:
        uid = update.effective_user.id
        user = session.get(User, uid) or User(user_id=uid)
        if not user.username and update.effective_user:
            user.username = update.effective_user.username
            user.full_name = update.effective_user.full_name
        sel_days = [int(x) for x in (user.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
        sel_time = user.notification_time or DEFAULT_NOTIFICATION_TIME
        auto_day = int(_get_setting(session, "auto_end_day", str(AUTO_END_DAY)))
        auto_time = _get_setting(session, "auto_end_time", AUTO_END_TIME)

        if data == "set:noop":
            return

        if data.startswith("set:day:"):
            d = int(data.split(":")[2])
            if d in sel_days:
                sel_days.remove(d)
            else:
                if len(sel_days) >= 2:
                    await query.answer("Можно выбрать не более двух дней", show_alert=False)
                else:
                    sel_days.append(d)
            user.notification_days = ",".join(str(x) for x in sorted(sel_days))
            session.add(user)
            session.commit()
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard(sel_days, sel_time, user.role == "admin", auto_day, auto_time))
            return

        if data.startswith("set:time:"):
            sel_time = data.split(":")[2]
            user.notification_time = sel_time
            session.add(user)
            session.commit()
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard(sel_days, sel_time, user.role == "admin", auto_day, auto_time))
            return

        if data.startswith("set:auto_day:"):
            if user.role != "admin":
                await query.answer("Доступ запрещён", show_alert=True)
                return
            auto_day = int(data.split(":")[2])
            _set_setting(session, "auto_end_day", str(auto_day))
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard(sel_days, sel_time, True, auto_day, auto_time))
            return

        if data.startswith("set:auto_time:"):
            if user.role != "admin":
                await query.answer("Доступ запрещён", show_alert=True)
                return
            auto_time = data.split(":")[2]
            _set_setting(session, "auto_end_time", auto_time)
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard(sel_days, sel_time, True, auto_day, auto_time))
            return

        if data == "set:close":
            await show_main_menu(update, context)
            return

        if data == "set:save":
            auto_msg = ""
            if user.role == "admin":
                auto_msg = f", авто‑конец: день={auto_day}, время={auto_time}"
            await query.edit_message_text(
                f"Сохранено. Уведомления: дни={user.notification_days or DEFAULT_NOTIFICATION_DAYS}, время={user.notification_time or DEFAULT_NOTIFICATION_TIME}{auto_msg}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return


async def handle_start_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    today = date.today()
    if today.weekday() != 6:  # Sunday=6
        await _ui_update(
            update,
            context,
            "Функция доступна только в воскресенье.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
        )
        return

    with SessionLocal() as session:
        user = register_user(update, session)
        wk_id = week_id_from_date(today)
        assignment = _assignment_for_user(session, wk_id, user.user_id)
        if not assignment:
            sound_line = "Если ты из звука — сделай хороший звук, и да пребудет с тобой Христос! 🙌"
            if user.role == "sound":
                await _ui_update(
                    update,
                    context,
                    sound_line,
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
                )
                return
            await _ui_update(
                update,
                context,
                "Сегодня у тебя нет позиции. Твое служение — в зале: поклонение, Слово, молитва, причастие. Благословений!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return
        position = assignment["position"]
        instr_map = load_instructions()
        tasks_conf = instr_map.get(position, [])
        progress = session.query(ServiceProgress).filter(
            ServiceProgress.user_id == user.user_id,
            ServiceProgress.service_date == today
        ).first()
        if not progress:
            progress = ServiceProgress(
                user_id=user.user_id,
                service_date=today,
                position=position,
                completed_tasks=json.dumps([]),
                all_tasks=json.dumps(tasks_conf, ensure_ascii=False),
                is_completed=False,
            )
            session.add(progress)
            session.commit()
        else:
            prev_tasks = json.loads(progress.all_tasks or "[]")
            prev_completed = set(json.loads(progress.completed_tasks or "[]"))
            prev_done_texts = {prev_tasks[i] for i in prev_completed if 0 <= i < len(prev_tasks)}
            new_completed_idx = [i for i, t in enumerate(tasks_conf) if t in prev_done_texts]
            progress.position = position
            progress.all_tasks = json.dumps(tasks_conf, ensure_ascii=False)
            progress.completed_tasks = json.dumps(sorted(new_completed_idx))
            progress.is_completed = (len(new_completed_idx) == len(tasks_conf) and len(tasks_conf) > 0)
            session.commit()

        all_tasks = json.loads(progress.all_tasks or "[]")
        completed = set(json.loads(progress.completed_tasks or "[]"))
        keyboard = []
        for idx, task in enumerate(all_tasks):
            mark = "✅" if idx in completed else "⬜"
            keyboard.append([
                InlineKeyboardButton(text=f"{mark} {task}", callback_data=f"chk:{progress.id}:{idx}:{1 if idx in completed else 0}")
            ])
        if not keyboard:
            keyboard = [[InlineKeyboardButton(text="Нет задач", callback_data="chk:noop")]]
        keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])

        await _ui_update(
            update,
            context,
            "Интерактивный чек-лист: отметьте все выполненные пункты.",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )


async def on_checklist_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if not data.startswith("chk:"):
        return
    if data == "chk:noop":
        return
    if query.message and not data.startswith("chk:ack:"):
        _remember_ui_message(context, query.message)

    if data.startswith("chk:ack:"):
        parts = data.split(":")
        uid = update.effective_user.id
        if len(parts) == 3:
            wk_id = parts[2]
            windows = ["1030", "1050"]
        else:
            window = parts[2]
            wk_id = parts[3]
            windows = [window]
        with SessionLocal() as session:
            for win in windows:
                ack_type = f"chk_ack_{win}"
                rec = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == uid,
                    NotifyMsg.week_id == wk_id,
                    NotifyMsg.msg_type == ack_type
                ).first()
                if not rec:
                    rec = NotifyMsg(user_id=uid, week_id=wk_id, msg_type=ack_type, msg_id=0)
                    session.add(rec)
                rem_type = f"chk_rem_{win}"
                rem = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == uid,
                    NotifyMsg.week_id == wk_id,
                    NotifyMsg.msg_type == rem_type
                ).first()
                if rem:
                    try:
                        await context.bot.delete_message(chat_id=uid, message_id=rem.msg_id)
                    except Exception:
                        pass
                    session.delete(rem)
            session.commit()
        try:
            await query.delete_message()
        except Exception:
            pass
        await query.answer("Ок, напоминания остановлены.", show_alert=False)
        return

    parts = data.split(":")
    progress_id = None
    task_idx = None
    legacy_date = None
    if len(parts) >= 4:
        progress_id = int(parts[1])
        task_idx = int(parts[2])
    elif len(parts) == 3:
        legacy_date = parts[1]
        task_idx = int(parts[2])
    else:
        return

    with SessionLocal() as session:
        if progress_id is not None:
            item = session.query(ServiceProgress).filter(ServiceProgress.id == progress_id).first()
        else:
            try:
                sdate = datetime.fromisoformat(legacy_date).date()
            except Exception:
                return
            uid = update.effective_user.id
            item = session.query(ServiceProgress).filter(
                ServiceProgress.user_id == uid,
                ServiceProgress.service_date == sdate
            ).first()
        if not item:
            await query.edit_message_text(
                "Чек-лист не найден.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return
        all_tasks = json.loads(item.all_tasks or "[]")
        completed = set(json.loads(item.completed_tasks or "[]"))
        if task_idx in completed:
            completed.remove(task_idx)
        else:
            completed.add(task_idx)
        item.completed_tasks = json.dumps(sorted(list(completed)))
        item.is_completed = len(completed) == len(all_tasks) and len(all_tasks) > 0
        session.commit()
        keyboard = []
        for i, task in enumerate(all_tasks):
            mark = "✅" if i in completed else "⬜"
            keyboard.append([
                InlineKeyboardButton(text=f"{mark} {task}", callback_data=f"chk:{item.id}:{i}:{1 if i in completed else 0}")
            ])
        keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])
        footer = "Все пункты выполнены!" if item.is_completed else "Отмечайте пункты"
        await query.edit_message_text(
            f"Интерактивный чек-лист. {footer}",
            reply_markup=InlineKeyboardMarkup(keyboard)
        )
        _remember_ui_message(context, query.message)

async def on_rsvp_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    try:
        _, wk_id, uid_str, decision = data.split(":")
        uid = int(uid_str)
    except Exception:
        return
    if uid != update.effective_user.id:
        return
    with SessionLocal() as session:
        rec = session.query(Rsvp).filter(Rsvp.user_id == uid, Rsvp.week_id == wk_id).first()
        if not rec:
            rec = Rsvp(user_id=uid, week_id=wk_id, status="unknown")
            session.add(rec)
            session.commit()
        if decision == "yes":
            rec.status = "yes"
        elif decision == "sick":
            rec.status = "sick"
        else:
            rec.status = "no"
        session.add(rec)
        session.commit()
        u_obj = session.get(User, uid)
        name = (u_obj.full_name or u_obj.username or str(uid)) if u_obj else str(uid)
        if rec.status in ("no", "sick"):
            assignment = _assignment_for_user(session, wk_id, uid)
            if assignment:
                pos = assignment["position"]
                is_partner = bool(assignment.get("is_partner"))
                if decision == "sick":
                    try:
                        service_dt = date_from_week_id(wk_id)
                        session.add(ServiceHistory(user_id=uid, service_date=service_dt, position=pos, status='skipped_sick'))
                        session.commit()
                    except Exception:
                        pass
                    try:
                        sick_name = name
                        text_sick = (
                            f"🩺 {sick_name}, узнали, что тебе нездоровится. Мы молимся о твоём скорейшем восстановлении — ‘ранами Его мы исцелились’ (Ис.53:5). 🙏\n"
                            f"Сегодня тебя заменят на позиции «{pos}». Если получится — присоединись к нам онлайн на эфир служения. 💒\n"
                            f"Да укрепит тебя Господь и даст мир! 💛"
                        )
                        await context.bot.send_message(chat_id=uid, text=text_sick)
                    except Exception:
                        pass
                    try:
                        recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all() if u.user_id != uid]
                        recipients = list({*recipients, *get_admin_ids_all()} - {uid})
                        date_ru = format_date_ru(date_from_week_id(wk_id))
                        pray_text = (
                            f"🙏 Друзья, прошу помолиться. Сегодня {name} приболел(а) и не сможет быть с нами на служении {date_ru}.\n"
                            f"Попросим Господа о скором полном восстановлении: ‘ранами Его мы исцелились’ (Ис.53:5).\n"
                            f"Поддержим в молитве и благословим! 💒"
                        )
                        for rid in recipients:
                            try:
                                await context.bot.send_message(chat_id=rid, text=pray_text)
                            except Exception:
                                pass
                    except Exception:
                        pass
                idx = POSITIONS.index(pos) if pos in POSITIONS else None
                _, assignments = ensure_rotation(session)
                current_team = _assigned_user_ids(session, wk_id)
                if is_partner:
                    if idx is not None:
                        prompt = (
                            f"RSVP: {name} 🤒 заболел(а). Нужно обновить напарника на позиции {pos}."
                            if decision == "sick" else
                            f"RSVP: {name} ❌ не будет. Нужно обновить напарника на позиции {pos}."
                        )
                        kb = InlineKeyboardMarkup([
                            [InlineKeyboardButton(text="🛠 Открыть позицию", callback_data=f"adm:pos:{idx}")]
                        ])
                        for admin_id in get_admin_ids_all():
                            try:
                                await context.bot.send_message(chat_id=admin_id, text=prompt, reply_markup=kb)
                            except Exception:
                                pass
                else:
                    cands = _candidates_for_position(session, exclude=current_team)
                    if cands:
                        new_uid = cands[0]
                        u_new = session.get(User, new_uid)
                        if not (u_new and (u_new.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS)) and idx is not None:
                            confirm_kb = InlineKeyboardMarkup([
                                [
                                    InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"adm:confirm_replace:{idx}:{uid}:{new_uid}:1"),
                                    InlineKeyboardButton(text="🙊 Без уведомления", callback_data=f"adm:confirm_replace:{idx}:{uid}:{new_uid}:0")
                                ],
                                [
                                    InlineKeyboardButton(text="🔄 Выбрать другого", callback_data=f"adm:pos:{idx}"),
                                    InlineKeyboardButton(text="❌ Отмена", callback_data="adm:edit")
                                ]
                            ])
                            prompt = (
                                f"RSVP: {name} 🤒 заболел(а). Предлагаем заменить на {_display_name(session, new_uid)} (позиция {pos}). Подтвердить?"
                                if decision == "sick" else
                                f"RSVP: {name} ❌ не будет. Предлагаем заменить на {_display_name(session, new_uid)} (позиция {pos}). Подтвердить?"
                            )
                            for admin_id in get_admin_ids_all():
                                try:
                                    await context.bot.send_message(chat_id=admin_id, text=prompt, reply_markup=confirm_kb)
                                except Exception:
                                    pass
        full_date = date_from_week_id(wk_id).strftime('%Y-%m-%d')
        text_admin = (
            f"RSVP: {name} 🤒 заболел(а) и не будет на служении {full_date}." if rec.status == "sick"
            else f"RSVP: {name} ❌ не будет на служении {full_date}." if rec.status == "no"
            else f"RSVP: {name} ✅ будет на служении {full_date}."
        )
        for admin_id in get_admin_ids_all():
            try:
                await context.bot.send_message(chat_id=admin_id, text=text_admin)
            except Exception:
                pass
        if rec.status in ("no", "sick"):
            try:
                new_duty = _advance_duty_on_absence(session, uid)
                if new_duty and new_duty != uid:
                    date_ru = format_date_ru(date_from_week_id(wk_id))
                    text = (
                        f"🧹 Обновление дежурства по коморке — {date_ru}.\n\n"
                        f"Теперь дежурный: {_display_name(session, new_duty)}. Спасибо за готовность помочь!"
                    )
                    for admin_id in get_admin_ids_all():
                        try:
                            await context.bot.send_message(chat_id=admin_id, text=text)
                        except Exception:
                            pass
            except Exception:
                pass
        ack = "Спасибо за подтверждение! До встречи в воскресенье." if rec.status == "yes" else "Спасибо! Мы передали информацию администратору."
        try:
            await query.edit_message_reply_markup(reply_markup=None)
            await context.bot.send_message(chat_id=uid, text=ack)
        except Exception:
            pass


def _build_stats_keyboard(active: str) -> InlineKeyboardMarkup:
    def btn(key: str, label: str) -> InlineKeyboardButton:
        prefix = "✅ " if active == key else ""
        return InlineKeyboardButton(text=prefix + label, callback_data=f"stats:{key}")
    return InlineKeyboardMarkup([
        [btn("table", "Таблица"), btn("positions", "Позиции")],
        [btn("dates", "Даты"), btn("list", "Список")],
        [InlineKeyboardButton(text="🧹 Сбросить статистику", callback_data="stats:reset")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]
    ])


def _stats_table_text(session) -> str:
    users = session.query(User).filter(User.is_active == True).all()
    lines = ["Сводная таблица (служил):"]
    for u in users:
        if u.role == "sound":
            continue
        if (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
            continue
        served = session.query(ServiceHistory).filter(
            ServiceHistory.user_id == u.user_id,
            ServiceHistory.status == "served"
        ).count()
        lines.append(f"• {_display_name(session, u.user_id)} — {served}")
    return "\n".join(lines) if len(lines) > 1 else "Сводная таблица (служил):\nПока всё по нолям."


def _stats_positions_text(session) -> str:
    tz = ZoneInfo(TIMEZONE)
    cutoff = datetime.now(tz).date() + timedelta(days=1)
    counts = _position_usage_counts(session, cutoff)
    users = session.query(User).filter(User.is_active == True).all()
    lines = ["Служения по позициям:"]
    for u in users:
        if u.role == "sound":
            continue
        if (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
            continue
        per_pos = counts.get(u.user_id, {})
        parts = [f"{pos}: {per_pos.get(pos, 0)}" for pos in POSITIONS]
        lines.append(f"• {_display_name(session, u.user_id)} — " + ", ".join(parts))
    return "\n".join(lines) if len(lines) > 1 else "Служения по позициям:\nПока нет данных."


def _stats_dates_view(session) -> tuple[str, InlineKeyboardMarkup]:
    rows = session.query(ServiceHistory.service_date).filter(
        ServiceHistory.status == "served"
    ).distinct().order_by(ServiceHistory.service_date.desc()).limit(30).all()
    dates = [r[0] for r in rows if r and r[0]]
    today = datetime.now(ZoneInfo(TIMEZONE)).date()
    dates = [d for d in dates if d <= today]
    if not dates:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Таблица", callback_data="stats:table")]])
        return "Нет данных по датам.", kb
    lines = ["Выберите дату служения:"]
    buttons: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for d in dates:
        label = d.strftime("%d.%m.%y")
        row.append(InlineKeyboardButton(text=label, callback_data=f"stats:date:{d.isoformat()}"))
        if len(row) == 2:
            buttons.append(row)
            row = []
    if row:
        buttons.append(row)
    buttons.append([
        InlineKeyboardButton(text="⬅️ Таблица", callback_data="stats:table"),
        InlineKeyboardButton(text="🎯 Позиции", callback_data="stats:positions")
    ])
    return "\n".join(lines), InlineKeyboardMarkup(buttons)


def _stats_date_detail_view(session, service_date: date) -> tuple[str, InlineKeyboardMarkup]:
    rows = session.query(ServiceHistory).filter(
        ServiceHistory.service_date == service_date,
        ServiceHistory.status == "served"
    ).all()
    best: dict[tuple[int, str], str] = {}
    for r in rows:
        if not r.position:
            continue
        u = session.get(User, r.user_id)
        if not u:
            continue
        if u.role == "sound":
            continue
        if (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
            continue
        key = (r.user_id, r.position)
        best[key] = r.status
    if not best:
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ К датам", callback_data="stats:dates")]])
        return f"Служение {service_date.strftime('%d.%m.%y')}: нет данных.", kb
    def pos_order(p: str) -> int:
        return POSITIONS.index(p) if p in POSITIONS else 999
    items = sorted(best.items(), key=lambda x: (pos_order(x[0][1]), x[0][1], x[0][0]))
    lines = [f"Служение {service_date.strftime('%d.%m.%y')}:"]
    for (uid, pos), status in items:
        mark = {"served": "✅"}.get(status, "•")
        lines.append(f"• {pos} — {_display_name(session, uid)} {mark}")
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(text="⬅️ К датам", callback_data="stats:dates"),
         InlineKeyboardButton(text="📊 Таблица", callback_data="stats:table")]
    ])
    return "\n".join(lines), kb

async def cmd_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        text = _stats_table_text(session)
        kb = _build_stats_keyboard("table")
        await _ui_update(update, context, text, reply_markup=kb)


async def on_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    uid = query.from_user.id
    if not is_admin(uid):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    if query.message:
        _remember_ui_message(context, query.message)
    action = query.data or ""  # stats:table | stats:list | stats:positions | stats:dates | stats:date:YYYY-MM-DD
    with SessionLocal() as session:
        if action == "stats:reset":
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(text="✅ Сбросить", callback_data="stats:reset_confirm")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data="stats:table")]
            ])
            try:
                await query.edit_message_text("Сбросить всю статистику служений? Это действие необратимо.", reply_markup=kb)
            except Exception:
                await query.message.reply_text("Сбросить всю статистику служений? Это действие необратимо.", reply_markup=kb)
            return
        if action == "stats:reset_confirm":
            session.query(ServiceHistory).delete()
            session.commit()
            text = _stats_table_text(session)
            kb = _build_stats_keyboard("table")
            try:
                await query.edit_message_text("Статистика очищена.\n\n" + text, reply_markup=kb)
            except Exception:
                await query.message.reply_text("Статистика очищена.\n\n" + text, reply_markup=kb)
            return
        if action == "stats:table":
            text = _stats_table_text(session)
            kb = _build_stats_keyboard("table")
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await query.message.reply_text(text, reply_markup=kb)
            return
        if action == "stats:positions":
            text = _stats_positions_text(session)
            kb = _build_stats_keyboard("positions")
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await query.message.reply_text(text, reply_markup=kb)
            return
        if action == "stats:dates":
            text, kb = _stats_dates_view(session)
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await query.message.reply_text(text, reply_markup=kb)
            return
        if action.startswith("stats:date:"):
            date_str = action.split(":", 2)[2]
            try:
                d = datetime.fromisoformat(date_str).date()
            except Exception:
                await query.answer("Неверная дата", show_alert=True)
                return
            text, kb = _stats_date_detail_view(session, d)
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await query.message.reply_text(text, reply_markup=kb)
            return
        if action == "stats:list":
            wk_id, assignments = ensure_rotation(session)
            lines = ["Список на ближайшее воскресенье:"]
            for item in _position_assignments_with_pairs(session, wk_id):
                pos = item["position"]
                primary_uid = item.get("primary_uid")
                partner_uid = item.get("partner_uid")
                if primary_uid:
                    u = session.get(User, primary_uid)
                    if u and u.role == "sound":
                        continue
                    name = _display_name(session, primary_uid)
                    if partner_uid:
                        partner_name = _display_name(session, partner_uid)
                        lines.append(f"• {pos} — {name} + {partner_name}")
                    else:
                        lines.append(f"• {pos} — {name}")
                elif partner_uid:
                    lines.append(f"• {pos} — {_display_name(session, partner_uid)}")
            elig = eligible_active_users(session)
            assigned_ids = _assigned_user_ids(session, wk_id)
            resters = [u for u in elig if u.user_id not in assigned_ids][:3]
            if resters:
                lines.append("")
                lines.append("Отдыхают:")
                for u in resters:
                    lines.append(f"• {_display_name(session, u.user_id)}")
            kb = _build_stats_keyboard("list")
            try:
                await query.edit_message_text("\n".join(lines), reply_markup=kb)
            except Exception:
                await query.message.reply_text("\n".join(lines), reply_markup=kb)
            return
    await query.answer()

async def cmd_force_rotate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return

    with SessionLocal() as session:
        target_date = upcoming_sunday()  # формируем на ближайшее воскресенье
        wk_id = week_id_from_date(target_date)
        assignments = _build_rotation_assignments(session, wk_id, target_date)

        save_rotation_with_history(session, wk_id, assignments, target_date)

        lines = [f"Ротация на {target_date.strftime('%Y-%m-%d')}:"]
        for uid_i, pos in assignments:
            lines.append(f"• {_display_name(session, uid_i)} → {pos}")
        await _ui_update(
            update,
            context,
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )


async def cmd_preview_rotation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return

    with SessionLocal() as session:
        target_date = upcoming_sunday()
        wk_id = week_id_from_date(target_date)
        assignments = _build_rotation_assignments(session, wk_id, target_date)
        lines = [f"Предпросмотр ротации на {target_date.strftime('%Y-%m-%d')}:"]
        for uid_i, pos in assignments:
            lines.append(f"• {_display_name(session, uid_i)} → {pos}")
        await _ui_update(
            update,
            context,
            "\n".join(lines),
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )



def _display_name(session, uid: Optional[int]) -> str:
    if uid is None:
        return "—"
    u = session.get(User, uid)
    return (u.full_name or u.username or str(uid)) if u else str(uid)


def get_upcoming_rotation(session) -> Tuple[str, list[Tuple[int, str]]]:
    target_date = upcoming_sunday()
    wk_id = week_id_from_date(target_date)
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
    return wk_id, [(r.user_id, r.position) for r in rows]


def ensure_rotation(session) -> Tuple[str, list[Tuple[int, str]]]:
    target_date = upcoming_sunday()
    wk_id = week_id_from_date(target_date)
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
    if rows:
        existing_positions = {r.position for r in rows}
        missing = [p for p in POSITIONS if p not in existing_positions]
        if missing:
            for pos in missing:
                session.add(Rotation(
                    week_id=wk_id,
                    user_id=None,
                    position=pos,
                    serving_order=POSITIONS.index(pos) + 1
                ))
            session.commit()
            rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
        order_map = {pos: i + 1 for i, pos in enumerate(POSITIONS)}
        updated = False
        for r in rows:
            desired = order_map.get(r.position)
            if desired and r.serving_order != desired:
                r.serving_order = desired
                session.add(r)
                updated = True
        if updated:
            session.commit()
        rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
        return wk_id, [(r.user_id, r.position) for r in rows]
    assignments = _build_rotation_assignments(session, wk_id, target_date)
    save_rotation_with_history(session, wk_id, assignments, target_date)
    return wk_id, assignments


def _build_positions_editor(session) -> InlineKeyboardMarkup:
    wk_id, assignments = ensure_rotation(session)
    pos_to_uid = {pos: uid for uid, pos in assignments}
    hold_map = _rotation_hold_map(session)
    pair_map = _rotation_pair_map(session, wk_id)
    buttons = []
    for idx, pos in enumerate(POSITIONS):
        uid = pos_to_uid.get(pos)
        hold = hold_map.get(pos)
        hold_icon = f"⏳{hold.remaining}" if hold and hold.remaining else ""
        pair = pair_map.get(pos)
        partner_uid = pair.partner_user_id if pair else None
        label = f"{hold_icon} {pos}: {_display_name(session, uid)}".strip()
        if partner_uid:
            label += f" + {_display_name(session, partner_uid)}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"adm:pos:{idx}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:back")])
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:admin")])
    return InlineKeyboardMarkup(buttons)


def _candidates_for_position(session, exclude: set[int]) -> list[int]:
    target_date = upcoming_sunday()
    users = eligible_active_users(session)
    uids = [u.user_id for u in users if u.user_id not in exclude]
    ranked = sorted(uids, key=lambda x: get_rest_weeks_for_user(x, session, target_date), reverse=True)
    return ranked


def _candidates_for_pair(session, wk_id: str) -> list[int]:
    target_date = upcoming_sunday()
    assigned = _assigned_user_ids(session, wk_id)
    users = eligible_active_users(session)
    uids = [u.user_id for u in users if u.user_id not in assigned]
    ranked = sorted(uids, key=lambda x: get_rest_weeks_for_user(x, session, target_date), reverse=True)
    return ranked


def _build_position_change_view(session, idx: int) -> tuple[str, InlineKeyboardMarkup]:
    pos = POSITIONS[idx]
    wk_id, assignments = ensure_rotation(session)
    hold_map = _rotation_hold_map(session)
    pair_map = _rotation_pair_map(session, wk_id)
    current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
    uid_to_pos = {uid_i: p for uid_i, p in assignments if uid_i}
    for p, pair in pair_map.items():
        if pair and pair.partner_user_id:
            uid_to_pos[pair.partner_user_id] = f"{p} (пара)"
    cands = _candidates_for_position(session, exclude=set())[:40]
    rows: list[list[InlineKeyboardButton]] = []
    if pos in hold_map:
        rows.append([InlineKeyboardButton(text="❌ Снять фиксацию", callback_data=f"adm:hold_clear:{idx}")])
    else:
        rows.append([InlineKeyboardButton(text="⏳ Зафиксировать на N служений", callback_data=f"adm:hold_set:{idx}")])
    if current_uid:
        rows.append([InlineKeyboardButton(text=f"🤒 Пометить заболел ({_display_name(session, current_uid)})", callback_data=f"adm:sick:{idx}:{current_uid}")])
        pair = pair_map.get(pos)
        partner_uid = pair.partner_user_id if pair else None
        if partner_uid:
            rows.append([InlineKeyboardButton(text="🧩 Части служения (пара)", callback_data=f"adm:pair_parts:{idx}")])
            rows.append([InlineKeyboardButton(text="❌ Удалить напарника", callback_data=f"adm:pair_remove:{idx}")])
        else:
            rows.append([InlineKeyboardButton(text="➕ Добавить напарника", callback_data=f"adm:pair_add:{idx}")])
    for u in cands:
        note = ""
        assigned_pos = uid_to_pos.get(u)
        if assigned_pos and assigned_pos != pos:
            note = f" • зан. {assigned_pos}"
        rows.append([InlineKeyboardButton(text=_display_name(session, u) + note, callback_data=f"adm:set:{idx}:{u}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")])
    title = f"Позиция: {pos}."
    if current_uid:
        base = f"Сейчас: {_display_name(session, current_uid)}"
        pair = pair_map.get(pos)
        if pair and pair.partner_user_id:
            parts = []
            primary_part = _service_part_label(pair.primary_part)
            partner_part = _service_part_label(pair.partner_part)
            if primary_part or partner_part:
                parts = [f"{primary_part or '—'}/{partner_part or '—'}"]
            base += f" + {_display_name(session, pair.partner_user_id)}"
            if parts:
                base += f" ({parts[0]})"
        title = f"{title} {base}."
    return f"{title} Выберите замену:", InlineKeyboardMarkup(rows)


async def handle_admin_rotation_view(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        wk_id, assignments = ensure_rotation(session)
        target_date = upcoming_sunday()
        lines = [f"Ротация на {target_date.strftime('%Y-%m-%d')}:"]
        hold_map = _rotation_hold_map(session)
        rsvp_rows = {r.user_id: r.status for r in session.query(Rsvp).filter(Rsvp.week_id == wk_id).all()}
        for item in _position_assignments_with_pairs(session, wk_id):
            pos = item["position"]
            primary_uid = item.get("primary_uid")
            partner_uid = item.get("partner_uid")
            hold = hold_map.get(pos)
            lock_icon = f"⏳{hold.remaining} " if hold and hold.remaining else ""
            if primary_uid:
                primary_mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(primary_uid, "unknown"), "❓")
            else:
                primary_mark = "—"
            if partner_uid:
                partner_mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(partner_uid, "unknown"), "❓")
                parts = ""
                p1 = _service_part_label(item.get("primary_part"))
                p2 = _service_part_label(item.get("partner_part"))
                if p1 or p2:
                    parts = f" ({p1 or '—'}/{p2 or '—'})"
                lines.append(
                    f"• {lock_icon}{primary_mark} {_display_name(session, primary_uid)} + "
                    f"{partner_mark} {_display_name(session, partner_uid)} → {pos}{parts}"
                )
            else:
                lines.append(f"• {lock_icon}{primary_mark} {_display_name(session, primary_uid)} → {pos}")
        eligible = [
            u for u in session.query(User).filter(User.is_active == True).all()
            if (u.role != "admin" or ALLOW_ADMIN_ASSIGNMENTS) and (u.role != "sound")
        ]
        assigned_set = _assigned_user_ids(session, wk_id)
        others = [u for u in eligible if u.user_id not in assigned_set]
        if others:
            lines.append("\nОстальные:")
            for u in others:
                mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(u.user_id, "unknown"), "❓")
                lines.append(f"• {mark} {_display_name(session, u.user_id)}")
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(text="🔁 Сгенерировать заново", callback_data="adm:gen")],
            [InlineKeyboardButton(text="🛠 Редактировать", callback_data="adm:edit")],
            [InlineKeyboardButton(text="❔ Спросить всех", callback_data="adm:ask_all")],
            [InlineKeyboardButton(text="📨 Разослать позиции", callback_data="adm:ask_all_pos")],
            [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]
        ])
        await _ui_update(update, context, "\n".join(lines), reply_markup=kb)


async def handle_admin_manual_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        text = (
            "Выберите позицию для изменения.\n\n"
            "Подсказка: можно назначать любого участника (в т.ч. того, кто сейчас отдыхает). "
            "Правила справедливости не ограничивают ручные замены. "
            "Замок закрепляет человека на позиции при автогенерации."
        )
        await _ui_update(update, context, text, reply_markup=_build_positions_editor(session))



def _birthdays_sorted(people: list[dict], today: date) -> list[dict]:
    def _key(p: dict) -> tuple[int, str]:
        next_dt = _next_birthday_date(p, today)
        if not next_dt:
            return (9999, (p.get("name") or "").lower())
        return ((next_dt - today).days, (p.get("name") or "").lower())
    return sorted(people, key=_key)


def _build_birthdays_menu_kb(people: list[dict], today: date) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for p in _birthdays_sorted(people, today):
        label = f"{_format_bday_date(p)} — {p.get('name') or 'Без имени'}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"bday:view:{p.get('id')}")])
    rows.append([InlineKeyboardButton(text="➕ Добавить", callback_data="bday:add")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="bday:close")])
    return InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="➕ Добавить", callback_data="bday:add")]])


def _build_bday_detail(entry: dict, today: date) -> tuple[str, InlineKeyboardMarkup]:
    next_dt = _next_birthday_date(entry, today)
    days_left = (next_dt - today).days if next_dt else None
    age = _birthday_age(entry, next_dt) if next_dt else None
    gender = entry.get("gender", "m")
    gender_label = "Мужской" if gender == "m" else "Женский"
    age_label = f"{age}" if age is not None else "неизвестен"
    next_label = next_dt.strftime("%d.%m.%Y") if next_dt else "—"
    days_label = f"{days_left} дн." if days_left is not None else "—"
    lines = [
        f"Имя: {entry.get('name') or '—'}",
        f"Дата: {_format_bday_date(entry)}",
        f"Ближайший ДР: {next_label} (через {days_label})",
        f"Исполнится: {age_label}",
        f"Пол: {gender_label}",
        f"Исключения админов: {len(entry.get('exclude_admin_ids', []))}",
    ]
    gid = entry.get("id")
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(text="✏️ Имя", callback_data=f"bday:edit_name:{gid}"),
            InlineKeyboardButton(text="📅 Дата", callback_data=f"bday:edit_date:{gid}"),
        ],
        [
            InlineKeyboardButton(
                text=("✅ ♂️ М" if gender == "m" else "⬜ ♂️ М"),
                callback_data=f"bday:gender:{gid}:m"
            ),
            InlineKeyboardButton(
                text=("✅ ♀️ Ж" if gender == "f" else "⬜ ♀️ Ж"),
                callback_data=f"bday:gender:{gid}:f"
            ),
        ],
        [InlineKeyboardButton(text="🚫 Исключения", callback_data=f"bday:excl:{gid}")],
        [InlineKeyboardButton(text="📣 Сбор на подарок", callback_data=f"bday:fund:{gid}")],
        [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"bday:del:{gid}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="bday:back")],
    ])
    return "\n".join(lines), kb


def _bday_fund_key(entry: dict, target_date: date) -> str:
    return f"fund:{target_date.isoformat()}:{entry.get('id')}"


def _bday_fund_message(target_date: date) -> str:
    date_label = format_date_ru(target_date)
    date_short = target_date.strftime("%d.%m")
    return (
        "💛 Скоро день рождения в медиа‑команде.\n"
        f"Дата: {date_label} ({date_short}).\n\n"
        "Если есть на сердце поучаствовать:\n"
        f"• Карта: {BIRTHDAY_FUND_CARD}\n"
        f"• СБП: {BIRTHDAY_FUND_SBP} ({BIRTHDAY_FUND_BANK}, {BIRTHDAY_FUND_NAME})\n\n"
        "Подпишите перевод: «подарок». Спасибо! 🙏"
    )


def _match_bday_user(session, entry: dict) -> Optional[User]:
    name = (entry.get("name") or "").strip()
    if not name:
        return None
    name_l = name.lower()
    users = session.query(User).filter(User.is_active == True).all()
    exact_full = [u for u in users if (u.full_name or "").strip().lower() == name_l]
    if len(exact_full) == 1:
        return exact_full[0]
    exact_uname = [u for u in users if (u.username or "").strip().lstrip("@").lower() == name_l]
    if len(exact_uname) == 1:
        return exact_uname[0]
    contains_full = [u for u in users if name_l and name_l in (u.full_name or "").strip().lower()]
    if len(contains_full) == 1:
        return contains_full[0]
    return None

def _build_bday_add_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(text="❌ Отмена", callback_data="bday:cancel_add")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="bday:back")],
    ])


def _build_bday_edit_kb(entry_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(text="❌ Отмена", callback_data=f"bday:cancel_edit:{entry_id}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")],
    ])


def _parse_bday_gender(raw: str) -> str | None:
    v = raw.strip().lower()
    if v in {"м", "m", "male", "муж"}:
        return "m"
    if v in {"ж", "f", "female", "жен"}:
        return "f"
    return None


def _parse_bday_input(text: str) -> tuple[str, int, int, int | None, str | None] | None:
    parts = [p.strip() for p in text.split("|") if p.strip()]
    name = ""
    date_part = ""
    gender = None
    if len(parts) >= 2:
        name = parts[0]
        date_part = parts[1]
        if len(parts) >= 3:
            gender = _parse_bday_gender(parts[2])
    else:
        m = re.search(r"(\d{1,2}\.\d{1,2}(?:\.\d{4})?)", text)
        if not m:
            return None
        date_part = m.group(1)
        name = text[:m.start()].strip(" -—|,")
        if not name:
            name = text[m.end():].strip(" -—|,")
    if not name:
        return None
    parsed = _parse_bday_date(date_part)
    if not parsed:
        return None
    day, month, year = parsed
    return name, day, month, year, gender


async def handle_birthdays_admin(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    context.user_data.pop("bday_add", None)
    context.user_data.pop("bday_edit", None)
    people = load_birthdays()
    today = date.today()
    text = "Дни рождения: выберите человека для изменения или добавьте нового."
    await _ui_update(update, context, text, reply_markup=_build_birthdays_menu_kb(people, today))


async def _send_bday_detail_message(update: Update, context: ContextTypes.DEFAULT_TYPE, entry: dict):
    text, kb = _build_bday_detail(entry, date.today())
    await _ui_update(update, context, text, reply_markup=kb)


async def handle_bday_add_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("bday_add", None)
        await handle_birthdays_admin(update, context)
        return
    parsed = _parse_bday_input(raw)
    if not parsed:
        await _ui_update(
            update,
            context,
            "Формат: Имя | ДД.ММ[.ГГГГ] | м/ж (пол необязателен)",
            reply_markup=_build_bday_add_kb()
        )
        return
    name, day, month, year, gender = parsed
    people = load_birthdays()
    entry = {
        "id": _next_bday_id(people),
        "name": name,
        "day": day,
        "month": month,
        "year": year,
        "gender": gender or "m",
        "exclude_admin_ids": [],
    }
    people.append(entry)
    save_birthdays(people)
    context.user_data.pop("bday_add", None)
    await _send_bday_detail_message(update, context, entry)
    await _delete_user_message(update, context)


async def handle_bday_edit_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("bday_edit") or {}
    entry_id = data.get("id")
    field = data.get("field")
    if not entry_id or field not in {"name", "date"}:
        context.user_data.pop("bday_edit", None)
        await handle_birthdays_admin(update, context)
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("bday_edit", None)
        await handle_birthdays_admin(update, context)
        return
    people = load_birthdays()
    entry = next((p for p in people if p.get("id") == entry_id), None)
    if not entry:
        context.user_data.pop("bday_edit", None)
        await handle_birthdays_admin(update, context)
        return
    if field == "name":
        if not raw:
            await _ui_update(
                update,
                context,
                "Имя не может быть пустым.",
                reply_markup=_build_bday_edit_kb(entry_id)
            )
            return
        entry["name"] = raw
    if field == "date":
        parsed = _parse_bday_date(raw)
        if not parsed:
            await _ui_update(
                update,
                context,
                "Формат даты: ДД.ММ или ДД.ММ.ГГГГ",
                reply_markup=_build_bday_edit_kb(entry_id)
            )
            return
        day, month, year = parsed
        entry["day"] = day
        entry["month"] = month
        entry["year"] = year
    save_birthdays(people)
    context.user_data.pop("bday_edit", None)
    await _send_bday_detail_message(update, context, _normalize_birthday_entry(entry))
    await _delete_user_message(update, context)


async def handle_hold_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("hold_edit") or {}
    pos = data.get("pos")
    idx = data.get("idx")
    user_id = data.get("user_id")
    if not pos or idx is None or not user_id:
        context.user_data.pop("hold_edit", None)
        return
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("hold_edit", None)
        with SessionLocal() as session:
            text, kb = _build_position_change_view(session, idx)
        await _ui_update(update, context, "Фиксация отменена.", reply_markup=kb)
        await _delete_user_message(update, context)
        return
    try:
        count = int(raw)
    except Exception:
        await _ui_update(
            update,
            context,
            "Введите целое число (например 2). 0 — отмена.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")]])
        )
        return
    with SessionLocal() as session:
        if count <= 0:
            _clear_position_hold(session, pos)
        else:
            _set_position_hold(session, pos, user_id, count, uid)
        text, kb = _build_position_change_view(session, idx)
    context.user_data.pop("hold_edit", None)
    await _ui_update(update, context, "Фиксация сохранена.", reply_markup=kb)
    await _delete_user_message(update, context)


async def handle_admin_contact_input(update: Update, context: ContextTypes.DEFAULT_TYPE):
    admin_id = context.user_data.get("admin_msg_to")
    if not admin_id:
        return
    text = (update.message.text or "").strip()
    if not text:
        await _ui_update(
            update,
            context,
            "Сообщение не может быть пустым.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:home")]])
        )
        return
    sender = update.effective_user
    sender_name = sender.full_name or sender.username or str(sender.id)
    sender_uname = f"@{sender.username}" if sender.username else "—"
    payload = (
        "✉️ Сообщение от пользователя:\n"
        f"Имя: {sender_name}\n"
        f"Username: {sender_uname}\n"
        f"User ID: {sender.id}\n\n"
        f"{text}"
    )
    try:
        await context.bot.send_message(chat_id=int(admin_id), text=payload)
    except Exception:
        pass
    context.user_data.pop("admin_msg_to", None)
    await _ui_update(update, context, "Сообщение отправлено админу.", reply_markup=_build_main_menu_kb(is_admin(sender.id)))
    await _delete_user_message(update, context)


async def on_bday_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = update.effective_user.id
    if not is_admin(uid):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    if query.message:
        _remember_ui_message(context, query.message)
    data = query.data or ""
    people = load_birthdays()
    if data == "bday:close":
        await show_admin_menu(update, context)
        return

    if data == "bday:back":
        await query.edit_message_text(
            "Дни рождения: выберите человека для изменения или добавьте нового.",
            reply_markup=_build_birthdays_menu_kb(people, date.today())
        )
        return

    if data == "bday:add":
        context.user_data["bday_add"] = True
        context.user_data.pop("bday_edit", None)
        await query.edit_message_text(
            "Введите: Имя | ДД.ММ[.ГГГГ] | м/ж (пол необязателен).",
            reply_markup=_build_bday_add_kb()
        )
        return

    if data.startswith("bday:view:"):
        entry_id = data.split(":")[2]
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        text, kb = _build_bday_detail(_normalize_birthday_entry(entry), date.today())
        await query.edit_message_text(text, reply_markup=kb)
        return

    if data.startswith("bday:fund:"):
        entry_id = data.split(":")[2]
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        today = date.today()
        next_dt = _next_birthday_date(entry, today)
        if not next_dt:
            await query.answer("Дата не найдена", show_alert=True)
            return
        days_until = (next_dt - today).days
        if days_until > 14:
            await query.edit_message_text(
                f"Ручная рассылка доступна за 14 дней до ДР. Ближайшая дата: {next_dt.strftime('%d.%m.%Y')} (через {days_until} дн.).",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")]])
            )
            return
        with SessionLocal() as session:
            user = _match_bday_user(session, entry)
        if not user:
            await query.edit_message_text(
                "Не удалось однозначно определить именинника в базе пользователей. "
                "Проверьте имя в списке ДР и имя в профиле Telegram.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")]])
            )
            return
        date_label = format_date_ru(next_dt)
        name_gen = _name_genitive(entry.get("name") or "", entry.get("gender"))
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton(text="✅ Подтвердить рассылку", callback_data=f"bday:fund_confirm:{entry_id}:{user.user_id}")],
            [InlineKeyboardButton(text="❌ Отмена", callback_data=f"bday:view:{entry_id}")]
        ])
        await query.edit_message_text(
            f"Подтвердите рассылку сбора.\n\n"
            f"День рождения у {name_gen} — {date_label}.\n"
            "Сообщение уйдёт всем, кроме именинника, без имени и возраста.",
            reply_markup=kb
        )
        return

    if data.startswith("bday:fund_confirm:"):
        _, _, entry_id, uid_str = data.split(":")
        try:
            exclude_uid = int(uid_str)
        except Exception:
            await query.answer("Неверный пользователь", show_alert=True)
            return
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        today = date.today()
        next_dt = _next_birthday_date(entry, today)
        if not next_dt:
            await query.answer("Дата не найдена", show_alert=True)
            return
        days_until = (next_dt - today).days
        if days_until > 14:
            await query.edit_message_text(
                "Сейчас не тот период для рассылки (только за 14 дней до ДР).",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")]])
            )
            return
        fund_key = _bday_fund_key(entry, next_dt)
        fund_text = _bday_fund_message(next_dt)
        sent = 0
        with SessionLocal() as session:
            recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
            recipients = [rid for rid in recipients if rid != exclude_uid]
            for rid in recipients:
                existing = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == rid,
                    NotifyMsg.week_id == fund_key,
                    NotifyMsg.msg_type == "bday_fund"
                ).first()
                if existing:
                    continue
                try:
                    msg = await context.bot.send_message(chat_id=rid, text=fund_text)
                    session.add(NotifyMsg(user_id=rid, week_id=fund_key, msg_type="bday_fund", msg_id=msg.message_id))
                    session.commit()
                    sent += 1
                except Exception:
                    pass
        await query.edit_message_text(
            f"Рассылка отправлена {sent} участникам.",
            reply_markup=_build_birthdays_menu_kb(people, date.today())
        )
        return

    if data.startswith("bday:edit_name:"):
        entry_id = data.split(":")[2]
        context.user_data["bday_edit"] = {"id": entry_id, "field": "name"}
        context.user_data.pop("bday_add", None)
        await query.edit_message_text(
            "Введите новое имя (или 'отмена').",
            reply_markup=_build_bday_edit_kb(entry_id)
        )
        return

    if data.startswith("bday:edit_date:"):
        entry_id = data.split(":")[2]
        context.user_data["bday_edit"] = {"id": entry_id, "field": "date"}
        context.user_data.pop("bday_add", None)
        await query.edit_message_text(
            "Введите новую дату: ДД.ММ или ДД.ММ.ГГГГ (или 'отмена').",
            reply_markup=_build_bday_edit_kb(entry_id)
        )
        return

    if data.startswith("bday:gender:"):
        _, _, entry_id, gender = data.split(":")
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        if gender in {"m", "f"}:
            entry["gender"] = gender
            save_birthdays(people)
        text, kb = _build_bday_detail(_normalize_birthday_entry(entry), date.today())
        await query.edit_message_text(text, reply_markup=kb)
        return

    if data.startswith("bday:excl:"):
        entry_id = data.split(":")[2]
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        rows: list[list[InlineKeyboardButton]] = []
        with SessionLocal() as session:
            for aid in sorted(get_admin_ids_all()):
                u = session.get(User, aid)
                name = (u.full_name or u.username or str(aid)) if u else str(aid)
                mark = "✅" if aid in entry.get("exclude_admin_ids", []) else "⬜"
                rows.append([InlineKeyboardButton(text=f"{mark} {name}", callback_data=f"bday:excl_toggle:{entry_id}:{aid}")])
        rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")])
        await query.edit_message_text("Исключения: выберите админа, чтобы отключить/включить уведомления.", reply_markup=InlineKeyboardMarkup(rows))
        return

    if data.startswith("bday:excl_toggle:"):
        _, _, entry_id, aid_str = data.split(":")
        try:
            aid = int(aid_str)
        except Exception:
            await query.answer("Неверный ID", show_alert=True)
            return
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        ids = set(entry.get("exclude_admin_ids", []))
        if aid in ids:
            ids.remove(aid)
        else:
            ids.add(aid)
        entry["exclude_admin_ids"] = sorted(ids)
        for i, p in enumerate(people):
            if p.get("id") == entry_id:
                people[i] = entry
                break
        save_birthdays(people)
        rows: list[list[InlineKeyboardButton]] = []
        with SessionLocal() as session:
            for adm_id in sorted(get_admin_ids_all()):
                u = session.get(User, adm_id)
                name = (u.full_name or u.username or str(adm_id)) if u else str(adm_id)
                mark = "✅" if adm_id in entry.get("exclude_admin_ids", []) else "⬜"
                rows.append([InlineKeyboardButton(text=f"{mark} {name}", callback_data=f"bday:excl_toggle:{entry_id}:{adm_id}")])
        rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")])
        await query.edit_message_text("Исключения: выберите админа, чтобы отключить/включить уведомления.", reply_markup=InlineKeyboardMarkup(rows))
        return

    if data.startswith("bday:del:"):
        entry_id = data.split(":")[2]
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await query.answer("Запись не найдена", show_alert=True)
            return
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton(text="✅ Удалить", callback_data=f"bday:del_confirm:{entry_id}"),
                InlineKeyboardButton(text="❌ Отмена", callback_data=f"bday:view:{entry_id}")
            ]
        ])
        await query.edit_message_text(f"Удалить запись «{entry.get('name')}»?", reply_markup=kb)
        return

    if data.startswith("bday:del_confirm:"):
        entry_id = data.split(":")[2]
        people = [p for p in people if p.get("id") != entry_id]
        save_birthdays(people)
        await query.edit_message_text(
            "Запись удалена.",
            reply_markup=_build_birthdays_menu_kb(people, date.today())
        )
        return

    if data == "bday:cancel_add":
        context.user_data.pop("bday_add", None)
        context.user_data.pop("bday_edit", None)
        await query.edit_message_text(
            "Дни рождения: выберите человека для изменения или добавьте нового.",
            reply_markup=_build_birthdays_menu_kb(people, date.today())
        )
        return

    if data.startswith("bday:cancel_edit:"):
        entry_id = data.split(":")[2]
        context.user_data.pop("bday_add", None)
        context.user_data.pop("bday_edit", None)
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if entry:
            text, kb = _build_bday_detail(_normalize_birthday_entry(entry), date.today())
            await query.edit_message_text(text, reply_markup=kb)
        else:
            await query.edit_message_text(
                "Дни рождения: выберите человека для изменения или добавьте нового.",
                reply_markup=_build_birthdays_menu_kb(people, date.today())
            )
        return

async def on_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    data = query.data or ""
    if query.message:
        _remember_ui_message(context, query.message)
    uid = update.effective_user.id
    if not is_admin(uid):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    with SessionLocal() as session:
        if data == "adm:bcancel":
            context.user_data.pop("awaiting_bcall", None)
            context.user_data.pop("awaiting_bcone", None)
            context.user_data.pop("bcall_skip_msg", None)
            context.user_data.pop("bcone_skip_msg", None)
            try:
                for k in list(context.chat_data.keys()):
                    if isinstance(k, str) and k.startswith("bcall:"):
                        context.chat_data.pop(k, None)
            except Exception:
                pass
            await _ui_update(update, context, "Рассылка отменена.", reply_markup=_build_broadcast_menu_kb())
            return
        if data.startswith("adm:bcone_page:"):
            try:
                _, _, payload_id, page_str = data.split(":")
                page = int(page_str)
            except Exception:
                await query.answer()
                return
            PAGE_SIZE = 60
            try:
                users = session.query(User).order_by(User.full_name.asc()).all()
            except Exception:
                users = []
            start = max(0, page * PAGE_SIZE)
            end = start + PAGE_SIZE
            subset = users[start:end]
            rows: list[list[InlineKeyboardButton]] = []
            row: list[InlineKeyboardButton] = []
            for u in subset:
                display = u.full_name or u.username or str(u.user_id)
                label = display[:25]
                row.append(InlineKeyboardButton(text=label, callback_data=f"adm:bcone:{u.user_id}:{payload_id}"))
                if len(row) == 2:
                    rows.append(row)
                    row = []
            if row:
                rows.append(row)
            total_pages = max(1, (len(users) + PAGE_SIZE - 1) // PAGE_SIZE)
            nav_row: list[InlineKeyboardButton] = []
            if page > 0:
                nav_row.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:bcone_page:{payload_id}:{page-1}"))
            if (page + 1) < total_pages:
                nav_row.append(InlineKeyboardButton(text="➡️ Далее", callback_data=f"adm:bcone_page:{payload_id}:{page+1}"))
            if nav_row:
                rows.append(nav_row)
            rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")])
            try:
                await query.edit_message_reply_markup(reply_markup=InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="Нет пользователей", callback_data="adm:bcancel")]]))
            except Exception:
                pass
            return
        if data.startswith("adm:bcall:"):
            payload_id = data.split(":")[2]
            text = context.chat_data.get(f"bcall:{payload_id}") or ""
            if not text:
                await query.answer("Текст не найден", show_alert=True)
                return
            recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
            sent = 0
            for rid in recipients:
                try:
                    await context.bot.send_message(chat_id=rid, text=text)
                    sent += 1
                except Exception:
                    pass
            await query.edit_message_text(
                f"Рассылка отправлена {sent} получателям.",
                reply_markup=_build_broadcast_menu_kb()
            )
            return
        if data.startswith("adm:bcone:"):
            _, _, uid_str, payload_id = data.split(":")
            target_uid = int(uid_str)
            text = context.chat_data.get(f"bcall:{payload_id}") or ""
            if not text:
                await query.answer("Текст не найден", show_alert=True)
                return
            try:
                await context.bot.send_message(chat_id=target_uid, text=text)
                await query.edit_message_text("Сообщение отправлено.", reply_markup=_build_broadcast_menu_kb())
            except Exception:
                await query.edit_message_text("Не удалось отправить.", reply_markup=_build_broadcast_menu_kb())
            return
        if data == "adm:gen":
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            session.query(Rotation).filter(Rotation.week_id == wk_id).delete()
            session.query(RotationPair).filter(RotationPair.week_id == wk_id).delete()
            assignments = _build_rotation_assignments(session, wk_id, target_date)
            save_rotation_with_history(session, wk_id, assignments, target_date)
            await query.answer("Ротация пересчитана", show_alert=False)
            await handle_admin_rotation_view(update, context)
            return
        if data == "adm:ask_all":
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            assigned_ids = sorted(_assigned_user_ids(session, wk_id))
            for uid_i in assigned_ids:
                ok = await _send_position_rsvp(session, context, uid_i, wk_id)
                if not ok:
                    try:
                        kb = _build_rsvp_keyboard(wk_id, uid_i)
                        await context.bot.send_message(
                            chat_id=uid_i,
                            text="Подтверди, пожалуйста, сможешь ли ты служить в это воскресенье.",
                            reply_markup=kb
                        )
                    except Exception:
                        pass
                row = session.query(Rsvp).filter(Rsvp.user_id == uid_i, Rsvp.week_id == wk_id).first()
                if not row:
                    session.add(Rsvp(user_id=uid_i, week_id=wk_id, status="unknown"))
            session.commit()
            await _ui_update(
                update,
                context,
                "Вопрос отправлен всем назначенным.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
            )
            return
        if data in ("adm:edit", "adm:back"):
            for k in list(context.user_data.keys()):
                if isinstance(k, str) and k.startswith("pending_set:"):
                    context.user_data.pop(k, None)
                if isinstance(k, str) and k.startswith("pending_pair:"):
                    context.user_data.pop(k, None)
            await query.edit_message_text("Выберите позицию для изменения:", reply_markup=_build_positions_editor(session))
            return
        if data.startswith("adm:hold_set:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            _, assignments = ensure_rotation(session)
            current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
            if not current_uid:
                await query.answer("Позиция пустая — сначала назначьте служителя", show_alert=True)
                return
            context.user_data["hold_edit"] = {"idx": idx, "pos": pos, "user_id": current_uid}
            await query.edit_message_text(
                f"Введите количество служений, на которые закрепить позицию «{pos}».\n"
                "Пример: 2. 0 — отмена.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")]])
            )
            return
        if data.startswith("adm:hold_clear:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            _clear_position_hold(session, pos)
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:pos:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:pair_add:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id, assignments = ensure_rotation(session)
            current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
            if not current_uid:
                await query.answer("Позиция пустая — сначала назначьте основного", show_alert=True)
                return
            pair = _rotation_pair_map(session, wk_id).get(pos)
            if pair and pair.partner_user_id:
                await query.answer("Напарник уже задан — удалите его перед заменой", show_alert=True)
                return
            cands = _candidates_for_pair(session, wk_id)[:40]
            if not cands:
                await query.edit_message_text(
                    "Нет свободных людей для пары.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")]])
                )
                return
            rows: list[list[InlineKeyboardButton]] = []
            for u in cands:
                rows.append([InlineKeyboardButton(text=_display_name(session, u), callback_data=f"adm:pair_pick:{idx}:{u}")])
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")])
            await query.edit_message_text(
                f"Выберите напарника для позиции «{pos}»:",
                reply_markup=InlineKeyboardMarkup(rows)
            )
            return
        if data.startswith("adm:pair_pick:"):
            _, _, idx_str, uid_str = data.split(":")
            idx = int(idx_str)
            partner_uid = int(uid_str)
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id, assignments = ensure_rotation(session)
            current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
            if not current_uid:
                await query.answer("Позиция пустая — сначала назначьте основного", show_alert=True)
                return
            if partner_uid == current_uid:
                await query.answer("Нельзя поставить в пару самого себя", show_alert=True)
                return
            if partner_uid in _assigned_user_ids(session, wk_id):
                await query.answer("Этот человек уже назначен на другую позицию", show_alert=True)
                return
            u_partner = session.get(User, partner_uid)
            if u_partner and (u_partner.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                await query.answer("Назначение админа отключено настройкой", show_alert=True)
                return
            payload_id = secrets.token_hex(4)
            context.user_data[f"pending_pair:{payload_id}"] = {
                "idx": idx,
                "pos": pos,
                "partner_uid": partner_uid,
                "wk_id": wk_id,
            }
            primary_name = _display_name(session, current_uid)
            partner_name = _display_name(session, partner_uid)
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(text="Основной: прославление / Напарник: проповедь", callback_data=f"adm:pair_setparts:{payload_id}:wp")],
                [InlineKeyboardButton(text="Основной: проповедь / Напарник: прославление", callback_data=f"adm:pair_setparts:{payload_id}:pw")],
                [InlineKeyboardButton(text="Без распределения частей", callback_data=f"adm:pair_setparts:{payload_id}:none")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")]
            ])
            await query.edit_message_text(
                f"Пара для позиции «{pos}»:\nОсновной: {primary_name}\nНапарник: {partner_name}\n\nВыберите части служения:",
                reply_markup=kb
            )
            return
        if data.startswith("adm:pair_parts:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id, assignments = ensure_rotation(session)
            current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
            pair = _rotation_pair_map(session, wk_id).get(pos)
            if not current_uid or not pair or not pair.partner_user_id:
                await query.answer("Пара не найдена", show_alert=True)
                return
            payload_id = secrets.token_hex(4)
            context.user_data[f"pending_pair:{payload_id}"] = {
                "idx": idx,
                "pos": pos,
                "partner_uid": pair.partner_user_id,
                "wk_id": wk_id,
            }
            primary_name = _display_name(session, current_uid)
            partner_name = _display_name(session, pair.partner_user_id)
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(text="Основной: прославление / Напарник: проповедь", callback_data=f"adm:pair_setparts:{payload_id}:wp")],
                [InlineKeyboardButton(text="Основной: проповедь / Напарник: прославление", callback_data=f"adm:pair_setparts:{payload_id}:pw")],
                [InlineKeyboardButton(text="Без распределения частей", callback_data=f"adm:pair_setparts:{payload_id}:none")],
                [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")]
            ])
            await query.edit_message_text(
                f"Части служения для позиции «{pos}»:\nОсновной: {primary_name}\nНапарник: {partner_name}",
                reply_markup=kb
            )
            return
        if data.startswith("adm:pair_setparts:"):
            _, _, payload_id, mode = data.split(":")
            payload = context.user_data.pop(f"pending_pair:{payload_id}", None)
            if not payload:
                await query.answer("Данные устарели, повторите действие", show_alert=True)
                return
            idx = payload["idx"]
            pos = payload["pos"]
            partner_uid = payload["partner_uid"]
            wk_id = payload["wk_id"]
            primary_row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not primary_row or not primary_row.user_id:
                await query.answer("Основной служитель не найден", show_alert=True)
                return
            if partner_uid == primary_row.user_id:
                await query.answer("Нельзя поставить в пару самого себя", show_alert=True)
                return
            primary_part = None
            partner_part = None
            if mode == "wp":
                primary_part = SERVICE_PART_WORSHIP
                partner_part = SERVICE_PART_SERMON
            elif mode == "pw":
                primary_part = SERVICE_PART_SERMON
                partner_part = SERVICE_PART_WORSHIP
            pair_row = session.query(RotationPair).filter(
                RotationPair.week_id == wk_id,
                RotationPair.position == pos
            ).first()
            if not pair_row:
                pair_row = RotationPair(week_id=wk_id, position=pos, partner_user_id=partner_uid)
            pair_row.partner_user_id = partner_uid
            pair_row.primary_part = primary_part
            pair_row.partner_part = partner_part
            session.add(pair_row)
            session.commit()
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:pair_remove:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id = week_id_from_date(upcoming_sunday())
            session.query(RotationPair).filter(
                RotationPair.week_id == wk_id,
                RotationPair.position == pos
            ).delete()
            session.commit()
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:set:"):
            _, _, idx_str, uid_str = data.split(":")
            idx = int(idx_str)
            new_uid = int(uid_str)
            if idx < 0 or idx >= len(POSITIONS):
                await query.answer("Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            for k in list(context.user_data.keys()):
                if isinstance(k, str) and k.startswith("pending_set:"):
                    context.user_data.pop(k, None)
            u_new = session.get(User, new_uid)
            if u_new and (u_new.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                await query.answer("Назначение админа отключено настройкой", show_alert=True)
                return
            row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
                session.add(row)
                session.commit()
            old_uid = row.user_id
            if old_uid == new_uid:
                await query.answer("Уже назначен на эту позицию", show_alert=False)
                return
            freed_pos = None
            other_rows = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == new_uid).all()
            for r in other_rows:
                if r.position != pos:
                    freed_pos = r.position
                    break
            payload_id = secrets.token_hex(4)
            context.user_data[f"pending_set:{payload_id}"] = {
                "idx": idx,
                "pos": pos,
                "new_uid": new_uid,
                "old_uid": old_uid,
                "wk_id": wk_id,
                "freed_pos": freed_pos,
            }
            old_name = _display_name(session, old_uid)
            new_name = _display_name(session, new_uid)
            lines = [
                f"Подтвердить замену на позиции «{pos}»?",
                f"{old_name} → {new_name}",
            ]
            if freed_pos:
                lines.append(f"Освободится позиция: {freed_pos}.")
            confirm_kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"adm:apply_set:{payload_id}:1"),
                    InlineKeyboardButton(text="🙊 Без уведомления", callback_data=f"adm:apply_set:{payload_id}:0")
                ],
                [InlineKeyboardButton(text="🔄 Выбрать другого", callback_data=f"adm:pos:{idx}")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="adm:edit")]
            ])
            await query.edit_message_text("\n".join(lines), reply_markup=confirm_kb)
            return
        if data.startswith("adm:apply_set:"):
            parts = data.split(":")
            payload_id = parts[2]
            notify = True
            if len(parts) > 3:
                notify = parts[3] == "1"
            payload = context.user_data.pop(f"pending_set:{payload_id}", None)
            if not payload:
                await query.answer("Данные устарели, повторите действие", show_alert=True)
                return
            idx = payload["idx"]
            pos = payload["pos"]
            new_uid = payload["new_uid"]
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
                session.add(row)
            old_uid = row.user_id
            freed_positions: list[str] = []
            other_rows = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == new_uid).all()
            for r in other_rows:
                if r.position != pos:
                    r.user_id = None
                    freed_positions.append(r.position)
                    session.add(r)
            row.user_id = new_uid
            row.serving_order = idx + 1
            session.add(row)
            for pr in session.query(RotationPair).filter(
                RotationPair.week_id == wk_id,
                RotationPair.partner_user_id == new_uid
            ).all():
                session.delete(pr)
            _sync_hold_user(session, pos, new_uid)
            session.commit()

            if notify:
                date_ru = format_date_ru(target_date)
                try:
                    old_name = _display_name(session, old_uid)
                    base_text = _build_assignment_message(session, wk_id, new_uid, include_rsvp=False, include_arrival=True)
                    extra = ""
                    if old_uid and old_uid != new_uid:
                        extra += f"Ты будешь служить вместо {old_name}.\n"
                    extra += "Переназначено администратором, так как другой служитель не может быть на служении (по болезни или отсутствию)."
                    text_new = (base_text or f"Привет! В это воскресенье, {date_ru}, ты служишь на позиции «{pos}».") + "\n\n" + extra
                    await context.bot.send_message(chat_id=new_uid, text=text_new)
                except Exception:
                    pass
                if old_uid and old_uid != new_uid:
                    try:
                        new_name = _display_name(session, new_uid)
                        text_old = (
                            f"🤝 В это воскресенье, {date_ru}, на твоём месте («{pos}») будет служить {new_name}.\n"
                            + "Ты переназначен(а) администратором, так как по какой-то причине ты не можешь служить в это воскресенье (болезнь или отсутствие).\n"
                            + "Присоединись к служению в зале: поклонение, Слово, молитва, причастие. 🙏"
                        )
                        await context.bot.send_message(chat_id=old_uid, text=text_old)
                    except Exception:
                        pass

            if freed_positions:
                freed_pos = freed_positions[0]
                idx_free = POSITIONS.index(freed_pos)
                _, kb = _build_position_change_view(session, idx_free)
                await query.edit_message_text(
                    f"Назначение обновлено. Освободилась позиция: {freed_pos}. Выберите, кого поставить:",
                    reply_markup=kb
                )
            else:
                await query.edit_message_text(
                    "Назначение обновлено.",
                    reply_markup=InlineKeyboardMarkup([
                        [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")]
                    ])
                )
            return
        if data.startswith("adm:sick:"):
            _, _, idx_str, old_uid_str = data.split(":")
            idx = int(idx_str)
            old_uid = int(old_uid_str)
            pos = POSITIONS[idx]
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            session.add(ServiceHistory(user_id=old_uid, service_date=target_date, position=pos, status='skipped_sick'))

            try:
                date_ru = format_date_ru(target_date)
                sick_name = _display_name(session, old_uid)
                text_sick = (
                    f"🩺 {sick_name}, узнали, что тебе нездоровится. Мы молимся о твоём скорейшем восстановлении — ‘ранами Его мы исцелились’ (Ис.53:5). 🙏\n"
                    f"Сегодня тебя заменят на позиции «{pos}». Если получится — присоединись к нам онлайн на эфир служения. 💒\n"
                    f"Да укрепит тебя Господь и даст мир! 💛"
                )
                await context.bot.send_message(chat_id=old_uid, text=text_sick)
            except Exception:
                pass

            try:
                date_ru = format_date_ru(target_date)
                sick_name = _display_name(session, old_uid)
                pray_text = (
                    f"🙏 Друзья, прошу помолиться. Сегодня {sick_name} приболел(а) и не сможет быть с нами на служении {date_ru}.\n"
                    f"Попросим Господа о скором полном восстановлении: ‘ранами Его мы исцелились’ (Ис.53:5).\n"
                    f"Поддержим в молитве и благословим! 💒"
                )
                recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all() if u.user_id != old_uid]
                recipients = list({*recipients, *get_admin_ids_all()} - {old_uid})
                for rid in recipients:
                    try:
                        await context.bot.send_message(chat_id=rid, text=pray_text)
                    except Exception:
                        pass
            except Exception:
                pass

            wk_id, assignments = ensure_rotation(session)
            current_team = _assigned_user_ids(session, wk_id)
            cands = _candidates_for_position(session, exclude=current_team)
            if not cands:
                await query.edit_message_text(
                    "Нет доступных замен.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")]])
                )
                session.commit()
                return
            new_uid = cands[0]
            u_new = session.get(User, new_uid)
            if u_new and (u_new.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                await query.edit_message_text(
                    "Нет доступных замен (админы исключены настройкой).",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")]])
                )
                session.commit()
                return
            confirm_kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(text="✅ Подтвердить", callback_data=f"adm:confirm_replace:{idx}:{old_uid}:{new_uid}:1"),
                    InlineKeyboardButton(text="🙊 Без уведомления", callback_data=f"adm:confirm_replace:{idx}:{old_uid}:{new_uid}:0")
                ],
                [
                    InlineKeyboardButton(text="🔄 Выбрать другого", callback_data=f"adm:pos:{idx}"),
                    InlineKeyboardButton(text="❌ Отмена", callback_data="adm:edit")
                ]
            ])
            await query.edit_message_text(
                f"Предлагаем заменить {_display_name(session, old_uid)} на {_display_name(session, new_uid)} в позиции {pos}. Подтвердить?",
                reply_markup=confirm_kb
            )
            session.commit()
            return
        if data.startswith("adm:confirm_replace:"):
            parts = data.split(":")
            idx_str = parts[2]
            old_uid_str = parts[3]
            new_uid_str = parts[4]
            notify = True
            if len(parts) > 5:
                notify = parts[5] == "1"
            idx = int(idx_str)
            old_uid = int(old_uid_str)
            new_uid = int(new_uid_str)
            pos = POSITIONS[idx]
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
            row.user_id = new_uid
            row.serving_order = idx + 1
            session.add(row)
            for pr in session.query(RotationPair).filter(
                RotationPair.week_id == wk_id,
                RotationPair.partner_user_id == new_uid
            ).all():
                session.delete(pr)
            _sync_hold_user(session, pos, new_uid)
            session.commit()
            if notify:
                date_ru = format_date_ru(target_date)
                try:
                    old_name = _display_name(session, old_uid) if old_uid else "—"
                    base_text = _build_assignment_message(session, wk_id, new_uid, include_rsvp=False, include_arrival=True)
                    extra = ""
                    if old_uid and old_uid != new_uid:
                        extra += f"Ты будешь служить вместо {old_name}.\n"
                    extra += "Переназначено администратором, так как другой служитель не может быть на служении (по болезни или отсутствию)."
                    text_new = (base_text or f"Привет! В это воскресенье, {date_ru}, ты служишь на позиции «{pos}».") + "\n\n" + extra
                    await context.bot.send_message(chat_id=new_uid, text=text_new)
                except Exception:
                    pass
                if old_uid and old_uid != new_uid:
                    try:
                        new_name = _display_name(session, new_uid)
                        text_old = (
                            f"🤝 В это воскресенье, {date_ru}, на твоём месте («{pos}») будет служить {new_name}.\n"
                            + "Ты переназначен(а) администратором, так как по какой-то причине ты не можешь служить в это воскресенье (болезнь или отсутствие).\n"
                            + "Присоединись к служению в зале: поклонение, Слово, молитва, причастие. 🙏"
                        )
                        await context.bot.send_message(chat_id=old_uid, text=text_old)
                    except Exception:
                        pass
            await query.edit_message_text(
                f"Заменён {_display_name(session, old_uid)} → {_display_name(session, new_uid)} на позиции {pos}.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")]
                ])
            )
            return
        if data.startswith("adm:toggle:"):
            target_uid = int(data.split(":")[2])
            u = session.get(User, target_uid)
            if not u:
                await query.answer("Пользователь не найден", show_alert=False)
                return
            u.is_active = not bool(u.is_active)
            session.add(u)
            session.commit()
            users = session.query(User).order_by(User.created_at.desc()).limit(20).all()
            rows = []
            for usr in users:
                mark = "✅" if usr.is_active else "🚫"
                label = f"{mark} {usr.full_name or usr.username or usr.user_id}"
                btns = [InlineKeyboardButton(text=label, callback_data=f"adm:toggle:{usr.user_id}")]
                if is_superadmin(update.effective_user.id):
                    admin_mark = "⭐" if (usr.user_id in get_admin_ids_all()) else "✩"
                    btns.append(InlineKeyboardButton(text=f"{admin_mark} Админ", callback_data=f"adm:role:{usr.user_id}"))
                btns.append(InlineKeyboardButton(text="❔", callback_data=f"adm:ask:{usr.user_id}"))
                rows.append(btns)
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
            await query.edit_message_text("Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="—", callback_data="adm:noop")]]))
            return
        if data.startswith("adm:role:"):
            if not is_superadmin(update.effective_user.id):
                await query.answer("Недостаточно прав", show_alert=True)
                return
            target_uid = int(data.split(":")[2])
            current = load_admin_ids()
            if target_uid in load_superadmin_ids():
                await query.answer("Нельзя менять статус супер-админа", show_alert=True)
                return
            if target_uid in current:
                current = [i for i in current if i != target_uid]
                save_admin_ids(current)
                await query.answer(f"Пользователь {target_uid} снят с роли админа.", show_alert=False)
            else:
                current.append(target_uid)
                save_admin_ids(current)
                await query.answer(f"Пользователь {target_uid} назначен админом.", show_alert=False)
            with SessionLocal() as s2:
                u2 = s2.get(User, target_uid)
                if u2:
                    u2.role = "admin" if (target_uid in load_admin_ids() or target_uid in load_superadmin_ids()) else ("media" if u2.role == "admin" else (u2.role if u2.role in ("media","sound") else "media"))
                    s2.add(u2)
                    s2.commit()
            await handle_team_manage(update, context)
            return
        if data.startswith("adm:rtype:"):
            acting_uid = update.effective_user.id
            target_uid = int(data.split(":")[2])
            t = session.get(User, target_uid)
            if not t:
                await query.answer("Пользователь не найден", show_alert=True)
                return
            rows: list[list[InlineKeyboardButton]] = []
            if is_superadmin(acting_uid):
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="admin" else "") + "⭐ Админ"), callback_data=f"adm:setrole:{target_uid}:admin")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="media" else "") + "🎬 Видео"), callback_data=f"adm:setrole:{target_uid}:media")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="sound" else "") + "🎚 Звук"), callback_data=f"adm:setrole:{target_uid}:sound")])
            elif is_admin(acting_uid):
                if t.user_id in get_admin_ids_all() or t.user_id in load_superadmin_ids():
                    await query.answer("Нельзя менять тип у админов", show_alert=True)
                    return
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="media" else "") + "🎬 Видео"), callback_data=f"adm:setrole:{target_uid}:media")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="sound" else "") + "🎚 Звук"), callback_data=f"adm:setrole:{target_uid}:sound")])
            else:
                await query.answer("Недостаточно прав", show_alert=True)
                return
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:back")])
            await query.edit_message_text(f"Изменить тип для {t.full_name or t.username or t.user_id}:", reply_markup=InlineKeyboardMarkup(rows))
            return
        if data.startswith("adm:setrole:"):
            acting_uid = update.effective_user.id
            _, _, target_uid_str, new_role = data.split(":")
            target_uid = int(target_uid_str)
            t = session.get(User, target_uid)
            if not t:
                await query.answer("Пользователь не найден", show_alert=True)
                return
            if new_role == "admin":
                if not is_superadmin(acting_uid):
                    await query.answer("Только суперадмин может назначать админов", show_alert=True)
                    return
                if target_uid in load_superadmin_ids():
                    await query.answer("Нельзя менять статус суперадмина", show_alert=True)
                    return
                ids = load_admin_ids()
                if target_uid not in ids:
                    ids.append(target_uid)
                    save_admin_ids(ids)
                t.role = "admin"
                session.add(t)
                session.commit()
                await query.answer(f"Назначен админ: {t.full_name or t.username or t.user_id}.", show_alert=False)
                await handle_team_manage(update, context)
                return
            if target_uid in load_superadmin_ids():
                await query.answer("Нельзя менять тип у суперадмина", show_alert=True)
                return
            if t.user_id in load_admin_ids() and not is_superadmin(acting_uid):
                await query.answer("Снять админа может только суперадмин", show_alert=True)
                return
            if t.user_id in load_admin_ids() and is_superadmin(acting_uid):
                ids = [i for i in load_admin_ids() if i != t.user_id]
                save_admin_ids(ids)
            if new_role not in ("media", "sound"):
                await query.answer("Неизвестный тип", show_alert=True)
                return
            t.role = new_role
            session.add(t)
            session.commit()
            users = session.query(User).order_by(User.created_at.desc()).limit(20).all()
            rows = []
            for usr in users:
                mark = "✅" if usr.is_active else "🚫"
                label = f"{mark} {usr.full_name or usr.username or usr.user_id}"
                btns = [InlineKeyboardButton(text=label, callback_data=f"adm:toggle:{usr.user_id}")]
                if usr.role != "admin":
                    role_text = "🎚 Звук" if usr.role == "sound" else "🎬 Видео"
                    btns.append(InlineKeyboardButton(text=role_text, callback_data=f"adm:rtype:{usr.user_id}"))
                if is_superadmin(acting_uid):
                    admin_mark = "⭐" if (usr.user_id in get_admin_ids_all()) else "✩"
                    btns.append(InlineKeyboardButton(text=f"{admin_mark} Админ", callback_data=f"adm:role:{usr.user_id}"))
                btns.append(InlineKeyboardButton(text="❔", callback_data=f"adm:ask:{usr.user_id}"))
                btns.append(InlineKeyboardButton(text="⚙️", callback_data=f"adm:cfg:{usr.user_id}"))
                rows.append(btns)
            rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
            await query.edit_message_text("Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="—", callback_data="adm:noop")]]))
            return
        if data.startswith("adm:ask:"):
            target_uid = int(data.split(":")[2])
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            sent = await _send_position_rsvp(session, context, target_uid, wk_id)
            if not sent:
                try:
                    kb = _build_rsvp_keyboard(wk_id, target_uid)
                    await context.bot.send_message(
                        chat_id=target_uid,
                        text="Подтверди, пожалуйста, сможешь ли ты служить в это воскресенье.",
                        reply_markup=kb
                    )
                except Exception:
                    pass
            row = session.query(Rsvp).filter(Rsvp.user_id == target_uid, Rsvp.week_id == wk_id).first()
            if not row:
                session.add(Rsvp(user_id=target_uid, week_id=wk_id, status="unknown"))
                session.commit()
            await query.answer("Запрос отправлен", show_alert=False)
            return
        if data == "adm:ask_all_pos":
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            sent = 0
            for uid_i in sorted(_assigned_user_ids(session, wk_id)):
                ok = await _send_position_rsvp(session, context, uid_i, wk_id)
                if ok:
                    sent += 1
            await query.edit_message_text(
                f"Рассылка позиций отправлена {sent} участникам.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
            )
            return
        if data.startswith("adm:cfg:"):
            target_uid = int(data.split(":")[2])
            u = session.get(User, target_uid)
            if not u:
                await query.answer("Пользователь не найден", show_alert=True)
                return
            sel_days = [int(x) for x in (u.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
            sel_time = u.notification_time or DEFAULT_NOTIFICATION_TIME
            await query.edit_message_text(f"Настройка уведомлений для {u.full_name or u.username or u.user_id}")
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard_for(target_uid, sel_days, sel_time))
            return
        if data.startswith("setu:"):
            _, uid_str, t, val = data.split(":", 3)
            target_uid = int(uid_str)
            u = session.get(User, target_uid)
            if not u:
                await query.answer("Пользователь не найден", show_alert=False)
                return
            sel_days = [int(x) for x in (u.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
            sel_time = u.notification_time or DEFAULT_NOTIFICATION_TIME
            if t == "day":
                d = int(val)
                if d in sel_days:
                    sel_days = [x for x in sel_days if x != d]
                else:
                    if len(sel_days) >= 2:
                        await query.answer("Можно выбрать максимум 2 дня", show_alert=True)
                        return
                    sel_days.append(d)
                u.notification_days = ",".join(str(x) for x in sorted(sel_days))
                session.add(u)
                session.commit()
                await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard_for(target_uid, sel_days, sel_time))
                return
            if t == "time":
                u.notification_time = val
                session.add(u)
                session.commit()
                sel_time = val
                await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard_for(target_uid, sel_days, sel_time))
                return
            if t == "save":
                await query.edit_message_text(
                    "Сохранено.",
                    reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
                )
                return
        if data == "adm:noop":
            return


async def handle_team_manage(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        users = session.query(User).order_by(User.created_at.desc()).limit(20).all()
        rows = []
        for u in users:
            mark = "✅" if u.is_active else "🚫"
            label = f"{mark} {u.full_name or u.username or u.user_id}"
            btns = [InlineKeyboardButton(text=label, callback_data=f"adm:toggle:{u.user_id}")]
            if u.role != "admin":
                role_text = "🎚 Звук" if u.role == "sound" else "🎬 Видео"
                btns.append(InlineKeyboardButton(text=role_text, callback_data=f"adm:rtype:{u.user_id}"))
            if is_superadmin(uid):
                admin_mark = "⭐" if (u.user_id in get_admin_ids_all()) else "✩"
                btns.append(InlineKeyboardButton(text=f"{admin_mark} Админ", callback_data=f"adm:role:{u.user_id}"))
            btns.append(InlineKeyboardButton(text="❔", callback_data=f"adm:ask:{u.user_id}"))
            btns.append(InlineKeyboardButton(text="⚙️", callback_data=f"adm:cfg:{u.user_id}"))
            rows.append(btns)
        rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
        await _ui_update(update, context, "Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="—", callback_data="adm:noop")]]))


def _build_rsvp_overview(session) -> tuple[str, InlineKeyboardMarkup]:
    wk_id, assignments = ensure_rotation(session)
    rsvp_rows = {r.user_id: r.status for r in session.query(Rsvp).filter(Rsvp.week_id == wk_id).all()}
    lines = [f"Подтверждения на неделю {wk_id}:"]
    rows = []
    for item in _position_assignments_with_pairs(session, wk_id):
        pos = item["position"]
        primary_uid = item.get("primary_uid")
        partner_uid = item.get("partner_uid")
        if primary_uid:
            mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(primary_uid, "unknown"), "❓")
            lines.append(f"• {mark} {_display_name(session, primary_uid)} → {pos}")
            rows.append([
                InlineKeyboardButton(text=f"❔ Спросить ({_display_name(session, primary_uid)})", callback_data=f"adm:ask:{primary_uid}")
            ])
        if partner_uid:
            mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(partner_uid, "unknown"), "❓")
            lines.append(f"• {mark} {_display_name(session, partner_uid)} → {pos} (пара)")
            rows.append([
                InlineKeyboardButton(text=f"❔ Спросить ({_display_name(session, partner_uid)})", callback_data=f"adm:ask:{partner_uid}")
            ])
    rows.insert(0, [InlineKeyboardButton(text="❔ Спросить всех", callback_data="adm:ask_all")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return "\n".join(lines), InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="—", callback_data="adm:noop")]])


def _build_rsvp_keyboard(wk_id: str, target_uid: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[ 
        InlineKeyboardButton(text="✅ Буду", callback_data=f"rsvp:{wk_id}:{target_uid}:yes"),
        InlineKeyboardButton(text="🤒 Заболел", callback_data=f"rsvp:{wk_id}:{target_uid}:sick"),
        InlineKeyboardButton(text="❌ Не буду", callback_data=f"rsvp:{wk_id}:{target_uid}:no")
    ]])


async def _send_position_rsvp(session, context: ContextTypes.DEFAULT_TYPE, target_uid: int, wk_id: str) -> bool:
    text = _build_assignment_message(session, wk_id, target_uid, include_rsvp=True, include_arrival=True)
    if not text:
        return False
    kb = _build_rsvp_keyboard(wk_id, target_uid)
    try:
        await context.bot.send_message(chat_id=target_uid, text=text, reply_markup=kb)
    except Exception:
        return False
    row = session.query(Rsvp).filter(Rsvp.user_id == target_uid, Rsvp.week_id == wk_id).first()
    if not row:
        session.add(Rsvp(user_id=target_uid, week_id=wk_id, status="unknown"))
        session.commit()
    return True

async def handle_admin_rsvp_list(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        text, kb = _build_rsvp_overview(session)
        await _ui_update(update, context, text, reply_markup=kb)


def _build_instr_admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(text="📋 Краткие инструктажи", callback_data="instradm:short")],
        [InlineKeyboardButton(text="📖 Полные инструктажи", callback_data="instradm:full")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")],
    ])


def _build_instr_short_positions_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for idx, pos in enumerate(POSITIONS):
        rows.append([InlineKeyboardButton(text=pos, callback_data=f"instradm:short:pos:{idx}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:menu")])
    return InlineKeyboardMarkup(rows)


def _build_instr_full_positions_kb() -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="🧩 Общее вступление", callback_data="instradm:full:common")]
    ]
    for idx, pos in enumerate(POSITIONS):
        rows.append([InlineKeyboardButton(text=pos, callback_data=f"instradm:full:pos:{idx}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:menu")])
    return InlineKeyboardMarkup(rows)


def _build_instr_short_position_kb(idx: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="➕ Добавить пункт", callback_data=f"instradm:short:add:{idx}"),
            InlineKeyboardButton(text="✏️ Изменить пункт", callback_data=f"instradm:short:edit:{idx}"),
        ],
        [InlineKeyboardButton(text="🗑 Удалить пункт", callback_data=f"instradm:short:del:{idx}")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:short")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_instr_short_task_list_kb(idx: int, tasks: list[str], mode: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for i, t in enumerate(tasks):
        label = t.strip()
        if len(label) > 30:
            label = label[:30] + "…"
        if mode == "edit":
            cb = f"instradm:short:editpick:{idx}:{i}"
        else:
            cb = f"instradm:short:delpick:{idx}:{i}"
        rows.append([InlineKeyboardButton(text=f"{i+1}. {label}", callback_data=cb)])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instradm:short:pos:{idx}")])
    return InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instradm:short:pos:{idx}")]])

async def handle_instructions_editor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    await _ui_update(
        update,
        context,
        "Редактор инструктажей: выберите раздел.",
        reply_markup=_build_instr_admin_menu_kb()
    )


async def on_instructions_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    uid = update.effective_user.id
    if not is_admin(uid):
        await query.answer("Доступ запрещён", show_alert=True)
        return
    if query.message:
        _remember_ui_message(context, query.message)
    data = query.data or ""
    if data == "instradm:menu":
        context.user_data.pop("instr_edit", None)
        await handle_instructions_editor(update, context)
        return
    if data == "instradm:short":
        context.user_data.pop("instr_edit", None)
        await _ui_update(update, context, "Краткие инструктажи: выберите позицию.", reply_markup=_build_instr_short_positions_kb())
        return
    if data.startswith("instradm:short:pos:"):
        idx = int(data.split(":")[3])
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        lines = [f"Краткий инструктаж — {pos}:"]
        if tasks:
            for i, t in enumerate(tasks, 1):
                lines.append(f"{i}. {t}")
        else:
            lines.append("Пока нет пунктов.")
        await _ui_update(update, context, "\n".join(lines), reply_markup=_build_instr_short_position_kb(idx))
        return
    if data.startswith("instradm:short:add:"):
        idx = int(data.split(":")[3])
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        context.user_data["instr_edit"] = {"type": "short_add", "pos": pos, "idx": idx}
        await _ui_update(
            update,
            context,
            f"Добавить пункт для {pos}. Отправьте текст (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instradm:short:pos:{idx}")]])
        )
        return
    if data.startswith("instradm:short:edit:"):
        idx = int(data.split(":")[3])
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if not tasks:
            await _ui_update(update, context, "Пока нет пунктов для редактирования.", reply_markup=_build_instr_short_position_kb(idx))
            return
        await _ui_update(update, context, "Выберите пункт для изменения:", reply_markup=_build_instr_short_task_list_kb(idx, tasks, "edit"))
        return
    if data.startswith("instradm:short:del:"):
        idx = int(data.split(":")[3])
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if not tasks:
            await _ui_update(update, context, "Пока нет пунктов для удаления.", reply_markup=_build_instr_short_position_kb(idx))
            return
        await _ui_update(update, context, "Выберите пункт для удаления:", reply_markup=_build_instr_short_task_list_kb(idx, tasks, "del"))
        return
    if data.startswith("instradm:short:editpick:"):
        _, _, _, idx_str, task_idx_str = data.split(":")
        idx = int(idx_str)
        task_idx = int(task_idx_str)
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if task_idx < 0 or task_idx >= len(tasks):
            await query.answer("Пункт не найден", show_alert=True)
            return
        context.user_data["instr_edit"] = {"type": "short_edit", "pos": pos, "idx": idx, "task_idx": task_idx}
        await _ui_update(
            update,
            context,
            f"Текущий текст:\n{tasks[task_idx]}\n\nОтправьте новый текст (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instradm:short:pos:{idx}")]])
        )
        return
    if data.startswith("instradm:short:delpick:"):
        _, _, _, idx_str, task_idx_str = data.split(":")
        idx = int(idx_str)
        task_idx = int(task_idx_str)
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if task_idx < 0 or task_idx >= len(tasks):
            await query.answer("Пункт не найден", show_alert=True)
            return
        tasks.pop(task_idx)
        instr[pos] = tasks
        save_instructions(instr)
        lines = [f"Краткий инструктаж — {pos}:"]
        if tasks:
            for i, t in enumerate(tasks, 1):
                lines.append(f"{i}. {t}")
        else:
            lines.append("Пока нет пунктов.")
        await _ui_update(update, context, "\n".join(lines), reply_markup=_build_instr_short_position_kb(idx))
        return
    if data == "instradm:full":
        context.user_data.pop("instr_edit", None)
        await _ui_update(update, context, "Полные инструктажи: выберите раздел.", reply_markup=_build_instr_full_positions_kb())
        return
    if data == "instradm:full:common":
        full = load_full_instructions()
        current = str(full.get("common") or "").strip() if isinstance(full, dict) else ""
        preview = current if current else "—"
        if len(preview) > 900:
            preview = preview[:900] + "…"
        context.user_data["instr_edit"] = {"type": "full_common"}
        await _ui_update(
            update,
            context,
            f"Общее вступление:\n\n{preview}\n\nОтправьте новый текст (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:full")]])
        )
        return
    if data.startswith("instradm:full:pos:"):
        idx = int(data.split(":")[3])
        if idx < 0 or idx >= len(POSITIONS):
            await query.answer("Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        full = load_full_instructions()
        positions = full.get("positions") if isinstance(full, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        current = str(positions.get(pos) or "").strip()
        preview = current if current else "—"
        if len(preview) > 900:
            preview = preview[:900] + "…"
        context.user_data["instr_edit"] = {"type": "full_pos", "pos": pos, "idx": idx}
        await _ui_update(
            update,
            context,
            f"Полный инструктаж — {pos}:\n\n{preview}\n\nОтправьте новый текст (или 'отмена').",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:full")]])
        )
        return


async def handle_instructions_edit_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    if not is_admin(uid):
        return
    data = context.user_data.get("instr_edit") or {}
    edit_type = data.get("type")
    raw = (update.message.text or "").strip()
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("instr_edit", None)
        if edit_type in {"short_add", "short_edit"}:
            idx = data.get("idx")
            if isinstance(idx, int):
                await _ui_update(update, context, "Изменение отменено.", reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton(text="⬅️ Назад", callback_data=f"instradm:short:pos:{idx}")]
                ]))
            else:
                await _ui_update(update, context, "Изменение отменено.", reply_markup=_build_instr_admin_menu_kb())
        else:
            await _ui_update(update, context, "Изменение отменено.", reply_markup=InlineKeyboardMarkup([
                [InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:full")]
            ]))
        await _delete_user_message(update, context)
        return
    if not raw:
        back_cb = "instradm:menu"
        if edit_type in {"short_add", "short_edit"}:
            idx = data.get("idx")
            if isinstance(idx, int):
                back_cb = f"instradm:short:pos:{idx}"
        elif edit_type in {"full_common", "full_pos"}:
            back_cb = "instradm:full"
        await _ui_update(
            update,
            context,
            "Текст не может быть пустым. Отправьте новый текст или 'отмена'.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=back_cb)]])
        )
        return
    if edit_type in {"short_add", "short_edit"}:
        pos = data.get("pos")
        idx = data.get("idx")
        if not pos or idx is None:
            context.user_data.pop("instr_edit", None)
            return
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if edit_type == "short_add":
            tasks.append(raw)
        else:
            task_idx = data.get("task_idx")
            if task_idx is None or task_idx < 0 or task_idx >= len(tasks):
                await _ui_update(update, context, "Пункт не найден.", reply_markup=_build_instr_short_position_kb(idx))
                context.user_data.pop("instr_edit", None)
                return
            tasks[task_idx] = raw
        instr[pos] = tasks
        save_instructions(instr)
        context.user_data.pop("instr_edit", None)
        lines = [f"Краткий инструктаж — {pos}:"]
        if tasks:
            for i, t in enumerate(tasks, 1):
                lines.append(f"{i}. {t}")
        else:
            lines.append("Пока нет пунктов.")
        await _ui_update(update, context, "\n".join(lines), reply_markup=_build_instr_short_position_kb(idx))
        await _delete_user_message(update, context)
        return
    if edit_type in {"full_common", "full_pos"}:
        full = load_full_instructions()
        if not isinstance(full, dict):
            full = {}
        positions = full.get("positions")
        if not isinstance(positions, dict):
            positions = {}
        if edit_type == "full_common":
            full["common"] = raw
            save_full_instructions({"common": full.get("common", ""), "positions": positions})
        else:
            pos = data.get("pos")
            if not pos:
                context.user_data.pop("instr_edit", None)
                return
            positions[pos] = raw
            save_full_instructions({"common": full.get("common", ""), "positions": positions})
        context.user_data.pop("instr_edit", None)
        await _ui_update(
            update,
            context,
            "Полный инструктаж сохранён.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="instradm:full")]])
        )
        await _delete_user_message(update, context)


async def cmd_add_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    text = (update.message.text or "").partition(" ")[2].strip()
    if "|" not in text:
        await _ui_update(
            update,
            context,
            "Формат: /add_task <позиция>|<текст>",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )
        return
    pos, _, task = text.partition("|")
    pos = pos.strip()
    task = task.strip()
    instr = load_instructions()
    if pos not in POSITIONS:
        await _ui_update(
            update,
            context,
            "Неизвестная позиция",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )
        return
    lst = instr.get(pos, [])
    lst.append(task)
    instr[pos] = lst
    save_instructions(instr)
    await _ui_update(
        update,
        context,
        "Задача добавлена.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
    )


async def cmd_del_task(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    text = (update.message.text or "").partition(" ")[2].strip()
    if "|" not in text:
        await _ui_update(
            update,
            context,
            "Формат: /del_task <позиция>|<номер>",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )
        return
    pos, _, idx_str = text.partition("|")
    pos = pos.strip()
    try:
        idx = int(idx_str.strip())
    except Exception:
        await _ui_update(
            update,
            context,
            "Неверный номер",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )
        return
    instr = load_instructions()
    if pos not in instr or idx < 1 or idx > len(instr.get(pos, [])):
        await _ui_update(
            update,
            context,
            "Нечего удалять",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )
        return
    tasks = instr[pos]
    tasks.pop(idx - 1)
    instr[pos] = tasks
    save_instructions(instr)
    await _ui_update(
        update,
        context,
        "Удалено.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
    )


async def cmd_report_table(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        users = session.query(User).filter(User.is_active == True).all()
        lines = ["Сводная таблица (служил):"]
        for u in users:
            if (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                continue
            served = session.query(ServiceHistory).filter(
                ServiceHistory.user_id == u.user_id,
                ServiceHistory.status == "served"
            ).count()
            lines.append(f"• {(u.full_name or u.username or u.user_id)} — {served}")
        await _ui_update(
            update,
            context,
            "\n".join(lines) or "Нет данных",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )


async def cmd_report_dates(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        rows = session.query(ServiceHistory).order_by(ServiceHistory.service_date.desc()).limit(600).all()
        by_date: Dict[date, list[ServiceHistory]] = {}
        for r in rows:
            if r.status != "served":
                continue
            u = session.get(User, r.user_id)
            if u and (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                continue
            by_date.setdefault(r.service_date, []).append(r)
        lines: list[str] = []
        for d in sorted(by_date.keys(), reverse=True)[:20]:
            items = by_date[d]
            lines.append(d.strftime("%Y-%m-%d"))
            for it in sorted(items, key=lambda x: (x.position or "", x.user_id)):
                name = session.get(User, it.user_id)
                label = name.full_name or name.username or str(it.user_id) if name else str(it.user_id)
                pos = it.position or "—"
                lines.append(f"  ✅ {label} — {pos}")
            lines.append("")
        await _ui_update(
            update,
            context,
            "\n".join(lines) or "Нет данных",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
        )


def _finalize_service_records(session, wk_id: str, service_date: date) -> int:
    session.query(ServiceHistory).filter(
        ServiceHistory.service_date == service_date,
        ServiceHistory.status == "served"
    ).delete()
    added = 0
    for item in _position_assignments_with_pairs(session, wk_id):
        pos = item["position"]
        primary_uid = item.get("primary_uid")
        partner_uid = item.get("partner_uid")
        if primary_uid:
            session.add(ServiceHistory(
                user_id=primary_uid,
                service_date=service_date,
                position=pos,
                status="served"
            ))
            added += 1
        if partner_uid:
            session.add(ServiceHistory(
                user_id=partner_uid,
                service_date=service_date,
                position=pos,
                status="served"
            ))
            added += 1
    session.commit()
    _decrement_holds_after_service(session, wk_id)
    return added


async def _auto_end_service_if_needed(context: CallbackContext, today: date, auto_day: int) -> None:
    if today.weekday() != auto_day:
        return
    service_date = last_sunday(today)
    wk_id = week_id_from_date(service_date)
    with SessionLocal() as session:
        already = session.query(ServiceHistory).filter(
            ServiceHistory.service_date == service_date,
            ServiceHistory.status == "served"
        ).count()
        if already:
            return
        rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
        if not rows:
            return
        added = _finalize_service_records(session, wk_id, service_date)
        recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
    notify_text = (
        f"✅ Служение завершено автоматически ({service_date.strftime('%d.%m.%y')}). "
        "Спасибо всем за участие и служение!"
    )
    for rid in recipients:
        try:
            await context.bot.send_message(chat_id=rid, text=notify_text)
        except Exception:
            pass


async def handle_end_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    tz = ZoneInfo(TIMEZONE)
    today = datetime.now(tz).date()
    service_date = last_sunday(today)
    wk_id = week_id_from_date(service_date)
    with SessionLocal() as session:
        rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
        if not rows:
            await _ui_update(
                update,
                context,
                "Ротация на это служение не найдена.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
            )
            return
        added = _finalize_service_records(session, wk_id, service_date)
        recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
    notify_text = (
        f"✅ Служение завершено ({service_date.strftime('%d.%m.%y')}). "
        "Спасибо всем за участие и служение!"
    )
    sent = 0
    for rid in recipients:
        try:
            await context.bot.send_message(chat_id=rid, text=notify_text)
            sent += 1
        except Exception:
            pass
    await _ui_update(
        update,
        context,
        f"Служение завершено ({service_date.strftime('%d.%m.%y')}). Отмечено служение для {added} участников. Уведомления отправлены: {sent}.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
    )


async def generate_upcoming_rotation(context: CallbackContext):
    tz = ZoneInfo(TIMEZONE)
    today = datetime.now(tz).date()
    if today.weekday() != 6:
        return
    with SessionLocal() as session:
        target_date = upcoming_sunday(today + timedelta(days=7))
        wk_id = week_id_from_date(target_date)
        existing = session.query(Rotation).filter(Rotation.week_id == wk_id).count()
        if existing:
            try:
                rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
                lines = [f"Предпросмотр распределения на {format_date_ru(target_date)} (неделя {wk_id}):"]
                for pos in POSITIONS:
                    rec = next((r for r in rows if r.position == pos), None)
                    if rec:
                        name = _display_name(session, rec.user_id)
                        lines.append(f"• {pos}: {name}")
                    else:
                        lines.append(f"• {pos}: —")
                preview = "\n".join(lines)
                for aid in get_admin_ids_all():
                    try:
                        await context.bot.send_message(chat_id=aid, text=preview)
                    except Exception:
                        pass
            except Exception:
                pass
            return
        assignments = _build_rotation_assignments(session, wk_id, target_date)
        save_rotation_with_history(session, wk_id, assignments, target_date)
        try:
            _upsert_fairness_reasons(session, wk_id, target_date)
        except Exception:
            pass
        try:
            rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
            lines = [f"Предпросмотр распределения на {format_date_ru(target_date)} (неделя {wk_id}):"]
            for pos in POSITIONS:
                rec = next((r for r in rows if r.position == pos), None)
                if rec:
                    name = _display_name(session, rec.user_id)
                    lines.append(f"• {pos}: {name}")
                else:
                    lines.append(f"• {pos}: —")
            preview = "\n".join(lines)
            for aid in get_admin_ids_all():
                try:
                    await context.bot.send_message(chat_id=aid, text=preview)
                except Exception:
                    pass
        except Exception:
            pass

async def duty_daily_reminder(context: CallbackContext):
    tz = ZoneInfo(TIMEZONE)
    today = datetime.now(tz).date()
    if today.weekday() != 0:
        return
    with SessionLocal() as session:
        try:
            prev_wid = previous_week_id(today)
            prev_msgs = session.query(NotifyMsg).filter(
                NotifyMsg.week_id == prev_wid,
                NotifyMsg.msg_type.in_(['duty', 'rsvp'])
            ).all()
            for pm in prev_msgs:
                try:
                    await context.bot.delete_message(chat_id=pm.user_id, message_id=pm.msg_id)
                except Exception:
                    pass
                session.delete(pm)
            session.commit()
        except Exception:
            pass


async def _send_birthday_notifications(session, context: CallbackContext, today: date, time_str: str) -> None:
    people = load_birthdays()
    if not people:
        return
    admin_ids = sorted(get_admin_ids_all())
    if not admin_ids:
        return
    admin_users = {aid: session.get(User, aid) for aid in admin_ids}

    for entry_raw in people:
        entry = _normalize_birthday_entry(entry_raw)
        entry_id = entry.get("id") or ""
        name_gen = _name_genitive(entry.get("name") or "", entry.get("gender"))
        next_dt = _next_birthday_date(entry, today)
        if not next_dt:
            continue
        days_until = (next_dt - today).days
        key = f"{next_dt.isoformat()}:{entry_id}"
        if time_str == "09:00" and days_until in (14, 7):
            age = _birthday_age(entry, next_dt)
            age_text = f"{age} лет" if age is not None else "возраст неизвестен"
            date_short = next_dt.strftime("%d.%m")
            text = (
                f"🎂 Напоминание: через {days_until} дн. ({date_short}) "
                f"день рождения у {name_gen}. Возраст: {age_text}."
            )
            msg_type = f"bday_{days_until}"
            for aid in admin_ids:
                if _is_admin_excluded_for_bday(entry, aid, admin_users.get(aid)):
                    continue
                existing = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == aid,
                    NotifyMsg.week_id == key,
                    NotifyMsg.msg_type == msg_type
                ).first()
                if existing:
                    continue
                try:
                    msg = await context.bot.send_message(chat_id=aid, text=text)
                    session.add(NotifyMsg(user_id=aid, week_id=key, msg_type=msg_type, msg_id=msg.message_id))
                    session.commit()
                except Exception:
                    pass
            if days_until == 7:
                fund_key = _bday_fund_key(entry, next_dt)
                already_sent = session.query(NotifyMsg).filter(
                    NotifyMsg.week_id == fund_key,
                    NotifyMsg.msg_type == "bday_fund"
                ).first()
                if already_sent:
                    continue
                exclude_user = _match_bday_user(session, entry)
                for aid in admin_ids:
                    if _is_admin_excluded_for_bday(entry, aid, admin_users.get(aid)):
                        continue
                    existing = session.query(NotifyMsg).filter(
                        NotifyMsg.user_id == aid,
                        NotifyMsg.week_id == fund_key,
                        NotifyMsg.msg_type == "bday_fund_prompt"
                    ).first()
                    if existing:
                        continue
                    try:
                        date_label = format_date_ru(next_dt)
                        if exclude_user:
                            kb = InlineKeyboardMarkup([
                                [InlineKeyboardButton(text="✅ Запустить рассылку", callback_data=f"bday:fund_confirm:{entry_id}:{exclude_user.user_id}")],
                                [InlineKeyboardButton(text="❌ Отмена", callback_data="bday:back")]
                            ])
                            prompt = (
                                f"💛 Сбор на подарок: через 7 дней день рождения у {name_gen} — {date_label}.\n"
                                "Запустить рассылку команде? Сообщение уйдёт без имени и возраста, "
                                "кроме именинника."
                            )
                        else:
                            kb = InlineKeyboardMarkup([
                                [InlineKeyboardButton(text="Открыть запись", callback_data=f"bday:view:{entry_id}")],
                                [InlineKeyboardButton(text="⬅️ Назад", callback_data="bday:back")]
                            ])
                            prompt = (
                                f"💛 Сбор на подарок: через 7 дней день рождения у {name_gen} — {date_label}.\n"
                                "Не удалось однозначно определить именинника в базе пользователей, "
                                "поэтому рассылка не отправлена. Проверьте имя в списке ДР."
                            )
                        msg = await context.bot.send_message(chat_id=aid, text=prompt, reply_markup=kb)
                        session.add(NotifyMsg(user_id=aid, week_id=fund_key, msg_type="bday_fund_prompt", msg_id=msg.message_id))
                        session.commit()
                    except Exception:
                        pass
            continue

        if time_str == "06:00" and days_until == 0:
            age = _birthday_age(entry, next_dt)
            age_line = f"\nСегодня исполняется {age}." if age is not None else ""
            date_short = next_dt.strftime("%d.%m")
            greeting = (BIRTHDAY_TEXT_FEMALE if entry.get("gender") == "f" else BIRTHDAY_TEXT_MALE).format(
                name=entry.get("name")
            )
            text = (
                f"🎉 Сегодня день рождения у {name_gen} ({date_short}).\n\n"
                f"{greeting}{age_line}"
            )
            user = _match_bday_user(session, entry)
            if user:
                existing_user = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == user.user_id,
                    NotifyMsg.week_id == key,
                    NotifyMsg.msg_type == "bday_greet_user"
                ).first()
                if not existing_user:
                    try:
                        personal = _pick_birthday_message(session, entry)
                        msg = await context.bot.send_message(chat_id=user.user_id, text=personal)
                        session.add(NotifyMsg(
                            user_id=user.user_id,
                            week_id=key,
                            msg_type="bday_greet_user",
                            msg_id=msg.message_id
                        ))
                        session.commit()
                    except Exception:
                        pass
            msg_type = "bday_day"
            for aid in admin_ids:
                if _is_admin_excluded_for_bday(entry, aid, admin_users.get(aid)):
                    continue
                existing = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == aid,
                    NotifyMsg.week_id == key,
                    NotifyMsg.msg_type == msg_type
                ).first()
                if existing:
                    continue
                try:
                    msg = await context.bot.send_message(chat_id=aid, text=text)
                    session.add(NotifyMsg(user_id=aid, week_id=key, msg_type=msg_type, msg_id=msg.message_id))
                    session.commit()
                except Exception:
                    pass


async def checklist_reminder(context: CallbackContext):
    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(tz)
    if now.weekday() != 6:
        return
    t = now.time()
    window = None
    if time(hour=10, minute=30) <= t < time(hour=10, minute=50):
        window = "1030"
    elif time(hour=10, minute=50) <= t < time(hour=11, minute=0):
        window = "1050"
    if not window:
        return
    today = now.date()
    wk_id = week_id_from_date(today)
    rem_type = f"chk_rem_{window}"
    ack_type = f"chk_ack_{window}"
    with SessionLocal() as session:
        progress_rows = session.query(ServiceProgress).filter(ServiceProgress.service_date == today).all()
        for p in progress_rows:
            if p.is_completed:
                rem = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == p.user_id,
                    NotifyMsg.week_id == wk_id,
                    NotifyMsg.msg_type == rem_type
                ).first()
                if rem:
                    try:
                        await context.bot.delete_message(chat_id=p.user_id, message_id=rem.msg_id)
                    except Exception:
                        pass
                    session.delete(rem)
                    session.commit()
                continue
            u = session.get(User, p.user_id)
            if not u or not u.is_active:
                continue
            if u.role == "sound":
                continue
            ack = session.query(NotifyMsg).filter(
                NotifyMsg.user_id == p.user_id,
                NotifyMsg.week_id == wk_id,
                NotifyMsg.msg_type == ack_type
            ).first()
            if ack:
                continue
            rem = session.query(NotifyMsg).filter(
                NotifyMsg.user_id == p.user_id,
                NotifyMsg.week_id == wk_id,
                NotifyMsg.msg_type == rem_type
            ).first()
            if rem:
                try:
                    await context.bot.delete_message(chat_id=p.user_id, message_id=rem.msg_id)
                except Exception:
                    pass
            text = (
                "⏰ Инструктаж не закончен. Пожалуйста, отметь все пункты чек-листа.\n"
                "Если сейчас занят(а), нажми «Сейчас закончу»."
            )
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(text="🕒 Сейчас закончу", callback_data=f"chk:ack:{window}:{wk_id}")]
            ])
            try:
                msg = await context.bot.send_message(chat_id=p.user_id, text=text, reply_markup=kb)
                if not rem:
                    rem = NotifyMsg(user_id=p.user_id, week_id=wk_id, msg_type=rem_type, msg_id=msg.message_id)
                else:
                    rem.msg_id = msg.message_id
                session.add(rem)
                session.commit()
            except Exception:
                pass


async def notifier(context: CallbackContext):
    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(tz)
    weekday = now.weekday()  # Monday=0
    time_str = now.strftime("%H:%M")
    today = now.date()
    with SessionLocal() as session:
        auto_day = int(_get_setting(session, "auto_end_day", str(AUTO_END_DAY)))
        auto_time = _get_setting(session, "auto_end_time", AUTO_END_TIME)
        users = session.query(User).filter(User.is_active == True).all()
        for u in users:
            days = [int(x) for x in (u.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
            notif_time = (u.notification_time or DEFAULT_NOTIFICATION_TIME)
            if weekday in days and notif_time == time_str:
                wk_id = week_id_from_date(upcoming_sunday(today))
                assignment = _assignment_for_user(session, wk_id, u.user_id)
                position = assignment["position"] if assignment else None
                second_day = None
                if len(days) >= 2:
                    second_day = sorted(days)[1]
                is_second_day_now = (second_day is not None and weekday == second_day)
                if position:
                    base_text = _build_assignment_message(
                        session,
                        wk_id,
                        u.user_id,
                        include_rsvp=False,
                        include_arrival=True
                    ) or ""
                else:
                    base_text = (
                        f"Привет, {u.full_name or u.username or u.user_id}! "
                        "В это воскресенье у тебя нет позиции. Твое служение — в зале: "
                        "поклонение, Слово, молитва, причастие. Благословений!"
                    )
                if is_second_day_now:
                    r = session.query(Rsvp).filter(Rsvp.user_id == u.user_id, Rsvp.week_id == wk_id).first()
                    if not r:
                        r = Rsvp(user_id=u.user_id, week_id=wk_id, status="unknown")
                        session.add(r)
                        session.commit()
                    kb = InlineKeyboardMarkup([
                        [
                            InlineKeyboardButton(text="✅ Буду", callback_data=f"rsvp:{wk_id}:{u.user_id}:yes"),
                            InlineKeyboardButton(text="🤒 Заболел", callback_data=f"rsvp:{wk_id}:{u.user_id}:sick"),
                            InlineKeyboardButton(text="❌ Не буду", callback_data=f"rsvp:{wk_id}:{u.user_id}:no"),
                        ]
                    ])
                    try:
                        if position:
                            text_rsvp = _build_assignment_message(
                                session,
                                wk_id,
                                u.user_id,
                                include_rsvp=True,
                                include_arrival=True
                            ) or base_text
                        else:
                            text_rsvp = base_text
                        msg = await context.bot.send_message(
                            chat_id=u.user_id,
                            text=text_rsvp,
                            reply_markup=kb
                        )
                        try:
                            prev_wid = previous_week_id(today)
                            prev_rec = session.query(NotifyMsg).filter(NotifyMsg.user_id == u.user_id, NotifyMsg.week_id == prev_wid, NotifyMsg.msg_type == 'rsvp').first()
                            if prev_rec and datetime.now(ZoneInfo(TIMEZONE)).weekday() == 0:
                                try:
                                    await context.bot.delete_message(chat_id=u.user_id, message_id=prev_rec.msg_id)
                                except Exception:
                                    pass
                                session.delete(prev_rec)
                                session.commit()
                            cur_wid = wk_id
                            cur_rec = session.query(NotifyMsg).filter(NotifyMsg.user_id == u.user_id, NotifyMsg.week_id == cur_wid, NotifyMsg.msg_type == 'rsvp').first()
                            if not cur_rec:
                                cur_rec = NotifyMsg(user_id=u.user_id, week_id=cur_wid, msg_type='rsvp', msg_id=msg.message_id)
                            else:
                                cur_rec.msg_id = msg.message_id
                            session.add(cur_rec)
                            session.commit()
                        except Exception:
                            pass
                    except Exception:
                        pass
                else:
                    try:
                        await context.bot.send_message(chat_id=u.user_id, text=base_text)
                    except Exception:
                        pass
                if is_second_day_now:
                    try:
                        q, cur = _load_duty_queue(session)
                        if q and q[cur] == u.user_id:
                            cur_wid = week_id_from_date(today)
                            existing = session.query(NotifyMsg).filter(
                                NotifyMsg.user_id == u.user_id,
                                NotifyMsg.week_id == cur_wid,
                                NotifyMsg.msg_type == 'duty'
                            ).first()
                            if not existing:
                                sunday = upcoming_sunday(today)
                                date_ru = format_date_ru(sunday)
                                name = _display_name(session, u.user_id)
                                duty_text = (
                                    f"🧹 Дежурство по коморке — {date_ru}.\n\n"
                                    f"{name}, на этой неделе ваша очередь дежурить в коморке. "
                                    f"Спасибо за вашу заботу о доме Божьем!\n\n"
                                    f"Пожалуйста, приходите чуть заранее, проследите за порядком, "
                                    f"а после служения помогите с уборкой. Да благословит вас Господь!"
                                )
                                msg2 = await context.bot.send_message(chat_id=u.user_id, text=duty_text)
                                session.add(NotifyMsg(user_id=u.user_id, week_id=cur_wid, msg_type='duty', msg_id=msg2.message_id))
                                session.commit()
                    except Exception:
                        pass
        broadcasts = load_weekly_broadcasts()
        for b in broadcasts:
            if not b.get("enabled", True):
                continue
            if int(b.get("day", -1)) != weekday:
                continue
            if str(b.get("time", "")).strip() != time_str:
                continue
            text = str(b.get("text") or "").strip()
            if not text:
                continue
            audience = b.get("audience", "all")
            if audience == "admins":
                recipients = get_admin_ids_all()
            elif audience == "media":
                recipients = [u.user_id for u in users if u.role == "media"]
            else:
                recipients = [u.user_id for u in users]
            key = today.isoformat()
            msg_type = f"weekly:{b.get('id')}"
            for rid in recipients:
                existing = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == rid,
                    NotifyMsg.week_id == key,
                    NotifyMsg.msg_type == msg_type
                ).first()
                if existing:
                    continue
                try:
                    msg = await context.bot.send_message(chat_id=rid, text=text)
                    session.add(NotifyMsg(user_id=rid, week_id=key, msg_type=msg_type, msg_id=msg.message_id))
                    session.commit()
                except Exception:
                    pass

        if time_str == auto_time:
            await _auto_end_service_if_needed(context, today, auto_day)
        if time_str in {"06:00", "09:00"}:
            await _send_birthday_notifications(session, context, today, time_str)
def build_app() -> Application:
    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", send_help))
    app.add_handler(CommandHandler("id", cmd_id))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CommandHandler("force_rotate", cmd_force_rotate))
    app.add_handler(CommandHandler("preview_rotation", cmd_preview_rotation))
    app.add_handler(CommandHandler("report_table", cmd_report_table))
    app.add_handler(CommandHandler("report_dates", cmd_report_dates))
    app.add_handler(CommandHandler("add_task", cmd_add_task))
    app.add_handler(CommandHandler("del_task", cmd_del_task))

    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), on_text))

    app.add_handler(CallbackQueryHandler(on_menu_callback, pattern=r"^menu:"))
    app.add_handler(CallbackQueryHandler(on_rsvp_callback, pattern=r"^rsvp:"))
    app.add_handler(CallbackQueryHandler(on_duty_callback, pattern=r"^duty:"))
    app.add_handler(CallbackQueryHandler(on_stats_callback, pattern=r"^stats:"))
    app.add_handler(CallbackQueryHandler(on_instruction_close, pattern=r"^instr:"))
    app.add_handler(CallbackQueryHandler(on_checklist_toggle, pattern=r"^chk:"))
    app.add_handler(CallbackQueryHandler(on_admin_callback, pattern=r"^adm:"))
    app.add_handler(CallbackQueryHandler(on_bday_callback, pattern=r"^bday:"))
    app.add_handler(CallbackQueryHandler(on_weekly_broadcast_callback, pattern=r"^wb:"))
    app.add_handler(CallbackQueryHandler(on_extra_training_callback, pattern=r"^extra:"))
    app.add_handler(CallbackQueryHandler(on_instructions_admin_callback, pattern=r"^instradm:"))
    app.add_handler(CallbackQueryHandler(on_settings_callback, pattern=r"^set:"))
    app.add_handler(CallbackQueryHandler(on_admin_callback, pattern=r"^setu:"))

    app.job_queue.run_repeating(notifier, interval=60, first=0)
    app.job_queue.run_repeating(checklist_reminder, interval=10, first=0)


    return app

async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("extra_images"):
        await handle_extra_training_photo(update, context)
        return


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("awaiting_bcall"):
        await handle_broadcast_input(update, context)
        return
    if context.user_data.get("awaiting_bcone"):
        await handle_broadcast_input_one(update, context)
        return
    if context.user_data.get("hold_edit"):
        await handle_hold_input(update, context)
        return
    if context.user_data.get("admin_msg_to"):
        await handle_admin_contact_input(update, context)
        return
    if context.user_data.get("bday_add"):
        await handle_bday_add_input(update, context)
        return
    if context.user_data.get("bday_edit"):
        await handle_bday_edit_input(update, context)
        return
    if context.user_data.get("weekly_edit"):
        await handle_weekly_broadcast_input(update, context)
        return
    if context.user_data.get("weekly_create"):
        await handle_weekly_broadcast_create_input(update, context)
        return
    if context.user_data.get("extra_edit"):
        await handle_extra_training_text_input(update, context)
        return
    if context.user_data.get("extra_link_edit"):
        await handle_extra_training_link_input(update, context)
        return
    if context.user_data.get("extra_images"):
        data = context.user_data.get("extra_images") or {}
        idx = data.get("idx")
        if isinstance(idx, int):
            await _ui_update(
                update,
                context,
                "Ожидаю фото для доп. обучения. Отправьте фото или нажмите «Назад».",
                reply_markup=_build_extra_training_images_kb(idx)
            )
        else:
            await show_main_menu(update, context, note="Ожидаю фото для доп. обучения.")
        return
    if context.user_data.get("instr_edit"):
        await handle_instructions_edit_input(update, context)
        return
    await show_main_menu(update, context, note="Пожалуйста, используйте меню ниже.")



if __name__ == "__main__":
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in environment")
    application = build_app()
    print("Bot started and polling")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PAD

# PA
