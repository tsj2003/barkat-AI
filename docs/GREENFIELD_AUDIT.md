# Greenfield foundation audit

Date: 2026-09-14. Plan: production-grade User→Business→Branch + React webapp.

## Reusable engines (keep)

| Module | Purpose |
|--------|---------|
| `extract` | Utterance → draft; rules first; optional LLM gaps |
| `rule_parser` | Deterministic Hinglish parse |
| `stamping` | HAAN commit: invoice, stock, khata, PDF |
| `gst` | Sole money math (paise) |
| `khata` / `stock` / `pdf` | Ledger, inventory, paper |
| `compliance/*` | IRP/GSP; independent of HAAN |
| `rbac` / `plans` | Roles and entitlements (re-scope to business) |

## Conflicts with User → Business → Branch

1. `accounts.py`: phone PRIMARY KEY → one slug; docstring one-login=one-shop
2. Middleware: JWT `shop` claim → single book; no business switcher
3. `shop` table: singleton `id=1` per book
4. No `branches` entity
5. Plans/RBAC keyed by slug, not business_id
6. Tests: two phones = two shops; duplicate phone = 409

## Stay behind repositories

Book-scoped handlers that only use `db.get_conn()` — inject active business/branch context later.

## Must change in auth/registry

Schema, token claims, signup/login/me, multi-business membership, default branch creation, middleware book selection, auth tests.

## Persistence philosophy

Interfaces now → SQLite implementation now → PostgreSQL later. Domain must not know the DB engine.

## API gaps (new prefixes)

`/api/auth/*`, `/api/businesses/*`, `/api/dashboard/*`, `/api/voice/*` — plus typed contracts for existing domain routes.
