# -*- coding: utf-8 -*-
"""短期低位筛选器（波段版）：按"近 60 日区间下沿"找买点，而不是"3 年最低"。

依据（300 只沪深300 实测）：
  · 近60日位置 ≤20%：20日中位 +0.32%、60日 +0.59%，优于全样本 -0.14%/-0.29%；
  · 3年百分位 ≤20%：优势在 120 日（+1.71%），适合中线；
  · 两者是不同尺子，不能混用。

本册口径（贴近"22 块买歌尔 / 50 块买立讯"那种视角）：
  ① 短期位置：近 60 日区间位置 ≤ 25%
  ② 贴近支撑：距 60 日低点 ≤ 12%（止损位近，亏损才有可能"有限"）
  ③ 未创新低：近 20 日最低 > 60 日最低
  ④ 缩量：量能比（近20日/前20日）< 1.3
  ⑤ 不做长期高位：3 年百分位 ≤ 50%（排除天花板附近接刀）

输出含：止损位（60日低×0.98）、目标位（60日高）、盈亏比。

用法: python scripts/swing_low_screen.py [--from-csv=...]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import six_state
from low_screen import load_repaired

DEFAULT = [("512880", "证券ETF"), ("159869", "游戏ETF"), ("515230", "软件ETF"),
           ("300033", "同花顺"), ("002241", "歌尔股份"), ("01810", "小米集团"),
           ("002475", "立讯精密"), ("600930", "华电新能")]


def analyze(code, name):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if not os.path.exists(path):
        return {"代码": code, "名称": name, "判定": "无数据"}
    d = load_repaired(path)
    c = d["close"]
    n = len(c)
    if n < 130:
        return {"代码": code, "名称": name, "判定": "数据不足"}
    px = c.iloc[-1]
    w60 = c.iloc[-60:]
    lo60, hi60 = w60.min(), w60.max()
    pct60 = (px - lo60) / (hi60 - lo60) if hi60 > lo60 else np.nan
    gap_low = px / lo60 - 1
    w750 = c.iloc[-750:] if n >= 750 else c
    pct750 = (px - w750.min()) / (w750.max() - w750.min()) if w750.max() > w750.min() else np.nan
    new_low = bool(c.iloc[-20:].min() <= lo60 * 1.001)
    v = d["volume"].values.astype(float)
    volr = v[-20:].mean() / v[-40:-20].mean() if len(v) >= 40 and v[-40:-20].mean() > 0 else np.nan

    stop = lo60 * 0.98
    risk = px / stop - 1
    reward = hi60 / px - 1
    rr = reward / risk if risk > 0 else np.nan

    if pct750 > 0.50:
        verdict = "❌长期高位"
    elif pct60 > 0.25:
        verdict = "❌不在区间下沿"
    elif gap_low > 0.12:
        verdict = "❌离支撑太远"
    elif new_low:
        verdict = "⚠️还在创新低"
    elif not (not np.isnan(volr) and volr < 1.3):
        verdict = "○放量待观察"
    else:
        verdict = "✅短期低位"

    return {"代码": code, "名称": name, "收盘": round(float(px), 3),
            "60日位置": round(float(pct60), 3), "距60日低": round(float(gap_low), 3),
            "60日区间": f"{lo60:.2f}~{hi60:.2f}", "3年百分位": round(float(pct750), 3),
            "量能比": round(float(volr), 2) if not np.isnan(volr) else None,
            "止损": round(float(stop), 3), "风险": round(float(risk), 3),
            "目标": round(float(hi60), 3), "盈亏比": round(float(rr), 2) if not np.isnan(rr) else None,
            "六状态": six_state(d)[-1], "判定": verdict}


def main():
    argv = sys.argv[1:]
    csv = next((a.split("=", 1)[1] for a in argv if a.startswith("--from-csv=")), None)
    if csv:
        s = pd.read_csv(csv, dtype={"code": str})
        targets = [(str(r.code).zfill(6), str(r.name)) for r in s.itertuples()]
    else:
        items = [a for a in argv if not a.startswith("--")]
        targets = [(a.split(":", 1)[0], a.split(":", 1)[1]) for a in items] or DEFAULT

    rows = [analyze(c, n) for c, n in targets]
    d = pd.DataFrame(rows)
    order = {"✅短期低位": 0, "○放量待观察": 1, "⚠️还在创新低": 2, "❌离支撑太远": 3,
             "❌不在区间下沿": 4, "❌长期高位": 5, "数据不足": 6, "无数据": 7}
    d["_o"] = d["判定"].map(order).fillna(9)
    d = d.sort_values(["_o", "60日位置"]).drop(columns="_o")
    out = os.path.join("results", "swing_low")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "screen.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))
    print("\n判定分布：")
    print(d["判定"].value_counts().to_string())


if __name__ == "__main__":
    main()
