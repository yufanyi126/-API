# -*- coding: utf-8 -*-
"""复核原版程序的买点分榜单：拉这 10 只的日 K，用同一套 buy_score 复算，逐只对比。

用法: python kaiyuan/verify_board.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd

from kaiyuan.bridge import ky, load_bars, make_x

# 截图里的：代码、名称、今日涨跌、昨日买点分、今日买点分、战法
BOARD = [
    ("300829", "金丹科技", 0.5, 8.3, 9.1),
    ("301218", "华是科技", 15.3, 1.1, 9.1),
    ("301052", "果麦文化", 5.0, 1.2, 8.9),
    ("300237", "美晨科技", 19.9, 0.0, 8.1),
    ("603466", "风语筑", 2.9, 7.0, 8.0),
    ("000700", "模塑科技", 6.5, 0.0, 8.0),
    ("301313", "凡拓数创", 1.3, 1.0, 7.9),
    ("600892", "大晟文化", 3.3, 1.1, 7.8),
    ("000995", "皇台酒业", 0.3, 7.7, 7.6),
    ("000530", "冰山冷热", -5.7, 1.6, 7.6),
]


def ensure(code):
    p = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if os.path.exists(p) and os.path.getsize(p) > 15000:
        return True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from fetch_index import build
        from data_source.hithink_source import _full_thscode
        df = build(_full_thscode(code), "1d", first_year=2022)
        if df is None or df.empty:
            return False
        df.to_csv(p, index=False, encoding="utf-8")
        return True
    except Exception:
        return False


def score_on(code, day, hs=None):
    bars = load_bars(code)
    past = [b for b in bars if b["date"] <= day]
    if len(past) < 60:
        return None
    ky.prepare(day, {code: past})
    x = make_x(code, past, len(past) - 1)
    if hs:
        x["turnover"] = hs
    try:
        return float(ky.buy_score(x, day))
    except Exception:
        return None


def main():
    rows = []
    for code, name, chg, yday, today in BOARD:
        ok = ensure(code)
        if not ok:
            rows.append({"代码": code, "名称": name, "截图今日分": today, "我算的": None, "备注": "无数据"})
            continue
        bars = load_bars(code)
        last = bars[-1]["date"]
        s = score_on(code, last)
        rows.append({"代码": code, "名称": name, "数据日": last, "截图今日涨跌": chg,
                     "截图今日分": today, "我算的": s,
                     "差": round((s - today), 1) if s is not None else None})
    d = pd.DataFrame(rows)
    out = os.path.join("results", "kaiyuan")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "verify_board.csv"), index=False, encoding="utf-8-sig")
    print(d.to_string(index=False))
    if d["我算的"].notna().any():
        m = d.dropna(subset=["我算的", "截图今日分"])
        print(f"\n平均绝对差 {abs(m['我算的'] - m['截图今日分']).mean():.2f} 分；"
              f"差 ≤0.5 的 {int((abs(m['我算的'] - m['截图今日分']) <= 0.5).sum())}/{len(m)} 只")


if __name__ == "__main__":
    main()
