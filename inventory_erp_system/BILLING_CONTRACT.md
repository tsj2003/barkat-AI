# Billing contract (what invoices must do)

Your billing app owns **Sales Invoice**, **Purchase Invoice**, and **Payment**.
This package owns **stock**. They meet here.

## Invoice line fields to add

| Field | Type | Required when |
|---|---|---|
| `item_code` | FK → Item | Always if you sell items (not free text) |
| `item_name` | string | Copy from Item |
| `is_stock_item` | bool | Copied from Item at line-add time |
| `warehouse` | FK → Warehouse | If `is_stock_item` |
| `qty` | decimal | Yes |
| `uom` | FK → UOM | Yes |
| `stock_uom` | FK → UOM | From Item |
| `conversion_factor` | decimal | Default 1. `qty * conversion_factor = stock_qty` |
| `stock_qty` | decimal | Qty in stock UOM (this is what SLE uses) |
| `rate` / `amount` | decimal | Billing (already have this) |
| `update_stock` | bool (header) | If true, invoice also posts SLE |

## On Sales Invoice submit

For each item row where `is_stock_item` and header `update_stock`:

1. `stock_qty = qty * conversion_factor`
2. Refuse if no `warehouse`
3. Call stock engine: **outgoing** `actual_qty = -stock_qty`
4. Valuation rate comes from Bin / valuation.py (not from selling rate)
5. Optionally post COGS in billing GL: debit COGS, credit Stock Asset (`warehouse.account`) if you use perpetual inventory

If `update_stock` is false: do not touch stock. User will submit a Delivery Note first, then bill against delivered qty.

## On Sales Invoice cancel / credit note

- Cancel: reverse SLE for that voucher (put qty back)
- Credit note / return: SLE `actual_qty = +stock_qty` (goods coming back), link `return_against` to original invoice
- Logic reference: `source/controllers/sales_and_purchase_return.py`

## On Purchase Invoice submit

If `update_stock` (bill + receive together):

- SLE `actual_qty = +stock_qty`
- `incoming_rate` = purchase rate (or landed cost later)
- Updates Bin and valuation

If you use Purchase Receipt: invoice must **not** double-receive. Either receipt posts stock, or invoice does, never both for the same qty.

## Qty reservation (after you add Sales Order)

| Event | Bin field |
|---|---|
| Sales Order submit | `reserved_qty += qty` |
| Delivery Note / Invoice submit against SO | `reserved_qty -= qty`, `actual_qty -= qty` |
| Purchase Order submit | `ordered_qty += qty` |
| Purchase Receipt / Invoice | `ordered_qty -= qty`, `actual_qty += qty` |

Projected qty (available to promise):

```
projected_qty = actual_qty + ordered_qty + indented_qty + planned_qty
              - reserved_qty - reserved_qty_for_production
```

See `source/stock/doctype/bin/bin.py`.

## Item picker

When the user selects `item_code` on an invoice line, call the equivalent of:

`source/stock/get_item_details.py`

It returns: name, uom, conversion, default warehouse, price list rate, taxes, `is_stock_item`.

## Do not post stock for

- Service items (`is_stock_item = 0`)
- Opening invoices marked as opening balance (ERPNext uses `is_opening`) unless you intentionally stock them
- Draft invoices (`docstatus = 0`)

## Perpetual inventory (optional)

If `Warehouse.account` is set and company uses perpetual inventory:

Stock OUT (sale):

- Debit Cost of Goods Sold
- Credit Warehouse stock account  
  Amount = `stock_qty * valuation_rate` (not selling price)

Stock IN (purchase):

- Debit Warehouse stock account
- Credit Stock Received / GRIR or Expense (depending on bill-with-stock vs receipt)

Composer: `source/stock/services/base_stock_gl_composer.py`

If you skip this, stock qty still works; only GL stock value will not stay in sync.
