# -*- coding: utf-8 -*-
"""当前这轮（2026-11）上证下跌 → 反弹：已经吃掉几成，上限在哪几个价位。

用法: python scripts/b_rebound_current.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import pivots

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from b_rebound_study import load_index


def main():
    df = load_index()
    pv = pivots(df, 5)
    n = len(df)
    hi, lo, cl, vol = (df["high"].values, df["low"].values,
                       df["close"].values, df["volume"].values)
    # 最后一个已确认的 H 拐点，且其后确实创了新低
    cand = [p for p in pv if p[1] == "H" and lo[p[0]:].min() < p[2] * 1.0]
    i0, _, p0, _ = cand[-1]
    j = int(np.argmin(lo[i0:]) + i0)
    L = float(lo[j])
    D = 1 - L / p0
    Td = j - i0
    k = int(np.argmax(hi[j:]) + j)
    H1 = float(hi[k])
    r = (H1 - L) / (p0 - L)
    Tr = k - j

    levels = {
        "A浪0.382": L + 0.382 * (p0 - L),
        "A浪0.5": L + 0.5 * (p0 - L),
        "A浪0.618": L + 0.618 * (p0 - L),
        "MA55": float(df["ma55"].iloc[-1]),
        "MA233": float(df["ma233"].iloc[-1]),
        "跌前60日箱底": float(lo[max(0, i0 - 60):i0].min()),
        "A浪起点H0": p0,
    }

    print(f"数据末根 {df['date'].iloc[-1].date()}  收 {cl[-1]:.2f}")
    print(f"A 浪：{df['date'].iloc[i0].date()} 高点 {p0:.2f} → "
          f"{df['date'].iloc[j].date()} 低点 {L:.2f}，跌 {D * 100:.2f}%，{Td} 根，"
          f"V={-D / Td * 100:+.2f}%/根")
    print(f"反弹：{df['date'].iloc[j].date()} 低点 → {df['date'].iloc[k].date()} "
          f"高点 {H1:.2f}，涨 {H1 / L - 1:.2%}，{Tr} 根，时间比 {Tr / Td:.2f}")
    print(f"已吃回 A 浪 {r:.1%}；收盘 {cl[-1]:.2f} 对应 {(cl[-1] - L) / (p0 - L):.1%}")
    vd = vol[i0:j].mean()
    vr = vol[j:k + 1].mean()
    print(f"量能：下跌期均量 {vd / 1e8:.1f} 亿股，反弹期 {vr / 1e8:.1f} 亿股，比 {vr / vd:.2f}")
    print("\n候选上限（离现价 %）：")
    for name, v in sorted(levels.items(), key=lambda kv: kv[1]):
        print(f"  {name:8s} {v:8.2f}   {(v / cl[-1] - 1) * 100:+6.2f}%")


if __name__ == "__main__":
    main()
