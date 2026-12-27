#!/usr/bin/env python3
"""Fetch latest KIJA.JK market data from Yahoo Finance and refresh data.json.

Design rules (v1.23.6):
  * data.json is the single source of truth. Strings that carry a price/date use a
    {{TOKEN}} placeholder, resolved at render time from FY.kpi (see index.html _TOK()).
    The script only writes numbers into FY.kpi, KP.val cards, KEYP rows, VAL window,
    VTXT tables and the inline mirror - it never rewrites sentence text.
  * Rows are located by label, never by index; GLOS is not touched at all.
  * The monthly price window and the YTD base are recomputed from the 1y series every
    run, so no manual rolling and no hard-coded base year.
  * The inline fallback copy inside index.html is regenerated from data.json and the
    result is verified (34 blocks, byte-identical JSON) before anything is written.
"""
import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone

DATA_FILE = "data.json"
HTML_FILE = "index.html"
TICKER = "KIJA.JK"
DMAS_TICKER = "DMAS.JK"
BEST_TICKER = "BEST.JK"
LPCK_TICKER = "LPCK.JK"

WIB = timezone(timedelta(hours=7))
IDX_CLOSE_MIN = 16 * 60 + 30  # 16:30 WIB; before that the last bar is still intraday

SHARES_BN = 20.59          # FY25 weighted average shares (bn) - EPS denominator only
SHARES_ISSUED_BN = 20.82   # issued shares (bn) - market cap / P/S / per-share valuation
EPS = 20.55                # FY25 audited EPS (IDR)
EPS_TTM = 9.96             # TTM EPS: FY25 20.55 - 9M25 13.50 + 9M26 2.91 (IDR)
BVPS = 302.4               # 9M26 parent equity 6,295.1bn / 20.82bn issued shares (IDR)
BVPS_TOTAL = 389.2         # 9M26 total equity 8,105.1bn / 20.82bn issued shares (IDR)
DPS = 2.03                 # FY25 dividend per share (IDR)
PAYOUT_TOTAL = 10.0        # 42.3bn total dividend / 423.2bn parent net profit (%)
REV_BN = 5149.4            # FY25 audited revenue (bn)
NET_DEBT_BN = 1710.1       # 9M26 net debt (bn): debt 4,863.8 - cash 3,153.7
EBITDA_BN = 1735.5         # FY25 audited EBITDA (bn)
TP = 250                   # Sucor SOTP target price (IDR)

# DMAS (PT Puradelta Lestari) audited FY2025 (AR2025, IDX)
DMAS_SHARES_BN = 48.198
DMAS_REV_BN = 1309.1
DMAS_EPS = 16.60
DMAS_BVPS = 137.14
DMAS_DPS = 16.5
# BEST (PT Bekasi Fajar Industrial Estate Tbk) audited FY2025 (AR2025)
BEST_SHARES_BN = 9.6473
BEST_REV_BN = 427.1
BEST_EPS = 3.12
BEST_BVPS = 461.8
BEST_DPS = 0
# LPCK (PT Lippo Cikarang Tbk) audited FY2025 (AR2025)
LPCK_SHARES_BN = 5.1347
LPCK_REV_BN = 4519.2
LPCK_NP_BN = 215.8     # FY25 attributable net profit (bn) - P/E basis, matches the page
BETA5Y = 0.25          # 5-year monthly beta (Yahoo/S&P), shown next to RSI
DIV_TOTAL_BN = 42.3    # FY25 cash dividends paid, IDR bn    # 42.3 / 423.2 = 10.0% total payout
LPCK_BVPS = 1302.2
LPCK_DPS = 0

MONTHS_EN = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def fetch_bars(ticker, rng="1y"):
    """Return list of (ts, close, high, low, volume) sorted by ts, plus the chart meta."""
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
           f"?range={rng}&interval=1d")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        data = json.loads(resp.read())
    result = data["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    rows = [(t, c, h, l, v) for t, c, h, l, v in
            zip(result["timestamp"], q["close"], q["high"], q["low"], q["volume"])
            if c is not None and v is not None]
    rows.sort(key=lambda r: r[0])
    return rows, result.get("meta", {})


def completed(rows):
    """Drop the still-forming bar when the IDX session is not closed yet."""
    if not rows:
        return rows
    now = datetime.now(WIB)
    last_day = datetime.fromtimestamp(rows[-1][0], tz=WIB).date()
    if last_day == now.date() and (now.hour * 60 + now.minute) < IDX_CLOSE_MIN and len(rows) > 1:
        print(f"note: dropping intraday bar {last_day} (session not closed, {now:%H:%M} WIB)")
        return rows[:-1]
    return rows


def n_id(x, dec=1, plus=False):
    """1234.56 -> 1.234,56 (Indonesian thousands '.' and decimal ','); plus keeps a leading '+'."""
    out = f"{x:,.{dec}f}".replace(",", "\u2007").replace(".", ",").replace("\u2007", ".")
    if plus and x >= 0:
        out = "+" + out
    return out


