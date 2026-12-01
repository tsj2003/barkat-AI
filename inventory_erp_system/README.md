# Inventory + ERP system (move this folder)

Drop **this whole folder** into your existing billing app. Then tell your AI agent:

> Read `inventory_erp_system/AGENT_INTEGRATION.md` and integrate inventory + ERP into this billing app. Do not rewrite billing. Wire stock to invoices.

This package is the **full source** of ERPNext inventory and related ERP modules (Stock, Selling, Buying, Manufacturing, Assets, CRM, Projects, Quality, Subcontracting, Support, Maintenance, POS). **Accounts / invoicing is not included** — that is your billing software.

License: GNU GPL v3 (same as ERPNext). See `LICENSE.txt`.

---

## What is in here

| Path | What it is |
|---|---|
| `AGENT_INTEGRATION.md` | **Read this first if you are an AI agent.** Step-by-step integrate plan. |
| `DATA_MODEL.md` | Core tables and how qty / value move. |
| `BILLING_CONTRACT.md` | What your invoice must call on submit / cancel. |
| `source/stock/` | Full inventory system (Item, Warehouse, Bin, SLE, Delivery Note, …). |
| `source/selling/` | Customer, Quotation, Sales Order. |
| `source/buying/` | Supplier, RFQ, Purchase Order. |
| `source/manufacturing/` | BOM, Work Order, Production Plan. |
| `source/assets/` | Fixed assets + depreciation. |
| `source/crm/` | Lead, Opportunity. |
| `source/projects/` | Project, Task, Timesheet (billable). |
| `source/pos/` | Point of sale (counter billing + stock). |
| `source/quality_management/` | Quality goals, reviews, NCR. |
| `source/subcontracting/` | Job work (send RM, receive FG). |
| `source/support/` | Issues / SLA. |
| `source/maintenance/` | Asset maintenance. |
| `source/setup/` | Company, Item Group, UOM, Territory, Employee, … |
| `source/controllers/` | Glue: Stock / Selling / Buying controllers. |
| `source/utilities/` | Shared helpers. |
| `source/domains/` | Retail / manufacturing / distribution presets. |
| `schemas/` | 341 DocType schemas extracted from JSON (rebuild tables in any stack). |
| `public_js/` | Frontend for stock, barcode, serial/batch, POS. |
| `hooks_and_config/` | ERPNext `hooks.py` + `modules.txt` (reference). |
| `sidebars/` | Desk menus. |

~2,900 files, ~18 MB. Original live code still exists under `erpnext/` in this repo; this folder is the portable copy.

---

## What this is *not*

- Not a running Frappe app by itself (imports still say `erpnext.stock…`).
- Not your billing module (Sales Invoice / Payment stay in your app).
- Not a rewrite. The integrating agent must **port or mount** this code and **hook it to invoices**.

---

## Suggested add order (for the human)

1. Inventory (`source/stock` + `setup` Item Group/UOM + controllers)
2. Hook Sales Invoice / Purchase Invoice `update_stock` (see `BILLING_CONTRACT.md`)
3. Selling + Buying (orders before invoices)
4. POS if you have a shop counter
5. Manufacturing / Assets / CRM / Projects only if the business needs them

Start: `AGENT_INTEGRATION.md`
