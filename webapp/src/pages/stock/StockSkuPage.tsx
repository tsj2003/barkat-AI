import { useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { api } from "@/api/client";
import type { StockSkuDetail } from "@/api/types";
import { Button } from "@/components/Button";
import { IconBack } from "@/components/icons";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/stock.css";

function splitSerials(raw: string): string[] {
  return raw
    .split(/[\s,;]+/)
    .map((s) => s.trim())
    .filter(Boolean);
}

export function StockSkuPage() {
  useLocale();
  const { skuId } = useParams();
  const navigate = useNavigate();
  const [card, setCard] = useState<StockSkuDetail | null>(null);
  const [error, setError] = useState("");
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const [batch, setBatch] = useState("");
  const [serials, setSerials] = useState("");
  const [godownId, setGodownId] = useState("main");
  const [fromId, setFromId] = useState("main");
  const [toId, setToId] = useState("");
  const [xferQty, setXferQty] = useState("");
  const [xferNote, setXferNote] = useState("");
  const [saving, setSaving] = useState(false);

  const rooms = card?.godowns || card?.bins || [];
  const multi = rooms.length > 1;

  async function load() {
    if (!skuId) return;
    try {
      const row = await api.stockSku(skuId);
      setCard(row);
      const roomsNow = row.godowns || row.bins || [];
      const def = roomsNow.find((g) => g.is_default)?.id || roomsNow[0]?.id || "main";
      setGodownId((cur) => cur || def);
      setFromId((cur) => cur || def);
      setToId((cur) => {
        if (cur) return cur;
        const other = roomsNow.find((g) => g.id !== def);
        return other?.id || "";
      });
      const bin = (row.bins || []).find((b) => b.id === (godownId || def));
      setCounted(String(bin?.qty ?? row.qty ?? 0));
      const live = (row.lots || []).filter((l) => (l.qty ?? 0) > 0);
      if (live.length === 1 && !batch) setBatch(live[0].batch_code);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("stock.empty"));
    }
  }

  useEffect(() => {
    void load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [skuId]);

  useEffect(() => {
    if (!card) return;
    const bin = (card.bins || []).find((b) => b.id === godownId);
    if (bin) setCounted(String(bin.qty ?? 0));
  }, [godownId, card]);

  async function confirmAdjust() {
    if (!skuId || !card) return;
    const qty = Number(counted);
    if (!Number.isFinite(qty) || !note.trim()) return;
    setSaving(true);
    try {
      const next = await api.stockAdjust({
        sku_id: skuId,
        counted_qty: qty,
        note: note.trim(),
        batch_code: batch.trim() || undefined,
        serials: card.track === "serial" ? splitSerials(serials) : undefined,
        godown_id: godownId || undefined,
      });
      setCard(next);
      const bin = (next.bins || []).find((b) => b.id === godownId);
      setCounted(String(bin?.qty ?? next.qty ?? 0));
      setNote("");
      setSerials("");
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("stock.empty"));
    } finally {
      setSaving(false);
    }
  }

  async function confirmTransfer() {
    if (!skuId || !card) return;
    const qty = Number(xferQty);
    if (!Number.isFinite(qty) || !xferNote.trim() || !fromId || !toId) return;
    setSaving(true);
    try {
      const next = await api.stockTransfer({
        sku_id: skuId,
        qty,
        from_godown_id: fromId,
        to_godown_id: toId,
        note: xferNote.trim(),
        batch_code: batch.trim() || undefined,
        serials: card.track === "serial" ? splitSerials(serials) : undefined,
      });
      setCard(next);
      setXferQty("");
      setXferNote("");
      setSerials("");
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : t("stock.empty"));
    } finally {
      setSaving(false);
    }
  }

  const salePaise =
    card?.last_rate != null ? Math.round(card.last_rate * 100) : null;

  return (
    <div className="st-page st-sku">
      <button type="button" className="icon-btn" aria-label={t("common.back")} onClick={() => navigate("/stock")}>
        <IconBack />
      </button>
      <h1>{card?.name || t("stock.title")}</h1>
      {card ? (
        <p className="st-sku-meta">
          {[card.barcode || card.id, card.track, card.unit].filter(Boolean).join(" · ")}
        </p>
      ) : null}
      {card ? (
        <a
          className="bl-new"
          href={api.skuLabelUrl(card.id)}
          target="_blank"
          rel="noreferrer"
        >
          {t("stock.printLabel")}
        </a>
      ) : null}
      {error ? <p className="st-error">{error}</p> : null}

      {card ? (
        <div className="st-stats">
          <div>
            <span>{t("stock.colQty")}</span>
            <strong>
              {card.qty ?? 0} {card.unit || ""}
            </strong>
          </div>
          <div>
            <span>{t("stock.colValue")}</span>
            <strong className="money">
              {formatPaise(card.value_paise ?? 0)}
            </strong>
          </div>
          <div>
            <span>{t("stock.saleRate")}</span>
            <strong className="money">{salePaise == null ? "—" : formatPaise(salePaise)}</strong>
          </div>
        </div>
      ) : null}

      {card && multi ? (
        <section>
          <h2>{t("stock.godowns")}</h2>
          <ul className="st-lots">
            {(card.bins || []).map((b) => (
              <li key={b.id}>
                <strong>{b.name}</strong>
                <span>
                  {b.qty} {card.unit || ""}
                  {b.is_default ? " · Main" : ""}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="st-adjust">
        <h2>{t("stock.adjust")}</h2>
        <p className="st-hint">{t("stock.confirmHint")}</p>
        {multi ? (
          <label className="st-label">
            {t("stock.godown")}
            <select value={godownId} onChange={(e) => setGodownId(e.target.value)}>
              {rooms.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
        ) : null}
        <label className="st-label">
          {t("stock.countedPh")}
          <input
            value={counted}
            onChange={(e) => setCounted(e.target.value)}
            inputMode="decimal"
          />
        </label>
        {card?.track === "batch" ? (
          <label className="st-label">
            {t("stock.batchPh")}
            <input value={batch} onChange={(e) => setBatch(e.target.value)} />
          </label>
        ) : null}
        {card?.track === "serial" ? (
          <label className="st-label">
            {t("stock.serialPh")}
            <textarea value={serials} onChange={(e) => setSerials(e.target.value)} rows={2} />
          </label>
        ) : null}
        <label className="st-label">
          {t("stock.reasonPh")}
          <input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} />
        </label>
        <Button
          block
          disabled={saving || !note.trim() || !Number.isFinite(Number(counted))}
          onClick={() => void confirmAdjust()}
        >
          {saving ? t("common.loading") : t("stock.haanAdjust")}
        </Button>
      </section>

      {multi ? (
        <section className="st-adjust">
          <h2>{t("stock.transfer")}</h2>
          <p className="st-hint">{t("stock.transferHint")}</p>
          <label className="st-label">
            {t("stock.fromGodown")}
            <select value={fromId} onChange={(e) => setFromId(e.target.value)}>
              {rooms.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <label className="st-label">
            {t("stock.toGodown")}
            <select value={toId} onChange={(e) => setToId(e.target.value)}>
              {rooms.map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <label className="st-label">
            {t("stock.transferQty")}
            <input
              value={xferQty}
              onChange={(e) => setXferQty(e.target.value)}
              inputMode="decimal"
            />
          </label>
          <label className="st-label">
            {t("stock.reasonPh")}
            <input value={xferNote} onChange={(e) => setXferNote(e.target.value)} maxLength={200} />
          </label>
          <Button
            block
            disabled={
              saving ||
              !xferNote.trim() ||
              !fromId ||
              !toId ||
              !Number.isFinite(Number(xferQty))
            }
            onClick={() => void confirmTransfer()}
          >
            {saving ? t("common.loading") : t("stock.haanTransfer")}
          </Button>
        </section>
      ) : null}

      {card?.lots?.length ? (
        <section>
          <h2>{t("stock.lots")}</h2>
          <ul className="st-lots">
            {card.lots.map((lot) => (
              <li key={`${lot.godown_id || ""}-${lot.batch_code}-${lot.id ?? lot.expiry}`}>
                <strong>{lot.batch_code}</strong>
                <span>
                  {lot.qty} {card.unit || ""}
                  {lot.expiry ? ` · ${lot.expiry}` : ""}
                  {lot.godown_id && multi
                    ? ` · ${(card.bins || []).find((b) => b.id === lot.godown_id)?.name || lot.godown_id}`
                    : ""}
                </span>
                {lot.expired ? (
                  <span className="pay-pill low">{t("stock.expired")}</span>
                ) : lot.expiry_soon ? (
                  <span className="pay-pill udhaar">{t("stock.expiry")}</span>
                ) : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {card?.track === "serial" ? (
        <section>
          <h2>{t("stock.serials")}</h2>
          {card.serials_in?.length ? (
            <ul className="st-serials">
              {card.serials_in.map((code) => (
                <li key={code}>{code}</li>
              ))}
            </ul>
          ) : (
            <p className="st-empty">{t("stock.empty")}</p>
          )}
        </section>
      ) : null}

      {card?.moves?.length ? (
        <section>
          <h2>{t("stock.ledger")}</h2>
          <ul className="st-moves">
            {card.moves.map((m, i) => (
              <li key={`${m.ts}-${i}`}>
                <div>
                  <div className="st-move-reason">
                    {m.reason}
                    {m.note ? ` · ${m.note}` : ""}
                  </div>
                  <div className="st-move-date">
                    {m.ts}
                    {m.godown_id && multi
                      ? ` · ${(card.bins || []).find((b) => b.id === m.godown_id)?.name || m.godown_id}`
                      : ""}
                    {m.batch_code ? ` · ${m.batch_code}` : ""}
                    {m.serial_code ? ` · ${m.serial_code}` : ""}
                  </div>
                </div>
                <strong>
                  {m.qty > 0 ? "+" : ""}
                  {m.qty}
                </strong>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
