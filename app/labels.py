"""Printable 50×25mm barcode labels — HTML/CSS, not a printer driver.

The barcode digits on the label are the shop's stored code. This page does
not claim a scan succeeded, and it does not talk to a label printer.
"""
from __future__ import annotations

import html

from app import db, shop as shop_row
from app.brand import brand


class LabelError(Exception):
    def __init__(self, detail: str, status: int = 404):
        super().__init__(detail)
        self.detail = detail
        self.status = status


def sku_label_html(sku_id: str) -> str:
    conn = db.get_conn()
    row = conn.execute(
        "SELECT id, name, barcode, last_rate, unit FROM skus WHERE id = ?",
        (sku_id,),
    ).fetchone()
    if row is None:
        raise LabelError("sku nahi mila")
    sh = shop_row.current(conn)
    shop_name = html.escape((sh["legal_name"] if sh else "") or brand.short_name)
    name = html.escape(row["name"] or "")
    code = html.escape((row["barcode"] or row["id"] or "").strip())
    unit = html.escape(row["unit"] or "pcs")
    rate = ""
    if row["last_rate"] is not None:
        rate = f"₹{float(row['last_rate']):g}"
    rate_h = html.escape(rate)
    return f"""<!doctype html>
<html lang="hi">
<head>
<meta charset="utf-8"/>
<title>{name} · label</title>
<style>
  @page {{ size: 50mm 25mm; margin: 0; }}
  html, body {{ margin: 0; padding: 0; background: #fff; }}
  .sheet {{
    width: 50mm; height: 25mm; box-sizing: border-box;
    padding: 1.5mm 2mm; display: flex; flex-direction: column;
    justify-content: space-between; font-family: ui-sans-serif, system-ui, sans-serif;
    color: #20201e; border: 0.3mm solid #20201e;
  }}
  .shop {{ font-size: 2.2mm; font-weight: 700; letter-spacing: 0.02em;
           white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
  .name {{ font-size: 3.2mm; font-weight: 700; line-height: 1.15;
           max-height: 7mm; overflow: hidden; }}
  .code {{
    font-family: ui-monospace, "Courier New", monospace;
    font-size: 3.6mm; font-weight: 700; letter-spacing: 0.12em;
    text-align: center; border-top: 0.25mm dashed #20201e; padding-top: 1mm;
  }}
  .meta {{ font-size: 2.2mm; display: flex; justify-content: space-between; }}
  @media print {{
    body {{ background: #fff; }}
    .noprint {{ display: none; }}
  }}
  .noprint {{
    margin: 12px; font: 14px/1.4 ui-sans-serif, system-ui, sans-serif;
  }}
</style>
</head>
<body>
  <p class="noprint">50×25mm label · Print → paper size 50mm × 25mm. Barcode number is what Kitab stored — this is not a printer driver.</p>
  <div class="sheet">
    <div class="shop">{shop_name}</div>
    <div class="name">{name}</div>
    <div class="meta"><span>{rate_h}</span><span>{unit}</span></div>
    <div class="code">{code}</div>
  </div>
</body>
</html>
"""
