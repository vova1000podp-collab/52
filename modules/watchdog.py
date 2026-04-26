"""
Watchdog module — 3-layer detection + automatic kick of unauthorized sessions.

Layer 1: Push notifications from Telegram (777000) — fastest, <1 sec
Layer 2: Aggressive polling (GetAuthorizations every 200ms) — backup
Layer 3: Raw update handler — reserve
"""

import asyncio
import json
import logging
import os
import time
from datetime import datetime, timezone

from telethon import events
from telethon.errors import (
    FloodWaitError,
    FreshResetAuthorisationForbiddenError,
    AuthKeyUnregisteredError,
)
from telethon.tl.functions.account import (
    GetAuthorizationsRequest,
    ResetAuthorizationRequest,
)
from telethon.tl.types import Authorization

import config
from modules import notifier

logger = logging.getLogger("tg-guard.watchdog")

# State
whitelist: set[int] = set()
own_hash: int | None = None
session_created_at: float | None = None
kicked_count: int = 0
start_time: float = time.time()
# Rate-limit: per-hash last-alerted timestamps for "manual kick needed" alerts
_manual_alert_cooldown: dict[int, float] = {}
MANUAL_ALERT_INTERVAL = 30.0  # seconds between re-alerts for the same hash


def _load_whitelist():
    # Mutate existing set (do not reassign) so other modules keep the ref
    if os.path.exists(config.WHITELIST_FILE):
        with open(config.WHITELIST_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            whitelist.clear()
            whitelist.update(data.get("hashes", []))
            logger.info(f"Loaded whitelist: {whitelist}")


def _save_whitelist():
    fd = os.open(config.WHITELIST_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"hashes": list(whitelist)}, f, indent=2)
    os.chmod(config.WHITELIST_FILE, 0o600)


