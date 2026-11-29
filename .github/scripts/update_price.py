#!/usr/bin/env python3
"""Fetch latest KIJA.JK closing price from Yahoo Finance and update data.json."""
import json
import re
import sys
import urllib.request
from datetime import datetime, timezone

DATA_FILE = "data.json"
TICKER = "KIJA.JK"
DMAS_TICKER = "DMAS.JK"
BEST_TICKER = "BEST.JK"
LPCK_TICKER = "LPCK.JK"
SHARES_BN = 20.59  # FY25 weighted avg shares (bn), for EPS only
SHARES_ISSUED_BN = 20.82  # issued shares (bn), for market cap / P/S / per-share valuation
YTD_BASE = 210.0  # 2025-12-30 close, YTD 2026 base (52-week base is the separate first_close from Yahoo)
EPS = 20.55        # FY25 audited EPS (IDR)
EPS_TTM = 9.96     # TTM EPS: FY25 20.55 − 9M25 13.50 + 9M26 2.91 (IDR)
BVPS = 302.4       # 9M26 parent equity 6,295.1bn / 20.82bn issued shares (IDR)
BVPS_TOTAL = 389.2 # 9M26 total equity 8,105.1bn / 20.82bn issued shares (IDR)
DPS = 2.03         # FY25 dividend per share (IDR)
REV_BN = 5149.4    # FY25 audited revenue (bn)
NET_DEBT_BN = 1710.1  # 9M26 net debt (bn): debt 4,863.8 - cash 3,153.7
EBITDA_BN = 1735.5    # FY25 audited EBITDA (bn)
TP = 250           # Sucor SOTP target price (IDR)
# DMAS (PT Puradelta Lestari) audited FY2025 (AR2025, IDX)
DMAS_SHARES_BN = 48.198   # issued & paid-up shares (bn)
DMAS_REV_BN = 1309.1      # FY25 audited revenue (bn)
DMAS_EPS = 16.60          # FY25 audited attributable EPS (800.3/48.198)
DMAS_BVPS = 137.14        # FY25 audited parent BVPS (6,609.8/48.198)
DMAS_DPS = 16.5           # FY25 dividend per share (paid Jul 2026)
DMAS_BASE = 129           # end-2025 close (YTD base)
# BEST (PT Bekasi Fajar Industrial Estate Tbk) audited FY2025 (AR2025)
BEST_SHARES_BN = 9.6473   # issued shares (bn)
BEST_REV_BN = 427.1       # FY25 audited revenue (bn)
BEST_EPS = 3.12           # FY25 audited attributable EPS (30.1/9.6473)
BEST_BVPS = 461.8         # FY25 audited parent BVPS (4,455.5/9.6473)
BEST_DPS = 0              # no cash dividend since FY2018
BEST_BASE = 111           # end-2025 close (YTD base)
# LPCK (PT Lippo Cikarang Tbk) audited FY2025 (AR2025)
LPCK_SHARES_BN = 5.1347   # issued & paid-up shares after 2025 rights issue (bn)
LPCK_REV_BN = 4519.2      # FY25 audited revenue (bn)
LPCK_EPS = 48             # FY25 audited basic EPS (Rp, full)
LPCK_BVPS = 1302.2        # FY25 audited parent BVPS (6,686.6/5.1347)
LPCK_DPS = 0              # no FY2025 cash dividend
LPCK_BASE = 575           # end-2025 close (YTD base)

def fetch_price(ticker):
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=5d&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read())
    result = data["chart"]["result"][0]
    closes = result["indicators"]["quote"][0]["close"]
    timestamps = result["timestamp"]
    # Drop None closes
    valid = [(t, c) for t, c in zip(timestamps, closes) if c is not None]
    if not valid:
        raise ValueError("No valid closes found")
    last_ts, last_close = valid[-1]
    prev_close = valid[-2][1] if len(valid) >= 2 else last_close
    return round(last_close), round(prev_close), last_ts

