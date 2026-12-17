import os
import signal
import subprocess
import time
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
import streamlit.components.v1 as components
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo
import config
from market_engine import (
    INDICES,
    send_telegram_alert,
    get_kite_client,
    evaluate_index,
    fetch_live_positions_and_pnl,
    export_daily_journal_csv,
)
from nifty50_scanner import scan_nifty50_daily_and_weekly
from analytics_helper import (
    fetch_global_cues_and_vix,
    detect_expiry_day,
    analyze_saved_journals,
)

IST = ZoneInfo("Asia/Kolkata")
MARKET_OPEN = dtime(9, 15)
PRE_CLOSE_WARN = dtime(15, 15)
MARKET_CLOSE = dtime(15, 30)

st.set_page_config(page_title="Zerodha Pro Intraday, Global Cues & Win-Rate Analytics", layout="wide")

@st.cache_data(ttl=3600)
def load_instruments(_kite):
    nfo = pd.DataFrame(_kite.instruments("NFO"))
    bfo = pd.DataFrame(_kite.instruments("BFO"))
    return {"NFO": nfo, "BFO": bfo}

def render_candlestick_chart(r: dict):
    df = r.get("Chart_DF", pd.DataFrame())
    if df.empty:
        st.info("No intraday candle data available for chart yet.")
        return

    fig = go.Figure()
    fig.add_trace(go.Candlestick(
        x=df["date"], open=df["open"], high=df["high"], low=df["low"], close=df["close"], name="5m Price"
    ))
    fig.add_trace(go.Scatter(x=df["date"], y=df["ema9"], mode="lines", name="EMA 9", line=dict(color="#00C853", width=1.5)))
    fig.add_trace(go.Scatter(x=df["date"], y=df["ema21"], mode="lines", name="EMA 21", line=dict(color="#FF6D00", width=1.5)))

    crossovers = r.get("All_Crossovers", [])
    call_x = [c["Buy_DT"] for c in crossovers if c["Type"] == "CALL (CE)"]
    call_y = [c["Entry Spot"] for c in crossovers if c["Type"] == "CALL (CE)"]
    put_x = [c["Buy_DT"] for c in crossovers if c["Type"] == "PUT (PE)"]
    put_y = [c["Entry Spot"] for c in crossovers if c["Type"] == "PUT (PE)"]

    if call_x:
        fig.add_trace(go.Scatter(
            x=call_x, y=call_y, mode="markers", name="Call Crossover",
            marker=dict(symbol="triangle-up", size=12, color="#00E676", line=dict(width=1, color="black"))
        ))
    if put_x:
        fig.add_trace(go.Scatter(
            x=put_x, y=put_y, mode="markers", name="Put Crossover",
            marker=dict(symbol="triangle-down", size=12, color="#FF1744", line=dict(width=1, color="black"))
        ))

    if r.get("Open", 0) > 0:
        fig.add_hline(y=r["Open"], line_dash="dot", line_color="#FFD600", annotation_text="9:15 Open")

    fig.update_layout(
        height=380,
        margin=dict(l=10, r=10, t=25, b=10),
        xaxis_rangeslider_visible=False,
        template="plotly_dark",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"chart_{r['Index']}")

def is_token_valid_today(now_ist: datetime) -> bool:
    if not os.path.exists(config.TOKEN_FILE) or os.path.getsize(config.TOKEN_FILE) == 0:
        return False
    mtime = datetime.fromtimestamp(os.path.getmtime(config.TOKEN_FILE), tz=IST)
    today_reset = now_ist.replace(hour=6, minute=0, second=0, microsecond=0)
    return mtime >= today_reset

def expire_token_file():
    if os.path.exists(config.TOKEN_FILE):
        try:
            os.remove(config.TOKEN_FILE)
        except Exception:
            pass

def shutdown_all_services():
    send_telegram_alert("🛑 Zerodha Dashboard & all background services were closed from your PC.")
    st.error("🛑 **Shutting down all services and closing window...**")
    components.html("<script>window.open('', '_self', ''); window.close();</script>", height=0)
    time.sleep(1.5)
    subprocess.Popen(["pkill", "-9", "-f", "zerodha_live_dashboard.py"])
    os.kill(os.getpid(), signal.SIGKILL)

for key, default in [("session_flags", {}), ("prev_alerts", {}), ("confirm_shutdown", False)]:
    if key not in st.session_state:
        st.session_state[key] = default

now_ist = datetime.now(IST)
current_time = now_ist.time()
is_weekday = now_ist.weekday() < 5
today_str = now_ist.strftime("%Y-%m-%d")

