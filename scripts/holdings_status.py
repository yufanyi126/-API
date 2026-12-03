# -*- coding: utf-8 -*-
"""持仓状态体检：刷新日线(内存合并，不写 cache) → 均线55/233 + MACD六状态 + 箱体 + 判定 → 实时快照。

用法:
  python scripts/holdings_status.py
  python scripts/holdings_status.py --no-fetch     # 只用本地缓存
  python scripts/holdings_status.py --codes=600519,300750

数据来源: A股走同花顺 REST；ETF 走新浪；港股走 akshare。
输出: results/holdings_status_<最新交易日>.csv（cache 目录当前不可写，故不落盘缓存）
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import six_state, structures

NAMES = {"512880": "证券ETF", "159869": "游戏ETF", "515230": "软件ETF",
         "300033": "同花顺", "002241": "歌尔股份", "01810": "小米集团",
         "601689": "拓普集团", "002475": "立讯精密",
         "600519": "贵州茅台", "300750": "宁德时代"}

# 持仓体检清单（holding_check.py）
HOLD = ["512880", "159869", "515230", "300033", "002241", "01810", "601689", "002475"]
# config.py HOLDINGS 里的另一组
CONFIG_HOLD = ["600519", "300750", "002241"]

CACHE = os.path.join("cache", "stocks")
ETF = {"512880", "159869", "515230"}


def _norm(df):
    df = df.copy()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    keep = [c for c in ["date", "open", "high", "low", "close", "volume", "turnover"] if c in df.columns]
    df = df[keep]
    for c in keep[1:]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df.sort_values("date").reset_index(drop=True)


def fetch_ashare(code):
    from data_source.hithink_source import _full_thscode
    from fetch_index import build
    return _norm(build(_full_thscode(code), "1d", first_year=2015))


def fetch_etf(code):
    import requests
    pre = "sh" if code.startswith("5") else "sz"
    r = requests.get("https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                     "CN_MarketData.getKLineData",
                     params={"symbol": pre + code, "scale": 240, "ma": "no", "datalen": 2000},
                     timeout=20)
    r.encoding = "utf-8"
    items = r.json()
    if not items:
        raise RuntimeError("sina 返回空")
    df = pd.DataFrame(items)
    df = df.rename(columns={"day": "date"})
    df["turnover"] = pd.to_numeric(df["close"], errors="coerce") * pd.to_numeric(df["volume"], errors="coerce")
    return _norm(df)


def fetch_hk(code):
    import akshare as ak
    df = ak.stock_hk_daily(symbol=code, adjust="")
    return _norm(df.rename(columns={"amount": "turnover"}))


def load_series(code, fetch=True):
    path = os.path.join(CACHE, f"{code}_1d.csv")
    old = _norm(pd.read_csv(path)) if os.path.exists(path) else None
    if not fetch:
        if old is None:
            raise RuntimeError("无缓存")
        return old
    new = fetch_hk(code) if code == "01810" else (fetch_etf(code) if code in ETF else fetch_ashare(code))
    if old is not None and not old.empty and not new.empty:
        new = new[new["date"] >= old["date"].min()]
        df = pd.concat([old, new], ignore_index=True)
        df = df.drop_duplicates(subset=["date"], keep="last").sort_values("date").reset_index(drop=True)
    else:
        df = new
    return df


def realtime(codes):
    out = {}
    stocks = [c for c in codes if c not in ETF and c != "01810"]
    if stocks:
        try:
            from config import Config
            from data_source.hithink_source import HithinkDataSource
            for s in HithinkDataSource(Config).get_quotes_batch(stocks):
                if s.price:
                    out[s.code] = (s.price, s.change_pct)
        except Exception as e:
            print(f"[warn] A股快照: {type(e).__name__} {str(e)[:80]}")
    etfs = [c for c in codes if c in ETF]
    if etfs:
        try:
            import requests
            syms = ",".join(("sh" if c.startswith("5") else "sz") + c for c in etfs)
            r = requests.get("https://hq.sinajs.cn/list=" + syms,
                             headers={"Referer": "https://finance.sina.com.cn"}, timeout=15)
            r.encoding = "gbk"
            for line in r.text.strip().splitlines():
                if "=" not in line:
                    continue
                sym, val = line.split("=", 1)
                code = sym.split("_")[-1][2:]
                f = val.strip().strip('";').split(",")
                if len(f) > 3 and float(f[3] or 0) > 0:
                    out[code] = (float(f[3]), float(f[2]))
        except Exception as e:
            print(f"[warn] ETF快照: {type(e).__name__} {str(e)[:80]}")
    if "01810" in codes:
        try:
            import requests
            r = requests.get("https://hq.sinajs.cn/list=hk01810",
                             headers={"Referer": "https://finance.sina.com.cn"}, timeout=15)
            r.encoding = "gbk"
            f = r.text.split('"')[1].split(",")
            out["01810"] = (float(f[6]), float(f[8]))
        except Exception as e:
            print(f"[warn] 港股快照: {type(e).__name__} {str(e)[:80]}")
    return out


def repair(d):
    """与 low_screen.load_repaired 同口径：修复送转跳空（|日涨跌|>21%）并重算均线/MACD。"""
    d = d.copy().reset_index(drop=True)
    c = d["close"].values.astype(float).copy()
    factor = np.ones(len(c))
    for j in np.where(np.abs(c[1:] / c[:-1] - 1) > 0.21)[0] + 1:
        if c[j - 1] <= 0:
            continue
        factor[:j] *= c[j] / c[j - 1]
    for col in ("open", "high", "low", "close"):
        if col in d.columns:
            d[col] = d[col].values * factor
    if "volume" in d.columns:
        d["volume"] = d["volume"].values / np.where(factor > 0, factor, 1)
    cc = d["close"]
    for n in (5, 10, 20, 55, 233):
        d[f"ma{n}"] = cc.rolling(n).mean()
    ema_f = cc.ewm(span=12, adjust=False).mean()
    ema_s = cc.ewm(span=26, adjust=False).mean()
    dif = ema_f - ema_s
    dea = dif.ewm(span=9, adjust=False).mean()
    d["dif"], d["dea"], d["hist"] = dif, dea, (dif - dea) * 2
    return d


def check(code, raw, q):
    d = repair(raw)
    last = d.iloc[-1]
    px = float(last["close"])
    live_px, live_chg = q.get(code, (np.nan, np.nan))
    ma55, ma20 = d["ma55"], d["ma20"]
    d55 = px / ma55.iloc[-1] - 1
    d233 = px / last["ma233"] - 1 if not np.isnan(last["ma233"]) else np.nan
    st = six_state(d)
    dur = 1
    while dur < len(st) and st[-1 - dur] == st[-1]:
        dur += 1
    box_lo, box_hi = float(d["low"].iloc[-60:].min()), float(d["high"].iloc[-60:].max())
    new_low20 = bool(d["close"].iloc[-20:].min() <= d["close"].iloc[-120:].min())

    c_arr, lo_arr = d["close"].values, d["low"].values
    brk = rec = None
    for i in range(len(d) - 1, max(len(d) - 120, 80), -1):
        pbl = lo_arr[i - 60:i].min()
        if c_arr[i] < pbl and (i == 0 or c_arr[i - 1] >= lo_arr[i - 61:i - 1].min()):
            brk = i
            for k in range(1, 11):
                if i + k < len(d) and c_arr[i + k] > pbl:
                    rec = k
                    break
            break
    if brk is not None and rec is None:
        verdict = "🔴真破位"
    elif brk is not None and rec and rec > 5:
        verdict = "🟠弱收回"
    elif d55 >= 0:
        verdict = "🟢未坏"
    else:
        verdict = "🟡均线压制"
    return {
        "标的": NAMES.get(code, code), "代码": code,
        "日期": str(last["date"].date()),
        "收盘": round(px, 3),
        "现价": round(live_px, 3) if live_px == live_px else None,
        "现涨%": round(live_chg, 2) if live_chg == live_chg else None,
        "5日%": round((px / float(d["close"].iloc[-6]) - 1) * 100, 2),
        "20日%": round((px / float(d["close"].iloc[-21]) - 1) * 100, 2),
        "距55%": round(d55 * 100, 2),
        "MA55": round(float(ma55.iloc[-1]), 3),
        "距233%": round(float(d233) * 100, 2) if not np.isnan(d233) else None,
        "六状态": st[-1], "持续": dur,
        "箱底": round(box_lo, 3), "箱顶": round(box_hi, 3),
        "箱内%": round((px - box_lo) / (box_hi - box_lo) * 100, 0) if box_hi > box_lo else None,
        "20日新低": "是" if new_low20 else "否",
        "判定": verdict,
    }


def main():
    fetch = "--no-fetch" not in sys.argv
    codes = HOLD
    for a in sys.argv[1:]:
        if a.startswith("--codes="):
            codes = [c.strip() for c in a.split("=", 1)[1].split(",") if c.strip()]
    rows, cache = [], {}
    for code in codes:
        try:
            d = load_series(code, fetch)
            cache[code] = d
            print(f"  {code} {NAMES.get(code,''):6s} {len(d):5d}根  末 {d['date'].max().date()}")
        except Exception as e:
            print(f"  {code} {NAMES.get(code,'')}: 失败 {type(e).__name__} {str(e)[:90]}")
        time.sleep(0.2)
    q = realtime(list(cache))
    for code in cache:
        rows.append(check(code, cache[code], q))
    d = pd.DataFrame(rows)
    out = f"results/holdings_status_{d['日期'].mode().iloc[0]}.csv"
    d.to_csv(out, index=False, encoding="utf-8-sig")

    pd.set_option("display.width", 260)
    pd.set_option("display.unicode.east_asian_width", True)
    cols = ["标的", "日期", "收盘", "现价", "现涨%", "5日%", "20日%", "距55%", "MA55",
            "距233%", "六状态", "持续", "箱底", "箱顶", "箱内%", "20日新低", "判定"]
    print()
    print(d[cols].to_string(index=False))
    print(f"\nCSV -> {out}")


if __name__ == "__main__":
    main()
