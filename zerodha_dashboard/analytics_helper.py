import os
import glob
import calendar
import pandas as pd
import yfinance as yf
import streamlit as st
from datetime import datetime, date
from zoneinfo import ZoneInfo
import config

IST = ZoneInfo("Asia/Kolkata")
JOURNAL_DIR = os.path.join(config.BASE_DIR, "journals")

@st.cache_data(ttl=300)
def fetch_global_cues_and_vix() -> list:
    """Fetches India VIX, S&P 500, Nikkei 225, and USD/INR for global sentiment context."""
    tickers = {
        "INDIA VIX": "^INDIAVIX",
        "S&P 500 (US)": "^GSPC",
        "NIKKEI 225 (Asia)": "^N225",
        "USD / INR": "INR=X",
    }
    results = []
    for label, sym in tickers.items():
        try:
            df = yf.download(sym, period="5d", interval="1d", progress=False)
            if isinstance(df.columns, pd.MultiIndex):
                df.columns = df.columns.get_level_values(0)
            df = df.dropna()
            if len(df) >= 2:
                curr = float(df["Close"].iloc[-1])
                prev = float(df["Close"].iloc[-2])
                pct = round(((curr - prev) / prev) * 100, 2)
                results.append({"name": label, "price": round(curr, 2), "pct": pct})
            else:
                results.append({"name": label, "price": 0.0, "pct": 0.0})
        except Exception:
            results.append({"name": label, "price": 0.0, "pct": 0.0})
    return results

def detect_expiry_day(today_date: date) -> list:
    """Detects NSE/BSE weekly and monthly index expiry days (2026 schedule)."""
    alerts = []
    weekday = today_date.weekday()  # Mon=0, Tue=1, Wed=2, Thu=3, Fri=4

    # Check if today is the last Tuesday (NSE Monthly) or last Thursday (BSE Monthly) of the month
    last_day = calendar.monthrange(today_date.year, today_date.month)[1]
    last_tue = max(d for d in range(1, last_day + 1) if date(today_date.year, today_date.month, d).weekday() == 1)
    last_thu = max(d for d in range(1, last_day + 1) if date(today_date.year, today_date.month, d).weekday() == 3)

    if today_date.day == last_tue:
        alerts.append("NIFTY 50 & BANK NIFTY Monthly Expiry Today (High Gamma & Afternoon Theta Decay)")
    elif weekday == 1:
        alerts.append("NIFTY 50 Weekly Expiry Today (Avoid ATM Buying After 1:30 PM — Prefer Next Week Expiry)")

    if today_date.day == last_thu:
        alerts.append("SENSEX Monthly Expiry Today (Expect Sharp 2:30 PM - 3:30 PM Volatility)")
    elif weekday == 3:
        alerts.append("SENSEX Weekly Expiry Today (Tighten Stop-Loss After 1:30 PM IST)")

    return alerts
def analyze_saved_journals() -> dict:
    """Reads all CSV files in /journals/ and computes Win Rate %, Best Index, and Best Hour."""
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    files = sorted(glob.glob(os.path.join(JOURNAL_DIR, "crossover_journal_*.csv")))
    if not files:
        return {"has_data": False}

    frames = []
    for f in files:
        try:
            df = pd.read_csv(f)
            if not df.empty:
                df["Date"] = os.path.basename(f).replace("crossover_journal_", "").replace(".csv", "")
                frames.append(df)
        except Exception:
            continue

    if not frames:
        return {"has_data": False}

    all_df = pd.concat(frames, ignore_index=True)
    closed_df = all_df[all_df["Status"].isin(["Profit (+)", "Loss (-)"])].copy()
    if closed_df.empty:
        closed_df = all_df.copy()

    total_trades = len(closed_df)
    winners = len(closed_df[closed_df["Net Move (Pts)"] > 0])
    win_rate = round((winners / total_trades) * 100, 1) if total_trades > 0 else 0.0
    total_pts = round(float(closed_df["Net Move (Pts)"].sum()), 2)

    # Breakdown by Index
    by_index = (
        closed_df.groupby("Index", as_index=False)
        .agg(
            Total_Setups=("Net Move (Pts)", "count"),
            Winning_Setups=("Net Move (Pts)", lambda s: int((s > 0).sum())),
            Net_Points=("Net Move (Pts)", "sum"),
        )
    )
    by_index["Win Rate %"] = ((by_index["Winning_Setups"] / by_index["Total_Setups"]) * 100).round(1)
    by_index["Net_Points"] = by_index["Net_Points"].round(2)

    # Breakdown by Trading Hour
    closed_df["Hour"] = closed_df["Buy Time"].astype(str).str.slice(0, 2) + ":00 " + closed_df["Buy Time"].astype(str).str.slice(-2)
    by_hour = (
        closed_df.groupby("Hour", as_index=False)
        .agg(
            Setups=("Net Move (Pts)", "count"),
            Wins=("Net Move (Pts)", lambda s: int((s > 0).sum())),
            Net_Points=("Net Move (Pts)", "sum"),
        )
    )
    by_hour["Win Rate %"] = ((by_hour["Wins"] / by_hour["Setups"]) * 100).round(1)
    by_hour["Net_Points"] = by_hour["Net_Points"].round(2)

    return {
        "has_data": True,
        "days_tracked": len(files),
        "total_trades": total_trades,
        "win_rate": win_rate,
        "total_pts": total_pts,
        "by_index": by_index,
        "by_hour": by_hour,
        "raw_df": all_df,
    }
