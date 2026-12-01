import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { ComplianceOffer } from "@/api/types";
import { Button } from "@/components/Button";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";

function explain(side: "einvoice" | "eway", code: string, status: string) {
  if (code === "provider_not_configured") {
    return side === "eway" ? t("invoice.ewayNotConfigured") : t("invoice.einvoiceNotConfigured");
  }
  if (code === "unknown" || status === "UNKNOWN") return t("invoice.einvoiceUnknown");
  if (code === "no_provider_payload" || status === "FAILED") {
    return side === "eway" ? t("invoice.ewayNotConfigured") : t("invoice.einvoiceFailed");
  }
  if (status === "GENERATED") {
    return side === "eway" ? t("invoice.ewayGenerated") : t("invoice.einvoiceGenerated");
  }
  if (code === "ask_movement") return t("invoice.ewayAskMove");
  return t(`compliance.${status}`);
}

export function BillCompliance({ number, kind }: { number: string; kind?: string }) {
  useLocale();
  const [offer, setOffer] = useState<ComplianceOffer | null>(null);
  const [moving, setMoving] = useState(false);
  const [vehicle, setVehicle] = useState("");
  const [transporter, setTransporter] = useState("");
  const [distance, setDistance] = useState("");
  const [shipTo, setShipTo] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (kind && kind !== "sale" && kind !== "return") return;
    let cancelled = false;
    api
      .complianceOffer(number)
      .then((row) => {
        if (cancelled) return;
        setOffer(row);
        setShipTo((prev) => prev || row.eway.defaults.ship_to || "");
      })
      .catch(() => {
        if (!cancelled) setOffer(null);
      });
    return () => {
      cancelled = true;
    };
  }, [number, kind]);

  if (kind && kind !== "sale" && kind !== "return") return null;
  if (!offer) return null;

  async function askIrn() {
    setBusy(true);
    setError("");
    try {
      setOffer(await api.einvoiceGenerate(number));
    } catch (e) {
      setError(e instanceof Error ? e.message : t("invoice.einvoiceFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function askEway() {
    if (!vehicle.trim() && !transporter.trim()) {
      setError(t("invoice.ewayNeedOne"));
      return;
    }
    setBusy(true);
    setError("");
    try {
      setOffer(
        await api.ewayGenerate(number, {
          moving_goods: true,
          vehicle: vehicle.trim().toUpperCase(),
          transporter: transporter.trim(),
          distance_km: Number(distance) || 0,
          ship_to: shipTo.trim(),
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : t("invoice.ewayNotConfigured"));
    } finally {
      setBusy(false);
    }
  }

  const einv = offer.einvoice;
  const eway = offer.eway;

  return (
    <section className="inv-compliance">
      {einv.offer ? (
        <div className="inv-gst">
          <h2>
            {t("invoice.einvoice")}
            <span className="inv-status">{t(`compliance.${einv.status}`)}</span>
          </h2>
          <p className="inv-hint">
            {explain("einvoice", einv.detail_code, einv.status)}
          </p>
          {einv.status === "GENERATED" && einv.irn ? (
            <p className="inv-irn">
              IRN {einv.irn}
              {einv.ack_no ? ` · ${t("invoice.ack")} ${einv.ack_no}` : ""}
              {einv.ack_date ? ` · ${einv.ack_date}` : ""}
            </p>
          ) : null}
          {einv.signed_qr_present && einv.qr_url ? (
            <img className="inv-qr" src={einv.qr_url} alt={t("invoice.signedQr")} />
          ) : (
            <p className="inv-hint">{t("invoice.noGovQr")}</p>
          )}
          <Button block disabled={busy} onClick={() => void askIrn()}>
            {t("invoice.einvoiceAsk")}
          </Button>
        </div>
      ) : null}

      {eway.show ? (
        <div className="inv-gst">
          <h2>
            {t("invoice.ewayTitle")}
            <span className="inv-status">{t(`compliance.${eway.status}`)}</span>
          </h2>
          <p className="inv-hint">{explain("eway", eway.detail_code, eway.status)}</p>
          {eway.status === "GENERATED" && eway.ewb_number ? (
            <p className="inv-irn">
              EWB {eway.ewb_number}
              {eway.ewb_date ? ` · ${eway.ewb_date}` : ""}
            </p>
          ) : null}
          <button
            type="button"
            className={moving ? "inv-move on" : "inv-move"}
            onClick={() => setMoving((v) => !v)}
          >
            {moving ? "✓ " : ""}
            {t("invoice.ewayMove")}
          </button>
          {moving ? (
            <div className="inv-eway-fields">
              <label>
                {t("invoice.ewayVehicle")}
                <input
                  value={vehicle}
                  autoCapitalize="characters"
                  onChange={(e) => setVehicle(e.target.value.toUpperCase())}
                />
              </label>
              <label>
                {t("invoice.ewayTransporter")}
                <input value={transporter} onChange={(e) => setTransporter(e.target.value)} />
              </label>
              <label>
                {t("invoice.ewayDistance")}
                <input
                  inputMode="decimal"
                  value={distance}
                  placeholder="0"
                  onChange={(e) => setDistance(e.target.value)}
                />
              </label>
              <label>
                {t("invoice.ewayShip")}
                <input value={shipTo} onChange={(e) => setShipTo(e.target.value)} />
              </label>
              <Button block disabled={busy} onClick={() => void askEway()}>
                {t("invoice.ewayAsk")}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}
      {error ? <p className="inv-err">{error}</p> : null}
    </section>
  );
}
