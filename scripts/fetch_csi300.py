# -*- coding: utf-8 -*-
"""批量抓取沪深300样本的日线（只取 1d，已存在的跳过，可断点续跑）。

用法: python scripts/fetch_csi300.py [--first-year=2010]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd

from data_source.hithink_source import _full_thscode
from fetch_index import build


def main():
    first_year = 2016
    for a in sys.argv[1:]:
        if a.startswith("--first-year="):
            first_year = int(a.split("=", 1)[1])

    sample = pd.read_csv(os.path.join("results", "csi300", "all300.csv"), dtype={"code": str})
    out_dir = os.path.join("cache", "stocks")
    os.makedirs(out_dir, exist_ok=True)
    ok, skip, fail = 0, 0, 0
    for r in sample.itertuples():
        code = str(r.code).zfill(6)
        out = os.path.join(out_dir, f"{code}_1d.csv")
        if os.path.exists(out) and os.path.getsize(out) > 20000:
            skip += 1
            continue
        try:
            df = build(_full_thscode(code), "1d", first_year=first_year)
            if df.empty:
                print(f"[empty] {code} {r.name}")
                fail += 1
                continue
            df.to_csv(out, index=False, encoding="utf-8")
            ok += 1
            print(f"[{ok:02d}] {code} {r.name}: {len(df)} 根 "
                  f"{df['date'].min().date()}~{df['date'].max().date()}")
        except Exception as e:
            print(f"[fail] {code} {r.name}: {str(e)[:80]}")
            fail += 1
    print(f"\n完成 ok={ok} skip={skip} fail={fail}")


if __name__ == "__main__":
    main()
