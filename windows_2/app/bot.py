import asyncio
import json
import logging
import os
import random
import itertools
import re
import shutil
from datetime import datetime, time, timedelta, date
from pathlib import Path
from typing import List, Dict, Optional, Tuple
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import (
    Column, Integer, String, Boolean, TIMESTAMP, Date, create_engine, Text, inspect as sa_inspect, or_
)
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.exc import OperationalError
from sqlalchemy.sql import func
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.constants import ParseMode
from telegram.error import BadRequest, NetworkError, TimedOut
from telegram.ext import (
    Application, ApplicationBuilder, CommandHandler, ContextTypes,
    MessageHandler, filters, CallbackContext, CallbackQueryHandler, ConversationHandler
)
from dotenv import load_dotenv

load_dotenv()
logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("media_bot")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("apscheduler").setLevel(logging.WARNING)

# ----------------------
# Environment & constants
# ----------------------
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
CONFIG_DIR = BASE_DIR / "config"
DB_PATH = Path(os.getenv("DB_PATH", "/data/bot.db"))
BIRTHDAYS_PATH = CONFIG_DIR / "birthdays.json"
EXTRA_TRAINING_PATH = CONFIG_DIR / "extra_training.json"

DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
if not DB_PATH.exists():
    legacy_candidates = [
        BASE_DIR / "data" / "user_data.db",
        BASE_DIR / "data" / "bot.db",
        Path("/app/data/bot.db"),
        Path("/app/data/user_data.db"),
    ]
    for legacy_path in legacy_candidates:
        try:
            if legacy_path != DB_PATH and legacy_path.exists():
                DB_PATH.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(legacy_path, DB_PATH)
                break
        except Exception:
            pass
BOT_TOKEN = os.getenv("BOT_TOKEN")
TIMEZONE = os.getenv("TZ", "Europe/Moscow")
AUTO_END_DAY = int(os.getenv("AUTO_END_DAY", "6"))
AUTO_END_TIME = os.getenv("AUTO_END_TIME", "15:00")
# Allow assigning admins into rotation only if explicitly enabled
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
SOUND_POSITION = "Звук"
DEFAULT_SOUND_CHECKLIST = [
    "Включить пульт.",
    "Подключить устройство управления (компьютер, iPad или телефон) и проверить управление.",
    "Включить мониторы для звука.",
    "Проверить прохождение сигналов на каждом канале.",
    "Подключиться к приложению ATEM Software Control.",
    "Проверить синхронизацию видео и аудио (по хлопку или по словам); выставить или выключить задержку в канале МИК1 в ATEM Software Control.",
    "Уточнить у звукорежиссёра или лидера прославления изменения в составе и количестве инструментов.",
    "Во время саундчека настроить баланс звука.",
    "Во время трансляции постоянно контролировать звук в каналах YouTube, VK1, VK2: баланс и наличие сигнала.",
    "По окончании трансляции выключить мониторы и пульт.",
    "Навести порядок на рабочем столе.",
]

DEFAULT_NOTIFICATION_DAYS = "1,3"  # Monday, Wednesday
DEFAULT_NOTIFICATION_TIME = "12:00"
DUTY_AUTO_ADVANCE_SETTING = "duty_last_auto_advance"
DUTY_CLEANUP_SETTING = "duty_last_cleanup"
BIRTHDAY_FUND_CARD = os.getenv("BIRTHDAY_FUND_CARD", "2200 7020 0739 3106")
BIRTHDAY_FUND_SBP = os.getenv("BIRTHDAY_FUND_SBP", "+79512394712")
BIRTHDAY_FUND_BANK = os.getenv("BIRTHDAY_FUND_BANK", "Тинькофф")
BIRTHDAY_FUND_NAME = os.getenv("BIRTHDAY_FUND_NAME", "Арсений Б.")

BIRTHDAY_MESSAGES_PATH = CONFIG_DIR / "birthday_messages.json"
DEFAULT_BIRTHDAY_MESSAGES: list[dict] = [
    {"id": "b01", "text": "Дорогой(ая) {name_call}! Пусть Господь укрепит тебя, наполнит миром и радостью, и благословит твое служение. «Господь да благословит тебя и сохранит тебя» (Чис. 6:24). — Медиа бот"},
    {"id": "b02", "text": "{name_call}, в этот день благодарим Бога за тебя! Да даст Он тебе мудрость, силу и радость в каждом дне. «Радуйтесь всегда в Господе» (Флп. 4:4). — Медиа бот"},
    {"id": "b03", "text": "С днём рождения, {name_call}! Да будет Господь твоей твердыней и опорой. «Господь — твердыня моя» (Пс. 17:3). — Медиа бот"},
    {"id": "b04", "text": "{name_call}, пусть Господь обновляет твою силу и ведет во всем. «А надеющиеся на Господа обновятся в силе» (Ис. 40:31). — Медиа бот"},
    {"id": "b05", "text": "С днём рождения, {name_call}! Да наполнит Бог твое сердце миром и утешением. «Мир Божий… да сохранит сердца ваши» (Флп. 4:7). — Медиа бот"},
    {"id": "b06", "text": "{name_call}, благодарим Бога за твой труд. Пусть Он вознаградит и укрепит тебя! «Труд ваш не тщетен пред Господом» (1 Кор. 15:58). — Медиа бот"},
    {"id": "b07", "text": "С днём рождения, {name_call}! Да ведет тебя Господь на всех путях. «Я научу тебя и буду руководить» (Пс. 31:8). — Медиа бот"},
    {"id": "b08", "text": "{name_call}, пусть любовь Божия наполняет твое сердце и дом. «Любовь Божия излилась в сердца наши» (Рим. 5:5). — Медиа бот"},
    {"id": "b09", "text": "С днём рождения, {name_call}! Да будет Господь твоим Пастырем и Утешителем. «Господь — Пастырь мой» (Пс. 22:1). — Медиа бот"},
    {"id": "b10", "text": "{name_call}, пусть Божья благость сопровождает тебя во все дни. «Благость и милость да сопровождают меня» (Пс. 22:6). — Медиа бот"},
    {"id": "b11", "text": "С днём рождения, {name_call}! Да укрепит Господь твои руки и сердце. «Господь — сила моя» (Исх. 15:2). — Медиа бот"},
    {"id": "b12", "text": "{name_call}, пусть Господь наполнит тебя надеждой и радостью. «Бог надежды да исполнит вас радости и мира» (Рим. 15:13). — Медиа бот"},
    {"id": "b13", "text": "С днём рождения, {name_call}! Да будет Господь твоим светом. «Господь — свет мой и спасение моё» (Пс. 26:1). — Медиа бот"},
    {"id": "b14", "text": "{name_call}, пусть Бог даст тебе мир и мудрость. «Начало мудрости — страх Господень» (Притч. 9:10). — Медиа бот"},
    {"id": "b15", "text": "С днём рождения, {name_call}! Да укрепит тебя Господь и благословит каждый шаг. «Он сохранит тебя от всякого зла» (Пс. 120:7). — Медиа бот"},
    {"id": "b16", "text": "{name_call}, пусть Господь направляет тебя в служении и в жизни. «Пути Господни милость и истина» (Пс. 24:10). — Медиа бот"},
    {"id": "b17", "text": "С днём рождения, {name_call}! Да наполнит Бог твой день радостью и благодарностью. «Всё, что дышит, да хвалит Господа» (Пс. 150:6). — Медиа бот"},
    {"id": "b18", "text": "{name_call}, пусть Божий мир хранит тебя и твой дом. «Господь мира да даст вам мир» (2 Фес. 3:16). — Медиа бот"},
    {"id": "b19", "text": "С днём рождения, {name_call}! Да будет Господь твоей защитой и прибежищем. «Ты прибежище моё» (Пс. 31:7). — Медиа бот"},
    {"id": "b20", "text": "{name_call}, пусть Господь благословит тебя богатством Своей любви и милости. «Милость Господня во век» (Пс. 135:1). — Медиа бот"},
]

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
            "Завтра воскресное служение. Отдохните и приходите готовыми. Благословений! 🙏"
        ),
    },
    {
        "id": "sat_early_arrival",
        "name": "Суббота — приехать к 09:00",
        "day": 5,
        "time": "20:00",
        "audience": "media",
        "enabled": True,
        "text": "Напоминание: завтра приезжаем к 09:00.",
    },
    {
        "id": "sun_start_reminder",
        "name": "Воскресенье 09:00 — напоминание о старте",
        "day": 6,
        "time": "09:00",
        "audience": "media",
        "enabled": True,
        "text": "Когда приедешь в зал, не забудь нажать кнопку «Начать служение». 🙌",
    },
    {
        "id": "sun_11_encouragement",
        "name": "Воскресенье 11:00 — ободрение",
        "day": 6,
        "time": "11:00",
        "audience": "all",
        "enabled": True,
        "text": "Команда, Господь да укрепит вас сегодня! (Исх. 15:2)",
    },
]

DEFAULT_EXTRA_TRAINING_TEXTS = {
    "Камера 1": (
        "Камера 1 — главный общий план.\n"
        "• Стабильный общий/полуобщий.\n"
        "• При упоминании экрана — общий."
    ),
    "Камера 2": (
        "Камера 2 — ближние планы.\n"
        "• Прославление: детали/лица.\n"
        "• Проповедь: пастор крупнее."
    ),
    "Atem Mini (оператор)": (
        "ATEM Mini — переключение по смыслу.\n"
        "• Общий по умолчанию; ключевые моменты — крупнее."
    ),
}

# ----------------------
# DB models (SQLAlchemy)
# ----------------------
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
    position = Column(String)
    user_id = Column(Integer)
    remaining = Column(Integer, default=1)
    set_by = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class RotationPartner(Base):
    __tablename__ = "rotation_partners"

    id = Column(Integer, primary_key=True)
    week_id = Column(String)   # YYYY-WW
    position = Column(String)
    user_id = Column(Integer)
    set_by = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

class UnassignedDecision(Base):
    __tablename__ = "unassigned_decisions"

    id = Column(Integer, primary_key=True)
    week_id = Column(String)   # YYYY-WW
    user_id = Column(Integer)
    status = Column(String, default="pending")  # pending/assigned/rested
    position = Column(String)  # optional assigned position
    decided_by = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())
    updated_at = Column(TIMESTAMP, server_default=func.current_timestamp(), onupdate=func.current_timestamp())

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

class UserMessage(Base):
    __tablename__ = "user_messages"
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer)
    msg_id = Column(Integer)
    created_at = Column(TIMESTAMP, server_default=func.current_timestamp())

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
    """All admin recipients including superadmins."""
    return list(set(load_admin_ids() + load_superadmin_ids()))

engine = create_engine(f"sqlite:///{DB_PATH}")
SessionLocal = sessionmaker(bind=engine)


def _bootstrap_database() -> None:
    expected_tables = sorted(Base.metadata.tables.keys())
    before_tables: set[str] = set()
    try:
        before_tables = set(sa_inspect(engine).get_table_names())
    except Exception as exc:
        logger.warning("Failed to inspect database schema before bootstrap: %s", exc)
    Base.metadata.create_all(bind=engine)
    try:
        after_tables = set(sa_inspect(engine).get_table_names())
    except Exception as exc:
        logger.warning("Failed to inspect database schema after bootstrap: %s", exc)
        after_tables = before_tables
    created_tables = [name for name in expected_tables if name not in before_tables and name in after_tables]
    if created_tables:
        logger.warning("Database bootstrap created missing tables: %s", ", ".join(created_tables))
    logger.info("Database ready: %s", DB_PATH)


_bootstrap_database()
# Ensure single DutyOrder row exists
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

# ----------------------
# Helpers
# ----------------------

def week_id_from_date(d: date) -> str:
    return f"{d.isocalendar().year}-{d.isocalendar().week:02d}"


def date_from_week_id(wk_id: str) -> date:
    """Convert YYYY-WW to Sunday date of that ISO week."""
    y_str, w_str = wk_id.split("-")
    y, w = int(y_str), int(w_str)
    # ISO weekday: 7 = Sunday
    return date.fromisocalendar(y, w, 7)


def format_date_ru(d: date) -> str:
    """Human-friendly Russian date like '9 ноября 2025'."""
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
    # Sunday is 6; this returns today if it's Sunday, otherwise previous Sunday
    return d - timedelta(days=(d.weekday() + 1) % 7)


def upcoming_week_id(d: date | None = None) -> str:
    return week_id_from_date(upcoming_sunday(d))

def previous_week_id(d: date | None = None) -> str:
    d = d or date.today()
    last_sunday = upcoming_sunday(d) - timedelta(days=7)
    return week_id_from_date(last_sunday)


def previous_week_id_from_week_id(wk_id: str) -> str:
    """Return previous ISO week id for a given YYYY-WW."""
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
    """Load detailed instructions from config/full_instructions.json.
    Structure: {"common": str, "positions": {position: str}}
    """
    path = CONFIG_DIR / "full_instructions.json"
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def save_full_instructions(data: dict) -> None:
    path = CONFIG_DIR / "full_instructions.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def load_sound_checklist() -> List[str]:
    try:
        instructions = load_instructions()
    except Exception:
        instructions = {}
    raw = instructions.get(SOUND_POSITION, [])
    tasks: list[str] = []
    if isinstance(raw, list):
        for item in raw:
            text = str(item).strip()
            if text:
                tasks.append(text)
    return tasks or list(DEFAULT_SOUND_CHECKLIST)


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
    # Ensure new defaults are present without overwriting custom edits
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


def load_birthday_messages() -> list[dict]:
    if not BIRTHDAY_MESSAGES_PATH.exists():
        save_birthday_messages(DEFAULT_BIRTHDAY_MESSAGES)
        return list(DEFAULT_BIRTHDAY_MESSAGES)
    try:
        raw = json.loads(BIRTHDAY_MESSAGES_PATH.read_text(encoding="utf-8"))
    except Exception:
        save_birthday_messages(DEFAULT_BIRTHDAY_MESSAGES)
        return list(DEFAULT_BIRTHDAY_MESSAGES)
    items = raw.get("messages") if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        save_birthday_messages(DEFAULT_BIRTHDAY_MESSAGES)
        return list(DEFAULT_BIRTHDAY_MESSAGES)
    normalized = []
    for m in items:
        if not isinstance(m, dict):
            continue
        mid = str(m.get("id") or "").strip()
        text = str(m.get("text") or "").strip()
        if mid and text:
            normalized.append({"id": mid, "text": text})
    if not normalized:
        save_birthday_messages(DEFAULT_BIRTHDAY_MESSAGES)
        return list(DEFAULT_BIRTHDAY_MESSAGES)
    return normalized


def save_birthday_messages(items: list[dict]) -> None:
    payload = {"messages": items}
    BIRTHDAY_MESSAGES_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _normalize_birthday_entry(entry: dict) -> dict:
    e = dict(entry)
    e.setdefault("id", "")
    e.setdefault("name", "")
    e.setdefault("name_call", "")
    e.setdefault("day", 0)
    e.setdefault("month", 0)
    e.setdefault("year", None)
    e.setdefault("gender", "m")
    e.setdefault("user_id", None)
    e.setdefault("used_messages", [])
    e.setdefault("exclude_admin_ids", [])
    e.setdefault("exclude_admin_usernames", [])
    e.setdefault("exclude_admin_names", [])
    # Normalize types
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
    # Normalize user_id and name_call
    try:
        e["user_id"] = int(e["user_id"]) if e.get("user_id") is not None and str(e.get("user_id")).isdigit() else None
    except Exception:
        e["user_id"] = None
    if not e.get("name_call"):
        e["name_call"] = e.get("name", "")
    # Normalize exclude lists
    e["exclude_admin_ids"] = [int(x) for x in e.get("exclude_admin_ids", []) if str(x).isdigit()]
    e["exclude_admin_usernames"] = [str(x).lstrip("@") for x in e.get("exclude_admin_usernames", []) if str(x)]
    e["exclude_admin_names"] = [str(x) for x in e.get("exclude_admin_names", []) if str(x)]
    if not isinstance(e.get("used_messages"), list):
        e["used_messages"] = []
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
    # Validate day/month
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
        # Auto-exclude admin with the same displayed name
        if name and full and full == name:
            return True
    return False


def is_superadmin(user_id: int) -> bool:
    return user_id in load_superadmin_ids()


def is_admin(user_id: int) -> bool:
    # superadmins имеют админ-права
    return user_id in load_admin_ids() or user_id in load_superadmin_ids()


def get_admin_ids_all() -> list[int]:
    """All admin recipients including superadmins."""
    return list(set(load_admin_ids() + load_superadmin_ids()))


# ---- UI helpers: track and update a single UI message ----
def _remember_ui_message(context: ContextTypes.DEFAULT_TYPE, message) -> None:
    try:
        context.user_data["ui_prev"] = message.message_id
    except Exception:
        pass


def _track_user_message(user_id: int, msg_id: int, keep_limit: int = 0) -> None:
    """Store message ids for later cleanup. Best-effort, never raises. keep_limit=0 means no pruning."""
    try:
        with SessionLocal() as session:
            session.add(UserMessage(user_id=user_id, msg_id=msg_id))
            session.commit()
            # Keep only last N messages per user
            if keep_limit > 0:
                old = session.query(UserMessage).filter(UserMessage.user_id == user_id).order_by(UserMessage.id.desc()).offset(keep_limit).all()
                if old:
                    for r in old:
                        session.delete(r)
                    session.commit()
    except Exception:
        pass


async def _send_and_track(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = None,
) -> Optional[object]:
    """Send a message and track it for cleanup."""
    try:
        msg = await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        try:
            _track_user_message(chat_id, msg.message_id)
        except Exception:
            pass
        return msg
    except Exception:
        return None


async def _safe_query_answer(query, *args, **kwargs) -> None:
    if not query:
        return
    try:
        await query.answer(*args, **kwargs)
    except (BadRequest, TimedOut, NetworkError):
        return
    except Exception:
        return


async def _ui_update(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    reply_markup: Optional[InlineKeyboardMarkup] = None,
    parse_mode: Optional[str] = None,
) -> None:
    """Edit the current UI message or send a new one if needed."""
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
                try:
                    _track_user_message(sent.chat_id, sent.message_id)
                except Exception:
                    pass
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
        try:
            _track_user_message(sent.chat_id, sent.message_id)
        except Exception:
            pass
        return
    if chat_id:
        sent = await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=reply_markup, parse_mode=parse_mode)
        _remember_ui_message(context, sent)
        try:
            _track_user_message(chat_id, sent.message_id)
        except Exception:
            pass


async def _delete_user_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not update.message:
        return
    try:
        chat_id = update.effective_chat.id if update.effective_chat else update.message.chat_id
        await context.bot.delete_message(chat_id=chat_id, message_id=update.message.message_id)
    except Exception:
        pass