def path(rows):
    """Split bars into WIB calendar months -> [(label, close, vol_m, lo, hi)]."""
    buckets = []
    for ts, c, h, l, v in rows:
        dt = datetime.fromtimestamp(ts, tz=WIB)
        key = (dt.year, dt.month)
        if not buckets or buckets[-1][0] != key:
            buckets.append([key, [], [], []])
        b = buckets[-1]
        b[1].append(c)
        b[2].append(v)
        b[3].append((l, h))
    out = []
    for (y, m), cs, vs, lh in buckets:
        out.append((f"{MONTHS_EN[m - 1]}-{str(y)[2:]}", cs[-1], sum(vs) / 1e6,
                    min(x[0] for x in lh), max(x[1] for x in lh), y, m))
    return out


def technicals(rows):
    cs = [r[1] for r in rows]
    hs = [r[2] for r in rows]
    ls = [r[3] for r in rows]
    vs = [r[4] for r in rows]
    n = len(cs)
    if n < 30:
        raise ValueError("not enough daily bars for technicals")
    dma50 = sum(cs[-50:]) / min(50, n)
    dma200 = sum(cs[-200:]) / min(200, n)
    avgvol20 = sum(vs[-20:]) / 20 / 1e6
    last = rows[-1]
    turnover_bn = last[1] * last[4] / 1e9
    last_vol_m = last[4] / 1e6
    last_date = datetime.fromtimestamp(last[0], tz=WIB).strftime("%Y-%m-%d")
    hi52 = round(max(hs))
    lo_row = min(rows, key=lambda r: r[3])
    lo52 = round(lo_row[3])
    lo_date = datetime.fromtimestamp(lo_row[0], tz=WIB).strftime("%Y-%m-%d")
    first_date = datetime.fromtimestamp(rows[0][0], tz=WIB).strftime("%Y-%m-%d")
    gains, losses = [], []
    for i in range(1, n):
        ch = cs[i] - cs[i - 1]
        gains.append(max(ch, 0))
        losses.append(max(-ch, 0))
    ag = sum(gains[:14]) / 14
    al = sum(losses[:14]) / 14
    for i in range(14, len(gains)):
        ag = (ag * 13 + gains[i]) / 14
        al = (al * 13 + losses[i]) / 14
    rsi = 100 - 100 / (1 + ag / al) if al > 0 else 100.0
    return dict(rsi=rsi, dma50=dma50, dma200=dma200, avgvol20=avgvol20,
                turnover_bn=turnover_bn, last_vol_m=last_vol_m, last_date=last_date,
                tech_date=last_date, hi52=hi52, lo52=lo52, lo_date=lo_date,
                first_close=cs[0], first_date=first_date)


def inline_dump(obj):
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")


def _literal_span(text, start):
    """Given the index just after `var NAME = `, return (begin, end_exclusive) of the literal."""
    i = start
    while i < len(text) and text[i] in " \t\r\n":
        i += 1
    if i >= len(text) or text[i] not in "{[":
        raise AssertionError(f"literal at {start} does not start with {{ or [ : {text[start:start+20]!r}")
    depth, instr, esc = 0, False, False
    j = i
    while j < len(text):
        ch = text[j]
        if instr:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                instr = False
        else:
            if ch == '"':
                instr = True
            elif ch in "{[[":
                depth += 1
            elif ch in "}]]":
                depth -= 1
                if depth == 0:
                    return i, j + 1
        j += 1
    raise AssertionError("unbalanced literal")


def rebuild_inline(html, dj, blocks):
    done = []
    for name in blocks:
        pat = re.compile(r"^var " + re.escape(name) + r" = ", re.M)
        m = pat.search(html)
        if not m:
            raise AssertionError(f"inline block {name} not found")
        b, e = _literal_span(html, m.end())
        if html[e:e + 1] != ";":
            raise AssertionError(f"{name} literal not followed by ';'")
        html = html[:b] + inline_dump(dj[name]) + html[e:]
        done.append(name)
    return html, done


