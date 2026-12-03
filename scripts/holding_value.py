# -*- coding: utf-8 -*-
"""持有价值检验：给定"你现在的技术状态"，这只标的历史上同类状态的后续收益分布。

前面的回测全是"事件 → 之后涨跌"（入场规则），没有一条回答"已持仓该不该继续拿"。
这里补上：用**该标的自己的历史**，找与当前相同的 (六状态 + 距55线档) 的日子，
统计未来 20/60 期的收益分布，与"无条件分布"对比。

同时检查是否触发了现有的弱减仓信号（跌破前高 / 零轴死叉 / 顶背离 / 断头铡刀）。

用法: python scripts/holding_value.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import (adaptive_amp, boxes, dedupe, load, sig_bear_divergence,
                                   sig_guillotine, sig_zero_death_cross, six_state, structures)

HOLDINGS = [
    ("512880", "证券ETF", "新浪ETF"),
    ("159869", "游戏ETF", "新浪ETF"),
    ("515230", "软件ETF", "新浪ETF"),
    ("300033", "同花顺", "同花顺"),
    ("002241", "歌尔股份", "同花顺"),
    ("01810", "小米集团", "新浪港股"),
]

GAP_BINS = [(-9, -0.10, "<-10%"), (-0.10, 0.0, "-10~0%"), (0.0, 0.10, "0~10%"), (0.10, 9, ">10%")]


def gap_bucket(g):
    for lo, hi, name in GAP_BINS:
        if lo <= g < hi:
            return name
    return ">10%"


def cond_dist(df, state, gb, h, gap=20):
    """历史上 (六状态=state 且 距55档=gb) 的日子里，fwd h 的分布。"""
    st = six_state(df)
    g = (df["close"] / df["ma55"] - 1).values
    idx = [i for i in range(len(df) - h)
           if st[i] == state and gap_bucket(g[i]) == gb and not np.isnan(df[f"fwd{h}"].iloc[i])]
    idx = dedupe(idx, gap)
    if not idx:
        return None
    vals = df[f"fwd{h}"].iloc[idx].dropna().values
    fwd_low = [df["close"].iloc[i + 1:i + h + 1].min() / df["close"].iloc[i] - 1 for i in idx]
    return {"n": len(vals), "中位": float(np.median(vals)),
            "胜率": float((vals > 0).mean()),
            "回撤中位": float(np.median(fwd_low)) if fwd_low else np.nan}


def uncond_dist(df, h, gap=20):
    idx = dedupe([i for i in range(len(df) - h) if not np.isnan(df[f"fwd{h}"].iloc[i])], gap)
    vals = df[f"fwd{h}"].iloc[idx].dropna().values
    return {"n": len(vals), "中位": float(np.median(vals)), "胜率": float((vals > 0).mean())}


def exit_triggers(df):
    last = len(df) - 1
    hits = []
    # 跌破前高
    s3 = structures(df, 5)
    for x in s3["three"]:
        if last - x["done_at"] > 120:
            continue
        seg = df["close"].iloc[x["done_at"]:].values
        pos = np.where(seg < x["h1"])[0]
        if len(pos) and (last - (x["done_at"] + int(pos[0]))) <= 10:
            hits.append("跌破前高(10日内)")
            break
    # 零轴死叉
    zdc = sig_zero_death_cross(df)
    if zdc and last - zdc[-1] <= 5:
        hits.append("零轴死叉(5日内)")
    # 顶背离
    bd = sig_bear_divergence(df)
    if bd and last - bd[-1] <= 10:
        hits.append("顶背离(10日内)")
    # 断头铡刀
    gt = sig_guillotine(df)
    if gt and last - gt[-1] <= 5:
        hits.append("断头铡刀(5日内)")
    return hits


def main():
    rows = []
    for code, name, src in HOLDINGS:
        path = os.path.join("cache", "stocks", f"{code}_1d.csv")
        if not os.path.exists(path):
            print(f"[skip] {name}")
            continue
        df = load(path)
        st = six_state(df)
        last = df.iloc[-1]
        g = last["close"] / last["ma55"] - 1
        state = st[-1]
        gb = gap_bucket(g)
        c20 = cond_dist(df, state, gb, 20)
        c60 = cond_dist(df, state, gb, 60)
        u20 = uncond_dist(df, 20)
        dur = 1
        while dur < len(st) and st[-1 - dur] == st[-1]:
            dur += 1
        rows.append(dict(
            标的=f"{name}({code})", 数据源=src, 日期=str(last["date"].date()),
            收盘=round(float(last["close"]), 3),
            距55=round(float(g), 4), 距233=round(float(last["close"] / last["ma233"] - 1), 4),
            六状态=state, 已持续=dur,
            同类样本20=c20["n"] if c20 else 0,
            同类20中位=round(c20["中位"], 4) if c20 else None,
            同类20胜率=round(c20["胜率"], 3) if c20 else None,
            同类20回撤=round(c20["回撤中位"], 4) if c20 else None,
            无条件20中位=round(u20["中位"], 4),
            无条件20胜率=round(u20["胜率"], 3),
            同类60中位=round(c60["中位"], 4) if c60 else None,
            同类60胜率=round(c60["胜率"], 3) if c60 else None,
            退出信号="、".join(exit_triggers(df)) or "无",
        ))
    d = pd.DataFrame(rows)
    out_dir = os.path.join("results", "holdings")
    os.makedirs(out_dir, exist_ok=True)
    d.to_csv(os.path.join(out_dir, "holding_value.csv"), index=False, encoding="utf-8-sig")

    pd.set_option("display.width", 250)
    print(d[["标的", "六状态", "距55", "距233", "同类样本20", "同类20中位", "同类20胜率",
             "无条件20中位", "无条件20胜率", "同类60中位", "同类60胜率", "退出信号"]].to_string(index=False))


if __name__ == "__main__":
    main()