def fetch_technicals(ticker):
    """Fetch ~1y daily bars; return rsi14, dma50, dma200, avgvol20, last_turnover_bn, last_vol_m,
    last_date, hi52, lo52, lo_date, first_close."""
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}?range=1y&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = json.loads(resp.read())
    result = data["chart"]["result"][0]
    q = result["indicators"]["quote"][0]
    closes, highs, lows, vols, ts = q["close"], q["high"], q["low"], q["volume"], result["timestamp"]
    rows = [(t, c, h, l, v) for t, c, h, l, v in zip(ts, closes, highs, lows, vols) if c is not None and v is not None]
    if len(rows) < 30:
        raise ValueError("Not enough daily data for technicals")
    cs = [r[1] for r in rows]
    hs = [r[2] for r in rows]
    ls = [r[3] for r in rows]
    vs = [r[4] for r in rows]
    n = len(cs)
    def avg(a, k):
        return sum(a[-k:]) / k
    dma50 = avg(cs, 50)
    dma200 = avg(cs, min(200, n))
    avgvol20 = avg(vs, 20) / 1e6
    last = rows[-1]
    last_turnover_bn = last[1] * last[4] / 1e9
    last_vol_m = last[4] / 1e6
    last_date = datetime.fromtimestamp(last[0], tz=timezone.utc).strftime("%Y-%m-%d")
    hi52 = round(max(hs))
    lo_row = min(rows, key=lambda r: r[3])
    lo52 = round(lo_row[3])
    lo_date = datetime.fromtimestamp(lo_row[0], tz=timezone.utc).strftime("%Y-%m-%d")
    first_close = cs[0]
    # Wilder RSI-14
    gains, losses = [], []
    for i in range(1, n):
        ch = cs[i] - cs[i - 1]
        gains.append(max(ch, 0)); losses.append(max(-ch, 0))
    ag = sum(gains[:14]) / 14; al = sum(losses[:14]) / 14
    for i in range(14, len(gains)):
        ag = (ag * 13 + gains[i]) / 14
        al = (al * 13 + losses[i]) / 14
    rsi = 100 - 100 / (1 + ag / al) if al > 0 else 100
    return rsi, dma50, dma200, avgvol20, last_turnover_bn, last_vol_m, last_date, hi52, lo52, lo_date, first_close

