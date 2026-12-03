# -*- coding: utf-8 -*-
"""核事实：4258 高点在哪、A 浪怎么走、当前大级别（周/月）结构。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

from b_rebound_study import load_index


def resample(d, rule):
    w = d.copy()
    w["date"] = pd.to_datetime(w["date"])
    w = (w.set_index("date").resample(rule)
          .agg({"open": "first", "high": "max", "low": "min", "close": "last",
                "volume": "sum", "turnover": "sum"}).dropna().reset_index())
    c = w["close"]
    for n in (5, 10, 20, 55, 233):
        w[f"ma{n}"] = c.rolling(n).mean()
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    w["dif"], w["dea"], w["hist"] = dif, dea, (dif - dea) * 2
    return w


def main():
    d = load_index()
    print(f"日线 {d['date'].iloc[0].date()} ~ {d['date'].iloc[-1].date()}  {len(d)} 根")
    i = d["high"].idxmax()
    print(f"全历史最高 {d['high'].max():.2f} @ {d['date'].iloc[i].date()}")
    for y in (2024, 2025, 2026):
        g = d[d["date"].dt.year == y]
        j = g["high"].idxmax()
        print(f"  {y} 年最高 {g['high'].max():.2f} @ {d['date'].iloc[j].date()}")

    # 4258 附近
    near = d[(d["high"] > 4200) & (d["high"] < 4300)]
    if len(near):
        print(f"\n4200-4300 区间的 K 线 {len(near)} 根，最高 {near['high'].max():.2f} "
              f"@ {d['date'].iloc[near['high'].idxmax()].date()}，最早 {near['date'].min().date()}")

    hi_i = int(d["high"].idxmax())
    lo_i = int(d["low"].iloc[hi_i:].idxmin())
    H, L = float(d["high"].iloc[hi_i]), float(d["low"].iloc[lo_i])
    print(f"\n最高点起算：H {H:.2f} @ {d['date'].iloc[hi_i].date()} → "
          f"L {L:.2f} @ {d['date'].iloc[lo_i].date()}，跌 {1 - L / H:.2%}，{lo_i - hi_i} 根")
    for f in (0.382, 0.5, 0.618):
        print(f"  0.{int(f * 1000)} 位 {L + f * (H - L):.2f}")
    print(f"  现价 {d['close'].iloc[-1]:.2f}，已吃回 {(d['close'].iloc[-1] - L) / (H - L):.1%}")

    # 高点之后的结构：分段看下跌
    seg = d.iloc[hi_i:]
    print("\n高点以来每 20 根的最低价（看下跌节奏）:")
    for k in range(0, len(seg), 20):
        s = seg.iloc[k:k + 20]
        print(f"  {s['date'].iloc[0].date()} ~ {s['date'].iloc[-1].date()}  "
              f"低 {s['low'].min():.0f}  高 {s['high'].max():.0f}  收 {s['close'].iloc[-1]:.0f}")

    wk = resample(d, "W-FRI")
    mo = resample(d, "ME")
    from backtest_structure_sh import six_state
    stw, stm = six_state(wk), six_state(mo)
    print(f"\n周线：{len(wk)} 根，末根 {wk['date'].iloc[-1].date()} 收 {wk['close'].iloc[-1]:.2f}")
    print(f"  六状态 {stw[-1]}，MA20 {wk['ma20'].iloc[-1]:.1f}，MA55 {wk['ma55'].iloc[-1]:.1f}，"
          f"MA233 {wk['ma233'].iloc[-1]:.1f}")
    print(f"  距周MA55 {wk['close'].iloc[-1] / wk['ma55'].iloc[-1] - 1:+.1%}，"
          f"距周MA233 {wk['close'].iloc[-1] / wk['ma233'].iloc[-1] - 1:+.1%}")
    print(f"  周线最近 60 周箱底 {wk['low'].iloc[-60:].min():.1f} 箱顶 {wk['high'].iloc[-60:].max():.1f}")
    print(f"月线：{len(mo)} 根，六状态 {stm[-1]}，MA20 {mo['ma20'].iloc[-1]:.1f}，"
          f"MA55 {mo['ma55'].iloc[-1]:.1f}")
    print("\n最近 10 周:")
    print(wk[["date", "open", "high", "low", "close", "ma20", "ma55"]].tail(10).to_string(index=False))


if __name__ == "__main__":
    main()
