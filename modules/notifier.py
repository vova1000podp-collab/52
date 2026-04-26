"""
Notification module — sends alerts to Saved Messages and admin DMs.
"""

import logging
import os
from datetime import datetime

from telethon.tl.types import Authorization

import config

logger = logging.getLogger("tg-guard.notifier")


def _ensure_logs_dir():
    os.makedirs(config.LOGS_DIR, exist_ok=True)
    os.chmod(config.LOGS_DIR, 0o700)


def setup_logging():
    _ensure_logs_dir()
    log_file = os.path.join(config.LOGS_DIR, "guard.log")
    admin_log_file = os.path.join(config.LOGS_DIR, "admin.log")

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )

    admin_logger = logging.getLogger("tg-guard.admin")
    admin_handler = logging.FileHandler(admin_log_file, encoding="utf-8")
    admin_handler.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    )
    admin_logger.addHandler(admin_handler)
    os.chmod(log_file, 0o600)
    os.chmod(admin_log_file, 0o600)


def format_auth_info(auth: Authorization) -> str:
    return (
        f"{auth.device_model} | {auth.system_version} | "
        f"{auth.app_name} {auth.app_version} | "
        f"IP: {auth.ip} | Country: {auth.country} | "
        f"Hash: {auth.hash}"
    )


async def notify_saved_messages(client, text: str):
    try:
        await client.send_message("me", text)
    except Exception as e:
        logger.error(f"Failed to send to Saved Messages: {e}")


async def notify_admin(client, text: str):
    for admin_id in config.ADMIN_USER_IDS:
        try:
            await client.send_message(admin_id, text)
        except Exception as e:
            logger.error(f"Failed to notify admin {admin_id}: {e}")


async def notify_all(client, text: str):
    await notify_saved_messages(client, text)
    await notify_admin(client, text)


async def alert_intruder_kicked(client, auth: Authorization):
    msg = (
        f"🚫 ВЫГНАНА несанкционированная сессия:\n"
        f"  Устройство: {auth.device_model}\n"
        f"  Система: {auth.system_version}\n"
        f"  Приложение: {auth.app_name} {auth.app_version}\n"
        f"  IP: {auth.ip}\n"
        f"  Страна: {auth.country}\n"
        f"  Хеш: {auth.hash}\n"
        f"  Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    logger.info(f"Kicked: {format_auth_info(auth)}")
    await notify_all(client, msg)


async def alert_intruder_detected_manual(client, auth: Authorization):
    msg = (
        f"⚠️ ОБНАРУЖЕН ВХОД (режим 24ч — автокик ещё недоступен):\n"
        f"  Устройство: {auth.device_model}\n"
        f"  Система: {auth.system_version}\n"
        f"  Приложение: {auth.app_name} {auth.app_version}\n"
        f"  IP: {auth.ip}\n"
        f"  Страна: {auth.country}\n"
        f"  Хеш: {auth.hash}\n\n"
        f"👉 МАМА, СРОЧНО: Настройки → Устройства →\n"
        f"   Нажми на подозрительный сеанс → Завершить сеанс!"
    )
    logger.warning(f"Intruder (24h mode): {format_auth_info(auth)}")
    await notify_all(client, msg)


async def heartbeat(client, uptime_seconds: int, kicked_count: int):
    msg = (
        f"💚 TG-Guard жив\n"
        f"  Время работы: {uptime_seconds // 3600}ч {uptime_seconds % 3600 // 60}м\n"
        f"  Выгнано всего: {kicked_count}\n"
        f"  Время: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    )
    await notify_saved_messages(client, msg)
