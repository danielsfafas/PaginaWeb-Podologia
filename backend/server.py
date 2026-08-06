from dotenv import load_dotenv
load_dotenv()

from fastapi import FastAPI, APIRouter, HTTPException, Request, Response, UploadFile, File, Depends, Query
from fastapi.responses import JSONResponse, FileResponse, HTMLResponse
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
from bson import ObjectId
import os
import re
import logging
import uuid
import json
import asyncio
import shutil
import bcrypt
import jwt
import requests
from contextlib import asynccontextmanager
from datetime import date, datetime, timezone, timedelta
from pathlib import Path
from typing import Dict, List, Optional
from pydantic import BaseModel, Field, EmailStr, field_validator, model_validator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from google.oauth2 import service_account
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

# Configure logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# MongoDB connection
mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ.get('DB_NAME', 'podoclinic_db')]

# JWT Configuration
JWT_SECRET = os.environ.get('JWT_SECRET', 'default-secret-key')
JWT_ALGORITHM = "HS256"

# Puente WhatsApp (Baileys): mismo token que WA_BRIDGE_STATUS_TOKEN en node-bridge/.env
WA_BRIDGE_URL = os.environ.get("WA_BRIDGE_URL", "").strip().rstrip("/")
WA_BRIDGE_TOKEN = os.environ.get("WA_BRIDGE_TOKEN", "").strip()
WA_BRIDGE_TIMEOUT_SEC = float(os.environ.get("WA_BRIDGE_TIMEOUT_SEC", "8"))
WA_BRIDGE_RESET_TIMEOUT_SEC = float(os.environ.get("WA_BRIDGE_RESET_TIMEOUT_SEC", "45"))
WA_BRIDGE_SEND_TIMEOUT_SEC = float(os.environ.get("WA_BRIDGE_SEND_TIMEOUT_SEC", "30"))
DEFAULT_WA_BOOKING_WHATSAPP_ENABLED = os.environ.get("WA_BOOKING_WHATSAPP_ENABLED", "1").strip().lower() in ("1", "true", "yes", "on")
DEFAULT_WA_BOOKING_WHATSAPP_TEMPLATE = os.environ.get(
    "WA_BOOKING_WHATSAPP_TEMPLATE",
    (
        "🌸 Hola {patient_name}, tu cita en PodoclinicAM ya fue registrada 😊\n\n"
        "📅 Fecha: {date}\n"
        "🕒 Hora: {time}\n"
        "{reason_line}\n\n"
        "En breve te confirmaremos por este medio.\n"
        "Si necesitas cambiar algo, responde a este mensaje."
    ),
)
DEFAULT_WA_CONFIRMATION_WHATSAPP_ENABLED = os.environ.get("WA_CONFIRMATION_WHATSAPP_ENABLED", "1").strip().lower() in ("1", "true", "yes", "on")
DEFAULT_WA_CONFIRMATION_WHATSAPP_TEMPLATE = (
    os.environ.get(
        "WA_CONFIRMATION_WHATSAPP_TEMPLATE",
        (
            "🌸 Hola {patient_name}, tu cita en PodoclinicAM quedó confirmada ✅\n\n"
            "📅 Fecha: {date}\n"
            "🕒 Hora: {time}\n"
            "{reason_line}\n\n"
            "Te esperamos con gusto 😊\n"
            "Si necesitas cambiarla, responde a este mensaje."
        ),
    )
    .strip()
)
DEFAULT_APPOINTMENT_REMINDER_ENABLED = os.environ.get("APPOINTMENT_REMINDER_ENABLED", "1").strip().lower() in ("1", "true", "yes", "on")
DEFAULT_APPOINTMENT_REMINDER_MINUTES_BEFORE = max(1, int(os.environ.get("APPOINTMENT_REMINDER_MINUTES_BEFORE", "120")))
DEFAULT_APPOINTMENT_REMINDER_CHECK_INTERVAL_SEC = max(15, int(os.environ.get("APPOINTMENT_REMINDER_CHECK_INTERVAL_SEC", "60")))
DEFAULT_PUBLIC_BASE_URL = (os.environ.get("PUBLIC_BASE_URL", os.environ.get("FRONTEND_URL", "http://localhost")) or "http://localhost").strip().rstrip("/")


def _prefer_https_public_base(url: str) -> str:
    """Si el entorno pide HTTPS, no devolver enlaces http:// en recordatorios/WhatsApp."""
    u = (url or "").strip().rstrip("/")
    env = (os.environ.get("PUBLIC_BASE_URL") or os.environ.get("FRONTEND_URL") or "").strip()
    if env.startswith("https://") and u.startswith("http://"):
        return "https://" + u[7:]
    return u


# Saludo del menú WhatsApp (worker: GET /api/public/wa-tree-greeting-text). El worker añade el menú 1️⃣–4️⃣.
DEFAULT_WA_TREE_GREETING_TEXT = (
    "🌸 Hola, bienvenido(a) a PodoclinicAM 🌸\n\n"
    "Será un gusto ayudarte 😊"
)
DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK = 2
DEFAULT_BOOKING_TRANSFER_AMOUNT_LABEL = "$300 MXN"
DEFAULT_URGENT_APPOINTMENT_AMOUNT_LABEL = "$500 MXN"
APPOINTMENT_KINDS = frozenset({"standard", "review", "urgent"})
DEFAULT_BOOKING_TRANSFER_REMINDER_TEMPLATE = (
    "Recuerda realizar tu transferencia por {amount} para confirmar tu cita."
)
DEFAULT_BOOKING_TRANSFER_AT_LIMIT_TEMPLATE = (
    "Ahora el costo para agendar tu cita es de {amount}."
)
DEFAULT_APPOINTMENT_REMINDER_TEMPLATE = os.environ.get(
    "APPOINTMENT_REMINDER_TEMPLATE",
    (
        "🌸 Hola {patient_name}\n\n"
        "Te recordamos tu cita en PodoclinicAM:\n\n"
        "📅 Fecha: {date}\n"
        "🕒 Hora: {time}\n\n"
        "¡Nos vemos pronto! 😊"
    ),
)
DEFAULT_APPOINTMENT_DAILY_REMINDER_TEMPLATE = os.environ.get(
    "APPOINTMENT_DAILY_REMINDER_TEMPLATE",
    (
        "🌸 Hola {patient_name}, buenos días 😊\n\n"
        "Recordatorio de tu cita de hoy en PodoclinicAM:\n\n"
        "📅 Fecha: {date}\n"
        "🕒 Hora: {time}\n\n"
        "Responde *1* o *SÍ* por este chat para confirmar tu asistencia.\n\n"
        "Te esperamos 👣"
    ),
)
DEFAULT_APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE = os.environ.get(
    "APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE",
    (
        "🌸 Hola {patient_name}\n\n"
        "Tu cita de hoy en PodoclinicAM ({date} {time}) se canceló porque no recibimos "
        "confirmación de asistencia a tiempo.\n\n"
        "Si deseas otra fecha, escríbenos por aquí."
    ),
)
DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_DEADLINE_TIME = (
    os.environ.get("APPOINTMENT_DAILY_ATTENDANCE_DEADLINE_TIME", "10:00") or "10:00"
).strip()
DEFAULT_APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES = max(
    5, int(os.environ.get("APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES", "20") or "20")
)
DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_SWEEP_WINDOW_MINUTES = max(
    5, int(os.environ.get("APPOINTMENT_DAILY_ATTENDANCE_SWEEP_WINDOW_MINUTES", "20") or "20")
)
# Plantillas anteriores (sin emojis): se actualizan automáticamente si siguen guardadas tal cual.
_LEGACY_WA_CONFIRMATION_TEMPLATE = (
    "Hola {patient_name}, tu cita en PodoclinicAM quedó confirmada.\n"
    "Fecha: {date}\n"
    "Hora: {time}\n"
    "{reason_line}\n"
    "Te esperamos. Si necesitas cambiarla, responde a este mensaje."
)
_LEGACY_APPOINTMENT_REMINDER_TEMPLATE = (
    "Hola {patient_name}, te recordamos que pronto tienes cita en PodoclinicAM (anticipación).\n"
    "Fecha: {date}\n"
    "Hora: {time}"
)
_LEGACY_APPOINTMENT_REMINDER_TEMPLATE_V2 = (
    "Hola {patient_name}, te recordamos tu cita en PodoclinicAM.\n"
    "Fecha: {date}\n"
    "Hora: {time}"
)
_LEGACY_APPOINTMENT_DAILY_REMINDER_TEMPLATE = (
    "Hola {patient_name}, buenos días. Recordatorio de tu cita de hoy en PodoclinicAM.\n"
    "Fecha: {date}\n"
    "Hora: {time}\n"
    "Te esperamos."
)
_LEGACY_WA_TREE_GREETING_TEXT = "Buen día PodoclinicAM"
_LEGACY_WA_TREE_GREETING_TEXT_V2 = (
    "🌸🌸 Hola, bienvenido(a) a PodoclinicAM\n\n"
    "🌸\n\n"
    "Será un gusto ayudarte 😊"
)
# Hora local (CALENDAR_TIMEZONE) para recordatorio masivo del día; vacío = desactivado.
DEFAULT_APPOINTMENT_DAILY_REMINDER_TIME = (os.environ.get("APPOINTMENT_DAILY_REMINDER_TIME", "") or "").strip()

_reminder_task = None

RUNTIME_SETTINGS_DOC_ID = "runtime"

PODOCLINIC_INTERNAL_SYNC_TOKEN = os.environ.get("PODOCLINIC_INTERNAL_SYNC_TOKEN", "").strip()

# Recepción con IA (WhatsApp): valores por defecto editables desde el panel admin.
DEFAULT_WA_AI_BASE_URL = (
    os.environ.get("WA_AI_BASE_URL", "").strip() or "https://api.openai.com/v1"
)
DEFAULT_WA_AI_MODEL = os.environ.get("WA_AI_MODEL", "").strip() or "gpt-4o-mini"
# Placeholder que el panel envía cuando el admin NO cambió el API key (no sobreescribir).
WA_AI_API_KEY_MASK = "********"
DEFAULT_WA_AI_BUSINESS_CONTEXT = (
    "Eres la recepción virtual de una clínica de PODOLOGÍA (cuidado del pie) en México. "
    "Tu función es ayudar por WhatsApp a: agendar, consultar, reagendar o cancelar citas, "
    "informar sobre los servicios de podología, y mostrar los horarios / huecos disponibles "
    "de la clínica (módulo de horarios del admin + agenda). "
    "Habla en español, de forma cálida, breve y humana. "
    "Preguntas sobre horarios, disponibilidad, esta semana o mañana SÍ son de tu alcance: "
    "consulta la disponibilidad real con las tools y comunica el resultado. "
    "Solo declina temas ajenos a la clínica (otras especialidades médicas, diagnósticos ajenos "
    "o temas generales) y reconduce amablemente al agendado. "
    "Nunca inventes servicios, precios, horarios ni disponibilidad: obténlos siempre con las tools."
)

# Google Calendar sync (opcional)
GOOGLE_CALENDAR_ENABLED = os.environ.get("GOOGLE_CALENDAR_ENABLED", "").strip().lower() in ("1", "true", "yes", "on")
GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE = os.environ.get("GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE", "").strip()
GOOGLE_CALENDAR_ID = os.environ.get("GOOGLE_CALENDAR_ID", "").strip()
CALENDAR_TIMEZONE = os.environ.get("CALENDAR_TIMEZONE", "America/Mexico_City").strip() or "America/Mexico_City"
CALENDAR_EVENT_DURATION_MINUTES = max(5, int(os.environ.get("CALENDAR_EVENT_DURATION_MINUTES", "30")))
GOOGLE_CALENDAR_SCOPES = ("https://www.googleapis.com/auth/calendar",)


def _wa_bridge_headers() -> dict:
    return {"X-Bridge-Token": WA_BRIDGE_TOKEN}


def _default_runtime_settings() -> dict:
    return {
        "wa_booking_whatsapp_enabled": DEFAULT_WA_BOOKING_WHATSAPP_ENABLED,
        "wa_booking_whatsapp_template": DEFAULT_WA_BOOKING_WHATSAPP_TEMPLATE,
        "wa_confirmation_whatsapp_enabled": DEFAULT_WA_CONFIRMATION_WHATSAPP_ENABLED,
        "wa_confirmation_whatsapp_template": DEFAULT_WA_CONFIRMATION_WHATSAPP_TEMPLATE
        or DEFAULT_WA_BOOKING_WHATSAPP_TEMPLATE,
        "appointment_reminder_enabled": DEFAULT_APPOINTMENT_REMINDER_ENABLED,
        "appointment_reminder_minutes_before": DEFAULT_APPOINTMENT_REMINDER_MINUTES_BEFORE,
        "appointment_reminder_check_interval_sec": DEFAULT_APPOINTMENT_REMINDER_CHECK_INTERVAL_SEC,
        "public_base_url": DEFAULT_PUBLIC_BASE_URL,
        "appointment_reminder_template": DEFAULT_APPOINTMENT_REMINDER_TEMPLATE,
        "appointment_daily_reminder_template": DEFAULT_APPOINTMENT_DAILY_REMINDER_TEMPLATE,
        "appointment_daily_reminder_time": DEFAULT_APPOINTMENT_DAILY_REMINDER_TIME,
        "appointment_daily_attendance_deadline_time": DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_DEADLINE_TIME,
        "appointment_daily_auto_cancel_template": DEFAULT_APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE,
        "appointment_daily_reminder_window_minutes": DEFAULT_APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES,
        "appointment_daily_attendance_sweep_window_minutes": DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_SWEEP_WINDOW_MINUTES,
        "daily_reminder_batch_sent_on": "",
        "daily_attendance_sweep_done_on": "",
        # Ruta relativa p. ej. /api/clinic-site-images/wa_tree_greeting_xxx.jpg (vacío = sin imagen en saludo WhatsApp).
        "wa_tree_greeting_image_url": "",
        # Imagen adicional justo después del saludo (logo + menú); vacío = no se envía.
        "wa_tree_followup_image_url": "",
        # Primer párrafo del menú del árbol WhatsApp (Markdown *negritas*). Vacío = texto por defecto en API pública.
        "wa_tree_greeting_text": "",
        # Últimos 10 dígitos (México); el worker no responde mensajes entrantes de estos números.
        "wa_phone_blacklist": [],
        # Consentimiento informado (paso 8 historia clínica)
        "consent_podiatrist_name": "",
        "consent_podiatrist_license": "",
        "no_show_max_before_block": DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK,
        "booking_transfer_amount_label": DEFAULT_BOOKING_TRANSFER_AMOUNT_LABEL,
        "booking_transfer_reminder_template": DEFAULT_BOOKING_TRANSFER_REMINDER_TEMPLATE,
        "booking_transfer_at_limit_template": DEFAULT_BOOKING_TRANSFER_AT_LIMIT_TEMPLATE,
        "urgent_appointment_amount_label": DEFAULT_URGENT_APPOINTMENT_AMOUNT_LABEL,
        # --- Recepción con IA (WhatsApp) ---
        # Cuando está apagada, el bot usa el árbol determinista actual (sin cambios).
        "wa_ai_enabled": False,
        "wa_ai_base_url": DEFAULT_WA_AI_BASE_URL,
        "wa_ai_model": DEFAULT_WA_AI_MODEL,
        "wa_ai_api_key": "",
        "wa_ai_business_context": DEFAULT_WA_AI_BUSINESS_CONTEXT,
        # WhatsApp: permitir citas podológicas normales (standard) el mismo día.
        "wa_allow_same_day_standard": False,
    }


def _normalize_wa_phone_blacklist_entry(raw: str) -> str:
    """Normaliza a 10 dígitos locales (México) para comparar con JID/senderPn de WhatsApp."""
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) < 10:
        return ""
    return digits[-10:]


