# -*- coding: utf-8 -*-
"""每日流程：更新观察池 → 扫买点分 → 记前瞻日志 → 回填已到期的模拟成交。

步骤
  1. 调 开源日报/程序/run_day.py <date> 更新 data/pool.json（失败不致命，继续用旧池子）
  2. 读 pool.json，取「主升浅调」里观察分最高的 N 只，算买点分
  3. 买点分 ≥6 的写入 results/kaiyuan/forward_log.csv（同一天同一只不重复）
  4. 回填 pending：次日开盘买入，3 日内 +8%/-5%/到期，扣双边 0.4%
  5. 写当日小结 results/kaiyuan/daily/<date>.md

用法: python kaiyuan/daily_update.py [--date=2026-11-12] [--top=40] [--no-pool]
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import pandas as pd

from kaiyuan.bridge import ky, load_bars, make_x

KY = r"D:\VSproject\开源日报"
POOL = os.path.join(KY, "data", "pool.json")
LOG = os.path.join("results", "kaiyuan", "forward_log.csv")
STOP, TARGET, MAXD, COST = -0.05, 0.08, 3, 0.004


def ensure_kline(code, first_year=2022):
    path = os.path.join("cache", "stocks", f"{code}_1d.csv")
    if os.path.exists(path) and os.path.getsize(path) > 15000:
        return True
    try:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
        from fetch_index import build
        from data_source.hithink_source import _full_thscode
        df = build(_full_thscode(code), "1d", first_year=first_year)
        if df is None or df.empty:
            return False
        df.to_csv(path, index=False, encoding="utf-8")
        return True
    except Exception:
        return False


def score_on(code, day, hs):
    bars = load_bars(code)
    past = [b for b in bars if b["date"] <= day]
    if len(past) < 60:
        return None
    ky.prepare(day, {code: past})
    x = make_x(code, past, len(past) - 1)
    if hs:
        x["turnover"] = float(hs)
    try:
        return float(ky.buy_score(x, day))
    except Exception:
        return None


def update_pool(date):
    try:
        r = subprocess.run([sys.executable, "程序/run_day.py", date], cwd=KY,
                           capture_output=True, text=True, timeout=900)
        ok = r.returncode == 0
        print(f"  池子更新 {'成功' if ok else '失败'}：{(r.stdout or '').strip().splitlines()[-1:] }")
        if not ok:
            print("   stderr:", (r.stderr or "").strip()[:200])
        return ok
    except Exception as e:
        print(f"  池子更新异常：{type(e).__name__} {str(e)[:100]}")
        return False


def main():
    date = "2026-11-12"
    top = 40
    no_pool = "--no-pool" in sys.argv
    for a in sys.argv[1:]:
        if a.startswith("--date="):
            date = a.split("=", 1)[1]
        if a.startswith("--top="):
            top = int(a.split("=", 1)[1])

    print(f"== {date}")
    if not no_pool:
        update_pool(date)

    p = pd.DataFrame(json.load(open(POOL, encoding="utf-8"))["names"])
    cand = p[p["position"] == "主升浅调"].sort_values("sum", ascending=False).head(top)
    rows = []
    for r in cand.itertuples():
        code = str(r.code).zfill(6)
        if not ensure_kline(code):
            continue
        s = score_on(code, date, r.turnover)
        if s is None:
            continue
        rows.append({"date": date, "code": code, "name": r.name, "close": r.close,
                     "chg_pct": r.chg_pct, "obs": r.sum, "score": s,
                     "turnover": r.turnover, "amount_yi": r.amount_yi,
                     "grade": r.grade, "vol_pattern": r.volume_pattern})
    cur = pd.DataFrame(rows)
    sig = cur[cur["score"] >= 6].copy() if len(cur) else cur

    # 合并日志
    old = pd.read_csv(LOG, dtype={"code": str}) if os.path.exists(LOG) else pd.DataFrame()
    if len(sig):
        sig["status"] = "pending"
        sig["entry_date"] = ""
        sig["entry_px"] = float("nan")
        sig["exit_date"] = ""
        sig["exit_px"] = float("nan")
        sig["ret"] = float("nan")
        sig["why"] = ""
    merged = pd.concat([old, sig], ignore_index=True) if len(old) else sig
    if len(merged):
        merged = merged.drop_duplicates(subset=["date", "code"], keep="first").reset_index(drop=True)

    # 回填 pending（用 K 线模拟：次日开盘买）
    filled = 0
    if len(merged):
        for i, r in merged.iterrows():
            if r.get("status") != "pending":
                continue
            code = str(r["code"]).zfill(6)
            if not ensure_kline(code):
                continue
            bars = load_bars(code)
            di = next((k for k in range(len(bars)) if bars[k]["date"] > r["date"]), None)
            if di is None or di + 1 >= len(bars):
                continue
            entry = bars[di]["open"]
            if not entry:
                continue
            res = None
            for k in range(MAXD):
                j = di + k
                if j >= len(bars):
                    break
                b = bars[j]
                if b["low"] <= entry * (1 + STOP):
                    res = (b["date"], entry * (1 + STOP), STOP - COST, "止损")
                    break
                if b["high"] >= entry * (1 + TARGET):
                    res = (b["date"], entry * (1 + TARGET), TARGET - COST, "止盈")
                    break
            if res is None:
                j = min(di + MAXD - 1, len(bars) - 1)
                res = (bars[j]["date"], bars[j]["close"], bars[j]["close"] / entry - 1 - COST, "到期")
            merged.at[i, "entry_date"] = bars[di]["date"]
            merged.at[i, "entry_px"] = round(entry, 3)
            merged.at[i, "exit_date"] = res[0]
            merged.at[i, "exit_px"] = round(res[1], 3)
            merged.at[i, "ret"] = round(res[2], 4)
            merged.at[i, "why"] = res[3]
            merged.at[i, "status"] = "closed"
            filled += 1

    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    if len(merged):
        merged.to_csv(LOG, index=False, encoding="utf-8-sig")

    # 小结
    day_dir = os.path.join("results", "kaiyuan", "daily")
    os.makedirs(day_dir, exist_ok=True)
    lines = [f"# {date} 观察池扫描\n",
             f"池子 {len(p)} 只（主升浅调 {int((p['position'] == '主升浅调').sum())}），"
             f"扫描 {len(cur)} 只，**买点分≥6：{len(sig)} 只**\n"]
    if len(sig):
        lines.append("| 代码 | 名称 | 收盘 | 涨幅 | 观察分 | 买点分 | 换手 | 成交额亿 | 量能 |")
        lines.append("|---|---|---|---|---|---|---|---|---|")
        for r in sig.sort_values("score", ascending=False).itertuples():
            lines.append(f"| {r.code} | {r.name} | {r.close} | {r.chg_pct:+.2f}% | {r.obs} | "
                         f"{r.score} | {r.turnover}% | {r.amount_yi} | {r.vol_pattern} |")
    else:
        lines.append("（今日无 ≥6 分的票）")
    if len(merged):
        closed = merged[merged["status"] == "closed"]
        if len(closed):
            lines.append(f"\n## 累计战绩（{len(closed)} 笔已平）\n")
            lines.append(f"- 胜率 {(closed['ret'] > 0).mean():.1%}，平均 {closed['ret'].mean():+.2%}，"
                         f"中位 {closed['ret'].median():+.2%}")
    open(os.path.join(day_dir, f"{date}.md"), "w", encoding="utf-8").write("\n".join(lines))

    print(f"  扫描 {len(cur)} 只，信号 {len(sig)} 只，回填 {filled} 笔")
    if len(sig):
        print(sig[["code", "name", "close", "chg_pct", "obs", "score"]].to_string(index=False))
    print(f"  日志：{LOG}")


if __name__ == "__main__":
    main()