def main():
    price, prev_price, ts = fetch_price(TICKER)
    dprice, _, dts = fetch_price(DMAS_TICKER)
    bprice, _, bts = fetch_price(BEST_TICKER)
    lprice, _, lts = fetch_price(LPCK_TICKER)
    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
    date_str = dt.strftime("%Y-%m-%d")
    ddt = datetime.fromtimestamp(dts, tz=timezone.utc)
    ddate_str = ddt.strftime("%Y-%m-%d")
    bdt = datetime.fromtimestamp(bts, tz=timezone.utc)
    bdate_str = bdt.strftime("%Y-%m-%d")
    ldt = datetime.fromtimestamp(lts, tz=timezone.utc)
    ldate_str = ldt.strftime("%Y-%m-%d")
    # time-sensitive technical rows (KIJA only)
    rsi, dma50, dma200, avgvol20, turn_bn, last_vol_m, tech_date, hi52, lo52, lo_date, first_close = fetch_technicals(TICKER)

    # price-derived valuation constants (recomputed every run)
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
    chg_pct = (price - prev_price) / prev_price * 100 if prev_price else 0.0

    with open(DATA_FILE, "r", encoding="utf-8-sig") as f:
        dj = json.load(f)

    # Update refPrice + price-derived peer-chart data in FY section
    if "FY" in dj:
        dj["FY"]["refPrice"] = price
        dj["FY"]["kijaPBPS"] = [round(price / BVPS, 2), round(price * SHARES_ISSUED_BN / REV_BN, 2)]
        dj["FY"]["dmasPBPS"] = [round(dprice / DMAS_BVPS, 2), round(dprice * DMAS_SHARES_BN / DMAS_REV_BN, 2)]
        dj["FY"]["dmas"] = {
            "price": dprice,
            "date": ddate_str,
            "base": DMAS_BASE,
            "bvps": DMAS_BVPS,
            "eps": DMAS_EPS,
            "rev": DMAS_REV_BN,
            "shares": DMAS_SHARES_BN,
            "dps": DMAS_DPS
        }
        dj["FY"]["bestPBPS"] = [round(bprice / BEST_BVPS, 2), round(bprice * BEST_SHARES_BN / BEST_REV_BN, 2)]
        dj["FY"]["lpckPBPS"] = [round(lprice / LPCK_BVPS, 2), round(lprice * LPCK_SHARES_BN / LPCK_REV_BN, 2)]
        dj["FY"]["best"] = {
            "price": bprice,
            "date": bdate_str,
            "base": BEST_BASE,
            "bvps": BEST_BVPS,
            "eps": BEST_EPS,
            "rev": BEST_REV_BN,
            "shares": BEST_SHARES_BN,
            "dps": BEST_DPS
        }
        dj["FY"]["lpck"] = {
            "price": lprice,
            "date": ldate_str,
            "base": LPCK_BASE,
            "bvps": LPCK_BVPS,
            "eps": LPCK_EPS,
            "rev": LPCK_REV_BN,
            "shares": LPCK_SHARES_BN,
            "dps": LPCK_DPS
        }
    else:
        dj["refPrice"] = price

    # Update valuation KPIs in KP.val[LANG] (this is what the page renders)
    if "KP" in dj and "val" in dj["KP"]:
        kpv = dj["KP"]["val"]
        chg = price - prev_price
        chg_pct = (chg / prev_price * 100) if prev_price else 0
        mcap = price * SHARES_ISSUED_BN / 1000
        pb = price / BVPS
        pe = price / EPS
        dy = DPS / price * 100
        labels = {
            "en": {"price": "Price", "mc": "at", "pb": "parent BVPS", "pe": "on FY25 EPS", "dy": "DPS"},
            "id": {"price": "Harga", "mc": "di", "pb": "BVPS induk", "pe": "EPS FY25", "dy": "DPS"},
            "zh": {"price": "股价", "mc": "@", "pb": "母公司 BVPS", "pe": "FY25 EPS", "dy": "每股"},
        }
        for lang in ["en", "id", "zh"]:
            if lang not in kpv or len(kpv[lang]) < 6:
                continue
            cards = kpv[lang]
            L = labels[lang]
            # [0] Market cap
            cards[0]["v"] = round(mcap, 1)
            cards[0]["d"] = f"{mcap:.2f}T {L['mc']} {price}"
            # [1] Price
            cards[1]["v"] = price
            cards[1]["l"] = f"{L['price']} ({date_str})"
            cards[1]["d"] = f"{chg:+.0f} ({chg_pct:+.1f}%)"
            cards[1]["c"] = "up" if chg >= 0 else "dn"
            # [3] P/B
            cards[3]["v"] = f"{pb:.2f}x".replace(".", ",") if lang == "id" else f"{pb:.2f}x"
            cards[3]["u"] = ""
            cards[3]["d"] = f"{pb:.2f}x {L['pb']} {BVPS}"
            # [4] P/E
            cards[4]["v"] = round(pe, 1)
            cards[4]["d"] = f"{pe:.1f}x {L['pe']} {EPS}"
            # [5] Dividend yield
            cards[5]["v"] = round(dy, 1)
            cards[5]["d"] = f"{L['dy']} {DPS} / {price}"
            # [2] 52-week range card (auto-computed from the 1y Yahoo series)
            cards[2]["v"] = lo52
            cards[2]["u"] = f"— {hi52} 盾" if lang == "zh" else f"— {hi52} IDR"
            if lang == "zh":
                cards[2]["d"] = f"盘中（Yahoo）；低点 {lo52}（{lo_date}）"
            elif lang == "id":
                cards[2]["d"] = f"intraday (Yahoo); terendah {lo52} pada {lo_date}"
            else:
                cards[2]["d"] = f"intraday (Yahoo); low {lo52} on {lo_date}"

    # Keep KEYP rows in sync (all languages): range / 52w-change / YTD + price-derived rows
    chg52 = (price / first_close - 1) * 100 if first_close else 0.0
    ytd = (price - YTD_BASE) / YTD_BASE * 100
    range_labels = {"en": "52-week range", "id": "Kisaran 52 minggu", "zh": "52 周区间"}
    chg_labels = {"en": "52-week change / YTD 2026", "id": "Perubahan 52-minggu / YTD 2026", "zh": "52周涨跌 / 2026 年内"}
    if "KEYP" in dj:
        derived = {
            "en": {
                0:  ["Delayed price", f"{price}.0 IDR ({chg_pct:+.1f}%); prev close {prev_price}.0", f"IDX close {date_str}; Yahoo Finance"],
                1:  ["Market capitalization", f"{mcap_tn:.2f} tn IDR @ {price}", "Recalculated at latest close; 20.82 bn issued shares"],
                7:  ["P/E (FY25 audited)", f"{pe:.1f}x", f"{price} / {EPS:.2f} on FY25; TTM ≈{price/EPS_TTM:.1f}x on EPS {EPS_TTM:.2f}"],
                8:  ["Price / book", f"{pb_p:.2f}x", f"Parent BVPS {BVPS} (9M26); {pb_t:.2f}x total equity {BVPS_TOTAL}"],
                9:  ["Price / sales", f"{ps:.2f}x", f"{price} × {SHARES_ISSUED_BN} / FY25 revenue {REV_BN:,.1f}".replace(",", ",")],
                10: ["EV / EV-EBITDA (FY25)", f"≈ {ev_b/1000:.2f} tn / ~{ev_ebitda:.1f}x", f"EV = mcap {mcap_tn:.2f}tn + net debt 1.71tn (9M26); FY25 EBITDA {EBITDA_BN:,.1f}".replace(",", ",")],
                11: ["Dividend", f"{DPS} IDR; yield {dy_pct:.1f}%; payout {payout:.1f}%", "Yahoo; ex-div 17 Jun 2026; payout = 2.03 / 20.55"],
                16: ["Avg daily volume", f"{avgvol20:.1f}M (20d)", "Yahoo, 20-day average"],
            },
            "id": {
                0:  ["Harga tertunda", f"{price},0 IDR ({chg_pct:+.1f}%); penutupan sebelumnya {prev_price},0", f"IDX tutup {date_str}; Yahoo Finance"],
                1:  ["Kapitalisasi pasar", f"{mcap_tn:.2f} tn Rp @ {price}", "Dihitung ulang pada penutupan terbaru; 20,82 miliar saham diterbitkan"],
                7:  ["P/E (FY25 audit)", f"{pe:.1f}x".replace(".", ","), f"{price} / 20,55 (FY25); TTM ≈{(price/EPS_TTM):.1f}x pada EPS 9,96".replace(".", ",")],
                8:  ["Harga / buku", f"{pb_p:.2f}x".replace(".", ","), f"BVPS induk {BVPS:.1f} (9M26); {pb_t:.2f}x ekuitas total {BVPS_TOTAL}".replace(".", ",")],
                9:  ["Harga / penjualan", f"{ps:.2f}x".replace(".", ","), f"{price} × {SHARES_ISSUED_BN} / pendapatan FY25 5.149,4"],
                10: ["EV / EV-EBITDA (FY25)", f"≈ {ev_b/1000:.2f} triliun / ~{ev_ebitda:.1f}x".replace(".", ","), f"EV = kapitalisasi {mcap_tn:.2f}tn + utang bersih 1,71tn (9M26); EBITDA FY25 1.735,5"],
                11: ["Dividen", f"2,03 IDR; imbal hasil {dy_pct:.1f}%; payout {payout:.1f}%".replace(".", ","), "Yahoo; ex-div 17 Jun 2026; payout = 2,03 / 20,55"],
                16: ["Volume harian rata-rata", f"{avgvol20:.1f} juta (20h)".replace(".", ","), "Yahoo, rata-rata 20 hari"],
            },
            "zh": {
                0:  ["延迟价", f"{price}.0 盾（{chg_pct:+.1f}%）；昨收 {prev_price}.0", f"IDX {date_str} 收盘；Yahoo Finance"],
                1:  ["市值", f"{mcap_tn:.2f} 万亿盾 @{price}", "按最新收盘重算；已发行股本 20.82B"],
                7:  ["市盈率（FY25 审计）", f"{pe:.1f}x", f"{price} / 20.55（FY25）；TTM 市盈率约 {price/EPS_TTM:.1f}x（EPS 9.96）"],
                8:  ["市净率", f"{pb_p:.2f}x", f"母公司 BVPS {BVPS}（9M26）；总权益 {BVPS_TOTAL} 对应 {pb_t:.2f}x"],
                9:  ["市销率", f"{ps:.2f}x", f"{price} × {SHARES_ISSUED_BN} / FY25 营收 5,149.4"],
                10: ["EV / EV-EBITDA（FY25）", f"≈ {ev_b/1000:.2f} 万亿 / ~{ev_ebitda:.1f}x", f"EV = 市值 {mcap_tn:.2f} 万亿 + 净负债 1.71 万亿（9M26）；FY25 EBITDA 1,735.5"],
                11: ["股息", f"每股 {DPS} 盾；股息率 {dy_pct:.1f}%；派息率 {payout:.1f}%", "Yahoo；除息日 2026-06-17；派息率 = 2.03 / 20.55"],
                16: ["日均成交量", f"{avgvol20/100:.3f} 亿股（20 日）", "Yahoo，20 日平均"],
            },
        }
        for lang in ["en", "id", "zh"]:
            kp = dj["KEYP"].get(lang)
            if not kp or "rows" not in kp:
                continue
            dec = "," if lang == "id" else "."
            unit = "盾" if lang == "zh" else "IDR"
            for row in kp["rows"]:
                if row[0] == range_labels[lang]:
                    row[1] = f"{lo52}–{hi52} {unit}"
                elif row[0] == chg_labels[lang]:
                    row[1] = f"{chg52:+.1f}% / {ytd:+.1f}%".replace(".", dec)
                    row[2] = f"Yahoo；YTD = 210 → {price}" if lang == "zh" else f"Yahoo; YTD = 210 → {price}"
            for idx, row in derived[lang].items():
                if idx < len(kp["rows"]):
                    kp["rows"][idx] = row

    # Update last monthly close in VAL (monthly window itself is rolled manually)
    if "VAL" in dj:
        if "close" in dj["VAL"] and len(dj["VAL"]["close"]) > 0:
            dj["VAL"]["close"][-1] = price

    # Keep the rendered stats/peers tables (VTXT, all languages) in sync
    if "VTXT" in dj:
        stats_labels = {"en": "Price / date", "id": "Harga / tanggal", "zh": "股价 / 日期"}
        tech_row_keys = {  # match by row label prefix; update the time-sensitive rows
            "en": {"rsi": "Beta (5Y) / RSI", "dma": "50-DMA / 200-DMA", "vol": "Avg daily volume (20d)", "turn": "Daily turnover"},
            "id": {"rsi": "Beta (5Y) / RSI", "dma": "50-DMA / 200-DMA", "vol": "Volume harian rata-rata (20d)", "turn": "Nilai transaksi"},
            "zh": {"rsi": "Beta（5Y）/ RSI", "dma": "50 日均线 / 200 日均线", "vol": "20 日均成交量", "turn": "单日成交额"},
        }
        for lang in ["en", "id", "zh"]:
            v = dj["VTXT"].get(lang)
            if not v:
                continue
            if "stats" in v:
                for row in v["stats"]:
                    if row[0] == stats_labels[lang]:
                        dec = "," if lang == "id" else "."
                        unit = "盾" if lang == "zh" else "IDR"
                        row[1] = f"{price}{dec}0 {unit} · {date_str} (Yahoo Finance)"
                        break
                # technical rows
                keys = tech_row_keys.get(lang, {})
                dec = "," if lang == "id" else "."
                for row in v["stats"]:
                    if keys.get("rsi") and row[0] == keys["rsi"]:
                        row[1] = f"0.25 / {rsi:.1f}".replace(".", dec)
                    elif keys.get("dma") and row[0] == keys["dma"]:
                        row[1] = f"{dma50:.1f} / {dma200:.1f}".replace(".", dec)
                    elif keys.get("vol") and row[0] == keys["vol"]:
                        if lang == "zh":
                            row[1] = f"{avgvol20/100:.3f} 亿股"
                        elif lang == "id":
                            row[1] = f"{avgvol20:.1f}".replace(".", ",") + " juta saham"
                        else:
                            row[1] = f"{avgvol20:.1f}M shares"
                    elif keys.get("turn") and row[0].startswith(keys["turn"]):
                        td = tech_date[5:].replace("-", "/") if lang in ("en", "id") else tech_date[5:].replace("-", "-")
                        if lang == "zh":
                            row[0] = "单日成交额（" + tech_date[5:] + "）"
                            row[1] = f"约 {turn_bn:.1f}B 盾 · {last_vol_m/100:.2f} 亿股（{tech_date}，Yahoo）"
                        elif lang == "id":
                            row[0] = "Nilai transaksi (" + td + ")"
                            row[1] = f"≈ {turn_bn:.1f}".replace(".", ",") + f"B IDR · {last_vol_m:.1f}".replace(".", ",") + f" juta saham ({tech_date}, Yahoo)"
                        else:
                            row[0] = "Daily turnover (" + td + ")"
                            row[1] = f"≈ {turn_bn:.1f}B IDR · {last_vol_m:.1f}M shares ({tech_date}, Yahoo)"
            if "peers" in v and len(v["peers"]) >= 6:
                def _f(x, d, dec):
                    s = f"{x:.{d}f}".replace(".", dec)
                    return s
                peers = v["peers"]
                dec = "," if lang == "id" else "."
                # KIJA column (col 1)
                # P/B (parent BVPS, consistent with chart)
                peers[0][1] = _f(price / BVPS, 2, dec)
                # P/E (FY25 EPS)
                peers[1][1] = _f(price / EPS, 1, dec)
                # P/S (FY25 revenue)
                peers[2][1] = _f(price * SHARES_ISSUED_BN / REV_BN, 2, dec)
                # Dividend yield
                dy = _f(DPS / price * 100, 1, dec)
                peers[3][1] = ("约 " if lang == "zh" else "~") + dy + "%"
                # YTD 2026 (base 210.0, 2025-12-30 close)
                ytd = round((price - YTD_BASE) / YTD_BASE * 100)
                peers[5][1] = f"{ytd}% ({YTD_BASE} → {price})" if lang != "zh" else f"{ytd}%（{YTD_BASE} → {price}）"
                # DMAS column (col 2), live price-derived
                # P/B (parent BVPS)
                peers[0][2] = _f(dprice / DMAS_BVPS, 2, dec)
                # P/E (FY25 audited EPS)
                peers[1][2] = _f(dprice / DMAS_EPS, 1, dec)
                # P/S (FY25 audited revenue)
                peers[2][2] = _f(dprice * DMAS_SHARES_BN / DMAS_REV_BN, 2, dec)
                # Dividend yield (FY25 DPS 16.5)
                ddy = _f(DMAS_DPS / dprice * 100, 1, dec)
                peers[3][2] = ("约 " if lang == "zh" else "~") + ddy + "%"
                # YTD 2026 (base = end-2025 close)
                dytd = round((dprice - DMAS_BASE) / DMAS_BASE * 100)
                dytd_s = f"{dytd}% ({DMAS_BASE} → {dprice})" if lang != "zh" else f"{dytd}%（{DMAS_BASE} → {dprice}）"
                peers[5][2] = dytd_s
                # BEST column (col 3), live price-derived
                peers[0][3] = _f(bprice / BEST_BVPS, 2, dec)
                peers[1][3] = _f(bprice / BEST_EPS, 1, dec)
                peers[2][3] = _f(bprice * BEST_SHARES_BN / BEST_REV_BN, 2, dec)
                peers[3][3] = "0%"
                bytd = round((bprice - BEST_BASE) / BEST_BASE * 100)
                bytd_s = f"{bytd}% ({BEST_BASE} → {bprice})" if lang != "zh" else f"{bytd}%（{BEST_BASE} → {bprice}）"
                peers[5][3] = bytd_s
                # LPCK column (col 4), live price-derived
                peers[0][4] = _f(lprice / LPCK_BVPS, 2, dec)
                peers[1][4] = _f(lprice / LPCK_EPS, 1, dec)
                peers[2][4] = _f(lprice * LPCK_SHARES_BN / LPCK_REV_BN, 2, dec)
                peers[3][4] = "0%"
                lytd = round((lprice - LPCK_BASE) / LPCK_BASE * 100)
                lytd_s = f"{lytd}% ({LPCK_BASE} → {lprice})" if lang != "zh" else f"{lytd}%（{LPCK_BASE} → {lprice}）"
                peers[5][4] = lytd_s
            # Sucor target-price upside note vs live price
            if "analysts" in v and len(v["analysts"]) > 0 and len(v["analysts"][0]) >= 5:
                if lang == "zh":
                    v["analysts"][0][4] = f"SOTP；较 {price} 有 +{upside}% 空间"
                else:
                    v["analysts"][0][4] = f"SOTP; +{upside}% vs {price}"

    # Refresh GLOS worked-example multiples at the live price
    if "GLOS" in dj and "terms" in dj["GLOS"]:
        terms = dj["GLOS"]["terms"]

        def _sub(idx, pat, repl):
            if idx < len(terms):
                terms[idx]["x"] = re.sub(pat, repl, terms[idx]["x"])

        _sub(1, r"~[\d.]+x on FY25", f"~{ev_ebitda:.1f}x on FY25")
        _sub(6, r"[\d.]+x at \d+ IDR", f"{pe:.1f}x at {price} IDR")
        _sub(7, r"[\d.]+x at \d+ IDR", f"{pb_p:.2f}x at {price} IDR")
        _sub(56, r"[\d.]+% at \d+ IDR", f"{dy_pct:.1f}% at {price} IDR")
        _sub(57, r"[\d.]+% at \d+ IDR", f"{dy_pct:.1f}% at {price} IDR")
        _sub(97, r"[\d,]+% pada \d+ IDR", f"{dy_pct:.1f}".replace(".", ",") + f"% pada {price} IDR")
        _sub(115, r"[\d.]+%@\d+ 盾", f"{dy_pct:.1f}%@{price} 盾")

    with open(DATA_FILE, "w", encoding="utf-8-sig") as f:
        json.dump(dj, f, ensure_ascii=False, indent=1)

    print(f"Updated price: {price} (prev: {prev_price}, date: {date_str}); DMAS {dprice}, BEST {bprice}, LPCK {lprice}")

if __name__ == "__main__":
    main()