async def _track_incoming_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Track all incoming user messages so we can clean chat later."""
    if not update.message:
        return
    try:
        uid = update.effective_user.id if update.effective_user else update.message.chat_id
        _track_user_message(uid, update.message.message_id)
    except Exception:
        pass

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
    rows.append([InlineKeyboardButton(text="✉️ Написать админу", callback_data="menu:contact_admin")])
    rows.append([InlineKeyboardButton(text="🧹 Очистить чат", callback_data="menu:clear_chat")])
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
        [InlineKeyboardButton(text="🏁 Конец служения", callback_data="menu:end_service")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:home")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_contact_admin_kb(session) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for aid in sorted(get_admin_ids_all()):
        u = session.get(User, aid)
        label = (u.full_name or u.username or str(aid)) if u else str(aid)
        rows.append([InlineKeyboardButton(text=label, callback_data=f"menu:contact_pick:{aid}")])
    rows.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(rows or [[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])


def _build_broadcast_menu_kb() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text="✉️ Рассылка всем", callback_data="menu:broadcast_all")],
        [InlineKeyboardButton(text="✉️ Рассылка пользователю", callback_data="menu:broadcast_one")],
        [InlineKeyboardButton(text="🎁 Сбор на подарок", callback_data="menu:broadcast_bday_fund")],
        [InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")],
    ]
    return InlineKeyboardMarkup(rows)


def _build_bday_fund_birthdays_kb(people: list[dict], today: date, page: int = 0) -> InlineKeyboardMarkup:
    ordered = _birthdays_sorted(people, today)
    page_size = 12
    total_pages = max(1, (len(ordered) + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start = page * page_size
    end = start + page_size
    subset = ordered[start:end]
    rows: list[list[InlineKeyboardButton]] = []
    for p in subset:
        label = f"{_format_bday_date(p)} — {p.get('name') or 'Без имени'}"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"adm:bfund_pick:{p.get('id')}")])
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:bfund_menu:{page-1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="➡️ Далее", callback_data=f"adm:bfund_menu:{page+1}"))
    if nav:
        rows.append(nav)
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:broadcasts")])
    return InlineKeyboardMarkup(rows)


def _default_fund_person_mode(entry: dict) -> str:
    return "sister" if entry.get("gender") == "f" else "brother"


def _fund_person_human(mode: str) -> str:
    return "сестра" if mode == "sister" else "брат"


def _bday_fund_state_init_for_entry(context: ContextTypes.DEFAULT_TYPE, session, entry: dict) -> set[int]:
    state = context.user_data.get("bday_fund_state")
    if isinstance(state, dict) and state.get("entry_id") == entry.get("id"):
        if state.get("person_mode") not in {"brother", "sister"}:
            state["person_mode"] = _default_fund_person_mode(entry)
            context.user_data["bday_fund_state"] = state
        return set(int(x) for x in state.get("exclude_ids", []) if str(x).isdigit())
    exclude_ids: set[int] = set()
    matched = _match_bday_user(session, entry)
    if matched:
        exclude_ids.add(int(matched.user_id))
    context.user_data["bday_fund_state"] = {
        "entry_id": entry.get("id"),
        "exclude_ids": sorted(exclude_ids),
        "person_mode": _default_fund_person_mode(entry),
    }
    return exclude_ids


def _bday_fund_state_get(context: ContextTypes.DEFAULT_TYPE, entry_id: str) -> set[int]:
    state = context.user_data.get("bday_fund_state")
    if not isinstance(state, dict) or state.get("entry_id") != entry_id:
        return set()
    return set(int(x) for x in state.get("exclude_ids", []) if str(x).isdigit())


def _bday_fund_state_get_person(context: ContextTypes.DEFAULT_TYPE, entry: dict) -> str:
    state = context.user_data.get("bday_fund_state")
    if isinstance(state, dict) and state.get("entry_id") == entry.get("id"):
        mode = state.get("person_mode")
        if mode in {"brother", "sister"}:
            return mode
    return _default_fund_person_mode(entry)


def _bday_fund_state_set(
    context: ContextTypes.DEFAULT_TYPE,
    entry_id: str,
    exclude_ids: set[int],
    person_mode: Optional[str] = None
) -> None:
    state = context.user_data.get("bday_fund_state")
    current_mode = None
    if isinstance(state, dict) and state.get("entry_id") == entry_id:
        current_mode = state.get("person_mode")
    mode = person_mode if person_mode in {"brother", "sister"} else current_mode
    if mode not in {"brother", "sister"}:
        mode = "brother"
    context.user_data["bday_fund_state"] = {
        "entry_id": entry_id,
        "exclude_ids": sorted(int(x) for x in exclude_ids),
        "person_mode": mode,
    }


def _build_bday_fund_exclude_kb(
    session,
    entry_id: str,
    exclude_ids: set[int],
    page: int = 0,
    person_mode: str = "brother"
) -> InlineKeyboardMarkup:
    users = _visible_users_query(session).order_by(User.full_name.asc(), User.username.asc()).all()
    page_size = 24
    total_pages = max(1, (len(users) + page_size - 1) // page_size)
    page = max(0, min(page, total_pages - 1))
    start = page * page_size
    end = start + page_size
    subset = users[start:end]
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for u in subset:
        mark = "✅" if u.user_id in exclude_ids else "⬜"
        display = u.full_name or (f"@{u.username}" if u.username else str(u.user_id))
        if not u.is_active:
            display = f"{display} (off)"
        label = f"{mark} {display}"[:30]
        row.append(InlineKeyboardButton(text=label, callback_data=f"adm:bfund_excl:{entry_id}:{u.user_id}:{page}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    nav: list[InlineKeyboardButton] = []
    if page > 0:
        nav.append(InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:bfund_excl_page:{entry_id}:{page-1}"))
    if page + 1 < total_pages:
        nav.append(InlineKeyboardButton(text="➡️ Далее", callback_data=f"adm:bfund_excl_page:{entry_id}:{page+1}"))
    if nav:
        rows.append(nav)
    person_row = [
        InlineKeyboardButton(
            text=("✅ 👨 Брата" if person_mode == "brother" else "⬜ 👨 Брата"),
            callback_data=f"adm:bfund_person:{entry_id}:brother:{page}"
        ),
        InlineKeyboardButton(
            text=("✅ 👩 Сестру" if person_mode == "sister" else "⬜ 👩 Сестру"),
            callback_data=f"adm:bfund_person:{entry_id}:sister:{page}"
        ),
    ]
    rows.append(person_row)
    rows.append([InlineKeyboardButton(text="✅ Отправить рассылку", callback_data=f"adm:bfund_send:{entry_id}")])
    rows.append([InlineKeyboardButton(text="🔄 Выбрать именинника", callback_data="adm:bfund_menu:0")])
    rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="adm:bcancel")])
    return InlineKeyboardMarkup(rows)


def _build_bday_fund_exclude_text(session, entry: dict, exclude_ids: set[int], person_mode: str = "brother") -> str:
    next_dt = _next_birthday_date(entry, date.today())
    date_label = format_date_ru(next_dt) if next_dt else _format_bday_date(entry)
    date_short = next_dt.strftime("%d.%m") if next_dt else _format_bday_date(entry)
    name = entry.get("name") or "—"
    name_gen = _name_genitive(name, entry.get("gender"))
    active_users = session.query(User).filter(User.is_active == True).all()
    active_total = len(active_users)
    excluded_active = len([u for u in active_users if u.user_id in exclude_ids])
    return (
        "🎁 Сбор на подарок\n\n"
        f"Именинник: {name} ({name_gen})\n"
        f"Дата: {date_label} ({date_short})\n\n"
        f"Формулировка: {_fund_person_human(person_mode)}\n\n"
        "Выберите, кому НЕ отправлять уведомление из общего списка.\n"
        f"Исключено: {excluded_active} из {active_total} активных пользователей."
    )


async def show_main_menu(update: Update, context: ContextTypes.DEFAULT_TYPE, note: Optional[str] = None) -> None:
    with SessionLocal() as session:
        user = register_user(update, session)
        extra_buttons: list[tuple[str, str]] = []
        try:
            wk_id = week_id_from_date(upcoming_sunday())
            assigned_pos = None
            rot = session.query(Rotation).filter(
                Rotation.week_id == wk_id,
                Rotation.user_id == user.user_id
            ).first()
            if rot and rot.position in POSITIONS:
                assigned_pos = rot.position
            if not rot:
                partner_rot = session.query(RotationPartner).filter(
                    RotationPartner.week_id == wk_id,
                    RotationPartner.user_id == user.user_id
                ).first()
                if partner_rot:
                    assigned_pos = partner_rot.position
            if assigned_pos and assigned_pos in POSITIONS:
                extra = load_extra_training()
                item = (extra.get("positions") or {}).get(assigned_pos, {})
                if isinstance(item, dict):
                    enabled = bool(item.get("enabled", False))
                    has_content = bool(str(item.get("text") or "").strip() or item.get("images"))
                    if enabled and has_content:
                        idx = POSITIONS.index(assigned_pos)
                        label = f"🎓 Доп. обучение: {assigned_pos}"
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


async def handle_contact_admin_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    with SessionLocal() as session:
        admin_ids = get_admin_ids_all()
        if not admin_ids:
            await _ui_update(update, context, "Админы не настроены.", reply_markup=_build_main_menu_kb(False))
            return
        await _ui_update(
            update,
            context,
            "Кому отправить сообщение? Выберите администратора:",
            reply_markup=_build_contact_admin_kb(session)
        )


async def handle_clear_chat(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    uid = update.effective_user.id
    # Recreate the main menu like /start and keep only that message
    await cmd_start(update, context)
    keep_id = context.user_data.get("ui_prev")
    with SessionLocal() as session:
        rows = session.query(UserMessage).filter(UserMessage.user_id == uid).all()
        for r in rows:
            if keep_id and r.msg_id == keep_id:
                continue
            try:
                await context.bot.delete_message(chat_id=uid, message_id=r.msg_id)
            except Exception:
                pass
            session.delete(r)
        session.commit()

async def show_broadcast_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    await _ui_update(update, context, "Раздел рассылок:", reply_markup=_build_broadcast_menu_kb())


async def handle_broadcast_bday_fund(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not is_admin(update.effective_user.id):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    context.user_data.pop("bday_fund_state", None)
    people = load_birthdays()
    if not people:
        await _ui_update(
            update,
            context,
            "Список дней рождения пуст.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:broadcasts")]])
        )
        return
    await _ui_update(
        update,
        context,
        "🎁 Сбор на подарок\n\nВыберите именинника:",
        reply_markup=_build_bday_fund_birthdays_kb(people, date.today(), page=0)
    )


async def on_menu_callback(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await _safe_query_answer(query, )
    data = query.data or ""
    if data == "menu:home":
        context.user_data.pop("contact_admin", None)
        await show_main_menu(update, context)
        return
    if data == "menu:admin":
        await show_admin_menu(update, context)
        return
    if data == "menu:contact_admin":
        await handle_contact_admin_menu(update, context)
        return
    if data == "menu:clear_chat":
        await handle_clear_chat(update, context)
        return
    if data.startswith("menu:contact_pick:"):
        try:
            admin_id = int(data.split(":")[2])
        except Exception:
            await _safe_query_answer(query, "Неверный ID", show_alert=False)
            return
        with SessionLocal() as session:
            u = session.get(User, admin_id)
            name = (u.full_name or u.username or str(admin_id)) if u else str(admin_id)
        context.user_data["contact_admin"] = {"admin_id": admin_id, "admin_name": name}
        await _ui_update(
            update,
            context,
            f"Напишите сообщение для администратора {name}.\n\nЧтобы отменить, отправьте «отмена».",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
        )
        return
    if data == "menu:instr":
        await handle_instruction(update, context)
        return
    if data == "menu:settings":
        await handle_settings(update, context)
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
    if data == "menu:broadcast_bday_fund":
        await handle_broadcast_bday_fund(update, context)
        return
    if data == "menu:weekly_broadcasts":
        await handle_weekly_broadcasts_menu(update, context)
        return

async def handle_contact_admin_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.user_data.get("contact_admin") or {}
    admin_id = data.get("admin_id")
    admin_name = data.get("admin_name") or str(admin_id)
    raw = (update.message.text or "").strip()
    if not admin_id:
        context.user_data.pop("contact_admin", None)
        await show_main_menu(update, context)
        return
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("contact_admin", None)
        await show_main_menu(update, context, note="Отменено.")
        await _delete_user_message(update, context)
        return
    sender = update.effective_user
    sender_name = sender.full_name or sender.username or str(sender.id)
    sender_un = f"@{sender.username}" if sender and sender.username else ""
    text = (
        f"✉️ Сообщение администратору {admin_name}\n"
        f"От: {sender_name} {sender_un} (id: {sender.id})\n\n"
        f"{raw}"
    )
    reply_kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(text="↩️ Ответить", callback_data=f"adm:reply:{sender.id}")]
    ])
    await _send_and_track(context, admin_id, text, reply_markup=reply_kb)
    context.user_data.pop("contact_admin", None)
    await _ui_update(update, context, "Сообщение отправлено.", reply_markup=_build_main_menu_kb(is_admin(sender.id)))
    await _delete_user_message(update, context)


async def handle_admin_reply_input(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    data = context.user_data.get("admin_reply") or {}
    target_id = data.get("user_id")
    target_name = data.get("user_name") or str(target_id)
    raw = (update.message.text or "").strip()
    if not target_id:
        context.user_data.pop("admin_reply", None)
        await show_admin_menu(update, context)
        return
    if raw.lower() in {"отмена", "cancel"}:
        context.user_data.pop("admin_reply", None)
        await _ui_update(update, context, "Отменено.", reply_markup=_build_admin_menu_kb())
        await _delete_user_message(update, context)
        return
    admin = update.effective_user
    admin_name = admin.full_name or admin.username or str(admin.id)
    text = (
        f"✉️ Ответ администратора {admin_name}\n\n"
        f"{raw}"
    )
    await _send_and_track(context, target_id, text)
    context.user_data.pop("admin_reply", None)
    await _ui_update(update, context, f"Ответ отправлен пользователю {target_name}.", reply_markup=_build_admin_menu_kb())
    await _delete_user_message(update, context)

# ----------------------
# Broadcast (admin): send to all or to one
# ----------------------
import secrets

async def handle_broadcast_all(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    # Mark that the next text message should be treated as content (not this command message)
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
    # Mark that the next text message should be treated as content (not this command message)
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
    # Accept any text when awaiting broadcast-all
    if not context.user_data.get("awaiting_bcall"):
        return
    # Ignore the trigger message itself (button label) if it matches this message_id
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
    # Reset the flag so we don't capture unrelated messages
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
    # Accept any text when awaiting personal broadcast
    if not context.user_data.get("awaiting_bcone"):
        return
    # Ignore the trigger message itself (button label) if it matches this message_id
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
    # Reset the flag so we don't capture unrelated messages
    context.user_data.pop("awaiting_bcone", None)
    context.user_data.pop("bcone_skip_msg", None)
    payload_id = secrets.token_hex(4)
    context.chat_data[f"bcall:{payload_id}"] = text
    # Build recipients keyboard with pagination to avoid Telegram limits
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
        users = _visible_users_query(session).order_by(User.full_name.asc()).all()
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
    await _safe_query_answer(query, )
    data = query.data or ""
    if not is_admin(update.effective_user.id):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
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
        await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
        return

    if data.startswith("wb:edit_text:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "text"}
        await _ui_update(update, context, "Отправьте новый текст рассылки (или 'отмена').", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_name:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "name"}
        await _ui_update(update, context, "Введите новое название (или 'отмена').", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_aud:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
            return
        context.user_data["weekly_edit"] = {"id": bid, "field": "time"}
        await _ui_update(update, context, "Введите новое время в формате HH:MM (24ч) или 'отмена'.", reply_markup=_build_weekly_edit_back_kb(bid))
        return

    if data.startswith("wb:edit_day:"):
        bid = data.split(":")[2]
        item = next((b for b in items if b.get("id") == bid), None)
        if not item:
            await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
            return
        await _ui_update(update, context, "Выберите день недели:", reply_markup=_build_weekly_day_select_kb(bid, item.get("day", 0)))
        return

    if data.startswith("wb:set_day:"):
        _, _, bid, day_str = data.split(":")
        try:
            day_val = int(day_str)
        except Exception:
            await _safe_query_answer(query, "Неверный день", show_alert=True)
            return
        for item in items:
            if item.get("id") == bid:
                item["day"] = max(0, min(6, day_val))
                save_weekly_broadcasts(items)
                await _ui_update(update, context, "День обновлён.", reply_markup=_build_weekly_broadcast_detail_kb(item))
                return
        await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
        return

    if data.startswith("wb:set_aud:"):
        _, _, bid, aud = data.split(":")
        for item in items:
            if item.get("id") == bid:
                if aud not in {"all", "media", "admins"}:
                    await _safe_query_answer(query, "Неверная аудитория", show_alert=True)
                    return
                item["audience"] = aud
                save_weekly_broadcasts(items)
                await _ui_update(update, context, "Аудитория обновлена.", reply_markup=_build_weekly_broadcast_detail_kb(item))
                return
        await _safe_query_answer(query, "Рассылка не найдена", show_alert=True)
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
    await _safe_query_answer(query, )
    uid = update.effective_user.id
    if not is_admin(uid):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
            return
        links = item.get("links") or []
        if link_idx < 0 or link_idx >= len(links):
            await _safe_query_answer(query, "Ссылка не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
            return
        cfg = load_extra_training()
        positions = cfg.get("positions") if isinstance(cfg, dict) else {}
        if not isinstance(positions, dict):
            positions = {}
        links = item.get("links") or []
        if link_idx < 0 or link_idx >= len(links):
            await _safe_query_answer(query, "Ссылка не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
        rot = session.query(Rotation).filter(
            Rotation.week_id == wk_id,
            Rotation.user_id == user.user_id
        ).first()
        if rot and rot.position in POSITIONS:
            assigned_pos = rot.position
        else:
            partner_rot = session.query(RotationPartner).filter(
                RotationPartner.week_id == wk_id,
                RotationPartner.user_id == user.user_id
            ).first()
            assigned_pos = partner_rot.position if partner_rot else None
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
    """Active users eligible for assignment. Excludes admins unless allowed; excludes sound engineers from media rotation."""
    q = session.query(User).filter(User.is_active == True)
    # Exclude sound engineers from media rotation
    q = q.filter(User.role != "sound")
    # Optionally exclude admins from rotation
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


def _carry_over_locks(session, wk_id: str) -> None:
    """Copy locked positions from previous week into current week if not already set."""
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


def _rotation_hold_map(session) -> dict[str, RotationHold]:
    rows = session.query(RotationHold).all()
    result: dict[str, RotationHold] = {}
    changed = False
    for r in rows:
        if r.position not in POSITIONS:
            continue
        if not r.remaining or r.remaining <= 0:
            session.delete(r)
            changed = True
            continue
        result[r.position] = r
    if changed:
        session.commit()
    return result


def _active_hold_positions(session) -> dict[str, int]:
    holds = _rotation_hold_map(session)
    active: dict[str, int] = {}
    to_delete: list[RotationHold] = []
    for pos, hold in holds.items():
        if not hold.user_id or hold.remaining <= 0:
            to_delete.append(hold)
            continue
        u = session.get(User, hold.user_id)
        if not u or not u.is_active:
            continue
        active[pos] = hold.user_id
    if to_delete:
        for h in to_delete:
            session.delete(h)
        session.commit()
    return active


def _set_position_hold(session, pos: str, user_id: int, remaining: int, set_by: int) -> None:
    row = session.query(RotationHold).filter(RotationHold.position == pos).first()
    if not row:
        row = RotationHold(position=pos, user_id=user_id, remaining=remaining, set_by=set_by)
    else:
        row.user_id = user_id
        row.remaining = remaining
        row.set_by = set_by
    session.add(row)
    session.commit()


def _clear_position_hold(session, pos: str) -> None:
    session.query(RotationHold).filter(RotationHold.position == pos).delete()
    session.commit()


def _rotation_partner_map(session, wk_id: str) -> dict[str, RotationPartner]:
    rows = session.query(RotationPartner).filter(RotationPartner.week_id == wk_id).all()
    result: dict[str, RotationPartner] = {}
    for r in rows:
        if r.position in POSITIONS:
            result[r.position] = r
    return result


def _set_rotation_partner(session, wk_id: str, pos: str, user_id: int, set_by: int) -> None:
    row = session.query(RotationPartner).filter(
        RotationPartner.week_id == wk_id,
        RotationPartner.position == pos
    ).first()
    if not row:
        row = RotationPartner(week_id=wk_id, position=pos, user_id=user_id, set_by=set_by)
    else:
        row.user_id = user_id
        row.set_by = set_by
    session.add(row)
    session.commit()


def _clear_rotation_partner(session, wk_id: str, pos: str) -> None:
    session.query(RotationPartner).filter(
        RotationPartner.week_id == wk_id,
        RotationPartner.position == pos
    ).delete()
    session.commit()


def _clear_rotation_partner_for_user(session, wk_id: str, user_id: int, except_position: Optional[str] = None) -> None:
    rows = session.query(RotationPartner).filter(
        RotationPartner.week_id == wk_id,
        RotationPartner.user_id == user_id
    ).all()
    changed = False
    for r in rows:
        if except_position and r.position == except_position:
            continue
        session.delete(r)
        changed = True
    if changed:
        session.commit()


def _decrement_holds_after_service(session, service_date: date) -> None:
    wk_id = week_id_from_date(service_date)
    holds = _rotation_hold_map(session)
    if not holds:
        return
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
    changed = False
    for r in rows:
        hold = holds.get(r.position)
        if not hold:
            continue
        if not r.user_id or hold.user_id != r.user_id:
            continue
        hold.remaining = max(0, int(hold.remaining) - 1)
        if hold.remaining <= 0:
            session.delete(hold)
        else:
            session.add(hold)
        changed = True
    if changed:
        session.commit()


def register_user(update: Update, session) -> User:
    uid = update.effective_user.id
    user = session.get(User, uid)
    if user:
        # Elevate to admin if the ID is now listed in admin_list.txt
        if is_admin(uid) and user.role != "admin":
            user.role = "admin"
            session.commit()
        # Normalize legacy 'user' role to 'media'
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
    # Sunday is 6 in Python's weekday() where Monday=0
    d = d or date.today()
    return d + timedelta(days=(6 - d.weekday())) if d.weekday() <= 6 else d


def get_rest_weeks_for_user(user_id: int, session, up_to_date: date | None = None) -> int:
    up_to_date = up_to_date or date.today()
    # Count weeks since last actual service
    last_service = session.query(ServiceHistory).filter(
        ServiceHistory.user_id == user_id,
        ServiceHistory.status == "served"
    ).order_by(ServiceHistory.service_date.desc()).first()
    if not last_service:
        return 99  # never served → maximum priority
    delta = up_to_date - last_service.service_date
    return max(0, delta.days // 7)


def get_last_week_serving_team(session, target_week_id: str) -> List[int]:
    # Previous week id (ISO-aware)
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
    # Must-serve users: those who rested last week
    must_serve = [u for u in all_user_ids if u not in last_serving_team]

    remaining_slots = max(0, slots - len(must_serve))
    # From last team, pick those with >=1 week rest and highest rest weeks
    available_users = [u for u in last_serving_team if get_rest_weeks_for_user(u, session, target_date) >= 1]
    priority_users = sorted(available_users, key=lambda x: get_rest_weeks_for_user(x, session, target_date), reverse=True)

    selected = must_serve + priority_users[:remaining_slots]
    # Fallback: if still not enough (e.g., new system start)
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
    # Simple round-robin mapping by order
    return list(zip(team_ids, POSITIONS))


def _build_rotation_assignments(session, wk_id: str, target_date: date) -> List[Tuple[Optional[int], str]]:
    locked_positions = _active_hold_positions(session)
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
    """Save Rotation rows. Stats are recorded only at service end."""
    # Clear previous rotation
    session.query(Rotation).filter(Rotation.week_id == wk_id).delete()
    for order, (uid_i, pos) in enumerate(assignments, start=1):
        u = session.get(User, uid_i) if uid_i is not None else None
        # Skip admin assignment if disabled (paranoia, shouldn't happen with eligible filters)
        if u and (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
            session.add(Rotation(week_id=wk_id, user_id=None, position=pos, serving_order=order))
            continue
        session.add(Rotation(week_id=wk_id, user_id=uid_i, position=pos, serving_order=order))
        if uid_i is None:
            continue
    session.commit()


def _upsert_fairness_reasons(session, wk_id: str, service_date: date) -> None:
    """Create/replace FairnessReason per user for this week with concise reasoning.
    - role: 'served' if assigned, 'rested' otherwise
    - reason: small explanation derived from last week and rest weeks
    """
    # Clear previous reasons for this week
    session.query(FairnessReason).filter(FairnessReason.week_id == wk_id).delete()

    # Build maps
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


def _build_service_checklist_keyboard(progress_id: int, all_tasks: list[str], completed: set[int]) -> InlineKeyboardMarkup:
    keyboard: list[list[InlineKeyboardButton]] = []
    for idx, task in enumerate(all_tasks):
        mark = "✅" if idx in completed else "⬜"
        keyboard.append([
            InlineKeyboardButton(
                text=f"{mark} {task}",
                callback_data=f"chk:{progress_id}:{idx}:{1 if idx in completed else 0}"
            )
        ])
    if not keyboard:
        keyboard = [[InlineKeyboardButton(text="Нет задач", callback_data="chk:noop")]]
    keyboard.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(keyboard)


def _upsert_service_progress(
    session,
    user_id: int,
    service_date: date,
    position: str,
    tasks_conf: list[str],
) -> ServiceProgress:
    progress = session.query(ServiceProgress).filter(
        ServiceProgress.user_id == user_id,
        ServiceProgress.service_date == service_date
    ).first()
    if not progress:
        progress = ServiceProgress(
            user_id=user_id,
            service_date=service_date,
            position=position,
            completed_tasks=json.dumps([]),
            all_tasks=json.dumps(tasks_conf, ensure_ascii=False),
            is_completed=False,
        )
        session.add(progress)
        session.commit()
        return progress

    prev_tasks = json.loads(progress.all_tasks or "[]")
    prev_completed = set(json.loads(progress.completed_tasks or "[]"))
    prev_done_texts = {prev_tasks[i] for i in prev_completed if 0 <= i < len(prev_tasks)}
    new_completed_idx = [i for i, t in enumerate(tasks_conf) if t in prev_done_texts]
    progress.position = position
    progress.all_tasks = json.dumps(tasks_conf, ensure_ascii=False)
    progress.completed_tasks = json.dumps(sorted(new_completed_idx))
    progress.is_completed = (len(new_completed_idx) == len(tasks_conf) and len(tasks_conf) > 0)
    session.commit()
    return progress


async def handle_instruction(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Show full instructions.
    - For regular users: only their assigned position + common preface for current week.
    - For admins: keep compact overview of all positions (short checklist items). Also show a toggle to view краткий/полный.
    """
    uid = update.effective_user.id
    # Try to show per-user detailed instructions if not admin
    if not is_admin(uid):
        today = date.today()
        wk_id = week_id_from_date(today)
        with SessionLocal() as session:
            user = register_user(update, session)
            rot = session.query(Rotation).filter(
                Rotation.week_id == wk_id,
                Rotation.user_id == user.user_id
            ).first()
            partner_rot = None
            if not rot:
                partner_rot = session.query(RotationPartner).filter(
                    RotationPartner.week_id == wk_id,
                    RotationPartner.user_id == user.user_id
                ).first()
            if not rot and not partner_rot:
                if user.role == "sound":
                    tasks = load_sound_checklist()
                    lines = ["Инструктаж — Звук:", ""]
                    for i, task in enumerate(tasks, 1):
                        lines.append(f"{i}. {task}")
                    text = "\n".join(lines)
                    chunks = _split_text_chunks(text)
                    context.user_data["instr_chunks"] = chunks
                    context.user_data["instr_page"] = 0
                    await _ui_update(update, context, chunks[0], reply_markup=_build_instr_nav_kb(0, len(chunks), False))
                    return
                text = (
                    "На это воскресенье у тебя нет позиции. "
                    "Твое служение — в зале: поклонение, Слово, молитва, причастие. Благословений!"
                )
                await _ui_update(update, context, text, reply_markup=_build_instr_nav_kb(0, 1, False))
                return
            position = rot.position if rot else partner_rot.position
            # Load full detailed instructions (common + per-position)
            try:
                data = load_full_instructions()  # type: ignore[name-defined]
            except Exception:
                data = {}
            common_txt = data.get("common", "") if isinstance(data, dict) else ""
            pos_txt = (data.get("positions", {}) if isinstance(data, dict) else {}).get(position, "")

            if not pos_txt and not common_txt:
                # Fallback to short checklist for the position
                tasks = load_instructions().get(position, [])
                if tasks:
                    lines = [f"Инструктаж — {position}", ""]
                    for i, t in enumerate(tasks, 1):
                        lines.append(f"{i}. {t}")
                    await _ui_update(update, context, "\n".join(lines), reply_markup=_build_instr_nav_kb(0, 1, False))
                else:
                    await _ui_update(update, context, "Инструктаж для вашей позиции пока пуст.", reply_markup=_build_instr_nav_kb(0, 1, False))
                return

            # Compose detailed message: common preface + position section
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

    # Admins: keep compact overview of all positions using short checklist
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
    await _safe_query_answer(query, )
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
    # Default: return to menu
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

