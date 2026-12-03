# -*- coding: utf-8 -*-
"""突破力度 → 真突破/假突破概率（不做方向预测，只统计概率）。

事件：平台突破（近 20 根振幅 < 自适应阈值、持续 ≥10 根，收盘突破上沿）。
力度指标（突破当日可得）：
  body      实体幅度 (close-open)/open
  gap       突破幅度 close/平台上沿 - 1
  vol       量能倍数 volume / MA20(volume)
  cpos      收盘位置 (close-low)/(high-low)
  ma55      收盘是否在 MA55 上方
事后判定：
  false10   突破后 10 根内任一天收盘跌回平台上沿之下  → 假突破
  hold20    突破后第 20 根收盘仍在平台上沿之上        → 真突破
  mdd20     20 根内最大回撤（相对突破日收盘）
  ret20     20 根收益

用法: python scripts/breakout_strength.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import adaptive_amp, boxes, dedupe, load

GAP = 20
SAMPLE = os.path.join("results", "csi300", "sample_50.csv")


def collect():
    codes = pd.read_csv(SAMPLE, dtype={"code": str})
    rows = []
    for r in codes.itertuples():
        path = os.path.join("cache", "stocks", f"{r.code}_1d.csv")
        if not os.path.exists(path):
            continue
        df = load(path)
        bx = boxes(df, w=20, amp=adaptive_amp(df), min_len=10)
        idxs = dedupe([b[0] for b in bx], GAP)
        info = {b[0]: b for b in bx}
        o, hh, ll, cl = df["open"].values, df["high"].values, df["low"].values, df["close"].values
        vol = df["volume"].values.astype(float)
        ma55 = df["ma55"].values
        n = len(df)
        for i in idxs:
            if i + 21 >= n:
                continue
            _, bh, bl, blen = info[i]
            body = (cl[i] - o[i]) / o[i] if o[i] else 0
            gap = cl[i] / bh - 1
            v20 = np.nanmean(vol[max(0, i - 20):i]) if i >= 5 else np.nan
            vr = vol[i] / v20 if v20 and v20 > 0 else np.nan
            rng = hh[i] - ll[i]
            cpos = (cl[i] - ll[i]) / rng if rng > 0 else 0.5
            fwd = cl[i + 1:i + 21]
            rows.append(dict(
                code=r.code, name=r.name, idx=i,
                body=body, gap=gap, vol=vr, cpos=cpos,
                ma55on=bool(cl[i] > ma55[i]) if not np.isnan(ma55[i]) else False,
                box_len=blen,
                false10=bool((fwd[:10] < bh).any()),
                hold20=bool(cl[i + 20] > bh),
                ret20=cl[i + 20] / cl[i] - 1,
                mdd20=fwd.min() / cl[i] - 1,
                mfe20=fwd.max() / cl[i] - 1,
            ))
    return pd.DataFrame(rows)


def bucket_table(d: pd.DataFrame, col: str, bins, labels, title: str):
    """按单指标分档，输出真/假突破概率。"""
    d = d.dropna(subset=[col]).copy()
    d["档"] = pd.cut(d[col], bins=bins, labels=labels, include_lowest=True)
    g = d.groupby("档", observed=True).agg(
        n=("hold20", "size"),
        真突破率=("hold20", "mean"),
        假突破率=("false10", "mean"),
        ret20中位=("ret20", "median"),
        回撤中位=("mdd20", "median"),
        涨幅中位=("mfe20", "median"),
    ).reset_index()
    g.insert(0, "指标", title)
    return g


def main():
    d = collect()
    out_dir = os.path.join("results", "csi300")
    os.makedirs(out_dir, exist_ok=True)
    d.to_csv(os.path.join(out_dir, "breakout_strength_raw.csv"), index=False, encoding="utf-8-sig")

    # 综合力度分（z-score 等权）
    z = pd.DataFrame({c: (d[c] - d[c].mean()) / d[c].std() for c in ["body", "gap", "vol", "cpos"]})
    d["score"] = z.sum(axis=1, skipna=True)
    d["力度档"] = pd.qcut(d["score"], 5, labels=["Q1最弱", "Q2", "Q3", "Q4", "Q5最强"])

    print(f"突破样本: {len(d)} 条，来自 {d['name'].nunique()} 只票")
    print(f"总体：真突破率 {d['hold20'].mean():.1%}，假突破率(10日内跌回) {d['false10'].mean():.1%}，"
          f"20日收益中位 {d['ret20'].median():+.2%}")

    print("\n=== 按综合力度分档")
    q = d.groupby("力度档", observed=True).agg(
        n=("hold20", "size"), 真突破率=("hold20", "mean"), 假突破率=("false10", "mean"),
        ret20中位=("ret20", "median"), 回撤中位=("mdd20", "median"), 涨幅中位=("mfe20", "median"))
    print(q.to_string(float_format=lambda x: f"{x:.3f}"))

    print("\n=== 单指标分档")
    tabs = [
        bucket_table(d, "body", [-1, 0.005, 0.02, 0.04, 1], ["<0.5%", "0.5~2%", "2~4%", ">4%"], "实体幅度"),
        bucket_table(d, "vol", [0, 1.0, 1.5, 2.5, 100], ["<1x", "1~1.5x", "1.5~2.5x", ">2.5x"], "量能倍数"),
        bucket_table(d, "gap", [-1, 0.005, 0.02, 0.05, 1], ["<0.5%", "0.5~2%", "2~5%", ">5%"], "突破幅度"),
        bucket_table(d, "cpos", [0, 0.5, 0.8, 1.0], ["<50%", "50~80%", ">80%"], "收盘位置"),
        bucket_table(d, "box_len", [0, 12, 20, 100], ["10~12根", "12~20根", ">20根"], "平台长度"),
    ]
    allt = pd.concat(tabs, ignore_index=True)
    print(allt.to_string(index=False, float_format=lambda x: f"{x:.3f}"))
    allt.to_csv(os.path.join(out_dir, "breakout_strength_table.csv"), index=False, encoding="utf-8-sig")

    print("\n=== 最强 / 最弱 组的画像（中位数）")
    prof = d.groupby("力度档", observed=True)[["body", "gap", "vol", "cpos", "box_len"]].median()
    print(prof.to_string(float_format=lambda x: f"{x:.3f}"))

    # 最强 vs 最弱 的差异检验（两比例）
    a = d[d["力度档"] == "Q5最强"]
    b = d[d["力度档"] == "Q1最弱"]
    print(f"\n最强组 n={len(a)} 真突破率 {a['hold20'].mean():.1%}  |  "
          f"最弱组 n={len(b)} 真突破率 {b['hold20'].mean():.1%}")
    try:
        from scipy.stats import fisher_exact  # 可能未安装
        odds, p = fisher_exact([[a["hold20"].sum(), len(a) - a["hold20"].sum()],
                                [b["hold20"].sum(), len(b) - b["hold20"].sum()]])
        print(f"Fisher 精确检验 p={p:.4f}")
    except Exception:
        # 无 scipy 时用正态近似
        p1, p2 = a["hold20"].mean(), b["hold20"].mean()
        n1, n2 = len(a), len(b)
        se = np.sqrt(p1 * (1 - p1) / n1 + p2 * (1 - p2) / n2)
        zz = (p1 - p2) / se if se else 0
        print(f"两比例 z={zz:.2f}（|z|>1.96 即 p<0.05）")


if __name__ == "__main__":
    main()
