# -*- coding: utf-8 -*-
"""大盘阶段——今日判定 CLI。

python -m regime.run
python -m regime.run --date=2026-11-27
python -m regime.run --days=10          # 最近 10 天的阶段
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

from regime import data as D
from regime import features as F
from regime import phases as P


def main():
    date = None
    days = 1
    for a in sys.argv[1:]:
        if a.startswith("--date="):
            date = pd.Timestamp(a.split("=", 1)[1])
        if a.startswith("--days="):
            days = int(a.split("=", 1)[1])

    f = F.build(first_year=2015)
    ph = P.classify(f)
    if date is not None:
        f = f.loc[:date]
        ph = ph.loc[:date]
        if not len(f):
            print("该日期没有数据")
            return

    print(f"数据截至 {f.index[-1].date()}（共 {len(f)} 个交易日）\n")
    tail = f.tail(days)
    for dt, row in tail.iterrows():
        e = P.explain(row)
        print(f"{dt.date()}  {e['name']}   "
              f"上证20日 {e['ret20']:+.2f}% | 小盘跑赢 {e['rs20']:+.2f}% | "
              f"量能 {e['amt_ratio']:.2f}× | 分化分位 {e['disp20_pct']:.2f} | "
              f"MA20 {e['above20']} / MA60 {e['above60']}")

    e = P.explain(f.iloc[-1])
    info = P.PHASES[e["phase"]]
    print(f"\n=== 今日判定：{info['name']} ===")
    print(f"定义：{info['desc']}")
    print("特征：")
    for x in info["features"]:
        print(f"  · {x}")
    print(f"操作含义：{info['action']}")
    print("\n当前数值：")
    for k, v in e.items():
        print(f"  {k:12s} {v}")

    # 阶段新鲜度
    cur = ph.iloc[-1]
    n = 0
    while n < len(ph) and ph.iloc[-1 - n] == cur:
        n += 1
    print(f"\n该阶段已持续 {n} 个交易日")


if __name__ == "__main__":
    main()
