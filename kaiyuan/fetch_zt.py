# -*- coding: utf-8 -*-
"""下载最近 N 个交易日的涨停池（东财），供超短线模拟使用。

用法: python kaiyuan/fetch_zt.py [--days=45]
输出: results/kaiyuan/zt_pool.csv（date, code, name, 连板, 换手, 成交额, 行业...）
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import akshare as ak
import pandas as pd

OUT = os.path.join("results", "kaiyuan", "zt_pool.csv")


def main():
    days = 45
    for a in sys.argv[1:]:
        if a.startswith("--days="):
            days = int(a.split("=", 1)[1])
    idx = pd.read_csv(os.path.join("cache", "index", "000001_SH_1d.csv"), parse_dates=["date"])
    dates = idx["date"].dt.strftime("%Y%m%d").tolist()[-days:]
    os.makedirs(os.path.join("results", "kaiyuan"), exist_ok=True)
    rows, ok = [], 0
    for d in dates:
        try:
            df = ak.stock_zt_pool_em(date=d)
        except Exception as e:
            print(f"{d} ERR {type(e).__name__} {str(e)[:60]}")
            time.sleep(1)
            continue
        if df is None or df.empty:
            print(f"{d} 空")
            continue
        df = df.rename(columns={"代码": "code", "名称": "name", "连板数": "lbc", "换手率": "hs",
                                "成交额": "amount", "所属行业": "hy", "封板资金": "fund",
                                "首次封板时间": "fbt", "炸板次数": "zbc"})
        df["date"] = pd.to_datetime(d).strftime("%Y-%m-%d")
        rows.append(df[["date", "code", "name", "lbc", "hs", "amount", "hy", "zbc"]])
        ok += 1
        print(f"{d} {len(df)} 只  累计 {ok} 天")
        time.sleep(0.6)
    if not rows:
        print("没有拿到任何涨停池")
        return
    allpool = pd.concat(rows, ignore_index=True)
    allpool.to_csv(OUT, index=False, encoding="utf-8-sig")
    print(f"\n保存 {len(allpool)} 条 / {ok} 个交易日 -> {OUT}")
    print("每日只数：")
    print(allpool.groupby("date").size().to_string())


if __name__ == "__main__":
    main()
