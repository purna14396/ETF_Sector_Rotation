
import yfinance as yf
import pandas as pd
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

    chunks = [
        message[i:i + 4000]
        for i in range(0, len(message), 4000)
    ]

    for chunk in chunks:

        response = requests.post(
            url,
            data={
                "chat_id": chat_id,
                "text": f"<pre>{chunk}</pre>",
                "parse_mode": "HTML"
            },
            timeout=30
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            raise RuntimeError("Telegram message delivery failed.")


# ==========================================================
# 2. STRATEGY SETTINGS
# ==========================================================

TOP_N = 2

BENCHMARK_TICKER = "NIFTYBEES.NS"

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


if BENCHMARK_TICKER not in raw_data.columns:
    raise ValueError("NIFTYBEES data unavailable.")


# ==========================================================
# 4. MARKET SIGNAL CALCULATION
# ==========================================================

benchmark = raw_data[BENCHMARK_TICKER].dropna()

if len(benchmark) < 200:
    raise ValueError("Insufficient NIFTYBEES data for 200 DMA.")


signal_date = benchmark.index[-1]

bench_close = float(benchmark.loc[signal_date])

bench_sma200 = float(
    benchmark.rolling(200).mean().loc[signal_date]
)

if pd.isna(bench_sma200):
    raise ValueError("200 DMA is not available.")


# ==========================================================
# 5. MARKET REGIME
# ==========================================================

is_risk_on = bench_close > bench_sma200


# ==========================================================
# 6. ETF MOMENTUM CALCULATION
# ==========================================================

ranking_rows = []

for ticker in ETF_UNIVERSE:

    if ticker not in raw_data.columns:

        print(f"WARNING: {ticker} data unavailable.")

        continue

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

    raise ValueError("Not enough ETFs with valid momentum data.")


df_rank = pd.DataFrame(ranking_rows)

df_rank = df_rank.sort_values(
    by="Score",
    ascending=False
).reset_index(drop=True)

df_rank.index += 1


# ==========================================================
# 7. REPORT HEADER - MARKET CONDITION
# ==========================================================

print("\n" + "_" * 30)
print("\n")

print("ETF SECTOR ROTATION - WEEKLY REPORT")

print("_" * 30)
print("\n")

print(
    f"Signal Date              : "
    f"{signal_date.strftime('%Y-%m-%d')}"
)

print(f"Benchmark                : {BENCHMARK_TICKER}")

print(f"NIFTYBEES Close          : Rs. {bench_close:,.2f}")

print(f"NIFTYBEES 200 DMA        : Rs. {bench_sma200:,.2f}")

print("_" * 30)

print("\n")

if is_risk_on:

    print("MARKET REGIME            : RISK ON")

    print("ACTION                   : INVEST IN TOP 2 ETFs")

else:

    print("MARKET REGIME            : RISK OFF")

    print("ACTION                   : EXIT ETFs AND MOVE TO SLICE")


print("_" * 30)


# ==========================================================
# 8. COMPLETE ETF MOMENTUM RANKING
# ==========================================================

print("\nSECTOR MOMENTUM RANKING\n")

display_rank = df_rank[
    [
        "ETF",
        "Sector"
    ]
].copy()

print("+------+----------------+------------------+")
print("| Rank | ETF            | Sector           |")
print("+------+----------------+------------------+")

for rank, row in display_rank.iterrows():

    print(
        f"| {rank:<4} | "
        f"{row['ETF']:<14} | "
        f"{row['Sector']:<16} |"
    )

print("+------+----------------+------------------+")


# ==========================================================
# 9. WEEKLY SECTOR ROTATION SUMMARY
# ==========================================================

print("\n" + "_" * 30)
print("\n")


print("WEEKLY SECTOR ROTATION SUMMARY")

print("_" * 30)


if is_risk_on:

    top_picks = df_rank.head(TOP_N)

    print("\nTOP 2 SELECTED ETFs\n")

    for position, (_, row) in enumerate(
        top_picks.iterrows(), start=1
    ):

        print(
            f"{position}. {row['ETF']} ({row['Sector']})"
        )

        print(
            f"   Momentum Score : {row['Score']:.2f}%"
        )

        print(
            f"   Latest Price   : Rs. {row['Last_Close']:,.2f}"
        )

        print()

else:

    print("\nMARKET IS IN RISK OFF CONDITION.")

    print("No sector ETFs are selected.")

    print("Capital should remain in Slice savings.")

    print()


# ==========================================================
# 10. STRATEGY RULES
# ==========================================================

print("_" * 30)

print("\nWEEKLY REPORT COMPLETED.")


# ==========================================================
# 11. SEND REPORT TO TELEGRAM
# ==========================================================

sys.stdout.flush()

telegram_report = report_buffer.getvalue()

send_telegram_report(telegram_report)

print("Telegram report sent successfully!")
