# -*- coding: utf-8 -*-
"""超短线模拟（小仓位）：开源日报「买点分」在连板池上的表现。

与中长线模块完全隔离。规则：
  · 池子：当日涨停池里「连板 ≥ 2」的票（龙头二波的目标域）
  · 信号：当日买点分 ≥ 阈值（默认 6）
  · 买入：次日 **开盘价**
  · 卖出：先触 +8% 止盈 / -5% 止损（用当日高低点判断），否则第 3 日收盘平仓
  · 成本：单边 0.2%（双边 0.4%，含佣金+印花税+滑点）
  · 仓位：单笔 10%，最多 3 笔并行（组合层面）

用法: python kaiyuan/ultra_short.py [--th=6] [--fetch]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from kaiyuan.bridge import ky, load_bars, make_x

STOP, TARGET, MAXD, COST = -0.05, 0.08, 3, 0.004
POOL = os.path.join("results", "kaiyuan", "zt_pool.csv")


def ensure_kline(code):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if os.path.exists(path) and os.path.getsize(path) > 15000:
        return True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from fetch_index import build
        from data_source.hithink_source import _full_thscode
        df = build(_full_thscode(code), "1d", first_year=2022)
        if df is None or df.empty:
            return False
        df.to_csv(path, index=False, encoding="utf-8")
        return True
    except Exception:
        return False


def score_on(code, day, hs):
    bars = load_bars(code)
    past = [b for b in bars if b["date"] <= day]
    if len(past) < 60:
        return None
    ky.prepare(day, {code: past})
    x = make_x(code, past, len(past) - 1)
    if hs:
        x["turnover"] = float(hs)
    try:
        return float(ky.buy_score(x, day))
    except Exception:
        return None


def simulate(bars, day_idx, entry_idx):
    """从 entry_idx 开盘买入，最多持 MAXD 天。返回 (收益, 持有天数, 出场原因)。"""
    e = bars[entry_idx]
    entry = e["open"]
    if not entry:
        return None
    for k in range(MAXD):
        i = entry_idx + k
        if i >= len(bars):
            break
        b = bars[i]
        if b["low"] <= entry * (1 + STOP):
            return (STOP - COST, k + 1, "止损")
        if b["high"] >= entry * (1 + TARGET):
            return (TARGET - COST, k + 1, "止盈")
    i = min(entry_idx + MAXD - 1, len(bars) - 1)
    return (bars[i]["close"] / entry - 1 - COST, MAXD, "到期")


def main():
    th = 6.0
    do_fetch = "--fetch" in sys.argv
    for a in sys.argv[1:]:
        if a.startswith("--th="):
            th = float(a.split("=", 1)[1])

    pool = pd.read_csv(POOL, dtype={"code": str})
    pool = pool[pool["lbc"] >= 2].copy()
    print(f"连板≥2 的股票-日：{len(pool)}，唯一代码 {pool['code'].nunique()}")

    trades = []
    for r in pool.itertuples():
        code = str(r.code).zfill(6)
        if do_fetch and not ensure_kline(code):
            continue
        path = os.path.join("cache", "stocks", f"{code}_1d.csv")
        if not os.path.exists(path):
            continue
        s = score_on(code, r.date, r.hs)
        if s is None:
            continue
        bars = load_bars(code)
        idx = next((k for k in range(len(bars)) if bars[k]["date"] > r.date), None)
        if idx is None or idx + 1 >= len(bars):
            continue
        sim = simulate(bars, None, idx)
        if sim is None:
            continue
        ret, hold, why = sim
        trades.append({"date": r.date, "code": code, "name": r.name, "lbc": int(r.lbc),
                       "hs": r.hs, "score": s, "buy_open": bars[idx]["open"],
                       "ret": ret, "hold": hold, "why": why})
    t = pd.DataFrame(trades)
    out = os.path.join("results", "kaiyuan")
    os.makedirs(out, exist_ok=True)
    t.to_csv(os.path.join(out, "ultra_trades.csv"), index=False, encoding="utf-8-sig")

    print(f"\n可交易样本（有分且有次日K）：{len(t)}")
    for label, sub in [("全部连板≥2", t), (f"分数≥{th:g}", t[t["score"] >= th]),
                       (f"分数<{th:g}", t[t["score"] < th])]:
        if len(sub) == 0:
            print(f"{label}: 无")
            continue
        w = sub[sub["ret"] > 0]
        l = sub[sub["ret"] <= 0]
        print(f"{label:<12} n={len(sub):<4} 胜率={(sub['ret']>0).mean():.1%} "
              f"平均={sub['ret'].mean():+.2%} 中位={sub['ret'].median():+.2%} "
              f"盈亏比={abs(w['ret'].mean()/l['ret'].mean()) if len(l) and len(w) else float('nan'):.2f} "
              f"总收益(满仓等价)={sub['ret'].sum():+.1%}")
    if len(t):
        print("\n出场原因：", t["why"].value_counts().to_dict())
        print("分数分布：", t["score"].describe()[["mean", "50%", "max"]].round(2).to_dict())
        hi = t[t["score"] >= th]
        if len(hi):
            print("\n分数达标交易明细：")
            print(hi.sort_values("ret", ascending=False)[["date", "name", "lbc", "score", "ret", "hold", "why"]].head(20).to_string(index=False))


if __name__ == "__main__":
    main()
