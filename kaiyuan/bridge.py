# -*- coding: utf-8 -*-
"""把本地缓存的数据喂给「开源日报」的原始买点分实现。

数据映射（与原仓库的差异，全部在此声明）：
  · 成交额 amt   ← 同花顺日线的 turnover（元），原样使用
  · 成交量 vol   ← 同花顺日线的 volume（股）
  · 换手率 turnover ← volume / 流通股 × 100；流通股用当前值（两只票 2021 年后无送转，误差可忽略）
  · 涨跌幅、ret20、ret60、vs1、vs5 ← 由本地日线现算
  · 容量核心（需要全市场涨停池 + 行业涨停数）**无法回测**，原实现里返回 0
  · position（位置）只在 day == ASOF 时使用，历史回测留空
"""
from __future__ import annotations

import importlib.util
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd

KY_DIR = r"D:\VSproject\开源日报\程序"
_spec = importlib.util.spec_from_file_location("ky_buy_score", os.path.join(KY_DIR, "buy_score.py"))
ky = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ky)

# 流通股（股）。立讯来自东财实时；歌尔东财限流，用公开披露值，2021 年后无送转
FLOAT_SHARES = {"002475": 7_330_544_335.0, "002241": 3_420_000_000.0}


def load_bars(code: str) -> list:
    """读缓存 CSV → 原实现要的 bar 列表（date/open/high/low/close/vol/amt）。"""
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    df = pd.read_csv(path)
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df.sort_values("date").reset_index(drop=True)
    bars = []
    for r in df.itertuples():
        bars.append({
            "date": r.date.strftime("%Y-%m-%d"),
            "open": float(r.open), "high": float(r.high),
            "low": float(r.low), "close": float(r.close),
            "vol": float(getattr(r, "volume")), "amt": float(getattr(r, "turnover")),
        })
    return bars


def make_x(code: str, bars: list, i: int) -> dict:
    """构造第 i 根 K 线的 x（对应原仓库 spot 行里的那些字段）。"""
    b, prev = bars[i], bars[i - 1]
    c, pc = b["close"], prev["close"]
    chg = (c / pc - 1) * 100

    def ret(n):
        return (c / bars[i - n]["close"] - 1) * 100 if i >= n else None

    vs5 = 0.0
    if i >= 5:
        base = sum(bars[j]["vol"] for j in range(i - 5, i)) / 5
        vs5 = b["vol"] / base if base else 0.0
    vs1 = b["vol"] / prev["vol"] if prev["vol"] else 1.0
    fs = FLOAT_SHARES.get(code)
    turnover = b["vol"] / fs * 100 if fs else None
    return {
        "code": code,
        "chg_pct": round(chg, 2),
        "amount_yi": round(b["amt"] / 1e8, 2) if b["amt"] else None,
        "turnover": round(turnover, 2) if turnover else None,
        "ret20": ret(20), "ret60": ret(60),
        "vs1": vs1, "vs5": vs5,
        "position": "",
    }


def score_series(code: str, start: str | None = None) -> pd.DataFrame:
    """逐日算买点分（0~10）。返回 date / close / score / chg / 后续收益。"""
    bars = load_bars(code)
    kline = {code: bars}
    out = []
    for i in range(60, len(bars)):
        day = bars[i]["date"]
        if start and day < start:
            continue
        # 关键：只喂到当日的 K 线，否则 _next_session() 会读到未来（前视）
        ky.prepare(day, {code: [b for b in bars if b["date"] <= day]})
        x = make_x(code, bars, i)
        try:
            s = ky.buy_score(x, day)
        except Exception:
            s = 0.0
        out.append({"date": day, "close": bars[i]["close"], "score": float(s),
                    "chg": x["chg_pct"], "amount_yi": x["amount_yi"], "turnover": x["turnover"]})
    return pd.DataFrame(out)
