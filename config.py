import os
from dotenv import load_dotenv

load_dotenv()

API_ID = int(os.getenv("API_ID", "0"))
API_HASH = os.getenv("API_HASH", "")
ADMIN_USER_IDS = [
    int(x.strip())
    for x in os.getenv("ADMIN_USER_IDS", "").split(",")
    if x.strip().isdigit()
]
COMMAND_PREFIX = os.getenv("COMMAND_PREFIX", "!tg-guard:")
ALLOW_BACKUP_COMMAND = os.getenv("ALLOW_BACKUP_COMMAND", "").lower() in (
    "1",
    "true",
    "yes",
)
ALLOW_QR_RECOVERY = os.getenv("ALLOW_QR_RECOVERY", "").lower() in (
    "1",
    "true",
    "yes",
)

SESSION_FILE = os.path.join(os.path.dirname(__file__), "session.txt")
WHITELIST_FILE = os.path.join(os.path.dirname(__file__), "whitelist.json")
LOGS_DIR = os.path.join(os.path.dirname(__file__), "logs")

DEVICE_CAMOUFLAGE = {
    "device_model": "iPhone 14 Pro",
    "system_version": "iOS 17.2",
    "app_version": "10.5.0",
    "lang_code": "ru",
    "system_lang_code": "ru-RU",
}

POLL_INTERVAL = 0.2
HEARTBEAT_INTERVAL = 600
SESSION_AGE_THRESHOLD = 86400  # 24 hours in seconds
ALERTS_SILENCED_UNTIL = 0.0
