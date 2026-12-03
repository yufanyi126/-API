# -*- coding: utf-8 -*-
"""当前位置快照：证券ETF / 同花顺 / 歌尔股份 / 小米。

输出：价格、距 55/233 线、MACD 六状态、平台内/突破/回踩状态、近期结构事件。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import adaptive_amp, boxes, load, six_state, structures

TARGETS = [
    ("512880", "证券ETF", "新浪ETF"),
    ("300033", "同花顺", "同花顺"),
    ("002241", "歌尔股份", "同花顺"),
    ("01810", "小米集团", "新浪港股"),
]


def analyze(code, name, src):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if not os.path.exists(path):
        return {"标的": name, "备注": "无数据"}
    df = load(path)
    st = six_state(df)
    last = df.iloc[-1]
    amp = adaptive_amp(df)
    bx = boxes(df, w=20, amp=amp, min_len=10)
    recent_box = [b for b in bx if len(df) - 1 - b[0] <= 15]
    # 最近 20 根振幅
    h20 = df["high"].iloc[-20:].max()
    l20 = df["low"].iloc[-20:].min()
    amp20 = (h20 - l20) / l20
    dur = 1
    while dur < len(st) and st[-1 - dur] == st[-1]:
        dur += 1
    s3 = structures(df, 5)
    recent_three = [x for x in s3["three"] if len(df) - 1 - x["done_at"] <= 30]
    r20 = last["close"] / df["close"].iloc[-21] - 1 if len(df) > 21 else np.nan
    r60 = last["close"] / df["close"].iloc[-61] - 1 if len(df) > 61 else np.nan
    status = "平台内" if amp20 <= amp else "已离开平台"
    if recent_box:
        status = f"突破{len(df)-1-recent_box[-1][0]}根前"
    return {
        "标的": f"{name}({code})", "数据源": src, "日期": str(last["date"].date()),
        "收盘": last["close"], "距55": last["close"] / last["ma55"] - 1,
        "距233": last["close"] / last["ma233"] - 1,
        "DIF": last["dif"], "DEA": last["dea"], "柱": last["hist"],
        "六状态": st[-1], "状态已持续": dur,
        "20日振幅": amp20, "平台阈值": amp, "平台状态": status,
        "近30日三段式": len(recent_three),
        "20日涨跌": r20, "60日涨跌": r60,
    }


def main():
    rows = [analyze(*t) for t in TARGETS]
    d = pd.DataFrame(rows)
    out_dir = os.path.join("results", "positions")
    os.makedirs(out_dir, exist_ok=True)
    d.to_csv(os.path.join(out_dir, "four_positions.csv"), index=False, encoding="utf-8-sig")
    print(d.T.to_string())


if __name__ == "__main__":
    main()
