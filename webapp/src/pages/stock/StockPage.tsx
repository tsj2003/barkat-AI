import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "@/api/client";
import { peek, remember } from "@/api/readCache";
import type { Godown, StockRow } from "@/api/types";
import { IconCamera, IconPencil, IconPlus } from "@/components/icons";
import {
  godownErrorKey,
  openingValuePaise,
  photoErrorKey,
  planAddGodown,
  planRemoveGodown,
  planRenameGodown,
  showsRemove,
  stockStatusKey,
} from "@/pages/stock/stockCopy";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/stock.css";

type Filter = "all" | "low" | "out" | "expiry";

function statusOf(r: StockRow): "ok" | "low" | "out" {
  const qty = r.qty ?? 0;
  const reorder = r.reorder_qty ?? 0;
  if (qty <= 0) return "out";
  if (reorder > 0 && qty <= reorder) return "low";
  return "ok";
}

function ratePaise(r: StockRow): number | null {
  const rupees = r.last_rate ?? r.sale_rate;
  if (rupees == null) return null;
  return Math.round(rupees * 100);
}

function valueLabel(r: StockRow): string {
  return formatPaise(r.value_paise ?? 0);
}

function notice(detail: string, fallback: string): string {
  const key = godownErrorKey(detail);
  return key ? t(key) : fallback;
}

function paiseToRupees(paise: number | null | undefined): string {
  if (paise == null || !Number.isInteger(paise) || paise <= 0) return "";
  const whole = Math.trunc(paise / 100);
  const frac = paise % 100;
  if (frac === 0) return String(whole);
  return `${whole}.${String(frac).padStart(2, "0")}`;
}

function rupeesToPaise(text: string): number | null {
  const raw = text.trim();
  if (!raw) return null;
  const match = /^(\d{1,7})(?:\.(\d{1,2}))?$/.exec(raw);
  if (!match) return null;
  const whole = Number(match[1]);
  const frac = Number((match[2] || "").padEnd(2, "0"));
  const paise = whole * 100 + frac;
  if (!Number.isInteger(paise) || paise <= 0) return null;
  return paise;
}

function qtyOk(text: string): boolean {
  return /^\d{1,4}(?:\.\d{1,3})?$/.test(text.trim()) && Number(text) > 0;
}

type DraftLine = {
  name: string;
  qty: string;
  rate: string;
  hsn: string;
  barcode: string;
  unit: string;
  serials: string;
  batch: string;
  uncertain: string[];
  matchId: string;
  matchName: string;
  ambiguous: boolean;
};

type PhotoDraft = {
  reader: "sarvam" | "local";
  kind: "bill" | "product";
  lines: DraftLine[];
};

