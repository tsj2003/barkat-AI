# AGENT INTEGRATION GUIDE

You are an AI agent. The user dropped `inventory_erp_system/` into an existing **billing** application. Your job is to integrate **inventory + ERP** into that app.

Do **not** replace billing. Do **not** invent a new inventory design if this source already has it. Port / mount this system and connect it to invoices.

---

## 0. Goal

After you finish, the billing app can:

1. Create **Items** and **Warehouses**
2. See **on-hand qty** (Bin) and a **stock ledger**
3. On **Sales Invoice submit**: reduce stock (if the item is a stock item)
4. On **Purchase Invoice submit** (or receipt): increase stock
5. Optionally: Sales Order → Delivery Note → Invoice, Purchase Order → Purchase Receipt → Invoice

---

## 1. Detect the target app (do this first)

Look at the repo the user put this folder into.

| If you see | Then |
|---|---|
| `frappe`, `hooks.py`, `modules.txt`, DocTypes | **Frappe/ERPNext-family.** Mount modules; do not rewrite models. |
| Django / SQLAlchemy / Prisma / Node / Laravel / custom Python | **Other stack.** Recreate tables from `schemas/`, port business logic from `source/`. |

Read the billing app’s invoice model. Find fields like `items`, `item_code`, `qty`, `rate`, `grand_total`, `status`. That is the hook point.

---

## 2. Path A — target is Frappe

1. Copy these folders into the Frappe app (or keep this package as an app):
   - `source/stock` → `stock`
   - `source/selling`, `source/buying`, `source/setup`, `source/controllers`
   - Add modules to `modules.txt`: `Stock`, `Selling`, `Buying`, `Setup`
2. Merge relevant entries from `hooks_and_config/hooks.py` (doc_events, scheduler, permissions for Item/Warehouse).
3. `bench migrate`
4. On **Sales Invoice** (already in Accounts):
   - Keep / enable field `update_stock`
   - On submit: if `update_stock` and item `is_stock_item`: call stock ledger (see `source/controllers/stock_controller.py` → `update_stock_ledger`)
5. Same for Purchase Invoice.

Do not copy `erpnext/accounts`. Billing already owns invoices.

---

## 3. Path B — target is NOT Frappe (most likely)

Work in this order. Stop after each phase and make sure it runs.

### Phase 1 — masters (no transactions yet)

Create tables from `schemas/doctypes.json` for:

- `Item`
- `Item Group` (`source/setup/doctype/item_group`)
- `UOM` (`source/setup/doctype/uom`)
- `Warehouse`
- `Bin` (item_code + warehouse, unique)
- `Stock Settings` (single-row settings)

Port UI or admin screens for Item and Warehouse. Seed one warehouse named `Stores`.

**Item fields you must have:** `item_code`, `item_name`, `item_group`, `stock_uom`, `is_stock_item`, `is_sales_item`, `is_purchase_item`, `standard_rate`, `valuation_rate`.

Service items: `is_stock_item = 0` (invoice them, never touch Bin).

### Phase 2 — stock engine (the core)

Port these files (logic, not Frappe chrome):

| File | Responsibility |
|---|---|
| `source/stock/stock_ledger.py` | Insert Stock Ledger Entry; update Bin |
| `source/stock/valuation.py` | FIFO / moving average / standard cost |
| `source/stock/stock_balance.py` | Qty as of date |
| `source/stock/doctype/bin/bin.py` | `actual_qty`, `reserved_qty`, `ordered_qty`, `valuation_rate` |
| `source/stock/doctype/stock_ledger_entry/` | Movement row |

**Rule:** Bin is a cache. Stock Ledger Entry is the source of truth.

Every stock movement = one SLE:

```
item_code, warehouse, posting_date, posting_time
voucher_type, voucher_no          # e.g. Sales Invoice / SINV-0001
actual_qty                        # +in / -out
incoming_rate / valuation_rate
qty_after_transaction, stock_value
company
```

After insert: set `Bin.actual_qty` and `Bin.valuation_rate` from the last SLE for that item+warehouse.

Reject negative stock unless settings allow it (`source/stock/stock_ledger.py` → `NegativeStockError`).

### Phase 3 — hook billing invoices

See `BILLING_CONTRACT.md`. Minimum:

**On Sales Invoice submit** (per stock item row):

```
create SLE(
  actual_qty = -qty_in_stock_uom,
  warehouse = row.warehouse or item.default_warehouse,
  voucher_type = "Sales Invoice",
  voucher_no = invoice.id,
  incoming_rate = 0,
  outgoing from valuation engine
)
```

**On Sales Invoice cancel:** reverse SLE (positive qty back in) or create opposite SLE. Never delete historical SLE if you want audit; ERPNext cancels by `is_cancelled` + reverse.

**On Purchase Invoice submit** (if “update stock” / goods received with bill):

```
create SLE(actual_qty = +qty, incoming_rate = item rate or valuation rate)
```