head_col, btn_refresh_col, btn_close_col = st.columns([6, 1.5, 1.8])
with head_col:
    st.title("⚡ Zerodha Intraday Crossovers, Global Cues & Win-Rate Analytics")
    st.caption(f"IST Time: {now_ist.strftime('%d %b %Y, %I:%M:%S %p IST')} • Max Risk/Trade: ₹{config.MAX_RISK_PER_TRADE_INR}")

with btn_refresh_col:
    st.write("")
    if st.button("🔄 Refresh Data", use_container_width=True):
        st.cache_data.clear()
        st.rerun()

with btn_close_col:
    st.write("")
    if st.button("🛑 Close All Services", type="primary", use_container_width=True):
        st.session_state.confirm_shutdown = True

if st.session_state.confirm_shutdown:
    st.warning("⚠️ **Are you sure you want to close the dashboard window and stop all background services?**")
    c_yes, c_no, _ = st.columns([1.8, 1.2, 6])
    with c_yes:
        if st.button("✅ Yes, Shut Down Everything", type="primary", use_container_width=True):
            shutdown_all_services()
    with c_no:
        if st.button("✖ Cancel", use_container_width=True):
            st.session_state.confirm_shutdown = False
            st.rerun()
    st.stop()

expiry_warnings = detect_expiry_day(now_ist.date())
for warn in expiry_warnings:
    st.warning(f"⏰ **EXPIRY DAY ALERT:** {warn}")

cues = fetch_global_cues_and_vix()
if cues:
    g_cols = st.columns(len(cues))
    for gcol, item in zip(g_cols, cues):
        gcol.metric(item["name"], f"{item['price']:,.2f}", delta=f"{item['pct']:+.2f}%")
        if item["name"] == "INDIA VIX" and 0 < item["price"] < 11.5:
            gcol.caption("⚠️ Low VIX: Small option moves")

st.divider()

if not is_weekday:
    expire_token_file()
    st.warning("📅 **Market is Closed Today (Weekend).** Live scanning resumes Monday at 9:15 AM IST.")
    st.stop()

if current_time < MARKET_OPEN:
    st.info("⏳ **Currently Market is Not Open.** Indian markets open at **9:15 AM IST**.")
    time.sleep(15)
    st.rerun()

if not is_token_valid_today(now_ist) and current_time < MARKET_CLOSE:
    st.warning("🔑 **Daily Zerodha Token Missing or Expired.** Run `Zerodha Daily Token Login`, then click **🔄 Refresh Data**.")
    time.sleep(10)
    st.rerun()