export function StockPage() {
  useLocale();
  const navigate = useNavigate();
  const fileRef = useRef<HTMLInputElement>(null);
  const cachedStock = peek<{ rows: StockRow[]; godowns: Godown[] }>("stock");
  const [rows, setRows] = useState<StockRow[]>(cachedStock?.rows || []);
  const [godowns, setGodowns] = useState<Godown[]>(cachedStock?.godowns || []);
  const [error, setError] = useState("");
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<Filter>("all");
  const [adding, setAdding] = useState(false);
  const [addingGodown, setAddingGodown] = useState(false);
  const [newName, setNewName] = useState("");
  const [newQty, setNewQty] = useState("");
  const [newRate, setNewRate] = useState("");
  const [newCost, setNewCost] = useState("");
  const [godownName, setGodownName] = useState("");
  const [godownNote, setGodownNote] = useState("");
  const [photoNote, setPhotoNote] = useState("");
  const [editingId, setEditingId] = useState("");
  const [editName, setEditName] = useState("");
  const [pressedId, setPressedId] = useState("");
  const renameHold = useRef<Map<string, string>>(new Map());
  const [saving, setSaving] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [done, setDone] = useState("");
  const [photo, setPhoto] = useState<PhotoDraft | null>(null);

  async function load() {
    try {
      const [stockRows, rooms] = await Promise.all([api.stock(), api.godowns()]);
      remember("stock", { rows: stockRows, godowns: rooms });
      setRows((prev) => {
        const pending = prev.filter((r) => String(r.id).startsWith("pending:"));
        if (!pending.length) return stockRows;
        const names = new Set(stockRows.map((r) => r.name.trim().toLowerCase()));
        return [
          ...stockRows,
          ...pending.filter((p) => !names.has(p.name.trim().toLowerCase())),
        ];
      });
      setGodowns((prev) => {
        const pending = prev.filter((g) => String(g.id).startsWith("pending:"));
        const names = new Set(rooms.map((g) => g.name.trim().toLowerCase()));
        const renamed = rooms.map((g) => {
          const held = renameHold.current.get(g.id);
          return held ? { ...g, name: held } : g;
        });
        return [
          ...renamed,
          ...pending.filter((p) => !names.has(p.name.trim().toLowerCase())),
        ];
      });
    } catch (e) {
      setError(e instanceof Error ? e.message : "Stock fail");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const shown = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return rows.filter((r) => {
      const st = statusOf(r);
      if (filter === "low" && st !== "low") return false;
      if (filter === "out" && st !== "out") return false;
      if (filter === "expiry" && !(r.expiry_flags && r.expiry_flags > 0)) return false;
      if (!needle) return true;
      const blob = `${r.name} ${r.id} ${r.barcode || ""} ${r.hsn || ""}`.toLowerCase();
      return blob.includes(needle);
    });
  }, [rows, q, filter]);

  async function saveSku() {
    if (!newName.trim()) return;
    const qty = Number(newQty);
    if (!newQty.trim() || !Number.isFinite(qty) || qty <= 0) {
      setError(t("stock.needQty"));
      return;
    }
    const costText = newCost.trim();
    const costPaise = costText ? rupeesToPaise(costText) : null;
    if (costText && costPaise == null) {
      setError(t("stock.needCost"));
      return;
    }
    const saleText = newRate.trim();
    const sale = saleText ? Number(saleText) : undefined;
    if (saleText && (sale == null || !Number.isFinite(sale) || sale < 0)) {
      setError(t("stock.needSale"));
      return;
    }
    const name = newName.trim();
    const pendingId = `pending:${name.toLowerCase()}:${Date.now()}`;
    const optimistic: StockRow = {
      id: pendingId,
      name,
      qty,
      unit: "pcs",
      last_rate: sale ?? null,
      value_paise: openingValuePaise(qty, costPaise),
      value_sourced: costPaise != null,
      reorder_qty: 0,
    };
    setRows((prev) => [optimistic, ...prev]);
    setNewName("");
    setNewQty("");
    setNewRate("");
    setNewCost("");
    setAdding(false);
    setError("");
    void api
      .createSku({
        name,
        unit: "pcs",
        qty,
        last_rate: sale,
        cost_rate: costText ? Number(costText) : undefined,
      })
      .then(() => load())
      .catch((e) => {
        setRows((prev) => prev.filter((r) => r.id !== pendingId));
        setAdding(true);
        setNewName(name);
        setNewQty(String(qty));
        setNewCost(costText);
        setNewRate(saleText);
        setError(e instanceof Error ? e.message : t("stock.empty"));
      });
  }

  function saveGodown() {
    const plan = planAddGodown(godowns, godownName);
    if (!plan.ok) {
      setGodownNote(t(plan.key));
      return;
    }
    setGodowns(plan.rooms);
    setGodownName("");
    setAddingGodown(false);
    setGodownNote("");
    setPressedId(plan.pendingId);
    const { pendingId, name } = plan;
    void api
      .createGodown(name)
      .then((created) => {
        setGodowns((prev) => prev.map((g) => (g.id === pendingId ? created : g)));
        setPressedId("");
      })
      .catch((e) => {
        setGodowns((prev) => prev.filter((g) => g.id !== pendingId));
        setAddingGodown(true);
        setGodownName(name);
        const detail = e instanceof Error ? e.message : "";
        setGodownNote(notice(detail, t("stock.godownDuplicate")));
        setPressedId("");
      });
  }

  function removeGodown(room: Godown) {
    setPressedId(room.id);
    const plan = planRemoveGodown(room);
    if (!plan.ok) {
      setGodownNote(t(plan.key));
      return;
    }
    setGodownNote("");
    setGodowns((prev) => prev.filter((g) => g.id !== room.id));
    void api.deleteGodown(room.id).then(
      () => setPressedId(""),
      (e: unknown) => {
        setGodowns((prev) => (prev.some((g) => g.id === room.id) ? prev : [...prev, room]));
        const detail = e instanceof Error ? e.message : "";
        setGodownNote(notice(detail, t("stock.godownHasStock")));
        setPressedId("");
      },
    );
  }

  function beginRename(room: Godown) {
    setEditingId(room.id);
    setEditName(room.name);
    setGodownNote("");
    setPressedId(room.id);
  }

  function commitRename(room: Godown) {
    const plan = planRenameGodown(godowns, room.id, editName);
    if (!plan.ok) {
      setGodownNote(t(plan.key));
      return;
    }
    const previous = room.name;
    setGodowns(plan.rooms);
    setEditingId("");
    setGodownNote("");
    renameHold.current.set(room.id, plan.name);
    void api.renameGodown(room.id, plan.name).then(
      (saved) => {
        renameHold.current.delete(room.id);
        setGodowns((prev) => prev.map((g) => (g.id === room.id ? { ...g, ...saved } : g)));
        setPressedId("");
      },
      (e: unknown) => {
        renameHold.current.delete(room.id);
        setGodowns((prev) =>
          prev.map((g) => (g.id === room.id ? { ...g, name: previous } : g)),
        );
        setEditingId(room.id);
        setEditName(plan.name);
        const detail = e instanceof Error ? e.message : "";
        setGodownNote(notice(detail, t("stock.godownDuplicate")));
        setPressedId("");
      },
    );
  }

  function patchLine(index: number, patch: Partial<DraftLine>) {
    setPhoto((cur) => {
      if (!cur) return cur;
      return {
        ...cur,
        lines: cur.lines.map((line, i) => (i === index ? { ...line, ...patch } : line)),
      };
    });
  }

  async function onScanFile(file: File | null) {
    if (!file) return;
    setScanning(true);
    setPhotoNote("");
    setError("");
    setDone("");
    setPhoto(null);
    try {
      const data = await api.ocrRead(file);
      const lines = (data.lines || []).filter((line) => (line.name || "").trim());
      if (!lines.length) {
        setPhotoNote(t("stock.scanFail"));
        return;
      }
      setPhoto({
        reader: data.reader === "sarvam" ? "sarvam" : "local",
        kind: data.kind === "bill" ? "bill" : "product",
        lines: lines.map((line) => ({
          name: line.name || "",
          qty: line.qty ? String(line.qty) : "",
          rate: paiseToRupees(line.rate_paise),
          hsn: line.hsn || "",
          barcode: line.barcode || "",
          unit: line.unit || "pcs",
          serials: (line.serials || []).join(", "),
          batch: line.batch_code || "",
          uncertain: line.uncertain || [],
          matchId: line.match_id || "",
          matchName: line.match_name || "",
          ambiguous: Boolean(line.ambiguous),
        })),
      });
    } catch (e) {
      setPhoto(null);
      const detail = e instanceof Error ? e.message : "";
      setPhotoNote(t(photoErrorKey(detail)));
    } finally {
      setScanning(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function confirmPhoto() {
    if (!photo || !photo.lines.length) return;
    const lines = photo.lines
      .map((line) => {
        const serials = line.serials
          .split(/[,\s]+/)
          .map((s) => s.trim())
          .filter((s) => s.length >= 4);
        const rateText = line.rate.trim();
        return {
          name: line.name.trim(),
          qty: line.qty.trim(),
          rate_paise: rateText ? rupeesToPaise(rateText) : null,
          rateText,
          hsn: line.hsn.trim(),
          barcode: line.barcode.trim(),
          unit: line.unit || "pcs",
          batch_code: line.batch.trim(),
          serials,
        };
      })
      .filter((line) => line.name);
    if (!lines.length || lines.some((line) => !qtyOk(line.qty))) {
      setError(t("stock.photoNeed"));
      return;
    }
    if (lines.some((line) => line.rateText && line.rate_paise == null)) {
      setError(t("stock.photoNeed"));
      return;
    }
    setSaving(true);
    setError("");
    try {
      const out = await api.stockPhoto({
        kind: photo.kind,
        lines: lines.map(({ rateText: _rateText, ...line }) => line),
      });
      setPhoto(null);
      setDone(t("stock.photoDone", { n: out.added.length }));
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : t("stock.scanFail"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="st-page">
      <header className="st-header">
        <div>
          <h1>{t("stock.title")}</h1>
          <p>{t("stock.count", { n: rows.length })}</p>
        </div>
        <button type="button" className="st-new" onClick={() => setAdding((v) => !v)}>
          <IconPlus size={16} />
          {t("stock.new")}
        </button>
      </header>

      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        capture="environment"
        hidden
        onChange={(e) => void onScanFile(e.target.files?.[0] ?? null)}
      />
      <button
        type="button"
        className="st-photo-open"
        disabled={scanning}
        onClick={() => fileRef.current?.click()}
      >
        <IconCamera size={22} />
        {scanning ? t("stock.reading") : t("stock.photoOpen")}
      </button>
      {photoNote ? <p className="st-error" role="alert">{photoNote}</p> : null}

      {adding ? (
        <form
          className="st-add"
          onSubmit={(e) => {
            e.preventDefault();
            void saveSku();
          }}
        >
          <input
            value={newName}
            onChange={(e) => setNewName(e.target.value)}
            placeholder={t("stock.namePh")}
            autoFocus
          />
          <input
            value={newQty}
            onChange={(e) => setNewQty(e.target.value)}
            placeholder={t("stock.qtyPh")}
            inputMode="decimal"
            aria-label={t("stock.qtyPh")}
          />
          <input
            value={newCost}
            onChange={(e) => setNewCost(e.target.value)}
            placeholder={t("stock.costPh")}
            inputMode="decimal"
            aria-label={t("stock.costPh")}
          />
          <input
            value={newRate}
            onChange={(e) => setNewRate(e.target.value)}
            placeholder={t("stock.ratePh")}
            inputMode="decimal"
            aria-label={t("stock.ratePh")}
          />
          <button type="submit" disabled={saving || !newName.trim()}>
            {saving ? t("common.loading") : t("stock.save")}
          </button>
        </form>
      ) : null}

      {addingGodown ? (
        <form
          className="st-add st-godown-add"
          onSubmit={(e) => {
            e.preventDefault();
            void saveGodown();
          }}
        >
          <input
            value={godownName}
            onChange={(e) => setGodownName(e.target.value)}
            placeholder={t("stock.godownPh")}
            autoFocus
          />
          <button type="submit" disabled={saving || !godownName.trim()}>
            {saving ? t("common.loading") : t("stock.save")}
          </button>
        </form>
      ) : (
        <button
          type="button"
          className="st-godown-link"
          onClick={() => setAddingGodown(true)}
        >
          {t("stock.newGodown")}
        </button>
      )}
      {godowns.length ? (
        <div className="st-rooms">
          {godowns.map((g) => (
            <div
              className={`st-room${pressedId === g.id ? " is-pressed" : ""}`}
              key={g.id}
            >
              {editingId === g.id ? (
                <form
                  className="st-room-edit"
                  onSubmit={(e) => {
                    e.preventDefault();
                    commitRename(g);
                  }}
                >
                  <input
                    value={editName}
                    onChange={(e) => setEditName(e.target.value)}
                    aria-label={t("stock.renameGodown")}
                    autoFocus
                  />
                  <button type="submit">{t("stock.godownSave")}</button>
                </form>
              ) : (
                <>
                  <span>{g.name}</span>
                  <button
                    type="button"
                    className="st-room-icon"
                    aria-label={t("stock.renameGodown")}
                    onClick={() => beginRename(g)}
                  >
                    <IconPencil size={16} />
                  </button>
                  {showsRemove(g) ? (
                    <button
                      type="button"
                      className="st-room-remove"
                      onClick={() => removeGodown(g)}
                    >
                      {t("stock.deleteGodown")}
                    </button>
                  ) : null}
                </>
              )}
            </div>
          ))}
        </div>
      ) : null}
      {godownNote ? <p className="st-error" role="alert">{godownNote}</p> : null}

      {scanning ? (
        <p className="st-reading" role="status">
          {t("stock.reading")}
        </p>
      ) : null}
      {done && !photo ? <p className="st-done">{done}</p> : null}

      {photo ? (
        <form
          className="st-photo"
          onSubmit={(e) => {
            e.preventDefault();
            void confirmPhoto();
          }}
        >
          <p className="st-photo-title">{t("stock.photoTitle")}</p>
          <p className={photo.reader === "local" ? "st-reader local" : "st-reader"}>
            {photo.reader === "sarvam" ? t("stock.readerSarvam") : t("stock.readerLocal")}
          </p>
          <p className="st-hint">{t("stock.photoHint")}</p>
          {photo.lines.map((line, index) => (
            <div className="st-photo-line" key={`${line.barcode}-${index}`}>
              <input
                className={line.uncertain.includes("name") ? "unsure" : undefined}
                value={line.name}
                placeholder={t("stock.namePh")}
                aria-label={t("stock.namePh")}
                onChange={(e) => patchLine(index, { name: e.target.value, matchId: "", matchName: "", ambiguous: false })}
              />
              <div className="st-photo-nums">
                <input
                  className={line.uncertain.includes("qty") ? "unsure" : undefined}
                  value={line.qty}
                  inputMode="decimal"
                  placeholder={t("stock.photoQty")}
                  aria-label={t("stock.photoQty")}
                  onChange={(e) => patchLine(index, { qty: e.target.value })}
                />
                <input
                  className={line.uncertain.includes("rate") ? "unsure" : undefined}
                  value={line.rate}
                  inputMode="decimal"
                  placeholder={t("stock.photoRate")}
                  aria-label={t("stock.photoRate")}
                  onChange={(e) => patchLine(index, { rate: e.target.value })}
                />
              </div>
              {line.hsn || line.uncertain.includes("hsn") ? (
                <input
                  className={line.uncertain.includes("hsn") ? "unsure" : undefined}
                  value={line.hsn}
                  placeholder={t("stock.photoHsn")}
                  aria-label={t("stock.photoHsn")}
                  onChange={(e) => patchLine(index, { hsn: e.target.value })}
                />
              ) : null}
              {line.barcode ? (
                <input
                  value={line.barcode}
                  placeholder={t("stock.photoBarcode")}
                  aria-label={t("stock.photoBarcode")}
                  onChange={(e) => patchLine(index, { barcode: e.target.value, matchId: "", matchName: "" })}
                />
              ) : null}
              {line.serials ? (
                <input
                  value={line.serials}
                  placeholder={t("stock.photoSerial")}
                  aria-label={t("stock.photoSerial")}
                  onChange={(e) => patchLine(index, { serials: e.target.value })}
                />
              ) : null}
              {line.ambiguous ? <p className="st-hint">{t("stock.photoAmbiguous")}</p> : null}
              {!line.ambiguous && line.matchName ? (
                <p className="st-hint">{t("stock.photoExists", { name: line.matchName })}</p>
              ) : null}
              {photo.kind === "product" && !line.ambiguous && !line.matchName ? (
                <p className="st-hint">{t("stock.photoNew")}</p>
              ) : null}
              {photo.lines.length > 1 ? (
                <button
                  type="button"
                  className="st-photo-drop"
                  onClick={() =>
                    setPhoto((cur) =>
                      cur
                        ? { ...cur, lines: cur.lines.filter((_, i) => i !== index) }
                        : cur,
                    )
                  }
                >
                  {t("stock.photoDrop")}
                </button>
              ) : null}
            </div>
          ))}
          <button type="submit" className="st-photo-go" disabled={saving || !photo.lines.length}>
            {saving
              ? t("common.loading")
              : photo.lines.length > 1
                ? t("stock.photoSaveN", { n: photo.lines.length })
                : t("stock.photoSave")}
          </button>
          <button type="button" className="st-godown-link" onClick={() => setPhoto(null)}>
            {t("stock.photoCancel")}
          </button>
        </form>
      ) : null}

      {error ? <p className="st-error" role="alert">{error}</p> : null}

      <div className="st-tools">
        <div className="st-search-row">
          <input
            className="st-search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder={t("stock.search")}
            type="search"
          />
          <button
            type="button"
            className="st-scan"
            aria-label={t("stock.scan")}
            disabled={scanning}
            onClick={() => fileRef.current?.click()}
          >
            <IconCamera size={18} />
          </button>
        </div>
        <div className="st-chips">
          {(["all", "low", "out", "expiry"] as Filter[]).map((f) => (
            <button
              key={f}
              type="button"
              className={filter === f ? "on" : undefined}
              onClick={() => setFilter(f)}
            >
              {t(`stock.filter.${f}`)}
            </button>
          ))}
        </div>
      </div>

      {!shown.length ? <p className="st-empty">{t("stock.empty")}</p> : null}

      {shown.length ? (
        <div className="st-cards">
          {shown.map((r) => {
            const st = statusOf(r);
            const paise = ratePaise(r);
            return (
              <Link key={r.id} to={`/stock/${encodeURIComponent(r.id)}`} className="st-card">
                <div>
                  <strong>{r.name}</strong>
                  <span>{r.barcode || r.id}</span>
                </div>
                <div className="st-card-meta">
                  <span>
                    {r.qty ?? "—"} {r.unit || ""}
                  </span>
                  {(r.bins || []).length > 1 ? (
                    <span>
                      {(r.bins || [])
                        .filter((b) => (b.qty ?? 0) !== 0)
                        .map((b) => `${b.name} ${b.qty}`)
                        .join(" · ")}
                    </span>
                  ) : null}
                  <span className="money">{valueLabel(r)}</span>
                  <span className="st-sale-rate">
                    {paise == null ? "" : t("stock.saleRate") + " " + formatPaise(paise)}
                  </span>
                  <span className={`pay-pill ${st === "ok" ? "cash" : st === "out" ? "low" : "udhaar"}`}>
                    {t(stockStatusKey(r.qty ?? 0, r.reorder_qty ?? 0))}
                  </span>
                  {(r.expiry_flags ?? 0) > 0 ? (
                    <span className="pay-pill low">{t("stock.expiry")}</span>
                  ) : null}
                </div>
              </Link>
            );
          })}
        </div>
      ) : null}

      <div className="st-table-wrap">
        <table className="st-table">
          <thead>
            <tr>
              <th>{t("stock.colName")}</th>
              <th>{t("stock.colSku")}</th>
              <th>{t("stock.colQty")}</th>
              <th>{t("stock.colValue")}</th>
              <th>{t("stock.colRate")}</th>
              <th>{t("stock.colStatus")}</th>
            </tr>
          </thead>
          <tbody>
            {shown.length ? (
              shown.map((r) => {
                const st = statusOf(r);
                const paise = ratePaise(r);
                return (
                  <tr
                    key={r.id}
                    className="st-row"
                    onClick={() => navigate(`/stock/${encodeURIComponent(r.id)}`)}
                  >
                    <td>{r.name}</td>
                    <td>{r.barcode || r.id}</td>
                    <td>
                      {r.qty ?? "—"} {r.unit || ""}
                    </td>
                    <td className="money">{valueLabel(r)}</td>
                    <td className="money">{paise == null ? "—" : formatPaise(paise)}</td>
                    <td>
                      <span className={`pay-pill ${st === "ok" ? "cash" : st === "out" ? "low" : "udhaar"}`}>
                        {t(stockStatusKey(r.qty ?? 0, r.reorder_qty ?? 0))}
                      </span>
                      {(r.expiry_flags ?? 0) > 0 ? (
                        <span className="pay-pill low">{t("stock.expiry")}</span>
                      ) : null}
                    </td>
                  </tr>
                );
              })
            ) : (
              <tr>
                <td colSpan={6} className="st-table-empty">
                  {t("stock.empty")}
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