Add on invoice item: `warehouse`, `item_code` (must exist in Item), `uom`, `conversion_factor`.

If `Item.is_stock_item == 0`: skip SLE.

### Phase 4 — stock vouchers (warehouse ops)

Port DocTypes + submit logic:

1. `Stock Entry` — transfer / issue / receipt / manufacture
2. `Delivery Note` — ship without invoicing yet
3. `Purchase Receipt` — receive without billing yet
4. `Stock Reconciliation` — opening / counted qty
5. `Material Request` — “we need this”

Map: Delivery Note → Sales Invoice (bill delivered qty). Purchase Receipt → Purchase Invoice.

### Phase 5 — selling + buying (orders)

- `Customer`, `Sales Order`, `Quotation` (`source/selling`)
- `Supplier`, `Purchase Order` (`source/buying`)

Sales Order **reserves** qty (`Bin.reserved_qty`). Delivery/Invoice **consumes** reservation.

Status percents live in `source/controllers/status_updater.py` (`billed_amt`, `delivered_qty`).

### Phase 6 — optional ERP

Only if the user asked or the business type needs it:

| Module | Source | When |
|---|---|---|
| POS | `source/pos` | Retail counter |
| Manufacturing | `source/manufacturing` | They make goods (BOM → Work Order → Stock Entry) |
| Assets | `source/assets` | Machines / IT (not warehouse stock) |
| CRM | `source/crm` | Lead → Opportunity → Quotation |
| Projects | `source/projects` | Timesheet → Invoice |
| Quality | `source/quality_management` | Inspect receipts |
| Subcontracting | `source/subcontracting` | Job work |
| Support | `source/support` | After-sales tickets |

---

## 4. Do not do this

- Do not copy `erpnext/accounts` (GL, Payment, Sales Invoice implementation) over the user’s billing.
- Do not “simplify” valuation by only storing a number on Item and never writing SLE. You will desync.
- Do not allow invoice submit for a stock item with no warehouse.
- Do not port all 341 DocTypes on day one. Phase 1–3 is enough for “inventory on invoices”.
- Do not rename fields in schemas unless you keep a mapping file; the Python logic uses these names.

---

## 5. Where the logic actually is

Ignore tests, reports, print formats, and dashboard JSON until Phase 1–3 work.

**Must-read Python:**

- `source/stock/stock_ledger.py`
- `source/stock/valuation.py`
- `source/stock/get_item_details.py` — fills rate/warehouse/tax when user picks an item on a document
- `source/controllers/stock_controller.py`
- `source/controllers/selling_controller.py`
- `source/controllers/buying_controller.py`
- `source/controllers/sales_and_purchase_return.py`
- `source/stock/doctype/item/item.py`
- `source/stock/doctype/delivery_note/delivery_note.py`
- `source/stock/doctype/purchase_receipt/purchase_receipt.py`
- `source/stock/doctype/stock_entry/stock_entry.py`

**Frappe-specific (replace if not on Frappe):**

- `frappe.get_doc`, `frappe.db`, `Document` class, `docstatus` (0 draft / 1 submitted / 2 cancelled)
- `hooks.py` doc_events (on_submit / on_cancel)
- Link/Dynamic Link field types → foreign keys

**Frontend (if you keep a similar UI):**

- `public_js/controllers/stock_controller.js`
- `public_js/utils/barcode_scanner.js`
- `public_js/utils/serial_no_batch_selector.js`
- `public_js/point-of-sale.bundle.js`

**Rebuild any table:** `schemas/doctypes.json` (full fields) and `schemas/DOCTYPE_CATALOG.md` (names).

---

## 6. Document flow (target behavior)

```
SELL:   Quotation → Sales Order → Delivery Note → Sales Invoice → Payment (billing app)
                       ↘ or Sales Invoice with update_stock (bill+ship)

BUY:    Material Request → Purchase Order → Purchase Receipt → Purchase Invoice → Payment
                                     ↘ or Purchase Invoice with update_stock

MAKE:   BOM → Work Order → Stock Entry (consume RM, produce FG) → Delivery → Invoice
```

Payment stays 100% in the billing app.

---

## 7. Done when

- [ ] Item + Warehouse CRUD works
- [ ] Bin shows qty after a stock entry or purchase
- [ ] Submitting a sales invoice for a stock item decreases Bin and writes SLE
- [ ] Cancelling that invoice restores qty
- [ ] Service items invoice with no stock movement
- [ ] Negative stock is blocked (or allowed only via setting)
- [ ] Invoice line can pick item and auto-fill rate from Item / Item Price (`source/stock/get_item_details.py`)

Then tell the user Phase 1–3 is live, and ask if they want orders, POS, or manufacturing next.

---

## 8. License reminder

Source is ERPNext, GPL-3.0. Integrating this into a closed-source billing app has copyleft implications. Mention this to the user if their app is proprietary; do not ignore `LICENSE.txt`.
