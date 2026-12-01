# webapp

Greenfield React + Vite + TypeScript UI for the product shell (customer-facing name: Barkat / बरकत).

```bash
cd webapp && npm install && npm run dev   # http://localhost:5173 (proxies /api → :8787)
cd webapp && npm run build               # → dist/; FastAPI serves when present
```

Brand: `src/config/brand.ts` (env `VITE_BRAND_*`).
i18n: `src/i18n/{en,hi,hinglish}.json`.
Legacy pad remains at `/legacy` until parity.
