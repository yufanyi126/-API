# -*- coding: utf-8 -*-
"""大盘阶段（regime）——数据层：宽基指数抓取与本地缓存。

口径说明
  · 同花顺 /api/a-share/prices/historical 返回的 date_ms 是 UTC 零点的毫秒值，
    A 股日 K 落在前一日 16:00，这里统一 +8h 归一到交易日（与 scripts/ 下其它脚本一致）。
  · 指数成交额 turnover 单位是元。
  · 缓存放在 results/regime/data/（cache/ 目录当前对沙箱不可写）。
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import pandas as pd

CACHE = os.path.join(ROOT, "results", "regime", "data")

# 宽基指数：代码 → (简称, 角色)
INDICES = {
    "000001.SH": ("上证指数", "综合"),
    "399001.SZ": ("深证成指", "综合"),
    "000016.SH": ("上证50", "大盘价值"),
    "000300.SH": ("沪深300", "大盘"),
    "000905.SH": ("中证500", "中盘"),
    "000852.SH": ("中证1000", "小盘"),
    "399303.SZ": ("国证2000", "微盘"),
    "399006.SZ": ("创业板指", "成长"),
    "000688.SH": ("科创50", "科技"),
}

# 风格对照用的两组
SMALL = "399303.SZ"      # 国证2000：最能代表「短线/小票」的一端
LARGE = "000300.SH"      # 沪深300：最能代表「大票」的一端
GROWTH = "399006.SZ"
VALUE = "000016.SH"


def _fix_dates(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["date"] = (pd.to_datetime(df["date"]) + pd.Timedelta(hours=8)).dt.normalize()
    df = df.drop_duplicates("date").sort_values("date").reset_index(drop=True)
    for c in ("open", "high", "low", "close", "volume", "turnover"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def fetch_index(code: str, first_year: int = 2015, use_cache: bool = True) -> pd.DataFrame:
    """取单只指数日线，带本地缓存（缓存命中且末根够新就直接用）。"""
    path = os.path.join(CACHE, f"{code.replace('.', '_')}.csv")
    if use_cache and os.path.exists(path):
        df = pd.read_csv(path)
        df["date"] = pd.to_datetime(df["date"])
        if len(df) and (pd.Timestamp.today().normalize() - df["date"].max()).days <= 3:
            return df
    from fetch_index import build
    df = build(code, "1d", first_year=first_year)
    if df is None or df.empty:
        raise RuntimeError(f"{code} 取数失败")
    df = _fix_dates(df)
    os.makedirs(CACHE, exist_ok=True)
    df.to_csv(path, index=False, encoding="utf-8")
    return df


def load_all(first_year: int = 2015, use_cache: bool = True) -> dict[str, pd.DataFrame]:
    out = {}
    for code, (name, role) in INDICES.items():
        try:
            out[code] = fetch_index(code, first_year, use_cache)
        except Exception as e:
            print(f"[warn] {name}({code}) 取数失败：{type(e).__name__} {str(e)[:80]}")
    return out


def close_matrix(data: dict[str, pd.DataFrame]) -> pd.DataFrame:
    """各指数收盘价对齐成一张表（index=date）。"""
    cols = {}
    for code, df in data.items():
        cols[INDICES[code][0]] = df.set_index("date")["close"]
    return pd.DataFrame(cols).sort_index().ffill()


def amount_series(data: dict[str, pd.DataFrame]) -> pd.Series:
    """两市成交额近似：上证 + 深证成指（成指只覆盖深市部分，作为相对量能足够）。"""
    a = data["000001.SH"].set_index("date")["turnover"]
    b = data["399001.SZ"].set_index("date")["turnover"]
    return (a.add(b, fill_value=0) / 1e8).rename("两市成交额(亿)")


if __name__ == "__main__":
    d = load_all(first_year=2023)
    px = close_matrix(d)
    print(px.tail(3).round(2).to_string())
    print("\n成交额(亿):", round(float(amount_series(d).iloc[-1]), 0))
