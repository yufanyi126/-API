# -*- coding: utf-8 -*-
"""批量拉取个股日线/周线到 cache/stocks/。

复用 fetch_index.build()（10 年分段 + 限流退避），标的按 6 位代码自动补交易所。

用法:
  python scripts/fetch_stocks.py 002475 601689 688981 002241 601888 002594
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fetch_index import build
from data_source.hithink_source import _full_thscode

DEFAULT = ["002475", "601689", "688981", "002241", "601888", "002594"]


def main():
    codes = sys.argv[1:] or DEFAULT
    out_dir = os.path.join("cache", "stocks")
    os.makedirs(out_dir, exist_ok=True)
    for code in codes:
        thscode = _full_thscode(code)
        for iv in ("1d", "1w"):
            out = os.path.join(out_dir, f"{code}_{iv}.csv")
            df = build(thscode, iv, first_year=2000)
            if df.empty:
                print(f"{code} {iv}: 空")
                continue
            df.to_csv(out, index=False, encoding="utf-8")
            print(f"{code} {iv}: {len(df)} 根  "
                  f"{df['date'].min().date()} ~ {df['date'].max().date()}  -> {out}")


if __name__ == "__main__":
    main()
