# -*- coding: utf-8 -*-
"""抗跌箱体筛选器（v3）：找"大盘跌、它横盘"的票，分「箱体内待突破」和「刚突破」。

依据（300 只沪深300 实测，大盘 60 日跌幅 ≥8% 的样本）：
  · 抗跌箱体 + 突破：120 日中位 +1.73%、胜率 53.2%、MAE -10.8%
  · 跟跌后突破    ：120 日中位 -0.39%、胜率 48.4%、MAE -13.6%
  · 大盘已止跌时突破 → 短线兑现（20 日 +0.79%）
  · 大盘仍弱时突破   → 中线更强（120 日 +4.51%、胜率 61.1%）

用法: python scripts/box_screen.py [--from-csv=...]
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
           ("002475", "立讯精密")]
W = 60
RS_MIN = 0.10      # 相对大盘超额
RNG_MAX = 0.40     # 箱体振幅上限


def market_state():
    idx = pd.read_csv("cache/index/000001_SH_1d.csv", parse_dates=["date"])
    c = idx["close"]
    r60 = c.iloc[-1] / c.iloc[-61] - 1
    turn = bool(c.iloc[-1] > c.iloc[-21:].mean() and c.iloc[-1] > c.iloc[-11])
    return float(r60), turn


def analyze(code, name, idx_map):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if not os.path.exists(path):
        return {"代码": code, "名称": name, "判定": "无数据"}
    d = load_repaired(path)
    c, hi, lo = d["close"].values, d["high"].values, d["low"].values
    n = len(c)
    if n < 130:
        return {"代码": code, "名称": name, "判定": "数据不足"}

    box_hi, box_lo = hi[-W:].max(), lo[-W:].min()
    rng = (box_hi - box_lo) / box_lo if box_lo > 0 else np.nan
    stk_r = c[-1] / c[-1 - W] - 1
    idx_r = np.nan
    if d["date"].iloc[-1 - W] in idx_map:
        idx_r = c[-1] / c[-1 - W] - 1  # 占位，下面用指数覆盖
    dates = d["date"].values
    iv = np.array([idx_map.get(pd.Timestamp(x), np.nan) for x in dates])
    if not np.isnan(iv[-1 - W]) and iv[-1 - W] > 0:
        idx_r = iv[-1] / iv[-1 - W] - 1
    rs = stk_r - idx_r if not np.isnan(idx_r) else np.nan

    new_low = bool(c[-20:].min() <= box_lo * 1.001)
    broke_up = bool(c[-1] > box_hi * 1.001)
    # 最近 10 根内是否发生突破
    recent_broke = bool((c[-10:] > box_hi * 1.001).any())
    broke_down = bool(c[-1] < box_lo)

    if broke_down:
        verdict = "❌跌破箱底"
    elif recent_broke and rs and rs >= RS_MIN:
        verdict = "✅抗跌·刚突破"
    elif broke_up:
        verdict = "○已突破(非近期)"
    elif not np.isnan(rs) and rs >= RS_MIN and rng <= RNG_MAX and not new_low:
        verdict = "✅抗跌箱体·待突破"
    elif not np.isnan(rs) and rs >= RS_MIN and rng > RNG_MAX:
        verdict = "○抗跌但箱体太宽"
    elif not np.isnan(rs) and rs < RS_MIN:
        verdict = "❌不抗跌"
    else:
        verdict = "⚠️创新低"

    return {"代码": code, "名称": name, "收盘": round(float(c[-1]), 3),
            "箱体": f"{box_lo:.2f}~{box_hi:.2f}", "振幅": round(float(rng), 3),
            "距箱顶": round(float(c[-1] / box_hi - 1), 3),
            "个股60日": round(float(stk_r), 3), "大盘60日": round(float(idx_r), 3) if not np.isnan(idx_r) else None,
            "超额": round(float(rs), 3) if not np.isnan(rs) else None,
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

    idx = pd.read_csv("cache/index/000001_SH_1d.csv", parse_dates=["date"])
    idx["date"] = pd.to_datetime(idx["date"]).dt.normalize()
    idx_map = {pd.Timestamp(k): v for k, v in zip(idx["date"], idx["close"])}
    r60, turn = market_state()
    print(f"大盘（上证）60 日涨跌 = {r60:+.1%}；近期{'已' if turn else '未'}止跌回升\n")

    rows = [analyze(c, n, idx_map) for c, n in targets]
    d = pd.DataFrame(rows)
    order = {"✅抗跌·刚突破": 0, "✅抗跌箱体·待突破": 1, "○已突破(非近期)": 2,
             "○抗跌但箱体太宽": 3, "❌不抗跌": 4, "⚠️创新低": 5, "❌跌破箱底": 6,
             "数据不足": 7, "无数据": 8}
    d["_o"] = d["判定"].map(order).fillna(9)
    d = d.sort_values(["_o", "超额"], ascending=[True, False]).drop(columns="_o")
    out = os.path.join("results", "box_screen")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "screen.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))
    print("\n判定分布：")
    print(d["判定"].value_counts().to_string())


if __name__ == "__main__":
    main()
