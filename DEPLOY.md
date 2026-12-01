# Launch day — Bol ko phone par kaise chalayen

The counter is a **phone app** for the dukaan. One rule decides everything:

> **Browser ka mic (Boliye button) sirf HTTPS par chalta hai.** Plain
> `http://192.168.x.x` par Chrome/Android mic block kar deta hai. Isliye
> Bol ko HTTPS ke peeche deploy karo — neeche sabse aasaan 3 raste hain.

## Rasta 1 — Cloudflare quick tunnel (5 minute, free, aaj ke liye)

Shop PC / kisi bhi machine par:

```bash
pip install -r requirements.txt
uvicorn app.main:app --port 8787

# doosre terminal me:
brew install cloudflared          # (ya apt install cloudflared)
cloudflared tunnel --url http://localhost:8787
```

Cloudflared ek `https://<random>.trycloudflare.com` URL deta hai. Wahi URL
phone par kholo → **Boliye button mic maangta hai → allow dabao → bol do.**
URL har restart par badalta hai — demo/launch din ke liye perfect, permanent
dukaan ke liye Rasta 2.

## Rasta 2 — chhota VPS + Caddy (permanent, ~₹300/mahina)

```bash
# VPS par (Ubuntu):
apt install caddy
# /etc/caddy/Caddyfile:
#   bol.aapkadomain.com {
#       reverse_proxy localhost:8787
#   }
systemctl reload caddy            # HTTPS cert khud ban jaata hai
```

Bol ko systemd service banao (`WorkingDirectory` jahan bolbill repo hai).
sqlite + WAL ko **real disk** chahiye — containers me ephemeral disk mat
lo (Rasta 3 me persistent disk lena mat bhoolo).

## Rasta 3 — Render / Railway / Fly (free-ish tier)

FastAPI service + **persistent disk mount** zaroori (sqlite file wahin
rehti hai). Repo root = start command
`uvicorn app.main:app --host 0.0.0.0 --port $PORT`. Free tier sone ke liye
theek, dukaan ke production ke liye disk+backup ke saath plan lo.

## Pehli baar (har raste me same)

1. URL kholo → **"nayi dukaan? naya account banao"** → dukaan ka naam,
   mobile number, 4-digit PIN. Bas — kitab khuli milti hai.
2. **Kitab** room: apne saaman (naam, unit, bhav, GST%) aur party jodo.
   Bol bolte hi seekhta hai ("bag" jaisi aliases khud lag jaati hain).
3. **दुकान Shop** room: GSTIN, phone, city — aur **UPI ID** daalo; usi
   waqt se har cash bill par scan-karo UPI QR chapta hai.
4. Phone browser → "Add to Home screen" → Bol app ki tarah khulta hai.

### Purani Junia kitab (legacy `bol.db`) ko login dena

```bash
.venv/bin/python -m app.accounts <10-digit-mobile> <4-digit-pin> --slug junia
```

## Environment (sab optional — khaali .env bhi chalta hai)

| Var | Default | Kaam |
|---|---|---|
| `ACCOUNTS_DB_PATH` | `bol-accounts.db` | doorkeeper registry (logins→books) |
| `DATABASE_URL` | empty | Postgres (accounts + shop schemas). Empty = SQLite files. See `docs/DATABASE.md` |
| `REDIS_URL` | empty | optional cache only — never stock/khata/IRN |
| `SHOPS_DIR` | `data/shops` | har dukaan ki alag sqlite kitab |
| `DATABASE_PATH` | `bol.db` | legacy junia book |
| `STT_DRIVER` | `browser` | `sarvam` (key lagao) ya `local` (Bol-kaan weights) |
| `EXTRACTOR_LLM` | `none` | `local` (Bol-munim) / rented plugs |

## Backup = 3 cheezein copy karo

`bol-accounts.db` + `data/shops/` + `bol.db`. Din me ek baar `cp -r` kaafi
hai (WAL ke saath `sqlite3 .backup` behtar). Khata kabhi cloud me nahi.

## Imaandari ka note (mic)

Browser ear (Chrome Web Speech) audio ko Google ke servers par samajhta
hai — uttam privacy nahi. Sovereign rasta: `STT_DRIVER=local` + Bol-kaan
weights (`models/README.md` me IndicConformer/Qwen3 ke free, khule
checkpoints likhe hain). Jab tak weights nahi, rules-engine + confirmation
loop hi Bol ka dil hai — wo poori tarah aapke server par rehta hai.

## Auth kaisa hai

- Login = 10-digit mobile + 4-digit PIN; PIN **scrypt-hashed**, kabhi plain
  store nahi.
- Session = HMAC-signed token (30 din), stdlib crypto, koi third-party auth
  service nahi.
- Har API route darwaze ke peeche; bill PDF bhi — link me token dukaan se
  bahar kaam nahi karta (doosri dukaan ka token uske bill par 404 deta hai).
- Google OAuth baad me plug hoga (Google ki brand verification 2–3 din
  leti hai, isliye launch par phone+PIN hi sahi tha).

## Mic localhost par nahi chal raha? Bol-kaan on karo (sovereign ear)

Chrome ka browser-mic (Web Speech) audio **Google ke server** par bhejta
hai aur **localhost/127.0.0.1 par `network` error** deta hai (Chromium
bug). Teen raste:

1. **Bol-kaan (recommended, offline, sovereign):** local Whisper ear.
   ```bash
   .venv/bin/python -m app.extractors.local_stt --download   # ek baar, ~460MB
   echo "STT_DRIVER=local" >> .env &&  # restart server
   ```
   Ab Boliye HAR jagah chalega — localhost, LAN IP, tunnel, bina internet.
   Browser sirf WAV record karta hai; pehchaan tumhare server par hoti hai.
   Health check: `.venv/bin/python -m app.extractors.local_stt --test`
2. **cloudflared tunnel (5 min):** `cloudflared tunnel --url http://localhost:8787`
   — public https par Chrome ka mic khud chal jaata hai.
3. Kuch mat karo — type karo. Pad ka rasta to waise bhi wahi hai.
