# -*- coding: utf-8 -*-
"""取沪深300成分股，随机抽 N 只（固定种子，可复现）并保存。

用法: python scripts/get_csi300.py [N] [--seed 42]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import random

import pandas as pd
import requests

BASE = "https://fuyao.aicubes.cn"


def load_key():
    key = os.getenv("HITHINK_FINANCE_API_KEY", "")
    if key:
        return key
    p = os.path.join(os.environ.get("APPDATA", ""), "hithink-finance", "credentials.env")
    for line in open(p, encoding="utf-8"):
        if line.startswith("HITHINK_FINANCE_API_KEY="):
            return line.split("=", 1)[1].strip()
    raise RuntimeError("缺少 API Key")


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 and not sys.argv[1].startswith("--") else 50
    seed = 42
    for a in sys.argv[1:]:
        if a.startswith("--seed="):
            seed = int(a.split("=", 1)[1])

    s = requests.Session()
    s.headers.update({"X-api-key": load_key()})
    r = s.get(f"{BASE}/api/a-share-index/constituents/ths-stock-list",
              params={"thscode": "000300.SH"}, timeout=60)
    j = r.json()
    if j.get("code") != 0:
        raise RuntimeError(j)
    items = (j.get("data") or {}).get("item") or []
    df = pd.DataFrame(items).rename(columns={"ticker": "code"})
    df = df[["code", "name"]].drop_duplicates("code")
    print(f"沪深300 成分股: {len(df)} 只")

    sample = df.sample(n=min(n, len(df)), random_state=seed).sort_values("code")
    out_dir = os.path.join("results", "csi300")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"sample_{len(sample)}.csv")
    sample.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"随机样本 {len(sample)} 只（seed={seed}）-> {out}")
    print(", ".join(f"{r.code}:{r.name}" for r in sample.itertuples()))


if __name__ == "__main__":
    main()
