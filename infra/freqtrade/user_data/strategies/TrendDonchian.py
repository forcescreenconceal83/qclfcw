# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Strategie tendance : cassure du canal de Donchian. Dry-run uniquement."""

from __future__ import annotations

import talib.abstract as ta
from freqtrade.strategy import IntParameter, IStrategy
from pandas import DataFrame


class TrendDonchian(IStrategy):
    INTERFACE_VERSION = 3
    timeframe = "1h"
    can_short = False
    process_only_new_candles = True
    startup_candle_count = 250

    minimal_roi = {"0": 10}
    stoploss = -0.10
    trailing_stop = False

    entry_len = IntParameter(20, 120, default=55, space="buy")
    exit_len = IntParameter(10, 60, default=20, space="sell")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        for n in range(self.entry_len.low, self.entry_len.high + 1, 5):
            dataframe[f"dc_high_{n}"] = dataframe["high"].rolling(n).max().shift(1)
        for n in range(self.exit_len.low, self.exit_len.high + 1, 5):
            dataframe[f"dc_low_{n}"] = dataframe["low"].rolling(n).min().shift(1)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        return dataframe

    @staticmethod
    def _round5(v: int) -> int:
        return int(round(v / 5) * 5)

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        col = f"dc_high_{self._round5(self.entry_len.value)}"
        breakout = dataframe["close"] > dataframe[col]
        dataframe.loc[breakout & (dataframe["close"] > dataframe["ema_200"]), "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        col = f"dc_low_{self._round5(self.exit_len.value)}"
        dataframe.loc[dataframe["close"] < dataframe[col], "exit_long"] = 1
        return dataframe