try:
    kite = get_kite_client()
    instruments_map = load_instruments(kite)

    account = fetch_live_positions_and_pnl(kite)
    m1, m2, m3 = st.columns(3)
    m1.metric("Today's Total P&L", f"₹{account['total_pnl']:,.2f}", delta=f"{account['total_pnl']:+,.2f}")
    m2.metric("Available Margin", f"₹{account['available_cash']:,.2f}")
    m3.metric("Daily Max Loss Limit", f"-₹{config.DAILY_MAX_LOSS_INR:,.2f}")
    st.divider()

    rows = []
    all_crossovers = []
    tomorrow_plans = []
    for idx_name, meta in INDICES.items():
        res = evaluate_index(kite, instruments_map, idx_name, meta, current_time)
        rows.append(res)
        all_crossovers.extend(res.get("All_Crossovers", []))
        if res.get("Tomorrow_Plan"):
            tomorrow_plans.append(res["Tomorrow_Plan"])

        prev = st.session_state.prev_alerts.get(idx_name)
        curr = res["Signal"]
        if "STRONG BUY" in curr and curr != prev and current_time < MARKET_CLOSE:
            msg = (
                f"🔥 SIGNAL: {idx_name} ({curr})\n"
                f"Action: {res['Trade Plan']}\n"
                f"Size: {res['Risk Sizing']}\n"
                f"{res['Targets & SL']}\n"
                f"{res['Why']}"
            )
            send_telegram_alert(msg)
        st.session_state.prev_alerts[idx_name] = curr

    if current_time >= MARKET_CLOSE:
        saved_csv = export_daily_journal_csv(all_crossovers, today_str)
        close_flag = f"{today_str}_closed"
        if not st.session_state.session_flags.get(close_flag):
            plan_lines = "\n".join([f"• {p['Index']}: {p['Tomorrow Bias']} — {p['Primary Tomorrow Setup']}" for p in tomorrow_plans])
            send_telegram_alert(
                f"🔔 MARKET CLOSED (3:30 PM IST)\n"
                f"📁 Journal exported: {saved_csv}\n\n"
                f"🔮 TOMORROW'S PLAN:\n{plan_lines}"
            )
            st.session_state.session_flags[close_flag] = True
        st.success(f"🛑 **Market Closed (3:30 PM IST).** Today's crossover journal saved to `{saved_csv}`.")

    cols = st.columns(3)
    for col, r in zip(cols, rows):
        with col:
            st.subheader(r["Index"])
            p1, p2 = st.columns(2)
            p1.metric("9:15 AM Start (Open)", f"{r['Open']:,.2f}")
            p2.metric(
                label="Current Value",
                value=f"{r['Spot']:,.2f}",
                delta=f"{r['Day_Diff']:+,.2f} ({r['Day_Pct']:+.2f}%)",
                delta_color="normal",
            )

            if r["Day_Diff"] >= 0:
                st.markdown(f":green[**▲ Market UP Today (+{r['Day_Diff']:,.2f} pts / +{r['Day_Pct']:.2f}%)**]")
            else:
                st.markdown(f":red[**▼ Market DOWN Today ({r['Day_Diff']:,.2f} pts / {r['Day_Pct']:.2f}%)**]")

            st.caption(f"High: **{r['Day_High']:,.1f}** | Low: **{r['Day_Low']:,.1f}** | VWAP: **{r['VWAP']:,.1f}** | Gap: **{r['Gap_Pts']:+,.1f}**")

            if "CALL" in r["Signal"]:
                st.success(f"🟢 **{r['Signal']}**\n\n**{r['Trade Plan']}**\n\n{r['Targets & SL']}")
            elif "PUT" in r["Signal"]:
                st.error(f"🔴 **{r['Signal']}**\n\n**{r['Trade Plan']}**\n\n{r['Targets & SL']}")
            else:
                st.info(f"⏳ **{r['Signal']}**\n\n{r['Trade Plan']}\n\n{r['Targets & SL']}")

    st.divider()

    st.subheader("🔮 Tomorrow's Buy / Sell Plan (BANK NIFTY, NIFTY 50, SENSEX)")
    if tomorrow_plans:
        t_cols = st.columns(3)
        for tcol, tp in zip(t_cols, tomorrow_plans):
            with tcol:
                st.markdown(f"### {tp['Index']}")
                if "BULLISH" in tp["Tomorrow Bias"]:
                    st.success(f"**{tp['Tomorrow Bias']}**\n\n**{tp['Primary Tomorrow Setup']}**")
                elif "BEARISH" in tp["Tomorrow Bias"]:
                    st.error(f"**{tp['Tomorrow Bias']}**\n\n**{tp['Primary Tomorrow Setup']}**")
                else:
                    st.warning(f"**{tp['Tomorrow Bias']}**\n\n**{tp['Primary Tomorrow Setup']}**")
                st.write(f"🟢 **If Gap/Break Up:** {tp['Bullish Trigger (Buy Call)']}")
                st.write(f"🔴 **If Gap/Break Down:** {tp['Bearish Trigger (Buy Put)']}")
                st.caption(f"Tomorrow Floor Levels → {tp['Pivot / S1 / R1']}")

    st.divider()

    st.subheader("🔄 All Intraday EMA 9/21 Crossovers Today & Daily CSV Journal")
    if all_crossovers:
        df_cross = pd.DataFrame(all_crossovers).drop(columns=["Buy_DT"], errors="ignore")
        f_col1, f_col2, f_col3 = st.columns([2, 2.5, 2])
        with f_col1:
            idx_filter = st.selectbox("Filter by Index", ["ALL", "BANK NIFTY", "NIFTY 50", "SENSEX"])
        with f_col2:
            only_winners = st.checkbox("Show Only Profitable Crossovers (+)", value=False)
        with f_col3:
            csv_bytes = df_cross.to_csv(index=False).encode("utf-8")
            st.download_button(
                label="📥 Download Today's CSV Journal",
                data=csv_bytes,
                file_name=f"crossover_journal_{today_str}.csv",
                mime="text/csv",
                use_container_width=True,
            )

        if idx_filter != "ALL":
            df_cross = df_cross[df_cross["Index"] == idx_filter]
        if only_winners:
            df_cross = df_cross[df_cross["Net Move (Pts)"] > 0]

        st.dataframe(df_cross, use_container_width=True, hide_index=True)
    else:
        st.info("No intraday crossovers recorded yet today.")

    st.divider()
    tabs = st.tabs([
        "📊 BANK NIFTY Intraday & Chart",
        "📊 NIFTY 50 Intraday & Chart",
        "📊 SENSEX Intraday & Chart",
        "🏆 Top 50 Shares (Today & This Week)",
        "📈 Journal Win-Rate Analytics",
    ])
    ordered_indices = ["BANK NIFTY", "NIFTY 50", "SENSEX"]
    row_map = {r["Index"]: r for r in rows}

    for tab, idx_name in zip(tabs[:3], ordered_indices):
        r = row_map[idx_name]
        opt = r.get("Opt_Data", {})
        with tab:
            s1, s2, s3, s4, s5, s6 = st.columns(6)
            s1.metric("Prev Close", f"{r['Prev_Close']:,.1f}")
            s2.metric("9:15 Open", f"{r['Open']:,.1f}", delta=f"Gap {r['Gap_Pts']:+,.1f}")
            s3.metric("Day High", f"{r['Day_High']:,.1f}")
            s4.metric("Day Low", f"{r['Day_Low']:,.1f}")
            s5.metric("Day Range", f"{r['Day_Range']:,.1f} pts")
            s6.metric("Intraday VWAP", f"{r['VWAP']:,.1f}")

            left_chart, right_opt = st.columns([1.6, 1.2])
            with left_chart:
                st.markdown(f"**{idx_name} 5-Min Intraday Chart (▲ Green = Call Crossover, ▼ Red = Put Crossover)**")
                render_candlestick_chart(r)

            with right_opt:
                st.markdown(f"**{idx_name} ATM Call (CE) vs Put (PE) ({opt.get('expiry', '-')})**")
                ce_col, pe_col = st.columns(2)
                with ce_col:
                    st.success(f"**CALL (CE)**\n\n`{opt.get('ce_sym', 'N/A')}`\n\nLTP: **₹{opt.get('ce_ltp', 0.0)}**\n\nOI: **{opt.get('ce_oi', 0):,}**")
                with pe_col:
                    st.error(f"**PUT (PE)**\n\n`{opt.get('pe_sym', 'N/A')}`\n\nLTP: **₹{opt.get('pe_ltp', 0.0)}**\n\nOI: **{opt.get('pe_oi', 0):,}**")

                idx_cross = [c for c in all_crossovers if c["Index"] == idx_name]
                if idx_cross:
                    df_idx_cross = pd.DataFrame(idx_cross).drop(columns=["Buy_DT"], errors="ignore")
                    st.markdown(f"**All {idx_name} Crossovers Today:**")
                    st.dataframe(df_idx_cross, use_container_width=True, hide_index=True)

    with tabs[3]:
        st.subheader("🏆 Nifty 50 Live Screener — Today's Intraday & Current Week Rankings")
        n50_df, adv, dec = scan_nifty50_daily_and_weekly()
        b1, b2, b3 = st.columns(3)
        b1.metric("Nifty 50 Advancing Today", f"{adv} Stocks", delta="Bullish Breadth" if adv > dec else None)
        b2.metric("Nifty 50 Declining Today", f"{dec} Stocks", delta="-Bearish Breadth" if dec > adv else None)
        b3.metric("Market Breadth Ratio", f"{round(adv / max(1, dec), 2)}")

        if not n50_df.empty:
            only_buy = st.checkbox("Show Only BUY / STRONG BUY Shares", value=False)
            display_df = n50_df[n50_df["Suggested Action"].str.contains("BUY")] if only_buy else n50_df
            st.dataframe(display_df, use_container_width=True, hide_index=True)

    with tabs[4]:
        st.subheader("📈 CSV Journal Win-Rate & Best-Hour Analytics")
        stats = analyze_saved_journals()
        if not stats.get("has_data"):
            st.info("No saved CSV journals found yet in `/journals/`. Journals are exported automatically at 3:30 PM IST.")
        else:
            k1, k2, k3, k4 = st.columns(4)
            k1.metric("Trading Days Logged", stats["days_tracked"])
            k2.metric("Total Crossovers", stats["total_trades"])
            k3.metric("Overall Win Rate", f"{stats['win_rate']}%")
            k4.metric("Total Net Points", f"{stats['total_pts']:+,.1f} pts")

            c_left, c_right = st.columns(2)
            with c_left:
                st.markdown("**Performance by Index (BANK NIFTY vs NIFTY 50 vs SENSEX)**")
                st.dataframe(stats["by_index"], use_container_width=True, hide_index=True)
            with c_right:
                st.markdown("**Performance by Hour of Day (Find Your Best Trading Window)**")
                st.dataframe(stats["by_hour"], use_container_width=True, hide_index=True)

    if current_time >= MARKET_CLOSE:
        expire_token_file()
        st.stop()

except Exception as e:
    st.error(f"Dashboard Error: {e}")

time.sleep(config.REFRESH_SECONDS)
st.rerun()
