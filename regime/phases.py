# -*- coding: utf-8 -*-
"""大盘阶段——判定层：七个阶段的可解释规则。

规则按优先级从上往下匹配（第一个命中的生效），全部只用收盘后可见的 trailing 特征：
    趋势   ret20（上证 20 日涨跌）、above60（是否站上 60 日线）
    风格   rs20（国证2000 20 日收益 − 沪深300 20 日收益，正=小票强）
    量能   amt_ratio（两市成交额 / 60 日均额）、amt_pct（近一年分位）
    分化   disp20_pct（七只宽基 20 日收益的横截面标准差，近一年分位）
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# 阶段定义：代码 → (中文名, 一句话定义, 典型特征, 操作含义)
PHASES = {
    "short": dict(
        name="短线活跃",
        desc="题材/小票主导，指数不动但个股赚钱效应强",
        features=[
            "国证2000 跑赢沪深300（rs20 ≥ +2%）",
            "成交额不低于 60 日均额（amt_ratio ≥ 0.95）",
            "上证 20 日跌幅不超过 2%",
            "涨停家数多、连板高度抬升（本地涨停池可验证，回测期用 rs20 代理）",
        ],
        action="做题材/小票，跟随主线龙头；指数弱不代表没钱赚",
    ),
    "large": dict(
        name="大票活跃",
        desc="权重蓝筹主导，指数被大市值拉起，小票不跟",
        features=[
            "沪深300 跑赢国证2000（rs20 ≤ -2%）",
            "沪深300 自身 20 日为正（large20 > 0）",
            "成交额向权重集中，中小票赚钱效应弱",
        ],
        action="做大票/宽基，减少题材追高；短线胜率下降",
    ),
    "rotation": dict(
        name="轮动活跃",
        desc="没有单一主线，板块快速轮动，指数偏横盘",
        features=[
            "大小盘强弱不明显（|rs20| < 2%）",
            "七只宽基 20 日收益离散度处于近一年高位（disp20_pct ≥ 0.5）",
            "成交额正常或偏放（amt_ratio ≥ 0.9）",
            "上证 20 日涨跌在 ±4% 内",
        ],
        action="降低持股周期，做低位补涨；不追高、不重仓单一方向",
    ),
    "rally": dict(
        name="普涨",
        desc="系统性上涨，大小票同涨，量能放大",
        features=[
            "上证 20 日涨幅 ≥ +3%",
            "大小盘强弱接近（|rs20| < 2.5%）",
            "成交额 ≥ 60 日均额（amt_ratio ≥ 1.0）",
        ],
        action="顺势持有，宽基/主线都能赚；注意拥挤度拐点",
    ),
    "quiet": dict(
        name="缩量震荡",
        desc="地量整理，方向不明，存量博弈",
        features=[
            "成交额明显低于 60 日均额（amt_ratio < 0.85）",
            "上证 20 日涨跌在 ±2% 内",
        ],
        action="降仓等待，只做确定性最高的低吸；避免频繁交易",
    ),
    "off": dict(
        name="退潮下跌",
        desc="风险释放段，指数下跌、赚钱效应消失",
        features=[
            "上证 20 日跌幅 ≥ 3%，或 跌破 60 日线且 20 日为负",
            "跌停/炸板增多、连板高度压缩（涨停池可验证）",
        ],
        action="控仓/空仓，等情绪冰点后的修复，不接下跌中的反弹",
    ),
    "neutral": dict(
        name="震荡",
        desc="不上不下的过渡态，特征不极端",
        features=["以上条件都不满足", "趋势/风格/量能都处在中性区间"],
        action="按个股结构做，指数层面不提供方向",
    ),
}

ORDER = ["off", "short", "large", "rally", "rotation", "quiet", "neutral"]

# 规则阈值（集中在这里，便于调参）
TH = dict(off_ret20=-3.0, off_weak_ret20=-1.0,
          short_rs20=2.0, short_amt=0.95, short_ret20=-2.0,
          large_rs20=-2.0,
          rally_ret20=3.0, rally_rs=2.5, rally_amt=1.0,
          rot_rs=2.0, rot_disp=0.5, rot_amt=0.9, rot_ret=4.0,
          quiet_amt=0.85, quiet_ret=2.0)


def classify_row(r: pd.Series) -> str:
    """单日判定（r 是 features.build 的一行）。"""
    ret20 = float(r["ret20"])
    rs20 = float(r["rs20"])
    amt = float(r["amt_ratio"])
    disp = float(r["disp20_pct"])
    above60 = int(r["above60"])

    if ret20 <= TH["off_ret20"] or (above60 == 0 and ret20 <= TH["off_weak_ret20"]):
        return "off"
    if rs20 >= TH["short_rs20"] and amt >= TH["short_amt"] and ret20 > TH["short_ret20"]:
        return "short"
    if rs20 <= TH["large_rs20"] and float(r["large20"]) > 0:
        return "large"
    if (ret20 >= TH["rally_ret20"] and abs(rs20) < TH["rally_rs"]
            and amt >= TH["rally_amt"]):
        return "rally"
    if (abs(rs20) < TH["rot_rs"] and disp >= TH["rot_disp"]
            and amt >= TH["rot_amt"] and abs(ret20) <= TH["rot_ret"]):
        return "rotation"
    if amt < TH["quiet_amt"] and abs(ret20) < TH["quiet_ret"]:
        return "quiet"
    return "neutral"


def classify(f: pd.DataFrame, smooth: int = 3) -> pd.Series:
    """整段打标。

    smooth：阶段最短持续天数。原始逐日判定会来回抖动（一天一个标签），
    这里把短于 smooth 天的片段并入前一个阶段，降低换手（实盘也更好执行）。
    """
    raw = f.apply(classify_row, axis=1)
    if not smooth or smooth <= 1:
        return raw.rename("phase")
    vals = raw.values.copy()
    for _ in range(2):
        i = 0
        while i < len(vals):
            j = i
            while j < len(vals) and vals[j] == vals[i]:
                j += 1
            if j - i < smooth and i > 0:
                vals[i:j] = vals[i - 1]
            i = j
    return pd.Series(vals, index=raw.index, name="phase")


def explain(r: pd.Series) -> dict:
    """给人看的判定依据。"""
    ph = classify_row(r)
    return dict(
        phase=ph, name=PHASES[ph]["name"],
        ret20=round(float(r["ret20"]), 2), rs20=round(float(r["rs20"]), 2),
        large20=round(float(r["large20"]), 2),
        amt_ratio=round(float(r["amt_ratio"]), 2),
        amt_pct=round(float(r["amt_pct"]), 2) if r["amt_pct"] == r["amt_pct"] else None,
        disp20_pct=round(float(r["disp20_pct"]), 2),
        gv20=round(float(r["gv20"]), 2),
        above20=int(r["above20"]), above60=int(r["above60"]),
        vol20=round(float(r["vol20"]), 2),
    )


if __name__ == "__main__":
    from . import features
    f = features.build(first_year=2023)
    ph = classify(f)
    print(ph.value_counts().rename(index=lambda k: PHASES[k]["name"]).to_string())
    print("\n最近 10 天：")
    print(ph.tail(10).rename(index=lambda k: PHASES[k]["name"]).to_string())
