import pandas as pd
import yfinance as yf
import streamlit as st

NIFTY_50_TICKERS = [
    "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS", "ICICIBANK.NS", "BHARTIARTL.NS",
    "INFY.NS", "SBIN.NS", "LTIM.NS", "ITC.NS", "HINDUNILVR.NS",
    "LT.NS", "BAJFINANCE.NS", "HCLTECH.NS", "MARUTI.NS", "SUNPHARMA.NS",
    "ADANIENT.NS", "KOTAKBANK.NS", "TITAN.NS", "ONGC.NS", "TATAMOTORS.NS",
    "NTPC.NS", "AXISBANK.NS", "ADANIPORTS.NS", "ULTRACEMCO.NS", "M&M.NS",
    "POWERGRID.NS", "BAJAJFINSV.NS", "WIPRO.NS", "COALINDIA.NS", "NESTLEIND.NS",
    "JSWSTEEL.NS", "TATASTEEL.NS", "ASIANPAINT.NS", "GRASIM.NS", "INDUSINDBK.NS",
    "HINDALCO.NS", "SBILIFE.NS", "TECHM.NS", "BEL.NS", "TRENT.NS",
    "HDFCLIFE.NS", "DRREDDY.NS", "CIPLA.NS", "BAJAJ-AUTO.NS", "BRITANNIA.NS",
    "APOLLOHOSP.NS", "EICHERMOT.NS", "HEROMOTOCO.NS", "DIVISLAB.NS", "SHRIRAMFIN.NS"
]

@st.cache_data(ttl=300)
def scan_nifty50_daily_and_weekly() -> tuple[pd.DataFrame, int, int]:
    """Scans all 50 Nifty stocks for Today's Intraday & Current Week momentum."""
    data = yf.download(NIFTY_50_TICKERS, period="1mo", interval="1d", group_by="ticker", progress=False)
    rows = []
    advancers, decliners = 0, 0

    for ticker in NIFTY_50_TICKERS:
        try:
            df = data[ticker].dropna()
            if len(df) < 6:
                continue

            curr_close = float(df["Close"].iloc[-1])
            prev_close = float(df["Close"].iloc[-2])
            week_ago_close = float(df["Close"].iloc[-6])  # 5 trading days ago

            day_pct = round(((curr_close - prev_close) / prev_close) * 100, 2)
            week_pct = round(((curr_close - week_ago_close) / week_ago_close) * 100, 2)

            if day_pct >= 0:
                advancers += 1
            else:
                decliners += 1

            # 14-Day RSI
            delta = df["Close"].diff()
            gain = delta.clip(lower=0).rolling(14).mean().iloc[-1]
            loss = (-delta.clip(upper=0)).rolling(14).mean().iloc[-1]
            rsi = round(100 - (100 / (1 + (gain / loss))), 1) if loss > 0 else 50.0

            # Actionable Tag
            if day_pct > 1.0 and week_pct > 2.0 and 55 <= rsi <= 72:
                signal = "STRONG BUY (Intraday + Weekly)"
            elif day_pct > 0.5 and 50 <= rsi <= 70:
                signal = "BUY (Intraday Momentum)"
            elif day_pct < -1.0 and week_pct < -2.0 and 28 <= rsi <= 45:
                signal = "SELL / SHORT (Weakness)"
            else:
                signal = "WATCH / NEUTRAL"

            rows.append({
                "Stock": ticker.replace(".NS", ""),
                "LTP (₹)": round(curr_close, 2),
                "Today %": day_pct,
                "This Week %": week_pct,
                "RSI (14)": rsi,
                "Suggested Action": signal,
                "Target (+2%)": round(curr_close * 1.02, 2),
                "Stop Loss (-1%)": round(curr_close * 0.99, 2),
            })
        except Exception:
            continue

    result_df = pd.DataFrame(rows)
    if not result_df.empty:
        result_df = result_df.sort_values(by=["Today %", "This Week %"], ascending=False)
    return result_df, advancers, decliners