async def init_whitelist(client):
    """First-run: identify own session and mom's session interactively."""
    global own_hash, session_created_at, whitelist
    _load_whitelist()

    auths = await client(GetAuthorizationsRequest())

    # Find own session (a.current == True)
    for a in auths.authorizations:
        if a.current:
            own_hash = a.hash
            session_created_at = a.date_created.timestamp()
            if a.hash not in whitelist:
                whitelist.add(a.hash)
            logger.info(f"Own session hash: {a.hash} ({a.device_model})")
            break

    if own_hash is None:
        logger.error("Could not find own session in authorizations!")
        return

    # If whitelist only has own hash, we need to identify mom's session
    if len(whitelist) <= 1:
        print()
        print("=" * 60)
        print("  FIRST RUN — Identify mom's session")
        print("=" * 60)
        print()
        print("Active sessions:")
        for i, a in enumerate(auths.authorizations):
            marker = " ← THIS BOT" if a.current else ""
            print(
                f"  [{i}] {a.device_model} | {a.system_version} | "
                f"{a.app_name} {a.app_version} | "
                f"IP: {a.ip} | Country: {a.country} | "
                f"Hash: {a.hash}{marker}"
            )
        print()

        # Auto-detect: oldest session that's not ours = likely mom's
        non_current = [a for a in auths.authorizations if not a.current]
        if non_current:
            oldest = min(non_current, key=lambda a: a.date_created.timestamp())
            print(f"Auto-detected mom's session (oldest non-current):")
            print(f"  {oldest.device_model} | {oldest.system_version} | {oldest.ip}")
            print()
            answer = input("Add this session to whitelist? [Y/n]: ").strip().lower()
            if answer in ("", "y", "yes"):
                whitelist.add(oldest.hash)
                print(f"Added hash {oldest.hash} to whitelist.")
            else:
                idx = input("Enter index number of mom's session: ").strip()
                try:
                    chosen = auths.authorizations[int(idx)]
                    whitelist.add(chosen.hash)
                    print(f"Added hash {chosen.hash} to whitelist.")
                except (ValueError, IndexError):
                    print("Invalid index. Only bot session whitelisted.")

        _save_whitelist()

    # Notify about 24h restriction
    if session_created_at:
        age = time.time() - session_created_at
        if age < config.SESSION_AGE_THRESHOLD:
            remaining = config.SESSION_AGE_THRESHOLD - age
            hours = int(remaining // 3600)
            mins = int(remaining % 3600 // 60)
            msg = (
                f"⚠️ TG-Guard запущен в РЕЖИМЕ 24Ч\n"
                f"  Автокик станет доступен через: {hours}ч {mins}м\n"
                f"  До этого: только уведомления — выгонять нужно вручную"
            )
            await notifier.notify_all(client, msg)
            logger.warning(f"24h mode active, {hours}h {mins}m remaining")
        else:
            await notifier.notify_all(client, "✅ TG-Guard запущен в АКТИВНОМ режиме — автокик включён")
            logger.info("Active mode — auto-kick enabled")

    await notifier.notify_saved_messages(client, f"🛡️ TG-Guard защищает этот аккаунт.\nВ белом списке: {len(whitelist)} сессий")


def is_session_older_than_24h() -> bool:
    if session_created_at is None:
        return False
    return (time.time() - session_created_at) >= config.SESSION_AGE_THRESHOLD


async def kick_unauthorized(client) -> int:
    """Check all authorizations and kick any not in whitelist. Returns count of kicked."""
    global kicked_count
    kicked_this_round = 0

    try:
        auths = await client(GetAuthorizationsRequest())
    except (FloodWaitError, ConnectionError, OSError) as e:
        if isinstance(e, FloodWaitError):
            logger.warning(f"FloodWait: {e.seconds}s")
            await asyncio.sleep(e.seconds)
        else:
            logger.error(f"Network error in GetAuthorizations: {e}")
            await asyncio.sleep(5)
        return 0

    now = time.time()
    alerts_silenced = now < config.ALERTS_SILENCED_UNTIL
    current_hashes = {a.hash for a in auths.authorizations}
    # Clean up cooldown dict — remove hashes that are no longer active
    for h in list(_manual_alert_cooldown.keys()):
        if h not in current_hashes:
            del _manual_alert_cooldown[h]

    for a in auths.authorizations:
        if a.current:
            continue
        if a.hash in whitelist:
            continue

        # Unauthorized session found!
        if is_session_older_than_24h():
            try:
                await client(ResetAuthorizationRequest(hash=a.hash))
                kicked_count += 1
                kicked_this_round += 1
                _manual_alert_cooldown.pop(a.hash, None)
                if not alerts_silenced:
                    await notifier.alert_intruder_kicked(client, a)
            except FreshResetAuthorisationForbiddenError:
                if not alerts_silenced and _should_alert_manual(a.hash, now):
                    await notifier.alert_intruder_detected_manual(client, a)
            except FloodWaitError as e:
                logger.warning(f"FloodWait on kick: {e.seconds}s")
                await asyncio.sleep(e.seconds)
            except Exception as e:
                logger.error(f"Error kicking session {a.hash}: {e}")
        else:
            if not alerts_silenced and _should_alert_manual(a.hash, now):
                await notifier.alert_intruder_detected_manual(client, a)

    return kicked_this_round


def _should_alert_manual(session_hash: int, now: float) -> bool:
    """Rate-limit manual-kick alerts per session hash."""
    last = _manual_alert_cooldown.get(session_hash, 0)
    if now - last >= MANUAL_ALERT_INTERVAL:
        _manual_alert_cooldown[session_hash] = now
        return True
    return False


async def poll_loop(client):
    """Layer 2: Aggressive polling loop."""
    logger.info(f"Poll loop started (interval: {config.POLL_INTERVAL}s)")
    while True:
        try:
            await kick_unauthorized(client)
        except Exception as e:
            logger.error(f"Unexpected error in poll loop: {e}")
        await asyncio.sleep(config.POLL_INTERVAL)


async def on_service_message(client, event):
    """Layer 1: Listen for login notifications from Telegram (777000)."""
    text = event.raw_text.lower() if event.raw_text else ""
    if "new login" in text or "вход" in text or "новый вход" in text or "new device" in text:
        logger.info("Login notification detected from 777000 — triggering immediate check")
        await kick_unauthorized(client)


async def heartbeat_loop(client):
    """Periodic heartbeat to confirm bot is alive."""
    while True:
        await asyncio.sleep(config.HEARTBEAT_INTERVAL)
        uptime = int(time.time() - start_time)
        await notifier.heartbeat(client, uptime, kicked_count)


def register_handlers(client):
    """Register all event handlers on the client."""
    # Layer 1: Service messages from 777000
    @client.on(events.NewMessage(from_users=777000))
    async def _on_service(event):
        await on_service_message(client, event)

    logger.info("Registered service message handler (777000)")


async def start_watchdog(client):
    """Main entry point: initialize whitelist, register handlers, start loops."""
    await init_whitelist(client)
    register_handlers(client)

    # Start parallel tasks
    asyncio.create_task(poll_loop(client))
    asyncio.create_task(heartbeat_loop(client))
    logger.info("Watchdog fully started")
