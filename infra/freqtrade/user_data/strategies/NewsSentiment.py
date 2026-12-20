# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Strategie tendance + news : un score de sentiment quotidien par paire est injecte comme
indicateur externe depuis user_data/data/sentiment.csv (colonnes : date, pair, score in [-1, 1]).

Le fichier est produit par l'agent de veille du control plane (phase 6). Freqtrade n'appelle
jamais un LLM : le score est une donnee comme une autre, la regle reste mecanique.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import talib.abstract as ta
from freqtrade.strategy import DecimalParameter, IntParameter, IStrategy
from pandas import DataFrame

SENTIMENT_FILE = Path(__file__).resolve().parents[1] / "data" / "sentiment.csv"


def load_sentiment(pair: str) -> pd.DataFrame:
    if not SENTIMENT_FILE.exists():
        return pd.DataFrame(columns=["date", "sentiment"])
    df = pd.read_csv(SENTIMENT_FILE)
    df = df[df["pair"] == pair][["date", "score"]].rename(columns={"score": "sentiment"})
    df["date"] = pd.to_datetime(df["date"], utc=True)
    return df.sort_values("date")


class NewsSentiment(IStrategy):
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
    min_sentiment = DecimalParameter(-0.5, 0.8, default=0.2, decimals=1, space="buy")
    exit_sentiment = DecimalParameter(-0.9, 0.0, default=-0.4, decimals=1, space="sell")

    def populate_indicators(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        for n in range(self.fast.low, self.fast.high + 1):
            dataframe[f"ema_{n}"] = ta.EMA(dataframe, timeperiod=n)
        for n in range(self.slow.low, self.slow.high + 1):
            dataframe[f"ema_{n}"] = ta.EMA(dataframe, timeperiod=n)
        dataframe["ema_200"] = ta.EMA(dataframe, timeperiod=200)
        sent = load_sentiment(metadata["pair"])
        if sent.empty:
            dataframe["sentiment"] = 0.0
        else:
            # score du jour precedent (connu au moment de la bougie), pas de look-ahead
            merged = pd.merge_asof(
                dataframe[["date"]].sort_values("date"),
                sent,
                on="date",
                direction="backward",
                allow_exact_matches=False,
            )
            dataframe["sentiment"] = merged["sentiment"].fillna(0.0).to_numpy()
        return dataframe

    def populate_entry_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        fast = dataframe[f"ema_{self.fast.value}"]
        slow = dataframe[f"ema_{self.slow.value}"]
        cross_up = (fast > slow) & (fast.shift(1) <= slow.shift(1))
        ok = (
            cross_up
            & (dataframe["close"] > dataframe["ema_200"])
            & (dataframe["sentiment"] >= float(self.min_sentiment.value))
        )
        dataframe.loc[ok, "enter_long"] = 1
        return dataframe

    def populate_exit_trend(self, dataframe: DataFrame, metadata: dict) -> DataFrame:
        fast = dataframe[f"ema_{self.fast.value}"]
        slow = dataframe[f"ema_{self.slow.value}"]
        cross_down = (fast < slow) & (fast.shift(1) >= slow.shift(1))
        bad_news = dataframe["sentiment"] <= float(self.exit_sentiment.value)
        dataframe.loc[cross_down | bad_news, "exit_long"] = 1
        return dataframe
