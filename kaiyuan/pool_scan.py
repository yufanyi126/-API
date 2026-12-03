# -*- coding: utf-8 -*-
"""观察池扫描：对「主升浅调」的票算买点分，找出符合「可买」条件的。

规则（开源日报/规则/观察池.md）：
  可买 = 位置=主升浅调 + 择时里有回调检验/十日站稳/弱转强 + 买点分 ≥6
本脚本算第三项（买点分），位置来自 pool.json。

用法: python kaiyuan/pool_scan.py [--top=30] [--date=2026-11-12]
"""
from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd

from kaiyuan.bridge import ky, load_bars, make_x

POOL = r"D:\VSproject\开源日报\data\pool.json"


def ensure_kline(code):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if os.path.exists(path) and os.path.getsize(path) > 15000:
        return True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from fetch_index import build
        from data_source.hithink_source import _full_thscode
        df = build(_full_thscode(code), "1d", first_year=2022)
        if df is None or df.empty:
            return False
        df.to_csv(path, index=False, encoding="utf-8")
        return True
    except Exception:
        return False


def score_on(code, day, hs):
    bars = load_bars(code)
    past = [b for b in bars if b["date"] <= day]
    if len(past) < 60:
        return None
    ky.prepare(day, {code: past})
    x = make_x(code, past, len(past) - 1)
    if hs:
        x["turnover"] = float(hs)
    try:
        return float(ky.buy_score(x, day))
    except Exception:
        return None


def main():
    top = 30
    date = "2026-11-12"
    for a in sys.argv[1:]:
        if a.startswith("--top="):
            top = int(a.split("=", 1)[1])
        if a.startswith("--date="):
            date = a.split("=", 1)[1]

    p = pd.DataFrame(json.load(open(POOL, encoding="utf-8"))["names"])
    cand = p[p["position"] == "主升浅调"].sort_values("sum", ascending=False).head(top)
    print(f"观察池 607 只，主升浅调 {len(p[p['position'] == '主升浅调'])} 只，取观察分最高的 {len(cand)} 只算买点分\n")

    rows = []
    for r in cand.itertuples():
        code = str(r.code).zfill(6)
        ok = ensure_kline(code)
        s = score_on(code, date, r.turnover) if ok else None
        rows.append({"代码": code, "名称": r.name, "收盘": r.close, "涨幅": r.chg_pct,
                     "观察分": r.sum, "ret20": r.ret20, "距MA10": r.ma10_pct,
                     "换手%": r.turnover, "成交额亿": r.amount_yi,
                     "等级": r.grade, "量能": r.volume_pattern, "买点分": s})
    d = pd.DataFrame(rows).sort_values("买点分", ascending=False, na_position="last")
    out = os.path.join("results", "kaiyuan")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "pool_scores.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))
    print(f"\n买点分 ≥6：{(d['买点分'] >= 6).sum()} 只 / {len(d)}")


if __name__ == "__main__":
    main()
