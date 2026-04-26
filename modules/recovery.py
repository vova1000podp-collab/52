"""
Emergency QR recovery module — authorize a new device without 2FA password.

How it works:
1. Mom opens Telegram on a new device → "Log in by QR Code"
2. She photographs the QR / reads the URL (tg://login?token=... or https://t.me/login/...)
3. She sends the URL to you (via SMS, call, etc.)
4. You send: !tg-guard: qr <url>
5. Bot extracts the token, calls auth.AcceptLoginTokenRequest
6. Mom's new device is authorized without needing 2FA
"""

import base64
import logging
import time
from urllib.parse import urlparse, parse_qs

from telethon.errors import (
    AuthTokenExpiredError,
    AuthTokenInvalidError,
    AuthTokenAlreadyAcceptedError,
    FloodWaitError,
)
from telethon.tl.functions.auth import AcceptLoginTokenRequest
from telethon.tl.functions.account import GetAuthorizationsRequest

import config
from modules import notifier
from modules.watchdog import whitelist, _save_whitelist

logger = logging.getLogger("tg-guard.recovery")


def _extract_token_from_url(url: str) -> bytes | None:
    """Extract and decode the login token from a QR URL.

    Supported formats:
    - tg://login?token=AAAA...
    - https://t.me/login/AAAA...
    - Just the raw base64 token
    """
    url = url.strip()

    # Format: tg://login?token=...
    if url.startswith("tg://login"):
        parsed = urlparse(url)
        params = parse_qs(parsed.query)
        token_b64 = params.get("token", [None])[0]
        if token_b64:
            try:
                return base64.urlsafe_b64decode(token_b64 + "=" * (-len(token_b64) % 4))
            except Exception as e:
                logger.error(f"Failed to decode tg:// token: {e}")
                return None

    # Format: https://t.me/login/... or t.me/login/...
    if "t.me/login" in url:
        parts = url.rstrip("/").split("/")
        token_b64 = parts[-1]
        try:
            return base64.urlsafe_b64decode(token_b64 + "=" * (-len(token_b64) % 4))
        except Exception as e:
            logger.error(f"Failed to decode t.me/login token: {e}")
            return None

    # Maybe it's just the raw base64 token
    try:
        decoded = base64.urlsafe_b64decode(url + "=" * (-len(url) % 4))
        if len(decoded) >= 16:  # tokens are at least 16 bytes
            return decoded
    except Exception:
        pass

    return None


async def accept_qr_token(client, url: str) -> str:
    """Accept a QR login token and authorize a new device.

    Returns a status message string.
    """
    token_bytes = _extract_token_from_url(url)
    if token_bytes is None:
        return (
            "❌ Не удалось распознать токен в URL.\n"
            "Ожидаемые форматы:\n"
            "  tg://login?token=AAAA...\n"
            "  https://t.me/login/AAAA...\n"
            "  Или сырой base64-токен"
        )

    try:
        result = await client(AcceptLoginTokenRequest(token=token_bytes))
        logger.info(f"QR token accepted! New authorization hash: {result}")

        # After accepting, find the new session and add it to whitelist
        await _add_new_session_to_whitelist(client)

        return (
            "✅ QR-ТОКЕН ПРИНЯТ!\n"
            "Новое устройство мамы должно быть вшедшим в аккаунт.\n"
            "Новая сессия добавлена в белый список."
        )

    except AuthTokenExpiredError:
        return "❌ QR-токен просрочен. Токены живут ~30 секунд. Попробуйте снова быстрее!"
    except AuthTokenInvalidError:
        return "❌ QR-токен недействителен. Проверьте, что скопировали весь URL."
    except AuthTokenAlreadyAcceptedError:
        return "⚠️ QR-токен уже принят. Устройство, вероятно, уже вошло."
    except FloodWaitError as e:
        return f"❌ FloodWait: нужно подождать {e.seconds} секунд."
    except Exception as e:
        logger.error(f"Unexpected error accepting QR token: {e}")
        return f"❌ Ошибка: {e}"


async def _add_new_session_to_whitelist(client):
    """After QR recovery, find the newly created session and whitelist it."""
    try:
        auths = await client(GetAuthorizationsRequest())
        # The newest non-current session is likely mom's new device
        non_current = [a for a in auths.authorizations if not a.current and a.hash not in whitelist]
        if non_current:
            # Sort by date_created descending — newest first
            newest = sorted(non_current, key=lambda a: a.date_created.timestamp(), reverse=True)[0]
            whitelist.add(newest.hash)
            _save_whitelist()
            logger.info(f"Auto-whitelisted new session: {newest.hash} ({newest.device_model})")
            await notifier.notify_all(
                client,
                f"🆕 Новая сессия автоматически добавлена в белый список:\n"
                f"  {newest.device_model} | {newest.system_version}\n"
                f"  IP: {newest.ip} | Хеш: {newest.hash}"
            )
    except Exception as e:
        logger.error(f"Error auto-whitelisting new session: {e}")
