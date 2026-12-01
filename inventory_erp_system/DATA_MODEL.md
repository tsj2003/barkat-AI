# Core data model

Full field lists: `schemas/doctypes.json` (341 DocTypes).
This file is the mental model. Port these tables first.

## Inventory (must)

```
Item 1───* Bin *───1 Warehouse
        │
        └───* Stock Ledger Entry
```

### Item
Product or service. Key flags: `is_stock_item`, `is_sales_item`, `is_purchase_item`, `has_batch_no`, `has_serial_no`, `stock_uom`, `valuation_rate`.

### Warehouse
Location. Tree (`parent_warehouse`, `is_group`). Optional `account` for perpetual inventory.

### Bin
**One row per (item_code, warehouse).** Live cache:

- `actual_qty` — on hand
- `reserved_qty` — sold on Sales Order, not yet delivered
- `ordered_qty` — bought on Purchase Order, not yet received
- `indented_qty` — on Material Request
- `planned_qty` — on Work Order
- `valuation_rate`, `stock_value`

### Stock Ledger Entry (SLE)
Immutable movement. `actual_qty` > 0 in, < 0 out. `qty_after_transaction` is running balance. `voucher_type` + `voucher_no` point at Invoice / Delivery Note / Stock Entry / etc.

### Stock Entry
Internal voucher: Material Receipt, Material Issue, Material Transfer, Manufacture, Repack.

### Delivery Note / Purchase Receipt
External vouchers: goods out to customer / goods in from supplier. Then billed.

### Price List + Item Price
Selling and buying rates used when `get_item_details` fills an invoice line.

### Batch / Serial No / Serial and Batch Bundle
Only if `Item.has_batch_no` or `has_serial_no`. Bundle is the modern way (do not only use the old Serial No child text field).

## Selling / Buying

- **Customer** → Quotation → **Sales Order** → Delivery Note → (billing) Sales Invoice
- **Supplier** → Supplier Quotation → **Purchase Order** → Purchase Receipt → (billing) Purchase Invoice
- **Material Request** starts buying or manufacturing

## Manufacturing

- **BOM** (Item → ingredients + operations)
- **Work Order** (make qty of FG against BOM)
- **Job Card** / **Workstation**
- Work Order complete → Stock Entry (RM out, FG in)

## Assets

**Asset** is not Bin stock. Purchase Invoice with `is_fixed_asset` creates an Asset. Then depreciation schedules. Maintenance is in `source/maintenance` + `source/assets`.

## CRM / Projects

- Lead → Opportunity → Quotation
- Project → Task → **Timesheet** → bill on Sales Invoice

## POS

POS Invoice ≈ Sales Invoice that always updates stock and takes payment immediately. Merge into Sales Invoice on close (`pos_invoice_merge_log`).

## Setup masters used everywhere

From `source/setup`: Company, Item Group, UOM, UOM Conversion Factor, Brand, Customer Group, Supplier Group, Territory, Employee.

---

## Valuation (do not skip)

`source/stock/valuation.py`

| Method | Meaning |
|---|---|
| FIFO | Queue of incoming rates in `SLE.stock_queue` |
| Moving Average | `new_rate = stock_value / qty` after each receipt |
| Standard Cost | Rate from Item Standard Cost; receipts variance to P&L |

Selling **rate** (what the customer pays) is not valuation **rate** (what stock is worth). COGS uses valuation rate.

---

## Module → DocType count

See `schemas/DOCTYPE_CATALOG.md`. Summary:

| Module | DocTypes |
|---|---|
| stock (inventory) | 78 |
| manufacturing | 49 |
| setup | 40 |
| crm | 28 |
| assets | 26 |
| selling | 20 |
| buying | 19 |
| pos | 17 |
| quality_management | 16 |
| projects | 15 |
| subcontracting | 13 |
| support | 11 |
| maintenance | 5 |
| utilities | 4 |
