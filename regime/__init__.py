# -*- coding: utf-8 -*-
"""大盘阶段（regime）：判断当前处在「短线活跃 / 大票活跃 / 轮动活跃 / 普涨 / 缩量 / 退潮」。

与 kaiyuan/（超短线）、strategy/（低位、主升浪等）平级的独立模块：
它不选股，只回答「今天大盘是哪种钱在赚」，为其它策略提供环境开关。

用法
  python -m regime.run                # 今日判定
  python -m regime.run --date=2026-11-27
  python -m regime.run --days=10      # 最近 10 天
  python -m regime.backtest           # 过去三年回测
"""
from .phases import PHASES, ORDER, classify, classify_row, explain
from . import features, data  # noqa: F401

__all__ = ["PHASES", "ORDER", "classify", "classify_row", "explain", "features", "data"]
