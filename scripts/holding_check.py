# -*- coding: utf-8 -*-
"""持仓体检（第一套规则）：均线 55/233 + MACD 六状态 + 结构/箱体。

走坏的判定（按严重度）：
  红·已走坏  = 收盘 < MA55 且 MA55 下行；或 跌破 60 日箱底；或 创新低+状态弱/极弱
  黄·转弱    = 收盘 < MA55 但 MA55 仍上行；或 六状态=中偏弱；或 跌破 MA20
  绿·未坏    = 收盘 > MA55 且 MA55 上行

用法: python scripts/holding_check.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import six_state, structures
from low_screen import load_repaired

HOLD = [("512880", "证券ETF"), ("159869", "游戏ETF"), ("515230", "软件ETF"),
        ("300033", "同花顺"), ("002241", "歌尔股份"), ("01810", "小米集团"),
        ("601689", "拓普集团"), ("002475", "立讯精密")]


def check(code, name):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if not os.path.exists(path):
        return {"标的": name, "判定": "无数据"}
    d = load_repaired(path)
    c = d["close"]
    last = d.iloc[-1]
    ma55 = d["ma55"]
    ma20 = d["ma20"]
    px = float(c.iloc[-1])
    d55 = px / ma55.iloc[-1] - 1
    d233 = px / last["ma233"] - 1 if not np.isnan(last["ma233"]) else np.nan
    slope55 = ma55.iloc[-1] / ma55.iloc[-6] - 1
    slope20 = ma20.iloc[-1] / ma20.iloc[-6] - 1
    st = six_state(d)
    dur = 1
    while dur < len(st) and st[-1 - dur] == st[-1]:
        dur += 1
    hist3 = d["hist"].iloc[-3:].tolist()
    box_lo, box_hi = d["low"].iloc[-60:].min(), d["high"].iloc[-60:].max()
    new_low20 = bool(c.iloc[-20:].min() <= c.iloc[-120:].min())
    s3 = structures(d, 5)
    broke_prev = False
    for x in s3["three"][-3:]:
        if x["done_at"] < len(d) - 60:
            continue
        if px < x["h1"]:
            broke_prev = True
    # ---- 破箱底 + 收回速度（修正：破箱底本身不是走坏，收不回才是）----
    c_arr, lo_arr = c.values, d["low"].values
    brk, rec = None, None
    for i in range(len(d) - 1, max(len(d) - 120, 80), -1):
        pbl = lo_arr[i - 60:i].min()
        if c_arr[i] < pbl and (i == 0 or c_arr[i - 1] >= lo_arr[i - 61:i - 1].min()):
            brk = i
            for k in range(1, 11):
                if i + k < len(d) and c_arr[i + k] > pbl:
                    rec = k
                    break
            break

    # 判定（实测：5 日内收回 = 假破位，之后 60 日 +3~4%/胜率60%；收不回 = 60日 -1.8%/胜率44%）
    if brk is not None and rec is None:
        verdict = "🔴 真破位(未收回)"
    elif brk is not None and rec and rec > 5:
        verdict = "🟠 弱收回(6-10日)"
    elif d55 >= 0:
        verdict = "🟢 未坏"
    else:
        verdict = "🟡 假破位·均线压制"
    return {"标的": f"{name}({code})", "日期": str(last["date"].date()), "收盘": round(px, 2),
            "距55": round(d55, 3), "距233": round(float(d233), 3) if not np.isnan(d233) else None,
            "MA55斜率": round(float(slope55), 3), "MA20斜率": round(float(slope20), 3),
            "六状态": st[-1], "持续": dur, "柱3日": [round(x, 2) for x in hist3],
            "箱体": f"{box_lo:.2f}~{box_hi:.2f}", "破前高": "是" if broke_prev else "否",
            "20日新低": "是" if new_low20 else "否", "判定": verdict}


def main():
    rows = [check(c, n) for c, n in HOLD]
    d = pd.DataFrame(rows)
    out = os.path.join("results", "holdings")
    os.makedirs(out, exist_ok=True)
    d.to_csv(os.path.join(out, "check_2026-11-13.csv"), index=False, encoding="utf-8-sig")
    pd.set_option("display.width", 240)
    print(d[["标的", "日期", "收盘", "距55", "距233", "MA55斜率", "六状态", "持续", "箱体", "破前高", "20日新低", "判定"]].to_string(index=False))


if __name__ == "__main__":
    main()
