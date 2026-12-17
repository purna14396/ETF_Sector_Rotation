
import yfinance as yf
import pandas as pd
import numpy as np
import os
import sys
import io
import requests

# ==========================================================
# 1. TELEGRAM REPORT SETUP
# ==========================================================

report_buffer = io.StringIO()


class TelegramTee:

    def __init__(self, console, buffer):
        self.console = console
        self.buffer = buffer

    def write(self, text):
        self.console.write(text)
        self.buffer.write(text)

    def flush(self):
        self.console.flush()
        self.buffer.flush()


sys.stdout = TelegramTee(sys.__stdout__, report_buffer)


def send_telegram_report(message):

    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID")

    if not token:
        raise ValueError("TELEGRAM_BOT_TOKEN secret is missing.")

    if not chat_id:
        raise ValueError("TELEGRAM_CHAT_ID secret is missing.")

    if not message.strip():
        raise ValueError("Telegram report is empty.")

    url = f"https://api.telegram.org/bot{token}/sendMessage"

    # Telegram message limit: 4096 characters.
    # Keep each message below the limit.
    chunks = [
        message[i:i + 4000]
        for i in range(0, len(message), 4000)
    ]

    for chunk in chunks:

        response = requests.post(
            url,
            data={
                "chat_id": chat_id,
                "text": chunk
            },
            timeout=30
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            raise RuntimeError("Telegram message delivery failed.")


# ==========================================================
# 2. LIVE STRATEGY SETTINGS
# ==========================================================

CURRENT_CAPITAL = 100000.0

TOP_N = 2

BENCHMARK_TICKER = "NIFTYBEES.NS"

TXN_COST_PCT = 0.0015

# Enter your existing ETF holdings here.
# Example:
# CURRENT_HOLDINGS = {
#     "BANKBEES.NS": 20,
#     "GOLDBEES.NS": 15
# }

CURRENT_HOLDINGS = {}

# ETF universe

ETF_UNIVERSE = [
    "BANKBEES.NS",
    "ITBEES.NS",
    "PHARMABEES.NS",
    "AUTOBEES.NS",
    "CONSUMBEES.NS",
    "INFRABEES.NS",
    "PSUBNKBEES.NS",
    "METALIETF.NS",
    "GOLDBEES.NS",
    "SILVERBEES.NS"
]

ETF_NAMES = {

    "BANKBEES.NS": "Banking",
    "ITBEES.NS": "IT",
    "PHARMABEES.NS": "Pharma",
    "AUTOBEES.NS": "Auto",
    "CONSUMBEES.NS": "Consumption",
    "INFRABEES.NS": "Infrastructure",
    "PSUBNKBEES.NS": "PSU Banks",
    "METALIETF.NS": "Metal",
    "GOLDBEES.NS": "Gold",
    "SILVERBEES.NS": "Silver"

}


# ==========================================================
# 3. DOWNLOAD HISTORICAL DATA
# ==========================================================

all_tickers = ETF_UNIVERSE + [BENCHMARK_TICKER]

print("Downloading latest ETF market data...")

downloaded = yf.download(
    all_tickers,
    period="500d",
    auto_adjust=True,
    progress=False,
    group_by="column",
    threads=True
)

if downloaded.empty:
    raise ValueError("No market data downloaded.")


# Handle yfinance MultiIndex columns

if isinstance(downloaded.columns, pd.MultiIndex):

    if "Close" in downloaded.columns.get_level_values(0):

        raw_data = downloaded["Close"].copy()

    elif "Close" in downloaded.columns.get_level_values(1):

        raw_data = downloaded.xs(
            "Close",
            axis=1,
            level=1
        ).copy()

    else:

        raise ValueError("Close prices not found.")

else:

    raw_data = downloaded[["Close"]].copy()

    raw_data.columns = [all_tickers[0]]


raw_data = raw_data.sort_index()

raw_data = raw_data[
    ~raw_data.index.duplicated(keep="last")
]


# Check benchmark availability

if BENCHMARK_TICKER not in raw_data.columns:
    raise ValueError("NIFTYBEES data unavailable.")


# ==========================================================
# 4. MARKET SIGNAL CALCULATION
# ==========================================================

benchmark = raw_data[BENCHMARK_TICKER].dropna()

if len(benchmark) < 200:
    raise ValueError("Insufficient NIFTYBEES data for 200 DMA.")


# Latest available benchmark trading session

signal_date = benchmark.index[-1]

bench_close = float(benchmark.loc[signal_date])

bench_sma200 = float(
    benchmark.rolling(200).mean().loc[signal_date]
)

if pd.isna(bench_sma200):
    raise ValueError("200 DMA is not available.")


# ==========================================================
# 5. MARKET REGIME FILTER
# ==========================================================

is_risk_on = bench_close > bench_sma200


# ==========================================================
# 6. CALCULATE ETF MOMENTUM
# ==========================================================

ranking_rows = []

for ticker in ETF_UNIVERSE:

    if ticker not in raw_data.columns:

        print(f"WARNING: {ticker} data unavailable.")

        continue

    # Use data available on benchmark signal date

    series = raw_data.loc[:signal_date, ticker].dropna()

    if len(series) < 253:

        print(f"Skipping {ticker}: insufficient history.")

        continue

    latest_close = float(series.iloc[-1])

    r3m = (latest_close / series.iloc[-64]) - 1

    r6m = (latest_close / series.iloc[-127]) - 1

    r12m = (latest_close / series.iloc[-253]) - 1

    score = (
        0.50 * r3m +
        0.30 * r6m +
        0.20 * r12m
    )

    ranking_rows.append({

        "ETF": ticker.replace(".NS", ""),

        "Ticker": ticker,

        "Sector": ETF_NAMES.get(ticker, ticker),

        "Last_Close": latest_close,

        "3M_%": r3m * 100,

        "6M_%": r6m * 100,

        "12M_%": r12m * 100,

        "Score": score * 100

    })


if len(ranking_rows) < TOP_N:

    raise ValueError(
        "Not enough ETFs with valid momentum data."
    )


df_rank = pd.DataFrame(ranking_rows)

df_rank = df_rank.sort_values(
    by="Score",
    ascending=False
).reset_index(drop=True)

df_rank.index += 1


# ==========================================================
# 7. PRINT MARKET CONDITION
# ==========================================================

print("\n" + "=" * 75)

print("ETF SECTOR ROTATION - LIVE RECOMMENDATION")

print("=" * 75)

print(
    f"Signal Date              : "
    f"{signal_date.strftime('%Y-%m-%d')}"
)

print(f"Benchmark                : {BENCHMARK_TICKER}")

print(f"NIFTYBEES Close           : Rs. {bench_close:,.2f}")

print(f"NIFTYBEES 200 DMA         : Rs. {bench_sma200:,.2f}")

print("-" * 75)


if is_risk_on:

    print("MARKET REGIME            : RISK ON")

    print("ACTION                   : INVEST IN TOP 2 ETFs")

else:

    print("MARKET REGIME            : RISK OFF")

    print("ACTION                   : EXIT ETFs AND MOVE TO SLICE")


print("=" * 75)


# ==========================================================
# 8. COMPLETE ETF MOMENTUM LEADERBOARD
# ==========================================================

print("\nSECTOR MOMENTUM RANKING")

display_rank = df_rank[
    [
        "ETF",
        "Sector",
        "Last_Close",
        "3M_%",
        "6M_%",
        "12M_%",
        "Score"
    ]
].copy()

display_rank = display_rank.round(2)

print(display_rank.to_string())


# ==========================================================
# 9. GENERATE BUY / SELL RECOMMENDATIONS
# ==========================================================

print("\n" + "=" * 75)

print("RECOMMENDED ACTION PLAN")

print("=" * 75)

print(f"Total Portfolio Capital: Rs. {CURRENT_CAPITAL:,.2f}")


if is_risk_on:

    top_picks = df_rank.head(TOP_N)

    allocation = CURRENT_CAPITAL / TOP_N

    selected_tickers = top_picks["Ticker"].tolist()

    print("\nRISK ON - TOP 2 ETF ALLOCATION")

    print("-" * 75)


    # Exit existing ETFs outside the top 2

    for ticker, current_qty in CURRENT_HOLDINGS.items():

        if ticker not in selected_tickers and current_qty > 0:

            if ticker in raw_data.columns:

                price_series = raw_data.loc[
                    :signal_date, ticker
                ].dropna()

                if not price_series.empty:

                    price = float(price_series.iloc[-1])

                    print(
                        f"SELL  {ticker.replace('.NS', ''):<12} "
                        f"| Qty: {current_qty} "
                        f"| Est. Value: "
                        f"Rs. {current_qty * price:,.2f}"
                    )

                else:

                    print(
                        f"WARNING: Cannot calculate sell value "
                        f"for {ticker}."
                    )

            else:

                print(
                    f"WARNING: Price data unavailable for {ticker}."
                )


    print("\nTARGET ETF POSITIONS")

    print("-" * 75)


    for _, row in top_picks.iterrows():

        ticker = row["Ticker"]

        price = float(row["Last_Close"])

        current_qty = CURRENT_HOLDINGS.get(ticker, 0)

        # Allow for estimated transaction cost

        target_qty = int(
            allocation * (1 - TXN_COST_PCT) // price
        )

        difference = target_qty - current_qty

        target_value = target_qty * price

        print(f"\nETF       : {row['ETF']} ({row['Sector']})")

        print(f"Momentum  : {row['Score']:.2f}%")

        print(f"Price     : Rs. {price:,.2f}")

        print(f"Allocation: Rs. {allocation:,.2f}")

        print(f"Target Qty: {target_qty}")

        print(f"Target Value: Rs. {target_value:,.2f}")


        if difference > 0:

            print(
                f"BUY       : {difference} additional shares"
            )

        elif difference < 0:

            print(
                f"SELL      : {abs(difference)} shares to rebalance"
            )

        else:

            print(
                "ACTION    : HOLD - Target quantity already reached"
            )


    print("\nRemaining capital should be kept as trading cash.")


else:

    print("\nRISK OFF - EXIT ALL SECTOR ETF POSITIONS")

    print("-" * 75)


    if CURRENT_HOLDINGS:

        for ticker, quantity in CURRENT_HOLDINGS.items():

            if quantity > 0:

                if ticker in raw_data.columns:

                    series = raw_data.loc[
                        :signal_date, ticker
                    ].dropna()

                    if not series.empty:

                        price = float(series.iloc[-1])

                        print(
                            f"SELL {ticker.replace('.NS', ''):<12} "
                            f"| Qty: {quantity} "
                            f"| Estimated Value: "
                            f"Rs. {quantity * price:,.2f}"
                        )

                    else:

                        print(
                            f"WARNING: Price unavailable for {ticker}."
                        )

                else:

                    print(
                        f"WARNING: Data unavailable for {ticker}."
                    )

    else:

        print("No existing ETF holdings supplied.")


    print("\nSLICE SAVINGS INSTRUCTION")

    print("Park available portfolio capital in Slice.")

    print(f"Reference Capital: Rs. {CURRENT_CAPITAL:,.2f}")

    print(
        "Do not buy sector ETFs while the market is below 200 DMA."
    )


print("\n" + "=" * 75)


# ==========================================================
# 10. STRATEGY RULES REMINDER
# ==========================================================

print("STRATEGY RULES")

print("1. Use NIFTYBEES 200 DMA as the market filter.")

print("2. When Risk ON, select the top 2 momentum ETFs.")

print("3. Allocate 50% to each selected ETF.")

print("4. Rebalance only once per month.")

print("5. When Risk OFF, exit sector ETFs and park funds in Slice.")

print("6. Use completed market data; execute orders in the next session.")

print("=" * 75)

print("\nLIVE RECOMMENDATION COMPLETED.")


# ==========================================================
# 11. SEND COMPLETE REPORT TO TELEGRAM
# ==========================================================

sys.stdout.flush()

telegram_report = report_buffer.getvalue()

send_telegram_report(telegram_report)

print("Telegram report sent successfully!")
