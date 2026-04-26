"""
Admin command module — remote control via Telegram DM.
Only users in ADMIN_USER_IDS can send commands.
All commands must start with COMMAND_PREFIX (default: !tg-guard:).
"""

import asyncio
import json
import logging
import os
import time

from telethon import events
from telethon.tl.functions.account import (
    GetAuthorizationsRequest,
    ResetAuthorizationRequest,
)

import config
from modules import notifier
from modules.watchdog import (
    whitelist,
    _save_whitelist,
    kicked_count,
    start_time,
    is_session_older_than_24h,
    kick_unauthorized,
)

logger = logging.getLogger("tg-guard.admin")


def register_admin_handlers(client):
    @client.on(events.NewMessage(incoming=True))
    async def _on_admin_command(event):
        # Filter by sender id manually (avoids entity resolution issues)
        if event.sender_id not in config.ADMIN_USER_IDS:
            return
        text = event.raw_text or ""
        if not text.startswith(config.COMMAND_PREFIX):
            return

        cmd_body = text[len(config.COMMAND_PREFIX) :].strip()
        if not cmd_body:
            return

        logger.info(f"Admin command from {event.sender_id}: {cmd_body}")

        parts = cmd_body.split(maxsplit=1)
        command = parts[0].lower()
        args = parts[1] if len(parts) > 1 else ""

        # Delete the command message to not leave traces
        try:
            await event.delete()
        except Exception:
            pass

        try:
            if command == "status":
                await _cmd_status(client, event)
            elif command == "devices":
                await _cmd_devices(client, event)
            elif command == "kick":
                await _cmd_kick(client, event, args)
            elif command == "whitelist":
                await _cmd_whitelist(client, event, args)
            elif command == "qr":
                await _cmd_qr(client, event, args)
            elif command == "backup":
                await _cmd_backup(client, event)
            elif command == "alert-off":
                await _cmd_alert_off(client, event, args)
            else:
                await event.respond(f"Неизвестная команда: {command}")
            logger.info(f"Command '{command}' response sent")
        except Exception as e:
            logger.error(f"Error responding to command '{command}': {e}")
            try:
                await event.respond(f"Ошибка: {e}")
            except Exception:
                pass
        return

    logger.info("Registered admin command handlers")


async def _cmd_status(client, event):
    from modules.watchdog import kicked_count as kc, start_time as st

    uptime = int(time.time() - st) if st else 0
    mode = "АКТИВНЫЙ (автокик)" if is_session_older_than_24h() else "РЕЖИМ 24Ч (только уведомления)"
    msg = (
        f"📊 Статус TG-Guard\n"
        f"  Режим: {mode}\n"
        f"  Время работы: {uptime // 3600}ч {uptime % 3600 // 60}м\n"
        f"  Выгнано всего: {kc}\n"
        f"  Размер белого списка: {len(whitelist)}\n"
        f"  Админы: {config.ADMIN_USER_IDS}"
    )
    await event.respond(msg)


async def _cmd_devices(client, event):
    try:
        auths = await client(GetAuthorizationsRequest())
    except Exception as e:
        await event.respond(f"Ошибка получения списка устройств: {e}")
        return

    lines = ["📱 Активные сессии:"]
    for a in auths.authorizations:
        wl = " ✅ В БЕЛОМ СПИСКЕ" if a.hash in whitelist else " ❌ ЧУЖОЙ"
        cur = " 🤖 ЭТО БОТ" if a.current else ""
        lines.append(
            f"  • {a.device_model} | {a.system_version} | "
            f"{a.app_name} {a.app_version}\n"
            f"    IP: {a.ip} | {a.country} | Хеш: {a.hash}{wl}{cur}"
        )
    await event.respond("\n".join(lines))


async def _cmd_kick(client, event, args):
    if not args:
        await event.respond("Использование: kick <хеш>")
        return
    try:
        hash_val = int(args.strip())
    except ValueError:
        await event.respond("Хеш должен быть числом.")
        return

    if not is_session_older_than_24h():
        await event.respond(
            "⚠️ Пока нельзя выгнать — сессия бота моложе 24ч.\n"
            "Подождите окончания режима 24ч, или выгоните вручную с телефона мамы."
        )
        return

    try:
        await client(ResetAuthorizationRequest(hash=hash_val))
        await event.respond(f"✅ Выгнана сессия с хешем {hash_val}")
    except Exception as e:
        await event.respond(f"❌ Ошибка: {e}")


async def _cmd_whitelist(client, event, args):
    parts = args.split(maxsplit=1)
    if len(parts) < 2:
        await event.respond("Использование: whitelist add|rm <хеш>")
        return

    action, hash_str = parts[0].lower(), parts[1]
    try:
        hash_val = int(hash_str)
    except ValueError:
        await event.respond("Хеш должен быть числом.")
        return

    if action == "add":
        whitelist.add(hash_val)
        _save_whitelist()
        await event.respond(f"✅ Добавлен хеш {hash_val} в белый список")
    elif action == "rm":
        whitelist.discard(hash_val)
        _save_whitelist()
        await event.respond(f"✅ Удалён хеш {hash_val} из белого списка")
    else:
        await event.respond("Использование: whitelist add|rm <хеш>")


async def _cmd_qr(client, event, args):
    """Emergency QR recovery — delegates to recovery module."""
    from modules.recovery import accept_qr_token

    if not args:
        await event.respond(
            "Использование: qr <url>\n"
            "Пример: qr tg://login?token=AAAA...\n"
            "Или: qr https://t.me/login/..."
        )
        return

    result = await accept_qr_token(client, args.strip())
    await event.respond(result)


async def _cmd_backup(client, event):
    """Send session.txt and whitelist.json to admin for backup."""
    files_to_send = []
    if os.path.exists(config.SESSION_FILE):
        files_to_send.append(config.SESSION_FILE)
    if os.path.exists(config.WHITELIST_FILE):
        files_to_send.append(config.WHITELIST_FILE)

    if not files_to_send:
        await event.respond("Нет файлов для бэкапа.")
        return

    for fpath in files_to_send:
        try:
            await client.send_file(
                event.chat_id,
                fpath,
                caption=f"Бэкап: {os.path.basename(fpath)}",
            )
        except Exception as e:
            await event.respond(f"Ошибка отправки {fpath}: {e}")

    await event.respond("✅ Бэкап отправлен. ХРАНИТЕ ЭТИ ФАЙЛЫ В СЕКРЕТЕ!")


async def _cmd_alert_off(client, event, args):
    """Temporarily silence alerts."""
    try:
        hours = float(args) if args else 1.0
    except ValueError:
        hours = 1.0

    # We'll implement this via a simple flag in watchdog
    from modules import watchdog
    watchdog._alerts_silenced_until = time.time() + hours * 3600
    await event.respond(f"🔇 Уведомления отключены на {hours}ч")
