# -*- coding: utf-8 -*-
"""大级别（周线）口径：上证 A 杀 → B 反的上限，以及 4258 以来这轮的结构分段。

与 b_rebound_study.py 同一套方法，只把级别从日线换成周线（分形 w=3，跌幅门槛 10%），
因为「大级别结构」在周线上才画得出来（一笔 ≥5 周）。

用法: python scripts/b_rebound_weekly.py
输出: results/b_rebound/weekly_episodes.csv
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

from backtest_structure_sh import pivots, six_state
from b_rebound_biglevel import resample
from b_rebound_study import load_index

W = 3          # 周线分形半宽（大级别用 3，日线用 5）
MIN_DROP = 0.10
MIN_RISE = 0.03


def weekly_episodes(wk: pd.DataFrame) -> pd.DataFrame:
    pv = pivots(wk, W)
    hi, lo, cl, vol = (wk["high"].values, wk["low"].values,
                       wk["close"].values, wk["volume"].values)
    rows = []
    for a in range(len(pv) - 2):
        (i0, k0, p0, _), (i1, k1, p1, _), (i2, k2, p2, _) = pv[a:a + 3]
        if not (k0 == "H" and k1 == "L" and k2 == "H"):
            continue
        D, Td = 1 - p1 / p0, i1 - i0
        R, Tr = p2 / p1 - 1, i2 - i1
        if D < MIN_DROP or Td < 5 or R < MIN_RISE or Tr < 2:
            continue
        r = (p2 - p1) / (p0 - p1)
        vd, vr = vol[i0:i1].mean(), vol[i1:i2].mean()
        after = cl[i2:i2 + 60]
        rows.append(dict(
            低点=str(wk["date"].iloc[i1].date()), 高点=str(wk["date"].iloc[i2].date()),
            跌幅=round(D, 4), 下跌周数=Td, 反弹幅度=round(R, 4), 反弹周数=Tr,
            时间比=round(Tr / Td, 2), 回撤比例=round(r, 3),
            量能比=round(vr / vd, 2) if vd else np.nan,
            站上周MA20=bool(p2 > wk["ma20"].iloc[i2]),
            站上周MA55=bool(p2 > wk["ma55"].iloc[i2]),
            后续破L0=bool(len(after) and after.min() < p1),
        ))
    return pd.DataFrame(rows)


def leg_structure(wk: pd.DataFrame, start: str):
    """4258 以来周线分形逐段：每段方向、周数、幅度、V。"""
    pv = pivots(wk, W)
    pv = [p for p in pv if wk["date"].iloc[p[0]] >= pd.Timestamp(start)]
    out = []
    for a, b in zip(pv, pv[1:]):
        i0, _, p0, _ = a
        i1, k1, p1, _ = b
        n = i1 - i0
        s = p1 / p0 - 1
        out.append((str(wk["date"].iloc[i0].date()), "→", str(wk["date"].iloc[i1].date()),
                    round(p0, 1), round(p1, 1), n, f"{s:+.1%}", f"{s / n:+.2%}/周"))
    return out


def main():
    d = load_index()
    wk = resample(d, "W-FRI")
    ep = weekly_episodes(wk)
    os.makedirs("results/b_rebound", exist_ok=True)
    ep.to_csv("results/b_rebound/weekly_episodes.csv", index=False, encoding="utf-8-sig")

    print(f"周线样本 {len(wk)} 根，A 杀→B 反事件 {len(ep)} 段（跌幅≥10%，一笔≥5 周）")
    q = ep["回撤比例"].quantile([0.25, 0.5, 0.75]).round(3).to_dict()
    print("r 分位 25/50/75:", q)
    ep["跌幅档"] = pd.cut(ep["跌幅"], [0.10, 0.15, 0.25, 1], labels=["10-15%", "15-25%", ">25%"])
    for col in ("跌幅档",):
        for k, g in ep.groupby(col, observed=True):
            print(f"  {col}={k}: n={len(g)}  r中位={g['回撤比例'].median():.3f}  "
                  f"站上周MA20={g['站上周MA20'].mean():.0%}  再破低={g['后续破L0'].mean():.0%}")
    for lo, hi, name in [(0, 0.5, "时间比<0.5"), (0.5, 1, "0.5-1"), (1, 99, ">=1")]:
        g = ep[(ep["时间比"] >= lo) & (ep["时间比"] < hi)]
        if len(g):
            print(f"  {name}: n={len(g)}  r中位={g['回撤比例'].median():.3f}  "
                  f"站上周MA55={g['站上周MA55'].mean():.0%}  再破低={g['后续破L0'].mean():.0%}")
    for lo, hi, name in [(0, 1.0, "缩量"), (1.0, 9, "放量")]:
        g = ep[(ep["量能比"] >= lo) & (ep["量能比"] < hi)]
        print(f"  {name}: n={len(g)}  r中位={g['回撤比例'].median():.3f}")

    print("\n最近 8 段周线事件:")
    print(ep[["低点", "高点", "跌幅", "下跌周数", "反弹周数", "时间比", "回撤比例",
              "量能比", "站上周MA20", "后续破L0"]].tail(8).to_string(index=False))

    print("\n4258 以来的周线段:")
    for row in leg_structure(wk, "2026-04-01"):
        print("   ", row)

    st = six_state(wk)
    print(f"\n周线六状态 {st[-1]}，末根 {wk['date'].iloc[-1].date()}，"
          f"MA20 {wk['ma20'].iloc[-1]:.0f} / MA55 {wk['ma55'].iloc[-1]:.0f} / "
          f"MA233 {wk['ma233'].iloc[-1]:.0f}")


if __name__ == "__main__":
    main()
