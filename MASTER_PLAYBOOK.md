# Financial Dashboard — Master Playbook

> Purpose: hand this file to any AI, give it a listed company ticker (and optionally its official annual report PDFs), and it should produce a financial-operations dashboard that looks, feels, and behaves like the KIJA dashboard (https://pljkt.github.io/KIJA/).
>
> Read this top-to-bottom before writing any code. Treat every rule below as a hard constraint unless the user explicitly waives it.

---

## 1. Deliverable shape

- **One static site** hosted on **GitHub Pages** from the `main` branch, served at `https://<user>.github.io/<repo>/`.
- **Single-file SPA** (`index.html`) with in-page hash routing between "pages" (sections). No server, no build step, no framework.
- **Two files**: `index.html` (HTML + CSS + JS + inline data) and `data.json` (the single source of truth, loaded at runtime via XMLHttpRequest).
- **Runtime data override**: on load, the page fetches `data.json?v=<timestamp>` and overwrites the inline `AN`, `VAL`, `FY`, `GLOS`, `CHT`, `KP`, `EV`, `RK`, `DEBT`, `LAND`, `TL`, `TOP3`, `OPP` objects in `index.html`. **This means every data change must be made in BOTH files** — or just in `data.json` if it overrides inline. Always update `data.json`; update `index.html` inline too for consistency.
- **Three languages, strict**: English (default), Bahasa Indonesia, 中文. Language switcher in the header (EN / ID / 中文). Once a language is chosen, **every visible string must be in that language** — no mixed paragraphs, no mixed units, no leftover English in a ZH view.
- Desktop-first, responsive down to mobile.

---

## 2. Repository layout

```
<repo>/
  index.html          # the entire dashboard (HTML + CSS + JS + inline data fallback)
  data.json           # single source of truth (loaded at runtime, overrides inline)
  README.md
  CHANGELOG.md        # internal only, NOT shown on the public page
  .github/
    workflows/
      update-price.yml  # GitHub Action: weekday auto-fetch latest close price
    scripts/
      update_price.py   # fetches Yahoo Finance, patches data.json, commits
  _shots/             # self-screenshots from shot.py (gitignore optional)
```

No build step, no bundler. Edit `index.html` and `data.json` directly, commit, push.

---

## 3. Architecture (critical)

### How data flows

```
Browser loads index.html
  → renders with inline <script> objects (AN, KP, EV, ...)
  → fires XMLHttpRequest for data.json?v=Date.now()
  → on success: deep-merges/overwrites inline objects
  → calls applyLang() and renderAll()
```

**Implications:**
- If you change a number only in `index.html` inline but `data.json` has the old value, the user will see the old value. **Always update `data.json`.**
- If you add a new chart function but forget its data key in `data.json`, the chart renders blank or shows the raw key (e.g. `revL`, `infraPie`).
- The `?v=Date.now()` cache-buster means `data.json` never needs manual cache-clear. But `index.html` itself IS cached by GitHub Pages CDN — tell the user to **hard-refresh (Ctrl+F5)** when changes don't appear.

### Git commit discipline

- One logical change = one commit, message starts with `v1.x.x: <short description>` (versioned, mirrors CHANGELOG.md) or `R<nn>:` short description.
- After committing, push immediately: `git push origin main`.
- GitHub Pages redeploys in ~60–90 seconds. Verify with `git log --oneline -1` when the user reports "no change".
- **Remote auto-update conflicts (learned v1.15.2)**: the price GitHub Action commits to `main` daily. If you commit locally then `git push` is rejected ("tip behind remote"), **do NOT rebase** — `git pull --rebase` will collide on `data.json` (both you and the Action touched it). Correct flow:
  1. `git fetch origin main`
  2. `git checkout origin/main -- data.json index.html` (take remote as base; your local commit stays in history)
  3. Re-run your modification scripts on this base (they are deterministic), re-verify dual-file sync
  4. `git add data.json index.html; git commit -m "v1.x.x: ..."; git push origin main`
  - If mid-rebase already, `git rebase --abort` first, then follow the above.

### Embedded inline copies — rebuild rule

`index.html` ships inline copies of the canonical blocks (`var AN / DEBT / FY / KP / VALI / DTXT / ...`). At runtime `data.json` overrides them (data.json is authoritative), but the inline copies are the `file://` fallback AND the object the consistency check parses — so **after every data.json edit, rebuild every affected inline block** with a deterministic script:

```python
m = re.search(r'var %s = \{.*?\};' % name, html, re.S)   # non-greedy stops at the block's '};'
html = html[:m.start()] + 'var %s = ' % name + json.dumps(obj, ensure_ascii=False, separators=(',', ':')) + ';' + html[m.end():]
```

- Rebuild ALL touched blocks. One forgotten block = one stale page region (happened: `KP` KPI cards and `FY.bs24/bs25` stayed stale after AN/DEBT were fixed — both are exactly the kind of spot a visual check misses).
- **Fix functions must recurse into nested arrays.** `VALI.inputs` / `VALI.methods` are `[[label, value], ...]`; a string-only `.replace()` returns them untouched. Handle `list` by mapping the fix over elements, then strings.
- Verify with `json.loads(re.search(r'var %s = (\{.*?\});', html, re.S).group(1)) == data_json[<BLOCK>]` for every block you touched.

### Windows / PowerShell environment

- The agent runs on Windows. **Do not use Bash syntax** (`&&`, heredocs, `$()`, `ls -la`).
- For multi-line or quote-heavy edits, **write a `.py` file and run `python xxx.py`** rather than PowerShell here-strings.
- PowerShell `Set-Content` changes encoding silently; use Python `open(path, 'w', encoding='utf-8')` for all file writes.
- **`data.json` is the one repo file that is UTF-8 with BOM (`utf-8-sig`)** (matches how the browser serves it and how the price Action writes it). Every local read/write of `data.json` must use `encoding="utf-8-sig"`; reading it as plain `utf-8` fails `json.load` with a BOM error, and writing it as plain `utf-8` strips the BOM and desyncs the price Action. Other files (`.md`, `.py`, `.yml`, `index.html`) are plain UTF-8.
- Use `assert`-based exact string matching in Python replace scripts (e.g. `assert old in c, "pattern not found"`) so a silent miss fails loudly.

---

## 4. data.json schema (canonical blocks)

Top-level keys (add or remove per company, but keep names stable once shipped):

| Key | Purpose |
|---|---|
| `meta` | Page title, subtitle, as-of date, units |
| `KP` | KPI cards per page, per language |
| `AN` | Annual series (parallel arrays): `years[]`, `revenue`, `niCons`, `niParent`, `ebitda`, `gpm`, `npm`, `roe`, `roa`, `de`, `assets`, `liab`, `equity`, `cfo`, `capex`, `landAcq`, `fcf`, `fcfCons`, `fcfMargin`, `fcfConsMargin`, `ebitdaMargin`, `msales`, `segRe`, `segInfra`. **Every array same length as `years`.** |
| `EV` | Event timeline per year page (ev24/ev25/ev26), each with `en/id/zh` arrays of `[date, text]` |
| `RK` | Risk indicator rows per page (rk24/rk25/rk26/rk-all), each `en/id/zh` arrays of `[name, value, level(0/1/2), maxScore, note]` |
| `TL` | Company history timeline, `[year, heading, key_metric]` per language |
| `DEBT` | Lenders, maturity ladder, cash/debt series, debt instruments table, ratings, refinancing history, risk rows, KPI cards |
| `WC` | Working capital: `years[]`, `ar`, `arLT`, `ap`, `deposits`, `revenue` arrays |
| `LAND` | Per-project land bank rows: `p`, `loc`, `st`, `ha`, `dev`, `book`, `m2`, `mLo`, `mHi`, `uplift`; plus KPI cards and `total` |
| `VAL` | Valuation: KPI cards, monthly price/close/events/stats, peer comparison, analyst targets, volume array, price range array |
| `VALI` | Valuation illustration: method comparison table (P/E, P/B, EBITDA multiple, SOTP, NAV) + asset-revaluation ceiling and landbank value per share |
| `LIQ` | Liquidation value calculation |
| `LBV` | Landbank value per share at 100/75/50/25% factor |
| `FY` | Per-year deep-dive page data: segment pies, P&L snapshot, balance sheet, cash bridge, revenue breakdown, one-off costs |
| `CHT` | Chart-internal strings (series names, axis units, tooltip notes) consumed via `CT('key')`. Overridden by `data.json` at runtime — **a new key must be written to both the inline block and `data.json`, in all three languages** (§6). |
| `GLOS` | Hover glossary: maps term → `{en, id, zh}` short explanations |
| `TOP3` | Top-3 improvement actions per language: `{h, sub, items: [[title, description]]}` |
| `OPP` | Market opportunities per language: same structure as TOP3 |
| `DIR` | Directors / boards |
| `OWN`, `SUBS`, `BIZ`, `VIA`, `PILLAR`, `PILLAR_MAP`, `ORG` | Holding structure, subsidiaries, business pillars, org chart |
| `DTXT`, `LTXT`, `VTXT`, `NXT`, `DEC` | Page narrative text and table headers per language |
| `SOURCES` | Footer source list: `[[name, url], ...]` |
| `SEG` | Segment profitability table (top-N business lines with margins) |

**Number rules (NON-NEGOTIABLE):**
- All financial figures in **IDR billion** (or local-currency bn). State the unit explicitly in every chart axis, table header, KPI card `u` field, **and every narrative note/subtitle**.
- **Every number in descriptive text must carry its unit.** Bare numbers like "≈ 460" or "FX loss 205.7" are bugs. Examples:
  - EN: `≈ IDR 460bn`, `FX 280.7bn`, `~3,780bn`
  - ID: `≈ Rp460 miliar`, `kurs 280,7 miliar`
  - ZH: `约 460 十亿盾`, `汇兑 280.7 十亿盾`
- Display rounding: **one decimal place, round half up**. Table values with thousands separators round to whole numbers (no decimal).
- Negative numbers: prefix with `−` (U+2212), not hyphen. No `+` sign on positive numbers.
- Percentages: store as number (e.g. `39`), format with `%` at render.
- The unit language must match the page language: EN uses "IDR bn", ID uses "Rp miliar", ZH uses "十亿盾". Do NOT mix "亿" with "十亿盾" within ZH text — be consistent.

---

## 5. Design system

### Colors (CSS variables)

```
--green: #1F5E40      (primary brand, headers, up-trend)
--green2: #4A8B66
--teal:   #3E7D6B
--amber:  #C07A2D     (warning)
--clay:   #B04A2E
--soft:   #C7D0C8     (background panel)
--blue:   #2E6FB0     (secondary series)
--purple: #7A5BA6
--red:    #C0392B     (down / risk)
--gold:   #D9A53A
```

- Use **visually distinct hues** for different series on the same chart — never two green lines or two similar blues on one chart. The user explicitly flagged "don't use the same color family for different indicators."
- Risk colors: green #2E7D32 (low), amber #C07A2D (elevated), red #C0392B (high).
- Background: off-white #F7F6F2; panels white; text near-black #1A1A1A.

### Typography

- Sans-serif system stack; **bold weight for top-nav tabs** (user requirement).
- Hierarchy: page H2 ~22px, block H3 ~15px bold, body 13–14px, table 12–13px, footnote 11px.
- Numbers right-aligned in tables; use tabular-nums.
- No emojis. Use inline SVG for icons only.

### Layout

- Top dark-green hero bar: logo "K", company name, ticker, tagline, language switcher (EN / ID / 中文).
- Below hero: horizontal nav tabs (one per page), **bold** when active.
- Content: max-width ~1200px, centered, padding 24px.
- KPI cards: grid of equal-width white cards (responsive 4/2/1 columns). Each: small label, big number, unit, delta chip (up/down/flat colored).
- Charts: white card with title + subtitle (`.sub`) + ECharts canvas (~420px tall).
- Tables: `table-layout: fixed`, every `<col>` has explicit width summing to 100%. Numbers right-aligned. Thousands separators where integers.
- Footer: compact inline source links (show source name, not URL), one-line disclaimer. **No version number, no changelog, no update date on the public page.** Keep `CHANGELOG.md` in the repo only.

### Chart rules (ECharts)

- Default: `tooltip.trigger: 'axis'`, `axisPointer.type: 'shadow'` for bar, `'line'` for line.
- Toolbox: a **tiny ~9px download PNG icon** in bottom-right of each chart. The user complained it was too large twice — keep it small.
- **Horizontal bars preferred** for P&L snapshots and balance sheet snapshots (year pages). Vertical bars for cash bridge.
- Dual-axis allowed only when two series are genuinely different units; label axes clearly.
- Bar charts must start at zero axis.
- Multi-series: use legend; colors from distinct hues.
- No 3D charts, no rainbow palettes.
- Chart subtitles (`.sub` div under each title) must carry units for every number mentioned.
- **Period labels must follow the data.** The last x-axis category, tooltip header and tooltip note must all match the series period: a 9M26 bar must not sit under a hard-coded `1H26` label. Use `q26note` for 9M26 and `h26note` only for a genuine 1H26 series; when a period rolls over, change axis + note + subtitle in the same patch. A marketing-sales chart is pre-sales (contracts), not revenue - say so in the caption.

### Valuation-method range chart (vi-1) — settled design

For a per-share value comparison across methods (P/E, P/B, EBITDA multiple, SOTP, NAV) vs current price:

- **Floating range bars**: per method one row with transparent placeholder + colored range (low–high) + a base-value dot. Label: base value **above** the dot (position 'top'); high value at the range right end (only if `high − low > 0.05`, else hide to avoid "2550" overlaps).
- **SOTP single target**: render as its own grey bar (placeholder row 0 + one bar series with data only at SOTP row), tooltip reads original `[low, base, high]` values.
- **Current Price row**: a red bar from 0 to the exact live price, on an **independent stack** (`stack: 'p'`, NOT merged into the range stack) so its length matches the price scale precisely; place it above SOTP; widen `grid.left` (~92px) so long row labels like "Current Price 151" are not truncated. Do NOT draw a vertical dashed price line across the chart (user rejected it).
- **Per-method distinct colors** (never same hue): e.g. P/E blue `#2E7FB8/#1D5E8F`, P/B purple `#8E5AA8/#6A3F8F`, EBITDA multiple orange `#D98E2B/#B06E1B`, SOTP grey-blue `#7A8A99/#5C6B7A`, Current Price red `#C0392B`.
- **Slim legend**: only `Price` and `Base` entries; series with empty names don't appear in the legend.
- Trilingual heading via `VALI[lang].chartH`.

### Stacked actual-vs-target bar chart — settled design (v1.17.x)

Use when comparing one period's achievement to its full-year target, split by segment/region:

- **Two bars, two stacks**: x-axis categories = `[CT('done'), CT('target')]`; actual bar = `stack:'a'` (dark hues), target bar = `stack:'b'` (translucent lighter hues of the SAME region colors).
- **Per-data-point labels, NEVER series-level** (see gotcha #34). Only the top segment of each stack carries a clean total number at `position:'top'`; all other data points get `label:{show:false}`.
- **No in-segment numeric labels by default** (user preference): values appear only in hover tooltip. If segment labels are truly needed, keep them short and white on dark fills.
- **Two-line tooltip**: line 1 = bar total (with achievement % vs target for the actual bar); line 2 = segment breakdown joined by `"  ·  "`.
- **Legend collapse via shared names**: name the actual and target series of the same region identically (`Kendal`, `Cikarang & others`) — ECharts groups them into ONE legend entry each; the x-axis category already distinguishes actual vs target. This kills a 4-item legend.
- **Symmetric grid** (`left:10, right:10, containLabel:true`) centers each bar under its x-axis category; give `bottom:46` so x labels and the bottom legend never overlap.
- **No forced y-axis max** unless the target scale is meaningful; let the axis auto-scale.
- **Marketing sales ≠ revenue**: "sales/marketing sales" = new-contract/pipeline bookings; "revenue" = recognized income. Never title a bookings chart "Revenue Achievement" (misleading), and never fabricate full-year targets for segments that publish none (e.g. infrastructure/leisure have no public target — only land sales do).

### P&L trend 4-line chart (p-5) — settled design (v1.21.0)

Four lines on one axis across 12 points (`AN.years` + `9M26`), rendered as a full-width card:

- **Series**: revenue (`AN.revenue` + `Q26.rev`), total expenses (**derived** as `revenue − niCons`, never a separate array), EBITDA (`AN.ebitda` + `Q26.ebitda`), net profit (`AN.niCons` + `Q26.niCons`). Deriving expenses is what guarantees `revenue − expenses = net profit` at every point — do not source it elsewhere.
- **No end-of-line value labels** (user requirement, v1.21.0): `endLabel` must stay off. Every number lives in the `trigger:'axis'` tooltip, which also prints EBITDA margin and net margin, plus a "nine months cumulative, not annualized" line at 9M26.
- **Four distinct hues**: revenue `C.green`, expenses `#8795A6`, EBITDA `C.amber`, net profit `C.blue`. Revenue green + net profit `C.teal` was rejected — two greens read as one series.
- **9M26 end point** uses `C.h26` grey markers (`symbolSize:7`) to flag the non-annualized period; the line itself keeps its series colour.
- **`xAxis.axisLabel.interval: 0`** — ECharts hides every other year label on a 12-point axis by default.
- **Placement**: a `.chart-card chart-wide` **between** `.charts` and the Segment P&L `.panel`. It must NOT join the 2×2 `.charts` grid — a 5th grid cell leaves an orphan card and squeezes the chart. CSS: `#p-5{height:392px}`, `.chart-wide{margin-bottom:18px}`.
- Register it in `PAGE_CHARTS.profit` as `'p-5'`, else the chart stays blank until a manual window resize (§12 gotcha 37).

---

## 6. i18n (three-language) rules

- All UI strings in an inline `I18N` object with three parallel blocks: `en: {...}, id: {...}, zh: {...}`.
- Every user-visible string goes through `data-i18n="key"` in HTML or `I18N.key` in JS.
- **Strict separation**: when LANG = 'id', every word on the page (chart subtitles, table headers, tooltips, footnotes, narrative paragraphs) is Indonesian. No English sentences glued in. Same for ZH.
- Financial abbreviations (EBITDA, ROE, P/B, DSO, FCF, NCI, SEZ, JV) may stay as Latin letters in all three languages.
- **Number units must follow the language**: EN uses "IDR bn" / "bn"; ID uses "Rp miliar" / "miliar"; ZH uses "十亿盾" (not "亿", not "万亿" unless truly trillion-scale).
- Switching language re-renders the whole page.

- **Two dictionaries, two owners.** Page-level strings (headings, captions, table headers, notes) live in `I18N` and reach the DOM through `data-i18n="c_p5_t"`. Chart-internal strings (series names, axis units, tooltip lines) live in `CHT` and are read through `CT('key')`. Never put chart text in `I18N` or page text in `CHT`.
- **`CHT` keys must be written twice.** `data.json.CHT` overrides the inline `var CHT = {...}` at runtime, so a key added only to the inline block is silently dropped online and the chart falls back to the raw key (§12 gotcha 2). Add the same key in **all three languages** to both files, in the same commit.

---

## 7. Hover glossary (the `?` superscript)

- For every professional term / acronym, append `<sup class="glos" data-term="XXX">?</sup>`.
- Hover shows tooltip with definition. **Definition language matches the active page language.**
- **Only mark the FIRST occurrence of a term per page.** Subsequent identical terms on the same page must NOT get another `?`. (User requirement.)
- Definitions from GLOS in data.json; 1–2 sentences each, based on professional finance/industry terminology.

---

## 8. Pages (nav order, left to right)

1. **Overview** — KPI cards, revenue trend bar chart, net profit consolidated vs parent (solid vs dashed), margins & leverage, segment revenue (Real Estate vs Infrastructure), marketing sales, EBITDA trend. Chart subtitle: time range and units.
2. **Profitability** — five charts: gross / EBITDA / net margin trend (2015–2025 & 9M26), ROE vs ROA, EBITDA vs net profit (bars + line), revenue vs gross margin (dual axis), and the full-width **P&L trend 2015–9M26** (revenue / expenses / EBITDA / net profit, no end labels — see §5). Below them the Segment P&L table.
3. **Debt & Solvency** — KPI cards (total debt, avg cost, cash, net debt, EBITDA/interest, net debt/EBITDA), debt-by-lender chart, maturity ladder, solvency trend, cash vs debt, debt instruments table, credit ratings, refinancing recap, **working capital table** (AR, AR long-term, AP, customer deposits, DSO/DPO by year).
4. **Land Bank** — KPI cards (total ha, dev ha, book value, implied uplift), per-project table with ha / dev ha / book value / book per sqm / market low / market high / uplift.
5. **Valuation** — KPI cards (price, 52wk range, market cap, P/B, P/E, dividend yield), 12-month share price chart with volume bars below, price range per month, trading snapshot (volume, turnover, RSI, DMA), peer comparison, analyst targets.
6. **Valuation Illustration** — method comparison table: P/E, P/B, EBITDA multiple, SOTP, NAV, asset-revaluation ceiling (`LIQ`, explicitly not a liquidation estimate), landbank value per share at 100/75/50/25%. Each row: method, input, implied value per share, vs current price, safety margin. Landbank per-share in a **separate table**, not combined with other methods. **Safety margin is ALWAYS computed and shown for every row** — formula `(per-share value − price) ÷ per-share value`, displayed even when negative (a negative margin means the price already exceeds the asset-backed value). Never render `n/a` for safety margin (user requirement, v1.16.0).
7. **Risk & Direction** — data-derived risk rows (colored green/amber/red), **Top 3 improvement actions** (each tied to a measurable data gap), **Market opportunities** (current macro context, sourced).
8. **Holding Structure** — subsidiaries table: entity, activity, via, ownership %, assets, status.
9. **Organization** — corporate facts, boards, committees, key people.
10. **FY2024 / FY2025 / 2026 Q3** deep-dive pages (most recent three, rightmost in nav; the interim page covers 9M26 and is labelled `2026 Q3`).

### Year-page pattern (CRITICAL)

Each annual deep-dive page uses a consistent 4-chart layout:
1. **Revenue mix pie** (segment breakdown for that year)
2. **P&L snapshot** (horizontal bars: Revenue, EBITDA, NP consolidated, NP parent — with unit in subtitle)
3. **Balance sheet snapshot** (horizontal bars: Assets, Liabilities, Equity)
4. **Cash bridge** (vertical bars: opening cash + net change = closing cash)

Below charts: event timeline panel + risk indicators panel + narrative paragraph.

- **Period-appropriate data only**: FY2024 page must NOT show 2025 data. FY2025 page must NOT show 2026 data. 1H2026 page shows 1H26 vs 1H25 comparison.
- Cash bridge labels are year-specific: "Opening cash (end-2023)" / "Consolidated surplus 2024" / "Closing cash (end-2024)" for FY2024; "Opening cash (end-2024)" / "Consolidated surplus 2025" / "Closing cash (end-2025)" for FY2025.
- Chart axis labels and legend keys must be clean words (e.g. "Infrastructure", "Real estate"), NOT raw variable names (e.g. "infraPie", "revL").

---

## 9. Data integrity rules

- **Audit numbers from official annual reports** (company IR website + IDX). For 10-year history, use the latest AR's 5-year summary + earlier ARs for older years. The 2016 AR contains full audited 2015 comparatives.
- When a metric can't be derived from disclosed line items (e.g. EBITDA early years when D&A not broken out), **compute conservatively** and note the assumption. Don't leave a chart point blank if a reasonable estimate exists.
- Cross-check: revenue, net profit, EBITDA, CFO, capex, total debt, cash must tie across income statement, balance sheet, and cash flow.
- Mark unaudited/interim data clearly.
- **Every number in narrative text, chart subtitle, event description, and risk note must carry its unit.** See section 4 number rules.
- **Sources**: footer lists every annual report by name (clickable to PDF), latest interim, investor presentation, IDX, and 1–2 third-party references. Show the name, link it — don't show raw URLs.

### Derived metrics — compute from source arrays, never copy from narrative

When writing narrative text (TOP3, OPP, RK, g24/g25/g26, DEC table), **do not hand-type derived numbers**. Pull them from the structured arrays:

| Metric | Formula | Source arrays |
|---|---|---|
| Net debt | `total interest-bearing debt − cash` | `DEBT.cashDebt.debt − DEBT.cashDebt.cash` |
| Net debt / EBITDA | `netDebt / AN.ebitda[yr]` | must match `DEBT.cov.nd` |
| DSO | `AR / revenue × 365` | `WC.ar / WC.revenue` |
| GPM peak year | `argmax(AN.gpm)` | `AN.gpm` vs `AN.years` |
| Marketing sales per quarter | sum of EV event entries | `EV.ev26` text |

**Critical distinction: total liabilities ≠ total debt.** Total liabilities (`AN.liab`) includes trade payables, customer deposits, tax, accrued expenses — NOT just interest-bearing borrowings. The g25 narrative once wrote "gross debt 6,904bn" when the actual interest-bearing debt was 4,607bn; 6,904 was total liabilities. Net debt uses interest-bearing debt only.

### Marketing sales vs recognised revenue (v1.22.0)

Marketing sales (`KP.k26`, `FY.ms*`, o5) are new pre-sale contracts signed in the period — a leading indicator. Revenue is recognised only when control transfers (handover / legal completion), usually 6–24 months later, and includes rent, golf, tourism and infrastructure (power / water / dry port) that never appear in marketing sales. KIJA 9M26: sales 1,524.4 vs Land Development & Property revenue 1,914.8 (1.26x); 3Q26 sales 336.7 vs 3Q26 property revenue 939.9 (2.79x), because Q3 deliveries came from the H1 backlog (1H26 revenue 974.9 was only 0.82x of 1H26 sales 1,187.6). Never "fix" this by forcing sales = revenue — document the timing. Compare sales only to the PE "Land Development & Property" line, not the FS segment line that also contains golf (2,025.3).

### Audit protocol (run whenever data is updated or doubted)

1. **Pull the official audited AR PDFs** (company IR website + IDX). Scanned pages: use `pdfplumber`; spaced-capital big numbers need same-line y-proximity matching. If P&L pages are scanned images (no text layer), cross-check via Public Expose / IR presentation PDFs, which reprint key figures.
2. **Balance sheet must CLOSE** — assets = liabilities + equity per audited figures, to one decimal. Fix any drift (e.g. 2023 liabilities 6,016.06 → 6,016.1, not 6,015.6).
3. **P&L exacts**: revenue / consolidated net profit / parent net profit per audited statements; older years from the 5-year summary inside later ARs (the 2016 AR carries full audited 2015 comparatives). Do not use IR-deck round numbers (2,253.9 not 2,254; 426.5 not 427).
4. **Recompute EVERY ratio from the corrected arrays** (GPM/NPM/ROE/D-E/EBITDA margin). Never copy a ratio from IR material — IR "Adjusted EBITDA" can differ from the AR formula (KIJA 2023: AR 1,253 vs IR 1,276).
5. **Document known 口径 differences as a list** — do not force one basis into every chart. KIJA examples: revenue 2023 = 3,291.9 (AR2023 segment basis, system AN) vs 3,299.6 (AR2024 comparative) vs 3,300 (IR deck); segment stack uses IR "Real Estate & Others / Recurring" basis while audited segment table (segRe/segInfra) uses AR basis; 2022 revenue uses the AR2023 restated comparative (2,747.2).
6. **Machine-verify dual-file sync**: parse each `var <BLOCK>` in index.html with `json.loads` and assert it equals `data.json[<BLOCK>]` (sort_keys both sides). Scan BOTH files for every superseded value — **in bare-number form too** (`3200` vs `"3,200"`, `1663` vs `"1,663"`) because JSON stores numbers unformatted.
7. **Check KPI cards separately** (`KP.<page>.<lang>`): they are frequently the last stale spot after a fix (cash 3,200 → 3,205.2, net debt 1,663 → 1,657.9 were found only via DOM render, not via file scans).

### Cross-page consistency audit (run before shipping)

Every number in the Risk & Direction page, annual-page narrative, and comparison table must reconcile to the structured data:
- TOP3/OPP claims → verify against `AN`, `WC`, `EV` arrays
- DEC table columns are `[1H26, FY<latest>, FY<previous>]` — do not shift values between years
- Risk rows (`RK`) → verify level scores and notes match the KPI cards on their respective pages
- Narrative text period references (e.g. "FY2025 cash 3.6tn") must match the correct year's data

---

## 10. Auto-updating stock price (GitHub Action)

- `.github/workflows/update-price.yml` runs weekdays ~09:30 UTC.
- `.github/scripts/update_price.py` fetches from Yahoo Finance `query1.finance.yahoo.com/v8/finance/chart/<TICKER>.<exchange>`, extracts latest close, updates `VAL.close[last]`, KPI cards, and **all derived rows (market cap, P/E, P/B, dividend, YTD, EV/EBITDA, peer comparison)** in `data.json`, commits and pushes.
- **Encoding contract (learned 2026-11-02 failure, fixed in commit 512baec): `data.json` in the repo is UTF-8 **with BOM** (`utf-8-sig`) — every local patch script preserves the BOM. `update_price.py` MUST open it with `encoding="utf-8-sig"` on BOTH read and write. Reading with plain `utf-8` makes `json.load` throw `JSONDecodeError: Unexpected UTF-8 BOM (decode using utf-8-sig)` and kills the whole scheduled run ("All jobs have failed"); writing with plain `utf-8` strips the BOM and silently breaks the next local patch script. `utf-8-sig` read tolerates both BOM/no-BOM, and write preserves the BOM — use it on both ends, never plain `utf-8` for this file.
- **Live tickers**: KIJA + peers (e.g. DMAS, BEST, LPCK). Peers' audited fundamentals (EPS, BVPS, revenue) are constants from their latest annual/interim reports; only prices are live.
- Note: Yahoo Finance API does NOT send CORS headers, so this must run server-side (GitHub Action), not in the browser. Verified dead ends (do not retry): Yahoo `quoteSummary /v10` and `quote /v7` both return 401; only `/v8/finance/chart/` works.
- All live-derived numbers must auto-recompute when `refPrice` changes — user will verify with "are all related numbers auto-updated?"
- **The Action patches `data.json` ONLY — it does NOT touch the inline blocks in `index.html`.** Every price update therefore leaves `index.html`'s embedded `KP.val` / `FY.refPrice` stale (online the fetched `data.json` overrides them, so the live site looks right; but `file://` and offline open show the old price). After any price refresh, or whenever a user reports "tag still shows old price", rebuild the embedded `KP` / `FY` blocks from `data.json` (same rebuild rule as §3) and commit both files.
- **Live-price textual staleness**: headings/narratives must not hard-code a dated price ("current 176 (21 Sep 2026)"). Use data-agnostic wording ("latest close") and let render-time substitution (e.g. the `_sp()`/`_vll` `.replace(/180/g, refPrice)` pattern) fill in the live value. Stale dated numbers in headings were a repeated user complaint.
- **update_price.py derived-metric contracts (v1.23.5)**: EPS_TTM = 9.96 (TTM through 9M26: FY25 20.55 − 9M25 13.50 + 9M26 2.91), FY25 EPS = 20.55; BVPS parent = 302.4 (9M26 parent equity 6,295.1 / 20.82bn issued; 302.5 on the 20.81bn 9M26 weighted count), total-equity BVPS 389.2. Market cap, LIQ and LBV use 20.82bn issued shares; EPS uses 20.59bn FY25 weighted. At the 2026-11-26 anchor 109: P/E 5.3x, P/B 0.36x (parent) / 0.28x (total equity), dividend yield 1.9%. Verify the chain with `gh workflow run update-price.yml`: the bot commit must move P/B consistently with the price (run 44966017725 -> commit 1a2dbd3). At the 2026-11-26 anchor 109: P/E 5.3x, P/B 0.36x (parent) / 0.28x (total equity), dividend yield 1.9%. Verify the chain with `gh workflow run update-price.yml`: the bot commit must move P/B consistently with the price (run 44966017725 -> commit 1a2dbd3).

---

## 11. Verification before pushing (layered)

1. **Data layer (deterministic, fast)**: run the dual-file sync assertions + residual scan from §9 (parse each embedded block, assert equality with data.json, scan both files for every superseded value incl. bare-number form). Zero hits required.
2. **Static render check**: `python "<skills>/html/scripts/shot.py" index.html --only desktop`. Read the screenshot. Check:
   - No blank charts
   - No raw variable names in chart labels (e.g. `revL`, `infraPie`)
   - No mixed languages
   - Numbers have units
   - Layout is clean, no overlapping elements
   - `consoleErrors` in shot.py report is `[]`
3. **Live render check (catches HTTP-cache staleness)**: serve locally `python -m http.server 8765 --directory <repo>`, open via browser automation with a **fresh cache-buster query** (`index.html?t=<timestamp>#<page>`) and assert the corrected figures appear in the rendered DOM text (e.g. `3,205.2`, `1,657.9`, `65.9%`). The page fetches `data.json` WITHOUT a cache-buster, so a stale browser cache can still render old numbers — navigate with a new `?t=` (or fetch `data.json` with `cache:'reload'`), then re-read the DOM.
4. **Trilingual sweep for any new chart**: shoot the page once per language and read each screenshot. Legend names, axis unit and tooltip text must switch together; a chart that is right in EN and still shows English in the ZH view is a fail.
5. Commit, push, tell the user to hard-refresh (Ctrl+F5) because GitHub Pages CDN caches index.html/data.json.

---

## 12. Recurring gotchas (learned the hard way)

1. **data.json overrides inline JS at runtime.** If you edit index.html but not data.json, the user sees old data. Always update both.
2. **Missing CHT keys = blank charts or raw labels.** If a chart shows "infraPie" instead of "Infrastructure", the label key is missing from CHT in data.json.
3. **GitHub Pages CDN cache.** If user says "no change", verify `git log --oneline -1` matches what you pushed, wait 90s, tell them to Ctrl+F5.
4. **PowerShell here-strings fail silently** on multi-line JS replacement. Use Python scripts with `assert old in content` for exact matching.
5. **Don't show changelog/version/update-date on the public page.** Keep it in CHANGELOG.md locally.
6. **Don't add hover glossary to repeated terms** on the same page; first occurrence only.
7. **Don't use dual-axis charts by default.**
8. **Numbers must tie to units.** Every written number needs its unit. This is the most-violated rule across iterations.
9. **Don't mix unit languages.** ZH must not use "亿" when meaning "十亿盾". "万亿盾" is wrong for IDR bn figures (should be "十亿盾").
10. **Year pages must be period-appropriate.** FY2024 page must not show 2025 data.
11. **Chart download icons must be small.** ~9px. The user complained twice.
12. **Distinct colors for different series.** Never two green lines on one chart.
13. **Horizontal bars for P&L/BS snapshots**, vertical bars for cash bridge.
14. **Positive numbers get no "+" sign.**
15. **Tables: explicit column widths** summing to 100%, numbers right-aligned, thousands separators.
16. **Total liabilities ≠ total debt.** Interest-bearing debt excludes trade payables, customer deposits, tax, accruals. Net debt = interest-bearing debt − cash. Verify from `DEBT.cashDebt`, not from balance-sheet total liabilities.
17. **Narrative numbers must tie to structured arrays.** If you write "GPM peaked at 52%", check `AN.gpm` to find WHICH year — don't assume it was the land-sale era. If you write "1Q26 sales were X", check the EV timeline. A wrong year label is worse than no label.
18. **DEC comparison table columns are ordered** `[1H26, FY<latest>, FY<previous>]`. Don't mix FY2023 numbers into the FY2024 column.
19. **fmtN() already handles number formatting** — integers strip trailing `.0`, non-integers show 1 decimal, thousands separators auto-added. Don't hand-format numbers in narrative text; use the function for chart labels.
20. **Live data single source**: when share price is live, every price-derived number (market cap, P/E, P/B, YTD, EV/EBITDA, safety margin, valuation rows) must derive from ONE `refPrice` value at render time — never hard-code stale prices in narrative text or headings. Headings like "current 176 (21 Sep 2026)" go stale; keep wording data-agnostic ("latest close").
21. **External-AI-review triage**: when another AI audits the site, evaluate each point against the actual data before applying — adopt only fixes that are true and sourced. Specifically: (a) fill blank cells (e.g. segment "Own %"); (b) reject unsourced numeric claims (e.g. an unverifiable "10–20% transaction discount") — state your own conservative wording instead; (c) reject changes that break established conventions (uniform FY labels + glossary already explain them); (d) if the system already satisfies a point, say so rather than churning.
22. **Hash-tab count in README must match `data-page` attributes**: if the nav gains or loses a page, update README's page list in the same commit.
23. **All embedded blocks must be rebuilt, not just the ones you "fixed".** After editing data.json, rebuild EVERY affected inline block (AN/DEBT/FY/KP/VALI/DTXT/GLOS...). A forgotten block (e.g. `KP` KPI cards or `FY.bs24/bs25`) silently shows stale numbers in one page region.
24. **Fix functions must recurse into nested arrays.** `VALI.inputs`/`VALI.methods` are `[[label, value], ...]`; a string-only replace returns them untouched. Map the fix over lists, then apply to strings.
25. **Scan residuals in bare-number form too.** JSON stores numbers unformatted: `"v":3200` won't match a search for `"3,200"`. Scan both `3200` and `3,200`, `1663` and `1,663`.
26. **IR materials vs audited AR can disagree.** "Adjusted EBITDA", segment revenue, restated comparatives — pick ONE audited basis per metric, document the difference (see §9 audit protocol), don't mix bases across charts.
27. **Half-year figures do not belong in annual series charts.** 1H26 margin/leverage points were removed from 2015–2025 charts; show interim separately with its own caption and note "unaudited".
28. **KPI cards (KP) are the last stale spot.** They live in `KP.<page>.<lang>` — after a data fix, check every KPI card value, not just tables/charts (cash 3,200 and net debt 1,663 were found stale only through a DOM render check).
29. **Keep the repo clean.** After an audit, delete one-off `_*.py`/`_*.txt`/downloaded PDFs; keep `_backup/` (last 1–2 pre-change copies), `_template/` (reusable build pipeline), and any historical analysis docs the user may reference. Never commit extraction artifacts.
30. **Cache the browser check.** After a big data fix, verify with a browser session using a fresh `?t=` param; a plain reload may reuse the cached `data.json` and show old numbers.
31. **Safety margin must always render** in LIQ/LBV tables (v1.16.0). It is `(per-share value − price) ÷ per-share value`, computed for every scenario/factor row — negatives are meaningful ("price above asset backing"), never `n/a`. The old `ps > price ? margin : 'n/a'` guard was removed; the row-level note explains the negative-margin meaning in all three languages.
32. **Remote auto-update conflicts are normal** (daily price Action). Never resolve via `git pull --rebase`; use `git fetch` + `git checkout origin/main -- data.json index.html` + re-apply modifications + commit + push (§3).
33. **Inline price blocks go stale after every price refresh** — the Action writes `data.json` only. When a user reports an old price on `file://`, rebuild embedded `KP.val` and `FY.refPrice` from `data.json` (§10).
34. **ECharts series-level labels render on EVERY data point — including zeros.** A stacked bar's `label:{formatter:...}` shows up at the opposite bar's baseline too (phantom "1,187.6" under the target bar). Fix: per-data labels — `data:[{value:kA, label:{show:true,...}}, {value:0, label:{show:false}}]`. When iterating stacked-bar tweaks, always browser-verify both bars.
35. **Same-named ECharts series collapse into one legend entry.** Use identical names for actual/target series of the same region when the x-axis categories already distinguish them — turns a 4-item legend into 2.
36. **Chart subtitle multi-line**: put `\n` in the subtext string; a single long wrapped subtitle line looks cramped. Split at logical groups (actual vs target, or year vs note).
37. **A new chart needs three registrations, not one.** DOM card + `buildOpt` branch + `PAGE_CHARTS[page]`. Missing the last one leaves a blank canvas that only fills in after a window resize.
38. **Chart text lives in `CHT`, not `I18N`** (§6). Adding `c_p5_t` to `I18N` covers the card heading only — series names, axis units and tooltip lines still need `CHT` keys.
39. **Never build JSON by naive string concatenation.** Inserting a key right after one that already ends with `,` produced `"key": "value",,` and the whole file failed with `JSONDecodeError` (line 6073 of `data.json`). Append the fragment **without** a trailing comma, join with `,\n`, then `json.loads` the result before committing; on failure `git checkout -- data.json` and redo.
40. **Period labels drift silently.** o5 kept `1H26` as the last x-axis category while its bars, labels and subtitle were already 9M26 - axis, tooltip header and note (`h26note` -> `q26note`) must be switched together.
41. **Verify series-colour separation visually, per language.** The first p-5 render paired revenue green with net profit teal; only the screenshot showed them reading as one line family. Fix the palette, then re-shoot EN/ID/ZH (§11 step 4).

42. **Footer source index is part of the deliverable.** Add the newest official documents actually used (Q3 2026 FS via IDX, Q3 2026 Public Expose deck) and label FS by period (1H2026 FS / Q3 2026 FS); the user checks the bottom index after every data update.
43. **Timeline blocks must be edited in both files.** A new period entry goes into `TL` in `data.json` and the embedded `var TL`, same `[period, headline, sub]` shape, placed immediately after the prior period block.
44. **PE and FS calibers conflict - disclose, never average.** KIJA Q3-2026: PE p13/14 segment split sums to 4,157.3 vs 4,254.9 total (use FS note 35); PE's INA Perdana 171bn is a facility limit incl. SBLC (drawn 148.4); PE's 7.3% blended cost differs from the 8.3% implied by interest / average debt.
45. **One "latest" marketing-sales figure replaces, never appends.** When 9M26 sales arrived, KP.k26, FY.msCik/msKendal/msDone, CHT labels and the o5 series all had to move together; leaving the old 1,187.6 anywhere creates two truths.
46. **Docs ship with the code.** After data/UI changes, update CHANGELOG (new version), the README round entry and this Playbook's new gotchas in the same push; otherwise the next session repeats the mistake.

47. **Four-category revenue must tie to the total; do not force it into two categories.** PE p12 gives a two-way split (Infrastructure 2,242.9 / Land 2,012.0 = 4,254.9). PE p13 gives four lines (Infrastructure 2,242.5 / Land 1,914.8 / other 97.6 / total 4,254.9). Both add up, but they are different taxonomies. The earlier "1,914.8 + 2,242.5 != 4,254.9" note was a missing 97.6, not a source error. Keep `Q26` two-way and `FY.m26rev` four-way, each self-consistent, and label the basis in the tooltip or footnote.

48. **A render-time column assignment can silently overwrite a computed column.** `VALI.comp`, `LIQ` and `LBV` calculated Safety margin in Python, then the JS re-rendered the last cell with "vs price". Both columns looked plausible, so only a DOM check caught it. Whenever a table has two derived columns, assert each column after render, not just the source values. Negative Safety margin must render as a negative percentage (LBV 25% safety margin `-52.4%`, vs-price `-34.4%`), never `n/a` — v1.16.0 requirement.

49. **`DATA_KEYS` membership is not the same as an inline fallback.** A key listed in `DATA_KEYS` but missing its `var KEY = {...}` block renders fine online (data.json overrides) and blank on `file://`. After adding a top-level block, run a parity check over all keys: inline `var` exists, JSON parses, and the values equal `data.json`. Current count is 34.

50. **ROE must use one definition everywhere.** Consolidated ROE = consolidated net profit / total equity (391.7 / 8,105.1 = 4.8). Parent NP / parent equity (60.5 / 6,295.1 = 0.96) is a different metric and must not be labelled ROE. When H26 shows -0.1 and Q3 shows 4.8, the jump is real (Q3 profit vs 1H loss), not a data error; check the denominator and numerator together. TTM ROE is 7.6% (614.2 / 8,105.1), not the parent-basis 3.3%.

51. **Runtime recalculation can override `data.json`, and hard-coded fallbacks go stale.** `KEYP` price-derived rows are rebuilt in JS, so editing only `data.json` is not enough. v1.22.1 found three mismatches: payout was recomputed as DPS / EPS (9.9%) while the data said 10.0%; 52-week change used a 186 denominator (-42.5%) while the data said 184 (-41.8%); and six `FY.refPrice || 180` fallbacks still pointed to the old anchor. After changing a price anchor, grep the render functions for hard-coded numbers, make data + inline fallback + runtime formula agree, and add a DOM assertion for every recalculated row.

---

## 13. How to bootstrap a new company

1. Create repo on GitHub, enable Pages from `main`.
2. Copy this project's `_template/` as the generic build pipeline and follow `_template/README.md` (build.py → head.html → body.html → js_a.html → js_b.html → data.json.skeleton). Use `index.html`/`data.json` here as structural reference; do NOT copy the KIJA data.
3. Collect 10 years of annual report PDFs from company IR site + exchange.
4. Extract income statement / balance sheet / cash flow into `data.json → AN` arrays (see §14 checklist + §9 audit protocol).
5. Fill KP, DEBT, LAND (or core asset class), VAL, FY blocks from latest AR + interim.
6. Translate all UI strings into EN/ID/ZH.
7. Set up the GitHub Action for price auto-update (edit ticker in `update_price.py`).
8. Screenshot each page, fix layout, commit, push.
9. Ship the URL.

---

## 14. Annual-report extraction checklist

For each year (2015 through latest), pull these line items. Units: local currency bn. Use the 5-year comparative summary in the latest AR for N-4..N; earlier ARs for older years. Cross-check across three statements.

### Income statement
- Revenue, cost of revenue, gross profit (→ gross margin)
- Operating profit / EBIT, interest expense, tax
- Net profit consolidated / attributable to parent / NCI
- D&A (from cash flow statement) → EBITDA = niCons + tax + interest + D&A
- If D&A not disclosed early years: estimate conservatively, no note needed for very old years

### Balance sheet (year-end)
- Cash, total debt (net of unamortized issuance cost), AR, AR long-term, inventory/land bank
- Total assets, total equity (consolidated + parent), AP, customer deposits

### Cash flow statement
- CFO, capex, land acquisition, FCF conservative = CFO - capex - land acquisition

### Operating metrics (MD&A)
- Segment revenue split, marketing sales/pre-sales, land bank by project (ha), employee count

### Ratios to compute
- Gross margin, EBITDA margin, net margin, ROE, ROA, FCF margin
- DSO = AR / revenue × 365; DPO = AP / COGS × 365
- Net debt / EBITDA, EBITDA / interest, Liabilities / equity

### Market data (latest)
- Share price, market cap, 52-week range, P/E, P/B, dividend yield
- 12-month monthly close + volume + price range
- Credit ratings

### Debt details (latest balance sheet date)
- Each lender: principal, rate, maturity, collateral, status
- Maturity ladder by year, refinancing events (one-off costs broken down), average cost

### Holding structure & org (latest AR)
- Subsidiaries: name, activity, ownership %, via, assets, status
- Boards, committees, key people

### Sources (footer)
- Every AR PDF (by name, linked), latest interim, investor presentation, exchange, 1–3 third-party refs

---

## 15. Repository hygiene

- **Core tracked files**: `index.html`, `data.json`, `README.md`, `CHANGELOG.md` (internal only, never shown on page), `MASTER_PLAYBOOK.md`, `analysis_<lang>.md` (written reports if the user asked for them), `.github/` (price-update Action + script), `_template/` (reusable build pipeline for new companies).
- **Never commit**: one-off audit/extract/fix scripts (`_*.py`), extracted text/JSON dumps (`_*.txt`, `_*.json`), downloaded PDFs, `_shots/` (gitignore it).
- **Keep `_backup/`** with the last 1–2 pre-change copies of `index.html`/`data.json`, named `data.json.vYYYYMMDD` / `index.html.vYYYYMMDD`.
- **When cleaning**: list the deletion set first, exclude `_backup/`, `_shots/`, `_template/`, and `_analysis_*.md` (historical analysis docs may still be referenced). Remove `.bak` files (e.g. `.github/update-price.yml.bak`).
- Deleting tracked files: `git add -A` records the deletions; the commit message should say "chore: cleanup redundant audit scripts" or similar.