# ----------------------
# Duty helpers & UI
# ----------------------

def _load_duty_queue(session) -> tuple[list[int], int]:
    row = session.query(DutyOrder).first()
    if not row:
        return [], 0
    try:
        q = json.loads(row.queue or "[]")
    except Exception:
        q = []
    cur = row.cursor or 0
    # sanitize cursor
    if cur < 0:
        cur = 0
    if q:
        cur = min(cur, len(q) - 1)
    else:
        cur = 0
    return q, cur


def _advance_duty_on_absence(session, absent_uid: int) -> Optional[int]:
    """If absent_uid equals current, advance to next and return new duty user id. If absent is later in queue, swap with next.
    Returns the user_id who will duty this week (or None if no change).
    """
    q, cur = _load_duty_queue(session)
    if not q:
        return None
    if q[cur] == absent_uid:
        cur = (cur + 1) % len(q)
        _save_duty_queue(session, q, cur)
        return q[cur]
    # if absent later, swap with next current successor so absent goes next time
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
    """Return list of user IDs enabled for duty (коморка). Persist missing rows as disabled=False by default."""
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
    """Keep queue limited to enabled participants and append newly enabled to the end.
    Returns updated (queue, cursor) and persists it.
    """
    enabled = set(_ensure_duty_candidates(session))
    q, cur = _load_duty_queue(session)
    # keep order for those still enabled
    q_new = [uid for uid in q if uid in enabled]
    # append newly enabled not in queue
    for uid in sorted(enabled - set(q_new)):
        q_new.append(uid)
    if not q_new:
        cur = 0
    else:
        cur = min(cur, len(q_new) - 1)
    _save_duty_queue(session, q_new, cur)
    return q_new, cur


def _advance_duty_queue_once(session) -> tuple[list[int], Optional[int], Optional[int]]:
    """Advance duty cursor once after syncing enabled participants.
    Returns queue, previous current user id, new current user id.
    """
    q, cur = _sync_queue_with_enabled(session)
    if not q:
        return [], None, None
    old_uid = q[cur]
    if len(q) == 1:
        return q, old_uid, old_uid
    cur = (cur + 1) % len(q)
    _save_duty_queue(session, q, cur)
    return q, old_uid, q[cur]


def _build_duties_keyboard(session) -> InlineKeyboardMarkup:
    # toggle list of all users with checkmark
    rows: list[list[InlineKeyboardButton]] = []
    enabled_ids = set(_ensure_duty_candidates(session))
    users = session.query(User).filter(User.is_active == True).order_by(User.full_name.asc()).all()
    for u in users:
        name = u.full_name or u.username or str(u.user_id)
        mark = "✅" if u.user_id in enabled_ids else "⬜"
        rows.append([InlineKeyboardButton(text=f"{mark} {name}", callback_data=f"duty:toggle:{u.user_id}")])
    # Controls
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
    await _safe_query_answer(query, )
    data = query.data or ""
    if not data.startswith("duty:"):
        return
    if query.message:
        _remember_ui_message(context, query.message)
    if not is_admin(update.effective_user.id):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
            # sync queue with enabled participants
            _sync_queue_with_enabled(session)
            try:
                await query.edit_message_reply_markup(reply_markup=_build_duties_keyboard(session))
            except Exception:
                pass
            return
        if data == "duty:show":
            # Show queue with numeric buttons to change a participant's position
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
                await _safe_query_answer(query, "Очередь пуста", show_alert=False)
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
            # Build number keypad from 1..len(q)
            nums = list(range(1, len(q)+1))
            rows = []
            # 5 per row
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
                # swap positions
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
        # текущие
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
    await _safe_query_answer(query, )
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
                    # максимум 2 дня
                    await _safe_query_answer(query, "Можно выбрать не более двух дней", show_alert=False)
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
                await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
                return
            auto_day = int(data.split(":")[2])
            _set_setting(session, "auto_end_day", str(auto_day))
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard(sel_days, sel_time, True, auto_day, auto_time))
            return

        if data.startswith("set:auto_time:"):
            if user.role != "admin":
                await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
                f"Сохранено: дни={user.notification_days or DEFAULT_NOTIFICATION_DAYS}, время={user.notification_time or DEFAULT_NOTIFICATION_TIME}{auto_msg}",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return


async def handle_start_service(update: Update, context: ContextTypes.DEFAULT_TYPE):
    # Only on Sunday (as requested)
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
        # Определяем позицию пользователя на текущую неделю по ротации
        wk_id = week_id_from_date(today)
        rot = session.query(Rotation).filter(
            Rotation.week_id == wk_id,
            Rotation.user_id == user.user_id
        ).first()
        partner_rot = None
        if not rot:
            partner_rot = session.query(RotationPartner).filter(
                RotationPartner.week_id == wk_id,
                RotationPartner.user_id == user.user_id
            ).first()
        if not rot and not partner_rot:
            if user.role == "sound":
                tasks_conf = load_sound_checklist()
                progress = _upsert_service_progress(
                    session=session,
                    user_id=user.user_id,
                    service_date=today,
                    position=SOUND_POSITION,
                    tasks_conf=tasks_conf,
                )
                all_tasks = json.loads(progress.all_tasks or "[]")
                completed = set(json.loads(progress.completed_tasks or "[]"))
                await _ui_update(
                    update,
                    context,
                    "Интерактивный чек-лист для служения звука: отметьте все выполненные пункты.",
                    reply_markup=_build_service_checklist_keyboard(progress.id, all_tasks, completed)
                )
                return
            await _ui_update(
                update,
                context,
                "Сегодня у тебя нет позиции. Твое служение — в зале: поклонение, Слово, молитва, причастие. Благословений!",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:home")]])
            )
            return
        position = rot.position if rot else partner_rot.position
        instr_map = load_instructions()
        tasks_conf = instr_map.get(position, [])
        progress = _upsert_service_progress(
            session=session,
            user_id=user.user_id,
            service_date=today,
            position=position,
            tasks_conf=tasks_conf,
        )

        # Построить inline-клавиатуру с чекбоксами + «Я тут»
        all_tasks = json.loads(progress.all_tasks or "[]")
        completed = set(json.loads(progress.completed_tasks or "[]"))

        await _ui_update(
            update,
            context,
            "Интерактивный чек-лист: отметьте все выполненные пункты.",
            reply_markup=_build_service_checklist_keyboard(progress.id, all_tasks, completed)
        )