def _sanitize_wa_phone_blacklist(raw) -> list[dict[str, str]]:
    """Lista de {phone, name}; acepta entradas antiguas (solo string de dígitos)."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        phone = ""
        name = ""
        if isinstance(item, dict):
            phone = _normalize_wa_phone_blacklist_entry(
                str(item.get("phone") or item.get("phone_digits") or "")
            )
            name = str(item.get("name") or item.get("label") or "").strip()[:80]
        else:
            phone = _normalize_wa_phone_blacklist_entry(str(item))
        if phone and phone not in seen:
            seen.add(phone)
            out.append({"phone": phone, "name": name})
    return out[:200]


def _wa_phone_blacklist_digits(settings: dict) -> list[str]:
    """Solo dígitos para el worker WhatsApp."""
    raw = settings.get("wa_phone_blacklist") or []
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, dict):
            phone = _normalize_wa_phone_blacklist_entry(str(item.get("phone") or ""))
        else:
            phone = _normalize_wa_phone_blacklist_entry(str(item))
        if phone and phone not in seen:
            seen.add(phone)
            out.append(phone)
    return out


def _parse_daily_reminder_hh_mm(value: Optional[str]) -> Optional[tuple[int, int]]:
    """Devuelve (hora, minuto) en 24 h o None si está vacío o es inválido."""
    s = str(value or "").strip()
    if not s:
        return None
    try:
        parts = s.replace(".", ":").split(":")
        h = int(parts[0])
        m = int(parts[1]) if len(parts) > 1 else 0
    except (ValueError, IndexError):
        return None
    if 0 <= h <= 23 and 0 <= m <= 59:
        return (h, m)
    return None


def _normalize_wa_template_text(text: str) -> str:
    return " ".join(str(text or "").replace("\\n", "\n").split())


def _looks_like_legacy_plain_wa_template(text: str) -> bool:
    """Detecta plantillas antiguas con Fecha:/Hora: sin emojis 🌸 📅 🕒."""
    t = str(text or "").strip()
    if not t or "🌸" in t:
        return False
    low = t.lower()
    if "podoclinicam" not in low:
        return False
    return "fecha:" in low and "hora:" in low and "📅" not in t and "🕒" not in t


def _upgrade_legacy_wa_templates(s: dict) -> None:
    """Si en Mongo siguen las plantillas antiguas (sin emojis), aplicar las nuevas por defecto."""
    upgrades = (
        ("wa_confirmation_whatsapp_template", _LEGACY_WA_CONFIRMATION_TEMPLATE, DEFAULT_WA_CONFIRMATION_WHATSAPP_TEMPLATE),
        ("appointment_reminder_template", _LEGACY_APPOINTMENT_REMINDER_TEMPLATE, DEFAULT_APPOINTMENT_REMINDER_TEMPLATE),
        (
            "appointment_daily_reminder_template",
            _LEGACY_APPOINTMENT_DAILY_REMINDER_TEMPLATE,
            DEFAULT_APPOINTMENT_DAILY_REMINDER_TEMPLATE,
        ),
    )
    for key, legacy, new_default in upgrades:
        cur = str(s.get(key) or "").strip()
        if cur and _normalize_wa_template_text(cur) == _normalize_wa_template_text(legacy):
            s[key] = new_default
    reminder_cur = str(s.get("appointment_reminder_template") or "").strip()
    for legacy in (_LEGACY_APPOINTMENT_REMINDER_TEMPLATE_V2,):
        if reminder_cur and _normalize_wa_template_text(reminder_cur) == _normalize_wa_template_text(legacy):
            s["appointment_reminder_template"] = DEFAULT_APPOINTMENT_REMINDER_TEMPLATE
            break
    else:
        if _looks_like_legacy_plain_wa_template(reminder_cur):
            s["appointment_reminder_template"] = DEFAULT_APPOINTMENT_REMINDER_TEMPLATE
    for key, new_default in (
        ("appointment_daily_reminder_template", DEFAULT_APPOINTMENT_DAILY_REMINDER_TEMPLATE),
        ("wa_confirmation_whatsapp_template", DEFAULT_WA_CONFIRMATION_WHATSAPP_TEMPLATE),
    ):
        cur = str(s.get(key) or "").strip()
        if _looks_like_legacy_plain_wa_template(cur):
            s[key] = new_default
    greet = str(s.get("wa_tree_greeting_text") or "").strip()
    for legacy_greet in (_LEGACY_WA_TREE_GREETING_TEXT, _LEGACY_WA_TREE_GREETING_TEXT_V2):
        if greet and _normalize_wa_template_text(greet) == _normalize_wa_template_text(legacy_greet):
            s["wa_tree_greeting_text"] = DEFAULT_WA_TREE_GREETING_TEXT
            break


def _sanitize_runtime_settings(raw: dict) -> dict:
    defaults = _default_runtime_settings()
    s = {**defaults, **(raw or {})}
    _upgrade_legacy_wa_templates(s)
    s["wa_booking_whatsapp_enabled"] = bool(s.get("wa_booking_whatsapp_enabled", defaults["wa_booking_whatsapp_enabled"]))
    s["wa_confirmation_whatsapp_enabled"] = bool(
        s.get("wa_confirmation_whatsapp_enabled", defaults["wa_confirmation_whatsapp_enabled"])
    )
    s["appointment_reminder_enabled"] = bool(s.get("appointment_reminder_enabled", defaults["appointment_reminder_enabled"]))
    s["appointment_reminder_minutes_before"] = max(
        1, int(s.get("appointment_reminder_minutes_before", defaults["appointment_reminder_minutes_before"]))
    )
    s["appointment_reminder_check_interval_sec"] = max(
        15, int(s.get("appointment_reminder_check_interval_sec", defaults["appointment_reminder_check_interval_sec"]))
    )
    s["wa_booking_whatsapp_template"] = str(
        s.get("wa_booking_whatsapp_template", defaults["wa_booking_whatsapp_template"]) or ""
    ).strip()
    if not s["wa_booking_whatsapp_template"]:
        s["wa_booking_whatsapp_template"] = defaults["wa_booking_whatsapp_template"]
    conf_tpl = str(s.get("wa_confirmation_whatsapp_template") or "").strip()
    if not conf_tpl:
        legacy_tpl = str(s.get("wa_booking_whatsapp_template") or "").strip()
        conf_tpl = legacy_tpl if legacy_tpl else defaults["wa_confirmation_whatsapp_template"]
    s["wa_confirmation_whatsapp_template"] = conf_tpl.replace("\\n", "\n")
    s["appointment_reminder_template"] = str(
        s.get("appointment_reminder_template", defaults["appointment_reminder_template"]) or ""
    ).strip()
    if not s["appointment_reminder_template"]:
        s["appointment_reminder_template"] = defaults["appointment_reminder_template"]
    s["appointment_daily_reminder_template"] = str(
        s.get("appointment_daily_reminder_template", defaults["appointment_daily_reminder_template"]) or ""
    ).strip()
    if not s["appointment_daily_reminder_template"]:
        s["appointment_daily_reminder_template"] = defaults["appointment_daily_reminder_template"]
    s["public_base_url"] = str(s.get("public_base_url", defaults["public_base_url"]) or defaults["public_base_url"]).strip().rstrip("/")
    if not s["public_base_url"]:
        s["public_base_url"] = defaults["public_base_url"]
    # Dominio canónico: PUBLIC_BASE_URL (o FRONTEND_URL si la primera está vacía) en el entorno
    # gana sobre un valor antiguo en Mongo (p. ej. IP pública de la EC2), para enlaces en WhatsApp, recordatorios, etc.
    env_public_base = (os.environ.get("PUBLIC_BASE_URL") or "").strip().rstrip("/")
    if not env_public_base:
        env_public_base = (os.environ.get("FRONTEND_URL") or "").strip().rstrip("/")
    if env_public_base:
        s["public_base_url"] = _prefer_https_public_base(env_public_base)
    else:
        s["public_base_url"] = _prefer_https_public_base(s["public_base_url"])
    daily_raw = str(s.get("appointment_daily_reminder_time", defaults["appointment_daily_reminder_time"]) or "").strip()
    daily_parsed = _parse_daily_reminder_hh_mm(daily_raw)
    s["appointment_daily_reminder_time"] = (
        f"{daily_parsed[0]:02d}:{daily_parsed[1]:02d}" if daily_parsed else ""
    )
    deadline_raw = str(
        s.get(
            "appointment_daily_attendance_deadline_time",
            defaults["appointment_daily_attendance_deadline_time"],
        )
        or ""
    ).strip()
    deadline_parsed = _parse_daily_reminder_hh_mm(deadline_raw)
    s["appointment_daily_attendance_deadline_time"] = (
        f"{deadline_parsed[0]:02d}:{deadline_parsed[1]:02d}"
        if deadline_parsed
        else defaults["appointment_daily_attendance_deadline_time"]
    )
    s["appointment_daily_auto_cancel_template"] = str(
        s.get("appointment_daily_auto_cancel_template", defaults["appointment_daily_auto_cancel_template"])
        or ""
    ).strip().replace("\r\n", "\n")[:800]
    if not s["appointment_daily_auto_cancel_template"]:
        s["appointment_daily_auto_cancel_template"] = defaults["appointment_daily_auto_cancel_template"]
    s["appointment_daily_reminder_window_minutes"] = max(
        5,
        min(
            120,
            int(
                s.get(
                    "appointment_daily_reminder_window_minutes",
                    defaults["appointment_daily_reminder_window_minutes"],
                )
                or defaults["appointment_daily_reminder_window_minutes"]
            ),
        ),
    )
    s["appointment_daily_attendance_sweep_window_minutes"] = max(
        5,
        min(
            120,
            int(
                s.get(
                    "appointment_daily_attendance_sweep_window_minutes",
                    defaults["appointment_daily_attendance_sweep_window_minutes"],
                )
                or defaults["appointment_daily_attendance_sweep_window_minutes"]
            ),
        ),
    )
    s["daily_reminder_batch_sent_on"] = str(s.get("daily_reminder_batch_sent_on") or "").strip()[:10]
    s["daily_attendance_sweep_done_on"] = str(s.get("daily_attendance_sweep_done_on") or "").strip()[:10]
    s["wa_tree_greeting_image_url"] = str(s.get("wa_tree_greeting_image_url", "") or "").strip()[:512]
    s["wa_tree_followup_image_url"] = str(s.get("wa_tree_followup_image_url", "") or "").strip()[:512]
    s["wa_tree_greeting_text"] = str(s.get("wa_tree_greeting_text", "") or "").strip().replace("\r\n", "\n")[:2000]
    s["wa_phone_blacklist"] = _sanitize_wa_phone_blacklist(s.get("wa_phone_blacklist"))
    s["consent_podiatrist_name"] = str(s.get("consent_podiatrist_name", "") or "").strip()[:240]
    s["consent_podiatrist_license"] = str(s.get("consent_podiatrist_license", "") or "").strip()[:64]
    s["no_show_max_before_block"] = max(
        1, int(s.get("no_show_max_before_block", defaults["no_show_max_before_block"]))
    )
    s["booking_transfer_amount_label"] = str(
        s.get("booking_transfer_amount_label", defaults["booking_transfer_amount_label"]) or ""
    ).strip()[:80] or defaults["booking_transfer_amount_label"]
    s["urgent_appointment_amount_label"] = str(
        s.get("urgent_appointment_amount_label", defaults["urgent_appointment_amount_label"]) or ""
    ).strip()[:80] or defaults["urgent_appointment_amount_label"]
    s["booking_transfer_reminder_template"] = str(
        s.get("booking_transfer_reminder_template", defaults["booking_transfer_reminder_template"])
        or ""
    ).strip().replace("\r\n", "\n")[:500] or defaults["booking_transfer_reminder_template"]
    s["booking_transfer_at_limit_template"] = str(
        s.get("booking_transfer_at_limit_template", defaults["booking_transfer_at_limit_template"])
        or ""
    ).strip().replace("\r\n", "\n")[:500] or defaults["booking_transfer_at_limit_template"]
    # --- Recepción con IA (WhatsApp) ---
    s["wa_ai_enabled"] = bool(s.get("wa_ai_enabled", defaults["wa_ai_enabled"]))
    s["wa_ai_base_url"] = (
        str(s.get("wa_ai_base_url", defaults["wa_ai_base_url"]) or "").strip().rstrip("/")[:300]
        or defaults["wa_ai_base_url"]
    )
    s["wa_ai_model"] = (
        str(s.get("wa_ai_model", defaults["wa_ai_model"]) or "").strip()[:120]
        or defaults["wa_ai_model"]
    )
    s["wa_ai_api_key"] = str(s.get("wa_ai_api_key", "") or "").strip()
    s["wa_ai_business_context"] = (
        str(s.get("wa_ai_business_context", defaults["wa_ai_business_context"]) or "")
        .strip()
        .replace("\r\n", "\n")[:3000]
        or defaults["wa_ai_business_context"]
    )
    s["wa_allow_same_day_standard"] = bool(
        s.get("wa_allow_same_day_standard", defaults["wa_allow_same_day_standard"])
    )
    return s


def _phone_digits_10(raw: str) -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if len(digits) < 10:
        return ""
    return digits[-10:]


def _phone_is_wa_blacklisted(raw_phone: str, settings: dict) -> bool:
    digits = _phone_digits_10(raw_phone)
    if not digits:
        return False
    return digits in set(_wa_phone_blacklist_digits(settings))


async def _get_booking_phone_stats(phone_digits: str) -> dict:
    if not phone_digits:
        return {"phone_digits_10": "", "no_show_count": 0, "cancel_count": 0}
    doc = await db.booking_phone_stats.find_one(
        {"phone_digits_10": phone_digits}, {"_id": 0}
    )
    if not doc:
        return {"phone_digits_10": phone_digits, "no_show_count": 0, "cancel_count": 0}
    return {
        "phone_digits_10": phone_digits,
        "no_show_count": int(doc.get("no_show_count") or 0),
        "cancel_count": int(doc.get("cancel_count") or 0),
    }


async def _decrement_cancel_count(phone_digits: str) -> dict:
    if not phone_digits:
        return {"phone_digits_10": "", "no_show_count": 0, "cancel_count": 0}
    doc = await db.booking_phone_stats.find_one(
        {"phone_digits_10": phone_digits}, {"_id": 0, "cancel_count": 1}
    )
    current = int((doc or {}).get("cancel_count") or 0)
    if current <= 0:
        return await _get_booking_phone_stats(phone_digits)
    now = datetime.now(timezone.utc).isoformat()
    await db.booking_phone_stats.update_one(
        {"phone_digits_10": phone_digits},
        {"$inc": {"cancel_count": -1}, "$set": {"updated_at": now}},
    )
    return await _get_booking_phone_stats(phone_digits)


async def _increment_cancel_count(phone_digits: str) -> dict:
    if not phone_digits:
        return {"phone_digits_10": "", "no_show_count": 0, "cancel_count": 0}
    now = datetime.now(timezone.utc).isoformat()
    await db.booking_phone_stats.update_one(
        {"phone_digits_10": phone_digits},
        {
            "$inc": {"cancel_count": 1},
            "$set": {"updated_at": now},
            "$setOnInsert": {"phone_digits_10": phone_digits, "no_show_count": 0},
        },
        upsert=True,
    )
    return await _get_booking_phone_stats(phone_digits)


async def _increment_no_show_count(phone_digits: str) -> dict:
    if not phone_digits:
        return {"phone_digits_10": "", "no_show_count": 0, "cancel_count": 0}
    now = datetime.now(timezone.utc).isoformat()
    await db.booking_phone_stats.update_one(
        {"phone_digits_10": phone_digits},
        {
            "$inc": {"no_show_count": 1},
            "$set": {"updated_at": now},
            "$setOnInsert": {"phone_digits_10": phone_digits},
        },
        upsert=True,
    )
    return await _get_booking_phone_stats(phone_digits)


def _phone_booking_notice_line(ctx: dict, settings: dict) -> str:
    """Texto de transferencia/costo según inasistencias (no bloquea la agenda)."""
    count = max(0, int(ctx.get("no_show_count") or 0))
    limit = max(1, int(ctx.get("no_show_max_before_block") or DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK))
    amount = str(
        settings.get("booking_transfer_amount_label") or DEFAULT_BOOKING_TRANSFER_AMOUNT_LABEL
    ).strip()
    if count >= limit:
        tpl = str(
            settings.get("booking_transfer_at_limit_template")
            or DEFAULT_BOOKING_TRANSFER_AT_LIMIT_TEMPLATE
        ).strip()
        try:
            return tpl.format(amount=amount).strip()
        except Exception:
            return DEFAULT_BOOKING_TRANSFER_AT_LIMIT_TEMPLATE.format(amount=amount).strip()
    if count > 0:
        return _transfer_reminder_line(settings)
    return ""


def _booking_flag_for_phone(no_show_count: int, settings: dict) -> dict:
    limit = max(1, int(settings.get("no_show_max_before_block") or DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK))
    count = max(0, int(no_show_count or 0))
    if count >= limit:
        flag = "transfer_required"
    elif count > 0:
        flag = "no_show_warning"
    else:
        flag = "ok"
    return {
        "no_show_count": count,
        "booking_blocked": False,
        "booking_flag": flag,
        "no_show_max_before_block": limit,
    }


async def _booking_context_for_phone(raw_phone: str, settings: Optional[dict] = None) -> dict:
    if settings is None:
        settings = await _get_runtime_settings()
    digits = _phone_digits_10(raw_phone)
    stats = await _get_booking_phone_stats(digits)
    ctx = _booking_flag_for_phone(stats["no_show_count"], settings)
    ctx["phone_digits_10"] = digits
    return ctx


async def _reject_booking_if_phone_blocked(raw_phone: str, settings: Optional[dict] = None) -> None:
    """Rechaza reservas de números en la lista negra WhatsApp."""
    if settings is None:
        settings = await _get_runtime_settings()
    if _phone_is_wa_blacklisted(raw_phone, settings):
        raise HTTPException(
            status_code=403,
            detail="Este número no puede agendar citas en línea. Contáctanos por otro medio.",
        )


def _transfer_reminder_line(settings: dict) -> str:
    tpl = str(
        settings.get("booking_transfer_reminder_template")
        or DEFAULT_BOOKING_TRANSFER_REMINDER_TEMPLATE
    ).strip()
    amount = str(
        settings.get("booking_transfer_amount_label") or DEFAULT_BOOKING_TRANSFER_AMOUNT_LABEL
    ).strip()
    try:
        return tpl.format(amount=amount).strip()
    except Exception:
        return DEFAULT_BOOKING_TRANSFER_REMINDER_TEMPLATE.format(amount=amount).strip()


async def _booking_cache_entry(digits: str, settings: dict) -> dict:
    stats = await _get_booking_phone_stats(digits)
    return _booking_flag_for_phone(stats["no_show_count"], settings)


async def _enrich_appointment_booking_fields_async(
    appt: dict, settings: dict, cache: dict
) -> dict:
    out = dict(appt)
    if str(out.get("status") or "") != "pending":
        out["booking_no_show_count"] = None
        out["booking_flag"] = None
        out["booking_blocked"] = None
        return out
    digits = _phone_digits_10(str(out.get("patient_phone") or ""))
    if not digits:
        out["booking_no_show_count"] = 0
        out["booking_flag"] = "ok"
        out["booking_blocked"] = False
        return out
    if digits not in cache:
        cache[digits] = await _booking_cache_entry(digits, settings)
    entry = cache[digits]
    out["booking_no_show_count"] = entry["no_show_count"]
    out["booking_flag"] = entry["booking_flag"]
    out["booking_blocked"] = entry["booking_blocked"]
    return out


async def _get_runtime_settings() -> dict:
    doc = await db.app_settings.find_one({"id": RUNTIME_SETTINGS_DOC_ID}, {"_id": 0})
    merged = _sanitize_runtime_settings(doc or {})
    if doc:
        _wa_settings_watch = (
            "wa_confirmation_whatsapp_template",
            "appointment_reminder_template",
            "appointment_daily_reminder_template",
            "wa_tree_greeting_text",
        )
        if any(str(doc.get(k) or "") != str(merged.get(k) or "") for k in _wa_settings_watch):
            await _save_runtime_settings(merged)
    return merged


async def _save_runtime_settings(settings: dict) -> dict:
    clean = _sanitize_runtime_settings(settings)
    await db.app_settings.update_one(
        {"id": RUNTIME_SETTINGS_DOC_ID},
        {"$set": {"id": RUNTIME_SETTINGS_DOC_ID, **clean}},
        upsert=True,
    )
    return clean


def _sanitize_phone_for_whatsapp(phone: str) -> str:
    """Normaliza teléfono a dígitos para enviarlo al puente."""
    raw = str(phone or "").strip()
    digits = "".join(ch for ch in raw if ch.isdigit())
    return digits


def _normalize_phone_for_whatsapp_bridge(phone: str) -> str:
    """
    Misma regla que el node-bridge (phoneToWhatsAppJid): en México, 10 dígitos locales
    deben enviarse como 521… para que WhatsApp entregue al móvil.
    """
    d = _sanitize_phone_for_whatsapp(phone)
    if not d:
        return ""
    if len(d) == 10:
        return "521" + d
    if len(d) == 12 and d.startswith("52") and d[2] != "1":
        return "521" + d[2:]
    return d


async def _notify_appointment_confirmed_whatsapp(appointment: dict) -> None:
    """
    WhatsApp al paciente cuando el administrador confirma la cita (no al crear pendiente).
    No depende de wa_confirmation_whatsapp_enabled: el aviso de confirmación debe enviarse si hay
    puente y teléfono. La plantilla y variables siguen saliendo de ajustes en runtime.
    Nunca lanza excepción para no bloquear el guardado en BD.
    """
    settings = await _get_runtime_settings()
    if not WA_BRIDGE_URL or not WA_BRIDGE_TOKEN:
        logger.warning("WhatsApp confirmación: WA_BRIDGE_URL / WA_BRIDGE_TOKEN no configurados, no se envía")
        return

    raw_phone = appointment.get("patient_phone", "")
    phone = _normalize_phone_for_whatsapp_bridge(str(raw_phone))
    if not phone:
        logger.warning(
            "WhatsApp confirmación: teléfono del paciente vacío o sin dígitos (raw=%r), no se envía",
            (str(raw_phone) or "")[:32],
        )
        return
    logger.info(
        "WhatsApp confirmación: envío a dígitos len=%s (normalizado para puente México 521…)",
        len(phone),
    )

    patient_name = str(appointment.get("patient_name") or "Paciente").strip()
    date = str(appointment.get("date") or "").strip()
    time = _normalize_appointment_time(appointment.get("time")) or str(appointment.get("time") or "").strip()
    reason = str(appointment.get("reason") or "").strip()
    reason_line = f"📋 Motivo: {reason}" if reason else "📋 Motivo: Sin especificar"
    kind = str(appointment.get("appointment_kind") or "standard").strip().lower()
    if kind == "review":
        tipo_label = "revisión breve"
    elif kind == "urgent":
        tipo_label = "cita urgente"
    else:
        tipo_label = "cita"
    context = {
        "patient_name": patient_name,
        "date": date,
        "time": time,
        "reason": reason,
        "reason_line": reason_line,
        "tipo_label": tipo_label,
    }
    fallback = (
        f"🌸 Hola {patient_name}, tu {tipo_label} en PodoclinicAM quedó confirmada ✅\n\n"
        f"📅 Fecha: {date}\n🕒 Hora: {time}\n{reason_line}\n\n"
        "Te esperamos con gusto 😊\n"
        "Si necesitas cambiarla, responde a este mensaje."
    )
    try:
        template = (
            str(settings.get("wa_confirmation_whatsapp_template") or DEFAULT_WA_CONFIRMATION_WHATSAPP_TEMPLATE).replace("\\n", "\n")
        )
        msg = template.format(**context).strip() or fallback
    except Exception:
        logger.warning("WhatsApp confirmación: plantilla inválida, usando mensaje por defecto")
        msg = fallback

    ok = await _send_whatsapp_text(phone, msg)
    if ok:
        logger.info("WhatsApp confirmación: mensaje enviado a %s", phone)
    else:
        logger.warning("WhatsApp confirmación: el puente no aceptó el envío (revisa logs del bridge)")


async def _notify_appointment_cancelled_whatsapp(appointment: dict, message: str) -> None:
    """
    WhatsApp al paciente con el texto libre que escribe el admin al cancelar.
    No depende de wa_confirmation_whatsapp_enabled: si el admin escribe el mensaje, debe enviarse
    (salvo que falte puente o teléfono válido). Nunca lanza para no bloquear el guardado.
    """
    text = str(message or "").strip()
    if not text:
        return
    if not WA_BRIDGE_URL or not WA_BRIDGE_TOKEN:
        logger.warning("WhatsApp cancelación: WA_BRIDGE_URL / WA_BRIDGE_TOKEN no configurados, no se envía")
        return
    phone = _normalize_phone_for_whatsapp_bridge(str(appointment.get("patient_phone", "")))
    if not phone:
        logger.warning("WhatsApp cancelación: teléfono del paciente vacío o sin dígitos, no se envía")
        return
    ok = await _send_whatsapp_text(phone, text[:4000])
    if ok:
        logger.info("WhatsApp cancelación: mensaje enviado a %s", phone)
    else:
        logger.warning("WhatsApp cancelación: el puente no aceptó el envío (revisa logs del bridge)")


async def _send_whatsapp_text(
    phone: str,
    message: str,
    *,
    settings: Optional[dict] = None,
) -> bool:
    if not WA_BRIDGE_URL or not WA_BRIDGE_TOKEN:
        return False
    if settings is None:
        settings = await _get_runtime_settings()
    if _phone_is_wa_blacklisted(phone, settings):
        logger.info(
            "WhatsApp: omitido envío a %s (lista negra)",
            _phone_digits_10(phone) or (phone or "")[:20],
        )
        return False
    dest = _normalize_phone_for_whatsapp_bridge(phone)
    if not dest:
        logger.warning("WhatsApp: número vacío tras normalizar (entrada=%r)", (phone or "")[:40])
        return False
    try:
        r = requests.post(
            f"{WA_BRIDGE_URL}/send",
            headers={**_wa_bridge_headers(), "Content-Type": "application/json"},
            json={"phone": dest, "text": message},
            timeout=WA_BRIDGE_SEND_TIMEOUT_SEC,
        )
        if not r.ok:
            logger.warning("WhatsApp: puente respondió %s - %s", r.status_code, r.text[:300])
            return False
        return True
    except Exception as e:
        logger.warning("WhatsApp: no se pudo enviar mensaje: %s", e)
        return False


def _appointment_datetime_utc(appointment: dict) -> Optional[datetime]:
    date_raw = str(appointment.get("date", "")).strip()[:10]
    time_raw = _normalize_appointment_time(appointment.get("time"))
    if not date_raw or not time_raw:
        return None
    try:
        local_dt = datetime.strptime(f"{date_raw} {time_raw}", "%Y-%m-%d %H:%M").replace(
            tzinfo=_calendar_tzinfo()
        )
    except ValueError:
        return None
    return local_dt.astimezone(timezone.utc)


def _build_reminder_action_url(public_base_url: str, appointment_id: str, token: str, action: str) -> str:
    return f"{public_base_url}/api/appointments/reminder/respond?appointment_id={appointment_id}&token={token}&action={action}"


def _build_reminder_manage_url(public_base_url: str, appointment_id: str, token: str) -> str:
    return f"{public_base_url}/api/appointments/reminder/manage?appointment_id={appointment_id}&token={token}"


def _strip_legacy_reminder_manage_block(text: str) -> str:
    """Elimina el bloque legado «Gestiona tu cita aquí» + URL (manage); ya no aplica en recordatorios."""
    t = (text or "").strip()
    if not t:
        return t
    lower = t.lower()
    for marker in ("gestiona tu cita aquí:", "gestiona tu cita aquí", "gestiona tu cita aqui:", "gestiona tu cita aqui"):
        idx = lower.find(marker)
        if idx != -1:
            return t[:idx].rstrip()
    return t


async def _send_appointment_reminder(
    appointment: dict,
    settings: dict,
    *,
    reminder_kind: str = "advance",
    clinic_today: Optional[str] = None,
) -> bool:
    phone = _sanitize_phone_for_whatsapp(appointment.get("patient_phone", ""))
    if not phone:
        return False
    token = str(appointment.get("reminder_token") or uuid.uuid4())
    appointment_id = str(appointment.get("id") or "")
    public_base_url = str(settings.get("public_base_url") or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    confirm_url = _build_reminder_action_url(public_base_url, appointment_id, token, "confirm")
    cancel_url = _build_reminder_action_url(public_base_url, appointment_id, token, "cancel")
    reschedule_url = _build_reminder_action_url(public_base_url, appointment_id, token, "reschedule")
    manage_url = _build_reminder_manage_url(public_base_url, appointment_id, token)
    patient_name = str(appointment.get("patient_name") or "Paciente").strip()
    date = str(appointment.get("date") or "").strip()
    time = _normalize_appointment_time(appointment.get("time")) or str(appointment.get("time") or "").strip()
    if reminder_kind == "daily":
        tpl_key = "appointment_daily_reminder_template"
        default_tpl = DEFAULT_APPOINTMENT_DAILY_REMINDER_TEMPLATE
        fallback_msg = (
            f"🌸 Hola {patient_name}, buenos días 😊\n\n"
            f"Recordatorio de tu cita de hoy en PodoclinicAM:\n\n"
            f"📅 Fecha: {date}\n"
            f"🕒 Hora: {time}\n\n"
            "Responde *1* o *SÍ* por este chat para confirmar tu asistencia.\n\n"
            "Te esperamos 👣"
        )
    else:
        tpl_key = "appointment_reminder_template"
        default_tpl = DEFAULT_APPOINTMENT_REMINDER_TEMPLATE
        fallback_msg = (
            f"🌸 Hola {patient_name}\n\n"
            f"Te recordamos tu cita en PodoclinicAM:\n\n"
            f"📅 Fecha: {date}\n"
            f"🕒 Hora: {time}\n\n"
            "¡Nos vemos pronto! 😊"
        )
    try:
        template = str(settings.get(tpl_key) or default_tpl).replace("\\n", "\n")
        msg = template.format(
            patient_name=patient_name,
            date=date,
            time=time,
            manage_url=manage_url,
            confirm_url=confirm_url,
            cancel_url=cancel_url,
            reschedule_url=reschedule_url,
        ).strip()
        msg = _strip_legacy_reminder_manage_block(msg)
    except Exception:
        msg = fallback_msg
    sent = await _send_whatsapp_text(phone, msg)
    if not sent:
        return False
    if reminder_kind == "daily":
        day = str(clinic_today or "").strip()[:10]
        if not day:
            return False
        deadline_iso = _daily_attendance_deadline_at_iso(day, settings)
        await db.appointments.update_one(
            {"id": appointment_id},
            {
                "$set": {
                    "daily_reminder_sent_on": day,
                    "reminder_token": token,
                    "daily_attendance_deadline_at": deadline_iso,
                },
                "$unset": {
                    "daily_attendance_confirmed_at": "",
                    "daily_attendance_auto_cancelled_at": "",
                    "daily_attendance_exempt": "",
                },
            },
        )
    else:
        await db.appointments.update_one(
            {"id": appointment_id},
            {
                "$set": {
                    "reminder_sent_at": datetime.now(timezone.utc).isoformat(),
                    "reminder_token": token,
                    "reminder_minutes_before": int(
                        settings.get("appointment_reminder_minutes_before", DEFAULT_APPOINTMENT_REMINDER_MINUTES_BEFORE)
                    ),
                }
            },
        )
    return True


async def _appointment_reminder_loop():
    logger.info("Recordatorios de citas activos (config dinámica)")
    while True:
        sleep_seconds = DEFAULT_APPOINTMENT_REMINDER_CHECK_INTERVAL_SEC
        try:
            settings = await _get_runtime_settings()
            sleep_seconds = int(settings.get("appointment_reminder_check_interval_sec", DEFAULT_APPOINTMENT_REMINDER_CHECK_INTERVAL_SEC))
            if settings.get("appointment_reminder_enabled", True):
                now_utc = datetime.now(timezone.utc)
                now_local = now_utc.astimezone(_calendar_tzinfo())
                today_local = now_local.date().isoformat()
                await _maybe_run_daily_reminder_batch(settings, now_local, today_local)
                await _maybe_run_daily_attendance_sweep(settings, now_local, today_local)
                lead_minutes = int(settings.get("appointment_reminder_minutes_before", DEFAULT_APPOINTMENT_REMINDER_MINUTES_BEFORE))
                window_end = now_utc + timedelta(minutes=lead_minutes)
                candidates = await db.appointments.find(
                    {
                        "status": "confirmed",
                        "reminder_sent_at": {"$exists": False},
                    },
                    {"_id": 0},
                ).to_list(2000)
                for appt in candidates:
                    start_utc = _appointment_datetime_utc(appt)
                    if not start_utc:
                        continue
                    if now_utc <= start_utc <= window_end:
                        await _send_appointment_reminder(appt, settings)
        except Exception:
            logger.exception("Error en loop de recordatorios de citas")
        await asyncio.sleep(max(15, sleep_seconds))

# Object Storage Configuration
STORAGE_URL = "https://integrations.emergentagent.com/objstore/api/v1/storage"
EMERGENT_KEY = os.environ.get("EMERGENT_LLM_KEY")
APP_NAME = "podoclinicam"
storage_key = None

# Imágenes de productos en disco (por defecto: ../frontend/ImagenesProductos respecto a /backend)
BACKEND_ROOT = Path(__file__).resolve().parent
BUNDLED_WA_TREE_GREETING_IMAGE = BACKEND_ROOT / "assets" / "wa_tree_greeting_podoclinicam.png"
BUNDLED_WA_TREE_GREETING_FILENAME = "wa_tree_greeting_podoclinicam.png"
PRODUCT_IMAGES_DIR = Path(
    os.environ.get("PRODUCT_IMAGES_DIR", str(BACKEND_ROOT.parent / "frontend" / "ImagenesProductos"))
).resolve()
# Imágenes del sitio público (hero, logo subido localmente, etc.); por defecto subcarpeta del volumen de productos en Docker.
SITE_PUBLIC_IMAGES_DIR = Path(
    os.environ.get("CLINIC_SITE_IMAGES_DIR", str(PRODUCT_IMAGES_DIR / "site-public"))
).resolve()
ALLOWED_IMAGE_EXTENSIONS = frozenset({"jpg", "jpeg", "png", "gif", "webp"})
UPLOAD_IMAGE_MAX_BYTES = 15 * 1024 * 1024
UPLOAD_IMAGE_MAX_MB = 15
CONTENT_TYPE_TO_EXT = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/gif": "gif",
    "image/webp": "webp",
}


def _ensure_product_images_dir() -> None:
    PRODUCT_IMAGES_DIR.mkdir(parents=True, exist_ok=True)


def _ensure_site_public_images_dir() -> None:
    SITE_PUBLIC_IMAGES_DIR.mkdir(parents=True, exist_ok=True)


def _normalize_upload_image_extension(filename: Optional[str], content_type: Optional[str]) -> str:
    ext = ""
    if filename and "." in filename:
        ext = filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_IMAGE_EXTENSIONS and content_type:
        base_ct = content_type.split(";")[0].strip().lower()
        ext = CONTENT_TYPE_TO_EXT.get(base_ct, "")
    if ext not in ALLOWED_IMAGE_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail="Tipo de imagen no permitido. Usa JPG, PNG, GIF o WEBP.",
        )
    return ext


async def _read_validated_image_bytes(file: UploadFile) -> bytes:
    """Lee el cuerpo del upload y valida tamaño; el tipo se valida aparte."""
    data = await file.read()
    if not data:
        raise HTTPException(
            status_code=400,
            detail="El archivo está vacío o no se recibió. Vuelve a elegir la imagen.",
        )
    if len(data) > UPLOAD_IMAGE_MAX_BYTES:
        sent_mb = len(data) / (1024 * 1024)
        raise HTTPException(
            status_code=400,
            detail=(
                f"Imagen demasiado grande: enviaste {sent_mb:.1f} MB; "
                f"el máximo permitido es {UPLOAD_IMAGE_MAX_MB} MB."
            ),
        )
    return data


def _write_uploaded_image(dest: Path, data: bytes) -> None:
    try:
        dest.write_bytes(data)
    except OSError as exc:
        logger.exception("No se pudo escribir imagen en %s", dest)
        raise HTTPException(
            status_code=500,
            detail="No se pudo guardar la imagen en el servidor (permisos o disco).",
        ) from exc


async def _seed_wa_tree_greeting_assets() -> None:
    """
    Instala logo y texto de saludo WhatsApp si faltan o siguen el texto formal antiguo.
    La imagen vive en backend/assets/ y se copia al volumen de imágenes del sitio.
    """
    settings = await _get_runtime_settings()
    changed = False
    img_url = str(settings.get("wa_tree_greeting_image_url") or "").strip()
    if not img_url and BUNDLED_WA_TREE_GREETING_IMAGE.is_file():
        _ensure_site_public_images_dir()
        dest = SITE_PUBLIC_IMAGES_DIR / BUNDLED_WA_TREE_GREETING_FILENAME
        if not dest.is_file():
            shutil.copy2(BUNDLED_WA_TREE_GREETING_IMAGE, dest)
        settings["wa_tree_greeting_image_url"] = f"/api/clinic-site-images/{BUNDLED_WA_TREE_GREETING_FILENAME}"
        changed = True
    txt = str(settings.get("wa_tree_greeting_text") or "").strip()
    low = txt.lower()
    # Evitar contaminación cruzada con otros proyectos (p. ej. Rehabilitá) en la misma máquina.
    if (
        not txt
        or "recepción virtual" in low
        or "recepcion virtual" in low
        or "rehabilit" in low
        or _normalize_wa_template_text(txt) == _normalize_wa_template_text(_LEGACY_WA_TREE_GREETING_TEXT)
        or _normalize_wa_template_text(txt) == _normalize_wa_template_text(_LEGACY_WA_TREE_GREETING_TEXT_V2)
        or txt.strip() == "Buen día PodoclinicAM"
        or "🌸🌸" in txt
    ):
        settings["wa_tree_greeting_text"] = DEFAULT_WA_TREE_GREETING_TEXT
        changed = True
    img_url_now = str(settings.get("wa_tree_greeting_image_url") or "").strip()
    # Si el texto venía de otro negocio, también limpiar imagen de saludo ajena.
    if "rehabilit" in low and img_url_now:
        settings["wa_tree_greeting_image_url"] = ""
        settings["wa_tree_followup_image_url"] = ""
        changed = True
    if changed:
        await _save_runtime_settings(settings)
        logger.info("Saludo WhatsApp: imagen/texto por defecto aplicados en settings")


def _resolved_product_image_path(filename: str) -> Path:
    """Evita path traversal; solo archivos directamente bajo PRODUCT_IMAGES_DIR."""
    name = Path(filename).name
    if not name or name != filename:
        raise HTTPException(status_code=404, detail="File not found")
    base = PRODUCT_IMAGES_DIR.resolve()
    path = (PRODUCT_IMAGES_DIR / name).resolve()
    if path.parent != base:
        raise HTTPException(status_code=404, detail="File not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return path


def _resolved_site_public_image_path(filename: str) -> Path:
    """Evita path traversal; solo archivos bajo SITE_PUBLIC_IMAGES_DIR."""
    name = Path(filename).name
    if not name or name != filename:
        raise HTTPException(status_code=404, detail="File not found")
    base = SITE_PUBLIC_IMAGES_DIR.resolve()
    path = (SITE_PUBLIC_IMAGES_DIR / name).resolve()
    if path.parent != base:
        raise HTTPException(status_code=404, detail="File not found")
    if not path.is_file():
        raise HTTPException(status_code=404, detail="File not found")
    return path


def _unlink_local_product_image(image_url: Optional[str]) -> None:
    if not image_url or "/api/product-images/" not in image_url:
        return
    name = image_url.rstrip("/").split("/")[-1]
    if not name or Path(name).name != name:
        return
    base = PRODUCT_IMAGES_DIR.resolve()
    path = (PRODUCT_IMAGES_DIR / name).resolve()
    if path.parent == base and path.is_file():
        path.unlink()

# CORS: el middleware se registra al instanciar FastAPI (al final del archivo, tras lifespan).
frontend_url = os.environ.get("FRONTEND_URL", "http://localhost:3000").strip().strip('"').strip("'")
cors_raw = (os.environ.get("CORS_ORIGINS", "") or "").strip()
_dev_ports = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:3001",
    "http://127.0.0.1:3001",
    "http://localhost:3002",
    "http://127.0.0.1:3002",
)
if cors_raw == "*":
    _cors_origins = list(dict.fromkeys([frontend_url, *_dev_ports]))
else:
    _cors_origins = [
        o.strip().strip('"').strip("'")
        for o in cors_raw.split(",")
        if o.strip()
    ]
    if frontend_url and frontend_url not in _cors_origins:
        _cors_origins.insert(0, frontend_url)
    for _extra in _dev_ports:
        if _extra not in _cors_origins:
            _cors_origins.append(_extra)

_local_origin_regex = r"^http://(localhost|127\.0\.0\.1)(:\d+)?$"

# Create a router with the /api prefix
api_router = APIRouter(prefix="/api")

# ==================== PYDANTIC MODELS ====================

class UserBase(BaseModel):
    email: EmailStr
    name: str
    role: str = "user"

class UserCreate(BaseModel):
    email: EmailStr
    password: str
    name: str


class AdminUserCreatePayload(BaseModel):
    """Creación desde panel solo rol admin (solo super_admin)."""

    email: EmailStr
    password: str = Field(..., min_length=6, max_length=200)
    name: str = Field(..., min_length=1, max_length=200)

class AuthLoginBody(BaseModel):
    """Correo o nombre de usuario + contraseña (compatibilidad: campo legacy `email`)."""

    login: Optional[str] = None
    email: Optional[EmailStr] = None
    password: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def _login_source(self):
        raw = (self.login or "").strip() or (
            str(self.email).strip() if self.email else ""
        )
        if not raw:
            raise ValueError("Debe enviar login o email")
        object.__setattr__(self, "login", raw)
        return self

class UserResponse(BaseModel):
    id: str
    email: str
    name: str
    role: str

class ProductBase(BaseModel):
    name: str
    description: str
    price: float
    category: str = "general"
    is_active: bool = True

class ProductCreate(ProductBase):
    pass

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    price: Optional[float] = None
    category: Optional[str] = None
    is_active: Optional[bool] = None
    image_url: Optional[str] = None

class ProductResponse(BaseModel):
    id: str
    name: str
    description: str
    price: float
    category: str
    image_url: Optional[str] = None
    is_active: bool
    created_at: str


def _validate_mexican_full_name(value: str) -> str:
    """Nombre de pila + apellido paterno + apellido materno (≥3 palabras, cada una ≥2 caracteres)."""
    s = str(value or "").strip()
    parts = [p for p in s.split() if p]
    if len(parts) < 3:
        raise ValueError(
            "Indique nombre de pila y ambos apellidos (tres o más palabras separadas por espacio), "
            "por ejemplo: Ana María Pérez López."
        )
    if any(len(p) < 2 for p in parts):
        raise ValueError("Cada parte del nombre debe tener al menos 2 caracteres.")
    return s[:240]


class AppointmentCreate(BaseModel):
    patient_name: str = Field(..., min_length=8, max_length=240)
    patient_age: int = Field(..., ge=1, le=120)
    patient_email: Optional[EmailStr] = None
    patient_phone: str
    date: str
    time: str
    reason: str = ""
    notes: str = ""

    @field_validator("patient_name")
    @classmethod
    def _patient_name_mx(cls, v: str) -> str:
        return _validate_mexican_full_name(v)

    @field_validator("patient_email", mode="before")
    @classmethod
    def _empty_email_none(cls, v):
        if v is None:
            return None
        if isinstance(v, str) and not v.strip():
            return None
        return v

class AppointmentUpdate(BaseModel):
    status: Optional[str] = None
    notes: Optional[str] = None
    cancel_whatsapp_message: Optional[str] = Field(
        None,
        description="Texto a enviar por WhatsApp al cancelar (no se guarda en la cita)",
        max_length=4000,
    )

class AppointmentResponse(BaseModel):
    id: str
    patient_name: str
    patient_email: str = ""
    patient_phone: str
    patient_age: Optional[int] = None
    date: str
    time: str
    reason: str
    notes: str
    status: str
    created_at: str
    booking_source: str = "web"
    appointment_kind: str = "standard"
    patient_record_id: Optional[str] = None
    patient_record_linked_at: Optional[str] = None
    patient_record_linked_by: Optional[str] = None
    no_show_marked_at: Optional[str] = None
    no_show_marked_by: Optional[str] = None
    booking_no_show_count: Optional[int] = None
    booking_flag: Optional[str] = None
    booking_blocked: Optional[bool] = None
    daily_reminder_sent_on: Optional[str] = None
    daily_attendance_confirmed_at: Optional[str] = None
    daily_attendance_deadline_at: Optional[str] = None
    daily_attendance_auto_cancelled_at: Optional[str] = None
    daily_attendance_exempt: Optional[bool] = None
    cancel_reason: Optional[str] = None
    cancelled_at: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def _normalize_optional_fields(cls, data):
        if isinstance(data, dict):
            data = dict(data)
            data["patient_email"] = str(data.get("patient_email") or "").strip()
            pr = data.get("patient_record_id")
            data["patient_record_id"] = str(pr).strip() if pr else None
            bs = str(data.get("booking_source") or "").strip()
            data["booking_source"] = bs if bs else "web"
            ak = str(data.get("appointment_kind") or "").strip().lower()
            data["appointment_kind"] = ak if ak in APPOINTMENT_KINDS else "standard"
            pa = data.get("patient_age")
            if pa is None or pa == "":
                data["patient_age"] = None
            else:
                try:
                    ai = int(pa)
                    data["patient_age"] = ai if 1 <= ai <= 120 else None
                except (TypeError, ValueError):
                    data["patient_age"] = None
        return data


class InternalWhatsAppAppointmentCreate(BaseModel):
    """Alta desde el worker WhatsApp tras crear evento en Google Calendar (token interno)."""

    patient_name: str = Field(..., min_length=8, max_length=240)
    patient_age: int = Field(..., ge=1, le=120)
    patient_phone: str = Field(..., min_length=8, max_length=40)
    patient_email: Optional[EmailStr] = None
    date: str
    time: str
    reason: str = ""
    notes: str = ""
    google_calendar_event_id: str = Field("", max_length=256)
    appointment_kind: str = Field(
        "standard",
        description="standard | review | urgent",
    )

    @field_validator("patient_name")
    @classmethod
    def _patient_name_mx_internal(cls, v: str) -> str:
        return _validate_mexican_full_name(v)

    @field_validator("appointment_kind", mode="before")
    @classmethod
    def _normalize_appointment_kind(cls, v):
        s = str(v or "standard").strip().lower()
        return s if s in APPOINTMENT_KINDS else "standard"

    @field_validator("patient_email", mode="before")
    @classmethod
    def _empty_internal_email(cls, v):
        if v is None or (isinstance(v, str) and not str(v).strip()):
            return None
        return v


class InternalWhatsAppAppointmentCancelByGoogle(BaseModel):
    """Cancelación desde el worker tras borrar (o antes) el evento en Google Calendar."""

    google_calendar_event_id: str = Field(..., min_length=4, max_length=256)


class InternalWhatsAppAppointmentCancelById(BaseModel):
    """Cancelación desde el worker WhatsApp por id de cita en MongoDB."""

    appointment_id: str = Field(..., min_length=4, max_length=64)


def _normalize_expo_owner(raw: Optional[str]) -> Optional[str]:
    """Cuenta Expo (`owner` en app.config), sin @; solo a-z 0-9 _ -."""
    if raw is None:
        return None
    s = str(raw).strip().lstrip("@").lower()
    if not s:
        return None
    if len(s) > 64 or not re.match(r"^[a-z0-9_-]+$", s):
        return None
    return s


class AdminExpoPushTokenBody(BaseModel):
    """Token Expo Push de la app admin (notificaciones con la app cerrada)."""

    expo_push_token: str = Field(..., min_length=16, max_length=640)
    unregister: bool = False
    expo_owner: Optional[str] = Field(default=None, max_length=128)

    @field_validator("expo_owner", mode="before")
    @classmethod
    def _validate_expo_owner(cls, v):
        if v is None:
            return None
        return _normalize_expo_owner(str(v))


class ExpoPushTokensCleanupBody(BaseModel):
    """Limpieza de `admin_expo_push_tokens` en Mongo (solo super_admin)."""

    mode: str = Field(..., min_length=8, max_length=48)
    confirm_phrase: str = Field(default="", max_length=80)


_EXPO_PUSH_CLEANUP_CONFIRM_KEEP_ONLY = "SOLO_PODOCLINICAM_PUSH_TOKENS"


class ReviewCreate(BaseModel):
    patient_name: str
    patient_email: EmailStr
    rating: int = Field(..., ge=1, le=5)
    comment: str

class ReviewUpdate(BaseModel):
    status: Optional[str] = None

class ReviewResponse(BaseModel):
    id: str
    patient_name: str
    rating: int
    comment: str
    status: str
    created_at: str

class DayScheduleHours(BaseModel):
    """Horario de un día (isoweekday 1=lunes … 7=domingo)."""

    opening_time: str = "09:00"
    closing_time: str = "17:00"
    lunch_start: str = "14:00"
    lunch_end: str = "15:00"

    @field_validator("opening_time", "closing_time", "lunch_start", "lunch_end", mode="before")
    @classmethod
    def _normalize_hh_mm(cls, v):
        if v is None:
            return v
        s = str(v).strip()
        if not s:
            return v
        return s[:5]


class ScheduleConfigBase(BaseModel):
    """Campos globales = respaldo e integraciones; `per_day` define horas por día si está presente."""

    opening_time: str = "09:00"
    closing_time: str = "17:00"
    lunch_start: str = "14:00"
    lunch_end: str = "15:00"
    working_days: List[int] = [1, 2, 3, 4, 5]
    appointment_duration: int = 30
    urgent_opening_time: str = "19:30"
    urgent_closing_time: str = "20:30"
    urgent_appointment_duration: int = 30
    per_day: Optional[Dict[str, DayScheduleHours]] = None

    @field_validator("working_days", mode="before")
    @classmethod
    def _coerce_working_days(cls, v):
        if not v:
            return [1, 2, 3, 4, 5]
        out = []
        for item in v:
            try:
                n = int(item)
            except (TypeError, ValueError):
                continue
            if 1 <= n <= 7:
                out.append(n)
        return sorted(set(out)) if out else [1, 2, 3, 4, 5]

class CalendarExceptionCreate(BaseModel):
    date: str
    reason: str
    is_closed: bool = True
    """True = sin consultas todo el día; False = solo el tramo closed_start–closed_end."""
    all_day: bool = True
    closed_start: Optional[str] = None
    closed_end: Optional[str] = None

    @field_validator("closed_start", "closed_end", mode="before")
    @classmethod
    def _strip_time_fields(cls, v):
        if v is None:
            return None
        s = str(v).strip()
        return s[:5] if s else None

    @model_validator(mode="after")
    def _validate_partial_hours(self):
        if self.all_day:
            self.closed_start = None
            self.closed_end = None
            return self
        cs = str(self.closed_start or "").strip()
        ce = str(self.closed_end or "").strip()
        if not cs or not ce:
            raise ValueError(
                "Indica hora de inicio y fin del cierre, o marca «Cerrar todo el día»."
            )
        if not _parse_schedule_hh_mm(cs) or not _parse_schedule_hh_mm(ce):
            raise ValueError("Horas de cierre inválidas (use HH:MM).")
        if _parse_schedule_hh_mm(cs) >= _parse_schedule_hh_mm(ce):
            raise ValueError("La hora de fin debe ser posterior a la de inicio.")
        return self

class HomeFeatureCard(BaseModel):
    icon: str = "shield"
    title: str = ""
    desc: str = ""


class ClinicInfo(BaseModel):
    name: str = "PodoclinicAM"
    address: str = "Imán, Miguel Hidalgo, 43998 Cd Sahagún, Hgo."
    phone: str = "+52 1 595 108 9300"
    email: str = "danielortegalozano@gmail.com"
    description: str = "Clínica especializada en podología y cuidado de los pies"
    # Marca / sitio público (opcional: null = usar textos por defecto en el frontend)
    logo_url: Optional[str] = None
    site_tagline_short: Optional[str] = None
    footer_blurb: Optional[str] = None
    hero_badge_text: Optional[str] = None
    hero_title_prefix: Optional[str] = None
    hero_title_highlight: Optional[str] = None
    hero_subtitle: Optional[str] = None
    hero_image_url: Optional[str] = None
    clinic_section_image_url: Optional[str] = None
    services_section_title: Optional[str] = None
    services_section_intro: Optional[str] = None
    services_bullets: Optional[List[str]] = None
    home_features: Optional[List[HomeFeatureCard]] = None
    featured_products_title: Optional[str] = None
    featured_products_intro: Optional[str] = None
    reviews_section_title: Optional[str] = None
    cta_title: Optional[str] = None
    cta_subtitle: Optional[str] = None
    contact_section_title: Optional[str] = None
    footer_hours_weekdays: Optional[str] = None
    footer_hours_lunch: Optional[str] = None
    footer_hours_weekend: Optional[str] = None
    copyright_name: Optional[str] = None


class WaPhoneBlacklistEntry(BaseModel):
    phone: str
    name: str = ""


class AdminSettings(BaseModel):
    wa_booking_whatsapp_enabled: bool = False
    wa_booking_whatsapp_template: str = ""
    wa_confirmation_whatsapp_enabled: bool = True
    wa_confirmation_whatsapp_template: str = ""
    appointment_reminder_enabled: bool = True
    appointment_reminder_minutes_before: int = Field(default=120, ge=1, le=10080)
    appointment_reminder_check_interval_sec: int = Field(default=60, ge=15, le=3600)
    public_base_url: str
    appointment_reminder_template: str
    appointment_daily_reminder_template: str = ""
    # Hora local (CALENDAR_TIMEZONE / America/Mexico_City por defecto). Vacío = no hay envío diario masivo.
    appointment_daily_reminder_time: str = ""
    appointment_daily_attendance_deadline_time: str = DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_DEADLINE_TIME
    appointment_daily_auto_cancel_template: str = DEFAULT_APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE
    appointment_daily_reminder_window_minutes: int = DEFAULT_APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES
    appointment_daily_attendance_sweep_window_minutes: int = DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_SWEEP_WINDOW_MINUTES
    # Imagen opcional para el mensaje de menú/saludo del árbol WhatsApp (ruta /api/clinic-site-images/... o URL absoluta).
    wa_tree_greeting_image_url: str = ""
    # Imagen adicional enviada justo después del saludo (mismo formato de ruta).
    wa_tree_followup_image_url: str = ""
    wa_tree_greeting_text: str = ""
    wa_phone_blacklist: List[WaPhoneBlacklistEntry] = Field(default_factory=list)
    consent_podiatrist_name: str = ""
    consent_podiatrist_license: str = ""
    no_show_max_before_block: int = Field(default=DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK, ge=1, le=50)
    booking_transfer_amount_label: str = DEFAULT_BOOKING_TRANSFER_AMOUNT_LABEL
    booking_transfer_reminder_template: str = DEFAULT_BOOKING_TRANSFER_REMINDER_TEMPLATE
    booking_transfer_at_limit_template: str = DEFAULT_BOOKING_TRANSFER_AT_LIMIT_TEMPLATE
    urgent_appointment_amount_label: str = DEFAULT_URGENT_APPOINTMENT_AMOUNT_LABEL
    # Recepción con IA (WhatsApp)
    wa_ai_enabled: bool = False
    wa_ai_base_url: str = DEFAULT_WA_AI_BASE_URL
    wa_ai_model: str = DEFAULT_WA_AI_MODEL
    wa_ai_api_key: str = ""
    wa_ai_business_context: str = DEFAULT_WA_AI_BUSINESS_CONTEXT
    # WhatsApp: permitir citas podológicas normales (standard) el mismo día.
    wa_allow_same_day_standard: bool = False


class DailyRemindersSendBody(BaseModel):
    """Solo super_admin. Envía recordatorios matutinos del día actual."""
    force: bool = False


class WhatsappConfirmAttendanceBody(BaseModel):
    phone_digits: str = Field(..., min_length=10, max_length=20)
    text: str = Field(default="", max_length=500)


# Frase que el super admin debe enviar en el cuerpo para ejecutar el borrado masivo (evita clics accidentales).
_SUPER_RESET_APPOINTMENTS_CONFIRM_PHRASE = "BORRAR TODAS LAS CITAS"
_SUPER_RESET_CLINICAL_CONFIRM_PHRASE = "BORRAR TODAS LAS HISTORIAS CLINICAS"


class SuperResetAppointmentsBody(BaseModel):
    """Solo super_admin. Borra todos los documentos de citas en MongoDB."""
    confirm_phrase: str = ""


class SuperResetClinicalBody(BaseModel):
    """Solo super_admin. Borra expedientes, historias y citas clínicas en MongoDB."""
    confirm_phrase: str = ""


class ResetPhoneNoShowBody(BaseModel):
    """Reinicia el contador de inasistencias de un teléfono (últimos 10 dígitos)."""
    phone: str = Field(..., min_length=10, max_length=20)


class BookingPhoneStatsEntry(BaseModel):
    phone_digits_10: str
    no_show_count: int = 0
    cancel_count: int = 0
    updated_at: Optional[str] = None
    booking_flag: str = "ok"
    in_wa_blacklist: bool = False


class WhatsAppSendBody(BaseModel):
    """Envío manual desde el panel: el puente convierte el teléfono a JID @s.whatsapp.net."""
    phone: str = Field(..., min_length=8, max_length=32)
    message: str = Field(..., min_length=1, max_length=4000)

# ==================== HELPER FUNCTIONS ====================

def _normalize_appointment_time(value: Optional[str]) -> Optional[str]:
    """Unifica hora a 'HH:MM' para comparar slots con citas guardadas."""
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    for fmt in ("%H:%M", "%H:%M:%S", "%H:%M:%S.%f"):
        try:
            return datetime.strptime(s, fmt).time().strftime("%H:%M")
        except ValueError:
            continue
    return None


def _resolved_schedule_times_for_iso_weekday(config: dict, iso_weekday: int) -> dict[str, str]:
    """
    Horarios efectivos para un día de la semana (1=lunes … 7=domingo).
    Sin entrada en per_day se usan los campos globales del documento.
    """
    base_o = str(config.get("opening_time") or "09:00")
    base_c = str(config.get("closing_time") or "17:00")
    base_ls = str(config.get("lunch_start") or "14:00")
    base_le = str(config.get("lunch_end") or "15:00")
    pd_raw = config.get("per_day")
    if isinstance(pd_raw, dict):
        block = pd_raw.get(str(iso_weekday))
        if isinstance(block, dict):
            return {
                "opening_time": str(block.get("opening_time") or base_o),
                "closing_time": str(block.get("closing_time") or base_c),
                "lunch_start": str(block.get("lunch_start") or base_ls),
                "lunch_end": str(block.get("lunch_end") or base_le),
            }
    return {
        "opening_time": base_o,
        "closing_time": base_c,
        "lunch_start": base_ls,
        "lunch_end": base_le,
    }


def _appointment_date_query(date_yyyy_mm_dd: str) -> dict:
    """Citas del calendario aunque `date` en BD sea 'YYYY-MM-DD' o prefijo ISO."""
    return {
        "$or": [
            {"date": date_yyyy_mm_dd},
            {"date": {"$regex": f"^{re.escape(date_yyyy_mm_dd)}"}},
        ]
    }


def _appointment_kind_str(doc: dict) -> str:
    k = str(doc.get("appointment_kind") or "standard").strip().lower()
    return k if k in APPOINTMENT_KINDS else "standard"


def _parse_schedule_hh_mm(value: str) -> datetime | None:
    s = str(value or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s[:5], "%H:%M")
    except ValueError:
        return None


def _standard_slots_for_date(config: dict, date_key: str) -> list[str]:
    """Inicios HH:MM válidos para cita estándar en una fecha (misma lógica que /available-slots)."""
    try:
        date_obj = datetime.strptime(str(date_key).strip()[:10], "%Y-%m-%d")
    except ValueError:
        return []
    day_of_week = date_obj.isoweekday()
    if day_of_week not in (config.get("working_days") or []):
        return []
    times = _resolved_schedule_times_for_iso_weekday(config, day_of_week)
    opening = datetime.strptime(times["opening_time"], "%H:%M")
    closing = datetime.strptime(times["closing_time"], "%H:%M")
    lunch_start = datetime.strptime(times["lunch_start"], "%H:%M")
    lunch_end = datetime.strptime(times["lunch_end"], "%H:%M")
    try:
        duration = max(5, int(config.get("appointment_duration") or 30))
    except (TypeError, ValueError):
        duration = 30
    slots: list[str] = []
    current = opening
    while current + timedelta(minutes=duration) <= closing:
        if lunch_start <= current < lunch_end:
            current = lunch_end
            continue
        slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=duration)
    return slots


async def _get_calendar_exceptions_for_date(date_key: str) -> list[dict]:
    key = str(date_key or "").strip()[:10]
    if len(key) != 10:
        return []
    return await db.calendar_exceptions.find({"date": key, "is_closed": True}).to_list(50)


def _exception_is_all_day(exc: dict) -> bool:
    if exc.get("all_day") is True:
        return True
    if exc.get("all_day") is False:
        return False
    return not str(exc.get("closed_start") or "").strip()


def _exceptions_block_entire_day(exceptions: list[dict]) -> bool:
    return any(_exception_is_all_day(e) for e in exceptions)


def _filter_slots_by_partial_exceptions(
    date_key: str,
    slots: list[str],
    exceptions: list[dict],
    duration_min: int,
) -> list[str]:
    if _exceptions_block_entire_day(exceptions):
        return []
    ranges: list[tuple[datetime, datetime]] = []
    for exc in exceptions:
        if _exception_is_all_day(exc):
            continue
        cs = _parse_schedule_hh_mm(str(exc.get("closed_start") or ""))
        ce = _parse_schedule_hh_mm(str(exc.get("closed_end") or ""))
        if cs and ce and cs < ce:
            ranges.append((cs, ce))
    if not ranges:
        return slots
    out: list[str] = []
    for s in slots:
        st = datetime.strptime(f"{date_key} {s}", "%Y-%m-%d %H:%M")
        en = st + timedelta(minutes=duration_min)
        if any(st < ce and en > cs for cs, ce in ranges):
            continue
        out.append(s)
    return out


async def _apply_calendar_exceptions_to_slots(
    date_key: str,
    slots: list[str],
    config: dict,
    *,
    kind: str = "standard",
) -> list[str]:
    exceptions = await _get_calendar_exceptions_for_date(date_key)
    if not exceptions:
        return slots
    kind_norm = str(kind or "standard").strip().lower()
    if kind_norm == "urgent":
        dur = max(5, int(config.get("urgent_appointment_duration") or 30))
    elif kind_norm == "review":
        dur = 15
    else:
        dur = max(5, int(config.get("appointment_duration") or 30))
    return _filter_slots_by_partial_exceptions(date_key, slots, exceptions, dur)


async def _assert_slot_not_blocked_by_exception(
    date_key: str,
    time_hhmm: str,
    config: dict,
    *,
    kind: str = "standard",
) -> None:
    exceptions = await _get_calendar_exceptions_for_date(date_key)
    if not exceptions:
        return
    if _exceptions_block_entire_day(exceptions):
        reason = str(exceptions[0].get("reason") or "Cerrado")
        raise HTTPException(
            status_code=400,
            detail=f"La clínica no atiende en esta fecha: {reason}",
        )
    kind_norm = str(kind or "standard").strip().lower()
    if kind_norm == "urgent":
        dur = max(5, int(config.get("urgent_appointment_duration") or 30))
    elif kind_norm == "review":
        dur = 15
    else:
        dur = max(5, int(config.get("appointment_duration") or 30))
    tnorm = _normalize_appointment_time(time_hhmm)
    if not tnorm:
        return
    st = datetime.strptime(f"{date_key} {tnorm}", "%Y-%m-%d %H:%M")
    en = st + timedelta(minutes=dur)
    for exc in exceptions:
        if _exception_is_all_day(exc):
            continue
        cs = _parse_schedule_hh_mm(str(exc.get("closed_start") or ""))
        ce = _parse_schedule_hh_mm(str(exc.get("closed_end") or ""))
        if not cs or not ce:
            continue
        if st < ce and en > cs:
            label = f"{cs.strftime('%H:%M')}–{ce.strftime('%H:%M')}"
            reason = str(exc.get("reason") or "Sin servicio")
            raise HTTPException(
                status_code=400,
                detail=f"Ese horario no está disponible ({reason}: cerrado de {label}).",
            )


async def _reject_if_slot_not_in_schedule(
    date_key: str, time_hhmm: str, *, kind: str = "standard"
) -> None:
    """HTTP 400 si la hora no es un inicio válido según horario y duración del consultorio."""
    kind_norm = str(kind or "standard").strip().lower()
    raw_config = await db.schedule_config.find_one({}, {"_id": 0})
    config = _schedule_config_from_db(raw_config)
    await _assert_slot_not_blocked_by_exception(date_key, time_hhmm, config, kind=kind_norm)
    if kind_norm == "urgent":
        slots = _generate_urgent_slots_for_date(config, date_key)
    elif kind_norm == "review":
        return
    else:
        slots = _standard_slots_for_date(config, date_key)
    slots = await _apply_calendar_exceptions_to_slots(
        date_key, slots, config, kind=kind_norm
    )
    tnorm = _normalize_appointment_time(time_hhmm)
    if not tnorm:
        raise HTTPException(status_code=400, detail="Hora inválida")
    if tnorm not in slots:
        close_hint = ""
        if slots:
            close_hint = f" Último inicio disponible ese día: {slots[-1]}."
        raise HTTPException(
            status_code=400,
            detail=(
                f"El horario {tnorm} no está disponible para ese día "
                f"(revisa duración de cita y hora de cierre en Admin → Horarios).{close_hint}"
            ),
        )


def _generate_urgent_slots_for_date(config: dict, date_key: str) -> list[str]:
    """Huecos de cita urgente (ventana global, sin comida)."""
    opening = _parse_schedule_hh_mm(str(config.get("urgent_opening_time") or "19:30"))
    closing = _parse_schedule_hh_mm(str(config.get("urgent_closing_time") or "20:30"))
    if not opening or not closing:
        return []
    try:
        duration = max(5, int(config.get("urgent_appointment_duration") or 30))
    except (TypeError, ValueError):
        duration = 30
    if opening + timedelta(minutes=duration) > closing:
        return []
    slots: list[str] = []
    current = opening
    while current + timedelta(minutes=duration) <= closing:
        slots.append(current.strftime("%H:%M"))
        current += timedelta(minutes=duration)
    return slots


def _slot_clash_detail_for_new_booking(
    booked: list[dict],
    req_time: str,
    *,
    new_kind: str,
) -> str | None:
    """
    None = sin conflicto. Las revisiones pueden compartir la misma hora en BD que una cita estándar
    (mismo calendario Google; el admin confirma ambas por igual).
    """
    nk = str(new_kind or "standard").strip().lower()
    if nk not in APPOINTMENT_KINDS:
        nk = "standard"
    tnorm = _normalize_appointment_time(req_time)
    if not tnorm:
        return None
    for doc in booked:
        if _normalize_appointment_time(doc.get("time")) != tnorm:
            continue
        ex = _appointment_kind_str(doc)
        if nk == "review" and ex == "review":
            return "Ya hay una revisión breve en ese mismo horario."
        if nk == "urgent" and ex == "urgent":
            return "Ya hay una cita urgente en ese mismo horario."
        if nk in ("standard", "urgent") and ex in ("standard", "urgent"):
            return "Este horario ya está reservado"
    return None


def _daily_reminders_mongo_filter(today_yyyy_mm_dd: str, force: bool) -> dict:
    """Citas de hoy elegibles para recordatorio matutino; force=True ignora daily_reminder_sent_on.

    Solo citas ya *confirmadas por el administrador*: las pendientes (web, WhatsApp o revisión breve)
    no deben recibir enlaces de “confirmar asistencia” hasta después de la confirmación en panel.
    """
    parts: List[dict] = [
        _appointment_date_query(today_yyyy_mm_dd),
        {"status": "confirmed"},
    ]
    if not force:
        parts.append(
            {
                "$or": [
                    {"daily_reminder_sent_on": {"$exists": False}},
                    {"daily_reminder_sent_on": {"$ne": today_yyyy_mm_dd}},
                ]
            }
        )
    return {"$and": parts}


def _local_reminder_slot_bounds(
    now_local: datetime, hm: tuple[int, int], window_minutes: int
) -> tuple[datetime, datetime]:
    h, m = hm
    slot = now_local.replace(hour=h, minute=m, second=0, microsecond=0)
    return slot, slot + timedelta(minutes=max(5, window_minutes))


def _in_local_time_window(now_local: datetime, slot: datetime, window_end: datetime) -> bool:
    return slot <= now_local < window_end


async def _persist_scheduler_flags(**fields: str) -> None:
    clean = {k: str(v or "").strip()[:10] for k, v in fields.items() if v is not None}
    if not clean:
        return
    await db.app_settings.update_one(
        {"id": RUNTIME_SETTINGS_DOC_ID},
        {"$set": clean},
        upsert=True,
    )


def _is_past_daily_reminder_window(settings: dict, now_local: datetime) -> bool:
    """True si ya pasó la ventana del lote matutino de hoy (p. ej. después de 08:20)."""
    hm = _parse_daily_reminder_hh_mm(str(settings.get("appointment_daily_reminder_time") or ""))
    if not hm:
        return True
    win_m = int(settings.get("appointment_daily_reminder_window_minutes") or DEFAULT_APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES)
    _, window_end = _local_reminder_slot_bounds(now_local, hm, win_m)
    return now_local >= window_end


async def _maybe_run_daily_reminder_batch(
    settings: dict, now_local: datetime, today_local: str
) -> None:
    """Un solo lote por día, solo dentro de la ventana configurada (p. ej. 08:00–08:20)."""
    hm = _parse_daily_reminder_hh_mm(str(settings.get("appointment_daily_reminder_time") or ""))
    if not hm:
        return
    if str(settings.get("daily_reminder_batch_sent_on") or "").strip()[:10] == today_local:
        return
    win_m = int(settings.get("appointment_daily_reminder_window_minutes") or DEFAULT_APPOINTMENT_DAILY_REMINDER_WINDOW_MINUTES)
    slot, window_end = _local_reminder_slot_bounds(now_local, hm, win_m)
    if not _in_local_time_window(now_local, slot, window_end):
        return
    daily_candidates = await db.appointments.find(
        _daily_reminders_mongo_filter(today_local, False),
        {"_id": 0},
    ).to_list(2000)
    sent = 0
    for appt in daily_candidates:
        if await _send_appointment_reminder(
            appt, settings, reminder_kind="daily", clinic_today=today_local
        ):
            sent += 1
    await _persist_scheduler_flags(daily_reminder_batch_sent_on=today_local)
    logger.info(
        "Lote recordatorio matutino %s: %s candidata(s), %s enviada(s)",
        today_local,
        len(daily_candidates),
        sent,
    )


def _can_auto_cancel_for_attendance(appt: dict, today_local: str) -> tuple[bool, str]:
    if appt.get("daily_attendance_exempt") is True:
        return False, "exempt"
    if str(appt.get("daily_reminder_sent_on") or "").strip()[:10] != today_local:
        return False, "no_daily_reminder_today"
    if appt.get("daily_attendance_confirmed_at"):
        return False, "already_confirmed"
    deadline_raw = appt.get("daily_attendance_deadline_at")
    if not deadline_raw:
        return False, "no_deadline_at"
    try:
        deadline_dt = datetime.fromisoformat(str(deadline_raw).replace("Z", "+00:00"))
        if deadline_dt.tzinfo is None:
            deadline_dt = deadline_dt.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return False, "invalid_deadline_at"
    if datetime.now(timezone.utc) < deadline_dt:
        return False, "deadline_not_reached"
    return True, ""


def _daily_attendance_deadline_at_iso(today_yyyy_mm_dd: str, settings: dict) -> str:
    """ISO UTC del corte de confirmación (hora local del calendario)."""
    hm = _parse_daily_reminder_hh_mm(
        str(settings.get("appointment_daily_attendance_deadline_time") or "")
    )
    if not hm:
        hm = _parse_daily_reminder_hh_mm(DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_DEADLINE_TIME) or (10, 0)
    h, m = hm
    try:
        d = date.fromisoformat(str(today_yyyy_mm_dd or "")[:10])
    except ValueError:
        return ""
    dt_local = datetime(d.year, d.month, d.day, h, m, 0, tzinfo=_calendar_tzinfo())
    return dt_local.astimezone(timezone.utc).isoformat()


def _daily_attendance_deadline_sweep_filter(today_yyyy_mm_dd: str) -> dict:
    return {
        "$and": [
            _appointment_date_query(today_yyyy_mm_dd),
            {"status": "confirmed"},
            {"daily_reminder_sent_on": today_yyyy_mm_dd},
            {"daily_attendance_confirmed_at": {"$exists": False}},
            {"daily_attendance_auto_cancelled_at": {"$exists": False}},
            {"$or": [{"daily_attendance_exempt": {"$exists": False}}, {"daily_attendance_exempt": False}]},
        ]
    }


def _is_attendance_confirm_text(text: str) -> bool:
    raw = (text or "").strip().lower()
    t = (
        raw.replace("á", "a")
        .replace("í", "i")
        .replace("é", "e")
        .replace("ó", "o")
        .replace("ú", "u")
    )
    t = re.sub(r"\s+", " ", t)
    if t in (
        "1",
        "si",
        "ok",
        "confirmo",
        "confirmar",
        "confirmado",
        "asistire",
        "asisto",
        "voy",
        "listo",
        "yes",
    ):
        return True
    if t.startswith("si ") or t.startswith("confirmo") or " confirmo" in t:
        return True
    return False


async def _find_pending_daily_attendance_appts(phone_digits: str, today_local: str) -> List[dict]:
    if not phone_digits:
        return []
    candidates = await db.appointments.find(
        _daily_attendance_deadline_sweep_filter(today_local),
        {"_id": 0},
    ).to_list(50)
    return [
        a
        for a in candidates
        if _phone_digits_10(str(a.get("patient_phone") or "")) == phone_digits
    ]


def _format_daily_auto_cancel_message(appt: dict, settings: dict) -> str:
    patient_name = str(appt.get("patient_name") or "Paciente").strip()
    date_s = str(appt.get("date") or "").strip()
    time_s = _normalize_appointment_time(appt.get("time")) or str(appt.get("time") or "").strip()
    tpl = str(
        settings.get("appointment_daily_auto_cancel_template")
        or DEFAULT_APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE
    ).replace("\\n", "\n")
    try:
        return tpl.format(patient_name=patient_name, date=date_s, time=time_s).strip()
    except Exception:
        return DEFAULT_APPOINTMENT_DAILY_AUTO_CANCEL_TEMPLATE.format(
            patient_name=patient_name, date=date_s, time=time_s
        ).strip()


async def _auto_cancel_appointment_no_attendance(
    appt: dict, settings: dict, today_local: str
) -> bool:
    """Cancela cita sin confirmación matutina; incrementa cancel_count y notifica por WhatsApp."""
    appt_id = str(appt.get("id") or "")
    if not appt_id:
        return False
    ok, reason = _can_auto_cancel_for_attendance(appt, today_local)
    if not ok:
        logger.warning(
            "Omisión cancelación asistencia id=%s motivo=%s",
            appt_id[:12],
            reason,
        )
        return False
    now_iso = datetime.now(timezone.utc).isoformat()
    await db.appointments.update_one(
        {"id": appt_id},
        {
            "$set": {
                "status": "cancelled",
                "cancelled_at": now_iso,
                "cancel_reason": "no_attendance_confirmation",
                "daily_attendance_auto_cancelled_at": now_iso,
            }
        },
    )
    await _delete_appointment_in_google_calendar(appt.get("google_calendar_event_id"))
    digits = _phone_digits_10(str(appt.get("patient_phone") or ""))
    if digits:
        await _increment_cancel_count(digits)
    phone = _sanitize_phone_for_whatsapp(appt.get("patient_phone", ""))
    if phone:
        msg = _format_daily_auto_cancel_message(appt, settings)
        if msg:
            await _send_whatsapp_text(phone, msg)
    logger.info(
        "Cita cancelada por falta de confirmación de asistencia id=%s tel=%s",
        appt_id[:12],
        digits or "?",
    )
    return True


async def _maybe_run_daily_attendance_sweep(
    settings: dict, now_local: datetime, today_local: str
) -> None:
    """Barrido de cancelación una vez por día, solo en ventana corta (p. ej. 10:00–10:20)."""
    hm = _parse_daily_reminder_hh_mm(
        str(settings.get("appointment_daily_attendance_deadline_time") or "")
    )
    if not hm:
        return
    if str(settings.get("daily_attendance_sweep_done_on") or "").strip()[:10] == today_local:
        return
    win_m = int(
        settings.get("appointment_daily_attendance_sweep_window_minutes")
        or DEFAULT_APPOINTMENT_DAILY_ATTENDANCE_SWEEP_WINDOW_MINUTES
    )
    slot, window_end = _local_reminder_slot_bounds(now_local, hm, win_m)
    if not _in_local_time_window(now_local, slot, window_end):
        return
    result = await _run_daily_attendance_deadline_sweep(settings, today_local)
    await _persist_scheduler_flags(daily_attendance_sweep_done_on=today_local)
    if result.get("cancelled"):
        logger.info(
            "Barrido asistencia %s completado: %s cancelada(s) de %s candidata(s)",
            today_local,
            result["cancelled"],
            result["candidates"],
        )


async def _run_daily_attendance_deadline_sweep(settings: dict, today_local: str) -> dict:
    q = _daily_attendance_deadline_sweep_filter(today_local)
    appts = await db.appointments.find(q, {"_id": 0}).to_list(2000)
    cancelled = 0
    skipped = 0
    for appt in appts:
        if await _auto_cancel_appointment_no_attendance(appt, settings, today_local):
            cancelled += 1
        else:
            skipped += 1
    if cancelled or skipped:
        logger.info(
            "Barrido confirmación asistencia %s: canceladas=%s omitidas=%s candidatas=%s",
            today_local,
            cancelled,
            skipped,
            len(appts),
        )
    return {"date": today_local, "candidates": len(appts), "cancelled": cancelled, "skipped": skipped}


def _require_internal_sync_token(request: Request) -> None:
    if not PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Sync interno desactivado: define PODOCLINIC_INTERNAL_SYNC_TOKEN",
        )
    token_hdr = (request.headers.get("X-Internal-Sync-Token") or "").strip()
    if token_hdr != PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Token inválido")


async def _run_daily_reminders_send(settings: dict, force: bool) -> dict:
    """Envía recordatorios matutinos (misma plantilla que el cron diario). Solo super_admin en API."""
    now_utc = datetime.now(timezone.utc)
    today_local = now_utc.astimezone(_calendar_tzinfo()).date().isoformat()
    q = _daily_reminders_mongo_filter(today_local, force)
    appts = await db.appointments.find(q, {"_id": 0}).to_list(2000)
    sent = 0
    failed = 0
    skipped_no_phone = 0
    for appt in appts:
        phone = _sanitize_phone_for_whatsapp(appt.get("patient_phone", ""))
        if not phone:
            skipped_no_phone += 1
            continue
        ok = await _send_appointment_reminder(appt, settings, reminder_kind="daily", clinic_today=today_local)
        if ok:
            sent += 1
        else:
            failed += 1
    if sent > 0 or force:
        await _persist_scheduler_flags(daily_reminder_batch_sent_on=today_local)
    return {
        "date": today_local,
        "force": force,
        "candidates": len(appts),
        "sent": sent,
        "failed": failed,
        "skipped_no_phone": skipped_no_phone,
    }


def _resolve_calendar_sa_path(raw: str) -> str:
    p = (raw or "").strip()
    if not p:
        return ""
    if os.path.isfile(p):
        return p
    for base in (BACKEND_ROOT, BACKEND_ROOT.parent):
        candidate = (base / p).resolve()
        if candidate.is_file():
            return str(candidate)
    return p


def _google_calendar_configured() -> bool:
    if not GOOGLE_CALENDAR_ENABLED:
        return False
    if not GOOGLE_CALENDAR_ID:
        return False
    if not GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE:
        return False
    resolved = _resolve_calendar_sa_path(GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE)
    return bool(resolved and os.path.isfile(resolved))


def _google_calendar_service():
    resolved = _resolve_calendar_sa_path(GOOGLE_CALENDAR_SERVICE_ACCOUNT_FILE)
    creds = service_account.Credentials.from_service_account_file(
        resolved, scopes=GOOGLE_CALENDAR_SCOPES
    )
    return build("calendar", "v3", credentials=creds, cache_discovery=False)


def _appointment_start_end_local(appointment: dict, duration_minutes: int) -> tuple[str, str]:
    date_raw = str(appointment.get("date", "")).strip()
    date_part = date_raw[:10]
    time_norm = _normalize_appointment_time(appointment.get("time")) or "09:00"
    start_dt = datetime.strptime(f"{date_part} {time_norm}", "%Y-%m-%d %H:%M")
    end_dt = start_dt + timedelta(minutes=max(5, duration_minutes))
    return start_dt.strftime("%Y-%m-%dT%H:%M:%S"), end_dt.strftime("%Y-%m-%dT%H:%M:%S")


def _extract_chat_jid_for_calendar(*text_parts: str) -> str:
    """Conserva el JID de WhatsApp al re-sincronizar eventos (opción 3 cancelar/reagendar)."""
    for part in text_parts:
        if not part:
            continue
        text = str(part)
        m = re.search(r"Chat JID:\s*(\S+)", text, re.IGNORECASE)
        if m and (m.group(1) or "").strip():
            return (m.group(1) or "").strip()
        m = re.search(r"WhatsApp\.\s*Chat:\s*(\S+)", text, re.IGNORECASE)
        if m and (m.group(1) or "").strip():
            return (m.group(1) or "").strip()
    return ""


def _appointment_calendar_payload(
    appointment: dict,
    *,
    existing_description: str = "",
) -> dict:
    reason = str(appointment.get("reason", "") or "").strip()
    notes = str(appointment.get("notes", "") or "").strip()
    patient_name = str(appointment.get("patient_name", "") or "").strip()
    patient_email = str(appointment.get("patient_email", "") or "").strip()
    patient_phone = str(appointment.get("patient_phone", "") or "").strip()
    summary_tail = f" - {reason}" if reason else ""
    summary = f"Cita Podologia - {patient_name}{summary_tail}"[:1024]
    description_lines = [
        f"Paciente: {patient_name}",
        f"Telefono: {patient_phone}",
        f"Email: {patient_email}",
    ]
    if reason:
        description_lines.append(f"Motivo: {reason}")
    try:
        age_v = int(appointment.get("patient_age"))
        if 1 <= age_v <= 120:
            description_lines.append(f"Edad: {age_v} años")
    except (TypeError, ValueError):
        pass
    if notes:
        description_lines.append(f"Notas: {notes}")
    description_lines.append(f"Appointment ID: {appointment.get('id', '')}")
    chat_jid = _extract_chat_jid_for_calendar(notes, existing_description)
    if chat_jid:
        description_lines.append(f"Chat JID: {chat_jid}")
    return {
        "summary": summary,
        "description": "\n".join(description_lines)[:8000],
    }


def _parse_google_datetime(value: str) -> datetime:
    raw = str(value or "").strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    return datetime.fromisoformat(raw)


def _extract_appointment_id_from_google_event_description(description: str) -> Optional[str]:
    """Eventos creados desde la agenda incluyen `Appointment ID: <uuid>` en la descripción."""
    if not description or not str(description).strip():
        return None
    m = re.search(r"Appointment ID:\s*([a-fA-F0-9\-]{10,})", str(description), re.IGNORECASE)
    if not m:
        return None
    out = (m.group(1) or "").strip()
    return out or None


def _google_event_to_calendar_item(event: dict) -> Optional[dict]:
    start_info = event.get("start") or {}
    end_info = event.get("end") or {}
    start_dt_raw = start_info.get("dateTime")
    end_dt_raw = end_info.get("dateTime")
    if not start_dt_raw or not end_dt_raw:
        return None
    try:
        start_dt = _parse_google_datetime(start_dt_raw).astimezone(timezone.utc)
        end_dt = _parse_google_datetime(end_dt_raw).astimezone(timezone.utc)
    except Exception:
        return None
    desc = str(event.get("description") or "")
    linked_appt_id = _extract_appointment_id_from_google_event_description(desc)
    return {
        "id": str(event.get("id") or ""),
        "source": "google",
        "title": str(event.get("summary") or "Cita"),
        "description": desc,
        "status": str(event.get("status") or "confirmed"),
        "start_at": start_dt.isoformat(),
        "end_at": end_dt.isoformat(),
        "linked_appointment_id": linked_appt_id,
    }


def _calendar_tzinfo():
    try:
        return ZoneInfo(CALENDAR_TIMEZONE)
    except ZoneInfoNotFoundError:
        return timezone.utc


def _appointment_start_local_aware(date_str: str, time_hhmm: str) -> Optional[datetime]:
    """Inicio de cita como datetime con zona (CALENDAR_TIMEZONE). None si fecha/hora inválidas."""
    tz = _calendar_tzinfo()
    ds = str(date_str or "").strip()[:10]
    tt = _normalize_appointment_time(time_hhmm)
    if not ds or not tt:
        return None
    try:
        naive = datetime.strptime(f"{ds} {tt}", "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return naive.replace(tzinfo=tz)


def _reject_if_appointment_slot_not_in_future(date_str: str, time_hhmm: str) -> None:
    """HTTP 400 si la cita no es estrictamente futura en la zona del calendario."""
    start = _appointment_start_local_aware(date_str, time_hhmm)
    if start is None:
        raise HTTPException(status_code=400, detail="Fecha u hora de cita inválida")
    now = datetime.now(start.tzinfo)
    if start <= now:
        raise HTTPException(
            status_code=400,
            detail="No se pueden agendar citas en fechas u horas pasadas. Elige un día y horario futuros.",
        )


async def _list_google_calendar_raw_events(start_at: str, end_at: str) -> List[dict]:
    """Eventos crudos de la API de Google Calendar (sin mapear a ítems del panel)."""
    if not _google_calendar_configured():
        return []

    def _fetch() -> List[dict]:
        service = _google_calendar_service()
        out = []
        page_token = None
        while True:
            kwargs = {
                "calendarId": GOOGLE_CALENDAR_ID,
                "timeMin": start_at,
                "timeMax": end_at,
                "singleEvents": True,
                "orderBy": "startTime",
                "maxResults": 250,
            }
            if page_token:
                kwargs["pageToken"] = page_token
            payload = service.events().list(**kwargs).execute()
            out.extend(payload.get("items", []))
            page_token = payload.get("nextPageToken")
            if not page_token:
                break
        return out

    try:
        return await asyncio.to_thread(_fetch)
    except Exception:
        logger.exception("Google Calendar: error al listar eventos")
        return []


def _is_clinic_managed_google_event_raw(raw: dict) -> bool:
    """Eventos creados por la clínica (panel o WhatsApp), identificables por resumen o descripción."""
    desc = str(raw.get("description") or "")
    if "Chat JID:" in desc or "Appointment ID:" in desc:
        return True
    summ = str(raw.get("summary") or "").strip()
    if summ.startswith("Cita Podologia"):
        return True
    for prefix in ("Cita —", "Cita -", "Revisión —", "Revision —", "Revisión -", "Revision -"):
        if summ.startswith(prefix):
            return True
    return False


async def _purge_google_calendar_for_reset() -> dict:
    """
    Borra eventos de Google Calendar vinculados a citas de la clínica (IDs en Mongo y
    eventos huérfanos con Chat JID / resumen de cita o revisión).
    """
    if not _google_calendar_configured():
        return {"google_events_deleted": 0, "google_calendar_skipped": True}

    event_ids: set[str] = set()
    async for doc in db.appointments.find(
        {"google_calendar_event_id": {"$exists": True, "$nin": [None, ""]}},
        {"google_calendar_event_id": 1},
    ):
        gid = str(doc.get("google_calendar_event_id") or "").strip()
        if gid:
            event_ids.add(gid)

    cal = _calendar_tzinfo()
    now = datetime.now(cal)
    start = (now - timedelta(days=14)).astimezone(timezone.utc).isoformat()
    end = (now + timedelta(days=400)).astimezone(timezone.utc).isoformat()
    for raw in await _list_google_calendar_raw_events(start, end):
        if _is_clinic_managed_google_event_raw(raw):
            eid = str(raw.get("id") or "").strip()
            if eid:
                event_ids.add(eid)

    deleted = 0
    errors = 0
    for eid in event_ids:
        try:
            await _delete_appointment_in_google_calendar(eid)
            deleted += 1
        except Exception:
            errors += 1
            logger.exception("Reset citas: no se pudo borrar evento GCal id=%s", eid[:24])
    return {
        "google_events_deleted": deleted,
        "google_events_errors": errors,
        "google_calendar_skipped": False,
    }


def _whatsapp_worker_internal_urls() -> List[str]:
    urls: List[str] = []
    wu = os.environ.get("WHATSAPP_WORKER_INTERNAL_URL", "").strip().rstrip("/")
    if wu:
        urls.append(wu)
    return urls


def _whatsapp_chat_jid_from_appointment(appointment: dict) -> Optional[str]:
    """JID del chat en notas de citas originadas por WhatsApp (`WhatsApp. Chat: …`)."""
    notes = str(appointment.get("notes") or "")
    m = re.search(r"Chat:\s*(\S+)", notes, re.IGNORECASE)
    if not m:
        return None
    out = (m.group(1) or "").strip()
    return out or None


async def _post_whatsapp_worker_clear_booking_cache(
    chat_jid: Optional[str] = None,
    *,
    full_reset: bool = False,
) -> dict:
    token = PODOCLINIC_INTERNAL_SYNC_TOKEN
    if not token:
        return {"cleared": False, "reason": "no_sync_token"}
    urls = _whatsapp_worker_internal_urls()
    if not urls:
        return {"cleared": False, "reason": "WHATSAPP_WORKER_INTERNAL_URL no configurada"}
    payload: dict = {}
    if chat_jid:
        payload["chat_jid"] = chat_jid
    elif full_reset:
        payload["full_reset"] = True
    headers = {"X-Internal-Sync-Token": token, "Content-Type": "application/json"}
    for base in urls:
        try:
            r = await asyncio.to_thread(
                lambda b=base, p=payload, h=headers: requests.post(
                    f"{b}/internal/clear-calendar-booking-cache",
                    headers=h,
                    json=p,
                    timeout=12,
                )
            )
            if r.ok:
                try:
                    body = r.json()
                except Exception:
                    body = {}
                return {**body, "cleared": True, "worker_url": base}
            logger.warning(
                "Worker clear-cache respondió %s en %s — %s",
                r.status_code,
                base,
                (r.text or "")[:300],
            )
        except Exception as e:
            logger.warning("No se pudo limpiar cache del worker en %s: %s", base, e)
    return {"cleared": False, "reason": "worker_unreachable"}


async def _clear_whatsapp_worker_booking_cache(*, full_reset: bool = False) -> dict:
    """Pide al python-worker limpiar Redis (dedup de citas; con full_reset también árbol WhatsApp)."""
    return await _post_whatsapp_worker_clear_booking_cache(None, full_reset=full_reset)


async def _clear_whatsapp_worker_booking_cache_for_appointment(appointment: dict) -> None:
    jid = _whatsapp_chat_jid_from_appointment(appointment)
    if jid:
        await _post_whatsapp_worker_clear_booking_cache(jid)


async def _list_google_calendar_events(start_at: str, end_at: str) -> List[dict]:
    raw_events = await _list_google_calendar_raw_events(start_at, end_at)
    items = []
    for raw in raw_events:
        item = _google_event_to_calendar_item(raw)
        if item:
            items.append(item)
    return items


async def _sync_appointment_to_google_calendar(appointment: dict) -> Optional[str]:
    if not _google_calendar_configured():
        return None
    try:
        config = await db.schedule_config.find_one({}, {"_id": 0, "appointment_duration": 1})
        duration = int((config or {}).get("appointment_duration", CALENDAR_EVENT_DURATION_MINUTES))
    except Exception:
        duration = CALENDAR_EVENT_DURATION_MINUTES
    event_id = appointment.get("google_calendar_event_id")
    existing_description = ""

    def _fetch_existing_description() -> str:
        if not event_id:
            return ""
        service = _google_calendar_service()
        ev = service.events().get(
            calendarId=GOOGLE_CALENDAR_ID,
            eventId=str(event_id),
        ).execute()
        return str(ev.get("description") or "")

    try:
        start_local, end_local = _appointment_start_end_local(appointment, duration)
        if event_id:
            try:
                existing_description = await asyncio.to_thread(_fetch_existing_description)
            except Exception:
                logger.debug(
                    "Google Calendar: no se leyó descripción previa del evento %s",
                    str(event_id)[:24],
                    exc_info=True,
                )
        payload = _appointment_calendar_payload(
            appointment,
            existing_description=existing_description,
        )
    except Exception:
        logger.exception("Google Calendar: cita con fecha/hora invalida, no se sincroniza")
        return None

    def _upsert() -> str:
        service = _google_calendar_service()
        body = {
            "summary": payload["summary"],
            "description": payload["description"],
            "start": {"dateTime": start_local, "timeZone": CALENDAR_TIMEZONE},
            "end": {"dateTime": end_local, "timeZone": CALENDAR_TIMEZONE},
        }
        if event_id:
            event = service.events().patch(
                calendarId=GOOGLE_CALENDAR_ID,
                eventId=str(event_id),
                body=body,
                sendUpdates="none",
            ).execute()
        else:
            event = service.events().insert(
                calendarId=GOOGLE_CALENDAR_ID,
                body=body,
                sendUpdates="none",
            ).execute()
        return str(event.get("id", "")).strip()

    try:
        return await asyncio.to_thread(_upsert)
    except HttpError as e:
        if int(getattr(e.resp, "status", 0) or 0) == 404 and event_id:
            logger.warning("Google Calendar: evento no existe, se crea uno nuevo")
            appointment_without_event = appointment.copy()
            appointment_without_event.pop("google_calendar_event_id", None)
            return await _sync_appointment_to_google_calendar(appointment_without_event)
        logger.exception("Google Calendar: error al sincronizar cita")
        return None
    except Exception:
        logger.exception("Google Calendar: error al sincronizar cita")
        return None


async def _delete_appointment_in_google_calendar(event_id: Optional[str]) -> None:
    if not _google_calendar_configured() or not event_id:
        return

    def _delete():
        service = _google_calendar_service()
        service.events().delete(
            calendarId=GOOGLE_CALENDAR_ID,
            eventId=str(event_id),
            sendUpdates="none",
        ).execute()

    try:
        await asyncio.to_thread(_delete)
    except HttpError as e:
        status = int(getattr(e.resp, "status", 0) or 0)
        if status in (404, 410):
            logger.info("Google Calendar: evento ya no existe (idempotente)")
            return
        logger.exception("Google Calendar: error al borrar evento")
    except Exception:
        logger.exception("Google Calendar: error al borrar evento")


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))

def create_access_token(user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=24),
        "type": "access"
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

def create_refresh_token(user_id: str) -> str:
    payload = {
        "sub": user_id,
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
        "type": "refresh"
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

SESSION_EXPIRED_MSG = "Sesión expirada. Vuelve a iniciar sesión."


def _set_auth_cookies(response: Response, access_token: str, refresh_token: str) -> None:
    response.set_cookie(
        key="access_token",
        value=access_token,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=86400,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=refresh_token,
        httponly=True,
        secure=False,
        samesite="lax",
        max_age=604800,
        path="/",
    )


async def get_current_user(request: Request) -> dict:
    # Bearer primero: evita que una cookie access_token vieja (otro secreto/expiración)
    # invalide la sesión válida que el SPA envía en Authorization.
    token = None
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip() or None
    if not token:
        token = request.cookies.get("access_token")
    if not token:
        logger.warning(
            "Auth 401: sin credencial (sin Bearer válido ni cookie). path=%s tiene_header_auth=%s",
            request.url.path,
            bool(auth_header.strip()),
        )
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            logger.warning("Auth 401: tipo distinto de access. path=%s", request.url.path)
            raise HTTPException(status_code=401, detail="Invalid token type")
        user = await db.users.find_one({"_id": ObjectId(payload["sub"])})
        if not user:
            logger.warning(
                "Auth 401: usuario no existe en BD (sub=%s). path=%s",
                payload.get("sub"),
                request.url.path,
            )
            raise HTTPException(status_code=401, detail="User not found")
        return {
            "id": str(user["_id"]),
            "email": user["email"],
            "name": user["name"],
            "role": user["role"],
            "username": (user.get("username") or "") or "",
        }
    except jwt.ExpiredSignatureError:
        logger.warning("Auth 401: JWT expirado. path=%s", request.url.path)
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        logger.warning(
            "Auth 401: JWT inválido (secreto distinto, token corrupto o literal inválido). path=%s",
            request.url.path,
        )
        raise HTTPException(status_code=401, detail="Invalid token")

async def require_admin(request: Request) -> dict:
    user = await get_current_user(request)
    if user["role"] not in ("admin", "super_admin"):
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


async def require_super_admin(request: Request) -> dict:
    user = await get_current_user(request)
    if user["role"] != "super_admin":
        raise HTTPException(status_code=403, detail="Se requieren permisos de super administrador")
    return user


EXPO_PUSH_SEND_URL = "https://exp.host/--/api/v2/push/send"


def _is_placeholder_expo_push_token(token: str) -> bool:
    """Evita enviar a tokens de prueba (p. ej. curl con ExponentPushToken[xxxxxxxx...])."""
    return "xxxxxxxx" in token.lower()


async def _admin_expo_push_token_strings() -> List[str]:
    # Solo tokens del proyecto canónico (@podoclinicam/...) o sin etiquetar (apps antiguas).
    _allowed = {"$or": [{"expo_owner": {"$exists": False}}, {"expo_owner": None}, {"expo_owner": ""}, {"expo_owner": "podoclinicam"}]}
    docs = await db.admin_expo_push_tokens.find(_allowed, {"expo_push_token": 1, "_id": 0}).to_list(800)
    out: List[str] = []
    seen = set()
    skipped_placeholder = 0
    for d in docs:
        t = str(d.get("expo_push_token") or "").strip()
        if not t or t in seen:
            continue
        if _is_placeholder_expo_push_token(t):
            skipped_placeholder += 1
            continue
        seen.add(t)
        out.append(t)
    if skipped_placeholder:
        logger.info(
            "Expo push: omitidos %s token(s) placeholder (borra en Mongo admin_expo_push_tokens si quedó uno de prueba)",
            skipped_placeholder,
        )
    return out


async def _notify_admins_expo_new_pending_async(
    appointment_id: str, patient_name: str, booking_source: str
) -> None:
    """Aviso push (Expo) a todos los dispositivos admin registrados."""
    tokens = await _admin_expo_push_token_strings()
    if not tokens:
        logger.info(
            "Expo push omitido (0 dispositivos): la app admin debe iniciar sesión y conceder "
            "notificaciones para registrar POST /api/admin/expo-push-token. cita=%s",
            appointment_id[:12],
        )
        return
    src = (booking_source or "web").strip() or "web"
    body = f"Nueva solicitud de {patient_name} ({src}). Revisa Pendientes en la app."
    messages = [
        {
            "to": t,
            "title": "Citas pendientes",
            "body": body,
            # "priority": "high" ayuda en Android (FCM); Expo acepta default|normal|high.
            "priority": "high",
            # No enviar channelId: si el canal no existe aún en el dispositivo, Expo/FCM no muestra la notificación.
            # https://docs.expo.dev/push-notifications/sending-notifications/#message-request-format
            "data": {
                "type": "pending_appointments",
                "newcomer_ids": [appointment_id],
            },
        }
        for t in tokens
    ]
    try:
        loop = asyncio.get_running_loop()

        def _post():
            """Un POST por mensaje: Expo rechaza lotes con tokens de distinto proyecto (PUSH_TOO_MANY_EXPERIENCE_IDS)."""
            ok = 0
            http_bad = 0
            ticket_bad = 0

            def _handle_payload(payload: object, idx: int) -> None:
                nonlocal ok, ticket_bad
                if isinstance(payload, dict) and payload.get("errors"):
                    logger.warning(
                        "Expo push errores de petición [#%s]: %s",
                        idx,
                        json.dumps(payload.get("errors"), ensure_ascii=False)[:2000],
                    )
                if isinstance(payload, dict) and "data" in payload:
                    rows = payload.get("data") or []
                    errs = [x for x in rows if isinstance(x, dict) and x.get("status") == "error"]
                    oks = [x for x in rows if isinstance(x, dict) and x.get("status") == "ok"]
                    if errs:
                        ticket_bad += 1
                        logger.warning(
                            "Expo push ticket error [#%s]: %s",
                            idx,
                            json.dumps(errs[:5], ensure_ascii=False)[:4000],
                        )
                    elif oks:
                        ok += 1
                elif isinstance(payload, list):
                    errs = [x for x in payload if isinstance(x, dict) and x.get("status") == "error"]
                    oks = [x for x in payload if isinstance(x, dict) and x.get("status") == "ok"]
                    if errs:
                        ticket_bad += 1
                        logger.warning(
                            "Expo push ticket error [#%s]: %s",
                            idx,
                            json.dumps(errs[:5], ensure_ascii=False)[:4000],
                        )
                    elif oks:
                        ok += 1
                else:
                    logger.info("Expo push respuesta no estándar [#%s]: %s", idx, str(payload)[:300])

            for i, msg in enumerate(messages, start=1):
                r = requests.post(
                    EXPO_PUSH_SEND_URL,
                    json=[msg],
                    headers={"Accept": "application/json", "Content-Type": "application/json"},
                    timeout=25,
                )
                if r.status_code >= 400:
                    http_bad += 1
                    logger.warning("Expo push HTTP %s [#%s]: %s", r.status_code, i, (r.text or "")[:800])
                    continue
                try:
                    payload = r.json()
                except Exception:
                    logger.info("Expo push HTTP 200 cuerpo no-JSON [#%s]", i)
                    continue
                _handle_payload(payload, i)

            logger.info(
                "Expo push citas pendientes: envíos ok=%s http_error=%s ticket_error=%s (tokens=%s)",
                ok,
                http_bad,
                ticket_bad,
                len(messages),
            )

        await loop.run_in_executor(None, _post)
    except Exception as exc:
        logger.warning("Expo push fallido: %s", exc)


def _schedule_expo_notify_new_pending(appointment_id: str, patient_name: str, booking_source: str) -> None:
    """Encola envío push y registra fallos de la tarea en log (no silenciar excepciones)."""
    task = asyncio.create_task(
        _notify_admins_expo_new_pending_async(appointment_id, patient_name, booking_source)
    )

    def _done(t: asyncio.Task) -> None:
        if t.cancelled():
            return
        exc = t.exception()
        if exc is not None:
            logger.exception("Expo push task falló: %s", exc)

    task.add_done_callback(_done)


# Object Storage Functions
def init_storage():
    global storage_key
    if storage_key:
        return storage_key
    if not EMERGENT_KEY:
        logger.warning("EMERGENT_LLM_KEY not set, storage disabled")
        return None
    try:
        resp = requests.post(f"{STORAGE_URL}/init", json={"emergent_key": EMERGENT_KEY}, timeout=30)
        resp.raise_for_status()
        storage_key = resp.json()["storage_key"]
        logger.info("Storage initialized successfully")
        return storage_key
    except Exception as e:
        logger.error(f"Storage init failed: {e}")
        return None

def put_object(path: str, data: bytes, content_type: str) -> dict:
    key = init_storage()
    if not key:
        raise HTTPException(status_code=500, detail="Storage not available")
    resp = requests.put(
        f"{STORAGE_URL}/objects/{path}",
        headers={"X-Storage-Key": key, "Content-Type": content_type},
        data=data,
        timeout=120
    )
    resp.raise_for_status()
    return resp.json()

def get_object(path: str) -> tuple:
    key = init_storage()
    if not key:
        raise HTTPException(status_code=500, detail="Storage not available")
    resp = requests.get(
        f"{STORAGE_URL}/objects/{path}",
        headers={"X-Storage-Key": key},
        timeout=60
    )
    resp.raise_for_status()
    return resp.content, resp.headers.get("Content-Type", "application/octet-stream")

# ==================== AUTH ENDPOINTS ====================

async def _find_user_by_login(raw: str):
    candidate = raw.strip()
    lc = candidate.lower()
    if "@" in lc:
        return await db.users.find_one({"email": lc}), lc
    u = await db.users.find_one({"username": lc})
    if u:
        return u, u.get("email", lc).lower()
    return await db.users.find_one({"email": lc}), lc


@api_router.post("/auth/login")
async def login(credentials: AuthLoginBody, response: Response):
    raw_login = credentials.login
    user, email_for_claim = await _find_user_by_login(raw_login)
    if not user or not verify_password(credentials.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Usuario/correo o contraseña incorrectos")

    user_id = str(user["_id"])
    email_claim = user.get("email", email_for_claim)
    access_token = create_access_token(user_id, str(email_claim).lower())
    refresh_token = create_refresh_token(user_id)

    _set_auth_cookies(response, access_token, refresh_token)

    return {
        "id": user_id,
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
        "username": (user.get("username") or "") or "",
        "token": access_token,
    }

@api_router.post("/auth/logout")
async def logout(response: Response):
    response.delete_cookie("access_token", path="/")
    response.delete_cookie("refresh_token", path="/")
    return {"message": "Logged out successfully"}


@api_router.post("/auth/refresh")
async def refresh_session(request: Request, response: Response):
    """Renueva access token usando cookie refresh_token (7 días). Rota el refresh."""
    refresh_token = request.cookies.get("refresh_token")
    if not refresh_token:
        raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
    try:
        payload = jwt.decode(refresh_token, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "refresh":
            raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
        user_id = str(payload.get("sub") or "").strip()
        if not user_id:
            raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
        user = await db.users.find_one({"_id": ObjectId(user_id)})
        if not user:
            raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
        email_claim = str(user.get("email", "")).lower()
        new_access = create_access_token(user_id, email_claim)
        new_refresh = create_refresh_token(user_id)
        _set_auth_cookies(response, new_access, new_refresh)
        return {"token": new_access}
    except HTTPException:
        raise
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)
    except Exception:
        logger.exception("Auth refresh: error inesperado")
        raise HTTPException(status_code=401, detail=SESSION_EXPIRED_MSG)


@api_router.get("/auth/me")
async def get_me(request: Request):
    user = await get_current_user(request)
    return user

# ==================== PRODUCTS ENDPOINTS ====================

@api_router.get("/products", response_model=List[ProductResponse])
async def get_products(active_only: bool = True):
    query = {"is_active": True} if active_only else {}
    products = await db.products.find(query, {"_id": 0}).to_list(100)
    return products

@api_router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(product_id: str):
    product = await db.products.find_one({"id": product_id}, {"_id": 0})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

@api_router.post("/admin/products", response_model=ProductResponse)
async def create_product(product: ProductCreate, request: Request):
    await require_admin(request)
    product_dict = product.model_dump()
    product_dict["id"] = str(uuid.uuid4())
    product_dict["image_url"] = None
    product_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.products.insert_one(product_dict.copy())
    return ProductResponse(**product_dict)

@api_router.put("/admin/products/{product_id}", response_model=ProductResponse)
async def update_product(product_id: str, product: ProductUpdate, request: Request):
    await require_admin(request)
    update_data = {k: v for k, v in product.model_dump().items() if v is not None}
    if not update_data:
        raise HTTPException(status_code=400, detail="No data to update")
    result = await db.products.update_one({"id": product_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Product not found")
    updated = await db.products.find_one({"id": product_id}, {"_id": 0})
    return ProductResponse(**updated)

@api_router.delete("/admin/products/{product_id}")
async def delete_product(product_id: str, request: Request):
    await require_admin(request)
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    _unlink_local_product_image(product.get("image_url"))
    await db.products.delete_one({"id": product_id})
    return {"message": "Product deleted"}

@api_router.post("/admin/products/{product_id}/image")
async def upload_product_image(product_id: str, request: Request, file: UploadFile = File(...)):
    await require_admin(request)
    product = await db.products.find_one({"id": product_id})
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")

    ext = _normalize_upload_image_extension(file.filename, file.content_type)
    data = await _read_validated_image_bytes(file)

    _ensure_product_images_dir()
    _unlink_local_product_image(product.get("image_url"))

    stored_name = f"{product_id}_{uuid.uuid4().hex[:12]}.{ext}"
    dest = PRODUCT_IMAGES_DIR / stored_name
    _write_uploaded_image(dest, data)

    image_url = f"/api/product-images/{stored_name}"
    await db.products.update_one({"id": product_id}, {"$set": {"image_url": image_url}})
    return {"image_url": image_url}

# ==================== APPOINTMENTS ENDPOINTS ====================

@api_router.post("/admin/expo-push-token")
async def admin_expo_push_token_register(body: AdminExpoPushTokenBody, request: Request):
    """Registra o elimina el token Expo Push del dispositivo (app admin: avisos con app cerrada)."""
    user = await require_admin(request)
    t = body.expo_push_token.strip()
    if body.unregister:
        res = await db.admin_expo_push_tokens.delete_one({"expo_push_token": t, "user_id": user["id"]})
        logger.info("Expo push token dado de baja user_id=%s removed=%s", user["id"], res.deleted_count)
        return {"ok": True, "unregister": True}
    if not t.startswith("ExponentPushToken["):
        raise HTTPException(
            status_code=400,
            detail="expo_push_token inválido (se esperaba ExponentPushToken[…])",
        )
    now_iso = datetime.now(timezone.utc).isoformat()
    set_doc: Dict[str, object] = {"user_id": user["id"], "updated_at": now_iso}
    if body.expo_owner is not None:
        set_doc["expo_owner"] = body.expo_owner
    await db.admin_expo_push_tokens.update_one(
        {"expo_push_token": t},
        {"$set": set_doc},
        upsert=True,
    )
    logger.info("Expo push token registrado user_id=%s owner=%s (longitud token=%s)", user["id"], body.expo_owner, len(t))
    return {"ok": True}


@api_router.post("/admin/super/cleanup-expo-push-tokens")
async def super_admin_cleanup_expo_push_tokens(body: ExpoPushTokensCleanupBody, request: Request):
    """
    Borra documentos en `admin_expo_push_tokens`.

    - `foreign_tagged`: quita solo entradas con `expo_owner` distinto de `podoclinicam` (p. ej. cuenta Expo antigua).
    - `keep_only_podoclinicam`: deja solo documentos con expo_owner igual a podoclinicam (borra sin campo y otros;
      pide frase de confirmación). Tras desplegar la app que envía expo_owner, haz que los admins abran la app
      y luego ejecuta este modo si quieres vaciar tokens huérfanos.

    Mongosh equivalente (keep only): db.admin_expo_push_tokens.deleteMany({ expo_owner: { $ne: 'podoclinicam' } })
    """
    me = await require_super_admin(request)
    mode = (body.mode or "").strip()
    if mode == "foreign_tagged":
        res = await db.admin_expo_push_tokens.delete_many(
            {"$and": [{"expo_owner": {"$exists": True}}, {"expo_owner": {"$nin": [None, "", "podoclinicam"]}}]}
        )
        n = int(res.deleted_count)
        logger.warning("cleanup-expo-push-tokens foreign_tagged: eliminados %s (super_admin=%s)", n, me.get("email"))
        return {"ok": True, "mode": mode, "deleted_count": n}
    if mode == "keep_only_podoclinicam":
        got = (body.confirm_phrase or "").strip()
        if got != _EXPO_PUSH_CLEANUP_CONFIRM_KEEP_ONLY:
            raise HTTPException(
                status_code=400,
                detail=f"Frase incorrecta. Envía confirm_phrase exactamente: {_EXPO_PUSH_CLEANUP_CONFIRM_KEEP_ONLY}",
            )
        res = await db.admin_expo_push_tokens.delete_many({"expo_owner": {"$ne": "podoclinicam"}})
        n = int(res.deleted_count)
        logger.warning("cleanup-expo-push-tokens keep_only_podoclinicam: eliminados %s (super_admin=%s)", n, me.get("email"))
        return {"ok": True, "mode": mode, "deleted_count": n}
    raise HTTPException(status_code=400, detail="mode debe ser foreign_tagged o keep_only_podoclinicam")


@api_router.get("/appointments", response_model=List[AppointmentResponse])
async def get_appointments(request: Request, status: Optional[str] = None):
    await require_admin(request)
    query = {}
    if status:
        query["status"] = status
    appointments = await db.appointments.find(query, {"_id": 0}).sort([("date", 1), ("time", 1)]).to_list(500)
    settings = await _get_runtime_settings()
    cache: dict = {}
    out = []
    for appt in appointments:
        enriched = await _enrich_appointment_booking_fields_async(appt, settings, cache)
        out.append(AppointmentResponse(**enriched))
    return out

@api_router.post("/appointments", response_model=AppointmentResponse)
async def create_appointment(appointment: AppointmentCreate):
    settings = await _get_runtime_settings()
    await _reject_booking_if_phone_blocked(appointment.patient_phone, settings)
    req_time = _normalize_appointment_time(appointment.time)
    if not req_time:
        raise HTTPException(status_code=400, detail="Hora inválida")
    _reject_if_appointment_slot_not_in_future(appointment.date, req_time)
    await _reject_if_slot_not_in_schedule(appointment.date, req_time, kind="standard")
    booked = await db.appointments.find(
        {
            "status": {"$nin": ["cancelled", "completed", "no_show"]},
            **_appointment_date_query(appointment.date),
        },
        {"time": 1, "appointment_kind": 1},
    ).to_list(200)
    clash = _slot_clash_detail_for_new_booking(
        booked, req_time, new_kind="standard"
    )
    if clash:
        raise HTTPException(status_code=400, detail=clash)

    config_exc = await db.schedule_config.find_one({}, {"_id": 0}) or ScheduleConfigBase().model_dump()
    await _assert_slot_not_blocked_by_exception(
        appointment.date, appointment.time, config_exc, kind="standard"
    )

    appt_dict = appointment.model_dump()
    appt_dict["patient_email"] = str(appt_dict.get("patient_email") or "").strip()
    appt_dict["id"] = str(uuid.uuid4())
    appt_dict["status"] = "pending"
    appt_dict["booking_source"] = "web"
    appt_dict["appointment_kind"] = "standard"
    appt_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    event_id = await _sync_appointment_to_google_calendar(appt_dict)
    if event_id:
        appt_dict["google_calendar_event_id"] = event_id
    await db.appointments.insert_one(appt_dict.copy())
    _schedule_expo_notify_new_pending(
        str(appt_dict["id"]),
        str(appt_dict.get("patient_name") or "Paciente"),
        str(appt_dict.get("booking_source") or "web"),
    )
    return AppointmentResponse(**appt_dict)


@api_router.post("/internal/whatsapp-appointments", response_model=AppointmentResponse)
async def internal_sync_whatsapp_appointment(
    payload: InternalWhatsAppAppointmentCreate, request: Request
):
    """
    El worker whatsapp-qr-bridge llama aquí después de crear un evento en Google Calendar.
    Crea una cita o revisión *pending* en Mongo (origen whatsapp), como las solicitudes web:
    el admin las confirma en el panel y se notifica al paciente por WhatsApp cuando corresponde.
    Mismos días de actividad que el horario del admin (incl. sábado y domingo si están configurados).
    """
    if not PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Sync interno desactivado: define PODOCLINIC_INTERNAL_SYNC_TOKEN",
        )
    token_hdr = (request.headers.get("X-Internal-Sync-Token") or "").strip()
    if token_hdr != PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Token inválido")

    gid = str(payload.google_calendar_event_id or "").strip()
    if gid:
        existing = await db.appointments.find_one({"google_calendar_event_id": gid}, {"_id": 0})
        if existing:
            return AppointmentResponse(**existing)

    phone_digits = "".join(ch for ch in str(payload.patient_phone) if ch.isdigit())
    if len(phone_digits) < 10:
        raise HTTPException(status_code=400, detail="Teléfono inválido (se esperan ≥10 dígitos)")

    settings = await _get_runtime_settings()
    await _reject_booking_if_phone_blocked(payload.patient_phone, settings)

    req_time = _normalize_appointment_time(payload.time)
    if not req_time:
        raise HTTPException(status_code=400, detail="Hora inválida")
    date_key = str(payload.date or "").strip()[:10]
    _reject_if_appointment_slot_not_in_future(date_key, req_time)
    kind = str(payload.appointment_kind or "standard").strip().lower()
    if kind not in APPOINTMENT_KINDS:
        kind = "standard"
    await _reject_if_slot_not_in_schedule(date_key, req_time, kind=kind)

    booked = await db.appointments.find(
        {
            "status": {"$nin": ["cancelled", "completed", "no_show"]},
            **_appointment_date_query(date_key),
        },
        {"time": 1, "appointment_kind": 1},
    ).to_list(200)
    clash = _slot_clash_detail_for_new_booking(booked, req_time, new_kind=kind)
    if clash:
        raise HTTPException(status_code=400, detail=clash)

    config_exc = await db.schedule_config.find_one({}, {"_id": 0}) or ScheduleConfigBase().model_dump()
    await _assert_slot_not_blocked_by_exception(date_key, req_time, config_exc, kind=kind)

    appt_dict = {
        "patient_name": str(payload.patient_name).strip()[:240],
        "patient_age": int(payload.patient_age),
        "patient_phone": phone_digits[-20:],
        "patient_email": str(payload.patient_email or "").strip()
        if payload.patient_email
        else "",
        "date": date_key,
        "time": req_time,
        "reason": str(payload.reason or "").strip()[:1500],
        "notes": str(payload.notes or "").strip()[:2500],
        "id": str(uuid.uuid4()),
        "status": "pending",
        "booking_source": "whatsapp",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "appointment_kind": kind,
    }
    if gid:
        appt_dict["google_calendar_event_id"] = gid

    await db.appointments.insert_one(appt_dict.copy())
    _schedule_expo_notify_new_pending(
        str(appt_dict["id"]),
        str(appt_dict.get("patient_name") or "Paciente"),
        str(appt_dict.get("booking_source") or "whatsapp"),
    )
    logger.info(
        "Cita WhatsApp sincronizada en BD id=%s event=%s", appt_dict["id"], gid or "(sin gid)"
    )
    return AppointmentResponse(**appt_dict)


@api_router.post("/internal/whatsapp-appointments/cancel-by-google-event")
async def internal_cancel_whatsapp_appointment_by_google_event(
    payload: InternalWhatsAppAppointmentCancelByGoogle,
    request: Request,
):
    """
    Marca como cancelada la cita en Mongo cuyo `google_calendar_event_id` coincide.
    El worker suele borrar el evento en Google antes; aquí el borrado es idempotente.
    """
    if not PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Sync interno desactivado: define PODOCLINIC_INTERNAL_SYNC_TOKEN",
        )
    token_hdr = (request.headers.get("X-Internal-Sync-Token") or "").strip()
    if token_hdr != PODOCLINIC_INTERNAL_SYNC_TOKEN:
        raise HTTPException(status_code=403, detail="Token inválido")

    gid = str(payload.google_calendar_event_id or "").strip()
    if not gid:
        raise HTTPException(status_code=400, detail="Falta google_calendar_event_id")

    appt = await db.appointments.find_one({"google_calendar_event_id": gid}, {"_id": 0})
    if not appt:
        return {"ok": True, "updated": False, "detail": "not_found"}

    if str(appt.get("status") or "") == "cancelled":
        return {"ok": True, "updated": False, "detail": "already_cancelled"}

    aid = str(appt.get("id") or "")
    await db.appointments.update_one(
        {"id": aid},
        {"$set": {"status": "cancelled"}},
    )
    await _delete_appointment_in_google_calendar(gid)
    await _clear_whatsapp_worker_booking_cache_for_appointment(appt)
    logger.info(
        "Cita WhatsApp cancelada por sync interno id=%s event=%s",
        aid,
        gid[:32],
    )
    return {"ok": True, "updated": True, "appointment_id": aid}


async def _appointment_busy_duration_minutes(appt: dict) -> int:
    """Duración ocupada de una cita (misma lógica que el listado de calendario)."""
    appt_kind = str(appt.get("appointment_kind") or "standard").strip().lower()
    if appt_kind == "review":
        return 15
    if appt_kind == "urgent":
        try:
            sched_cfg = await db.schedule_config.find_one(
                {}, {"_id": 0, "urgent_appointment_duration": 1}
            )
            return max(5, int((sched_cfg or {}).get("urgent_appointment_duration") or 30))
        except (TypeError, ValueError):
            return 30
    return CALENDAR_EVENT_DURATION_MINUTES


@api_router.get("/internal/wa-ai-config")
async def internal_wa_ai_config(request: Request):
    """Config de la recepción con IA para el worker WhatsApp (incluye API key real; por eso es interno)."""
    _require_internal_sync_token(request)
    s = await _get_runtime_settings()
    return {
        "enabled": bool(s.get("wa_ai_enabled")),
        "base_url": str(s.get("wa_ai_base_url") or ""),
        "model": str(s.get("wa_ai_model") or ""),
        "api_key": str(s.get("wa_ai_api_key") or ""),
        "business_context": str(s.get("wa_ai_business_context") or ""),
        "allow_same_day_standard": bool(s.get("wa_allow_same_day_standard")),
    }


@api_router.get("/internal/whatsapp-appointments/upcoming")
async def internal_whatsapp_upcoming_appointments(
    request: Request,
    phone_digits: str = Query("", max_length=20),
    phone: str = Query("", max_length=40),
    horizon_days: int = Query(120, ge=1, le=365),
):
    """Citas futuras del paciente (por teléfono) para consultar/cancelar vía WhatsApp IA."""
    _require_internal_sync_token(request)
    digits = _phone_digits_10(phone_digits.strip() or phone.strip())
    if not digits:
        return {"appointments": [], "phone_digits_10": ""}

    cal = _calendar_tzinfo()
    now_local = datetime.now(cal)
    today_key = now_local.strftime("%Y-%m-%d")
    end_day = (now_local.date() + timedelta(days=horizon_days)).isoformat()
    phone_match = {
        "$or": [
            {"patient_phone": {"$regex": re.escape(digits)}},
            {"patient_phone": digits},
        ]
    }
    rows = await db.appointments.find(
        {
            "status": {"$nin": ["cancelled", "completed", "no_show"]},
            "date": {"$gte": today_key, "$lte": end_day},
            **phone_match,
        },
        {"_id": 0},
    ).to_list(200)
    out: list[dict] = []
    for appt in rows:
        time_norm = _normalize_appointment_time(appt.get("time"))
        date_key = str(appt.get("date") or "")[:10]
        if not time_norm or not date_key:
            continue
        try:
            start_local = datetime.strptime(f"{date_key} {time_norm}", "%Y-%m-%d %H:%M")
        except ValueError:
            continue
        start_local = start_local.replace(tzinfo=cal)
        if start_local < now_local - timedelta(minutes=2):
            continue
        dur = await _appointment_busy_duration_minutes(appt)
        end_local = start_local + timedelta(minutes=dur)
        pname = str(appt.get("patient_name") or "Paciente")[:240]
        reason = str(appt.get("reason") or "")[:500]
        appt_kind = str(appt.get("appointment_kind") or "standard").strip().lower()
        if appt_kind == "review":
            summary = f"Revisión — {pname}"
        elif appt_kind == "urgent":
            summary = f"Cita urgente — {pname}"
        else:
            summary = f"Cita — {pname} — {reason[:80]}"
        out.append(
            {
                "id": str(appt.get("id") or ""),
                "summary": summary,
                "start_at": start_local.astimezone(timezone.utc).isoformat(),
                "end_at": end_local.astimezone(timezone.utc).isoformat(),
                "description": str(appt.get("notes") or "")[:8000],
                "patient_name": pname,
                "reason": reason,
                "appointment_kind": appt_kind,
            }
        )
    out.sort(key=lambda x: x.get("start_at", ""))
    return {"appointments": out, "phone_digits_10": digits}


@api_router.post("/internal/whatsapp-appointments/cancel-by-id")
async def internal_cancel_whatsapp_appointment_by_id(
    payload: InternalWhatsAppAppointmentCancelById,
    request: Request,
):
    """Marca como cancelada la cita en Mongo por id (worker WhatsApp / IA)."""
    _require_internal_sync_token(request)

    aid = str(payload.appointment_id or "").strip()
    if not aid:
        raise HTTPException(status_code=400, detail="Falta appointment_id")

    appt = await db.appointments.find_one({"id": aid}, {"_id": 0})
    if not appt:
        return {"ok": True, "updated": False, "detail": "not_found"}

    if str(appt.get("status") or "") == "cancelled":
        return {"ok": True, "updated": False, "detail": "already_cancelled"}

    await db.appointments.update_one({"id": aid}, {"$set": {"status": "cancelled"}})
    gid = str(appt.get("google_calendar_event_id") or "").strip()
    if gid:
        await _delete_appointment_in_google_calendar(gid)
    await _clear_whatsapp_worker_booking_cache_for_appointment(appt)
    logger.info("Cita WhatsApp cancelada por id id=%s", aid)
    return {"ok": True, "updated": True, "appointment_id": aid}


@api_router.get("/internal/whatsapp-pending-attendance")
async def internal_whatsapp_pending_attendance(
    request: Request,
    phone_digits: str = Query("", max_length=20),
    phone: str = Query("", max_length=40),
):
    """Citas de hoy con recordatorio matutino enviado y sin confirmación de asistencia."""
    _require_internal_sync_token(request)
    digits = _phone_digits_10(phone_digits.strip() or phone.strip())
    if not digits:
        return {"pending": False, "appointments": [], "phone_digits_10": ""}
    today_local = datetime.now(timezone.utc).astimezone(_calendar_tzinfo()).date().isoformat()
    pending = await _find_pending_daily_attendance_appts(digits, today_local)
    items = [
        {
            "id": str(a.get("id") or ""),
            "patient_name": str(a.get("patient_name") or ""),
            "date": str(a.get("date") or ""),
            "time": _normalize_appointment_time(a.get("time")) or str(a.get("time") or ""),
        }
        for a in pending
    ]
    return {
        "pending": bool(items),
        "appointments": items,
        "phone_digits_10": digits,
        "date": today_local,
    }


@api_router.post("/internal/whatsapp-confirm-attendance")
async def internal_whatsapp_confirm_attendance(
    payload: WhatsappConfirmAttendanceBody,
    request: Request,
):
    """Confirma asistencia por respuesta de WhatsApp (1, SÍ, confirmo, etc.)."""
    _require_internal_sync_token(request)
    digits = _phone_digits_10(payload.phone_digits)
    if not digits:
        raise HTTPException(status_code=400, detail="Teléfono inválido")
    today_local = datetime.now(timezone.utc).astimezone(_calendar_tzinfo()).date().isoformat()
    pending = await _find_pending_daily_attendance_appts(digits, today_local)
    if not pending:
        return {
            "ok": False,
            "confirmed": False,
            "detail": "no_pending",
            "reply_message": "",
        }
    if not _is_attendance_confirm_text(payload.text):
        return {
            "ok": True,
            "confirmed": False,
            "detail": "invalid_text",
            "reply_message": (
                "Para confirmar tu asistencia de hoy responde *1* o *SÍ* por este chat."
            ),
        }
    now_iso = datetime.now(timezone.utc).isoformat()
    ids: List[str] = []
    for appt in pending:
        aid = str(appt.get("id") or "")
        if not aid:
            continue
        await db.appointments.update_one(
            {"id": aid},
            {"$set": {"daily_attendance_confirmed_at": now_iso}},
        )
        ids.append(aid)
    names = ", ".join(
        {str(a.get("patient_name") or "Paciente").strip() for a in pending if a.get("patient_name")}
    )[:120]
    times = ", ".join(
        sorted(
            {
                _normalize_appointment_time(a.get("time")) or str(a.get("time") or "")
                for a in pending
            }
        )
    )[:80]
    reply = (
        f"🌸 Gracias{', ' + names if names else ''}. Tu asistencia quedó confirmada "
        f"para hoy ({times}). Te esperamos en PodoclinicAM 👣"
    )
    logger.info(
        "Asistencia confirmada por WhatsApp tel=%s citas=%s",
        digits,
        len(ids),
    )
    return {
        "ok": True,
        "confirmed": True,
        "appointment_ids": ids,
        "reply_message": reply,
    }


@api_router.post("/admin/appointments", response_model=AppointmentResponse)
async def create_appointment_admin(appointment: AppointmentCreate, request: Request):
    await require_admin(request)
    req_time = _normalize_appointment_time(appointment.time)
    if not req_time:
        raise HTTPException(status_code=400, detail="Hora inválida")
    _reject_if_appointment_slot_not_in_future(appointment.date, req_time)
    await _reject_if_slot_not_in_schedule(appointment.date, req_time, kind="standard")
    booked = await db.appointments.find(
        {
            "status": {"$nin": ["cancelled", "completed", "no_show"]},
            **_appointment_date_query(appointment.date),
        },
        {"time": 1, "appointment_kind": 1},
    ).to_list(200)
    clash = _slot_clash_detail_for_new_booking(
        booked, req_time, new_kind="standard"
    )
    if clash:
        raise HTTPException(status_code=400, detail=clash)

    config_exc = await db.schedule_config.find_one({}, {"_id": 0}) or ScheduleConfigBase().model_dump()
    await _assert_slot_not_blocked_by_exception(
        appointment.date, appointment.time, config_exc, kind="standard"
    )

    appt_dict = appointment.model_dump()
    appt_dict["patient_email"] = str(appt_dict.get("patient_email") or "").strip()
    appt_dict["id"] = str(uuid.uuid4())
    appt_dict["status"] = "confirmed"
    appt_dict["booking_source"] = "admin"
    appt_dict["appointment_kind"] = "standard"
    appt_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    event_id = await _sync_appointment_to_google_calendar(appt_dict)
    if event_id:
        appt_dict["google_calendar_event_id"] = event_id
    await db.appointments.insert_one(appt_dict.copy())
    await _notify_appointment_confirmed_whatsapp(appt_dict)
    return AppointmentResponse(**appt_dict)


@api_router.delete("/admin/appointments/{appointment_id}")
async def delete_appointment_admin(appointment_id: str, request: Request):
    """Solo super_admin: borra cita sin notificar al paciente (operación silenciosa)."""
    await require_super_admin(request)
    current = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Cita no encontrada")

    await _delete_appointment_in_google_calendar(current.get("google_calendar_event_id"))
    if str(current.get("booking_source") or "") == "whatsapp":
        await _clear_whatsapp_worker_booking_cache_for_appointment(current)

    result = await db.appointments.delete_one({"id": appointment_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Cita no encontrada")

    return {
        "ok": True,
        "deleted": True,
        "appointment_id": appointment_id,
        "google_calendar_event_deleted": bool(current.get("google_calendar_event_id")),
        "notified_patient": False,
    }

@api_router.post("/admin/appointments/{appointment_id}/mark-no-show", response_model=AppointmentResponse)
async def mark_appointment_no_show(appointment_id: str, request: Request):
    user = await require_admin(request)
    current = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    st = str(current.get("status") or "")
    if st == "no_show":
        raise HTTPException(status_code=400, detail="La cita ya esta marcada como inasistencia")
    if st in ("cancelled", "completed"):
        raise HTTPException(
            status_code=400,
            detail="No se puede marcar inasistencia en una cita cancelada o completada",
        )
    now = datetime.now(timezone.utc).isoformat()
    marked_by = str(user.get("email") or user.get("id") or "")
    await db.appointments.update_one(
        {"id": appointment_id},
        {
            "$set": {
                "status": "no_show",
                "no_show_marked_at": now,
                "no_show_marked_by": marked_by,
            }
        },
    )
    phone_d = _phone_digits_10(str(current.get("patient_phone") or ""))
    if phone_d:
        await _increment_no_show_count(phone_d)
    updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    await _delete_appointment_in_google_calendar(updated.get("google_calendar_event_id"))
    await _clear_whatsapp_worker_booking_cache_for_appointment(updated)
    settings = await _get_runtime_settings()
    cache: dict = {}
    enriched = await _enrich_appointment_booking_fields_async(updated, settings, cache)
    return AppointmentResponse(**enriched)


@api_router.post(
    "/admin/appointments/{appointment_id}/restore-after-attendance-cancel",
    response_model=AppointmentResponse,
)
async def restore_appointment_after_attendance_cancel(appointment_id: str, request: Request):
    """Reactiva una cita cancelada automáticamente por no confirmar asistencia matutina."""
    await require_admin(request)
    current = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    if str(current.get("status") or "") != "cancelled":
        raise HTTPException(status_code=400, detail="La cita no está cancelada")
    if str(current.get("cancel_reason") or "") != "no_attendance_confirmation":
        raise HTTPException(
            status_code=400,
            detail="Solo aplica a citas canceladas por falta de confirmación de asistencia",
        )
    now = datetime.now(timezone.utc).isoformat()
    await db.appointments.update_one(
        {"id": appointment_id},
        {
            "$set": {"status": "confirmed", "confirmed_at": now},
            "$unset": {
                "cancelled_at": "",
                "cancel_reason": "",
                "daily_attendance_auto_cancelled_at": "",
                "daily_attendance_exempt": "",
            },
        },
    )
    phone_d = _phone_digits_10(str(current.get("patient_phone") or ""))
    if phone_d:
        await _decrement_cancel_count(phone_d)
    updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not updated:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    event_id = await _sync_appointment_to_google_calendar(updated)
    if event_id:
        await db.appointments.update_one(
            {"id": appointment_id},
            {"$set": {"google_calendar_event_id": event_id}},
        )
        updated["google_calendar_event_id"] = event_id
    logger.info("Cita %s restaurada tras cancelación por asistencia", appointment_id)
    return AppointmentResponse(**updated)


@api_router.get("/admin/booking-phone-stats", response_model=List[BookingPhoneStatsEntry])
async def admin_list_booking_phone_stats(
    request: Request,
    min_count: int = Query(1, ge=0, le=50),
    at_limit_only: bool = Query(False),
):
    """Teléfonos con inasistencias acumuladas (para desbloqueo manual en Ajustes)."""
    await require_admin(request)
    settings = await _get_runtime_settings()
    limit = max(1, int(settings.get("no_show_max_before_block") or DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK))
    bl_set = set(_wa_phone_blacklist_digits(settings))
    q: dict = {"no_show_count": {"$gte": min_count}}
    if at_limit_only:
        q["no_show_count"] = {"$gte": limit}
    cursor = db.booking_phone_stats.find(q, {"_id": 0}).sort(
        [("no_show_count", -1), ("updated_at", -1)]
    )
    rows: list[BookingPhoneStatsEntry] = []
    async for doc in cursor:
        phone = str(doc.get("phone_digits_10") or "").strip()
        if not phone:
            continue
        ns = max(0, int(doc.get("no_show_count") or 0))
        flag = _booking_flag_for_phone(ns, settings)
        rows.append(
            BookingPhoneStatsEntry(
                phone_digits_10=phone,
                no_show_count=ns,
                cancel_count=max(0, int(doc.get("cancel_count") or 0)),
                updated_at=str(doc.get("updated_at") or "") or None,
                booking_flag=str(flag.get("booking_flag") or "ok"),
                in_wa_blacklist=phone in bl_set,
            )
        )
    return rows


@api_router.post("/admin/booking-phone-stats/reset-no-show")
async def admin_reset_phone_no_show_count(body: ResetPhoneNoShowBody, request: Request):
    """Pone a 0 las inasistencias acumuladas de un teléfono (desbloquea agenda web/WhatsApp)."""
    await require_admin(request)
    digits = _phone_digits_10(body.phone)
    if not digits:
        raise HTTPException(status_code=400, detail="Teléfono inválido (se esperan al menos 10 dígitos)")
    await db.booking_phone_stats.delete_one({"phone_digits_10": digits})
    return {
        "ok": True,
        "phone_digits_10": digits,
        "no_show_count": 0,
        "message": "Contador de inasistencias reiniciado para este teléfono.",
    }


@api_router.put("/admin/appointments/{appointment_id}", response_model=AppointmentResponse)
async def update_appointment(appointment_id: str, update: AppointmentUpdate, request: Request):
    await require_admin(request)
    raw = update.model_dump(exclude_unset=True)
    cancel_whatsapp_message = raw.pop("cancel_whatsapp_message", None)
    update_data = {k: v for k, v in raw.items() if v is not None}
    if update_data.get("status") == "no_show":
        raise HTTPException(
            status_code=400,
            detail="Use POST /admin/appointments/{id}/mark-no-show para registrar inasistencia",
        )
    current = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not current:
        raise HTTPException(status_code=404, detail="Appointment not found")
    prev_status = str(current.get("status") or "")
    if update_data:
        await db.appointments.update_one({"id": appointment_id}, {"$set": update_data})
    updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not updated:
        raise HTTPException(status_code=404, detail="Appointment not found")

    if updated.get("status") in ("cancelled", "no_show"):
        await _delete_appointment_in_google_calendar(updated.get("google_calendar_event_id"))
        if str(updated.get("booking_source") or "") == "whatsapp":
            await _clear_whatsapp_worker_booking_cache_for_appointment(updated)
    else:
        event_id = await _sync_appointment_to_google_calendar(updated)
        if event_id and event_id != updated.get("google_calendar_event_id"):
            await db.appointments.update_one(
                {"id": appointment_id},
                {"$set": {"google_calendar_event_id": event_id}},
            )
            updated["google_calendar_event_id"] = event_id

    new_status = str(updated.get("status") or "")
    if new_status == "confirmed" and prev_status != "confirmed":
        logger.info(
            "Cita %s pasó a confirmada (antes=%s); enviando WhatsApp al paciente si hay teléfono y puente.",
            appointment_id,
            prev_status or "(vacío)",
        )
        settings_rt = await _get_runtime_settings()
        now_local = datetime.now(timezone.utc).astimezone(_calendar_tzinfo())
        today_local = now_local.date().isoformat()
        appt_date = str(updated.get("date") or "").strip()[:10]
        confirm_patch: dict[str, Any] = {
            "confirmed_at": datetime.now(timezone.utc).isoformat(),
        }
        if appt_date == today_local and _is_past_daily_reminder_window(settings_rt, now_local):
            confirm_patch["daily_attendance_exempt"] = True
            await db.appointments.update_one(
                {"id": appointment_id},
                {
                    "$set": confirm_patch,
                    "$unset": {
                        "daily_reminder_sent_on": "",
                        "daily_attendance_deadline_at": "",
                        "daily_attendance_confirmed_at": "",
                        "daily_attendance_auto_cancelled_at": "",
                    },
                },
            )
            updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0}) or updated
        else:
            await db.appointments.update_one(
                {"id": appointment_id},
                {"$set": confirm_patch},
            )
            updated = await db.appointments.find_one({"id": appointment_id}, {"_id": 0}) or updated
        await _notify_appointment_confirmed_whatsapp(updated)

    if new_status == "cancelled":
        cm = str(cancel_whatsapp_message or "").strip()
        if cm:
            await _notify_appointment_cancelled_whatsapp(updated, cm)

    return AppointmentResponse(**updated)

@api_router.get("/admin/calendar-events")
async def get_admin_calendar_events(
    request: Request,
    start_at: str = Query(
        ...,
        description="Inicio del rango (RFC3339, típ. UTC). Las citas en BD se filtran por fecha calendario en CALENDAR_TIMEZONE.",
    ),
    end_at: str = Query(
        ...,
        description="Fin del rango (RFC3339, típ. UTC). Cada evento devuelve start_at/end_at en UTC.",
    ),
):
    await require_admin(request)
    try:
        start_dt = _parse_google_datetime(start_at).astimezone(timezone.utc)
        end_dt = _parse_google_datetime(end_at).astimezone(timezone.utc)
    except Exception:
        raise HTTPException(status_code=400, detail="Rango de fechas inválido")
    if end_dt <= start_dt:
        raise HTTPException(status_code=400, detail="El rango debe tener fin mayor al inicio")

    # Las citas en Mongo guardan `date` como calendario local del consultorio (CALENDAR_TIMEZONE),
    # no como día UTC del instante del rango — acotar por fecha en esa zona.
    cal = _calendar_tzinfo()
    start_day = start_dt.astimezone(cal).strftime("%Y-%m-%d")
    end_day = end_dt.astimezone(cal).strftime("%Y-%m-%d")

    db_appointments = await db.appointments.find(
        {
            "status": {"$nin": ["cancelled", "completed", "no_show"]},
            "date": {"$gte": start_day, "$lte": end_day},
        },
        {"_id": 0},
    ).to_list(1000)

    settings = await _get_runtime_settings()
    booking_cache: dict = {}
    db_items = []
    db_google_ids = set()
    calendar_tz = _calendar_tzinfo()
    for appt in db_appointments:
        time_norm = _normalize_appointment_time(appt.get("time"))
        if not time_norm:
            continue
        try:
            start_local = datetime.strptime(
                f"{str(appt.get('date', ''))[:10]} {time_norm}",
                "%Y-%m-%d %H:%M",
            )
        except ValueError:
            continue
        appt_kind = str(appt.get("appointment_kind") or "standard").strip().lower()
        if appt_kind not in APPOINTMENT_KINDS:
            appt_kind = "standard"
        if appt_kind == "review":
            dur_min = 15
        elif appt_kind == "urgent":
            try:
                sched_cfg = await db.schedule_config.find_one({}, {"_id": 0, "urgent_appointment_duration": 1})
                dur_min = max(5, int((sched_cfg or {}).get("urgent_appointment_duration") or 30))
            except (TypeError, ValueError):
                dur_min = 30
        else:
            dur_min = CALENDAR_EVENT_DURATION_MINUTES
        end_local = start_local + timedelta(minutes=dur_min)
        pname = appt.get("patient_name", "Paciente")
        if appt_kind == "review":
            title = f"Revisión - {pname}"
        elif appt_kind == "urgent":
            title = f"Cita urgente - {pname}"
        else:
            title = f"Cita - {pname}"
        appt_enriched = await _enrich_appointment_booking_fields_async(
            appt, settings, booking_cache
        )
        db_items.append(
            {
                "id": appt.get("id"),
                "source": "db",
                "title": title,
                "description": appt.get("reason", "") or "",
                "status": appt.get("status", "pending"),
                "start_at": start_local.replace(tzinfo=calendar_tz).astimezone(timezone.utc).isoformat(),
                "end_at": end_local.replace(tzinfo=calendar_tz).astimezone(timezone.utc).isoformat(),
                "appointment": appt_enriched,
                "appointment_kind": appt_kind,
                "booking_flag": appt_enriched.get("booking_flag"),
                "booking_no_show_count": appt_enriched.get("booking_no_show_count"),
            }
        )
        if appt.get("google_calendar_event_id"):
            db_google_ids.add(str(appt["google_calendar_event_id"]))

    # Citas completadas/canceladas en el rango: no deben seguir apareciendo (ni su duplicado en Google).
    closed_rows = await db.appointments.find(
        {
            "status": {"$in": ["cancelled", "completed", "no_show"]},
            "date": {"$gte": start_day, "$lte": end_day},
        },
        {"_id": 0, "id": 1, "google_calendar_event_id": 1},
    ).to_list(2000)
    done_appt_ids = set()
    for row in closed_rows:
        aid = row.get("id")
        if aid:
            done_appt_ids.add(str(aid))
        gid = row.get("google_calendar_event_id")
        if gid:
            db_google_ids.add(str(gid))

    google_items = await _list_google_calendar_events(start_dt.isoformat(), end_dt.isoformat())

    def _calendar_google_event_visible(item: dict) -> bool:
        if str(item.get("id", "")) in db_google_ids:
            return False
        lid = item.get("linked_appointment_id") or _extract_appointment_id_from_google_event_description(
            str(item.get("description") or "")
        )
        if lid and str(lid) in done_appt_ids:
            return False
        return True

    external_google_items = [item for item in google_items if _calendar_google_event_visible(item)]

    merged = sorted(
        [*db_items, *external_google_items],
        key=lambda x: x.get("start_at", ""),
    )
    return {
        "events": merged,
        "meta": {
            "db_count": len(db_items),
            "google_count": len(google_items),
            "external_google_count": len(external_google_items),
        },
    }


@api_router.get("/appointments/reminder/respond")
async def appointment_reminder_respond(
    appointment_id: str,
    token: str,
    action: str,
):
    action_norm = (action or "").strip().lower()
    if action_norm not in {"confirm", "cancel", "reschedule"}:
        raise HTTPException(status_code=400, detail="Acción inválida")
    appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not appt:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    expected_token = str(appt.get("reminder_token") or "")
    if not expected_token or expected_token != str(token or ""):
        raise HTTPException(status_code=401, detail="Token inválido")

    now_iso = datetime.now(timezone.utc).isoformat()
    update_data = {"reminder_response": action_norm, "reminder_response_at": now_iso}
    message = "Respuesta recibida."
    if action_norm == "confirm":
        if str(appt.get("status") or "").strip().lower() != "confirmed":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Tu cita o revisión aún está pendiente de confirmación por el consultorio. "
                    "Cuando el administrador la confirme, podrás usar el enlace de recordatorio para confirmar tu asistencia."
                ),
            )
        update_data["status"] = "confirmed"
        message = "Gracias, tu asistencia quedó confirmada."
    elif action_norm == "cancel":
        update_data["status"] = "cancelled"
        await _delete_appointment_in_google_calendar(appt.get("google_calendar_event_id"))
        message = "Tu cita fue cancelada correctamente."
    elif action_norm == "reschedule":
        update_data["status"] = "pending"
        notes_prev = str(appt.get("notes") or "").strip()
        mark = f"[{now_iso}] Paciente solicitó reagendar por recordatorio."
        update_data["notes"] = f"{notes_prev}\n{mark}".strip()
        update_data["reschedule_requested_at"] = now_iso
        message = "Recibimos tu solicitud de reagendar. Te contactaremos para nueva fecha y hora."

    await db.appointments.update_one({"id": appointment_id}, {"$set": update_data})
    return HTMLResponse(
        content=(
            "<html><head><meta charset='utf-8'><title>PodoclinicAM</title></head>"
            "<body style='font-family:Arial,sans-serif;padding:24px;'>"
            f"<h2>{message}</h2>"
            "<p>PodoclinicAM</p>"
            "</body></html>"
        )
    )


@api_router.get("/appointments/reminder/manage")
async def appointment_reminder_manage(appointment_id: str, token: str):
    appt = await db.appointments.find_one({"id": appointment_id}, {"_id": 0})
    if not appt:
        raise HTTPException(status_code=404, detail="Cita no encontrada")
    expected_token = str(appt.get("reminder_token") or "")
    if not expected_token or expected_token != str(token or ""):
        raise HTTPException(status_code=401, detail="Token inválido")

    settings = await _get_runtime_settings()
    public_base_url = str(settings.get("public_base_url") or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    confirm_url = _build_reminder_action_url(public_base_url, appointment_id, token, "confirm")
    cancel_url = _build_reminder_action_url(public_base_url, appointment_id, token, "cancel")
    reschedule_url = _build_reminder_action_url(public_base_url, appointment_id, token, "reschedule")
    patient = str(appt.get("patient_name") or "Paciente")
    date = str(appt.get("date") or "")
    time = _normalize_appointment_time(appt.get("time")) or str(appt.get("time") or "")

    html = f"""
