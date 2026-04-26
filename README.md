# TG-Guard — Telegram Account Defense Bot

Bot for protecting a hijacked Telegram account when 2FA password was set by attackers.

## Quick Start

### Step 1: Get API credentials

1. Go to https://my.telegram.org (use **your** account, not mom's)
2. Click "API development tools"
3. Create an application → get `api_id` and `api_hash`

### Step 2: Configure

```bash
cp .env.example .env
# Edit .env — fill in API_ID, API_HASH, ADMIN_USER_IDS
```

To find your Telegram user_id: message @userinfobot in Telegram.

### Step 3: Install dependencies

```bash
pip install -r requirements.txt
```

### Step 4: QR Login (MOST URGENT — do this while mom is still in the account)

```bash
python qr_login.py
```

Mom needs to:
1. Open Telegram → Settings → Devices → Link Desktop Device
2. Scan the QR code shown in the terminal
3. Confirm

This creates `session.txt` — the "key" to the account. **KEEP IT SECRET.**
The script writes it with owner-only permissions (`0600`).

### Step 5: Run the guard bot

```bash
python guard_bot.py
```

On first run, it will ask you to confirm which session is mom's (for the whitelist).

## How It Works

- **3-layer detection**: Telegram push (777000) + 200ms polling + raw updates
- **Auto-kick**: Any session not in the whitelist gets `resetAuthorization` immediately
- **24h mode**: For the first 24 hours after QR login, the bot can only alert (not auto-kick). Mom must kick manually from her phone.
- **Camouflage**: The bot appears as "iPhone 14 Pro" in the device list
- **Heartbeat**: Every 10 minutes, the bot sends a status message to Saved Messages

## Admin Commands

Send these commands from your Telegram account (must be in ADMIN_USER_IDS):

Commands are accepted only in a private chat with mom's account, not in groups.

| Command | Description |
|---|---|
| `!tg-guard: status` | Bot status, uptime, kick count |
| `!tg-guard: devices` | List all active sessions |
| `!tg-guard: kick <hash>` | Manually kick a session |
| `!tg-guard: whitelist add <hash>` | Add session to whitelist |
| `!tg-guard: whitelist rm <hash>` | Remove session from whitelist |
| `!tg-guard: qr <url>` | Emergency QR recovery (see below) |
| `!tg-guard: backup` | Disabled unless `ALLOW_BACKUP_COMMAND=true` |
| `!tg-guard: alert-off [hours]` | Silence alerts for N hours, max 24 (default 1) |

## Emergency QR Recovery

If mom gets kicked out of her account:

1. Mom installs Telegram on a new device
2. Chooses "Log in by QR Code"
3. She photographs the QR code or reads the URL with a QR scanner
4. She sends you the URL (SMS, call, etc.): `tg://login?token=AAAA...`
5. You send: `!tg-guard: qr tg://login?token=AAAA...`
6. Mom is logged in **without needing the 2FA password**

⚠️ QR tokens expire in ~30 seconds — act fast!

This command is disabled by default. For a one-time emergency recovery, set
`ALLOW_QR_RECOVERY=true` in `.env`, restart the bot, recover the device, then
set it back to `false`.

## Security Notes

- Keep `.env`, `session.txt`, `whitelist.json`, and generated QR images out of git.
- Do not send `session.txt` in normal chats. If you must back it up, store it
  in a password manager or encrypted vault.
- Keep `ALLOW_BACKUP_COMMAND=false` unless you need a one-time emergency backup.
- Keep `ALLOW_QR_RECOVERY=false` except during a real recovery.
- Use a Telegram 2FA cloud password that is unique and saved in a password manager.
- Review active Telegram sessions manually after setup: Settings → Devices.

## Hosting (24/7)

The bot must run continuously. Requirements:
- Python 3.10+
- Outgoing TCP to `149.154.0.0/16` (Telegram DC)
- Process supervisor (systemd / PM2 / nohup)

**Working options**: Oracle Cloud Free Tier, GCP e2-micro, fly.io, any VPS, Raspberry Pi, old Android+Termux, PythonAnywhere Hacker ($5/mo)

**NOT working**: PythonAnywhere Free (blocks Telegram), Heroku free (dead), Replit free (no always-on)

### systemd example (Linux)

```ini
# /etc/systemd/system/tgguard.service
[Unit]
Description=TG-Guard Bot
After=network.target

[Service]
Type=simple
User=ubuntu
WorkingDirectory=/opt/tg-guard
ExecStart=/usr/bin/python3 guard_bot.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl enable tgguard
sudo systemctl start tgguard
sudo journalctl -u tgguard -f  # view logs
```

## Parallel Recovery Track

While the bot protects the account, also:
1. Email recover@telegram.org with account details and proof of ownership
2. If mom had a recovery email before the hack, save any Telegram notification emails as evidence

## File Reference

| File | Purpose |
|---|---|
| `qr_login.py` | One-time QR login to obtain StringSession |
| `guard_bot.py` | Main bot — orchestrates all modules |
| `config.py` | Configuration (from .env) |
| `modules/watchdog.py` | Detection + kick logic |
| `modules/admin.py` | Remote admin commands |
| `modules/recovery.py` | Emergency QR recovery |
| `modules/notifier.py` | Notifications (Saved Messages + admin DM) |
| `session.txt` | StringSession — **NEVER share this** |
| `whitelist.json` | Hashes of allowed sessions |