# ----------------------
# Checklist callbacks
# ----------------------
async def on_checklist_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_query_answer(query, )
    data = query.data or ""
    if not data.startswith("chk:"):
        return
    if data == "chk:noop":
        return
    if query.message and not data.startswith("chk:ack:"):
        _remember_ui_message(context, query.message)

    # Acknowledge button to stop reminders: chk:ack:{window}:{week_id}
    if data.startswith("chk:ack:"):
        parts = data.split(":")
        uid = update.effective_user.id
        if len(parts) == 3:
            # Legacy format: chk:ack:{week_id} -> stop reminders for both windows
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
                # Clean up last reminder message for this window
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
        await _safe_query_answer(query, "Ок, напоминания остановлены.", show_alert=False)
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
        # Persist state
        item.completed_tasks = json.dumps(sorted(list(completed)))
        item.is_completed = len(completed) == len(all_tasks) and len(all_tasks) > 0
        session.commit()
        # Rebuild checklist keyboard (preserve current state)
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
    await _safe_query_answer(query, )
    data = query.data or ""
    # pattern: rsvp:{week_id}:{user_id}:{yes|no|sick}
    try:
        _, wk_id, uid_str, decision = data.split(":")
        uid = int(uid_str)
    except Exception:
        return
    # Only allow self-response
    if uid != update.effective_user.id:
        return
    with SessionLocal() as session:
        rec = session.query(Rsvp).filter(Rsvp.user_id == uid, Rsvp.week_id == wk_id).first()
        if not rec:
            rec = Rsvp(user_id=uid, week_id=wk_id, status="unknown")
            session.add(rec)
            session.commit()
        # Map decision to status (support 'sick')
        if decision == "yes":
            rec.status = "yes"
        elif decision == "sick":
            rec.status = "sick"
        else:
            rec.status = "no"
        session.add(rec)
        session.commit()
        # Notify admins immediately
        u_obj = session.get(User, uid)
        name = (u_obj.full_name or u_obj.username or str(uid)) if u_obj else str(uid)
        # If NO or SICK, propose replacement and ask admin to confirm; for SICK also send care + prayer
        if rec.status in ("no", "sick"): 
            # Determine position of this user for the week
            rot = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == uid).first()
            if rot:
                # If marked as sick, log and notify with encouragement + team prayer broadcast
                if decision == "sick":
                    try:
                        service_dt = date_from_week_id(wk_id)
                        session.add(ServiceHistory(user_id=uid, service_date=service_dt, position=rot.position, status='skipped_sick'))
                        session.commit()
                    except Exception:
                        pass
                    # Sick person encouragement
                    try:
                        sick_name = name
                        text_sick = (
                            f"🩺 {sick_name}, молимся о твоём восстановлении. (Ис.53:5) 🙏\n"
                            f"Сегодня тебя заменят на позиции «{rot.position}». Если получится — присоединись к нам онлайн на эфир служения. 💒\n"
                            f"Да укрепит тебя Господь и даст мир! 💛"
                        )
                        await _send_and_track(context, uid, text_sick)
                    except Exception:
                        pass
                    # Team prayer broadcast (exclude the sick)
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
                                await _send_and_track(context, rid, pray_text)
                            except Exception:
                                pass
                    except Exception:
                        pass
                idx = POSITIONS.index(rot.position) if rot.position in POSITIONS else None
                # Build candidates excluding current team
                _, assignments = ensure_rotation(session)
                current_team = {u for u, _ in assignments if u}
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
                            f"RSVP: {name} 🤒 заболел(а). Предлагаем заменить на {_display_name(session, new_uid)} (позиция {rot.position}). Подтвердить?"
                            if decision == "sick" else
                            f"RSVP: {name} ❌ не будет. Предлагаем заменить на {_display_name(session, new_uid)} (позиция {rot.position}). Подтвердить?"
                        )
                        for admin_id in get_admin_ids_all():
                            try:
                                await _send_and_track(context, admin_id, prompt, reply_markup=confirm_kb)
                            except Exception:
                                pass
        # Inform admins of RSVP change (use full date instead of week id)
        full_date = date_from_week_id(wk_id).strftime('%Y-%m-%d')
        text_admin = (
            f"RSVP: {name} 🤒 заболел(а) и не будет на служении {full_date}." if rec.status == "sick"
            else f"RSVP: {name} ❌ не будет на служении {full_date}." if rec.status == "no"
            else f"RSVP: {name} ✅ будет на служении {full_date}."
        )
        for admin_id in get_admin_ids_all():
            try:
                await _send_and_track(context, admin_id, text_admin)
            except Exception:
                pass
        # If absent and this user is duty now, advance queue and notify the new duty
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
                            await _send_and_track(context, admin_id, text)
                        except Exception:
                            pass
            except Exception:
                pass
        # Acknowledge to user (keep original message visible — do not delete)
        ack = "Спасибо за подтверждение! До встречи в воскресенье." if rec.status == "yes" else "Спасибо! Мы передали информацию администратору."
        try:
            await query.edit_message_reply_markup(reply_markup=None)
            await _send_and_track(context, uid, ack)
        except Exception:
            pass


# ----------------------
# Admin features
# ----------------------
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
        # Исключаем звука из статистики
        if u.role == "sound":
            continue
        # Исключаем админов, если выключено назначение админов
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
    # Показать две встроенные кнопки и таблицу по умолчанию. Клавиатура обновляется по колбэку.
    with SessionLocal() as session:
        text = _stats_table_text(session)
        kb = _build_stats_keyboard("table")
        await _ui_update(update, context, text, reply_markup=kb)


