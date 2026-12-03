# -*- coding: utf-8 -*-
"""上证指数「结构体系」历史回测。

把 B 站课程《交易系统》里的结构体系（均线 + 结构 + MACD 金叉死叉/背离）落成
可计算的命题，在上证指数 2000-2026 的真实历史上做事件研究：

  命题族 A  四种结构：三段式 / 五段式 / 单平台 / 双平台  —— "结构必完整、走势必完美"
  命题族 B  结构失效：上升结构回调**跌破前一个结构高点** → 结构降级/转势
  命题族 C  零轴金叉（相对低位金叉、高位金叉的有效性强弱）
  命题族 D  底部金叉 + 二次零轴金叉（"最强形态"）
  命题族 E  顶背离（价新高、MACD 柱缩小）→ 后续回落
  命题族 F  断头铡刀（一根大阴线跌破全部均线）
  命题族 G  55 线 / 233 线的多空分界

方法要点
  · 所有分形拐点在 **j+w 根之后** 才算"已知"，事件按已知时点触发，杜绝未来函数；
  · 每个事件都给 d5/d10/d20/d60 前向收益，并与**同区间的无条件基准**对比（胜率差 + 置换检验）；
  · 分三个年代（2000-09 / 2010-19 / 2020-26）检验稳定性，避免只在某一段成立。

用法:
  python scripts/backtest_structure_sh.py            # 日线
  python scripts/backtest_structure_sh.py --weekly   # 周线
  python scripts/backtest_structure_sh.py --both
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np
import pandas as pd

HORIZONS = (5, 10, 20, 60)
ERAS = [("2000-2009", "2000-01-01", "2009-12-31"),
        ("2010-2019", "2010-01-01", "2019-12-31"),
        ("2020-2026", "2020-01-01", "2026-12-31")]


# ----------------------------------------------------------------------
# 数据与指标
# ----------------------------------------------------------------------
def load(path: str) -> pd.DataFrame:
    df = pd.read_csv(path, parse_dates=["date"]).sort_values("date").reset_index(drop=True)
    c = df["close"]
    for n in (5, 10, 20, 55, 233):
        df[f"ma{n}"] = c.rolling(n).mean()
    ema_f = c.ewm(span=12, adjust=False).mean()
    ema_s = c.ewm(span=26, adjust=False).mean()
    dif = ema_f - ema_s
    dea = dif.ewm(span=9, adjust=False).mean()
    df["dif"], df["dea"] = dif, dea
    df["hist"] = (dif - dea) * 2
    df["dif_std"] = dif.rolling(250, min_periods=60).std()
    # 未来收益（用于事件研究，只在统计里用，不参与信号）
    for h in HORIZONS:
        df[f"fwd{h}"] = df["close"].shift(-h) / df["close"] - 1.0
    return df


# ----------------------------------------------------------------------
# 分形拐点（带确认延迟，避免未来函数）
# ----------------------------------------------------------------------
def pivots(df: pd.DataFrame, w: int):
    """返回 [(idx, kind, price, known_at)]，kind ∈ {'H','L'}，交替出现。"""
    hi, lo = df["high"].values, df["low"].values
    n = len(df)
    raw = []
    for i in range(w, n - w):
        seg_hi = hi[i - w:i + w + 1]
        seg_lo = lo[i - w:i + w + 1]
        if hi[i] == seg_hi.max():
            raw.append((i, "H", float(hi[i])))
        elif lo[i] == seg_lo.min():
            raw.append((i, "L", float(lo[i])))
    # 强制交替：同类相邻只保留更极端的
    out = []
    for i, k, p in raw:
        if out and out[-1][1] == k:
            if (k == "H" and p > out[-1][2]) or (k == "L" and p < out[-1][2]):
                out[-1] = (i, k, p)
        else:
            out.append((i, k, p))
    return [(i, k, p, i + w) for i, k, p in out]


def structures(df: pd.DataFrame, w: int) -> dict:
    """统计四种结构的完成次数与前向收益。

    三段式: L0 → H1 → L1 → H2，且 H2 > H1（更高高点）、L1 > L0（更高低点）
    五段式: 在三段式基础上再 H2 → L2 → H3，且 H3 > H2，L2 > H1（4 浪不破 1 浪顶）
    """
    pv = pivots(df, w)
    three, five = [], []
    seq = [p for p in pv]
    for a in range(len(seq) - 3):
        (i0, k0, p0, _), (i1, k1, p1, _), (i2, k2, p2, k2at), (i3, k3, p3, k3at) = seq[a:a + 4]
        if k0 == "L" and k1 == "H" and k2 == "L" and k3 == "H":
            if p3 > p1 and p2 > p0:
                three.append(dict(done_at=k3at, h1=p1, l1=p2, h2=p3, l0=p0))
                # 继续找五段
                if a + 5 < len(seq):
                    (i4, k4, p4, _), (i5, k5, p5, k5at) = seq[a + 4:a + 6]
                    if k4 == "L" and k5 == "H" and p5 > p3 and p4 > p1:
                        five.append(dict(done_at=k5at, h1=p1, h2=p3, h3=p5, l2=p4))
    return {"three": three, "five": five, "pivots": pv}


def boxes(df: pd.DataFrame, w: int = 20, amp: float = 0.08, min_len: int = 10):
    """横盘平台：最近 w 根振幅 < amp 且持续 ≥ min_len 根，突破平台上沿 → 事件。

    返回 [(break_idx, box_high, box_low, box_len)]
    """
    hi, lo, cl = df["high"].values, df["low"].values, df["close"].values
    out = []
    n = len(df)
    for i in range(w, n):
        h = hi[i - w:i].max()
        l = lo[i - w:i].min()
        if l <= 0:
            continue
        if (h - l) / l > amp:
            continue
        # 平台持续长度：向前数，仍满足振幅约束
        length = 0
        for k in range(i - w, i):
            hh = hi[max(0, k - w):k + 1].max()
            ll = lo[max(0, k - w):k + 1].min()
            if (hh - ll) / ll <= amp:
                length += 1
            else:
                break
        if length < min_len:
            continue
        if cl[i] > h * 1.002 and cl[i - 1] <= h:
            out.append((i, h, l, length))
    return out


# ----------------------------------------------------------------------
# 信号
# ----------------------------------------------------------------------
def sig_golden_cross(df: pd.DataFrame, near_zero: bool = True, th: float = 0.25):
    """金叉：DIF 上穿 DEA。near_zero=True 只取贴近 0 轴的（|DIF| < th·σ）。"""
    dif, dea = df["dif"].values, df["dea"].values
    std = df["dif_std"].values
    out = []
    for i in range(1, len(df)):
        if np.isnan(dif[i]) or np.isnan(dea[i]) or dif[i - 1] > dea[i - 1]:
            continue
        if dif[i] <= dea[i]:
            continue
        z = dif[i] / std[i] if (std[i] and not np.isnan(std[i])) else 0.0
        if near_zero and abs(z) > th:
            continue
        out.append((i, z))
    return out


def sig_bottom_then_zero(df: pd.DataFrame):
    """底部金叉(dif 明显 <0) 之后，再出现一次零轴金叉 —— 课程称"最强形态"。"""
    dif, dea = df["dif"].values, df["dea"].values
    std = df["dif_std"].values
    crosses = []
    for i in range(1, len(df)):
        if np.isnan(dif[i]) or np.isnan(dea[i]):
            continue
        if dif[i - 1] <= dea[i - 1] and dif[i] > dea[i]:
            cross_z = dif[i] / std[i] if std[i] and not np.isnan(std[i]) else 0.0
            crosses.append((i, cross_z))
    out = []
    for a in range(len(crosses) - 1):
        i1, z1 = crosses[a]
        if z1 > -0.5:                     # 第一叉要在 0 轴下方较深处=底部金叉
            continue
        for j in range(a + 1, min(a + 6, len(crosses))):
            i2, z2 = crosses[j]
            if i2 - i1 > 120:
                break
            if abs(z2) <= 0.25:           # 二次零轴金叉
                out.append(i2)
                break
    return out


def sig_bear_divergence(df: pd.DataFrame, look: int = 60, shrink: float = 0.9):
    """顶背离：价格创近 look 根新高，但当前红柱峰值比前一个价格高点处的红柱峰值缩小。

    课程口径："价格创新高、红柱面积/高度反而变小" → 顶背离。这里用柱峰值近似面积，
    并要求缩小到 shrink 倍以下（留出容差，避免等高等值误判）。
    """
    cl, hist = df["close"].values, df["hist"].values
    n = len(df)
    out = []

    def red_peak(end: int) -> float:
        """end 所在这一段红柱（hist>0）的峰值；不在红柱里返回 0。"""
        if end < 0 or end >= n or hist[end] <= 0:
            return 0.0
        j = end
        while j > 0 and hist[j] > 0:
            j -= 1
        seg = hist[j + 1:end + 1]
        return float(seg.max()) if seg.size else 0.0

    for i in range(look + 1, n):
        window = cl[i - look:i]
        if cl[i] <= window.max():
            continue
        cur_peak = red_peak(i)
        if cur_peak <= 0:
            continue
        prev_price_high_idx = i - look + int(np.argmax(window))
        prev_peak = red_peak(prev_price_high_idx)
        if prev_peak > 0 and cur_peak < prev_peak * shrink:
            out.append(i)
    return out


def sig_pullback_breakout(df: pd.DataFrame, bx, tol: float = 0.02, max_wait: int = 20):
    """回踩不破确认：平台突破后回踩到平台上沿附近（±tol）但未跌破，随后重新收上平台。

    课程把"回踩突破"列为实战最常见、也最可靠的形态；这里检验"回踩不破 → 再上"。
    """
    lo, cl = df["low"].values, df["close"].values
    out = []
    for i, h, _l, _n in bx:
        end = min(len(df) - 1, i + max_wait)
        touched = [j for j in range(i + 1, end + 1) if lo[j] <= h * (1 + tol)]
        if not touched:
            continue
        j0 = touched[0]
        if cl[j0] < h * (1 - tol):        # 收在平台下方 = 假突破
            continue
        for k in range(j0 + 1, min(len(df), j0 + 10)):
            if cl[k] > h:
                out.append(k)
                break
    return out


def sig_zero_death_cross(df: pd.DataFrame, th: float = 0.25):
    """零轴死叉：DIF 下穿 DEA 且贴近 0 轴（与零轴金叉对称）。"""
    dif, dea, std = df["dif"].values, df["dea"].values, df["dif_std"].values
    out = []
    for i in range(1, len(df)):
        if np.isnan(dif[i]) or np.isnan(dea[i]):
            continue
        if dif[i - 1] >= dea[i - 1] and dif[i] < dea[i]:
            z = dif[i] / std[i] if std[i] and not np.isnan(std[i]) else 0.0
            if abs(z) <= th:
                out.append(i)
    return out


def sig_cross_ma(df: pd.DataFrame, n: int, up: bool = True):
    """收盘上穿/下穿 MA(n)。"""
    c, m = df["close"], df[f"ma{n}"]
    if up:
        return df.index[(c > m) & (c.shift(1) <= m.shift(1))].tolist()
    return df.index[(c < m) & (c.shift(1) >= m.shift(1))].tolist()


def six_state(df: pd.DataFrame):
    """课程"六状态"：由 (DIF, DEA) 相对 0 轴与彼此的相对位置切出的六个区域。

      DIF<0, DEA<0, DIF>DEA → 中偏强      DIF>0, DEA>0, DIF>DEA → 强
      DIF<0, DEA<0, DIF<DEA → 弱          DIF>0, DEA>0, DIF<DEA → 中偏弱
      DIF<0, DEA>0          → 极弱        DIF>0, DEA<0          → 极强
    另单列作者漏定义的第七区（DIF>0,DEA<0,DIF<DEA）= 极强夭折。
    """
    dif, dea = df["dif"].values, df["dea"].values
    out = np.full(len(df), "", dtype=object)
    for i in range(len(df)):
        d, e = dif[i], dea[i]
        if np.isnan(d) or np.isnan(e):
            continue
        if d > 0 and e > 0:
            out[i] = "强" if d > e else "中偏弱"
        elif d > 0 and e <= 0:
            out[i] = "极强" if d > e else "极强夭折"
        elif d < 0 and e > 0:
            out[i] = "极弱"
        else:
            out[i] = "中偏强" if d > e else "弱"
    return out


def state_duration_tests(df: pd.DataFrame, target: str = "中偏弱"):
    """课程称"中偏弱未必是卖点"：处于 target 状态时，按**已持续根数**分档看后续收益。

    注意：分档只用「到当前这根为止已持续多久」，不用整段长度，避免前视偏差。
    """
    st = six_state(df)
    n = len(df)
    elapsed = np.zeros(n, dtype=int)
    t = 0
    for i in range(n):
        t = t + 1 if st[i] == target else 0
        elapsed[i] = t

    rows = []
    buckets = [("<10根", 1, 10), ("10-30根", 10, 31), (">30根", 31, 10 ** 9)]
    for name, lo, hi in buckets:
        idxs = [i for i in range(n) if lo <= elapsed[i] < hi]
        idxs = dedupe(idxs, 20)
        for h in (20, 60):
            vals = df[f"fwd{h}"].iloc[idxs].dropna().values if idxs else np.array([])
            base = df[f"fwd{h}"].dropna().values
            if len(vals) == 0:
                rows.append(dict(事件=f"[T]处于{target}·{name}", 周期=f"d{h}", n=0))
                continue
            hit = float((vals > 0).mean())
            base_hit = float((base > 0).mean())
            boot = np.random.default_rng(7).choice(base, size=(2000, len(vals)), replace=True).mean(axis=1)
            p = float((np.abs(boot - base.mean()) >= abs(vals.mean() - base.mean())).mean())
            rows.append(dict(
                事件=f"[T]处于{target}·{name}", 周期=f"d{h}", n=len(vals),
                胜率=round(hit, 3), 基准胜率=round(base_hit, 3),
                超额=round(hit - base_hit, 3), 置换p=round(p, 3),
                均值=round(float(vals.mean()), 4), 中位=round(float(np.median(vals)), 4),
            ))
    # 无条件：刚进入中偏弱那一刻
    entries = dedupe([i for i in range(n) if elapsed[i] == 1], 20)
    for h in (20, 60):
        vals = df[f"fwd{h}"].iloc[entries].dropna().values if entries else np.array([])
        base = df[f"fwd{h}"].dropna().values
        if len(vals) == 0:
            rows.append(dict(事件=f"[T]刚进入{target}", 周期=f"d{h}", n=0))
            continue
        hit = float((vals > 0).mean())
        base_hit = float((base > 0).mean())
        boot = np.random.default_rng(7).choice(base, size=(2000, len(vals)), replace=True).mean(axis=1)
        p = float((np.abs(boot - base.mean()) >= abs(vals.mean() - base.mean())).mean())
        rows.append(dict(
            事件=f"[T]刚进入{target}", 周期=f"d{h}", n=len(vals),
            胜率=round(hit, 3), 基准胜率=round(base_hit, 3),
            超额=round(hit - base_hit, 3), 置换p=round(p, 3),
            均值=round(float(vals.mean()), 4), 中位=round(float(np.median(vals)), 4),
        ))
    return rows, elapsed


def sig_bull_divergence(df: pd.DataFrame, look: int = 60, shrink: float = 0.9):
    """底背离（顶背离的镜像）：价格创近 look 根新低，但绿柱峰值比前一个价格低点处缩小。"""
    cl, hist = df["close"].values, df["hist"].values
    n = len(df)
    out = []

    def green_peak(end: int) -> float:
        """end 所在这一段绿柱（hist<0）的最深值；不在绿柱里返回 0。"""
        if end < 0 or end >= n or hist[end] >= 0:
            return 0.0
        j = end
        while j > 0 and hist[j] < 0:
            j -= 1
        seg = hist[j + 1:end + 1]
        return float(seg.min()) if seg.size else 0.0

    for i in range(look + 1, n):
        window = cl[i - look:i]
        if cl[i] >= window.min():
            continue
        cur = green_peak(i)
        if cur >= 0:
            continue
        prev_low_idx = i - look + int(np.argmin(window))
        prev = green_peak(prev_low_idx)
        if prev < 0 and abs(cur) < abs(prev) * shrink:
            out.append(i)
    return out


def structures_down(df: pd.DataFrame, w: int):
    """下跌五段式：H0 → L1 → H1 → L2 → H2 → L3，且 L3<L2<L1、H1<H0、H2<L1。"""
    pv = pivots(df, w)
    out = []
    seq = pv
    for a in range(len(seq) - 5):
        (i0, k0, p0, _), (i1, k1, p1, _), (i2, k2, p2, _), (i3, k3, p3, _), (i4, k4, p4, _), (i5, k5, p5, k5at) = seq[a:a + 6]
        if (k0, k1, k2, k3, k4, k5) == ("H", "L", "H", "L", "H", "L"):
            # 1浪底 L1<H0；3浪底 L2<L1；2浪高 H1 在 (L1,H0) 之间；4浪高 H2 在 (L2,L1) 下方；5浪底 L3<L2
            if p1 < p0 and p3 < p1 and p1 < p2 < p0 and p3 < p4 < p1 and p5 < p3:
                out.append(dict(done_at=k5at, l1=p1, h1=p2, l2=p3, h2=p4, l3=p5))
    return out


def sig_breakup(df: pd.DataFrame, ma: int = 20):
    """小级别转强（跌破的反向）：收盘上穿 MA20，且前一根还在下方。"""
    c, m = df["close"], df[f"ma{ma}"]
    return df.index[(c > m) & (c.shift(1) <= m.shift(1))].tolist()


def sig_breakdown(df: pd.DataFrame, ma: int = 20):
    """小级别破位（代理）：收盘跌破 MA20，且前一根还在 MA20 上方。"""
    c, m = df["close"], df[f"ma{ma}"]
    return df.index[(c < m) & (c.shift(1) >= m.shift(1))].tolist()


def breakdown_subsets(df: pd.DataFrame, bd_idxs, div_idxs, gap: int = 20):
    """按 ST-2 拆样本：趋势内(55 上方且 55 上行) 且 近期无顶背离 → 应"不是卖点"；
    反之 近期有大级别顶背离 → 应"是卖点"。"""
    ma55 = df["ma55"]
    rising = ma55 > ma55.shift(5)
    div = set(div_idxs)
    hot = [i for i in bd_idxs if any((i - k) in div for k in range(0, 61))]
    calm = [i for i in bd_idxs if i not in set(hot)
            and df["close"].iloc[i] > ma55.iloc[i] and bool(rising.iloc[i])]
    return dedupe(hot, gap), dedupe(calm, gap)


def dedupe(idxs, gap: int):
    """同一波里连续触发的事件只留第一个，降低重叠样本导致的显著性虚高。"""
    out = []
    for i in sorted(idxs):
        if not out or i - out[-1] >= gap:
            out.append(i)
    return out


def sig_guillotine(df: pd.DataFrame, drop: float = 0.03, tangle: float = 0.03):
    """断头铡刀：均线缠绕（MA5/10/20 挤在 tangle 带内）后，一根大阴线同时跌破 MA5/10/20/55。

    课程口径："震荡很久、均线缠绕，突然一根大阴线跌破所有均线" —— 多空平衡后选方向。
    """
    out = []
    chg = df["close"].pct_change()
    for i in range(1, len(df)):
        if chg.iloc[i] >= -drop:
            continue
        row, prev = df.iloc[i], df.iloc[i - 1]
        if any(pd.isna(row[f"ma{n}"]) for n in (5, 10, 20, 55)):
            continue
        mas = [row["ma5"], row["ma10"], row["ma20"]]
        if (max(mas) - min(mas)) / min(mas) > tangle:      # 必须先缠绕
            continue
        if not all(row["close"] < row[f"ma{n}"] for n in (5, 10, 20, 55)):
            continue
        if all(prev["close"] > prev[f"ma{n}"] for n in (5, 10, 20)):   # 之前还在均线上
            out.append(i)
    return out


# ----------------------------------------------------------------------
# 统计
# ----------------------------------------------------------------------
def stats(df: pd.DataFrame, idxs, label: str, direction: int = 1) -> list:
    rows = []
    valid = [i for i in idxs if 0 <= i < len(df)]
    for h in HORIZONS:
        col = f"fwd{h}"
        vals = df[col].iloc[valid].dropna().values if valid else np.array([])
        base = df[col].dropna().values
        if len(vals) == 0:
            rows.append(dict(事件=label, 周期=f"d{h}", n=0))
            continue
        hit = float((vals > 0).mean()) if direction > 0 else float((vals < 0).mean())
        base_hit = float((base > 0).mean()) if direction > 0 else float((base < 0).mean())
        # 置换检验：从全样本里重复抽同样数量，看差值分布
        rng = np.random.default_rng(42)
        diffs = np.array([
            (rng.choice(base, size=len(vals), replace=True) > 0).mean() if direction > 0
            else (rng.choice(base, size=len(vals), replace=True) < 0).mean()
            for _ in range(2000)
        ]) - base_hit
        p = float((np.abs(diffs) >= abs(hit - base_hit)).mean())
        rows.append(dict(
            事件=label, 周期=f"d{h}", n=len(vals),
            胜率=round(hit, 3), 基准胜率=round(base_hit, 3),
            超额=round(hit - base_hit, 3), 置换p=round(p, 3),
            均值=round(float(vals.mean()), 4),
            中位=round(float(np.median(vals)), 4),
        ))
    return rows


def era_stats(df: pd.DataFrame, idxs, label: str) -> list:
    rows = []
    dates = df["date"]
    for name, a, b in ERAS:
        mask = (dates >= pd.Timestamp(a)) & (dates <= pd.Timestamp(b))
        sub_idx = [i for i in idxs if mask.iloc[i]]
        vals = df["fwd20"].iloc[sub_idx].dropna().values if sub_idx else np.array([])
        if len(vals) < 3:
            rows.append(dict(事件=label, 年代=name, n=len(vals), d20均值=None, d20胜率=None))
        else:
            rows.append(dict(事件=label, 年代=name, n=len(vals),
                             d20均值=round(float(vals.mean()), 4),
                             d20胜率=round(float((vals > 0).mean()), 3)))
    return rows


# ----------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------
def adaptive_amp(df: pd.DataFrame, w: int = 20, k: float = 1.5,
                 lo: float = 0.06, hi: float = 0.18) -> float:
    """平台振幅阈值按波动率自适应：k × σ_w × √w，夹在 [lo, hi]。

    个股波动远大于指数，固定 8% 会把所有平台都判成"不是平台"（实测立讯/拓普/歌尔 0 个）。
    """
    vol = df["close"].pct_change().rolling(250).std() * (w ** 0.5) * k
    v = float(vol.median()) if vol.notna().any() else 0.10
    return min(hi, max(lo, v))


def run(df: pd.DataFrame, freq: str, out_dir: str, amp: float | None = None):
    w = 3 if freq == "weekly" else 5
    gap = 8 if freq == "weekly" else 20          # 去重间距：避免同一波重复计数
    if amp is None:
        amp = 0.08 if freq == "daily" else 0.10
    s = structures(df, w)
    rows, era_rows = [], []

    # A. 四种结构完成后的表现
    rows += stats(df, dedupe([x["done_at"] for x in s["three"]], gap), f"[A]三段式完成({freq})")
    rows += stats(df, dedupe([x["done_at"] for x in s["five"]], gap), f"[A]五段式完成({freq})")
    era_rows += era_stats(df, dedupe([x["done_at"] for x in s["three"]], gap), f"[A]三段式完成({freq})")

    # 单平台 / 双平台
    bx = boxes(df, w=20 if freq == "daily" else 10,
               amp=amp,
               min_len=10 if freq == "daily" else 6)
    bx_idx = dedupe([b[0] for b in bx], gap)
    rows += stats(df, bx_idx, f"[A]单平台突破({freq})")
    # 双平台：两次突破间隔 < 120 日
    dbx = [bx[i][0] for i in range(1, len(bx)) if bx[i][0] - bx[i - 1][0] < (120 if freq == "daily" else 30)]
    rows += stats(df, dedupe(dbx, gap), f"[A]双平台突破({freq})")
    era_rows += era_stats(df, bx_idx, f"[A]单平台突破({freq})")

    # 回踩不破确认（课程：实战最常见、最可靠的形态）
    pb = dedupe(sig_pullback_breakout(df, bx), gap)
    rows += stats(df, pb, f"[A]回踩不破再上({freq})")
    era_rows += era_stats(df, pb, f"[A]回踩不破再上({freq})")

    # 五段式见顶（从峰值起算，衡量结构完成后的实际回落，与"确认日"分开看）
    five_peak = dedupe([max(0, x["done_at"] - w) for x in s["five"]], gap)
    rows += stats(df, five_peak, f"[A]五段式见顶(峰值起算)({freq})", direction=-1)

    # B. 结构失效：三段式完成后，收盘跌破其 1 浪顶 h1
    broken = []
    for x in s["three"]:
        after = df["close"].iloc[x["done_at"]:].values
        pos = np.where(after < x["h1"])[0]
        if len(pos):
            broken.append(x["done_at"] + int(pos[0]))
    broken = dedupe(broken, gap)
    rows += stats(df, broken, f"[B]上升结构跌破前高/降级({freq})", direction=-1)
    era_rows += era_stats(df, broken, f"[B]上升结构跌破前高/降级({freq})")

    # C. 零轴金叉 vs 低位金叉
    zc = dedupe([i for i, _ in sig_golden_cross(df, near_zero=True)], gap)
    rows += stats(df, zc, f"[C]零轴金叉({freq})")
    era_rows += era_stats(df, zc, f"[C]零轴金叉({freq})")
    # 非零轴（远离 0 轴）金叉作对照
    allc = dedupe([i for i, _ in sig_golden_cross(df, near_zero=False)], gap)
    far = [i for i in allc if i not in set(zc)]
    rows += stats(df, far, f"[C]远离0轴金叉(对照)({freq})")

    # 零轴死叉（对称检验）
    zdc = dedupe(sig_zero_death_cross(df), gap)
    rows += stats(df, zdc, f"[C]零轴死叉({freq})", direction=-1)
    era_rows += era_stats(df, zdc, f"[C]零轴死叉({freq})")

    # D. 底部金叉 + 二次零轴金叉
    bt = dedupe(sig_bottom_then_zero(df), gap)
    rows += stats(df, bt, f"[D]底部金叉+二次零轴金叉({freq})")
    era_rows += era_stats(df, bt, f"[D]底部金叉+二次零轴金叉({freq})")

    # E. 顶背离
    bd = dedupe(sig_bear_divergence(df), gap)
    rows += stats(df, bd, f"[E]顶背离({freq})", direction=-1)
    era_rows += era_stats(df, bd, f"[E]顶背离({freq})")

    # F. 断头铡刀
    gt = dedupe(sig_guillotine(df, drop=0.03 if freq == "daily" else 0.05), gap)
    rows += stats(df, gt, f"[F]断头铡刀({freq})", direction=-1)
    era_rows += era_stats(df, gt, f"[F]断头铡刀({freq})")

    # G. 站上/跌破 55 线
    above = df.index[(df["close"] > df["ma55"]) & (df["close"].shift(1) <= df["ma55"].shift(1))].tolist()
    below = df.index[(df["close"] < df["ma55"]) & (df["close"].shift(1) >= df["ma55"].shift(1))].tolist()
    rows += stats(df, dedupe(above, gap), f"[G]上穿55线({freq})")
    rows += stats(df, dedupe(below, gap), f"[G]下穿55线({freq})", direction=-1)
    rows += stats(df, dedupe(sig_cross_ma(df, 233, True), gap), f"[G]上穿233线({freq})")
    rows += stats(df, dedupe(sig_cross_ma(df, 233, False), gap), f"[G]下穿233线({freq})", direction=-1)

    # T. 六状态：进入"中偏弱"后按持续时间分档
    t_rows, segs = state_duration_tests(df, "中偏弱")
    rows += t_rows

    # H. ST-2 对照：小级别破位，在大级别有/无顶背离时含义是否相反
    bd_all = dedupe(sig_breakdown(df), gap)
    div_ev = sig_bear_divergence(df)
    hot, calm = breakdown_subsets(df, bd_all, div_ev, gap)
    rows += stats(df, hot, f"[H]破位+近期顶背离({freq})", direction=-1)
    rows += stats(df, calm, f"[H]趋势内破位·无背离({freq})")

    # I. 买点侧：底背离 / 下跌五段见底 / 下跌结构反转（破底翻）
    bdiv = dedupe(sig_bull_divergence(df), gap)
    rows += stats(df, bdiv, f"[I]底背离({freq})")
    era_rows += era_stats(df, bdiv, f"[I]底背离({freq})")

    dn5 = structures_down(df, w)
    dn5_low = dedupe([max(0, x["done_at"] - w) for x in dn5], gap)
    rows += stats(df, dn5_low, f"[I]下跌五段见底(低点起算)({freq})")
    era_rows += era_stats(df, dn5_low, f"[I]下跌五段见底(低点起算)({freq})")

    rev = []
    for x in dn5:
        after = df["close"].iloc[x["done_at"]:].values
        pos = np.where(after > x["l1"])[0]
        if len(pos):
            rev.append(x["done_at"] + int(pos[0]))
    rev = dedupe(rev, gap)
    rows += stats(df, rev, f"[I]下跌结构反转(站回前低)({freq})")
    era_rows += era_stats(df, rev, f"[I]下跌结构反转(站回前低)({freq})")
    s["down5"] = dn5

    res = pd.DataFrame(rows)
    era = pd.DataFrame(era_rows)
    os.makedirs(out_dir, exist_ok=True)
    res.to_csv(os.path.join(out_dir, f"sh_structure_{freq}.csv"), index=False, encoding="utf-8-sig")
    era.to_csv(os.path.join(out_dir, f"sh_structure_{freq}_era.csv"), index=False, encoding="utf-8-sig")
    return res, era, s, bx


def add_verdict(res: pd.DataFrame) -> pd.DataFrame:
    """按"方向一致 + 显著性 + 样本量"给每个命题一个判定。

    约定：`超额` 已经按命题方向定义（看涨命题=上涨概率超额；看跌命题=下跌概率超额），
    因此 **超额为正 = 支持命题，为负 = 反向**。不能用绝对值，否则会把反向结果判成支持。
    """
    def v(r):
        n = int(r.get("n") or 0)
        p = r.get("置换p")
        exc = r.get("超额")
        if n < 15:
            return "样本不足"
        if p is None or pd.isna(p) or exc is None or pd.isna(exc):
            return "-"
        if p < 0.05 and exc >= 0.05:
            return "支持"
        if p < 0.05 and exc <= -0.05:
            return "反向"
        if p < 0.15 and exc >= 0.05:
            return "弱支持"
        if p < 0.15 and exc <= -0.05:
            return "弱反向"
        if abs(exc) < 0.02:
            return "不支持"
        return "不显著"
    res = res.copy()
    res["判定"] = res.apply(v, axis=1)
    return res


def as_markdown(res: pd.DataFrame) -> str:
    lines = ["| 事件 | 周期 | n | 胜率 | 基准 | 超额 | 置换p | 均值 | 中位 | 判定 |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    for _, r in res.iterrows():
        if not r.get("n"):
            lines.append(f"| {r['事件']} | {r['周期']} | 0 | - | - | - | - | - | - | 样本不足 |")
            continue
        lines.append("| {事件} | {周期} | {n} | {胜率:.1%} | {基准胜率:.1%} | {超额:+.1%} | "
                     "{置换p:.3f} | {均值:+.2%} | {中位:+.2%} | {判定} |".format(**r))
    return "\n".join(lines)


def as_markdown_era(era: pd.DataFrame) -> str:
    lines = ["| 事件 | 年代 | n | d20均值 | d20胜率 |", "|---|---|---|---|---|"]
    for _, r in era.iterrows():
        if not r.get("n"):
            lines.append(f"| {r['事件']} | {r['年代']} | 0 | - | - |")
            continue
        m = "-" if pd.isna(r["d20均值"]) else f"{r['d20均值']:+.2%}"
        p = "-" if pd.isna(r["d20胜率"]) else f"{r['d20胜率']:.1%}"
        lines.append(f"| {r['事件']} | {r['年代']} | {r['n']} | {m} | {p} |")
    return "\n".join(lines)


def main():
    weekly = "--weekly" in sys.argv
    both = "--both" in sys.argv
    out_dir = os.path.join("results", "backtest_sh")
    parts = []
    freqs = ["daily", "weekly"] if (both or not weekly) else ["weekly"]
    for freq in freqs:
        path = os.path.join("cache", "index", "000001_SH_1w.csv" if freq == "weekly" else "000001_SH_1d.csv")
        df = load(path)
        res, era, s, bx = run(df, freq, out_dir)
        res = add_verdict(res)
        res.to_csv(os.path.join(out_dir, f"sh_structure_{freq}.csv"), index=False, encoding="utf-8-sig")
        parts.append((freq, df, res, era, s, bx))
        print(f"\n===== {freq}  {df['date'].min().date()} ~ {df['date'].max().date()}  {len(df)} 根")
        print(f"  三段式 {len(s['three'])} / 五段式 {len(s['five'])} / 平台突破 {len(bx)}")
        print(as_markdown(res))
        print("\n年代稳定性（d20）:")
        print(as_markdown_era(era))

    # 写报告
    md = ["# 上证指数「结构体系」历史回测\n",
          f"数据：同花顺官方 REST，上证指数 000001.SH，"
          f"日线 {len(parts[0][1])} 根 / 周线若干；分形确认延迟 w 根，事件均按已知时点触发。\n"]
    for freq, df, res, era, s, bx in parts:
        md.append(f"\n## {freq}　{df['date'].min().date()} ~ {df['date'].max().date()}（{len(df)} 根）\n")
        md.append(f"结构计数：三段式 {len(s['three'])}，五段式 {len(s['five'])}，平台突破 {len(bx)}\n")
        md.append("\n### 事件研究（前向收益 vs 无条件基准）\n")
        md.append(as_markdown(res))
        md.append("\n\n### 年代稳定性（20 期后收益）\n")
        md.append(as_markdown_era(era))
        md.append("\n")
    out_md = os.path.join(out_dir, "sh_structure_backtest.md")
    os.makedirs(out_dir, exist_ok=True)
    open(out_md, "w", encoding="utf-8").write("\n".join(md))
    print(f"\n报告已写入 {out_md}")


if __name__ == "__main__":
    main()
