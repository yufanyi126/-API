# -*- coding: utf-8 -*-
"""今日大盘 + 持仓「形态」体检（一次拉数、不落 cache）。

对每个标的给出：
  六状态(MACD 六相位) + 已持续  |  距 MA55 / MA233  |  60 日箱体位置  |  量比
  5/20/60 日涨跌  |  结构（分形拐点、最近一笔的 S/T/V）|  退出信号  |  形态标签

用法:
  python scripts/pattern_today.py                # 大盘 + 持仓
  python scripts/pattern_today.py --no-idx       # 只看持仓
  python scripts/pattern_today.py --no-hk        # 跳过港股（akshare 慢/失败时）

输出: results/pattern_<日期>.md / .csv（cache 与 results/kaiyuan 当前不可写）
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import numpy as np
import pandas as pd

from backtest_structure_sh import (pivots, sig_bear_divergence, sig_bull_divergence,
                                   six_state, structures)
from holding_value import exit_triggers
from holdings_status import fetch_ashare, fetch_etf, fetch_hk, load_series, repair

# 持仓：holding_value.py 的 6 只 + config.py HOLDINGS 里另外 2 只
HOLD = [
    ("512880", "证券ETF", "etf"),
    ("159869", "游戏ETF", "etf"),
    ("515230", "软件ETF", "etf"),
    ("300033", "同花顺", "ashare"),
    ("002241", "歌尔股份", "ashare"),
    ("01810", "小米集团", "hk"),
    ("600519", "贵州茅台", "ashare"),
    ("300750", "宁德时代", "ashare"),
]
IDX = [("000001.SH", "上证指数"), ("399006.SZ", "创业板指"), ("000688.SH", "科创50")]


def prep(df: pd.DataFrame) -> pd.DataFrame:
    """补均线 / MACD / 波动率列（与 backtest_structure_sh.load 同口径）。

    同花顺 REST 的 date_ms 是 UTC 零点换算，A 股日 K 会落在前一日 16:00，
    这里统一按东八区还原成交易日。
    """
    d = df.copy()
    d["date"] = pd.to_datetime(d["date"])
    d["date"] = (d["date"] + pd.Timedelta(hours=8)).dt.normalize()
    d = d.sort_values("date").drop_duplicates("date").reset_index(drop=True)
    c = d["close"].astype(float)
    for n in (5, 10, 20, 30, 55, 233):
        d[f"ma{n}"] = c.rolling(n).mean()
    dif = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    dea = dif.ewm(span=9, adjust=False).mean()
    d["dif"], d["dea"], d["hist"] = dif, dea, (dif - dea) * 2
    d["dif_std"] = dif.rolling(250, min_periods=60).std()
    return d


def hk_quote(code: str = "01810"):
    """新浪港股实时（akshare 日线常滞后一天）。返回 (现价, 现涨%)。"""
    import requests
    try:
        r = requests.get("https://hq.sinajs.cn/list=hk" + code,
                         headers={"Referer": "https://finance.sina.com.cn"}, timeout=15)
        r.encoding = "gbk"
        f = r.text.split('"')[1].split(",")
        return float(f[6]), float(f[8])
    except Exception:
        return None


def state_dur(st) -> int:
    n = 1
    while n < len(st) and st[-1 - n] == st[-1]:
        n += 1
    return n


def last_leg(d: pd.DataFrame, w: int = 5):
    """最近一笔（分形 w=5，已确认）：返回 (方向, 起点日期, 起点价, 终点日期, 终点价, 根数, 幅度, V)。"""
    pv = [p for p in pivots(d, w) if p[3] <= len(d) - 1]
    if len(pv) < 2:
        return None
    i1, k1, p1, _ = pv[-1]
    i0, k0, p0, _ = pv[-2]
    n = i1 - i0
    if n <= 0 or p0 <= 0:
        return None
    s = p1 / p0 - 1
    return (("上涨" if s > 0 else "下跌"), d["date"].iloc[i0].date(), p0,
            d["date"].iloc[i1].date(), p1, n, s, s / n)


def swing_shape(d: pd.DataFrame) -> str:
    """用最近 4 个分形拐点判断摆动结构。"""
    pv = [p for p in pivots(d, 5) if p[3] <= len(d) - 1]
    if len(pv) < 4:
        return "拐点不足"
    ks = [p[1] for p in pv[-4:]]
    ps = [p[2] for p in pv[-4:]]
    hi = [ps[i] for i in range(4) if ks[i] == "H"]
    lo = [ps[i] for i in range(4) if ks[i] == "L"]
    if len(hi) >= 2 and len(lo) >= 2:
        if hi[-1] > hi[-2] and lo[-1] > lo[-2]:
            return "高点抬高·低点抬高"
        if hi[-1] < hi[-2] and lo[-1] < lo[-2]:
            return "高点降低·低点降低"
    return "高低点纠缠"


def label(d: pd.DataFrame, st: str, g55: float, g233: float, box_lo: float, box_hi: float,
          new_low: bool, amp20: float, dd20: float, ret20: float, pos: float) -> str:
    px = float(d["close"].iloc[-1])
    if px < box_lo * 0.995 and new_low:
        return "破位下行"
    if pos == pos and pos >= 88 and st in ("中偏弱", "强") and d["hist"].iloc[-1] < 0:
        return "高位滞涨（贴箱顶）"
    if g55 < 0 and g233 < 0:
        return "233 下·弱势反弹" if st in ("中偏强", "极强") else "233 下·弱势"
    if g55 < 0:
        return "55 下·反抽" if d["hist"].iloc[-1] > 0 else "55 下·压制"
    if g233 < 0:
        return "55 上·233 下（修复中）"
    if dd20 > -0.04 and ret20 > 0.12:
        return "主升（贴着 20 日高）"
    if dd20 > -0.10 and ret20 > 0.03:
        return "主升浅调"
    if amp20 < 0.12:
        return "高位横盘（二波整理）"
    return "强势震荡"


def analyze(name: str, code: str, df: pd.DataFrame) -> dict:
    d = prep(repair(df))
    last = d.iloc[-1]
    i = len(d) - 1
    px = float(last["close"])
    st = six_state(d)
    g55 = px / float(last["ma55"]) - 1 if last["ma55"] == last["ma55"] else np.nan
    g233 = px / float(last["ma233"]) - 1 if last["ma233"] == last["ma233"] else np.nan
    box_lo = float(d["low"].iloc[-60:].min())
    box_hi = float(d["high"].iloc[-60:].max())
    pos = (px - box_lo) / (box_hi - box_lo) * 100 if box_hi > box_lo else np.nan
    new_low = bool(d["low"].iloc[-20:].min() <= d["low"].iloc[-120:].min())
    amp20 = float(d["high"].iloc[-20:].max() / d["low"].iloc[-20:].min() - 1)
    dd20 = px / float(d["high"].iloc[-20:].max()) - 1
    ret = {n: (px / float(d["close"].iloc[-1 - n]) - 1) * 100 for n in (5, 20, 60)}
    chg = (px / float(d["close"].iloc[-2]) - 1) * 100
    vol5 = float(d["volume"].iloc[-6:-1].mean())
    vr = float(d["volume"].iloc[-1]) / vol5 if vol5 else np.nan
    leg = last_leg(d)
    bd = sig_bear_divergence(d)
    bu = sig_bull_divergence(d)
    div = ""
    if bd and i - bd[-1] <= 10:
        div = "顶背离"
    elif bu and i - bu[-1] <= 10:
        div = "底背离"
    lab = label(d, st[-1], g55, g233, box_lo, box_hi, new_low, amp20, dd20, ret[20] / 100, pos)
    m = {"日期": str(last["date"].date()), "标的": name, "代码": code,
         "收盘": round(px, 3), "今日%": round(chg, 2),
         "5日%": round(ret[5], 2), "20日%": round(ret[20], 2), "60日%": round(ret[60], 2),
         "量比": round(vr, 2) if vr == vr else None,
         "距55%": round(g55 * 100, 2) if g55 == g55 else None,
         "距233%": round(g233 * 100, 2) if g233 == g233 else None,
         "六状态": st[-1], "持续": state_dur(st),
         "箱底": round(box_lo, 3), "箱顶": round(box_hi, 3),
         "箱内%": round(pos, 0) if pos == pos else None,
         "20日新低": "是" if new_low else "否",
         "形态": lab, "摆动": swing_shape(d), "背离": div or "无",
         "退出信号": "、".join(exit_triggers(d)) or "无"}
    if leg:
        m["最近一笔"] = f"{leg[0]} {leg[5]}根 {leg[6] * 100:+.1f}% V={leg[7] * 100:+.2f}%/根"
        m["笔终点"] = f"{leg[3]} {leg[4]:.3f}"
    return m, d


def idx_block():
    rows = []
    for thscode, name in IDX:
        try:
            from fetch_index import build
            df = build(thscode, "1d", first_year=2015)
            if df is None or df.empty:
                print(f"[warn] {name} 空"); continue
            m, d = analyze(name, thscode, df)
            wk = df.copy()
            wk["date"] = pd.to_datetime(wk["date"])
            wk = (wk.set_index("date").resample("W-FRI")
                    .agg({"open": "first", "high": "max", "low": "min",
                          "close": "last", "volume": "sum", "turnover": "sum"})
                    .dropna().reset_index())
            wst = six_state(prep(wk))
            m["周线六状态"] = wst[-1]
            m["周线持续"] = state_dur(wst)
            rows.append(m)
        except Exception as e:
            print(f"[warn] {name} 失败 {type(e).__name__} {str(e)[:120]}")
    return pd.DataFrame(rows)


def series(code: str, src: str) -> pd.DataFrame:
    """按数据源取日线。A 股走同花顺 REST（date_ms 为 UTC，需 +8h 还原交易日）。"""
    if src == "ashare":
        from data_source.hithink_source import _full_thscode
        from fetch_index import build
        df = build(_full_thscode(code), "1d", first_year=2015)
        if df is None or df.empty:
            raise RuntimeError("同花顺返回空")
        df = df.copy()
        df["date"] = (pd.to_datetime(df["date"]) + pd.Timedelta(hours=8)).dt.normalize()
        df = df.drop_duplicates("date").sort_values("date").reset_index(drop=True)
        for c in df.columns:
            if c != "date":
                df[c] = pd.to_numeric(df[c], errors="coerce")
        return df
    if src == "hk":
        return fetch_hk(code)
    return fetch_etf(code)


def main():
    idx = pd.DataFrame()
    if "--no-idx" not in sys.argv:
        idx = idx_block()
    rows = []
    for code, name, src in HOLD:
        if src == "hk" and "--no-hk" in sys.argv:
            continue
        try:
            df = series(code, src)
        except Exception as e:
            print(f"[warn] {name}({code}) 拉数失败 {type(e).__name__} {str(e)[:120]}")
            try:
                df = load_series(code, fetch=False)
                print(f"       -> 退回本地缓存，末根 {df['date'].max().date()}")
            except Exception:
                continue
        m, _ = analyze(name, code, df)
        if code == "01810":
            q = hk_quote(code)
            if q:
                m["现价"], m["现涨%"] = round(q[0], 3), round(q[1], 2)
        rows.append(m)
    hold = pd.DataFrame(rows)

    pd.set_option("display.width", 300)
    pd.set_option("display.unicode.east_asian_width", True)

    show_h = ["标的", "日期", "收盘", "今日%", "5日%", "20日%", "60日%", "量比", "距55%",
              "距233%", "六状态", "持续", "箱内%", "形态"]
    show_i = ["标的", "日期", "收盘", "今日%", "5日%", "20日%", "量比", "距55%", "距233%",
              "六状态", "持续", "周线六状态", "形态"]

    if len(idx):
        print("\n=== 大盘 ===")
        print(idx[show_i].to_string(index=False))
        for r in idx.to_dict("records"):
            print(f"  {r['标的']}: 最近一笔 {r.get('最近一笔')} | 摆动 {r['摆动']} | 背离 {r['背离']} | 退出 {r['退出信号']}")
    if len(hold):
        print("\n=== 持仓 ===")
        print(hold[show_h].to_string(index=False))
        for r in hold.to_dict("records"):
            print(f"  {r['标的']}: 最近一笔 {r.get('最近一笔')} | 摆动 {r['摆动']} | 背离 {r['背离']} | 退出 {r['退出信号']}")
        for r in hold.to_dict("records"):
            if r.get("现价") == r.get("现价") and r.get("现价") is not None:
                print(f"  [港股实时] {r['标的']} 现价 {r['现价']} ({r['现涨%']:+.2f}%)，"
                      f"日线口径截至 {r['日期']}，收盘 {r['收盘']}")

    allx = pd.concat([idx.assign(类="大盘"), hold.assign(类="持仓")], ignore_index=True)
    date = str(allx["日期"].mode().iloc[0]) if len(allx) else "na"
    out = f"results/pattern_{date}.csv"
    allx.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"\nCSV -> {out}")

    lines = [f"# {date} 大盘与持仓形态\n"]
    if len(idx):
        lines.append("## 大盘\n")
        lines.append("| 标的 | 收盘 | 今日% | 5日% | 20日% | 量比 | 距55% | 六状态(持续) | 周线六状态(持续) | 形态 |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|")
        for r in idx.to_dict("records"):
            lines.append(f"| {r['标的']} | {r['收盘']} | {r['今日%']:+.2f} | {r['5日%']:+.2f} | {r['20日%']:+.2f} | "
                         f"{r['量比']} | {r['距55%']:+.1f} | {r['六状态']}({r['持续']}) | "
                         f"{r['周线六状态']}({r['周线持续']}) | {r['形态']} |")
    if len(hold):
        lines.append("\n## 持仓\n")
        lines.append("| 标的 | 收盘 | 今日% | 5日% | 20日% | 60日% | 量比 | 距55% | 距233% | 六状态(持续) | 箱内% | 20日新低 | 形态 | 最近一笔 |")
        lines.append("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
        for r in hold.to_dict("records"):
            lines.append(f"| {r['标的']}({r['代码']}) | {r['收盘']} | {r['今日%']:+.2f} | {r['5日%']:+.2f} | {r['20日%']:+.2f} | "
                         f"{r['60日%']:+.2f} | {r['量比']} | {r['距55%']:+.1f} | {r['距233%']:+.1f} | {r['六状态']}({r['持续']}) | "
                         f"{r['箱内%']} | {r['20日新低']} | {r['形态']} | {r.get('最近一笔', '')} |")
    path = f"results/pattern_{date}.md"
    open(path, "w", encoding="utf-8").write("\n".join(lines))
    print(f"MD -> {path}")


if __name__ == "__main__":
    main()
