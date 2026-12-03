# -*- coding: utf-8 -*-
"""2022 年那波下跌：按同一套模型（A 杀 → B 反 → 上限）逐项对照。

两个口径都算：
  口径 A（用户口径）：2022-01-04 3651.9 起算
  口径 B（周线分形口径）：2022-03-03 3500.6 起算（周线拐点认的 A 起点）
"""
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

d = load_index()
d["date"] = pd.to_datetime(d["date"])


def leg(h_date, l_date, label):
    h = d[d["date"] == h_date].iloc[0]
    l = d[d["date"] == l_date].iloc[0]
    i0 = int(d.index[d["date"] == h_date][0])
    i1 = int(d.index[d["date"] == l_date][0])
    D = 1 - l["low"] / h["high"]
    print(f"\n[{label}] {h_date} 高 {h['high']:.2f} → {l_date} 低 {l['low']:.2f}："
          f"跌 {D:.2%}，{i1 - i0} 个交易日")
    return i0, i1, float(h["high"]), float(l["low"]), D


def rebound(i1, h_date, l_date, label):
    seg = d.iloc[i1:]
    hi = seg["high"].idxmax()
    # 只用 B 反那段：找 A 低点之后 60 个交易日内的最高
    seg2 = d.iloc[i1:i1 + 60]
    k = seg2["high"].idxmax()
    print(f"[{label}] A 低点后最高 {d['high'].iloc[k]:.2f} @ {d['date'].iloc[k].date()}，"
          f"{k - i1} 个交易日，涨 {d['high'].iloc[k] / d['low'].iloc[i1] - 1:.2%}")
    return int(k), float(d["high"].iloc[k])


def report(i0, i1, k, H, L, label):
    r = (d["high"].iloc[k] - L) / (H - L)
    Td, Tr = i1 - i0, k - i1
    vd = d["volume"].iloc[i0:i1].mean()
    vr = d["volume"].iloc[i1:k + 1].mean()
    print(f"[{label}] r = {r:.3f}   时间比 = {Tr}/{Td} = {Tr / Td:.2f}   "
          f"量能比 = {vr / vd:.2f}")
    print(f"    0.382 {L + 0.382 * (H - L):.0f} / 0.5 {L + 0.5 * (H - L):.0f} / "
          f"0.618 {L + 0.618 * (H - L):.0f} / 前高 {H:.0f}")
    # B 反见顶那天的大级别位置
    row = d.iloc[k]
    wk = resample(d[d["date"] <= row["date"]], "W-FRI")
    mo = resample(d[d["date"] <= row["date"]], "ME")
    print(f"    B 反见顶日：周MA20 {wk['ma20'].iloc[-1]:.0f} / 周MA55 {wk['ma55'].iloc[-1]:.0f} / "
          f"周MA233 {wk['ma233'].iloc[-1]:.0f} / 月MA20 {mo['ma20'].iloc[-1]:.0f}")
    print(f"    与各阻力距离：周MA55 {(row['high'] / wk['ma55'].iloc[-1] - 1) * 100:+.1f}% / "
          f"周MA20 {(row['high'] / wk['ma20'].iloc[-1] - 1) * 100:+.1f}% / "
          f"月MA20 {(row['high'] / mo['ma20'].iloc[-1] - 1) * 100:+.1f}%")
    # 之后
    after = d.iloc[k:]
    lo_i = after["low"].idxmin()
    print(f"    B 反之后最低 {d['low'].iloc[lo_i]:.2f} @ {d['date'].iloc[lo_i].date()}"
          f"（相对 A 低点 {L:.0f}：{(d['low'].iloc[lo_i] / L - 1) * 100:+.2f}%，"
          f"{'破了新低' if d['low'].iloc[lo_i] < L else '没破新低'}）")
    print(f"    B 反之后的周线六状态：", end="")
    wk2 = resample(d, "W-FRI")
    st = six_state(wk2)
    j = wk2["date"].searchsorted(row["date"])
    print(f"{st[min(j, len(st) - 1)]}")


i0, i1, H, L, D = leg("2022-01-04", "2022-04-27", "口径A 用户口径")
k, H1 = rebound(i1, "2022-01-04", "2022-04-27", "口径A")
report(i0, i1, k, H, L, "口径A")

i0b, i1b, Hb, Lb, Db = leg("2022-03-03", "2022-04-27", "口径B 周线口径")
report(i0b, i1b, k, Hb, Lb, "口径B")

print("\n--- 2022 全年关键点 ---")
for dt in ("2022-01-04", "2022-03-03", "2022-04-27", "2022-07-05", "2022-10-31", "2022-12-30"):
    row = d[d["date"] == dt].iloc[0]
    print(f"  {dt}  开 {row['open']:.1f} 高 {row['high']:.1f} 低 {row['low']:.1f} 收 {row['close']:.1f}")

print("\n--- 2022 年周线六状态（逐季） ---")
wk = resample(d, "W-FRI")
st = six_state(wk)
for q, end in (("Q1", "2022-03-31"), ("Q2", "2022-06-30"), ("Q3", "2022-09-30"), ("Q4", "2022-12-31")):
    sub = wk[wk["date"] <= end]
    print(f"  {q}: 周线 {st[len(sub) - 1]}  收 {sub['close'].iloc[-1]:.0f}  "
          f"周MA20 {sub['ma20'].iloc[-1]:.0f} 周MA55 {sub['ma55'].iloc[-1]:.0f}")
