# -*- coding: utf-8 -*-
"""用「开源日报·买点分」回测歌尔股份 / 立讯精密。

规则口径（来自 开源日报/规则/买点分.md）：
  · 买点分 0~10，是给**下一交易日**的买点；
  · 可买门槛：观察池规则里写「买点分不低于 6」；
  · 本回测把「分数≥阈值」当作信号日，**次日收盘买入**，统计 5/10/20/60 日后的收益。

用法: python kaiyuan/backtest.py [--start=2021-01-01]
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

from kaiyuan.bridge import score_series

CODES = [("002241", "歌尔股份"), ("002475", "立讯精密")]
THRESHOLDS = [5, 6, 7, 8]
HORIZONS = [5, 10, 20, 60]


def add_forward(df: pd.DataFrame) -> pd.DataFrame:
    """信号日次日收盘买入；从买入价起算 fwd。"""
    c = df["close"].values
    n = len(c)
    buy = np.full(n, np.nan)
    for i in range(n - 1):
        buy[i] = c[i + 1]                     # 次日收盘价
    df = df.copy()
    df["buy"] = buy
    for h in HORIZONS:
        fwd = np.full(n, np.nan)
        for i in range(n):
            j = i + 1 + h
            if j < n and not np.isnan(buy[i]):
                fwd[i] = c[j] / buy[i] - 1
        df[f"d{h}"] = fwd
    # 20 日最大不利偏移（相对买入价）
    mae = np.full(n, np.nan)
    for i in range(n):
        j0, j1 = i + 1, min(i + 21, n)
        if j0 < j1 and not np.isnan(buy[i]):
            mae[i] = min(c[j0:j1]) / buy[i] - 1
    df["mae20"] = mae
    return df


def stat_block(df: pd.DataFrame, mask, label: str, up: bool = True) -> dict:
    s = df[mask]
    row = {"组": label, "n": int(s["d20"].notna().sum())}
    for h in HORIZONS:
        col = f"d{h}"
        v = s[col].dropna()
        row[f"d{h}中位"] = float(v.median()) if len(v) else np.nan
        row[f"d{h}胜率"] = float((v > 0).mean()) if len(v) else np.nan
    m = s["mae20"].dropna()
    row["MAE中位"] = float(m.median()) if len(m) else np.nan
    return row


def main():
    start = "2021-01-01"
    for a in sys.argv[1:]:
        if a.startswith("--start="):
            start = a.split("=", 1)[1]

    rows, series_all = [], []
    for code, name in CODES:
        s = score_series(code, start=start)
        s = add_forward(s)
        s["标的"] = name
        series_all.append(s)
        print(f"{name}({code}) {len(s)} 个交易日，分数分布：")
        print("   ", s["score"].describe()[["mean", "50%", "max"]].round(2).to_dict(),
              f"  ≥6 的天数 {(s['score'] >= 6).sum()}，≥7 {(s['score'] >= 7).sum()}")
        rows.append(stat_block(s, pd.Series(True, index=s.index), f"{name}·全部"))
        for th in THRESHOLDS:
            rows.append(stat_block(s, s["score"] >= th, f"{name}·分数≥{th}"))
    res = pd.DataFrame(rows)
    out = os.path.join("results", "kaiyuan")
    os.makedirs(out, exist_ok=True)
    allser = pd.concat(series_all, ignore_index=True)
    allser.to_csv(os.path.join(out, "scores.csv"), index=False, encoding="utf-8-sig")
    res.to_csv(os.path.join(out, "backtest.csv"), index=False, encoding="utf-8-sig")

    show = res.copy()
    for c in show.columns:
        if "中位" in c or "胜率" in c or c == "MAE中位":
            show[c] = show[c].map(lambda x: f"{x:+.1%}" if pd.notna(x) else "-")
    print("\n" + show.to_string(index=False))

    md = ["# 开源日报「买点分」回测：歌尔 / 立讯\n",
          f"区间 {start} 起；信号=当日买点分≥阈值，**次日收盘买入**；统计 5/10/20/60 日与 20 日最大回撤。\n",
          "| 组 | n | 5日中位 | 5日胜率 | 10日中位 | 20日中位 | 20日胜率 | 60日中位 | 60日胜率 | MAE中位 |",
          "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        def p(x): return f"{x:+.1%}" if pd.notna(x) else "-"
        md.append(f"| {r['组']} | {r['n']} | {p(r['d5中位'])} | {p(r['d5胜率'])} | {p(r['d10中位'])} | "
                  f"{p(r['d20中位'])} | {p(r['d20胜率'])} | {p(r['d60中位'])} | {p(r['d60胜率'])} | {p(r['MAE中位'])} |")
    open(os.path.join(out, "回测报告.md"), "w", encoding="utf-8").write("\n".join(md))
    print(f"\n报告：{os.path.join(out, '回测报告.md')}")


if __name__ == "__main__":
    main()
