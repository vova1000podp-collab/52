"""
QR-login script — run ONCE to obtain StringSession.
Mom scans the QR from her Telegram app (Settings → Devices → Link Desktop Device).
The session is saved to session.txt for use by guard_bot.py.
"""

import asyncio
import os
import subprocess
import sys

import qrcode

from telethon import TelegramClient
from telethon.sessions import StringSession

import config


def _copy_to_clipboard(text: str):
    """Try to copy text to Windows clipboard. Silent if fails."""
    try:
        subprocess.run(
            ["clip"],
            input=text.encode("utf-16le"),
            check=True,
            shell=True,
        )
        return True
    except Exception:
        return False


async def main():
    if not config.API_ID or not config.API_HASH:
        print("ERROR: Set API_ID and API_HASH in .env first!")
        print("Get them from https://my.telegram.org → API development tools")
        sys.exit(1)

    print("=" * 60)
    print("  TG-GUARD: QR Login")
    print("  This script creates a StringSession for guard_bot.py")
    print("=" * 60)
    print()
    print("INSTRUCTIONS for mom:")
    print("  1. Open Telegram on her phone")
    print("  2. Go to Settings → Devices → Link Desktop Device")
    print("  3. Scan the QR code shown below")
    print()

    client = TelegramClient(
        StringSession(),
        config.API_ID,
        config.API_HASH,
        device_model=config.DEVICE_CAMOUFLAGE["device_model"],
        system_version=config.DEVICE_CAMOUFLAGE["system_version"],
        app_version=config.DEVICE_CAMOUFLAGE["app_version"],
        lang_code=config.DEVICE_CAMOUFLAGE["lang_code"],
        system_lang_code=config.DEVICE_CAMOUFLAGE["system_lang_code"],
    )

    await client.connect()

    print()
    print("=" * 60)
    print("  КАК ЭТО БУДЕТ РАБОТАТЬ:")
    print("=" * 60)
    print("  1. Позвоните маме по телефону (голосом)")
    print("  2. Скажите 'открой Telegram со мной в переписке'")
    print("  3. Нажмите ENTER здесь — я сгенерирую ссылку")
    print("  4. СРАЗУ скопируйте ссылку и отправьте маме")
    print("  5. Мама ДОЛЖНА нажать в течение 20 секунд")
    print("  6. Если не успели — нажмите ENTER снова для новой ссылки")
    print("=" * 60)
    print()
    input("Нажмите ENTER когда мама готова (на связи с вами по телефону)...")
    print()

    qr = await client.qr_login()

    qr_png_path = os.path.join(os.path.dirname(__file__), "qr_for_mom.current.png")

    def _show_qr(url: str, attempt: int):
        qr_img = qrcode.QRCode(box_size=10, border=4)
        qr_img.add_data(url)
        qr_img.make(fit=True)

        # Save PNG for easy sending to mom
        try:
            img = qr_img.make_image(fill_color="black", back_color="white")
            img.save(qr_png_path)
            os.chmod(qr_png_path, 0o600)
        except Exception as e:
            print(f"(could not save PNG: {e})")

        # Terminal ASCII
        ascii_qr = qrcode.QRCode(box_size=1, border=1)
        ascii_qr.add_data(url)
        ascii_qr.make(fit=True)

        # Copy URL to clipboard automatically
        copied = _copy_to_clipboard(url)

        print(f"\n⚡ [QR #{attempt}] — отправляйте СЕЙЧАС, живёт 20-30 секунд!")
        print()
        ascii_qr.print_ascii(invert=True)
        print()
        print(f"📷 QR-картинка сохранена: {qr_png_path}")
        print(f"   Отправьте маме ЭТУ КАРТИНКУ в Telegram")
        print(f"   Мама: сохранит в галерею → Настройки→Устройства→")
        print(f"   Подключить устройство → значок ГАЛЕРЕИ в сканере")
        print()
        print(f"🔗 Или ссылка{' (уже в буфере обмена)' if copied else ''}:")
        print(f"   {url}")
        print("-" * 60)

    # Loop: refresh token every 25s until scanned
    max_attempts = 40  # ~17 minutes total
    scanned = False
    for attempt in range(1, max_attempts + 1):
        _show_qr(qr.url, attempt)
        try:
            # Wait max 25s — then recreate token (server-side expiry ~30s)
            await qr.wait(25)
            scanned = True
            break
        except (asyncio.TimeoutError, asyncio.CancelledError):
            # Token expired — refresh with a fresh one
            try:
                await qr.recreate()
            except Exception:
                # If recreate fails, make a completely new qr_login
                qr = await client.qr_login()
            continue
        except Exception as e:
            print(f"Error: {e}. Refreshing QR...")
            try:
                await qr.recreate()
            except Exception:
                qr = await client.qr_login()
            continue

    if not scanned:
        print("All attempts expired. Run the script again.")
        await client.disconnect()
        sys.exit(1)

    # Successfully logged in
    string_session = client.session.save()
    fd = os.open(config.SESSION_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(string_session)
    os.chmod(config.SESSION_FILE, 0o600)

    print()
    print("=" * 60)
    print("  SUCCESS! StringSession saved to session.txt")
    print("=" * 60)
    print()

    # Show current authorizations so we can identify mom's session
    from telethon.tl.functions.account import GetAuthorizationsRequest

    auths = await client(GetAuthorizationsRequest())
    print("Current active sessions:")
    print("-" * 60)
    for i, a in enumerate(auths.authorizations):
        marker = " ← THIS BOT" if a.current else ""
        print(
            f"  [{i}] {a.device_model} | {a.system_version} | "
            f"{a.app_name} {a.app_version} | "
            f"IP: {a.ip} | Country: {a.country} | "
            f"Hash: {a.hash}{marker}"
        )
    print("-" * 60)
    print()
    print("NOTE: The bot session appears as 'iPhone 14 Pro' (camouflage).")
    print("Mom's real session is the one that's NOT 'current' and NOT this bot.")
    print()
    print("When you run guard_bot.py for the first time,")
    print("it will ask you to confirm which session is mom's.")
    print()

    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
