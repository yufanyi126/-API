# -*- coding: utf-8 -*-
"""低位筛选器：把「看着低」和「低得有道理」分开。

三条标准（阈值来自 50 只沪深300 的实测，见 results/csi300/低位标准.md）：
  ① 位置：3 年百分位 ≤ 20%（且历史 ≥ 500 根，否则"历史不足"不作数）
  ② 深度：距 MA233 > -20%（<-20% 为深跌无底，MAE 显著变差）
  ③ 状态：近 20 日未创新低；量能比（近20日/前20日）< 1.3（缩量止跌更优）；
          60 日相对上证在 -5%~+10% 之间（刚转强、未过热）

用法:
  python scripts/low_screen.py 600930:华电新能 002241:歌尔股份 ...
  python scripts/low_screen.py --from-csv=results/csi300/sample_50.csv
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import load, six_state

DEFAULT = [("512880", "证券ETF"), ("159869", "游戏ETF"), ("515230", "软件ETF"),
           ("300033", "同花顺"), ("002241", "歌尔股份"), ("01810", "小米集团"),
           ("600930", "华电新能")]

MIN_BARS = 500          # 3 年百分位至少需要 2 年数据
PCT_LOW = 0.20
D233_OK = -0.20
JUMP = 0.21             # 单日涨跌超过 21% 视为"送转/拆分未复权"


def load_repaired(path):
    """加载并修复"送转/拆分未复权"造成的跳空。

    同花顺 adjust=forward 不会处理送转，例如比亚迪 2025-07-28 从 337 直接跳到 112。
    做法：检测 |单日涨跌|>21% 的断点，把断点之前的 OHLC 乘以 (后/前) 使其连续，
    成交量反向缩放，保持量价一致。A 股主板限 10%、双创 20%，超过 21% 只可能是
    送转或数据错误，因此这个修复是安全的（真实暴跌不会超过 21%）。
    """
    d = load(path)
    d["date"] = pd.to_datetime(d["date"]).dt.normalize()   # 统一到日期（同花顺是16:00、新浪是00:00）
    c = d["close"].values.astype(float).copy()
    n = len(c)
    factor = np.ones(n)
    for j in np.where(np.abs(c[1:] / c[:-1] - 1) > JUMP)[0] + 1:
        if c[j - 1] <= 0:
            continue
        factor[:j] *= c[j] / c[j - 1]
    for col in ("open", "high", "low", "close"):
        if col in d.columns:
            d[col] = d[col].values * factor
    if "volume" in d.columns:
        d["volume"] = d["volume"].values / np.where(factor > 0, factor, 1)
    # 关键：load() 里的均线/MACD 是用"未修复"的价格算的，必须重算
    cc = d["close"]
    for n in (5, 10, 20, 55, 233):
        d[f"ma{n}"] = cc.rolling(n).mean()
    ema_f = cc.ewm(span=12, adjust=False).mean()
    ema_s = cc.ewm(span=26, adjust=False).mean()
    dif = ema_f - ema_s
    dea = dif.ewm(span=9, adjust=False).mean()
    d["dif"], d["dea"], d["hist"] = dif, dea, (dif - dea) * 2
    return d


def analyze(code, name, idx_df):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if not os.path.exists(path):
        return {"代码": code, "名称": name, "判定": "无数据"}
    d = load_repaired(path)
    d = d.merge(idx_df, on="date", how="left").reset_index(drop=True)
    c = d["close"].values
    last = d.iloc[-1]
    n = len(d)

    lo = pd.Series(c).rolling(750, min_periods=250).min().iloc[-1]
    hi = pd.Series(c).rolling(750, min_periods=250).max().iloc[-1]
    pct = (last["close"] - lo) / (hi - lo) if hi > lo else np.nan

    d233 = last["close"] / last["ma233"] - 1 if not np.isnan(last["ma233"]) else np.nan
    d55 = last["close"] / last["ma55"] - 1 if not np.isnan(last["ma55"]) else np.nan

    low20 = bool(c[-20:].min() <= c.min())
    new_low = bool(c[-20:].min() <= np.nanmin(c[-120:]))

    v = d["volume"].values.astype(float)
    volr = v[-20:].mean() / v[-40:-20].mean() if len(v) >= 40 and v[-40:-20].mean() > 0 else np.nan
    iv = d["idx"].values
    rs60 = np.nan
    if len(d) > 61 and not np.isnan(iv[-61]):
        rs60 = (c[-1] / c[-61] - 1) - (iv[-1] / iv[-61] - 1)

    # ---- 判定 ----
    vol_ok = (not np.isnan(volr)) and volr < 1.3
    rs_ok = (not np.isnan(rs60)) and (-0.05 <= rs60 <= 0.10)
    strict = vol_ok and rs_ok

    if n < MIN_BARS:
        verdict = "❌历史不足"
    elif pct > PCT_LOW:
        verdict = "❌不算低位"
    elif d233 <= -0.35:
        verdict = "❌深跌无底"
    elif new_low:
        verdict = "⚠️还在创新低"
    elif d233 <= D233_OK:
        verdict = "⚠️低位但偏深"
    elif not strict:
        verdict = "○低位观察"
    else:
        verdict = "✅合格低位"

    tags = []
    if not np.isnan(volr):
        tags.append("缩量" if volr < 1.0 else ("温和放量" if volr < 1.3 else "放量"))
    if not np.isnan(rs60):
        tags.append(f"RS60{rs60*100:+.0f}%")

    return {"代码": code, "名称": name, "收盘": round(float(last["close"]), 3),
            "K线": n, "3年百分位": round(float(pct), 3) if not np.isnan(pct) else None,
            "距233": round(float(d233), 3) if not np.isnan(d233) else None,
            "距55": round(float(d55), 3) if not np.isnan(d55) else None,
            "20日新低": "是" if new_low else "否",
            "量能比": round(float(volr), 2) if not np.isnan(volr) else None,
            "RS60": round(float(rs60), 3) if not np.isnan(rs60) else None,
            "六状态": six_state(d)[-1], "标签": "、".join(tags), "判定": verdict}


def main():
    argv = sys.argv[1:]
    csv = next((a.split("=", 1)[1] for a in argv if a.startswith("--from-csv=")), None)
    if csv:
        s = pd.read_csv(csv, dtype={"code": str})
        targets = [(str(r.code).zfill(6), str(r.name)) for r in s.itertuples()]
    else:
        items = [a for a in argv if not a.startswith("--")]
        targets = [(a.split(":", 1)[0], a.split(":", 1)[1]) for a in items] or DEFAULT

    idx = load("cache/index/000001_SH_1d.csv")[["date", "close"]].rename(columns={"close": "idx"})
    rows = [analyze(c, n, idx) for c, n in targets]
    d = pd.DataFrame(rows)
    order = {"✅合格低位": 0, "⚠️低位但偏深": 1, "⚠️还在创新低": 2, "❌深跌无底": 3, "❌不算低位": 4, "❌历史不足": 5}
    d["_o"] = d["判定"].map(order)
    d = d.sort_values(["_o", "3年百分位"]).drop(columns="_o")

    out_dir = os.path.join("results", "low_screen")
    os.makedirs(out_dir, exist_ok=True)
    d.to_csv(os.path.join(out_dir, "screen.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))

    if not csv:
        print("\n口径：①3年百分位≤20% ②距233>-20% ③近20日未创新低 且 量能<1.3x、RS60在-5%~+10%")


if __name__ == "__main__":
    main()