<!doctype html>
<html lang="es">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>Gestionar cita - PodoclinicAM</title>
    <style>
      body {{ font-family: Arial, sans-serif; background: #f6f7fb; margin: 0; padding: 24px; }}
      .card {{ max-width: 560px; margin: 0 auto; background: #fff; border-radius: 14px; padding: 20px; box-shadow: 0 8px 24px rgba(0,0,0,.08); }}
      h1 {{ font-size: 22px; margin: 0 0 8px; }}
      p {{ margin: 6px 0; color: #334155; }}
      .actions {{ margin-top: 20px; display: grid; gap: 10px; }}
      .btn {{ display: block; text-align: center; text-decoration: none; padding: 12px 14px; border-radius: 10px; font-weight: 700; }}
      .ok {{ background: #16a34a; color: #fff; }}
      .cancel {{ background: #dc2626; color: #fff; }}
      .move {{ background: #0ea5e9; color: #fff; }}
      .footer {{ margin-top: 14px; font-size: 12px; color: #64748b; }}
    </style>
  </head>
  <body>
    <div class="card">
      <h1>Confirmación de cita</h1>
      <p><strong>Paciente:</strong> {patient}</p>
      <p><strong>Fecha:</strong> {date}</p>
      <p><strong>Hora:</strong> {time}</p>
      <div class="actions">
        <a class="btn ok" href="{confirm_url}">Sí asistiré</a>
        <a class="btn cancel" href="{cancel_url}">No podré asistir (cancelar)</a>
        <a class="btn move" href="{reschedule_url}">No podré asistir (reagendar)</a>
      </div>
      <p class="footer">PodoclinicAM</p>
    </div>
  </body>
</html>
"""
    return HTMLResponse(content=html)

@api_router.get("/available-slots")
async def get_available_slots(date: str, kind: str = Query("standard", max_length=16)):
    raw_config = await db.schedule_config.find_one({}, {"_id": 0})
    config = _schedule_config_from_db(raw_config)

    kind_norm = str(kind or "standard").strip().lower()
    if kind_norm not in APPOINTMENT_KINDS:
        kind_norm = "standard"

    try:
        date_obj = datetime.strptime(str(date).strip()[:10], "%Y-%m-%d")
    except ValueError:
        raise HTTPException(status_code=400, detail="Fecha inválida (use YYYY-MM-DD)")
    date_key = date_obj.strftime("%Y-%m-%d")
    tz = _calendar_tzinfo()
    date_only = date_obj.date()
    today_local = datetime.now(tz).date()
    if date_only < today_local:
        return {"available": False, "reason": "No hay citas en fechas pasadas", "slots": []}

    exceptions = await _get_calendar_exceptions_for_date(date_key)
    if _exceptions_block_entire_day(exceptions):
        reason = str(exceptions[0].get("reason") or "Closed") if exceptions else "Closed"
        return {"available": False, "reason": reason, "slots": []}

    # Check day of week
    day_of_week = date_obj.isoweekday()
    if day_of_week not in config["working_days"]:
        return {"available": False, "reason": "Closed on this day", "slots": []}

    if kind_norm == "urgent":
        slots = _generate_urgent_slots_for_date(config, date_key)
    else:
        slots = _standard_slots_for_date(config, date_key)

    slots = await _apply_calendar_exceptions_to_slots(
        date_key, slots, config, kind=kind_norm
    )

    # Quitar horarios ya reservados (misma fecha, distintos formatos de hora en BD)
    booked = await db.appointments.find(
        {"status": {"$nin": ["cancelled", "completed", "no_show"]}, **_appointment_date_query(date_key)},
        {"time": 1, "appointment_kind": 1},
    ).to_list(200)
    available_slots = []
    for s in slots:
        clash = _slot_clash_detail_for_new_booking(booked, s, new_kind=kind_norm)
        if not clash:
            available_slots.append(s)

    if date_only == today_local:
        now_local = datetime.now(tz)
        available_slots = [
            s
            for s in available_slots
            if datetime.strptime(f"{date_key} {s}", "%Y-%m-%d %H:%M").replace(tzinfo=tz) > now_local
        ]

    return {"available": True, "slots": available_slots, "kind": kind_norm}

# ==================== REVIEWS ENDPOINTS ====================

@api_router.get("/reviews", response_model=List[ReviewResponse])
async def get_reviews(approved_only: bool = True):
    query = {"status": "approved"} if approved_only else {}
    reviews = await db.reviews.find(query, {"_id": 0, "patient_email": 0}).sort("created_at", -1).to_list(100)
    return reviews

@api_router.get("/admin/reviews", response_model=List[ReviewResponse])
async def get_all_reviews(request: Request, status: Optional[str] = None):
    await require_admin(request)
    query = {}
    if status:
        query["status"] = status
    reviews = await db.reviews.find(query, {"_id": 0}).sort("created_at", -1).to_list(100)
    return reviews

@api_router.post("/reviews", response_model=ReviewResponse)
async def create_review(review: ReviewCreate):
    review_dict = review.model_dump()
    review_dict["id"] = str(uuid.uuid4())
    review_dict["status"] = "pending"
    review_dict["created_at"] = datetime.now(timezone.utc).isoformat()
    await db.reviews.insert_one(review_dict.copy())
    response = ReviewResponse(
        id=review_dict["id"],
        patient_name=review_dict["patient_name"],
        rating=review_dict["rating"],
        comment=review_dict["comment"],
        status=review_dict["status"],
        created_at=review_dict["created_at"]
    )
    return response

@api_router.put("/admin/reviews/{review_id}", response_model=ReviewResponse)
async def update_review(review_id: str, update: ReviewUpdate, request: Request):
    await require_admin(request)
    update_data = {k: v for k, v in update.model_dump().items() if v is not None}
    result = await db.reviews.update_one({"id": review_id}, {"$set": update_data})
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    updated = await db.reviews.find_one({"id": review_id}, {"_id": 0})
    return ReviewResponse(
        id=updated["id"],
        patient_name=updated["patient_name"],
        rating=updated["rating"],
        comment=updated["comment"],
        status=updated["status"],
        created_at=updated["created_at"]
    )

@api_router.delete("/admin/reviews/{review_id}")
async def delete_review(review_id: str, request: Request):
    await require_admin(request)
    result = await db.reviews.delete_one({"id": review_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Review not found")
    return {"message": "Review deleted"}

# ==================== SCHEDULE ENDPOINTS ====================

def _schedule_config_from_db(raw: Optional[dict]) -> dict:
    """Normaliza documento Mongo → JSON estable para el panel (días 1–7 como enteros)."""
    merged = ScheduleConfigBase().model_dump()
    if raw:
        for key in merged:
            if key in raw and raw[key] is not None:
                merged[key] = raw[key]
    return ScheduleConfigBase.model_validate(merged).model_dump()


@api_router.get("/schedule")
async def get_schedule():
    raw = await db.schedule_config.find_one({}, {"_id": 0})
    return _schedule_config_from_db(raw)

@api_router.put("/admin/schedule")
async def update_schedule(config: ScheduleConfigBase, request: Request):
    await require_admin(request)
    payload = config.model_dump()
    await db.schedule_config.update_one({}, {"$set": payload}, upsert=True)
    return payload

@api_router.get("/calendar-exceptions")
async def get_calendar_exceptions():
    exceptions = await db.calendar_exceptions.find({}, {"_id": 0}).to_list(100)
    return exceptions

@api_router.post("/admin/calendar-exceptions")
async def create_calendar_exception(exception: CalendarExceptionCreate, request: Request):
    await require_admin(request)
    exc_dict = exception.model_dump()
    exc_dict["id"] = str(uuid.uuid4())
    # insert_one muta el dict añadiendo _id (ObjectId); no devolver ese mismo objeto a JSON.
    await db.calendar_exceptions.insert_one(exc_dict.copy())
    return exc_dict

@api_router.delete("/admin/calendar-exceptions/{exception_id}")
async def delete_calendar_exception(exception_id: str, request: Request):
    await require_admin(request)
    result = await db.calendar_exceptions.delete_one({"id": exception_id})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Exception not found")
    return {"message": "Exception deleted"}

# ==================== CLINIC INFO ENDPOINTS ====================


def _merge_clinic_info(raw: Optional[dict]) -> dict:
    base = ClinicInfo().model_dump()
    if not raw:
        return base
    merged = {**base}
    for k, v in raw.items():
        if k == "_id" or v is None:
            continue
        merged[k] = v
    return ClinicInfo.model_validate(merged).model_dump()


@api_router.get("/clinic-info")
async def get_clinic_info():
    raw = await db.clinic_info.find_one({}, {"_id": 0})
    return _merge_clinic_info(raw)


@api_router.put("/admin/clinic-info")
async def update_clinic_info(info: ClinicInfo, request: Request):
    await require_super_admin(request)
    payload = info.model_dump()
    await db.clinic_info.update_one({}, {"$set": payload}, upsert=True)
    return payload


@api_router.post("/admin/clinic-site-image")
async def upload_clinic_site_image(request: Request, file: UploadFile = File(...)):
    """Sube una imagen para el sitio público (hero, logo, sección servicios). Solo super_admin."""
    await require_super_admin(request)

    ext = _normalize_upload_image_extension(file.filename, file.content_type)
    data = await _read_validated_image_bytes(file)

    _ensure_site_public_images_dir()
    stored_name = f"site_{uuid.uuid4().hex}.{ext}"
    dest = SITE_PUBLIC_IMAGES_DIR / stored_name
    _write_uploaded_image(dest, data)

    image_url = f"/api/clinic-site-images/{stored_name}"
    return {"image_url": image_url}


@api_router.post("/admin/whatsapp-tree-greeting-image")
async def upload_whatsapp_tree_greeting_image(request: Request, file: UploadFile = File(...)):
    """Imagen opcional del saludo/menú del árbol de WhatsApp. Solo admin."""
    await require_admin(request)
    ext = _normalize_upload_image_extension(file.filename, file.content_type)
    data = await _read_validated_image_bytes(file)
    _ensure_site_public_images_dir()
    stored_name = f"wa_tree_greeting_{uuid.uuid4().hex}.{ext}"
    dest = SITE_PUBLIC_IMAGES_DIR / stored_name
    _write_uploaded_image(dest, data)
    image_url = f"/api/clinic-site-images/{stored_name}"
    return {"image_url": image_url}


@api_router.post("/admin/whatsapp-tree-followup-image")
async def upload_whatsapp_tree_followup_image(request: Request, file: UploadFile = File(...)):
    """Imagen adicional tras el saludo del árbol WhatsApp. Solo admin."""
    await require_admin(request)
    ext = _normalize_upload_image_extension(file.filename, file.content_type)
    data = await _read_validated_image_bytes(file)
    _ensure_site_public_images_dir()
    stored_name = f"wa_tree_followup_{uuid.uuid4().hex}.{ext}"
    dest = SITE_PUBLIC_IMAGES_DIR / stored_name
    _write_uploaded_image(dest, data)
    image_url = f"/api/clinic-site-images/{stored_name}"
    return {"image_url": image_url}


@api_router.get("/public/wa-phone-blacklist")
async def public_wa_phone_blacklist():
    """
    Números bloqueados (10 dígitos). Sin auth: lo consulta el worker del puente antes de responder.
    """
    settings = await _get_runtime_settings()
    return {"phone_digits": _wa_phone_blacklist_digits(settings)}


@api_router.get("/public/wa-tree-greeting-text")
async def public_wa_tree_greeting_text(
    phone: str = Query("", max_length=40),
    phone_digits: str = Query("", max_length=20),
):
    """
    Primer párrafo del saludo del menú (Markdown). Sin auth: lo consulta el worker del puente.
    Query opcional phone / phone_digits: anade recordatorio de transferencia si hay inasistencias previas.
    """
    settings = await _get_runtime_settings()
    text = str(settings.get("wa_tree_greeting_text") or "").strip()
    if not text:
        text = DEFAULT_WA_TREE_GREETING_TEXT
    raw_phone = phone_digits.strip() or phone.strip()
    ctx = await _booking_context_for_phone(raw_phone, settings)
    count = int(ctx.get("no_show_count") or 0)
    notice = _phone_booking_notice_line(ctx, settings)
    if notice:
        text = f"{text}\n\n{notice}"
    return {
        "greeting_text": text,
        "booking_blocked": False,
        "no_show_count": count,
        "phone_digits_10": ctx.get("phone_digits_10") or "",
        "notice_line": notice,
    }


@api_router.get("/public/wa-booking-phone-notice")
async def public_wa_booking_phone_notice(
    phone: str = Query("", max_length=40),
    phone_digits: str = Query("", max_length=20),
):
    """Aviso de transferencia/costo por inasistencias (sin bloquear). Lo usa el worker en confirmación."""
    settings = await _get_runtime_settings()
    raw_phone = phone_digits.strip() or phone.strip()
    ctx = await _booking_context_for_phone(raw_phone, settings)
    notice = _phone_booking_notice_line(ctx, settings)
    return {
        "notice_line": notice,
        "no_show_count": int(ctx.get("no_show_count") or 0),
        "no_show_max_before_block": int(ctx.get("no_show_max_before_block") or DEFAULT_NO_SHOW_MAX_BEFORE_BLOCK),
        "booking_flag": ctx.get("booking_flag"),
        "phone_digits_10": ctx.get("phone_digits_10") or "",
    }


def _public_site_image_url(settings: dict, rel_key: str) -> dict:
    """URL absoluta de imagen pública del sitio (saludo/follow-up WhatsApp), o null."""
    rel = str(settings.get(rel_key) or "").strip()
    if not rel:
        return {"image_url": None}
    if rel.startswith("http://") or rel.startswith("https://"):
        return {"image_url": _prefer_https_public_base(rel)}
    base = _prefer_https_public_base(
        str(settings.get("public_base_url") or DEFAULT_PUBLIC_BASE_URL).strip().rstrip("/")
    )
    if not rel.startswith("/"):
        rel = "/" + rel
    return {"image_url": f"{base}{rel}"}


@api_router.get("/public/wa-tree-greeting-image-url")
async def public_wa_tree_greeting_image_url():
    """
    URL absoluta de la imagen de saludo del árbol WhatsApp, o null si no hay.
    Sin autenticación (el worker del puente la consulta desde la red interna/Docker).
    """
    settings = await _get_runtime_settings()
    return _public_site_image_url(settings, "wa_tree_greeting_image_url")


@api_router.get("/public/wa-tree-followup-image-url")
async def public_wa_tree_followup_image_url():
    """
    URL absoluta de la imagen adicional tras el saludo del árbol WhatsApp, o null.
    Sin autenticación (worker del puente).
    """
    settings = await _get_runtime_settings()
    return _public_site_image_url(settings, "wa_tree_followup_image_url")


@api_router.get("/public/wa-urgent-appointment-info")
async def public_wa_urgent_appointment_info():
    """Costo y ventana horaria de citas urgentes para el árbol WhatsApp (sin auth)."""
    settings = await _get_runtime_settings()
    sched = await db.schedule_config.find_one({}, {"_id": 0})
    if not sched:
        sched = ScheduleConfigBase().model_dump()
    amount = str(
        settings.get("urgent_appointment_amount_label") or DEFAULT_URGENT_APPOINTMENT_AMOUNT_LABEL
    ).strip()
    return {
        "amount_label": amount,
        "opening_time": str(sched.get("urgent_opening_time") or "19:30").strip()[:5],
        "closing_time": str(sched.get("urgent_closing_time") or "20:30").strip()[:5],
        "duration_minutes": max(5, int(sched.get("urgent_appointment_duration") or 30)),
    }


@api_router.get("/public/wa-booking-policy")
async def public_wa_booking_policy():
    """Política de agendado WhatsApp (sin secretos) para el puente / árbol."""
    settings = await _get_runtime_settings()
    return {
        "allow_same_day_standard": bool(settings.get("wa_allow_same_day_standard")),
    }


class AdminUserView(BaseModel):
    id: str
    email: str
    name: str
    role: str
    username: str = ""


@api_router.get("/admin/admin-users", response_model=List[AdminUserView])
async def list_admin_users(request: Request):
    await require_super_admin(request)
    out: List[AdminUserView] = []
    cursor = db.users.find({"role": {"$in": ["admin", "super_admin"]}}, {"password_hash": 0})
    async for u in cursor:
        out.append(
            AdminUserView(
                id=str(u["_id"]),
                email=u.get("email", ""),
                name=u.get("name", ""),
                role=u.get("role", "admin"),
                username=(u.get("username") or "") or "",
            )
        )
    return out


@api_router.post("/admin/admin-users", response_model=AdminUserView)
async def create_staff_admin(payload: AdminUserCreatePayload, request: Request):
    await require_super_admin(request)
    email_lc = payload.email.strip().lower()
    if await db.users.find_one({"email": email_lc}):
        raise HTTPException(status_code=400, detail="Ya existe un usuario con ese correo")
    local_part = email_lc.split("@")[0]
    clean = re.sub(r"[^a-z0-9_]", "_", local_part.lower())[:48].strip("_") or "admin"
    uname_candidate = clean
    n = 1
    while await db.users.find_one({"username": uname_candidate}):
        uname_candidate = f"{clean}_{n}"
        n += 1
    doc = {
        "email": email_lc,
        "username": uname_candidate,
        "password_hash": hash_password(payload.password),
        "name": payload.name.strip(),
        "role": "admin",
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    ins = await db.users.insert_one(doc)
    return AdminUserView(
        id=str(ins.inserted_id),
        email=doc["email"],
        name=doc["name"],
        role="admin",
        username=doc["username"],
    )


@api_router.delete("/admin/admin-users/{user_id}")
async def delete_staff_admin(user_id: str, request: Request):
    me = await require_super_admin(request)
    try:
        oid = ObjectId(user_id)
    except Exception:
        raise HTTPException(status_code=400, detail="ID inválido")
    target = await db.users.find_one({"_id": oid})
    if not target:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    role = target.get("role")
    if role not in ("admin",):
        raise HTTPException(status_code=400, detail="Solo puedes eliminar administradores estándar")
    if me["id"] == user_id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propia cuenta")
    await db.users.delete_one({"_id": oid})
    return {"message": "Administrador eliminado"}


def _mask_secret_settings(settings: dict) -> dict:
    """No exponer el API key real de IA en respuestas del panel; solo si hay uno guardado."""
    masked = dict(settings)
    masked["wa_ai_api_key"] = WA_AI_API_KEY_MASK if str(settings.get("wa_ai_api_key") or "").strip() else ""
    return masked


@api_router.get("/admin/settings", response_model=AdminSettings)
async def get_admin_settings(request: Request):
    await require_admin(request)
    settings = await _get_runtime_settings()
    return AdminSettings(**_mask_secret_settings(settings))


@api_router.put("/admin/settings", response_model=AdminSettings)
async def update_admin_settings(settings: AdminSettings, request: Request):
    await require_admin(request)
    payload = settings.model_dump()
    # Conservar API key al apagar la IA, al guardar otros campos, o si el panel
    # reenvía vacío / el placeholder enmascarado. Nunca borrar la key por toggle off.
    # Solo se reemplaza si llega una key nueva real (distinta de vacío y de ********).
    incoming_key = str(payload.get("wa_ai_api_key") or "").strip()
    if not incoming_key or incoming_key == WA_AI_API_KEY_MASK:
        current = await _get_runtime_settings()
        payload["wa_ai_api_key"] = current.get("wa_ai_api_key") or ""
    saved = await _save_runtime_settings(payload)
    return AdminSettings(**_mask_secret_settings(saved))


@api_router.post("/admin/reminders/daily-send")
async def admin_send_daily_reminders_now(body: DailyRemindersSendBody, request: Request):
    """Dispara el envío masivo de recordatorios matutinos (misma lógica que la hora programada). Solo super_admin."""
    await require_super_admin(request)
    if not WA_BRIDGE_URL or not WA_BRIDGE_TOKEN:
        raise HTTPException(status_code=503, detail="Puente WhatsApp no configurado (WA_BRIDGE_URL / WA_BRIDGE_TOKEN)")
    settings = await _get_runtime_settings()
    result = await _run_daily_reminders_send(settings, body.force)
    return result


@api_router.post("/admin/super/reset-appointments")
async def super_admin_reset_all_appointments(body: SuperResetAppointmentsBody, request: Request):
    """
    Elimina en MongoDB todas las citas (pendientes, confirmadas, canceladas, no_show, etc.),
    contadores de inasistencias por teléfono, eventos en Google Calendar y estado WhatsApp en Redis
    (árbol de menú, dedup de citas, memoria de flujo).
    """
    me = await require_super_admin(request)
    got = (body.confirm_phrase or "").strip()
    if got != _SUPER_RESET_APPOINTMENTS_CONFIRM_PHRASE:
        raise HTTPException(
            status_code=400,
            detail=f"Frase incorrecta. Escribe exactamente: {_SUPER_RESET_APPOINTMENTS_CONFIRM_PHRASE}",
        )
    gcal = await _purge_google_calendar_for_reset()
    result = await db.appointments.delete_many({})
    n = int(result.deleted_count)
    stats_result = await db.booking_phone_stats.delete_many({})
    stats_n = int(stats_result.deleted_count)
    cache = await _clear_whatsapp_worker_booking_cache(full_reset=True)
    who = str(me.get("email") or me.get("username") or me.get("_id") or "super_admin")
    logger.warning(
        "Reset masivo de citas: Mongo citas=%s inasistencias_tel=%s GCal=%s cache_worker=%s (super_admin=%s)",
        n,
        stats_n,
        gcal.get("google_events_deleted"),
        cache.get("cleared"),
        who,
    )
    notes: List[str] = []
    if gcal.get("google_calendar_skipped"):
        notes.append("Google Calendar no está configurado en el servidor; no se borraron eventos allí.")
    elif int(gcal.get("google_events_deleted") or 0) > 0:
        notes.append(
            f"Se eliminaron {gcal['google_events_deleted']} evento(s) en Google Calendar."
        )
    if int(gcal.get("google_events_errors") or 0) > 0:
        notes.append(
            f"Advertencia: {gcal['google_events_errors']} evento(s) en Google Calendar no pudieron borrarse."
        )
    if stats_n > 0:
        notes.append(
            f"Se reiniciaron contadores de inasistencia («No llegó paciente») de {stats_n} teléfono(s)."
        )
    if cache.get("cleared"):
        cleared_keys = int(cache.get("cleared_redis_keys") or 0)
        if cache.get("full_reset"):
            notes.append(
                f"Historial WhatsApp en Redis reiniciado (menú/árbol, dedup de citas, etc.): {cleared_keys} clave(s)."
            )
        else:
            notes.append(
                f"Caché WhatsApp (dedup) limpiada: {cleared_keys} clave(s) en Redis del worker."
            )
    elif cache.get("reason") == "WHATSAPP_WORKER_INTERNAL_URL no configurada":
        notes.append(
            "Define WHATSAPP_WORKER_INTERNAL_URL en el backend (p. ej. http://python-worker:8080) "
            "para limpiar la caché de citas WhatsApp al resetear."
        )
    elif cache.get("reason") == "worker_unreachable":
        notes.append(
            "No se pudo contactar al worker WhatsApp; si al re-agendar aparece "
            "«Esa solicitud ya estaba registrada», reinicia el worker o vuelve a ejecutar el reset."
        )
    return {
        "ok": True,
        "appointments_deleted": n,
        "booking_phone_stats_deleted": stats_n,
        "google_events_deleted": int(gcal.get("google_events_deleted") or 0),
        "google_events_errors": int(gcal.get("google_events_errors") or 0),
        "whatsapp_cache_cleared": bool(cache.get("cleared")),
        "whatsapp_full_reset": bool(cache.get("full_reset")),
        "whatsapp_cache_keys_cleared": int(cache.get("cleared_redis_keys") or 0),
        "google_calendar_note": " ".join(notes) if notes else None,
    }


@api_router.post("/admin/super/reset-clinical-records")
async def super_admin_reset_all_clinical_records(body: SuperResetClinicalBody, request: Request):
    """
    Elimina pacientes, expedientes, historias clínicas (intake), citas clínicas (encounters),
    fotos de evidencias y contadores de folio. No borra citas de agenda ni usuarios del panel.
    """
    me = await require_super_admin(request)
    got = (body.confirm_phrase or "").strip()
    if got != _SUPER_RESET_CLINICAL_CONFIRM_PHRASE:
        raise HTTPException(
            status_code=400,
            detail=f"Frase incorrecta. Escribe exactamente: {_SUPER_RESET_CLINICAL_CONFIRM_PHRASE}",
        )
    from clinical_records import reset_all_clinical_data

    result = await reset_all_clinical_data()
    who = str(me.get("email") or me.get("username") or me.get("_id") or "super_admin")
    logger.warning(
        "Reset masivo clínico: pacientes=%s expedientes=%s encounters=%s adjuntos=%s (super_admin=%s)",
        result.get("patients_deleted"),
        result.get("patient_records_deleted"),
        result.get("clinical_encounters_deleted"),
        result.get("attachment_files_deleted"),
        who,
    )
    return result


# ==================== FILE SERVING ====================

@api_router.get("/product-images/{filename}")
async def serve_product_image_file(filename: str):
    path = _resolved_product_image_path(filename)
    return FileResponse(path)


@api_router.get("/clinic-site-images/{filename}")
async def serve_clinic_site_image_file(filename: str):
    path = _resolved_site_public_image_path(filename)
    return FileResponse(path)


@api_router.get("/files/{path:path}")
async def serve_file(path: str):
    try:
        data, content_type = get_object(path)
        return Response(content=data, media_type=content_type)
    except Exception as e:
        logger.error(f"Error serving file: {e}")
        raise HTTPException(status_code=404, detail="File not found")

# ==================== WHATSAPP BRIDGE (ADMIN) ====================

@api_router.get("/admin/whatsapp-link")
async def admin_whatsapp_link_status(request: Request):
    """Proxy al HTTP del puente Baileys: estado de vinculación y QR (data URL) si aplica."""
    await require_admin(request)
    if not WA_BRIDGE_URL:
        raise HTTPException(
            status_code=503,
            detail="Puente WhatsApp no configurado. Define WA_BRIDGE_URL (p. ej. http://127.0.0.1:8787) en el backend.",
        )
    if not WA_BRIDGE_TOKEN:
        raise HTTPException(
            status_code=503,
            detail="Token del puente no configurado. Define WA_BRIDGE_TOKEN igual que WA_BRIDGE_STATUS_TOKEN en el puente.",
        )
    try:
        r = requests.get(
            f"{WA_BRIDGE_URL}/status",
            headers=_wa_bridge_headers(),
            timeout=WA_BRIDGE_TIMEOUT_SEC,
        )
        if r.status_code == 401:
            raise HTTPException(
                status_code=502,
                detail="El puente rechazó el token. Revisa WA_BRIDGE_TOKEN y WA_BRIDGE_STATUS_TOKEN.",
            )
        r.raise_for_status()
        return r.json()
    except HTTPException:
        raise
    except requests.exceptions.Timeout:
        logger.warning("WhatsApp bridge: timeout en /status")
        raise HTTPException(status_code=502, detail="Tiempo de espera al contactar el puente WhatsApp.")
    except requests.exceptions.RequestException as e:
        logger.warning("WhatsApp bridge /status: %s", e)
        raise HTTPException(
            status_code=502,
            detail="No se pudo contactar el puente WhatsApp. Comprueba que node-bridge esté en ejecución y la URL sea correcta.",
        )


@api_router.post("/admin/whatsapp-link/reset")
async def admin_whatsapp_link_reset(request: Request):
    """Cierra sesión en el puente, borra baileys_auth_info y fuerza un nuevo emparejamiento por QR."""
    await require_admin(request)
    if not WA_BRIDGE_URL:
        raise HTTPException(status_code=503, detail="Puente WhatsApp no configurado (WA_BRIDGE_URL).")
    if not WA_BRIDGE_TOKEN:
        raise HTTPException(status_code=503, detail="Token del puente no configurado (WA_BRIDGE_TOKEN).")
    try:
        r = requests.post(
            f"{WA_BRIDGE_URL}/session/reset",
            headers=_wa_bridge_headers(),
            timeout=WA_BRIDGE_RESET_TIMEOUT_SEC,
        )
        if r.status_code == 401:
            raise HTTPException(status_code=502, detail="El puente rechazó el token.")
        if not r.ok:
            raise HTTPException(status_code=502, detail=f"Puente respondió {r.status_code}: {r.text[:200]}")
        return r.json()
    except HTTPException:
        raise
    except requests.exceptions.Timeout:
        raise HTTPException(status_code=502, detail="Tiempo de espera al reiniciar la sesión en el puente.")
    except requests.exceptions.RequestException as e:
        logger.warning("WhatsApp bridge /session/reset: %s", e)
        raise HTTPException(status_code=502, detail="No se pudo contactar el puente WhatsApp para reiniciar la sesión.")


@api_router.post("/admin/whatsapp-send")
async def admin_whatsapp_send(body: WhatsAppSendBody, request: Request):
    """Solicita envío al puente; respuesta exitosa = aceptado/encolado, no entregado al destinatario."""
    await require_admin(request)
    if not WA_BRIDGE_URL:
        raise HTTPException(status_code=503, detail="Puente WhatsApp no configurado (WA_BRIDGE_URL).")
    if not WA_BRIDGE_TOKEN:
        raise HTTPException(status_code=503, detail="Token del puente no configurado (WA_BRIDGE_TOKEN).")
    try:
        r = requests.post(
            f"{WA_BRIDGE_URL}/send",
            headers={**_wa_bridge_headers(), "Content-Type": "application/json"},
            json={"phone": body.phone.strip(), "text": body.message},
            timeout=WA_BRIDGE_SEND_TIMEOUT_SEC,
        )
        if r.status_code == 401:
            raise HTTPException(status_code=502, detail="El puente rechazó el token.")
        try:
            data = r.json()
        except Exception:
            data = {}
        if not r.ok:
            msg = data.get("error") if isinstance(data, dict) else None
            detail = (msg or r.text or "Error del puente")[:500]
            if r.status_code in (400, 503):
                raise HTTPException(status_code=r.status_code, detail=detail)
            raise HTTPException(status_code=502, detail=detail)
        # Importante: /send en el puente confirma aceptación (encolado/envío inicial), no entrega final al teléfono.
        remote_jid = data.get("remoteJid") if isinstance(data, dict) else None
        return {
            "ok": True,
            "status": data.get("status", "queued") if isinstance(data, dict) else "queued",
            "message": "Mensaje aceptado por el puente y encolado para envío.",
            "delivery_guarantee": "none",
            "remoteJid": remote_jid,
            "requestId": data.get("requestId") if isinstance(data, dict) else None,
            "bridge": data if isinstance(data, dict) else {},
        }
    except HTTPException:
        raise
    except requests.exceptions.Timeout:
        raise HTTPException(status_code=502, detail="Tiempo de espera al enviar vía el puente WhatsApp.")
    except requests.exceptions.RequestException as e:
        logger.warning("WhatsApp bridge /send: %s", e)
        raise HTTPException(status_code=502, detail="No se pudo contactar el puente WhatsApp para enviar el mensaje.")


@api_router.get("/admin/whatsapp-send/{request_id}")
async def admin_whatsapp_send_status(request_id: str, request: Request):
    """Consulta estado real de envío por requestId (queued/sent/delivered/read/failed)."""
    await require_admin(request)
    if not WA_BRIDGE_URL:
        raise HTTPException(status_code=503, detail="Puente WhatsApp no configurado (WA_BRIDGE_URL).")
    if not WA_BRIDGE_TOKEN:
        raise HTTPException(status_code=503, detail="Token del puente no configurado (WA_BRIDGE_TOKEN).")
    rid = (request_id or "").strip()
    if not rid:
        raise HTTPException(status_code=400, detail="request_id vacío")
    try:
        r = requests.get(
            f"{WA_BRIDGE_URL}/send/status/{rid}",
            headers=_wa_bridge_headers(),
            timeout=WA_BRIDGE_TIMEOUT_SEC,
        )
        if r.status_code == 401:
            raise HTTPException(status_code=502, detail="El puente rechazó el token.")
        try:
            data = r.json()
        except Exception:
            data = {}
        if r.status_code == 404:
            raise HTTPException(status_code=404, detail="No existe seguimiento para ese request_id (expirado o inválido).")
        if not r.ok:
            detail = (data.get("error") if isinstance(data, dict) else None) or r.text or "Error del puente"
            raise HTTPException(status_code=502, detail=str(detail)[:500])
        return data if isinstance(data, dict) else {"ok": True, "status": "unknown"}
    except HTTPException:
        raise
    except requests.exceptions.Timeout:
        raise HTTPException(status_code=502, detail="Tiempo de espera al consultar estado de envío en el puente WhatsApp.")
    except requests.exceptions.RequestException as e:
        logger.warning("WhatsApp bridge /send/status: %s", e)
        raise HTTPException(status_code=502, detail="No se pudo contactar el puente WhatsApp para consultar el estado.")


# ==================== STATS ENDPOINT ====================

@api_router.get("/admin/stats")
async def get_admin_stats(request: Request):
    await require_admin(request)
    
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    
    total_appointments = await db.appointments.count_documents({})
    pending_appointments = await db.appointments.count_documents({"status": "pending"})
    today_appointments = await db.appointments.count_documents({"date": today})
    
    total_products = await db.products.count_documents({})
    active_products = await db.products.count_documents({"is_active": True})
    
    total_reviews = await db.reviews.count_documents({})
    pending_reviews = await db.reviews.count_documents({"status": "pending"})
    
    # Average rating
    pipeline = [
        {"$match": {"status": "approved"}},
        {"$group": {"_id": None, "avg_rating": {"$avg": "$rating"}}}
    ]
    rating_result = await db.reviews.aggregate(pipeline).to_list(1)
    avg_rating = rating_result[0]["avg_rating"] if rating_result else 0
    
    return {
        "appointments": {
            "total": total_appointments,
            "pending": pending_appointments,
            "today": today_appointments
        },
        "products": {
            "total": total_products,
            "active": active_products
        },
        "reviews": {
            "total": total_reviews,
            "pending": pending_reviews,
            "avg_rating": round(avg_rating, 1) if avg_rating else 0
        }
    }

# ==================== ROOT ENDPOINT ====================

@api_router.get("/")
async def root():
    return {"message": "PodoclinicAM API", "version": "1.0.0"}


async def _app_startup():
    global _reminder_task
    _ensure_product_images_dir()
    _ensure_site_public_images_dir()
    await db.users.create_index("email", unique=True)
    try:
        await db.users.create_index("username", unique=True, sparse=True)
    except Exception as ex:
        logger.warning("Índice username: %s", ex)
    await db.products.create_index("id", unique=True)
    await db.appointments.create_index("id", unique=True)
    await db.booking_phone_stats.create_index("phone_digits_10", unique=True)
    await db.reviews.create_index("id", unique=True)
    await db.app_settings.create_index("id", unique=True)

    admin_email = os.environ.get("ADMIN_EMAIL", "admin@podoclinicam.com")
    admin_password = os.environ.get("ADMIN_PASSWORD", "PodoAdmin2024!")

    existing = await db.users.find_one({"email": admin_email})
    if existing is None:
        hashed = hash_password(admin_password)
        await db.users.insert_one({
            "email": admin_email,
            "password_hash": hashed,
            "name": "Administrador",
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat()
        })
        logger.info(f"Admin user created: {admin_email}")
    elif not verify_password(admin_password, existing["password_hash"]):
        await db.users.update_one(
            {"email": admin_email},
            {"$set": {"password_hash": hash_password(admin_password)}}
        )
        logger.info("Admin password updated")

    su_user = (os.getenv("SUPER_ADMIN_USERNAME") or "").strip().lower()
    su_email = (os.getenv("SUPER_ADMIN_EMAIL") or "").strip().lower()
    su_pass = (os.getenv("SUPER_ADMIN_PASSWORD") or "").strip()
    su_name = (os.getenv("SUPER_ADMIN_NAME") or "Super administrador").strip()
    if su_user and su_email and su_pass:
        existing_su = await db.users.find_one({"$or": [{"username": su_user}, {"email": su_email}]})
        su_doc = {
            "email": su_email,
            "username": su_user,
            "password_hash": hash_password(su_pass),
            "name": su_name,
            "role": "super_admin",
        }
        if existing_su is None:
            su_doc["created_at"] = datetime.now(timezone.utc).isoformat()
            await db.users.insert_one(su_doc)
            logger.info("Super admin creado: %s", su_email)
        else:
            await db.users.update_one(
                {"_id": existing_su["_id"]},
                {
                    "$set": {
                        **su_doc,
                    }
                },
            )
            logger.info("Super admin actualizado: %s", su_email)

    schedule_exists = await db.schedule_config.find_one({})
    if not schedule_exists:
        default_schedule = ScheduleConfigBase().model_dump()
        await db.schedule_config.insert_one(default_schedule)
        logger.info("Default schedule created")

    clinic_exists = await db.clinic_info.find_one({})
    if not clinic_exists:
        await db.clinic_info.insert_one(_merge_clinic_info(None))
        logger.info("Default clinic info created")

    settings_exists = await db.app_settings.find_one({"id": RUNTIME_SETTINGS_DOC_ID}, {"_id": 1})
    if not settings_exists:
        await _save_runtime_settings(_default_runtime_settings())
        logger.info("Default runtime settings created")

    await _seed_wa_tree_greeting_assets()

    init_storage()

    try:
        os.makedirs("/app/memory", exist_ok=True)
        with open("/app/memory/test_credentials.md", "w") as f:
            f.write(f"# Test Credentials\n\n")
            f.write(f"## Admin\n")
            f.write(f"- Email: {admin_email}\n")
            f.write(f"- Password: {admin_password}\n")
            f.write(f"- Role: admin\n\n")
            if os.getenv("SUPER_ADMIN_USERNAME"):
                f.write(f"## Super admin\n")
                f.write(f"- Username: {os.getenv('SUPER_ADMIN_USERNAME')}\n")
                f.write(f"- Email (claim): {os.getenv('SUPER_ADMIN_EMAIL')}\n")
                f.write(f"- Role: super_admin\n")
                f.write(f"- Password: configurada con SUPER_ADMIN_PASSWORD en el entorno\n\n")
            f.write(f"## Auth Endpoints\n")
            f.write(f"- POST /api/auth/login\n")
            f.write(f"- POST /api/auth/logout\n")
            f.write(f"- GET /api/auth/me\n")
    except Exception as e:
        logger.warning(f"Could not write test credentials: {e}")

    try:
        await db.admin_expo_push_tokens.create_index("expo_push_token", unique=True)
    except Exception as ex:
        logger.warning("Índice admin_expo_push_tokens: %s", ex)
    logger.info(
        "Push móvil Expo: registro en POST /api/admin/expo-push-token; aviso al crear cita pendiente (web/WhatsApp). "
        "Si no ves esta línea, el contenedor no tiene la imagen backend actualizada."
    )

    if _reminder_task is None:
        _reminder_task = asyncio.create_task(_appointment_reminder_loop())

    from clinical_records import ensure_clinical_attachments_dir, ensure_clinical_indexes

    ensure_clinical_attachments_dir()
    try:
        await ensure_clinical_indexes(db)
    except Exception as ex:
        logger.warning("Índices expedientes clínicos: %s", ex)


from clinical_records import register_clinical_routes

register_clinical_routes(
    api_router,
    db,
    require_admin=require_admin,
    require_super_admin=require_super_admin,
    normalize_upload_image_extension=_normalize_upload_image_extension,
    read_validated_image_bytes=_read_validated_image_bytes,
    write_uploaded_image=_write_uploaded_image,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _reminder_task
    await _app_startup()
    yield
    if _reminder_task is not None:
        _reminder_task.cancel()
        try:
            await _reminder_task
        except asyncio.CancelledError:
            pass
        _reminder_task = None
    client.close()


logger.info("CORS origins: %s (regex: %s)", _cors_origins, _local_origin_regex)

app = FastAPI(title="PodoclinicAM API", version="1.0.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=_cors_origins,
    allow_origin_regex=_local_origin_regex,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
