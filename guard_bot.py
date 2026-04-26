"""
TG-Guard: Telegram account defense bot.
Orchestrates watchdog, admin commands, and recovery modules.

Usage:
  1. Run qr_login.py first to obtain session.txt
  2. Run this script: python guard_bot.py
"""

import asyncio
import os
import sys

from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.errors import SessionPasswordNeededError, AuthKeyUnregisteredError

import config
from modules.notifier import setup_logging
from modules.watchdog import start_watchdog
from modules.admin import register_admin_handlers
from modules.recovery import accept_qr_token


async def main():
    setup_logging()
    import logging
    logger = logging.getLogger("tg-guard")

    # Validate config
    if not config.API_ID or not config.API_HASH:
        print("ERROR: Set API_ID and API_HASH in .env first!")
        sys.exit(1)

    if not config.ADMIN_USER_IDS:
        print("ERROR: Set at least one ADMIN_USER_IDS value in .env first!")
        sys.exit(1)

    if not os.path.exists(config.SESSION_FILE):
        print("ERROR: session.txt not found!")
        print("Run qr_login.py first to create a session.")
        sys.exit(1)

    with open(config.SESSION_FILE, "r", encoding="utf-8") as f:
        string_session = f.read().strip()

    if not string_session:
        print("ERROR: session.txt is empty!")
        sys.exit(1)

    # Create client with camouflage
    client = TelegramClient(
        StringSession(string_session),
        config.API_ID,
        config.API_HASH,
        device_model=config.DEVICE_CAMOUFLAGE["device_model"],
        system_version=config.DEVICE_CAMOUFLAGE["system_version"],
        app_version=config.DEVICE_CAMOUFLAGE["app_version"],
        lang_code=config.DEVICE_CAMOUFLAGE["lang_code"],
        system_lang_code=config.DEVICE_CAMOUFLAGE["system_lang_code"],
    )

    # Ensure logs directory exists
    os.makedirs(config.LOGS_DIR, exist_ok=True)

    logger.info("Connecting to Telegram...")
    try:
        await client.connect()
    except Exception as e:
        logger.error(f"Connection failed: {e}")
        sys.exit(1)

    if not await client.is_user_authorized():
        logger.error("Session is not authorized! StringSession may be invalid.")
        logger.error("Run qr_login.py again to create a new session.")
        await client.disconnect()
        sys.exit(1)

    me = await client.get_me()
    logger.info(f"Logged in as: {me.first_name} (ID: {me.id})")

    # Pre-cache admin entities so bot can send them messages
    # First, fetch all dialogs to populate the entity cache
    try:
        await client.get_dialogs()
        logger.info("Dialogs cached")
    except Exception as e:
        logger.warning(f"Could not fetch dialogs: {e}")

    for admin_id in config.ADMIN_USER_IDS:
        try:
            await client.get_entity(admin_id)
            logger.info(f"Cached admin entity: {admin_id}")
        except Exception as e:
            logger.warning(f"Could not cache admin {admin_id}: {e}")
            logger.warning(f"Admin {admin_id} must message this account first!")

    # Register all handlers
    register_admin_handlers(client)

    # Start watchdog (includes its own handlers + poll loop + heartbeat)
    await start_watchdog(client)

    logger.info("TG-Guard is fully operational. Press Ctrl+C to stop.")

    # Keep running forever
    try:
        await client.run_until_disconnected()
    except KeyboardInterrupt:
        logger.info("Shutting down by user request...")
    except AuthKeyUnregisteredError:
        logger.critical("Session invalidated! Someone may have terminated this session.")
        logger.critical("Run qr_login.py again if mom is still in the account.")
    except Exception as e:
        logger.error(f"Unexpected error: {e}")
    finally:
        await client.disconnect()
        logger.info("TG-Guard stopped.")


if __name__ == "__main__":
    asyncio.run(main())
