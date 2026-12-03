# -*- coding: utf-8 -*-
"""把周线统计映射到这一轮：4258.9 → 3455.04 的 B 反价位表 + 大级别状态持续。"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import pandas as pd

from backtest_structure_sh import six_state
from b_rebound_biglevel import resample
from b_rebound_study import load_index

H, L = 4258.9, 3455.04
D = 1 - L / H
print(f"A 浪 {H:.2f} → {L:.2f}，跌 {D:.2%}，价差 {H - L:.2f}")

ep = pd.read_csv(r"D:\VSproject\THS_API\results\b_rebound\weekly_episodes.csv")
b = ep[(ep["跌幅"] >= 0.15) & (ep["跌幅"] < 0.25)]
print(f"\n周线同档（15-25% 跌幅，n={len(b)}）的 r 分位:")
for p in (0.25, 0.5, 0.75):
    r = b["回撤比例"].quantile(p)
    print(f"  p{int(p*100):02d}  r={r:.3f} → {L + r * (H - L):.0f}")

print("\n全样本周线 r 分位 → 价位:")
for p in (0.25, 0.5, 0.75, 0.9):
    r = ep["回撤比例"].quantile(p)
    print(f"  p{int(p*100):02d}  r={r:.3f} → {L + r * (H - L):.0f}")

print("\n时间比档 → 价位:")
for lo, hi, name in [(0, 0.5, "<0.5"), (0.5, 1, "0.5-1"), (1, 99, ">=1")]:
    g = ep[(ep["时间比"] >= lo) & (ep["时间比"] < hi)]
    r = g["回撤比例"].median()
    print(f"  {name:5s} n={len(g):2d}  r中位 {r:.3f} → {L + r * (H - L):.0f}")

d = load_index()
wk = resample(d, "W-FRI")
mo = resample(d, "ME")
for name, df in (("周线", wk), ("月线", mo)):
    st = six_state(df)
    dur = 1
    while dur < len(st) and st[-1 - dur] == st[-1]:
        dur += 1
    print(f"\n{name}六状态 {st[-1]}，已持续 {dur} 根；"
          f"MA20 {df['ma20'].iloc[-1]:.0f} / MA55 {df['ma55'].iloc[-1]:.0f} / MA233 {df['ma233'].iloc[-1]:.0f}")

print("\n关键价位汇总（离现价 3606.49）:")
lv = {
    "0.382 → 3762": 3762, "周MA20 3792": wk["ma20"].iloc[-1], "月MA20 3826": mo["ma20"].iloc[-1],
    "0.5 → 3857": 3857, "周线中位 3963": L + b["回撤比例"].median() * (H - L),
    "周MA55 3943": wk["ma55"].iloc[-1], "0.618 → 3952": 3952, "前反弹高 3995": 3995.2,
    "p75 → 4162": L + ep["回撤比例"].quantile(0.75) * (H - L), "前高 4258.9": H,
}
for k, v in sorted(lv.items(), key=lambda kv: kv[1]):
    print(f"  {k:16s} {v:8.0f}  {(v / 3606.49 - 1) * 100:+6.1f}%")

wvol = wk["volume"].iloc[-1] / wk["volume"].iloc[-6:-1].mean()
print(f"\n本周量能 / 前 5 周均量 = {wvol:.2f}")
