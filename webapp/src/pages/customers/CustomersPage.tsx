import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "@/api/client";
import { peek, remember } from "@/api/readCache";
import type { KhataListOut } from "@/api/types";
import { Button } from "@/components/Button";
import { formatPaise } from "@/components/Page";
import { t } from "@/i18n";
import { useLocale } from "@/i18n/LocaleContext";
import "@/styles/customers.css";

export function CustomersPage() {
  useLocale();
  const [data, setData] = useState<KhataListOut | null>(() => peek<KhataListOut>("khata"));
  const [error, setError] = useState("");
  const [name, setName] = useState("");

  async function load() {
    try {
      const next = await api.khata();
      remember("khata", next);
      setData(next);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Khata load fail");
    }
  }

  useEffect(() => {
    void load();
  }, []);

  async function addCustomer() {
    if (!name.trim()) return;
    try {
      await api.createParty(name.trim());
      setName("");
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Create fail");
    }
  }

  return (
    <div className="cu-page">
      <h1>{t("nav.customers")}</h1>
      {data ? (
        <p className="cu-total">
          {t("ledger.balance")}: {formatPaise(data.total_balance_paise)}
        </p>
      ) : null}
      {error ? <p className="cu-error">{error}</p> : null}

      <div className="cu-add">
        <input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={t("customers.add")}
        />
        <Button onClick={() => void addCustomer()}>+</Button>
      </div>

      {!data?.parties?.length ? (
        <p className="cu-empty">{t("customers.empty")}</p>
      ) : (
        <div className="cu-list">
          {data.parties.map((p) => (
            <Link key={p.party_id} to={`/customers/${p.party_id}`} className="cu-row">
              <span className="cu-av" aria-hidden>
                {(p.name || "?").slice(0, 1).toUpperCase()}
              </span>
              <span className="cu-name">{p.name}</span>
              <span className="money">{formatPaise(p.balance_paise)}</span>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
