# -*- coding: utf-8 -*-
"""大盘阶段——特征层：把宽基指数加工成「风格 / 量能 / 趋势 / 分化」四组日频特征。

所有特征只用当日及之前的数据（trailing），不含未来函数。
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import data as D

NAMES = {c: v[0] for c, v in D.INDICES.items()}


def _ret(s: pd.Series, n: int) -> pd.Series:
    return s / s.shift(n) - 1.0


def build(data: dict[str, pd.DataFrame] | None = None,
          first_year: int = 2015) -> pd.DataFrame:
    data = data or D.load_all(first_year=first_year)
    px = D.close_matrix(data)
    amt = D.amount_series(data)

    sh = px[NAMES["000001.SH"]]
    small = px[NAMES[D.SMALL]]
    large = px[NAMES[D.LARGE]]
    growth = px[NAMES[D.GROWTH]]
    value = px[NAMES[D.VALUE]]

    f = pd.DataFrame(index=px.index)
    # ---- 趋势 ----
    f["ret1"] = _ret(sh, 1) * 100
    f["ret5"] = _ret(sh, 5) * 100
    f["ret20"] = _ret(sh, 20) * 100
    f["ret60"] = _ret(sh, 60) * 100
    f["ma20"] = sh.rolling(20).mean()
    f["ma60"] = sh.rolling(60).mean()
    f["above20"] = (sh > f["ma20"]).astype(int)
    f["above60"] = (sh > f["ma60"]).astype(int)
    f["ma20_slope"] = (f["ma20"] / f["ma20"].shift(5) - 1) * 100
    f["vol20"] = sh.pct_change().rolling(20).std() * 100

    # ---- 量能 ----
    f["amt"] = amt
    f["amt_ratio"] = amt / amt.rolling(60).mean()
    f["amt_pct"] = f["amt_ratio"].rolling(250, min_periods=60).rank(pct=True)

    # ---- 风格（小票 vs 大票）----
    f["small20"] = _ret(small, 20) * 100
    f["large20"] = _ret(large, 20) * 100
    f["rs20"] = f["small20"] - f["large20"]
    f["rs5"] = (_ret(small, 5) - _ret(large, 5)) * 100
    f["rs60"] = (_ret(small, 60) - _ret(large, 60)) * 100
    f["gv20"] = (_ret(growth, 20) - _ret(value, 20)) * 100
    f["rs20_pct"] = f["rs20"].rolling(250, min_periods=60).rank(pct=True)

    # ---- 分化（轮动 / 抱团）----
    r5 = pd.DataFrame({NAMES[c]: _ret(px[NAMES[c]], 5) for c in D.INDICES})
    r20 = pd.DataFrame({NAMES[c]: _ret(px[NAMES[c]], 20) for c in D.INDICES})
    f["disp5"] = r5.std(axis=1) * 100
    f["disp20"] = r20.std(axis=1) * 100
    f["disp20_pct"] = f["disp20"].rolling(250, min_periods=60).rank(pct=True)
    f["spread_hi_lo"] = (r5.max(axis=1) - r5.min(axis=1)) * 100

    # ---- 未来收益（只用于回测统计，不参与判定）----
    for n in (1, 5, 10, 20):
        f[f"fwd_sh{n}"] = (sh.shift(-n) / sh - 1) * 100
        f[f"fwd_small{n}"] = (small.shift(-n) / small - 1) * 100
        f[f"fwd_large{n}"] = (large.shift(-n) / large - 1) * 100
        f[f"fwd_excess{n}"] = f[f"fwd_small{n}"] - f[f"fwd_large{n}"]
    return f.dropna(subset=["ret20", "rs20", "amt_ratio", "disp20"])


if __name__ == "__main__":
    f = build(first_year=2023)
    print(f.tail(5)[["ret20", "rs20", "amt_ratio", "disp20", "gv20"]].round(2).to_string())
    print(f"\n特征数 {f.shape[1]}，样本 {f.shape[0]} 天，{f.index.min().date()} ~ {f.index.max().date()}")
