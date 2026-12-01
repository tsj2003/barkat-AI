# BOL database combo (2025–2026)

BOL is shop OS + multi-tenant SaaS + GSP/IRP. Fiscal facts (invoices,
khata, GST paise, `stock_moves`) must live in an ACID relational ledger
with tenant isolation from **server** auth — never from a browser-supplied
id, and never from a document store.

## Decision

| Layer | Engine | Why |
|---|---|---|
| **Source of truth** | **PostgreSQL** | Multi-tenant SaaS default: ACID, integer money, joins for GST/ledger/aging, Row-Level Security later, Azure-native. Indian GST products at scale (e.g. GimBooks) run managed Postgres, not Cosmos. |
| **Cache only** | **Redis** (optional) | Dashboard/session/rate-limit acceleration. Losing Redis must not change stock, khata, or IRN. Already optional via `REDIS_URL`. |
| **Offline / local** | **SQLite** (kept) | Shop counter must finalize when cloud DB is down. One file per dukaan (`bol.db`, `data/shops/{slug}.db`, `bol-accounts.db`). Do not delete these files. Sync/outbox to Postgres is leftover work. |

**Not chosen**

- **Cosmos DB / Mongo** — partition-scoped transactions; wrong for invoice + stock + khata + GST in one HAAN commit.
- **MySQL** — fine OLTP, but no Postgres-style RLS for pooled tenancy.
- **SQL Server** — extra lock-in; BOL is not an MSSQL shop.
- **SQLite-on-App-Service-disk** — known durability risk; design cloud books for **Azure Database for PostgreSQL Flexible Server**.
- **Second ERP database** / vendoring `inventory_erp_system` — inventory stays `app/stock.py` + append-only `stock_moves` on the **same** shop book.

## How it is wired today

- **Default (dev):** `DATABASE_URL` empty → SQLite, unchanged. App boots without Docker.
- **Postgres:** set `DATABASE_URL`. Accounts live in schema `accounts`. Each shop book is schema `shop_<slug>` (search_path), still selected via `db.set_book(path)` from the session — not from the client.
- **`BOL_DB=sqlite|postgres|auto`:** `auto` uses Postgres iff `DATABASE_URL` is set.
- Money stays **integer paise**. `REAL`/`DOUBLE PRECISION` is only for qty/rates already on SQLite.

## Local Postgres + Redis

```bash
docker compose up -d
```

Point `.env` (do not commit real passwords):

```
DATABASE_URL=postgresql://bol:bol@127.0.0.1:5433/bol
REDIS_URL=redis://127.0.0.1:6379/0
BOL_DB=auto
DATABASE_PATH=bol.db
```

Compose password `bol` is **local-dev only**.

Without compose, SQLite paths still work.

## Azure (later — do not provision from this pass)

Production target: **Azure Database for PostgreSQL Flexible Server**
(not Cosmos, not Cosmos DB for PostgreSQL / Citus on the retirement path).
Use `sslmode=require` in `DATABASE_URL`. Redis: Azure Cache for Redis if
the cache tier is needed. Do not put SQLite files on App Service B1 local disk
as cloud truth.

This repo does **not** create a paid Flexible Server here.

## Leftover work

- Import existing `data/shops/*.db` / `bol.db` rows into Postgres schemas.
- Outbox sync: local SQLite HAAN → cloud Postgres (conflict-safe; never fake IRN).
- Postgres Row-Level Security as a second isolation belt (auth context already required).
- Dual-dialect **incremental** migrations after v21 (`app/schema_postgres.py` HEAD
  must stay in lockstep with `app/migrations.py`).
- PgBouncer when App Service connection fan-out appears.
- RAG FTS5 is SQLite-only; Postgres uses a plain `rag_chunks` table (LIKE / exact).
