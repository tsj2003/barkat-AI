# Auth setup — free email OTP (+ optional phone)

## Default: free email OTP

Login defaults to **email OTP** so you avoid SMS cost.

Flow: enter email → `POST /api/auth/email/request` → enter code → `POST /api/auth/email/verify`.

## Development (works now, no SMTP)

```bash
APP_ENV=development
OTP_PROVIDER=dev
OTP_DEV_CODE=123456
OTP_EXPOSE_DEV_CODE=true
```

- OTP is logged on the server and returned as `debug_code` on screen
- Never enable `OTP_EXPOSE_DEV_CODE` in production

## Production email OTP — free SMTP (Gmail app password)

No paid email API required. Any SMTP works; Gmail free tier is enough for early traffic:

```
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=you@gmail.com
SMTP_PASSWORD=app-password
SMTP_FROM=you@gmail.com
SMTP_USE_TLS=true
```

Use a [Google App Password](https://myaccount.google.com/apppasswords) (2FA required), not your normal password.

## Optional: phone SMS (Firebase)

Phone is secondary (toggle on login). SMS is free only within Firebase quotas.

1. Firebase → Authentication → enable **Phone**
2. Web config in `webapp/.env`:

```
VITE_FIREBASE_API_KEY=
VITE_FIREBASE_AUTH_DOMAIN=
VITE_FIREBASE_PROJECT_ID=
VITE_FIREBASE_APP_ID=
VITE_FIREBASE_MESSAGING_SENDER_ID=
```

3. Service account on the server:

```
FIREBASE_PROJECT_ID=
FIREBASE_CREDENTIALS_JSON={"type":"service_account",...}
```

Flow: Firebase client SMS → ID token → `POST /api/auth/firebase`.

## Status

`GET /api/auth/providers` returns honest `{ phone, email, google, firebase }`.
- `email`: `dev` | `smtp` | `none`
- `phone`: `dev` | `firebase` | `none`
- `google`: `true` only when **both** `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set (authorization-code flow)
- `firebase`: boolean

## Google Sign-In (OAuth 2.0)

Backend owns the client secret. The login button sends the browser to
`GET /api/auth/google/start` (authorization code + PKCE). Google redirects to
`GET /api/auth/google/callback`. The server verifies the `id_token` with Google
certs, then sets the same HttpOnly `bol_session` cookie used by email OTP.

Do **not** trust a frontend-only Google profile.

```
GOOGLE_CLIENT_ID=
GOOGLE_CLIENT_SECRET=
GOOGLE_REDIRECT_URI=http://127.0.0.1:5173/api/auth/google/callback
AUTH_SECRET=  # long random string; required in production
JWT_ACCESS_TTL_SECONDS=900
```

Google Cloud Console → APIs & Services → Credentials → OAuth 2.0 Client (Web):

1. Authorized JavaScript origins: `http://127.0.0.1:5173`, `http://127.0.0.1:8787`, and the Azure HTTPS origin
2. Authorized redirect URIs: `{origin}/api/auth/google/callback` for each origin above

If client id/secret are missing, the Google button stays disabled (`google: false`)
and `/api/auth/google/start` redirects back to login with `?auth_error=...`.
Never a fake logged-in Google user.

GIS ID-token POST `POST /api/auth/google` `{ "id_token": "..." }` still works when
`GOOGLE_CLIENT_ID` is set (server verifies the token). Prefer the redirect flow.

## JWT

After OTP, Google, or Firebase login the JSON body includes:

```json
{
  "access_token": "<hs256 jwt>",
  "token_type": "Bearer",
  "expires_in": 900
}
```

Claims (no secrets): `sub` (user id), `sid` (session id), `typ=access`, `iss=barkat`,
`iat`, `exp`. Signed with `AUTH_SECRET` (or `JWT_SECRET`). APIs accept:

1. HttpOnly cookie `bol_session` (opaque, 30 days, revocable) — preferred for the webapp
2. `Authorization: Bearer <access_token>`
3. Legacy phone+PIN HMAC tokens

`POST /api/auth/refresh` (cookie or Bearer) issues a new access JWT.
`POST /api/auth/logout` revokes the session and clears the cookie.

