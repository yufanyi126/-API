# -*- coding: utf-8 -*-
"""龙虎榜 × 涨停池 → 买点分（开源日报规则的真正目标域）。

1. 读东财龙虎榜（当天）+ 开源日报的涨停池
2. 交叉取候选：涨停 且（连板≥2 或 龙虎榜净买入>0）
3. 拉这些票的日 K，用 kaiyuan.bridge 算 2026-11-12 的买点分
4. 输出：连板/换手/成交额/龙虎榜净买/行业/买点分

用法: python kaiyuan/lhb_probe.py [--date=2026-11-12] [--top=10]
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

import akshare as ak

from kaiyuan.bridge import ky, load_bars, make_x

ZT_FILE = r"D:\VSproject\开源日报\data\zt\20261112.json"


def load_pool():
    d = json.load(open(ZT_FILE, encoding="utf-8"))["data"]["pool"]
    t = pd.DataFrame(d)
    return pd.DataFrame({
        "代码": t["c"], "名称": t["n"], "价格": t["p"] / 100,
        "涨幅": t["zdp"], "换手": t["hs"], "成交额亿": t["amount"] / 1e8,
        "连板": t["lbc"], "炸板": t["zbc"], "行业": t["hybk"],
    })


def load_lhb(date: str):
    df = ak.stock_lhb_detail_em(start_date=date.replace("-", ""), end_date=date.replace("-", ""))
    df = df.rename(columns={"代码": "代码", "名称": "名称"})
    df["代码"] = df["代码"].astype(str).str.zfill(6)
    keep = ["代码", "名称", "涨跌幅", "龙虎榜净买额", "龙虎榜买入额", "换手率", "上榜原因"]
    keep = [c for c in keep if c in df.columns]
    df = df[keep].drop_duplicates(subset=["代码", "上榜原因"])
    agg = df.groupby(["代码", "名称"], as_index=False).agg(
        净买额=("龙虎榜净买额", "sum") if "龙虎榜净买额" in df.columns else ("涨跌幅", "size"),
        上榜次数=("上榜原因", "size"),
    )
    return agg, df


def ensure_kline(code):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if os.path.exists(path) and os.path.getsize(path) > 20000:
        return True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from fetch_index import build
        from data_source.hithink_source import _full_thscode
        df = build(_full_thscode(code), "1d", first_year=2021)
        if df is None or df.empty:
            return False
        df.to_csv(path, index=False, encoding="utf-8")
        return True
    except Exception as e:
        print(f"  [fetch fail] {code}: {str(e)[:60]}")
        return False


def score_on(code, day, turnover):
    bars = load_bars(code)
    ky.prepare(day, {code: [b for b in bars if b["date"] <= day]})
    i = next((k for k in range(len(bars) - 1, -1, -1) if bars[k]["date"] <= day), None)
    if i is None or i < 60:
        return None
    x = make_x(code, bars, i)
    if turnover:
        x["turnover"] = float(turnover)      # 用涨停池的真实换手率，比 volume/股本 准
    try:
        return float(ky.buy_score(x, day))
    except Exception:
        return None


def main():
    date = "2026-11-12"
    top = 12
    for a in sys.argv[1:]:
        if a.startswith("--date="):
            date = a.split("=", 1)[1]
        if a.startswith("--top="):
            top = int(a.split("=", 1)[1])

    pool = load_pool()
    try:
        lhb, raw = load_lhb(date)
    except Exception as e:
        print("龙虎榜失败:", str(e)[:80])
        lhb = pd.DataFrame(columns=["代码", "名称", "净买额", "上榜次数"])

    m = pool.merge(lhb, on="代码", how="left", suffixes=("", "_榜"))
    if "名称_榜" in m.columns:
        m["名称"] = m["名称"].fillna(m["名称_榜"])
    m["净买额"] = m["净买额"].fillna(0) / 1e8
    m["上榜次数"] = m["上榜次数"].fillna(0).astype(int)
    cand = m[(m["连板"] >= 2) | (m["净买额"] > 0)].copy()
    cand = cand.sort_values(["连板", "净买额", "成交额亿"], ascending=False).head(top)
    print(f"{date} 涨停 {len(pool)} 只；龙虎榜 {len(lhb)} 只；交叉候选 {len(cand)} 只\n")

    rows = []
    for r in cand.itertuples():
        ok = ensure_kline(r.代码)
        s = score_on(r.代码, date, r.换手) if ok else None
        rows.append({"代码": r.代码, "名称": r.名称, "连板": int(r.连板), "炸板": int(r.炸板),
                     "换手%": round(float(r.换手), 1), "成交额亿": round(float(r.成交额亿), 1),
                     "净买亿": round(float(r.净买额), 2), "上榜": int(r.上榜次数),
                     "行业": r.行业, "买点分": s})
    d = pd.DataFrame(rows).sort_values("买点分", ascending=False, na_position="last")
    out = os.path.join("results", "kaiyuan")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "lhb_scores.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))
    print(f"\n≥6 分：{(d['买点分'] >= 6).sum()} 只 / {len(d)}")


if __name__ == "__main__":
    main()
