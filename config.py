"""Central configuration for the War Spying Robot app.

Everything secret (Telegram token, chat id, Flask secret key) comes from the
.env file - nothing is hard-coded here.
"""
import os
import secrets
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

INSTANCE_DIR = BASE_DIR / "instance"
CAPTURE_DIR = BASE_DIR / "captures"
LOG_DIR = BASE_DIR / "logs"
WEIGHTS_DIR = BASE_DIR / "weights"
for _d in (INSTANCE_DIR, CAPTURE_DIR, LOG_DIR, WEIGHTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

DB_PATH = INSTANCE_DIR / "war_spying_robot.db"
STOP_FILE = INSTANCE_DIR / "detector.stop"


def _secret_key() -> str:
    """Use SECRET_KEY from .env, otherwise generate one once and keep it."""
    env_key = os.getenv("SECRET_KEY", "").strip()
    if env_key:
        return env_key
    key_file = INSTANCE_DIR / "secret.key"
    if not key_file.exists():
        key_file.write_text(secrets.token_hex(32))
    return key_file.read_text().strip()


def _float_or_none(name: str):
    raw = os.getenv(name, "").strip()
    try:
        return float(raw) if raw else None
    except ValueError:
        return None


SECRET_KEY = _secret_key()

# ---- Telegram ---------------------------------------------------------------
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
# Optional: if both are set, a map location is sent with fire / weapon alerts
# (your original fire & weapon scripts did this).
ALERT_LATITUDE = _float_or_none("ALERT_LATITUDE")
ALERT_LONGITUDE = _float_or_none("ALERT_LONGITUDE")


def telegram_configured() -> bool:
    return bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)


# ---- Camera / alerts ----------------------------------------------------------
DEFAULT_CAMERA_SOURCE = os.getenv("CAMERA_SOURCE", "0").strip() or "0"
ALERT_COOLDOWN = int(os.getenv("ALERT_COOLDOWN", "30"))  # seconds between alerts per mode

# ---- Detection modes ----------------------------------------------------------
MODES = {
    "person": {
        "label": "Person",
        "engine": "ultralytics",
        # Your person.py used "yolo26n.pt". If your installed ultralytics can't
        # find it, the detector falls back to the models listed in PERSON_FALLBACKS.
        "weights": os.getenv("PERSON_MODEL", "yolo26n.pt"),
        "fallbacks": ["yolo11n.pt", "yolov8n.pt"],
        "conf": float(os.getenv("PERSON_CONF", "0.50")),
        "classes": [0],  # COCO class 0 = person
        "alert_classes": None,  # every detection counts
        "hardware_code": None,
        "title": "Person detected",
        "description": "Counts every person in the camera view and sends you a photo the moment someone appears.",
        "detects": "People",
    },
    "fire": {
        "label": "Fire & Smoke",
        "engine": "yolov5",
        "weights": str(WEIGHTS_DIR / "fire_smoke.pt"),
        "conf": float(os.getenv("FIRE_CONF", "0.45")),
        # fire_smoke.pt has two classes: Fire_Smoke_Detected and No_Fire_Detected.
        # Only the first one should raise an alert.
        "alert_classes": ["Fire_Smoke_Detected"],
        "hardware_code": "B",  # sent to serial_test.Send() if you have that module
        "title": "FIRE / SMOKE detected",
        "description": "Watches for flames and smoke so a fire can be reported before it spreads.",
        "detects": "Flames, smoke",
    },
    "weapon": {
        "label": "Weapon",
        "engine": "yolov5",
        "weights": str(WEIGHTS_DIR / "weapon.pt"),
        "conf": float(os.getenv("WEAPON_CONF", "0.45")),
        # Pistol, fire weapon, handgun, knife, long weapon, rifle, shotgun
        "alert_classes": None,
        "hardware_code": "H",
        "title": "WEAPON detected",
        "description": "Spots visible weapons in the frame and alerts you immediately with the image.",
        "detects": "Pistol, handgun, rifle, shotgun, knife, long weapon",
    },
}

APP_NAME = "War Spying Robot"
