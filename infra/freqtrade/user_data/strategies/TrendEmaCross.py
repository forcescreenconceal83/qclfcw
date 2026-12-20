# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Strategie tendance : croisement EMA rapide / lente avec filtre EMA 200. Dry-run uniquement."""

from __future__ import annotations

import talib.abstract as ta
from freqtrade.strategy import IntParameter, IStrategy
from pandas import DataFrame


class TrendEmaCross(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    process_only_new_candles = True
    startup_candle_count = 220

    minimal_roi = {"0": 10}
    stoploss = -0.08
    trailing_stop = True
    trailing_stop_positive = 0.03
    trailing_stop_positive_offset = 0.06
    trailing_only_offset_is_reached = True

    fast = IntParameter(8, 30, default=12, space="buy")
    slow = IntParameter(30, 80, default=40, space="buy")
    trend = IntParameter(100, 250, default=200, space="buy")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        for n in range(self.fast.low, self.fast.high + 1):
            dataframe[f"ema_{n}"] = ta.EMA(dataframe, timeperiod=n)
        for n in range(self.slow.low, self.slow.high + 1):
            dataframe[f"ema_{n}"] = ta.EMA(dataframe, timeperiod=n)
        for n in range(self.trend.low, self.trend.high + 1, 10):
            dataframe[f"ema_{n}"] = ta.EMA(dataframe, timeperiod=n)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        dataframe["atr"] = ta.ATR(dataframe, timeperiod=14)
        return dataframe

    def _trend_col(self) -> str:
        n = int(round(self.trend.value / 10) * 10)
        return f"ema_{n}"

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        fast = dataframe[f"ema_{self.fast.value}"]
        slow = dataframe[f"ema_{self.slow.value}"]
        trend = dataframe[self._trend_col()]
        cross_up = (fast > slow) & (fast.shift(1) <= slow.shift(1))
        dataframe.loc[cross_up & (dataframe["close"] > trend), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        fast = dataframe[f"ema_{self.fast.value}"]
        slow = dataframe[f"ema_{self.slow.value}"]
        cross_down = (fast < slow) & (fast.shift(1) >= slow.shift(1))
        dataframe.loc[cross_down, "exit_long"] = 1
        return dataframe
