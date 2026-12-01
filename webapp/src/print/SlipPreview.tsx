import type { SlipOut } from "@/api/types";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";

function Row({ label, paise }: { label: string; paise: number }) {
  if (!paise) return null;
  return (
    <div className="slip-row">
      <span>{label}</span>
      <strong>{formatPaise(paise)}</strong>
    </div>
  );
}

export function SlipPreview({ slip }: { slip: SlipOut }) {
  const payNote = slip.payment_confirmed
    ? t("invoice.upiPaid")
    : slip.payment_status === "unknown"
      ? t("invoice.upiUnknown")
      : slip.upi_uri
        ? t("invoice.upiCustomer")
        : "";

  return (
    <section className="slip-paper" aria-label={t("invoice.slipPreview")}>
      <p className="slip-shop">{slip.shop_name}</p>
      <p className="slip-meta">
        {slip.number}
        <br />
        {slip.dated}
      </p>
      <ul className="slip-lines">
        {slip.lines.map((ln, i) => (
          <li key={`${ln.name}-${i}`}>
            <span>
              {ln.name} × {ln.qty}
            </span>
            <strong>{formatPaise(ln.amount_paise)}</strong>
          </li>
        ))}
      </ul>
      <Row label={t("invoice.taxableAmt")} paise={slip.taxable_paise} />
      <Row label="CGST" paise={slip.cgst_paise} />
      <Row label="SGST" paise={slip.sgst_paise} />
      <Row label="IGST" paise={slip.igst_paise} />
      <Row label={t("nb.roundOff")} paise={slip.round_off_paise} />
      <div className="slip-row slip-total">
        <span>{t("nb.grand")}</span>
        <strong>{formatPaise(slip.grand_total_paise)}</strong>
      </div>
      <p className="slip-pay">{slip.pay_mode}</p>
      {payNote ? <p className="slip-upi">{payNote}</p> : null}
      {slip.upi_uri && !slip.payment_confirmed ? (
        <a className="slip-link" href={slip.upi_uri}>
          {t("invoice.upiOpen")}
        </a>
      ) : null}
    </section>
  );
}