async def on_stats_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обновляет статистику по нажатию на встроенные кнопки."""
    query = update.callback_query
    uid = query.from_user.id
    if not is_admin(uid):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
                await _send_and_track(context, query.message.chat_id, "Сбросить всю статистику служений? Это действие необратимо.", reply_markup=kb)
            return
        if action == "stats:reset_confirm":
            session.query(ServiceHistory).delete()
            session.commit()
            text = _stats_table_text(session)
            kb = _build_stats_keyboard("table")
            try:
                await query.edit_message_text("Статистика очищена.\n\n" + text, reply_markup=kb)
            except Exception:
                await _send_and_track(context, query.message.chat_id, "Статистика очищена.\n\n" + text, reply_markup=kb)
            return
        if action == "stats:table":
            text = _stats_table_text(session)
            kb = _build_stats_keyboard("table")
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await _send_and_track(context, query.message.chat_id, text, reply_markup=kb)
            return
        if action == "stats:positions":
            text = _stats_positions_text(session)
            kb = _build_stats_keyboard("positions")
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await _send_and_track(context, query.message.chat_id, text, reply_markup=kb)
            return
        if action == "stats:dates":
            text, kb = _stats_dates_view(session)
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await _send_and_track(context, query.message.chat_id, text, reply_markup=kb)
            return
        if action.startswith("stats:date:"):
            date_str = action.split(":", 2)[2]
            try:
                d = datetime.fromisoformat(date_str).date()
            except Exception:
                await _safe_query_answer(query, "Неверная дата", show_alert=True)
                return
            text, kb = _stats_date_detail_view(session, d)
            try:
                await query.edit_message_text(text, reply_markup=kb)
            except Exception:
                await _send_and_track(context, query.message.chat_id, text, reply_markup=kb)
            return
        if action == "stats:list":
            # Render list view based on current rotation; first three unassigned rest
            wk_id, assignments = ensure_rotation(session)
            assigned_ids = [uid for uid, _ in assignments if uid]
            # Build lines for positions
            lines = ["Список на ближайшее воскресенье:"]
            # Positions in the order they are saved
            for uid_i, pos in assignments:
                u = session.get(User, uid_i) if uid_i else None
                if u and u.role == "sound":
                    continue
                name = _display_name(session, uid_i)
                lines.append(f"• {pos} — {name}")
            # Resters: eligible active users minus assigned, take first three
            elig = eligible_active_users(session)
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
                await _send_and_track(context, query.message.chat_id, "\n".join(lines), reply_markup=kb)
            return
    await _safe_query_answer(query, )

async def cmd_force_rotate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return

    with SessionLocal() as session:
        target_date = upcoming_sunday()  # формируем на ближайшее воскресенье
        wk_id = week_id_from_date(target_date)
        assignments = _build_rotation_assignments(session, wk_id, target_date)

        # Save to DB (Rotation)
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


# ----------------------
# Admin advanced UI & helpers
# ----------------------

def _display_name(session, uid: Optional[int]) -> str:
    if uid is None:
        return "—"
    u = session.get(User, uid)
    return (u.full_name or u.username or str(uid)) if u else str(uid)


def _visible_users_query(session):
    return session.query(User).filter(or_(User.role.is_(None), User.role != "deleted"))


def get_upcoming_rotation(session) -> Tuple[str, list[Tuple[int, str]]]:
    target_date = upcoming_sunday()
    wk_id = week_id_from_date(target_date)
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
    return wk_id, [(r.user_id, r.position) for r in rows]


def ensure_rotation(session, target_date: Optional[date] = None) -> Tuple[str, list[Tuple[int, str]]]:
    target_date = target_date or upcoming_sunday()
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
        # Normalize serving order for stable UI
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
    # generate if missing
    assignments = _build_rotation_assignments(session, wk_id, target_date)
    save_rotation_with_history(session, wk_id, assignments, target_date)
    return wk_id, assignments


def _build_positions_editor(session) -> InlineKeyboardMarkup:
    wk_id, assignments = ensure_rotation(session)
    # map position -> uid
    pos_to_uid = {pos: uid for uid, pos in assignments}
    hold_map = _rotation_hold_map(session)
    partner_map = _rotation_partner_map(session, wk_id)
    buttons = []
    for idx, pos in enumerate(POSITIONS):
        uid = pos_to_uid.get(pos)
        hold = hold_map.get(pos)
        partner_uid = partner_map.get(pos).user_id if partner_map.get(pos) else None
        if hold and hold.remaining > 0:
            hold_icon = f"📌{hold.remaining}"
        else:
            hold_icon = "▫️"
        partner_text = f" | 👥 {_display_name(session, partner_uid)}" if partner_uid else ""
        label = f"{hold_icon} {pos}: {_display_name(session, uid)}{partner_text}"
        buttons.append([InlineKeyboardButton(text=label, callback_data=f"adm:pos:{idx}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:back")])
    buttons.append([InlineKeyboardButton(text="⬅️ В меню", callback_data="menu:admin")])
    return InlineKeyboardMarkup(buttons)


def _candidates_for_position(session, exclude: set[int]) -> list[int]:
    target_date = upcoming_sunday()
    # Eligible users only (apply admin exclusion rule)
    users = eligible_active_users(session)
    held_ids = {h.user_id for h in _rotation_hold_map(session).values() if h.user_id}
    uids = [u.user_id for u in users if u.user_id not in exclude and u.user_id not in held_ids]
    # Sort by rest weeks desc (those who long rested first)
    ranked = sorted(uids, key=lambda x: get_rest_weeks_for_user(x, session, target_date), reverse=True)
    return ranked


def _build_position_change_view(session, idx: int) -> tuple[str, InlineKeyboardMarkup]:
    pos = POSITIONS[idx]
    wk_id, assignments = ensure_rotation(session)
    hold_map = _rotation_hold_map(session)
    partner_map = _rotation_partner_map(session, wk_id)
    current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
    current_partner = partner_map.get(pos).user_id if partner_map.get(pos) else None
    uid_to_pos = {uid_i: p for uid_i, p in assignments if uid_i}
    busy_partner_ids = {r.user_id for r in partner_map.values() if r.user_id}
    if current_partner:
        busy_partner_ids.discard(current_partner)
    cands = _candidates_for_position(session, exclude=busy_partner_ids)[:40]
    partner_exclude = {uid_i for uid_i, _ in assignments if uid_i}
    partner_exclude.update(busy_partner_ids)
    if current_partner:
        partner_exclude.discard(current_partner)
    partner_cands = _candidates_for_position(session, exclude=partner_exclude)[:20]
    rows: list[list[InlineKeyboardButton]] = []
    hold = hold_map.get(pos)
    if hold and hold.remaining > 0:
        rows.append([InlineKeyboardButton(text=f"📌 Закреплено: {hold.remaining}", callback_data=f"adm:hold:{idx}")])
        rows.append([InlineKeyboardButton(text="❌ Снять закрепление", callback_data=f"adm:hold_clear:{idx}")])
    else:
        rows.append([InlineKeyboardButton(text="📌 Закрепить на N служений", callback_data=f"adm:hold:{idx}")])
    if current_uid:
        rows.append([InlineKeyboardButton(text=f"🤒 Пометить заболел ({_display_name(session, current_uid)})", callback_data=f"adm:sick:{idx}:{current_uid}")])
    if current_partner:
        rows.append([InlineKeyboardButton(text=f"👥 Напарник: {_display_name(session, current_partner)}", callback_data=f"adm:partner:{idx}")])
        rows.append([InlineKeyboardButton(text="❌ Убрать напарника", callback_data=f"adm:partner_clear:{idx}")])
    else:
        rows.append([InlineKeyboardButton(text="👥 Добавить напарника", callback_data=f"adm:partner:{idx}")])
    for u in cands:
        note = ""
        assigned_pos = uid_to_pos.get(u)
        if assigned_pos and assigned_pos != pos:
            note = f" • зан. {assigned_pos}"
        rows.append([InlineKeyboardButton(text=_display_name(session, u) + note, callback_data=f"adm:set:{idx}:{u}")])
    if partner_cands:
        rows.append([InlineKeyboardButton(text="--- Напарник ---", callback_data="adm:noop")])
        for u in partner_cands:
            rows.append([InlineKeyboardButton(text=f"👥 {_display_name(session, u)}", callback_data=f"adm:partner_set:{idx}:{u}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="adm:edit")])
    partner_line = f"\nНапарник: {_display_name(session, current_partner)}" if current_partner else "\nНапарник: —"
    return f"Позиция: {pos}. Выберите замену.{partner_line}", InlineKeyboardMarkup(rows)


def _build_hold_duration_kb(idx: int, current: Optional[int] = None) -> InlineKeyboardMarkup:
    nums = list(range(1, 13))  # 1..12 служений
    rows: list[list[InlineKeyboardButton]] = []
    row: list[InlineKeyboardButton] = []
    for n in nums:
        mark = "✅ " if current == n else ""
        row.append(InlineKeyboardButton(text=f"{mark}{n}", callback_data=f"adm:hold_set:{idx}:{n}"))
        if len(row) == 6:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:pos:{idx}")])
    return InlineKeyboardMarkup(rows)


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
        partner_map = _rotation_partner_map(session, wk_id)
        # RSVP map for marks
        rsvp_rows = {r.user_id: r.status for r in session.query(Rsvp).filter(Rsvp.week_id == wk_id).all()}
        for uid_i, pos in assignments:
            hold = hold_map.get(pos)
            partner_uid = partner_map.get(pos).user_id if partner_map.get(pos) else None
            hold_icon = f"📌{hold.remaining} " if (hold and hold.remaining > 0) else ""
            if uid_i:
                mark = {"yes": "✅", "no": "❌", "sick": "🤒"}.get(rsvp_rows.get(uid_i, "unknown"), "❓")
            else:
                mark = "—"
            partner_text = f" | 👥 {_display_name(session, partner_uid)}" if partner_uid else ""
            lines.append(f"• {hold_icon}{mark} {_display_name(session, uid_i)} → {pos}{partner_text}")
        # Also show non-assigned eligible users with RSVP state (exclude sound engineers from media rotation context)
        eligible = [
            u for u in session.query(User).filter(User.is_active == True).all()
            if (u.role != "admin" or ALLOW_ADMIN_ASSIGNMENTS) and (u.role != "sound")
        ]
        partner_assigned = {r.user_id for r in partner_map.values() if r.user_id}
        assigned_set = {uid for uid, _ in assignments if uid} | partner_assigned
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
            "Закрепление удерживает человека на позиции на N служений. "
            "Также можно добавить напарника на каждую позицию."
        )
        await _ui_update(update, context, text, reply_markup=_build_positions_editor(session))


# ----------------------
# Birthdays (admin)
# ----------------------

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
        f"Обращение: {entry.get('name_call') or entry.get('name') or '—'}",
        f"Дата: {_format_bday_date(entry)}",
        f"Ближайший ДР: {next_label} (через {days_label})",
        f"Исполнится: {age_label}",
        f"Пол: {gender_label}",
        f"Telegram ID: {entry.get('user_id') or '—'}",
        f"Исключения админов: {len(entry.get('exclude_admin_ids', []))}",
    ]
    gid = entry.get("id")
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(text="✏️ Имя", callback_data=f"bday:edit_name:{gid}"),
            InlineKeyboardButton(text="✏️ Обращение", callback_data=f"bday:edit_call:{gid}"),
        ],
        [
            InlineKeyboardButton(text="📅 Дата", callback_data=f"bday:edit_date:{gid}"),
            InlineKeyboardButton(text="🆔 Telegram ID", callback_data=f"bday:edit_uid:{gid}"),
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
        "name_call": name,
        "day": day,
        "month": month,
        "year": year,
        "gender": gender or "m",
        "user_id": None,
        "used_messages": [],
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
    if not entry_id or field not in {"name", "date", "call", "uid"}:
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
        if not entry.get("name_call"):
            entry["name_call"] = raw
    if field == "call":
        if not raw:
            await _ui_update(
                update,
                context,
                "Обращение не может быть пустым.",
                reply_markup=_build_bday_edit_kb(entry_id)
            )
            return
        entry["name_call"] = raw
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
    if field == "uid":
        if raw.lower() in {"нет", "пусто", "none", "null", "0", "-"}:
            entry["user_id"] = None
        elif not raw.isdigit():
            await _ui_update(
                update,
                context,
                "Введите числовой Telegram ID или 'нет'.",
                reply_markup=_build_bday_edit_kb(entry_id)
            )
            return
        else:
            entry["user_id"] = int(raw)
    save_birthdays(people)
    context.user_data.pop("bday_edit", None)
    await _send_bday_detail_message(update, context, _normalize_birthday_entry(entry))
    await _delete_user_message(update, context)


async def on_bday_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_query_answer(query, )
    uid = update.effective_user.id
    if not is_admin(uid):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
            return
        text, kb = _build_bday_detail(_normalize_birthday_entry(entry), date.today())
        await query.edit_message_text(text, reply_markup=kb)
        return

    if data.startswith("bday:fund:"):
        entry_id = data.split(":")[2]
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        with SessionLocal() as session:
            exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            person_mode = _bday_fund_state_get_person(context, entry)
            text = _build_bday_fund_exclude_text(session, entry, exclude_ids, person_mode)
            kb = _build_bday_fund_exclude_kb(session, entry_id, exclude_ids, page=0, person_mode=person_mode)
        await query.edit_message_text(text, reply_markup=kb)
        return

    if data.startswith("bday:fund_confirm:"):
        _, _, entry_id, uid_str = data.split(":")
        try:
            exclude_uid = int(uid_str)
        except Exception:
            await _safe_query_answer(query, "Неверный пользователь", show_alert=True)
            return
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        today = date.today()
        next_dt = _next_birthday_date(entry, today)
        if not next_dt:
            await _safe_query_answer(query, "Дата не найдена", show_alert=True)
            return
        days_until = (next_dt - today).days
        if days_until > 14:
            await query.edit_message_text(
                "Сейчас не тот период для рассылки (только за 14 дней до ДР).",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data=f"bday:view:{entry_id}")]])
            )
            return
        fund_key = _bday_fund_key(entry, next_dt)
        fund_text = _bday_fund_message(next_dt, entry)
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
                    msg = await _send_and_track(context, rid, fund_text)
                    if msg:
                        session.add(NotifyMsg(user_id=rid, week_id=fund_key, msg_type="bday_fund", msg_id=msg.message_id))
                        session.commit()
                        sent += 1
                except Exception:
                    pass
        await query.edit_message_text(
            f"Рассылка отправлена: {sent} участникам.",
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

    if data.startswith("bday:edit_call:"):
        entry_id = data.split(":")[2]
        context.user_data["bday_edit"] = {"id": entry_id, "field": "call"}
        context.user_data.pop("bday_add", None)
        await query.edit_message_text(
            "Введите имя в обращении (склонение), например: «Николай» / «Николаю».",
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

    if data.startswith("bday:edit_uid:"):
        entry_id = data.split(":")[2]
        context.user_data["bday_edit"] = {"id": entry_id, "field": "uid"}
        context.user_data.pop("bday_add", None)
        await query.edit_message_text(
            "Введите Telegram ID пользователя (число) или «нет», чтобы очистить.",
            reply_markup=_build_bday_edit_kb(entry_id)
        )
        return

    if data.startswith("bday:gender:"):
        _, _, entry_id, gender = data.split(":")
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Неверный ID", show_alert=True)
            return
        entry = next((p for p in people if p.get("id") == entry_id), None)
        if not entry:
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
            return
        entry = _normalize_birthday_entry(entry)
        ids = set(entry.get("exclude_admin_ids", []))
        if aid in ids:
            ids.remove(aid)
        else:
            ids.add(aid)
        entry["exclude_admin_ids"] = sorted(ids)
        # update in list
        for i, p in enumerate(people):
            if p.get("id") == entry_id:
                people[i] = entry
                break
        save_birthdays(people)
        # rebuild exclusions view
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
            await _safe_query_answer(query, "Запись не найдена", show_alert=True)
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


def _build_team_manage_rows(session, acting_uid: int, limit: int = 20) -> list[list[InlineKeyboardButton]]:
    users = _visible_users_query(session).order_by(User.created_at.desc()).limit(limit).all()
    rows: list[list[InlineKeyboardButton]] = []
    for u in users:
        mark = "✅" if u.is_active else "🚫"
        label = f"{mark} {u.full_name or u.username or u.user_id}"
        btns = [InlineKeyboardButton(text=label, callback_data=f"adm:toggle:{u.user_id}")]
        if u.role not in ("admin", "deleted"):
            role_text = "🎚 Звук" if u.role == "sound" else "🎬 Видео"
            btns.append(InlineKeyboardButton(text=role_text, callback_data=f"adm:rtype:{u.user_id}"))
        if is_superadmin(acting_uid):
            admin_mark = "⭐" if (u.user_id in get_admin_ids_all()) else "✩"
            btns.append(InlineKeyboardButton(text=f"{admin_mark} Админ", callback_data=f"adm:role:{u.user_id}"))
        btns.append(InlineKeyboardButton(text="❔", callback_data=f"adm:ask:{u.user_id}"))
        btns.append(InlineKeyboardButton(text="⚙️", callback_data=f"adm:cfg:{u.user_id}"))
        btns.append(InlineKeyboardButton(text="🗑", callback_data=f"adm:delask:{u.user_id}"))
        rows.append(btns)
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")])
    return rows or [[InlineKeyboardButton(text="—", callback_data="adm:noop")]]


def _remove_user_from_duty_queue(session, target_uid: int) -> None:
    q, cur = _load_duty_queue(session)
    if not q or target_uid not in q:
        return
    old_cur_uid = q[cur] if 0 <= cur < len(q) else None
    q_new = [uid for uid in q if uid != target_uid]
    if not q_new:
        _save_duty_queue(session, [], 0)
        return
    if old_cur_uid == target_uid:
        cur = min(cur, len(q_new) - 1)
    else:
        before_current = len([uid for uid in q[:cur] if uid == target_uid])
        cur = max(0, min(cur - before_current, len(q_new) - 1))
    _save_duty_queue(session, q_new, cur)


def _remove_user_from_birthdays(target_uid: int) -> bool:
    people = load_birthdays()
    filtered = [p for p in people if str(p.get("user_id") or "").strip() != str(target_uid)]
    if len(filtered) == len(people):
        return False
    save_birthdays(filtered)
    return True


def _soft_delete_user(session, target_uid: int, acting_uid: int) -> dict:
    user = session.get(User, target_uid)
    if not user:
        raise ValueError("user_not_found")
    if target_uid == acting_uid:
        raise ValueError("cannot_delete_self")
    if target_uid in load_superadmin_ids():
        raise ValueError("cannot_delete_superadmin")
    if (target_uid in get_admin_ids_all()) and (not is_superadmin(acting_uid)):
        raise ValueError("cannot_delete_admin")

    released_positions = sorted({r.position for r in session.query(Rotation).filter(Rotation.user_id == target_uid).all() if r.position})
    released_partner_positions = sorted({r.position for r in session.query(RotationPartner).filter(RotationPartner.user_id == target_uid).all() if r.position})

    if target_uid in load_admin_ids():
        save_admin_ids([i for i in load_admin_ids() if i != target_uid])

    session.query(Rotation).filter(Rotation.user_id == target_uid).update({Rotation.user_id: None}, synchronize_session=False)
    session.query(RotationLock).filter(RotationLock.user_id == target_uid).delete(synchronize_session=False)
    session.query(RotationHold).filter(RotationHold.user_id == target_uid).delete(synchronize_session=False)
    session.query(RotationPartner).filter(RotationPartner.user_id == target_uid).delete(synchronize_session=False)
    session.query(UnassignedDecision).filter(UnassignedDecision.user_id == target_uid).delete(synchronize_session=False)
    session.query(ServiceProgress).filter(ServiceProgress.user_id == target_uid).delete(synchronize_session=False)
    session.query(Rsvp).filter(Rsvp.user_id == target_uid).delete(synchronize_session=False)
    session.query(DutyPref).filter(DutyPref.user_id == target_uid).delete(synchronize_session=False)
    session.query(NotifyMsg).filter(NotifyMsg.user_id == target_uid).delete(synchronize_session=False)
    session.query(UserMessage).filter(UserMessage.user_id == target_uid).delete(synchronize_session=False)
    _remove_user_from_duty_queue(session, target_uid)

    user.is_active = False
    user.role = "deleted"
    user.notification_days = DEFAULT_NOTIFICATION_DAYS
    user.notification_time = DEFAULT_NOTIFICATION_TIME
    session.add(user)
    session.commit()

    removed_birthday = _remove_user_from_birthdays(target_uid)
    return {
        "name": user.full_name or user.username or str(user.user_id),
        "released_positions": released_positions,
        "released_partner_positions": released_partner_positions,
        "removed_birthday": removed_birthday,
    }


async def on_admin_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await _safe_query_answer(query, )
    data = query.data or ""
    if query.message:
        _remember_ui_message(context, query.message)
    uid = update.effective_user.id
    if not is_admin(uid):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
        return
    with SessionLocal() as session:
        # Cancel any broadcast flow
        if data == "adm:bcancel":
            # Clear awaiting flags and temporary payloads
            context.user_data.pop("awaiting_bcall", None)
            context.user_data.pop("awaiting_bcone", None)
            context.user_data.pop("bcall_skip_msg", None)
            context.user_data.pop("bcone_skip_msg", None)
            context.user_data.pop("bday_fund_state", None)
            # Remove any staged broadcast payloads for safety
            try:
                for k in list(context.chat_data.keys()):
                    if isinstance(k, str) and k.startswith("bcall:"):
                        context.chat_data.pop(k, None)
            except Exception:
                pass
            await _ui_update(update, context, "Рассылка отменена.", reply_markup=_build_broadcast_menu_kb())
            return
        if data.startswith("adm:bfund_menu"):
            parts = data.split(":")
            page = 0
            if len(parts) >= 3:
                try:
                    page = int(parts[2])
                except Exception:
                    page = 0
            people = load_birthdays()
            if not people:
                await query.edit_message_text("Список дней рождения пуст.", reply_markup=_build_broadcast_menu_kb())
                return
            await query.edit_message_text(
                "🎁 Сбор на подарок\n\nВыберите именинника:",
                reply_markup=_build_bday_fund_birthdays_kb(people, date.today(), page=page)
            )
            return
        if data.startswith("adm:bfund_pick:"):
            try:
                entry_id = data.split(":")[2]
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            people = load_birthdays()
            entry = next((p for p in people if p.get("id") == entry_id), None)
            if not entry:
                await _safe_query_answer(query, "Запись не найдена", show_alert=True)
                return
            entry = _normalize_birthday_entry(entry)
            exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            person_mode = _bday_fund_state_get_person(context, entry)
            text = _build_bday_fund_exclude_text(session, entry, exclude_ids, person_mode)
            kb = _build_bday_fund_exclude_kb(session, entry_id, exclude_ids, page=0, person_mode=person_mode)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:bfund_excl_page:"):
            try:
                _, _, entry_id, page_str = data.split(":")
                page = int(page_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            people = load_birthdays()
            entry = next((p for p in people if p.get("id") == entry_id), None)
            if not entry:
                await _safe_query_answer(query, "Запись не найдена", show_alert=True)
                return
            entry = _normalize_birthday_entry(entry)
            exclude_ids = _bday_fund_state_get(context, entry_id)
            if not exclude_ids and not (context.user_data.get("bday_fund_state") or {}).get("entry_id") == entry_id:
                exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            person_mode = _bday_fund_state_get_person(context, entry)
            text = _build_bday_fund_exclude_text(session, entry, exclude_ids, person_mode)
            kb = _build_bday_fund_exclude_kb(session, entry_id, exclude_ids, page=page, person_mode=person_mode)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:bfund_person:"):
            try:
                _, _, entry_id, person_mode, page_str = data.split(":")
                page = int(page_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            if person_mode not in {"brother", "sister"}:
                await _safe_query_answer(query, "Неверный вариант", show_alert=False)
                return
            people = load_birthdays()
            entry = next((p for p in people if p.get("id") == entry_id), None)
            if not entry:
                await _safe_query_answer(query, "Запись не найдена", show_alert=True)
                return
            entry = _normalize_birthday_entry(entry)
            exclude_ids = _bday_fund_state_get(context, entry_id)
            if not exclude_ids and not (context.user_data.get("bday_fund_state") or {}).get("entry_id") == entry_id:
                exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            _bday_fund_state_set(context, entry_id, exclude_ids, person_mode=person_mode)
            text = _build_bday_fund_exclude_text(session, entry, exclude_ids, person_mode)
            kb = _build_bday_fund_exclude_kb(session, entry_id, exclude_ids, page=page, person_mode=person_mode)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:bfund_excl:"):
            try:
                _, _, entry_id, target_uid_str, page_str = data.split(":")
                target_uid = int(target_uid_str)
                page = int(page_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            people = load_birthdays()
            entry = next((p for p in people if p.get("id") == entry_id), None)
            if not entry:
                await _safe_query_answer(query, "Запись не найдена", show_alert=True)
                return
            entry = _normalize_birthday_entry(entry)
            exclude_ids = _bday_fund_state_get(context, entry_id)
            if not exclude_ids and not (context.user_data.get("bday_fund_state") or {}).get("entry_id") == entry_id:
                exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            person_mode = _bday_fund_state_get_person(context, entry)
            if target_uid in exclude_ids:
                exclude_ids.remove(target_uid)
            else:
                exclude_ids.add(target_uid)
            _bday_fund_state_set(context, entry_id, exclude_ids, person_mode=person_mode)
            text = _build_bday_fund_exclude_text(session, entry, exclude_ids, person_mode)
            kb = _build_bday_fund_exclude_kb(session, entry_id, exclude_ids, page=page, person_mode=person_mode)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:bfund_send:"):
            try:
                entry_id = data.split(":")[2]
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            people = load_birthdays()
            entry = next((p for p in people if p.get("id") == entry_id), None)
            if not entry:
                await _safe_query_answer(query, "Запись не найдена", show_alert=True)
                return
            entry = _normalize_birthday_entry(entry)
            next_dt = _next_birthday_date(entry, date.today())
            if not next_dt:
                await _safe_query_answer(query, "Дата не найдена", show_alert=True)
                return
            exclude_ids = _bday_fund_state_get(context, entry_id)
            if not exclude_ids and not (context.user_data.get("bday_fund_state") or {}).get("entry_id") == entry_id:
                exclude_ids = _bday_fund_state_init_for_entry(context, session, entry)
            person_mode = _bday_fund_state_get_person(context, entry)
            fund_key = _bday_fund_key(entry, next_dt)
            fund_text = _bday_fund_message(next_dt, entry, person_mode=person_mode)
            recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
            recipients = [rid for rid in recipients if rid not in exclude_ids]
            sent = 0
            skipped = 0
            for rid in recipients:
                existing = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == rid,
                    NotifyMsg.week_id == fund_key,
                    NotifyMsg.msg_type == "bday_fund"
                ).first()
                if existing:
                    skipped += 1
                    continue
                try:
                    msg = await _send_and_track(context, rid, fund_text)
                    if msg:
                        session.add(NotifyMsg(user_id=rid, week_id=fund_key, msg_type="bday_fund", msg_id=msg.message_id))
                        session.commit()
                        sent += 1
                except Exception:
                    pass
            context.user_data.pop("bday_fund_state", None)
            await query.edit_message_text(
                f"Рассылка отправлена: {sent}.\nПропущено (уже отправлялось): {skipped}.",
                reply_markup=_build_broadcast_menu_kb()
            )
            return
        if data == "adm:reply_cancel":
            context.user_data.pop("admin_reply", None)
            await _ui_update(update, context, "Ответ отменён.", reply_markup=_build_admin_menu_kb())
            return
        if data.startswith("adm:reply:"):
            try:
                target_id = int(data.split(":")[2])
            except Exception:
                await _safe_query_answer(query, "Неверный ID", show_alert=False)
                return
            target_user = session.get(User, target_id)
            target_name = (target_user.full_name or target_user.username or str(target_id)) if target_user else str(target_id)
            context.user_data["admin_reply"] = {"user_id": target_id, "user_name": target_name}
            kb = InlineKeyboardMarkup([
                [InlineKeyboardButton(text="❌ Отмена", callback_data="adm:reply_cancel")]
            ])
            await _ui_update(
                update,
                context,
                f"Напишите ответ для {target_name}.\n\nЧтобы отменить, нажмите «Отмена» или отправьте «отмена».",
                reply_markup=kb
            )
            return
        if data.startswith("adm:ua_none:"):
            await _safe_query_answer(query, "Свободных позиций сейчас нет", show_alert=False)
            return
        if data.startswith("adm:ua_back:"):
            try:
                _, _, wk_id, target_uid_str = data.split(":")
                target_uid = int(target_uid_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            target_user = session.get(User, target_uid)
            if not target_user:
                await query.edit_message_text("Пользователь не найден.")
                return
            target_date = date_from_week_id(wk_id)
            rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
            free_positions = [r.position for r in rows if (r.position in POSITIONS) and (not r.user_id)]
            free_text = ", ".join(free_positions) if free_positions else "нет"
            text = (
                f"⚠️ {(target_user.full_name or target_user.username or str(target_uid))} (id: {target_uid}) "
                f"не назначен(а) на {format_date_ru(target_date)}.\n"
                f"Свободные позиции: {free_text}.\n"
                "Выберите действие."
            )
            await query.edit_message_text(text, reply_markup=_build_unassigned_decision_kb(wk_id, target_uid))
            return
        if data.startswith("adm:ua_pick:"):
            try:
                _, _, wk_id, target_uid_str = data.split(":")
                target_uid = int(target_uid_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            target_user = session.get(User, target_uid)
            if not target_user:
                await query.edit_message_text("Пользователь не найден.")
                return
            decision = _get_unassigned_decision(session, wk_id, target_uid)
            if not decision or decision.status != "pending":
                await query.edit_message_text("Запрос уже обработан.")
                return
            ensure_rotation(session, target_date=date_from_week_id(wk_id))
            kb, free_count = _build_unassigned_positions_kb(session, wk_id, target_uid)
            name = target_user.full_name or target_user.username or str(target_uid)
            if free_count <= 0:
                text = (
                    f"Свободных позиций на {format_date_ru(date_from_week_id(wk_id))} нет.\n"
                    f"Для {name} можно отправить «отдыхает» или назначить вручную в редакторе."
                )
            else:
                text = (
                    f"Выберите свободную позицию для {name} "
                    f"({format_date_ru(date_from_week_id(wk_id))})."
                )
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:ua_rest:"):
            try:
                _, _, wk_id, target_uid_str = data.split(":")
                target_uid = int(target_uid_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            target_user = session.get(User, target_uid)
            if not target_user or not target_user.is_active:
                await query.edit_message_text("Пользователь неактивен или не найден.")
                return
            decision = _get_unassigned_decision(session, wk_id, target_uid)
            if decision and decision.status in {"assigned", "rested"}:
                await query.edit_message_text("Запрос уже обработан.")
                return
            _set_unassigned_decision(
                session,
                wk_id,
                target_uid,
                "rested",
                decided_by=update.effective_user.id,
                position=None
            )
            try:
                await _send_rest_notice(context, target_user)
            except Exception:
                pass
            await query.edit_message_text(
                f"Отправлено пользователю {(target_user.full_name or target_user.username or target_uid)}: «в это воскресенье отдых».",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В админ-меню", callback_data="menu:admin")]])
            )
            return
        if data.startswith("adm:ua_set:"):
            try:
                _, _, wk_id, target_uid_str, idx_str = data.split(":")
                target_uid = int(target_uid_str)
                idx = int(idx_str)
            except Exception:
                await _safe_query_answer(query, "Неверные данные", show_alert=False)
                return
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            target_user = session.get(User, target_uid)
            if not target_user or not target_user.is_active:
                await query.edit_message_text("Пользователь неактивен или не найден.")
                return
            decision = _get_unassigned_decision(session, wk_id, target_uid)
            if decision and decision.status in {"assigned", "rested"}:
                await query.edit_message_text("Запрос уже обработан.")
                return
            pos = POSITIONS[idx]
            hold_map = _rotation_hold_map(session)
            for p, hold in hold_map.items():
                if hold.user_id == target_uid and p != pos:
                    await _safe_query_answer(query, f"Пользователь закреплен на позиции {p}", show_alert=True)
                    return
            hold_here = hold_map.get(pos)
            if hold_here and hold_here.user_id and hold_here.user_id != target_uid:
                await _safe_query_answer(query, f"Позиция закреплена за {_display_name(session, hold_here.user_id)}", show_alert=True)
                return
            ensure_rotation(session, target_date=date_from_week_id(wk_id))
            row = session.query(Rotation).filter(
                Rotation.week_id == wk_id,
                Rotation.position == pos
            ).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
                session.add(row)
                session.commit()
            if row.user_id and row.user_id != target_uid:
                await _safe_query_answer(query, "Позиция уже занята, выберите другую", show_alert=True)
                return
            other_rows = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == target_uid).all()
            for r in other_rows:
                if r.position != pos:
                    r.user_id = None
                    session.add(r)
            row.user_id = target_uid
            row.serving_order = idx + 1
            session.add(row)
            _clear_rotation_partner_for_user(session, wk_id, target_uid)
            if hold_here:
                hold_here.user_id = target_uid
                hold_here.set_by = update.effective_user.id
                session.add(hold_here)
            session.commit()
            _set_unassigned_decision(
                session,
                wk_id,
                target_uid,
                "assigned",
                decided_by=update.effective_user.id,
                position=pos
            )
            try:
                days = _parse_notification_days(target_user.notification_days)
                is_second_day_now = _is_second_notification_day(days, datetime.now(ZoneInfo(TIMEZONE)).weekday())
                await _send_assignment_notice(
                    context=context,
                    session=session,
                    u=target_user,
                    wk_id=wk_id,
                    today=datetime.now(ZoneInfo(TIMEZONE)).date(),
                    position=pos,
                    is_second_day_now=is_second_day_now
                )
            except Exception:
                pass
            await query.edit_message_text(
                f"Пользователь {(target_user.full_name or target_user.username or target_uid)} назначен на позицию «{pos}». Уведомление отправлено.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ В админ-меню", callback_data="menu:admin")]])
            )
            return
        if data == "adm:noop":
            await _safe_query_answer(query, )
            return
        if data.startswith("adm:partner:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:partner_clear:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id, _ = ensure_rotation(session)
            _clear_rotation_partner(session, wk_id, pos)
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:partner_set:"):
            _, _, idx_str, uid_str = data.split(":")
            idx = int(idx_str)
            new_uid = int(uid_str)
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            u_new = session.get(User, new_uid)
            if not u_new or not u_new.is_active:
                await _safe_query_answer(query, "Пользователь неактивен", show_alert=True)
                return
            if u_new.role == "admin" and (not ALLOW_ADMIN_ASSIGNMENTS):
                await _safe_query_answer(query, "Назначение админа отключено настройкой", show_alert=True)
                return
            wk_id, assignments = ensure_rotation(session)
            uid_to_pos = {uid_i: p for uid_i, p in assignments if uid_i}
            assigned_pos = uid_to_pos.get(new_uid)
            if assigned_pos and assigned_pos != pos:
                await _safe_query_answer(query, f"Уже назначен на позиции {assigned_pos}", show_alert=True)
                return
            if assigned_pos and assigned_pos == pos:
                await _safe_query_answer(query, "Этот пользователь уже основной на позиции", show_alert=True)
                return
            hold_map = _rotation_hold_map(session)
            for p, hold in hold_map.items():
                if hold.user_id == new_uid and p != pos:
                    await _safe_query_answer(query, f"Пользователь закреплен на позиции {p}", show_alert=True)
                    return
            partner_map = _rotation_partner_map(session, wk_id)
            for p, row in partner_map.items():
                if row.user_id == new_uid and p != pos:
                    await _safe_query_answer(query, f"Уже напарник на позиции {p}", show_alert=True)
                    return
            _clear_rotation_partner_for_user(session, wk_id, new_uid, except_position=pos)
            _set_rotation_partner(session, wk_id, pos, new_uid, update.effective_user.id)
            try:
                days = _parse_notification_days(u_new.notification_days)
                is_second_day_now = _is_second_notification_day(days, datetime.now(ZoneInfo(TIMEZONE)).weekday())
                await _send_assignment_notice(
                    context=context,
                    session=session,
                    u=u_new,
                    wk_id=wk_id,
                    today=datetime.now(ZoneInfo(TIMEZONE)).date(),
                    position=pos,
                    is_second_day_now=is_second_day_now,
                    as_partner=True
                )
            except Exception:
                pass
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        # Broadcast one: paginate recipients list
        if data.startswith("adm:bcone_page:"):
            # format: adm:bcone_page:{payload_id}:{page}
            try:
                _, _, payload_id, page_str = data.split(":")
                page = int(page_str)
            except Exception:
                await _safe_query_answer(query, )
                return
            PAGE_SIZE = 60
            try:
                users = _visible_users_query(session).order_by(User.full_name.asc()).all()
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
        # Broadcast: send to all active users
        if data.startswith("adm:bcall:"):
            # format: adm:bcall:{payload_id}
            payload_id = data.split(":")[2]
            text = context.chat_data.get(f"bcall:{payload_id}") or ""
            if not text:
                await _safe_query_answer(query, "Текст не найден", show_alert=True)
                return
            recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
            sent = 0
            for rid in recipients:
                try:
                    await _send_and_track(context, rid, text)
                    sent += 1
                except Exception:
                    pass
            await query.edit_message_text(
                f"Рассылка отправлена {sent} получателям.",
                reply_markup=_build_broadcast_menu_kb()
            )
            return
        # Broadcast: confirm to one user
        if data.startswith("adm:bcone:"):
            # format: adm:bcone:{uid}:{payload_id}
            _, _, uid_str, payload_id = data.split(":")
            target_uid = int(uid_str)
            text = context.chat_data.get(f"bcall:{payload_id}") or ""
            if not text:
                await _safe_query_answer(query, "Текст не найден", show_alert=True)
                return
            try:
                await _send_and_track(context, target_uid, text)
                await query.edit_message_text("Сообщение отправлено.", reply_markup=_build_broadcast_menu_kb())
            except Exception:
                await query.edit_message_text("Не удалось отправить.", reply_markup=_build_broadcast_menu_kb())
            return
        if data == "adm:gen":
            # regenerate upcoming rotation
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            session.query(Rotation).filter(Rotation.week_id == wk_id).delete()
            assignments = _build_rotation_assignments(session, wk_id, target_date)
            save_rotation_with_history(session, wk_id, assignments, target_date)
            await _safe_query_answer(query, "Ротация пересчитана", show_alert=False)
            await handle_admin_rotation_view(update, context)
            return
        if data == "adm:ask_all":
            # Ask all assigned for upcoming Sunday, regardless of their schedule
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            assignments = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
            partners = session.query(RotationPartner).filter(RotationPartner.week_id == wk_id).all()
            asked: set[int] = set()
            for r in assignments:
                if not r.user_id:
                    continue
                if r.user_id in asked:
                    continue
                kb = InlineKeyboardMarkup([[ 
                    InlineKeyboardButton(text="✅ Буду", callback_data=f"rsvp:{wk_id}:{r.user_id}:yes"),
                    InlineKeyboardButton(text="❌ Не буду", callback_data=f"rsvp:{wk_id}:{r.user_id}:no"),
                    InlineKeyboardButton(text="🤒 Заболел", callback_data=f"rsvp:{wk_id}:{r.user_id}:sick")
                ]])
                try:
                    await _send_and_track(context, r.user_id, "Подтверди участие в воскресенье.", reply_markup=kb)
                except Exception:
                    pass
                # ensure rsvp row exists
                row = session.query(Rsvp).filter(Rsvp.user_id == r.user_id, Rsvp.week_id == wk_id).first()
                if not row:
                    session.add(Rsvp(user_id=r.user_id, week_id=wk_id, status="unknown"))
                asked.add(r.user_id)
            for p in partners:
                if not p.user_id or p.user_id in asked:
                    continue
                kb = InlineKeyboardMarkup([[ 
                    InlineKeyboardButton(text="✅ Буду", callback_data=f"rsvp:{wk_id}:{p.user_id}:yes"),
                    InlineKeyboardButton(text="❌ Не буду", callback_data=f"rsvp:{wk_id}:{p.user_id}:no"),
                    InlineKeyboardButton(text="🤒 Заболел", callback_data=f"rsvp:{wk_id}:{p.user_id}:sick")
                ]])
                try:
                    await _send_and_track(context, p.user_id, "Подтверди участие в воскресенье.", reply_markup=kb)
                except Exception:
                    pass
                row = session.query(Rsvp).filter(Rsvp.user_id == p.user_id, Rsvp.week_id == wk_id).first()
                if not row:
                    session.add(Rsvp(user_id=p.user_id, week_id=wk_id, status="unknown"))
                asked.add(p.user_id)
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
            await query.edit_message_text("Выберите позицию для изменения:", reply_markup=_build_positions_editor(session))
            return
        if data.startswith("adm:hold:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            hold = _rotation_hold_map(session).get(pos)
            current = hold.remaining if hold and hold.remaining > 0 else None
            await query.edit_message_text(
                "На сколько служений закрепить эту позицию?",
                reply_markup=_build_hold_duration_kb(idx, current=current)
            )
            return
        if data.startswith("adm:hold_set:"):
            _, _, idx_str, n_str = data.split(":")
            idx = int(idx_str)
            remaining = int(n_str)
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            if remaining <= 0:
                await _safe_query_answer(query, "Неверное число", show_alert=False)
                return
            pos = POSITIONS[idx]
            wk_id, assignments = ensure_rotation(session)
            current_uid = next((uid_i for uid_i, p in assignments if p == pos), None)
            if not current_uid:
                await _safe_query_answer(query, "Позиция пустая — некого закреплять", show_alert=True)
                return
            u = session.get(User, current_uid)
            if not u or not u.is_active:
                await _safe_query_answer(query, "Пользователь неактивен", show_alert=True)
                return
            if u.role == "admin" and (not ALLOW_ADMIN_ASSIGNMENTS):
                await _safe_query_answer(query, "Закрепление админа отключено настройкой", show_alert=True)
                return
            hold_map = _rotation_hold_map(session)
            for p, hold in hold_map.items():
                if hold.user_id == current_uid and p != pos:
                    await _safe_query_answer(query, f"Уже закреплён на позиции {p}", show_alert=True)
                    return
            _set_position_hold(session, pos, current_uid, remaining, update.effective_user.id)
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:hold_clear:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            _clear_position_hold(session, pos)
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:pos:"):
            idx = int(data.split(":")[2])
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            text, kb = _build_position_change_view(session, idx)
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:set:"):
            _, _, idx_str, uid_str = data.split(":")
            idx = int(idx_str)
            new_uid = int(uid_str)
            if idx < 0 or idx >= len(POSITIONS):
                await _safe_query_answer(query, "Неверная позиция", show_alert=False)
                return
            pos = POSITIONS[idx]
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            for k in list(context.user_data.keys()):
                if isinstance(k, str) and k.startswith("pending_set:"):
                    context.user_data.pop(k, None)
            # Prevent assigning admins if setting disabled
            u_new = session.get(User, new_uid)
            if u_new and (u_new.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                await _safe_query_answer(query, "Назначение админа отключено настройкой", show_alert=True)
                return
            hold_map = _rotation_hold_map(session)
            for p, hold in hold_map.items():
                if hold.user_id == new_uid and p != pos:
                    await _safe_query_answer(query, f"Пользователь закреплён на позиции {p}", show_alert=True)
                    return
            row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
                session.add(row)
                session.commit()
            old_uid = row.user_id
            if old_uid == new_uid:
                await _safe_query_answer(query, "Уже назначен на эту позицию", show_alert=False)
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
                await _safe_query_answer(query, "Данные устарели, повторите действие", show_alert=True)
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
            _clear_rotation_partner_for_user(session, wk_id, new_uid)
            # Keep hold (if any) on this position
            hold_row = session.query(RotationHold).filter(
                RotationHold.position == pos
            ).first()
            if hold_row:
                hold_row.user_id = new_uid
                hold_row.set_by = update.effective_user.id
                session.add(hold_row)
            session.commit()

            if notify:
                # Notify both sides after confirmation
                date_ru = format_date_ru(target_date)
                try:
                    old_name = _display_name(session, old_uid)
                    text_new = (
                        f"🙌 Ты назначен(а) на служение в это воскресенье, {date_ru}, на позицию «{pos}».\n"
                        + (f"Ты будешь служить вместо {old_name}. " if old_uid and old_uid != new_uid else "")
                        + "Переназначено администратором, так как другой служитель не может быть на служении (по болезни или отсутствию).\n"
                        + "Пожалуйста, будь вовремя и подготовься. Благословений! ✨"
                    )
                    await _send_and_track(context, new_uid, text_new)
                except Exception:
                    pass
                if old_uid and old_uid != new_uid:
                    try:
                        new_name = _display_name(session, new_uid)
                        text_old = (
                            f"🤝 В это воскресенье, {date_ru}, на твоём месте («{pos}») будет служить {new_name}.\n"
                            + "Ты переназначен(а) администратором по причине отсутствия.\n"
                            + "Присоединись к служению в зале: поклонение, Слово, молитва, причастие. 🙏"
                        )
                        await _send_and_track(context, old_uid, text_old)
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
            # mark history
            session.add(ServiceHistory(user_id=old_uid, service_date=target_date, position=pos, status='skipped_sick'))

            # Notify the sick person with encouragement and online invite
            try:
                date_ru = format_date_ru(target_date)
                sick_name = _display_name(session, old_uid)
                text_sick = (
                    f"🩺 {sick_name}, молимся о твоём восстановлении. (Ис.53:5) 🙏\n"
                    f"Сегодня тебя заменят на позиции «{pos}». Если получится — присоединись к нам онлайн на эфир служения. 💒\n"
                    f"Да укрепит тебя Господь и даст мир! 💛"
                )
                await _send_and_track(context, old_uid, text_sick)
            except Exception:
                pass

            # Broadcast a prayer request to all (admins и пользователи), кроме заболевшего
            try:
                date_ru = format_date_ru(target_date)
                sick_name = _display_name(session, old_uid)
                pray_text = (
                    f"🙏 Друзья, прошу помолиться. Сегодня {sick_name} приболел(а) и не сможет быть с нами на служении {date_ru}.\n"
                    f"Попросим Господа о скором полном восстановлении: ‘ранами Его мы исцелились’ (Ис.53:5).\n"
                    f"Поддержим в молитве и благословим! 💒"
                )
                # Список всех активных пользователей, исключая заболевшего
                recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all() if u.user_id != old_uid]
                # Также добавим админов (на случай если кто-то не активен в списке пользователей). Исключим дубликаты и заболевшего
                recipients = list({*recipients, *get_admin_ids_all()} - {old_uid})
                for rid in recipients:
                    try:
                        await _send_and_track(context, rid, pray_text)
                    except Exception:
                        pass
            except Exception:
                pass

            # pick replacement candidates and ask admin to confirm
            wk_id, assignments = ensure_rotation(session)
            current_team = {uid for uid, _ in assignments if uid}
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
            # Ask confirmation from admin before applying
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
            hold_map = _rotation_hold_map(session)
            for p, hold in hold_map.items():
                if hold.user_id == new_uid and p != pos:
                    await _safe_query_answer(query, f"Пользователь закреплён на позиции {p}", show_alert=True)
                    return
            row = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.position == pos).first()
            if not row:
                row = Rotation(week_id=wk_id, position=pos, user_id=None, serving_order=idx + 1)
            row.user_id = new_uid
            row.serving_order = idx + 1
            session.add(row)
            _clear_rotation_partner_for_user(session, wk_id, new_uid)
            hold_row = session.query(RotationHold).filter(
                RotationHold.position == pos
            ).first()
            if hold_row:
                hold_row.user_id = new_uid
                hold_row.set_by = update.effective_user.id
                session.add(hold_row)
            session.commit()
            if notify:
                # Notify involved users (rich text)
                date_ru = format_date_ru(target_date)
                try:
                    old_name = _display_name(session, old_uid) if old_uid else "—"
                    text_new = (
                        f"🙌 Ты назначен(а) на служение в это воскресенье, {date_ru}, на позицию «{pos}».\n"
                        + (f"Ты будешь служить вместо {old_name}. " if old_uid and old_uid != new_uid else "")
                        + "Переназначено администратором, так как другой служитель не может быть на служении (по болезни или отсутствию).\n"
                        + "Пожалуйста, будь вовремя и подготовься. Благословений! ✨"
                    )
                    await _send_and_track(context, new_uid, text_new)
                except Exception:
                    pass
                if old_uid and old_uid != new_uid:
                    try:
                        new_name = _display_name(session, new_uid)
                        text_old = (
                            f"🤝 В это воскресенье, {date_ru}, на твоём месте («{pos}») будет служить {new_name}.\n"
                            + "Ты переназначен(а) администратором по причине отсутствия.\n"
                            + "Присоединись к служению в зале: поклонение, Слово, молитва, причастие. 🙏"
                        )
                        await _send_and_track(context, old_uid, text_old)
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
                await _safe_query_answer(query, "Пользователь не найден", show_alert=False)
                return
            if u.role == "deleted":
                await _safe_query_answer(query, "Пользователь удалён из активного списка", show_alert=False)
                return
            u.is_active = not bool(u.is_active)
            session.add(u)
            session.commit()
            rows = _build_team_manage_rows(session, update.effective_user.id)
            await query.edit_message_text("Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows))
            return
        if data.startswith("adm:delask:"):
            target_uid = int(data.split(":")[2])
            t = session.get(User, target_uid)
            if not t or t.role == "deleted":
                await _safe_query_answer(query, "Пользователь не найден", show_alert=True)
                return
            if target_uid == uid:
                await _safe_query_answer(query, "Нельзя удалить самого себя", show_alert=True)
                return
            if target_uid in load_superadmin_ids():
                await _safe_query_answer(query, "Нельзя удалить суперадмина", show_alert=True)
                return
            if (target_uid in get_admin_ids_all()) and (not is_superadmin(uid)):
                await _safe_query_answer(query, "Удалять админов может только суперадмин", show_alert=True)
                return
            text = (
                f"Удалить пользователя «{t.full_name or t.username or t.user_id}»?\n\n"
                "Что произойдет:\n"
                "• он исчезнет из вкладки «Участники»;\n"
                "• будет снят с текущих назначений, напарничества и дежурств;\n"
                "• день рождения тоже будет удален из списка, если был привязан.\n\n"
                "История служений в отчетах останется."
            )
            kb = InlineKeyboardMarkup([
                [
                    InlineKeyboardButton(text="✅ Удалить", callback_data=f"adm:delete:{target_uid}"),
                    InlineKeyboardButton(text="❌ Отмена", callback_data="adm:back"),
                ]
            ])
            await query.edit_message_text(text, reply_markup=kb)
            return
        if data.startswith("adm:delete:"):
            target_uid = int(data.split(":")[2])
            try:
                result = _soft_delete_user(session, target_uid, uid)
            except ValueError as exc:
                mapping = {
                    "user_not_found": "Пользователь не найден",
                    "cannot_delete_self": "Нельзя удалить самого себя",
                    "cannot_delete_superadmin": "Нельзя удалить суперадмина",
                    "cannot_delete_admin": "Удалять админов может только суперадмин",
                }
                await _safe_query_answer(query, mapping.get(str(exc), "Не удалось удалить пользователя"), show_alert=True)
                return
            details: list[str] = [f"Пользователь удален: {result['name']}."]
            if result["released_positions"]:
                details.append("Освобождены позиции: " + ", ".join(result["released_positions"]))
            if result["released_partner_positions"]:
                details.append("Освобождены напарники: " + ", ".join(result["released_partner_positions"]))
            if result["removed_birthday"]:
                details.append("Запись дня рождения удалена.")
            rows = _build_team_manage_rows(session, update.effective_user.id)
            await query.edit_message_text("\n".join(details), reply_markup=InlineKeyboardMarkup(rows))
            return
        if data.startswith("adm:role:"):
            # Only superadmin can toggle admin role
            if not is_superadmin(update.effective_user.id):
                await _safe_query_answer(query, "Недостаточно прав", show_alert=True)
                return
            target_uid = int(data.split(":")[2])
            # Update admin_list.txt by superadmin action
            current = load_admin_ids()
            target_user = session.get(User, target_uid)
            if target_uid in load_superadmin_ids():
                await _safe_query_answer(query, "Нельзя менять статус супер-админа", show_alert=True)
                return
            if target_user and target_user.role == "deleted":
                await _safe_query_answer(query, "Пользователь удалён из активного списка", show_alert=True)
                return
            if target_uid in current:
                current = [i for i in current if i != target_uid]
                save_admin_ids(current)
                await _safe_query_answer(query, f"Пользователь {target_uid} снят с роли админа.", show_alert=False)
            else:
                current.append(target_uid)
                save_admin_ids(current)
                await _safe_query_answer(query, f"Пользователь {target_uid} назначен админом.", show_alert=False)
            # Also update DB role for immediate effect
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
                await _safe_query_answer(query, "Пользователь не найден", show_alert=True)
                return
            if t.role == "deleted":
                await _safe_query_answer(query, "Пользователь удалён из активного списка", show_alert=True)
                return
            rows: list[list[InlineKeyboardButton]] = []
            if is_superadmin(acting_uid):
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="admin" else "") + "⭐ Админ"), callback_data=f"adm:setrole:{target_uid}:admin")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="media" else "") + "🎬 Видео"), callback_data=f"adm:setrole:{target_uid}:media")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="sound" else "") + "🎚 Звук"), callback_data=f"adm:setrole:{target_uid}:sound")])
            elif is_admin(acting_uid):
                if t.user_id in get_admin_ids_all() or t.user_id in load_superadmin_ids():
                    await _safe_query_answer(query, "Нельзя менять тип у админов", show_alert=True)
                    return
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="media" else "") + "🎬 Видео"), callback_data=f"adm:setrole:{target_uid}:media")])
                rows.append([InlineKeyboardButton(text=(("✅ " if t.role=="sound" else "") + "🎚 Звук"), callback_data=f"adm:setrole:{target_uid}:sound")])
            else:
                await _safe_query_answer(query, "Недостаточно прав", show_alert=True)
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
                await _safe_query_answer(query, "Пользователь не найден", show_alert=True)
                return
            if t.role == "deleted":
                await _safe_query_answer(query, "Пользователь удалён из активного списка", show_alert=True)
                return
            if new_role == "admin":
                if not is_superadmin(acting_uid):
                    await _safe_query_answer(query, "Только суперадмин может назначать админов", show_alert=True)
                    return
                if target_uid in load_superadmin_ids():
                    await _safe_query_answer(query, "Нельзя менять статус суперадмина", show_alert=True)
                    return
                ids = load_admin_ids()
                if target_uid not in ids:
                    ids.append(target_uid)
                    save_admin_ids(ids)
                t.role = "admin"
                session.add(t)
                session.commit()
                await _safe_query_answer(query, f"Назначен админ: {t.full_name or t.username or t.user_id}.", show_alert=False)
                await handle_team_manage(update, context)
                return
            # media/sound выбор
            if target_uid in load_superadmin_ids():
                await _safe_query_answer(query, "Нельзя менять тип у суперадмина", show_alert=True)
                return
            # Если цель админ – снять может только суперадмин
            if t.user_id in load_admin_ids() and not is_superadmin(acting_uid):
                await _safe_query_answer(query, "Снять админа может только суперадмин", show_alert=True)
                return
            # Суперадмин снимает из admin_list при понижении
            if t.user_id in load_admin_ids() and is_superadmin(acting_uid):
                ids = [i for i in load_admin_ids() if i != t.user_id]
                save_admin_ids(ids)
            if new_role not in ("media", "sound"):
                await _safe_query_answer(query, "Неизвестный тип", show_alert=True)
                return
            t.role = new_role
            session.add(t)
            session.commit()
            rows = _build_team_manage_rows(session, acting_uid)
            await query.edit_message_text("Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows))
            return
        if data.startswith("adm:ask:"):
            target_uid = int(data.split(":")[2])
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            sent = await _send_position_rsvp(session, context, target_uid, wk_id)
            if not sent:
                try:
                    kb = _build_rsvp_keyboard(wk_id, target_uid)
                    await _send_and_track(context, target_uid, "Подтверди участие в воскресенье.", reply_markup=kb)
                except Exception:
                    pass
            row = session.query(Rsvp).filter(Rsvp.user_id == target_uid, Rsvp.week_id == wk_id).first()
            if not row:
                session.add(Rsvp(user_id=target_uid, week_id=wk_id, status="unknown"))
                session.commit()
            await _safe_query_answer(query, "Запрос отправлен", show_alert=False)
            return
        if data == "adm:ask_all_pos":
            target_date = upcoming_sunday()
            wk_id = week_id_from_date(target_date)
            assignments = session.query(Rotation).filter(Rotation.week_id == wk_id).all()
            partners = session.query(RotationPartner).filter(RotationPartner.week_id == wk_id).all()
            sent = 0
            sent_to: set[int] = set()
            for r in assignments:
                if not r.user_id:
                    continue
                if r.user_id in sent_to:
                    continue
                ok = await _send_position_rsvp(session, context, r.user_id, wk_id)
                if ok:
                    sent += 1
                    sent_to.add(r.user_id)
            for p in partners:
                if not p.user_id or p.user_id in sent_to:
                    continue
                ok = await _send_position_rsvp(session, context, p.user_id, wk_id)
                if ok:
                    sent += 1
                    sent_to.add(p.user_id)
            await query.edit_message_text(
                f"Рассылка позиций отправлена {sent} участникам.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
            )
            return
        if data.startswith("adm:cfg:"):
            # Admin can edit another user's notification schedule
            target_uid = int(data.split(":")[2])
            u = session.get(User, target_uid)
            if not u:
                await _safe_query_answer(query, "Пользователь не найден", show_alert=True)
                return
            sel_days = [int(x) for x in (u.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
            sel_time = u.notification_time or DEFAULT_NOTIFICATION_TIME
            await query.edit_message_text(f"Настройка уведомлений для {u.full_name or u.username or u.user_id}")
            await query.edit_message_reply_markup(reply_markup=_build_settings_keyboard_for(target_uid, sel_days, sel_time))
            return
        if data.startswith("setu:"):
            # setu:{uid}:{type}:{value}
            _, uid_str, t, val = data.split(":", 3)
            target_uid = int(uid_str)
            u = session.get(User, target_uid)
            if not u:
                await _safe_query_answer(query, "Пользователь не найден", show_alert=False)
                return
            sel_days = [int(x) for x in (u.notification_days or DEFAULT_NOTIFICATION_DAYS).split(',') if x]
            sel_time = u.notification_time or DEFAULT_NOTIFICATION_TIME
            if t == "day":
                d = int(val)
                if d in sel_days:
                    sel_days = [x for x in sel_days if x != d]
                else:
                    if len(sel_days) >= 2:
                        await _safe_query_answer(query, "Можно выбрать максимум 2 дня", show_alert=True)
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
        rows = _build_team_manage_rows(session, uid)
        await _ui_update(update, context, "Участники (первые 20):", reply_markup=InlineKeyboardMarkup(rows))


def _build_rsvp_overview(session) -> tuple[str, InlineKeyboardMarkup]:
    wk_id, assignments = ensure_rotation(session)
    partner_map = _rotation_partner_map(session, wk_id)
    rsvp_rows = {r.user_id: r.status for r in session.query(Rsvp).filter(Rsvp.week_id == wk_id).all()}
    lines = [f"Подтверждения на неделю {wk_id}:"]
    rows = []
    for uid_i, pos in assignments:
        mark = {"yes": "✅", "no": "❌"}.get(rsvp_rows.get(uid_i, "unknown"), "❓")
        if not uid_i:
            mark = "—"
        partner_uid = partner_map.get(pos).user_id if partner_map.get(pos) else None
        partner_part = ""
        if partner_uid:
            pmark = {"yes": "✅", "no": "❌"}.get(rsvp_rows.get(partner_uid, "unknown"), "❓")
            partner_part = f" | 👥 {pmark} {_display_name(session, partner_uid)}"
        lines.append(f"• {mark} {_display_name(session, uid_i)} → {pos}{partner_part}")
        if uid_i:
            rows.append([
                InlineKeyboardButton(text=f"❔ Спросить ({_display_name(session, uid_i)})", callback_data=f"adm:ask:{uid_i}")
            ])
        if partner_uid:
            rows.append([
                InlineKeyboardButton(text=f"❔ Спросить напарника ({_display_name(session, partner_uid)})", callback_data=f"adm:ask:{partner_uid}")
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
    rot = session.query(Rotation).filter(Rotation.week_id == wk_id, Rotation.user_id == target_uid).first()
    as_partner = False
    position = rot.position if rot else None
    if not position:
        partner = session.query(RotationPartner).filter(
            RotationPartner.week_id == wk_id,
            RotationPartner.user_id == target_uid
        ).first()
        if partner:
            position = partner.position
            as_partner = True
    if not position:
        return False
    u = session.get(User, target_uid)
    name = (u.full_name or u.username or str(target_uid)) if u else str(target_uid)
    date_ru = format_date_ru(date_from_week_id(wk_id))
    role_text = f"ты служишь как напарник на позиции: {position}" if as_partner else f"ты служишь на позиции: {position}"
    text = (
        f"Привет, {name}! В это воскресенье, {date_ru}, {role_text}.\n"
        "Подтверди участие."
        "\n\n⏰ Пожалуйста, постарайся приехать к 9:00, чтобы успеть всё настроить."
    )
    kb = _build_rsvp_keyboard(wk_id, target_uid)
    try:
        await _send_and_track(context, target_uid, text, reply_markup=kb)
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
    await _safe_query_answer(query, )
    uid = update.effective_user.id
    if not is_admin(uid):
        await _safe_query_answer(query, "Доступ запрещён", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if task_idx < 0 or task_idx >= len(tasks):
            await _safe_query_answer(query, "Пункт не найден", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
            return
        pos = POSITIONS[idx]
        instr = load_instructions()
        tasks = instr.get(pos, [])
        if task_idx < 0 or task_idx >= len(tasks):
            await _safe_query_answer(query, "Пункт не найден", show_alert=True)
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
            await _safe_query_answer(query, "Позиция не найдена", show_alert=True)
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
    """Сводная таблица: у кого сколько служений (админы исключаются при выключенной настройке)."""
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        auto_day = int(_get_setting(session, "auto_end_day", str(AUTO_END_DAY)))
        auto_time = _get_setting(session, "auto_end_time", AUTO_END_TIME)
        users = session.query(User).filter(User.is_active == True).all()
        # Build header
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
    """Список по датам: кто где служил (админы исключаются при выключенной настройке)."""
    uid = update.effective_user.id
    if not is_admin(uid):
        await _ui_update(update, context, "Доступ запрещён", reply_markup=_build_main_menu_kb(False))
        return
    with SessionLocal() as session:
        rows = session.query(ServiceHistory).order_by(ServiceHistory.service_date.desc()).limit(600).all()
        # Группировка по дате
        by_date: Dict[date, list[ServiceHistory]] = {}
        for r in rows:
            if r.status != "served":
                continue
            # исключаем админов если выключено
            u = session.get(User, r.user_id)
            if u and (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                continue
            by_date.setdefault(r.service_date, []).append(r)
        # Формируем текст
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
        partner_rows = session.query(RotationPartner).filter(RotationPartner.week_id == wk_id).all()
        if not rows and not partner_rows:
            await _ui_update(
                update,
                context,
                "Ротация на это служение не найдена.",
                reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
            )
            return
        session.query(ServiceHistory).filter(
            ServiceHistory.service_date == service_date,
            ServiceHistory.status == "served"
        ).delete()
        added = 0
        seen_pairs: set[tuple[int, str]] = set()
        for r in rows:
            if not r.user_id:
                continue
            key = (r.user_id, r.position)
            if key in seen_pairs:
                continue
            session.add(ServiceHistory(
                user_id=r.user_id,
                service_date=service_date,
                position=r.position,
                status="served"
            ))
            added += 1
            seen_pairs.add(key)
        for p in partner_rows:
            if not p.user_id:
                continue
            key = (p.user_id, p.position)
            if key in seen_pairs:
                continue
            session.add(ServiceHistory(
                user_id=p.user_id,
                service_date=service_date,
                position=p.position,
                status="served"
            ))
            added += 1
            seen_pairs.add(key)
        session.commit()
        _decrement_holds_after_service(session, service_date)
        recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
    notify_text = f"✅ Служение завершено ({service_date.strftime('%d.%m.%y')}). Спасибо всем!"
    sent = 0
    for rid in recipients:
        try:
            await _send_and_track(context, rid, notify_text)
            sent += 1
        except Exception:
            pass
    await _ui_update(
        update,
        context,
        f"Служение завершено ({service_date.strftime('%d.%m.%y')}). Отмечено: {added}. Уведомлено: {sent}.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton(text="⬅️ Назад", callback_data="menu:admin")]])
    )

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
        partner_rows = session.query(RotationPartner).filter(RotationPartner.week_id == wk_id).all()
        if not rows and not partner_rows:
            return
        session.query(ServiceHistory).filter(
            ServiceHistory.service_date == service_date,
            ServiceHistory.status == "served"
        ).delete()
        added = 0
        seen_pairs: set[tuple[int, str]] = set()
        for r in rows:
            if not r.user_id:
                continue
            key = (r.user_id, r.position)
            if key in seen_pairs:
                continue
            session.add(ServiceHistory(
                user_id=r.user_id,
                service_date=service_date,
                position=r.position,
                status="served"
            ))
            added += 1
            seen_pairs.add(key)
        for p in partner_rows:
            if not p.user_id:
                continue
            key = (p.user_id, p.position)
            if key in seen_pairs:
                continue
            session.add(ServiceHistory(
                user_id=p.user_id,
                service_date=service_date,
                position=p.position,
                status="served"
            ))
            added += 1
            seen_pairs.add(key)
        session.commit()
        _decrement_holds_after_service(session, service_date)
        recipients = [u.user_id for u in session.query(User).filter(User.is_active == True).all()]
    notify_text = f"✅ Служение завершено автоматически ({service_date.strftime('%d.%m.%y')}). Спасибо всем!"
    for rid in recipients:
        try:
            await _send_and_track(context, rid, notify_text)
        except Exception:
            pass


async def generate_upcoming_rotation(context: CallbackContext):
    tz = ZoneInfo(TIMEZONE)
    today = datetime.now(tz).date()
    # Run only on Sunday (job is scheduled for Sunday 17:00 local time)
    if today.weekday() != 6:
        return
    with SessionLocal() as session:
        # target next Sunday's date
        target_date = upcoming_sunday(today + timedelta(days=7))
        wk_id = week_id_from_date(target_date)
        existing = session.query(Rotation).filter(Rotation.week_id == wk_id).count()
        if existing:
            # Already generated — still send preview to admins for awareness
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
                        await _send_and_track(context, aid, preview)
                    except Exception:
                        pass
            except Exception:
                pass
            return
        # Fairness-aware generation (with locks + position balance)
        assignments = _build_rotation_assignments(session, wk_id, target_date)
        save_rotation_with_history(session, wk_id, assignments, target_date)
        # Persist fairness reasoning for served/rested snapshot
        try:
            _upsert_fairness_reasons(session, wk_id, target_date)
        except Exception:
            pass
        # Send preview to admins/superadmins for verification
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
                    await _send_and_track(context, aid, preview)
                except Exception:
                    pass
        except Exception:
            pass

# ----------------------
# Notifications (basic)
# ----------------------
async def _run_monday_duty_maintenance(session, context: CallbackContext, today: date) -> None:
    if today.weekday() != 0:
        return
    today_key = today.isoformat()

    cleanup_done = _get_setting(session, DUTY_CLEANUP_SETTING, "")
    if cleanup_done != today_key:
        try:
            prev_wid = previous_week_id(today)
            prev_msgs = session.query(NotifyMsg).filter(
                NotifyMsg.week_id == prev_wid,
                NotifyMsg.msg_type.in_(["duty", "rsvp"])
            ).all()
            for pm in prev_msgs:
                try:
                    await context.bot.delete_message(chat_id=pm.user_id, message_id=pm.msg_id)
                except Exception:
                    pass
                session.delete(pm)
            session.commit()
            _set_setting(session, DUTY_CLEANUP_SETTING, today_key)
        except Exception as exc:
            logger.warning("Monday cleanup failed for %s: %s", today_key, exc)

    advance_done = _get_setting(session, DUTY_AUTO_ADVANCE_SETTING, "")
    if advance_done == today_key:
        return

    try:
        q, old_uid, new_uid = _advance_duty_queue_once(session)
        _set_setting(session, DUTY_AUTO_ADVANCE_SETTING, today_key)
        if not q or old_uid is None or new_uid is None or old_uid == new_uid:
            return
        target_date = upcoming_sunday(today)
        text = (
            f"🧹 Очередь дежурств по коморке автоматически сдвинута на {format_date_ru(target_date)}.\n"
            f"Было: {_display_name(session, old_uid)}\n"
            f"Стало: {_display_name(session, new_uid)}"
        )
        for aid in get_admin_ids_all():
            try:
                await _send_and_track(context, aid, text)
            except Exception:
                pass
    except Exception as exc:
        logger.warning("Monday duty auto-advance failed for %s: %s", today_key, exc)


async def duty_daily_reminder(context: CallbackContext):
    """Monday maintenance for duty queue and stale duty/rsvp messages."""
    tz = ZoneInfo(TIMEZONE)
    today = datetime.now(tz).date()
    with SessionLocal() as session:
        await _run_monday_duty_maintenance(session, context, today)


def _find_birthday_user_id(entry: dict, session) -> Optional[int]:
    uid = entry.get("user_id")
    if uid:
        return uid
    name = (entry.get("name") or "").strip().lower()
    name_call = (entry.get("name_call") or "").strip().lower()
    if not name and not name_call:
        return None
    users = session.query(User).filter(User.is_active == True).all()
    for u in users:
        full = (u.full_name or "").strip().lower()
        uname = (u.username or "").strip().lstrip("@").lower()
        if name and (full == name or uname == name):
            return u.user_id
        if name_call and (full == name_call or uname == name_call):
            return u.user_id
    return None


def _match_bday_user(session, entry: dict) -> Optional[User]:
    uid = entry.get("user_id")
    if uid:
        user = session.get(User, int(uid))
        if user and user.is_active:
            return user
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


def _pick_birthday_message(entry: dict, messages: list[dict]) -> tuple[str, dict]:
    used = [str(x) for x in (entry.get("used_messages") or [])]
    available = [m for m in messages if str(m.get("id")) not in used]
    if not available:
        used = []
        available = list(messages)
    msg = random.choice(available) if available else {"id": "b00", "text": "С днём рождения, {name_call}! — Медиа бот"}
    used.append(str(msg.get("id")))
    entry["used_messages"] = used
    return str(msg.get("text") or ""), entry


def _bday_fund_key(entry: dict, target_date: date) -> str:
    return f"fund:{target_date.isoformat()}:{entry.get('id')}"


def _bday_fund_message(
    target_date: date,
    entry: Optional[dict] = None,
    person_mode: Optional[str] = None
) -> str:
    date_label = format_date_ru(target_date)
    date_short = target_date.strftime("%d.%m")
    if entry:
        name_gen = _name_genitive(entry.get("name") or "", entry.get("gender"))
        intro = f"💛 Друзья, совсем скоро в нашей медиа-команде день рождения у {name_gen}."
        mode = person_mode if person_mode in {"brother", "sister"} else _default_fund_person_mode(entry)
    else:
        intro = "💛 Друзья, совсем скоро в нашей медиа-команде день рождения."
        mode = person_mode if person_mode in {"brother", "sister"} else "brother"
    honor_line = "Давайте почтим нашего брата" if mode == "brother" else "Давайте почтим нашу сестру"
    return (
        f"{intro}\n"
        f"Дата: {date_label} ({date_short}).\n\n"
        f"{honor_line} и соберем на подарок: "
        "можно принести сумму в конверт или перевести заранее.\n\n"
        "Если есть на сердце поучаствовать:\n"
        f"• Карта: {BIRTHDAY_FUND_CARD}\n"
        f"• СБП: {BIRTHDAY_FUND_SBP} ({BIRTHDAY_FUND_BANK}, {BIRTHDAY_FUND_NAME})\n\n"
        "Пожалуйста, подпишите перевод: «подарок». "
        "Спасибо за единство и любовь в команде! 🙏"
    )


async def _send_birthday_notifications(session, context: CallbackContext, today: date, time_str: str) -> None:
    people = load_birthdays()
    if not people:
        return
    admin_ids = sorted(get_admin_ids_all())
    if not admin_ids:
        return
    admin_users = {aid: session.get(User, aid) for aid in admin_ids}
    messages = load_birthday_messages()

    for entry_raw in people:
        entry = _normalize_birthday_entry(entry_raw)
        entry_id = entry.get("id") or ""
        next_dt = _next_birthday_date(entry, today)
        if not next_dt:
            continue
        days_until = (next_dt - today).days
        key = f"{next_dt.isoformat()}:{entry_id}"
        # 2 weeks / 1 week reminders (admins only)
        if time_str == "09:00" and days_until in (14, 7):
            age = _birthday_age(entry, next_dt)
            age_text = f"{age} лет" if age is not None else "возраст неизвестен"
            date_short = next_dt.strftime("%d.%m")
            text = (
                f"🎂 Напоминание: через {days_until} дн. ({date_short}) "
                f"день рождения у {entry.get('name')}. Возраст: {age_text}."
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
                    msg = await _send_and_track(context, aid, text)
                    if msg:
                        session.add(NotifyMsg(user_id=aid, week_id=key, msg_type=msg_type, msg_id=msg.message_id))
                        session.commit()
                except Exception:
                    pass
            continue

        # Day-of greeting at 06:00 (birthday person + admins)
        if time_str == "06:00" and days_until == 0:
            age = _birthday_age(entry, next_dt)
            age_line = f"\nСегодня исполняется {age}." if age is not None else ""
            date_short = next_dt.strftime("%d.%m")
            # Send greeting to birthday person (if we can match user_id)
            bday_uid = _find_birthday_user_id(entry, session)
            if bday_uid:
                msg_type_user = "bday_user"
                existing_user = session.query(NotifyMsg).filter(
                    NotifyMsg.user_id == bday_uid,
                    NotifyMsg.week_id == key,
                    NotifyMsg.msg_type == msg_type_user
                ).first()
                if not existing_user:
                    name = entry.get("name") or ""
                    name_call = entry.get("name_call") or name
                    greeting_tpl, updated_entry = _pick_birthday_message(entry, messages)
                    greeting = greeting_tpl.format(name=name, name_call=name_call)
                    try:
                        msg = await _send_and_track(context, bday_uid, greeting)
                        if msg:
                            session.add(NotifyMsg(user_id=bday_uid, week_id=key, msg_type=msg_type_user, msg_id=msg.message_id))
                            # persist used_messages back to config
                            for i, p in enumerate(people):
                                if p.get("id") == entry_id:
                                    people[i] = updated_entry
                                    break
                            save_birthdays(people)
                            session.commit()
                    except Exception:
                        pass
            # Notify admins about the birthday
            text = (
                f"🎉 Сегодня день рождения у {entry.get('name')} ({date_short}).{age_line}"
            )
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
                    msg = await _send_and_track(context, aid, text)
                    if msg:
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
                # Clean up stale reminder message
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
            ack = session.query(NotifyMsg).filter(
                NotifyMsg.user_id == p.user_id,
                NotifyMsg.week_id == wk_id,
                NotifyMsg.msg_type == ack_type
            ).first()
            if ack:
                continue
            # Replace previous reminder message to keep chat clean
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
                msg = await _send_and_track(context, p.user_id, text, reply_markup=kb)
                if msg:
                    if not rem:
                        rem = NotifyMsg(user_id=p.user_id, week_id=wk_id, msg_type=rem_type, msg_id=msg.message_id)
                    else:
                        rem.msg_id = msg.message_id
                    session.add(rem)
                    session.commit()
            except Exception:
                pass


def _parse_notification_days(raw: Optional[str]) -> list[int]:
    src = raw or DEFAULT_NOTIFICATION_DAYS
    result: list[int] = []
    for part in src.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            result.append(int(part))
        except Exception:
            continue
    return result


def _is_second_notification_day(days: list[int], weekday: int) -> bool:
    if len(days) < 2:
        return False
    second_day = sorted(days)[1]
    return weekday == second_day


def _get_unassigned_decision(session, wk_id: str, user_id: int) -> Optional[UnassignedDecision]:
    return session.query(UnassignedDecision).filter(
        UnassignedDecision.week_id == wk_id,
        UnassignedDecision.user_id == user_id
    ).order_by(UnassignedDecision.id.desc()).first()


def _set_unassigned_decision(
    session,
    wk_id: str,
    user_id: int,
    status: str,
    decided_by: Optional[int] = None,
    position: Optional[str] = None
) -> UnassignedDecision:
    row = _get_unassigned_decision(session, wk_id, user_id)
    if not row:
        row = UnassignedDecision(week_id=wk_id, user_id=user_id, status=status)
    row.status = status
    row.position = position
    row.decided_by = decided_by
    session.add(row)
    session.commit()
    return row


def _build_unassigned_decision_kb(wk_id: str, user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(text="📌 Поставить на позицию", callback_data=f"adm:ua_pick:{wk_id}:{user_id}")],
        [InlineKeyboardButton(text="😌 Отправить: отдыхает", callback_data=f"adm:ua_rest:{wk_id}:{user_id}")]
    ])


def _build_unassigned_positions_kb(session, wk_id: str, user_id: int) -> tuple[InlineKeyboardMarkup, int]:
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
    free_rows = [r for r in rows if (r.position in POSITIONS) and (not r.user_id)]
    buttons: list[list[InlineKeyboardButton]] = []
    for r in free_rows:
        idx = POSITIONS.index(r.position)
        buttons.append([
            InlineKeyboardButton(
                text=f"✅ {r.position} (свободно)",
                callback_data=f"adm:ua_set:{wk_id}:{user_id}:{idx}"
            )
        ])
    if not buttons:
        buttons.append([InlineKeyboardButton(text="Свободных позиций нет", callback_data=f"adm:ua_none:{wk_id}:{user_id}")])
    buttons.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"adm:ua_back:{wk_id}:{user_id}")])
    return InlineKeyboardMarkup(buttons), len(free_rows)


async def _send_assignment_notice(
    context: CallbackContext,
    session,
    u: User,
    wk_id: str,
    today: date,
    position: str,
    is_second_day_now: bool,
    as_partner: bool = False,
) -> None:
    if as_partner:
        base_text = (
            f"Привет, {u.full_name or u.username or u.user_id}! "
            f"В это воскресенье ты служишь как напарник на позиции: {position}."
        )
    else:
        base_text = f"Привет, {u.full_name or u.username or u.user_id}! В это воскресенье ты служишь на позиции: {position}."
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
        text_rsvp = base_text + "\nПодтверди участие в воскресенье."
        text_rsvp += "\n\n⏰ Пожалуйста, постарайся приехать к 9:00, чтобы успеть всё настроить."
        msg = await _send_and_track(context, u.user_id, text_rsvp, reply_markup=kb)
        if not msg:
            return
        try:
            prev_wid = previous_week_id(today)
            prev_rec = session.query(NotifyMsg).filter(
                NotifyMsg.user_id == u.user_id,
                NotifyMsg.week_id == prev_wid,
                NotifyMsg.msg_type == "rsvp"
            ).first()
            if prev_rec and datetime.now(ZoneInfo(TIMEZONE)).weekday() == 0:
                try:
                    await context.bot.delete_message(chat_id=u.user_id, message_id=prev_rec.msg_id)
                except Exception:
                    pass
                session.delete(prev_rec)
                session.commit()
            cur_rec = session.query(NotifyMsg).filter(
                NotifyMsg.user_id == u.user_id,
                NotifyMsg.week_id == wk_id,
                NotifyMsg.msg_type == "rsvp"
            ).first()
            if not cur_rec:
                cur_rec = NotifyMsg(user_id=u.user_id, week_id=wk_id, msg_type="rsvp", msg_id=msg.message_id)
            else:
                cur_rec.msg_id = msg.message_id
            session.add(cur_rec)
            session.commit()
        except Exception:
            pass
        return
    await _send_and_track(context, u.user_id, base_text)


async def _send_rest_notice(context: CallbackContext, u: User) -> None:
    text = (
        f"Привет, {u.full_name or u.username or u.user_id}! "
        "В это воскресенье у тебя нет позиции. Твое служение - в зале: "
        "поклонение, Слово, молитва, причастие. Благословений!"
    )
    await _send_and_track(context, u.user_id, text)


async def _ask_admins_unassigned_decision(
    context: CallbackContext,
    session,
    wk_id: str,
    target_date: date,
    u: User,
) -> None:
    rows = session.query(Rotation).filter(Rotation.week_id == wk_id).order_by(Rotation.serving_order).all()
    free_positions = [r.position for r in rows if (r.position in POSITIONS) and (not r.user_id)]
    free_text = ", ".join(free_positions) if free_positions else "нет"
    name = u.full_name or u.username or str(u.user_id)
    text = (
        f"⚠️ {name} (id: {u.user_id}) не назначен(а) на {format_date_ru(target_date)}.\n"
        f"Свободные позиции: {free_text}.\n"
        "Выберите действие перед отправкой уведомления пользователю."
    )
    kb = _build_unassigned_decision_kb(wk_id, u.user_id)
    for aid in get_admin_ids_all():
        try:
            await _send_and_track(context, aid, text, reply_markup=kb)
        except Exception:
            pass


async def notifier(context: CallbackContext):
    """Runs every minute.
    - В выбранные пользователем дни отправляет уведомление с позицией на ближайшее воскресенье.
    - Во второй из выбранных дней добавляет вопрос RSVP (Буду/Не буду) для ближайшего воскресенья.
    - Во второй день пользователя (если он текущий дежурный) отправляет отдельное сообщение о дежурстве.
    - По воскресеньям в 10:30 напоминает о незавершённых пунктах с их перечислением.
    """
    tz = ZoneInfo(TIMEZONE)
    now = datetime.now(tz)
    weekday = now.weekday()  # Monday=0
    time_str = now.strftime("%H:%M")
    today = now.date()
    with SessionLocal() as session:
        await _run_monday_duty_maintenance(session, context, today)
        auto_day = int(_get_setting(session, "auto_end_day", str(AUTO_END_DAY)))
        auto_time = _get_setting(session, "auto_end_time", AUTO_END_TIME)
        users = session.query(User).filter(User.is_active == True).all()
        target_date = upcoming_sunday(today)
        wk_id, assignments = ensure_rotation(session, target_date=target_date)
        user_to_position = {uid_i: pos for uid_i, pos in assignments if uid_i}
        partner_map = _rotation_partner_map(session, wk_id)
        partner_user_to_position = {row.user_id: row.position for row in partner_map.values() if row.user_id}
        # Плановые напоминания по расписанию пользователя
        for u in users:
            days = _parse_notification_days(u.notification_days)
            notif_time = (u.notification_time or DEFAULT_NOTIFICATION_TIME)
            if not (weekday in days and notif_time == time_str):
                continue

            position = user_to_position.get(u.user_id)
            as_partner = False
            if not position:
                position = partner_user_to_position.get(u.user_id)
                as_partner = bool(position)
            is_second_day_now = _is_second_notification_day(days, weekday)

            if position:
                # If user already has assignment, send immediately.
                try:
                    _set_unassigned_decision(session, wk_id, u.user_id, "assigned", position=position)
                except Exception:
                    pass
                try:
                    await _send_assignment_notice(
                        context=context,
                        session=session,
                        u=u,
                        wk_id=wk_id,
                        today=today,
                        position=position,
                        is_second_day_now=is_second_day_now,
                        as_partner=as_partner
                    )
                except Exception:
                    pass
            else:
                # Sound role is out of media rotation and should not generate admin prompts.
                if u.role == "sound":
                    continue
                if (u.role == "admin") and (not ALLOW_ADMIN_ASSIGNMENTS):
                    continue
                decision = _get_unassigned_decision(session, wk_id, u.user_id)
                if decision and decision.status == "pending":
                    continue
                if decision and decision.status == "rested":
                    continue
                _set_unassigned_decision(session, wk_id, u.user_id, "pending")
                try:
                    await _ask_admins_unassigned_decision(
                        context=context,
                        session=session,
                        wk_id=wk_id,
                        target_date=target_date,
                        u=u
                    )
                except Exception:
                    pass
                continue

            # Отправляем отдельное дежурное сообщение текущему дежурному во второй день его уведомлений
            if is_second_day_now:
                try:
                    q, cur = _load_duty_queue(session)
                    if q and q[cur] == u.user_id:
                        cur_wid = week_id_from_date(today)
                        existing = session.query(NotifyMsg).filter(
                            NotifyMsg.user_id == u.user_id,
                            NotifyMsg.week_id == cur_wid,
                            NotifyMsg.msg_type == "duty"
                        ).first()
                        if not existing:
                            date_ru = format_date_ru(target_date)
                            name = _display_name(session, u.user_id)
                            duty_text = (
                                f"🧹 Дежурство по коморке — {date_ru}.\n"
                                f"{name}, ваша очередь на этой неделе. Спасибо!"
                            )
                            msg2 = await _send_and_track(context, u.user_id, duty_text)
                            if msg2:
                                session.add(NotifyMsg(user_id=u.user_id, week_id=cur_wid, msg_type="duty", msg_id=msg2.message_id))
                                session.commit()
                except Exception:
                    pass
        if time_str == auto_time:
            await _auto_end_service_if_needed(context, today, auto_day)
        # Weekly broadcasts (config-driven)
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
                    msg = await _send_and_track(context, rid, text)
                    if msg:
                        session.add(NotifyMsg(user_id=rid, week_id=key, msg_type=msg_type, msg_id=msg.message_id))
                        session.commit()
                except Exception:
                    pass

        # Birthdays: reminders at 09:00 (admins), greetings at 06:00 (birthday person + admins)
        if time_str in {"06:00", "09:00"}:
            await _send_birthday_notifications(session, context, today, time_str)


async def on_application_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    err = context.error
    if isinstance(err, BadRequest):
        msg = str(err)
        if "Query is too old" in msg or "query id is invalid" in msg or "Message is not modified" in msg:
            logger.warning("Telegram BadRequest suppressed: %s", msg)
            return
    if isinstance(err, TimedOut):
        logger.warning("Telegram request timed out: %s", err)
        return
    if isinstance(err, NetworkError):
        logger.warning("Telegram network error: %s", err)
        return
    logger.error("Unhandled application error", exc_info=(type(err), err, getattr(err, "__traceback__", None)))


def build_app() -> Application:
    app = (
        ApplicationBuilder()
        .token(BOT_TOKEN)
        .connect_timeout(30)
        .read_timeout(30)
        .write_timeout(30)
        .pool_timeout(30)
        .build()
    )

    # Commands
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

    # Track all incoming messages for full chat cleanup
    app.add_handler(MessageHandler(filters.ALL, _track_incoming_message), group=-1)

    # Photos for extra training
    app.add_handler(MessageHandler(filters.PHOTO, on_photo))
    # Text messages (ReplyKeyboard) and broadcast input (через on_text)
    app.add_handler(MessageHandler(filters.TEXT & (~filters.COMMAND), on_text))

    # Callback queries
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
    # Settings callbacks
    app.add_handler(CallbackQueryHandler(on_settings_callback, pattern=r"^set:"))
    app.add_handler(CallbackQueryHandler(on_admin_callback, pattern=r"^setu:"))
    app.add_error_handler(on_application_error)

    # Jobs
    app.job_queue.run_repeating(notifier, interval=60, first=0)
    app.job_queue.run_repeating(duty_daily_reminder, interval=300, first=5)
    app.job_queue.run_repeating(checklist_reminder, interval=10, first=0)


    return app

# Text input router for edit flows and simple fallbacks
async def on_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик входящих фото (доп. обучение)."""
    if context.user_data.get("extra_images"):
        await handle_extra_training_photo(update, context)
        return


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Обработчик всех текстовых сообщений (ввод для рассылок и редактирования)."""
    # Если ждём текст для рассылки — передаём его в соответствующий обработчик
    if context.user_data.get("awaiting_bcall"):
        await handle_broadcast_input(update, context)
        return
    if context.user_data.get("awaiting_bcone"):
        await handle_broadcast_input_one(update, context)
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
    if context.user_data.get("admin_reply"):
        await handle_admin_reply_input(update, context)
        return
    if context.user_data.get("contact_admin"):
        await handle_contact_admin_input(update, context)
        return
    # Фоллбек: показать меню и подсказку
    await show_main_menu(update, context, note="Пожалуйста, используйте меню ниже.")



if __name__ == "__main__":
    if not BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN is not set in environment")
    application = build_app()
    print("Bot started and polling")
    application.run_polling(allowed_updates=Update.ALL_TYPES)

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#

#
#