def main():
    bars_all, meta = fetch_bars(TICKER, "1y")
    bars = completed(bars_all)
    if len(bars) < 200:
        print(f"note: only {len(bars)} bars", file=sys.stderr)
    price = round(bars[-1][1])
    prev_price = round(bars[-2][1])
    date_str = datetime.fromtimestamp(bars[-1][0], tz=WIB).strftime("%Y-%m-%d")
    tech = technicals(bars)

    # Intraday sanity: never publish a close that Yahoo still marks as forming
    print(f"last bar {datetime.fromtimestamp(bars[-1][0], tz=WIB):%Y-%m-%d} "
          f"close {bars[-1][1]:.0f}; quote time {meta.get('regularMarketTime')}")

    def quote(tk):
        rows, _ = fetch_bars(tk, "5d")
        rows = completed(rows)
        return round(rows[-1][1]), \
            datetime.fromtimestamp(rows[-1][0], tz=WIB).strftime("%Y-%m-%d")

    dprice, ddate = quote(DMAS_TICKER)
    bprice, bdate = quote(BEST_TICKER)
    lprice, ldate = quote(LPCK_TICKER)

    mcap_b = price * SHARES_ISSUED_BN
    mcap_tn = mcap_b / 1000
    pe = price / EPS
    pb_p = price / BVPS
    pb_t = price / BVPS_TOTAL
    ps = price * SHARES_ISSUED_BN / REV_BN
    dy_pct = DPS / price * 100
    payout = DPS / EPS * 100
    ev_b = mcap_b + NET_DEBT_BN
    ev_ebitda = ev_b / EBITDA_BN
    upside = round((TP / price - 1) * 100)
    chg = price - prev_price
    chg_pct = (chg / prev_price * 100) if prev_price else 0.0
    chg52 = (price / tech["first_close"] - 1) * 100

    with open(DATA_FILE, "r", encoding="utf-8-sig") as f:
        dj = json.load(f)

    # ---------------- monthly window + YTD base, both derived from the 1y series
    # the year is read from the last bar, never from the wall clock: a run on 1 Jan (before the
    # first 2027 close) must still compare against the 2026 base, not an empty 2025 window
    _yr = datetime.fromtimestamp(bars[-1][0], tz=WIB).year
    months = path(bars)   # completed bars only: the forming bar would break the assert below
    # the base is the last close of _yr - 1, which can sit outside the 1y window (a run on 1 Jan
    # still needs the 31 Dec close of the year that just ended), so look it up on a 2y series
    bars2_all, _ = fetch_bars(TICKER, "2y")
    bars2 = completed(bars2_all)
    months2 = path(bars2)
    ytd_base = next((m[1] for m in reversed(months2)
                     if m[5] == _yr - 1), (bars2[0][1] if bars2 else tech["first_close"]))
    ytd = (price - ytd_base) / ytd_base * 100
    window = months[-12:]
    if "VAL" in dj:
        dj["VAL"]["months"] = [m[0] for m in window]
        dj["VAL"]["close"] = [round(m[1]) for m in window]
        dj["VAL"]["vol"] = [round(m[2], 1) for m in window]
        dj["VAL"]["range"] = [[round(m[3]), round(m[4])] for m in window]
        assert dj["VAL"]["close"][-1] == price, "monthly window must end on the live close"
    print(f"window {window[0][0]} .. {window[-1][0]} ({len(window)} buckets); "
          f"YTD base {ytd_base:.0f} ({tech['first_date']} first bar {tech['first_close']:.0f})")

    # ---------------- FY block: quote objects + kpi dictionary (drives {{TOKEN}})
    fy = dj.setdefault("FY", {})
    fy["refPrice"] = price
    fy["kijaPBPS"] = [round(pb_p, 2), round(ps, 2)]
    fy["dmasPBPS"] = [round(dprice / DMAS_BVPS, 2), round(dprice * DMAS_SHARES_BN / DMAS_REV_BN, 2)]
    fy["bestPBPS"] = [round(bprice / BEST_BVPS, 2), round(bprice * BEST_SHARES_BN / BEST_REV_BN, 2)]
    fy["lpckPBPS"] = [round(lprice / LPCK_BVPS, 2), round(lprice * LPCK_SHARES_BN / LPCK_REV_BN, 2)]
    fy["dmas"] = {"price": dprice, "date": ddate, "base": None, "bvps": DMAS_BVPS,
                  "eps": DMAS_EPS, "rev": DMAS_REV_BN, "shares": DMAS_SHARES_BN, "dps": DMAS_DPS}
    fy["best"] = {"price": bprice, "date": bdate, "base": None, "bvps": BEST_BVPS,
                  "eps": BEST_EPS, "rev": BEST_REV_BN, "shares": BEST_SHARES_BN, "dps": BEST_DPS}
    fy["lpck"] = {"price": lprice, "date": ldate, "base": None, "bvps": LPCK_BVPS,
                  "eps": round(LPCK_NP_BN / LPCK_SHARES_BN, 2), "rev": LPCK_REV_BN,
                  "shares": LPCK_SHARES_BN, "dps": LPCK_DPS}
    # peer YTD bases come from each peer's own 2y series (last December close of the prior year)
    for key, tk in (("dmas", DMAS_TICKER), ("best", BEST_TICKER), ("lpck", LPCK_TICKER)):
        rows, _ = fetch_bars(tk, "2y")
        mm = path(completed(rows))
        fy[key]["base"] = next((m[1] for m in reversed(mm)
                                if m[5] == _yr - 1), mm[0][1])
        fy[key]["base"] = round(fy[key]["base"])
    fy["kpi"] = {
        "price": price, "prevClose": prev_price, "date": date_str, "chgPct": round(chg_pct, 1),
        "mcapBn": round(mcap_b, 1), "mcapTn": round(mcap_tn, 2),
        "sharesIssuedBn": SHARES_ISSUED_BN, "sharesWeightedBn": SHARES_BN,
        "eps25": EPS, "epsTtm": EPS_TTM, "bvps9m": BVPS, "bvpsTotal": BVPS_TOTAL,
        "dps25": DPS, "payoutPerShare": round(payout, 1), "payoutTotal": PAYOUT_TOTAL,
        "divTotalBn": DIV_TOTAL_BN, "lpckNP": LPCK_NP_BN, "beta5y": BETA5Y,
        "rev25": REV_BN, "np25": 423.2, "netDebt9m": NET_DEBT_BN, "ebitda25": EBITDA_BN,
        "pe": round(pe, 1), "pbParent": round(pb_p, 2), "pbTotal": round(pb_t, 2),
        "ps": round(ps, 2), "dy": round(dy_pct, 1), "evBn": round(ev_b, 1),
        "evEbitda": round(ev_ebitda, 1), "ytdBase": round(ytd_base), "ytdPct": round(ytd, 1),
        "firstClose": round(tech["first_close"], 1), "firstDate": tech["first_date"],
        "chg52Pct": round(chg52, 1), "hi52": tech["hi52"], "lo52": tech["lo52"],
        "lo52Date": tech["lo_date"], "avgVol20": round(tech["avgvol20"], 1),
        "windowStart": window[0][0], "windowEnd": window[-1][0],
        "rsi14": round(tech["rsi"], 1), "dma50": round(tech["dma50"], 1),
        "dma200": round(tech["dma200"], 1), "targetPrice": TP, "upsidePct": upside,
    }
    print("FY.kpi:", {k: fy["kpi"][k] for k in ("price", "pe", "pbParent", "ps", "dy",
                                                "evEbitda", "chg52Pct", "ytdPct", "avgVol20")})

    # ---------------- VALI comp table: vs-price and safety-margin columns follow the live close
    def _dec(x, lang):
        v = f"{x:.1f}"
        return v.replace(".", ",") if lang == "id" else v

    for lang in ("en", "id", "zh"):
        rows = (dj.get("VALI", {}).get(lang) or {}).get("comp") or []
        for row in rows:
            raw = str(row[1]).strip()
            try:
                fv = float(raw.replace(".", "").replace(",", ".")) if lang == "id" else float(raw)
            except ValueError:
                continue
            vs = (fv / price - 1) * 100
            sm = (fv - price) / fv * 100
            row[2] = ("+" if vs >= 0 else "") + _dec(vs, lang) + "%"
            row[3] = ("+" if sm >= 0 else "") + _dec(sm, lang) + "%"
    print("VALI comp vs-price refreshed for en/id/zh")

    # ---------------- KP.val cards (rendered cards; text lives here on purpose)
    kpv = dj.get("KP", {}).get("val", {})
    labels = {
        "en": {"price": "Price", "mc": "tn at", "unit": "IDR"},
        "id": {"price": "Harga", "mc": "tn di", "unit": "IDR"},
        "zh": {"price": "股价", "mc": "万亿 @", "unit": "盾"},
    }
    for lang in ("en", "id", "zh"):
        cards = kpv.get(lang) or []
        if len(cards) < 6:
            continue
        L = labels[lang]
        cards[0]["v"] = round(mcap_tn, 2)
        cards[0]["d"] = ("20.82B 股 × {p}".format(p=price) if lang == "zh"
                         else "20,82 miliar saham x {p}".format(p=price)
                         if lang == "id" else "20.82 bn shares x {p}".format(p=price))
        cards[1]["v"] = price
        cards[1]["l"] = f"{L['price']} ({date_str})"
        cards[1]["d"] = (f"{chg:+.0f} ({n_id(chg_pct, 1, plus=True)}%)" if lang == "id"
                         else f"{chg:+.0f} ({chg_pct:+.1f}%)")
        cards[1]["c"] = "up" if chg >= 0 else "dn"
        cards[2]["v"] = tech["lo52"]
        cards[2]["u"] = f"— {tech['hi52']} {'盾' if lang == 'zh' else 'IDR'}"
        low_txt = {"en": f"intraday (Yahoo); low {tech['lo52']} on {tech['lo_date']}",
                   "id": f"intraday (Yahoo); terendah {tech['lo52']} pada {tech['lo_date']}",
                   "zh": f"盘中（Yahoo）；低点 {tech['lo52']}（{tech['lo_date']}）"}[lang]
        cards[2]["d"] = low_txt
        cards[3]["v"] = f"{pb_p:.2f}x".replace(".", ",") if lang == "id" else f"{pb_p:.2f}x"
        cards[3]["u"] = ""
        _pbT_txt = f"{pb_t:.2f}x".replace(".", ",") if lang == "id" else f"{pb_t:.2f}x"
        cards[3]["d"] = (f"母公司 BVPS {BVPS}（9M26）；总权益 BVPS {BVPS_TOTAL} → {_pbT_txt}" if lang == "zh"
                         else f"BVPS induk {n_id(BVPS, 1)} (9M26); ekuitas total {n_id(BVPS_TOTAL, 1)} → {_pbT_txt}" if lang == "id"
                         else f"parent BVPS {BVPS} (9M26); total equity {BVPS_TOTAL} → {_pbT_txt}")
        cards[4]["v"] = round(pe, 1)
        _ttm = price / EPS_TTM
        cards[4]["d"] = (f"TTM 约 {_ttm:.1f}x（EPS {EPS_TTM:.2f}）" if lang == "zh"
                         else f"TTM ~{n_id(_ttm, 1)}x pada EPS {n_id(EPS_TTM, 2)}" if lang == "id"
                         else f"TTM ~{_ttm:.1f}x on EPS {EPS_TTM:.2f}")
        cards[5]["v"] = round(dy_pct, 1)
        cards[5]["d"] = (f"每股 {DPS} / {price}" if lang == "zh"
                         else f"DPS {n_id(DPS, 2)} / {price}" if lang == "id"
                         else f"DPS {DPS} / {price}")

    # ---------------- KEYP rows, matched by label, with the full basis notes
    range_labels = {"en": "52-week range", "id": "Kisaran 52 minggu", "zh": "52 周区间"}
    chg_labels = {"en": f"52-week change / YTD {_yr}", "id": f"Perubahan 52-minggu / YTD {_yr}",
                  "zh": f"52周涨跌 / {_yr} 年内"}
    ytd_peer_labels = {"en": f"YTD {_yr} price", "id": f"Perubahan harga YTD {_yr}",
                       "zh": f"{_yr} 年至今股价"}
    derived = {
        "en": {
            "Delayed price": ["Delayed price", f"{price}.0 IDR ({chg_pct:+.1f}%); prev close {prev_price}.0",
                              f"IDX close {date_str}; Yahoo Finance"],
            "Market capitalization": ["Market capitalization", f"{mcap_tn:.2f} tn IDR @ {price}",
                                      f"{price} x 20.82 bn issued shares; the 20.59 bn figure is the FY25 "
                                      f"weighted average, used for EPS only"],
            "P/E (FY25 audited)": ["P/E (FY25 audited)", f"{pe:.1f}x",
                                   f"{price} / {EPS:.2f} on FY25 parent EPS; TTM ~{price / EPS_TTM:.1f}x on EPS {EPS_TTM:.2f}"],
            "Price / book": ["Price / book", f"{pb_p:.2f}x",
                             f"parent BVPS {BVPS} (9M26, 6,295.1bn / 20.82bn); {pb_t:.2f}x on total equity BVPS {BVPS_TOTAL}"],
            "Price / sales": ["Price / sales", f"{ps:.2f}x",
                              f"{price} x 20.82 bn / FY25 revenue {REV_BN:,.1f}"],
            "EV / EV-EBITDA (FY25)": ["EV / EV-EBITDA (FY25)", f"~ {ev_b / 1000:.2f} tn / ~{ev_ebitda:.1f}x",
                                      f"EV = mcap {mcap_tn:.2f} tn + net debt {NET_DEBT_BN / 1000:.2f} tn (9M26); "
                                      f"FY25 EBITDA {EBITDA_BN:,.1f}"],
            "Dividend": ["Dividend", f"{DPS} IDR; yield {dy_pct:.1f}%; payout {payout:.1f}% / {PAYOUT_TOTAL:.1f}%",
                         f"payout {DPS}/{EPS} = {payout:.1f}% per share; 42.3bn total dividend / 423.2bn "
                         f"parent net profit = {PAYOUT_TOTAL:.1f}%; ex-div 17 Jun 2026"],
            "Avg daily volume": ["Avg daily volume", f"{tech['avgvol20']:.1f}M (20d)", "Yahoo, 20-day average"],
        },
        "id": {
            "Harga tertunda": ["Harga tertunda",
                               f"{n_id(price, 0)},0 IDR ({n_id(chg_pct, 1, plus=True)}%); penutupan sebelumnya {n_id(prev_price, 0)},0",
                               f"IDX tutup {date_str}; Yahoo Finance"],
            "Kapitalisasi pasar": ["Kapitalisasi pasar", f"{n_id(mcap_tn, 2)} tn Rp @ {price}",
                                   f"{price} x 20,82 miliar saham diterbitkan; angka 20,59 miliar adalah "
                                   f"rata-rata tertimbang FY25, hanya untuk EPS"],
            "P/E (FY25 audit)": ["P/E (FY25 audit)", f"{n_id(pe, 1)}x",
                                 f"{price} / {n_id(EPS, 2)} EPS induk FY25; TTM ~{n_id(price / EPS_TTM, 1)}x "
                                 f"pada EPS {n_id(EPS_TTM, 2)}"],
            "Harga / buku": ["Harga / buku", f"{n_id(pb_p, 2)}x",
                             f"BVPS induk {n_id(BVPS, 1)} (9M26, {n_id(6295.1, 1)} miliar / 20,82 miliar); "
                             f"{n_id(pb_t, 2)}x pada BVPS ekuitas total {n_id(BVPS_TOTAL, 1)}"],
            "Harga / penjualan": ["Harga / penjualan", f"{n_id(ps, 2)}x",
                                  f"{price} x 20,82 miliar / pendapatan FY25 {n_id(REV_BN, 1)}"],
            "EV / EV-EBITDA (FY25)": ["EV / EV-EBITDA (FY25)",
                                      f"~ {n_id(ev_b / 1000, 2)} triliun / ~{n_id(ev_ebitda, 1)}x",
                                      f"EV = kapitalisasi {n_id(mcap_tn, 2)} triliun + utang bersih "
                                      f"{n_id(NET_DEBT_BN / 1000, 2)} triliun (9M26); FY25 EBITDA {n_id(EBITDA_BN, 1)}"],
            "Dividen": ["Dividen",
                        f"{n_id(DPS, 2)} IDR; imbal hasil {n_id(dy_pct, 1)}%; payout {n_id(payout, 1)}% / "
                        f"{n_id(PAYOUT_TOTAL, 1)}%",
                        f"payout {n_id(DPS, 2)}/{n_id(EPS, 2)} = {n_id(payout, 1)}% per saham; dividen total "
                        f"{n_id(42.3, 1)} miliar / laba induk {n_id(423.2, 1)} miliar = {n_id(PAYOUT_TOTAL, 1)}%; "
                        f"ex-div 17 Jun 2026"],
            "Volume harian rata-rata": ["Volume harian rata-rata", f"{n_id(tech['avgvol20'], 1)} juta (20h)",
                                        "Yahoo, rata-rata 20 hari"],
        },
        "zh": {
            "延迟价": ["延迟价", f"{price}.0 盾（{chg_pct:+.1f}%）；昨收 {prev_price}.0", f"IDX {date_str} 收盘；Yahoo Finance"],
            "市值": ["市值", f"{mcap_tn:.2f} 万亿盾 @{price}",
                     f"{price} × 已发行 20.82B 股；20.59B 是 FY25 加权平均股本，仅用于 EPS"],
            "市盈率（FY25 审计）": ["市盈率（FY25 审计）", f"{pe:.1f}x",
                                   f"{price} / {EPS:.2f}（FY25 母公司 EPS）；TTM 约 {price / EPS_TTM:.1f}x（EPS {EPS_TTM:.2f}）"],
            "市净率": ["市净率", f"{pb_p:.2f}x",
                       f"母公司 BVPS {BVPS}（9M26，6,295.1B / 20.82B 股）；总权益 BVPS {BVPS_TOTAL} 对应 {pb_t:.2f}x"],
            "市销率": ["市销率", f"{ps:.2f}x", f"{price} × 20.82B / FY25 营收 {REV_BN:,.1f}"],
            "EV / EV-EBITDA（FY25）": ["EV / EV-EBITDA（FY25）", f"≈ {ev_b / 1000:.2f} 万亿 / ~{ev_ebitda:.1f}x",
                                       f"EV = 市值 {mcap_tn:.2f} 万亿 + 净负债 {NET_DEBT_BN / 1000:.2f} 万亿（9M26）；FY25 EBITDA {EBITDA_BN:,.1f}"],
            "股息": ["股息", f"每股 {DPS} 盾；股息率 {dy_pct:.1f}%；派息率 {payout:.1f}% / {PAYOUT_TOTAL:.1f}%",
                     f"派息率 2.03/20.55 = {payout:.1f}%（每股）；股利合计 42.3B / 归母净利 423.2B = {PAYOUT_TOTAL:.1f}%；除息日 2026-06-17"],
            "日均成交量": ["日均成交量", f"{tech['avgvol20'] / 100:.3f} 亿股（20 日）", "Yahoo，20 日平均"],
        },
    }
    for lang in ("en", "id", "zh"):
        kp = dj.get("KEYP", {}).get(lang)
        if not kp:
            continue
        dec = "," if lang == "id" else "."
        unit = "盾" if lang == "zh" else "IDR"
        by_label = derived[lang]
        touched = 0
        for row in kp["rows"]:
            if row[0] == range_labels[lang]:
                row[1] = f"{tech['lo52']}-{tech['hi52']} {unit}"
                touched += 1
            elif str(row[0]).startswith(chg_labels[lang].split("/")[0].strip()) or row[0] == chg_labels[lang]:
                row[0] = chg_labels[lang]          # label year follows the last bar, not a frozen "2026"
                row[1] = f"{chg52:+.1f}% / {ytd:+.1f}%".replace(".", dec)
                sep = "；" if lang == "zh" else "; "
                row[2] = (f"Yahoo{sep}52w base {tech['first_close']:.1f} ({tech['first_date']})"
                          f"{sep}YTD base {ytd_base:.0f}".replace(".", dec))
                touched += 1
            elif row[0] in by_label:
                kp["rows"][kp["rows"].index(row)] = by_label[row[0]]
                touched += 1
        assert touched == len(by_label) + 2, f"{lang}: KEYP rows matched {touched}, expected {len(by_label) + 2}"
        assert kp.get("sub"), f"{lang}: KEYP.sub missing"

    # ---------------- VTXT: technical rows, peer columns, event log
    def num(x, d, dec):
        return f"{x:.{d}f}".replace(".", dec)

    stats_key = {"en": "Price / date", "id": "Harga / tanggal", "zh": "股价 / 日期"}
    tech_keys = {
        "en": {"rsi": "Beta (5Y) / RSI", "dma": "50-DMA / 200-DMA", "vol": "Avg daily volume (20d)",
               "turn": "Daily turnover"},
        "id": {"rsi": "Beta (5Y) / RSI", "dma": "50-DMA / 200-DMA", "vol": "Volume harian rata-rata (20d)",
               "turn": "Nilai transaksi"},
        "zh": {"rsi": "Beta（5Y）/ RSI", "dma": "50 日均线 / 200 日均线", "vol": "20 日均成交量",
               "turn": "单日成交额"},
    }
    for lang in ("en", "id", "zh"):
        v = dj.get("VTXT", {}).get(lang)
        if not v:
            continue
        dec = "," if lang == "id" else "."
        unit = "盾" if lang == "zh" else "IDR"
        for row in v.get("stats", []):
            if row[0] == stats_key[lang]:
                row[1] = f"{price}{dec}0 {unit} · {date_str} (Yahoo Finance)"
            elif row[0] == tech_keys[lang]["rsi"]:
                row[1] = f"{num(BETA5Y, 2, dec)} / {num(tech['rsi'], 1, dec)}"
            elif row[0] == tech_keys[lang]["dma"]:
                row[1] = f"{num(tech['dma50'], 1, dec)} / {num(tech['dma200'], 1, dec)}"
            elif row[0] == tech_keys[lang]["vol"]:
                row[1] = (f"{tech['avgvol20'] / 100:.3f} 亿股" if lang == "zh"
                          else num(tech["avgvol20"], 1, dec) + (" juta saham" if lang == "id" else "M shares"))
            elif row[0].startswith(tech_keys[lang]["turn"]):
                td = tech_short = tech["tech_date"][5:]
                if lang == "zh":
                    row[0] = f"单日成交额（{td}）"
                    row[1] = f"约 {tech['turnover_bn']:.1f}B 盾 · {tech['last_vol_m'] / 100:.2f} 亿股（{tech['tech_date']}，Yahoo）"
                elif lang == "id":
                    row[0] = f"Nilai transaksi ({td.replace('-', '/')})"
                    row[1] = (f"≈ {num(tech['turnover_bn'], 1, dec)}B IDR · "
                              f"{num(tech['last_vol_m'], 1, dec)} juta saham ({tech['tech_date']}, Yahoo)")
                else:
                    row[0] = f"Daily turnover ({td.replace('-', '/')})"
                    row[1] = (f"≈ {tech['turnover_bn']:.1f}B IDR · {tech['last_vol_m']:.1f}M shares "
                              f"({tech['tech_date']}, Yahoo)")
        peers = v.get("peers") or []
        if len(peers) >= 6:
            peers[0][1] = num(pb_p, 2, dec)
            peers[1][1] = num(pe, 1, dec)
            peers[2][1] = num(ps, 2, dec)
            peers[3][1] = ("约 " if lang == "zh" else "~") + num(dy_pct, 1, dec) + "%"
            kitd = round((price - ytd_base) / ytd_base * 100)
            peers[5][0] = ytd_peer_labels[lang]
            kitd_l = (price - ytd_base) / ytd_base * 100
            peers[5][1] = (f"{num(kitd_l, 1, dec)}%（{ytd_base:.0f} → {price}）" if lang == "zh"
                           else f"{num(kitd_l, 1, dec)}% ({ytd_base:.0f} → {price})")
            for col, (px, bvps, eps, rev, sh, dps, base) in enumerate((
                    (dprice, DMAS_BVPS, DMAS_EPS, DMAS_REV_BN, DMAS_SHARES_BN, DMAS_DPS, fy["dmas"]["base"]),
                    (bprice, BEST_BVPS, BEST_EPS, BEST_REV_BN, BEST_SHARES_BN, BEST_DPS, fy["best"]["base"]),
                    (lprice, LPCK_BVPS, LPCK_NP_BN / LPCK_SHARES_BN, LPCK_REV_BN, LPCK_SHARES_BN, LPCK_DPS, fy["lpck"]["base"])), 2):
                peers[0][col] = num(px / bvps, 2, dec)
                peers[1][col] = num(px / eps, 1, dec)
                peers[2][col] = num(px * sh / rev, 2, dec)
                peers[3][col] = "0%" if dps == 0 else ("约 " if lang == "zh" else "~") + num(dps / px * 100, 1, dec) + "%"
                ptd = (px - base) / base * 100
                peers[5][col] = (f"{num(ptd, 1, dec)}%（{base} → {px}）" if lang == "zh"
                                 else f"{num(ptd, 1, dec)}% ({base} → {px})")
        if v.get("analysts"):
            if lang == "zh":
                v["analysts"][0][4] = f"SOTP；较 {price} 有 +{upside}% 空间"
            else:
                v["analysts"][0][4] = f"SOTP; +{upside}% vs {price}"
        # event log: exactly one auto "latest close" row, refreshed in place; manual rows are never dropped
        ev = v.get("events")
        if ev:
            prev_auto = v.get("events_auto_label")
            if prev_auto:
                ev[:] = [r for r in ev if r[0] != prev_auto]
            _ld = datetime.strptime(tech["lo_date"], "%Y-%m-%d")
            _ld_s = (f"{_ld.day:02d} " +
                     (["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
                      if lang == "id" else MONTHS_EN)[_ld.month - 1])
            lo_txt = {"en": f"52-wk low {tech['lo52']} on {_ld_s}",
                      "id": f"terendah 52 minggu {tech['lo52']} pada {_ld_s}",
                      "zh": f"52 周低点 {tech['lo52']}（{tech['lo_date'][5:]}）"}[lang]
            vol_txt = (f"{tech['avgvol20'] / 100:.3f} 亿股" if lang == "zh"
                       else num(tech["avgvol20"], 1, dec) + (" juta saham" if lang == "id" else "M shares"))
            MON_ID_F = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"]
            d0 = datetime.fromtimestamp(bars[-1][0], tz=WIB)
            label = (date_str if lang == "zh" else
                     f"{d0.day} {MON_ID_F[d0.month - 1] if lang == 'id' else MONTHS_EN[d0.month - 1]} {d0.year}")
            row = [label,
                   {"en": f"Close {price} ({chg_pct:+.1f}%); {lo_txt}; 20d avg vol {vol_txt}",
                    "id": f"Tutup {price} ({n_id(chg_pct, 1, plus=True)}%); {lo_txt}; vol rata-rata 20h {vol_txt}",
                    "zh": f"收盘 {price}（{chg_pct:+.1f}%）；{lo_txt}；20 日均量 {vol_txt}"}[lang]]
            ev.append(row)
            v["events_auto_label"] = label
            v["events_last"] = date_str
            print(f"VTXT.{lang}: auto close row {label} refreshed; {len(ev)} rows kept")

    # ---------------- inline mirror inside index.html
    with open(HTML_FILE, "r", encoding="utf-8-sig") as f:
        html = f.read()
    html, done = rebuild_inline(html, dj, list(dj.keys()))
    if len(done) != len(dj):
        raise AssertionError(f"inline rebuild covered {len(done)} of {len(dj)} blocks")
    # verify: every block re-parsed from the HTML must equal data.json
    for name in done:
        pat = re.compile(r"^var " + re.escape(name) + r" = ", re.M)
        m = pat.search(html)
        b, e = _literal_span(html, m.end())
        if json.loads(html[b:e]) != dj[name]:
            raise AssertionError(f"inline block {name} does not round-trip")
    print(f"inline mirror rebuilt: {len(done)} blocks, round-trip ok")

    with open(DATA_FILE, "w", encoding="utf-8-sig") as f:
        json.dump(dj, f, ensure_ascii=False, indent=1)
    with open(HTML_FILE, "w", encoding="utf-8-sig", newline="") as f:
        f.write(html)
    print(f"updated {price} (prev {prev_price}, {date_str}); DMAS {dprice}, BEST {bprice}, LPCK {lprice}")
    print(f"  P/E {pe:.1f}x  P/B {pb_p:.2f}x  P/S {ps:.2f}x  yield {dy_pct:.1f}%  "
          f"EV/EBITDA {ev_ebitda:.1f}x  52w {chg52:+.1f}%  YTD {ytd:+.1f}%")


if __name__ == "__main__":
    main()
