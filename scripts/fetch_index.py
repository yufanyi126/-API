# -*- coding: utf-8 -*-
"""拉取上证指数(000001.SH)全历史日K/周K并缓存。

约束（实测）：
  · /api/a-share-index/prices/historical 只支持 interval=1d 且 start 仅近 5 年；
  · /api/a-share/prices/historical 对指数同样有效，支持 1d/1w，但**单次跨度 ≤ 10 年**；
  · 接口有全局限流（code=429），需要退避重试。
因此这里按 ≤9 年分段抓取，再合并去重。

用法:
  python scripts/fetch_index.py                # 000001.SH，日线+周线
  python scripts/fetch_index.py 000001.SH 1d
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pandas as pd
import requests

BASE = "https://fuyao.aicubes.cn"
SLEEP = 2.0          # 每次请求间隔，避免触发全局限流
MAX_RETRY = 6


def load_key() -> str:
    key = os.getenv("HITHINK_FINANCE_API_KEY", "")
    if key:
        return key
    p = os.path.join(os.environ.get("APPDATA", ""), "hithink-finance", "credentials.env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8"):
            if line.startswith("HITHINK_FINANCE_API_KEY="):
                return line.split("=", 1)[1].strip()
    raise RuntimeError("缺少 HITHINK_FINANCE_API_KEY")


def _get(session, path, params, retry=MAX_RETRY):
    for attempt in range(retry):
        try:
            r = session.get(BASE + path, params=params, timeout=60)
            j = r.json()
        except Exception as e:                     # 网络抖动
            if attempt == retry - 1:
                raise
            time.sleep(2 ** attempt)
            continue
        code = j.get("code")
        if code == 0:
            return (j.get("data") or {}).get("item") or []
        if code in (429, 4001) or (isinstance(code, int) and 5000 <= code <= 5999):
            wait = min(60, 3 * (2 ** attempt))      # 限流/服务端异常 → 退避
            print(f"    [{code}] {j.get('message')} -> sleep {wait}s")
            time.sleep(wait)
            continue
        raise RuntimeError(f"接口错误 code={code}: {j.get('message')}")
    raise RuntimeError("重试耗尽")


def fetch_range(session, thscode, interval, start, end):
    items = _get(session, "/api/a-share/prices/historical", {
        "thscode": thscode, "interval": interval,
        "start": int(start.timestamp() * 1000),
        "end": int(end.timestamp() * 1000),
        "adjust": "none",
    })
    time.sleep(SLEEP)
    return items


def build(thscode: str, interval: str, first_year: int = 1990) -> pd.DataFrame:
    session = requests.Session()
    session.headers.update({"X-api-key": load_key()})
    now = pd.Timestamp.now().normalize()
    frames = []
    year = first_year
    while year <= now.year:
        a = pd.Timestamp(f"{year}-01-01")
        b = min(pd.Timestamp(f"{year + 9}-12-31"), now)
        print(f"  {thscode} {interval} {a.date()} ~ {b.date()}")
        items = fetch_range(session, thscode, interval, a, b)
        if items:
            df = pd.DataFrame(items)
            df["date"] = pd.to_datetime(df["date_ms"], unit="ms")
            df = df.rename(columns={"open_price": "open", "high_price": "high",
                                    "low_price": "low", "close_price": "close"})
            frames.append(df[["date", "open", "high", "low", "close", "volume", "turnover"]])
            print(f"      -> {len(items)} 根")
        else:
            print("      -> 空")
        year += 10
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(subset="date").sort_values("date").reset_index(drop=True)
    for c in ["open", "high", "low", "close", "volume", "turnover"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def main():
    thscode = sys.argv[1] if len(sys.argv) > 1 else "000001.SH"
    intervals = sys.argv[2:] or ["1d", "1w"]
    out_dir = os.path.join("cache", "index")
    os.makedirs(out_dir, exist_ok=True)
    for iv in intervals:
        df = build(thscode, iv)
        if df.empty:
            print(f"{iv}: 无数据")
            continue
        out = os.path.join(out_dir, f"{thscode.replace('.', '_')}_{iv}.csv")
        df.to_csv(out, index=False, encoding="utf-8")
        print(f"saved {out}  rows={len(df)}  "
              f"{df['date'].min().date()} ~ {df['date'].max().date()}")


if __name__ == "__main__":
    main()
