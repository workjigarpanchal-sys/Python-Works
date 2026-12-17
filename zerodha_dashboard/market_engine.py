import os
import requests
import pandas as pd
import yfinance as yf
from datetime import datetime, time as dtime
from zoneinfo import ZoneInfo
from kiteconnect import KiteConnect
import config

IST = ZoneInfo("Asia/Kolkata")
ORB_END = dtime(9, 30)
NO_NEW_ENTRIES = dtime(14, 45)
JOURNAL_DIR = os.path.join(config.BASE_DIR, "journals")

INDICES = {
    "NIFTY 50": {
        "spot_symbol": "NSE:NIFTY 50",
        "yf_ticker": "^NSEI",
        "opt_exchange": "NFO",
        "opt_name": "NIFTY",
        "strike_step": 50,
        "lot_size": 75,
        "etf": "NIFTYBEES",
    },
    "BANK NIFTY": {
        "spot_symbol": "NSE:NIFTY BANK",
        "yf_ticker": "^NSEBANK",
        "opt_exchange": "NFO",
        "opt_name": "BANKNIFTY",
        "strike_step": 100,
        "lot_size": 30,
        "etf": "BANKBEES",
    },
    "SENSEX": {
        "spot_symbol": "BSE:SENSEX",
        "yf_ticker": "^BSESN",
        "opt_exchange": "BFO",
        "opt_name": "SENSEX",
        "strike_step": 100,
        "lot_size": 20,
        "etf": "SENSEXBEES",
    },
}

def send_telegram_alert(message: str):
    if "paste_your" in config.TELEGRAM_BOT_TOKEN or "paste_your" in config.TELEGRAM_CHAT_ID:
        return
    url = f"https://telegram.org{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    try:
        requests.post(
            url,
            json={"chat_id": config.TELEGRAM_CHAT_ID, "text": message},
            timeout=5,
        )
    except Exception:
        pass

def export_daily_journal_csv(all_crossovers: list, date_str: str) -> str:
    """Saves today's intraday crossovers to a dated CSV file in /journals for Excel/LibreOffice."""
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    file_path = os.path.join(JOURNAL_DIR, f"crossover_journal_{date_str}.csv")
    if all_crossovers:
        df = pd.DataFrame(all_crossovers).drop(columns=["Buy_DT"], errors="ignore")
    else:
        df = pd.DataFrame(columns=["Index", "Type", "Suggested Option", "Buy Time", "Entry Spot", "Exit Time", "Exit Spot", "Net Move (Pts)", "Status"])
    df.to_csv(file_path, index=False)
    return file_path

def get_kite_client():
    if not os.path.exists(config.TOKEN_FILE):
        raise ValueError("kite_token.txt missing. Run 'python generate_token.py' first.")
    with open(config.TOKEN_FILE, "r") as f:
        token = f.read().strip()
    if not token:
        raise ValueError("kite_token.txt is empty. Run 'python generate_token.py' first.")
    kite = KiteConnect(api_key=config.KITE_API_KEY)
    kite.set_access_token(token)
    return kite

def fetch_live_positions_and_pnl(kite) -> dict:
    try:
        pos_data = kite.positions()
        day_positions = pos_data.get("day", [])
        margins = kite.margins("equity")
        available_cash = round(margins.get("available", {}).get("live_balance", 0.0), 2)

        total_pnl = 0.0
        active_rows = []
        for p in day_positions:
            pnl = float(p.get("pnl", 0.0))
            total_pnl += pnl
            qty = int(p.get("quantity", 0))
            if qty != 0 or pnl != 0:
                active_rows.append({
                    "Symbol": p.get("tradingsymbol", ""),
                    "Exchange": p.get("exchange", ""),
                    "Qty": qty,
                    "Avg Price": round(float(p.get("average_price", 0.0)), 2),
                    "Last Price": round(float(p.get("last_price", 0.0)), 2),
                    "P&L (₹)": round(pnl, 2),
                })

        return {
            "total_pnl": round(total_pnl, 2),
            "available_cash": available_cash,
            "positions": active_rows,
            "error": None,
        }
    except Exception as e:
        return {"total_pnl": 0.0, "available_cash": 0.0, "positions": [], "error": str(e)}
def compute_adx(df: pd.DataFrame, period: int = 14) -> float:
    high, low, close = df["high"], df["low"], df["close"]
    plus_dm = high.diff().clip(lower=0)
    minus_dm = (-low.diff()).clip(lower=0)
    plus_dm[plus_dm < minus_dm] = 0
    minus_dm[minus_dm < plus_dm] = 0

    tr1 = high - low
    tr2 = (high - close.shift()).abs()
    tr3 = (low - close.shift()).abs()
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)

    atr = tr.rolling(period).mean()
    plus_di = 100 * (plus_dm.rolling(period).mean() / atr)
    minus_di = 100 * (minus_dm.rolling(period).mean() / atr)
    dx = (100 * (plus_di - minus_di).abs() / (plus_di + minus_di)).fillna(0)
    return float(dx.rolling(period).mean().iloc[-1])

def get_option_chain_data(kite, instruments_map, exchange: str, opt_name: str, spot_price: float, step: int):
    df = instruments_map[exchange]
    atm_strike = round(spot_price / step) * step

    near_df = df[
        (df["name"] == opt_name)
        & (df["strike"] >= atm_strike - (2 * step))
        & (df["strike"] <= atm_strike + (2 * step))
        & (df["instrument_type"].isin(["CE", "PE"]))
    ].copy()

    if near_df.empty:
        return {"ce_sym": "N/A", "ce_ltp": 0.0, "ce_oi": 0, "pe_sym": "N/A", "pe_ltp": 0.0, "pe_oi": 0, "pcr": 1.0, "expiry": "-", "chain_rows": []}

    nearest_expiry = near_df["expiry"].min()
    exp_df = near_df[near_df["expiry"] == nearest_expiry]
    tokens = [f"{exchange}:{ts}" for ts in exp_df["tradingsymbol"].tolist()]
    quotes = kite.quote(tokens)

    ce_oi_total, pe_oi_total = 0, 0
    ce_sym, ce_ltp, ce_oi = "N/A", 0.0, 0
    pe_sym, pe_ltp, pe_oi = "N/A", 0.0, 0
    strike_map = {}

    for _, row in exp_df.iterrows():
        tsym = row["tradingsymbol"]
        strike = int(row["strike"])
        q = quotes.get(f"{exchange}:{tsym}", {})
        oi = int(q.get("oi", 0))
        ltp = float(q.get("last_price", 0.0))

        strike_map.setdefault(strike, {"Strike": strike})
        if row["instrument_type"] == "CE":
            ce_oi_total += oi
            strike_map[strike]["CE Symbol"] = tsym
            strike_map[strike]["CE LTP"] = ltp
            strike_map[strike]["CE OI"] = oi
            if strike == atm_strike:
                ce_sym, ce_ltp, ce_oi = tsym, ltp, oi
        else:
            pe_oi_total += oi
            strike_map[strike]["PE Symbol"] = tsym
            strike_map[strike]["PE LTP"] = ltp
            strike_map[strike]["PE OI"] = oi
            if strike == atm_strike:
                pe_sym, pe_ltp, pe_oi = tsym, ltp, oi

    pcr = round(pe_oi_total / ce_oi_total, 2) if ce_oi_total > 0 else 1.0
    chain_rows = [strike_map[k] for k in sorted(strike_map.keys())]
    return {
        "ce_sym": ce_sym, "ce_ltp": ce_ltp, "ce_oi": ce_oi,
        "pe_sym": pe_sym, "pe_ltp": pe_ltp, "pe_oi": pe_oi,
        "pcr": pcr, "expiry": str(nearest_expiry), "chain_rows": chain_rows,
    }

def build_tomorrows_plan(name: str, meta: dict, spot: float, day_high: float, day_low: float, vwap: float, ema9: float, ema21: float, rsi: float) -> dict:
    """Computes Tomorrow's Pivot levels, Bullish/Bearish breakout triggers & Call/Put strikes from today's close."""
    pivot = round((day_high + day_low + spot) / 3, 2)
    r1 = round((2 * pivot) - day_low, 2)
    s1 = round((2 * pivot) - day_high, 2)

    step = meta["strike_step"]
    opt_name = meta["opt_name"]
    bull_strike = round(day_high / step) * step
    bear_strike = round(day_low / step) * step

    # Determine overall closing bias for tomorrow
    if spot > vwap and ema9 > ema21 and rsi >= 52:
        bias = "BULLISH (CALL Bias)"
        primary_action = f"BUY {opt_name} {bull_strike} CE if price sustains above {day_high:,.1f}"
    elif spot < vwap and ema9 < ema21 and rsi <= 48:
        bias = "BEARISH (PUT Bias)"
        primary_action = f"BUY {opt_name} {bear_strike} PE if price breaks below {day_low:,.1f}"
    else:
        bias = "RANGE / NEUTRAL (Wait for Breakout)"
        primary_action = f"Buy {opt_name} {bull_strike} CE above {day_high:,.1f} OR {opt_name} {bear_strike} PE below {day_low:,.1f}"

    return {
        "Index": name,
        "Today Close": round(spot, 2),
        "Tomorrow Bias": bias,
        "Primary Tomorrow Setup": primary_action,
        "Bullish Trigger (Buy Call)": f"Above {day_high:,.1f} -> BUY {opt_name} {bull_strike} CE (Target R1: {r1:,.1f})",
        "Bearish Trigger (Buy Put)": f"Below {day_low:,.1f} -> BUY {opt_name} {bear_strike} PE (Target S1: {s1:,.1f})",
        "Pivot / S1 / R1": f"P: {pivot:,.1f} | S1: {s1:,.1f} | R1: {r1:,.1f}",
    }

def build_all_intraday_crossovers(today_df: pd.DataFrame, index_name: str, opt_name: str, step: int) -> list:
    if today_df.empty or len(today_df) < 2:
        return []

    crossovers = []
    active = None

    for i in range(1, len(today_df)):
        prev_row = today_df.iloc[i - 1]
        curr_row = today_df.iloc[i]

        prev_bull = float(prev_row["ema9"]) > float(prev_row["ema21"])
        curr_bull = float(curr_row["ema9"]) > float(curr_row["ema21"])

        t_str = curr_row["date"].strftime("%I:%M %p")
        price = float(curr_row["close"])
        rsi_val = round(float(curr_row.get("rsi", 50.0)), 1)
        atm = round(price / step) * step

        if (i == 1) or (prev_bull != curr_bull):
            if active is not None:
                pts = (price - active["Entry Spot"]) if active["Type"] == "CALL (CE)" else (active["Entry Spot"] - price)
                active["Exit Time"] = t_str
                active["Exit Spot"] = round(price, 2)
                active["Net Move (Pts)"] = round(pts, 2)
                active["Status"] = "Profit (+)" if pts > 0 else "Loss (-)"
                crossovers.append(active)

            opt_side = "CE" if curr_bull else "PE"
            active = {
                "Index": index_name,
                "Type": "CALL (CE)" if curr_bull else "PUT (PE)",
                "Suggested Option": f"BUY {opt_name} {atm} {opt_side}",
                "Buy Time": t_str,
                "Buy_DT": curr_row["date"],
                "Entry Spot": round(price, 2),
                "Entry RSI": rsi_val,
                "Exit Time": "Active / Open",
                "Exit Spot": round(price, 2),
                "Net Move (Pts)": 0.0,
                "Status": "Running",
            }

    if active is not None:
        last_row = today_df.iloc[-1]
        last_p = float(last_row["close"])
        pts = (last_p - active["Entry Spot"]) if active["Type"] == "CALL (CE)" else (active["Entry Spot"] - last_p)
        active["Exit Spot"] = round(last_p, 2)
        active["Net Move (Pts)"] = round(pts, 2)
        if last_row["date"].time() >= dtime(15, 25):
            active["Exit Time"] = last_row["date"].strftime("%I:%M %p")
            active["Status"] = "Profit (+)" if pts > 0 else "Loss (-)"
        crossovers.append(active)

    return crossovers
def calculate_safe_lots(option_ltp: float, lot_size: int) -> str:
    if option_ltp <= 0:
        return "1 Lot"
    risk_per_lot = option_ltp * 0.15 * lot_size
    lots = max(1, int(config.MAX_RISK_PER_TRADE_INR // risk_per_lot))
    return f"{lots} Lot(s) ({lots * lot_size} Qty)"

def fetch_candles_and_spot(kite, meta: dict):
    try:
        quote = kite.quote([meta["spot_symbol"]])[meta["spot_symbol"]]
        live_price = quote["last_price"]
        ohlc = quote.get("ohlc", {})
        open_price = ohlc.get("open", live_price)
        prev_close = ohlc.get("close", open_price)
        inst_token = quote["instrument_token"]
        to_dt = datetime.now(IST).replace(tzinfo=None)
        from_dt = to_dt - pd.Timedelta(days=4)
        candles = kite.historical_data(inst_token, from_dt, to_dt, "5minute")
        df = pd.DataFrame(candles)
        return live_price, open_price, prev_close, df, "Kite Live"
    except Exception:
        yf_df = yf.download(meta["yf_ticker"], period="5d", interval="5m", progress=False)
        if isinstance(yf_df.columns, pd.MultiIndex):
            yf_df.columns = yf_df.columns.get_level_values(0)
        yf_df = yf_df.reset_index()
        yf_df.columns = [c.lower() for c in yf_df.columns]
        if "datetime" in yf_df.columns:
            yf_df.rename(columns={"datetime": "date"}, inplace=True)
        live_price = float(yf_df["close"].iloc[-1]) if not yf_df.empty else 0.0
        yf_df["date"] = pd.to_datetime(yf_df["date"]).dt.tz_localize(None)
        today_date = datetime.now(IST).date()
        today_rows = yf_df[yf_df["date"].dt.date == today_date]
        prev_rows = yf_df[yf_df["date"].dt.date < today_date]
        open_price = float(today_rows["open"].iloc[0]) if not today_rows.empty else live_price
        prev_close = float(prev_rows["close"].iloc[-1]) if not prev_rows.empty else open_price
        return live_price, open_price, prev_close, yf_df, "Personal Fallback (yfinance)"

def evaluate_index(kite, instruments_map, name: str, meta: dict, now_time: dtime) -> dict:
    live_price, open_price, prev_close, df, feed_mode = fetch_candles_and_spot(kite, meta)

    if len(df) < 30:
        return {
            "Index": name, "Open": open_price, "Prev_Close": prev_close, "Spot": live_price,
            "Day_Diff": 0.0, "Day_Pct": 0.0, "Day_High": live_price, "Day_Low": live_price,
            "VWAP": live_price, "PCR": "-", "ADX": "-", "RSI": "-", "Signal": "WAIT",
            "Trade Plan": "Loading candles", "Risk Sizing": "-", "Targets & SL": "-",
            "Why": f"Warming up ({feed_mode})", "Chart_DF": pd.DataFrame(), "Opt_Data": {},
            "All_Crossovers": [], "Tomorrow_Plan": {},
        }

    to_dt = datetime.now(IST).replace(tzinfo=None)
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    df["ema9"] = df["close"].ewm(span=9, adjust=False).mean()
    df["ema21"] = df["close"].ewm(span=21, adjust=False).mean()

    delta = df["close"].diff()
    gain = delta.clip(lower=0).rolling(14).mean()
    loss = (-delta.clip(upper=0)).rolling(14).mean()
    df["rsi"] = 100 - (100 / (1 + (gain / loss)))

    today_df = df[df["date"].dt.date == to_dt.date()].copy()
    if not today_df.empty and open_price <= 0:
        open_price = float(today_df["open"].iloc[0])

    day_high = round(float(today_df["high"].max()), 2) if not today_df.empty else round(live_price, 2)
    day_low = round(float(today_df["low"].min()), 2) if not today_df.empty else round(live_price, 2)
    typical_price = (today_df["high"] + today_df["low"] + today_df["close"]) / 3 if not today_df.empty else df["close"]
    vwap_val = round(float(typical_price.mean()), 2)

    day_diff = round(live_price - open_price, 2)
    day_pct = round((day_diff / open_price) * 100, 2) if open_price > 0 else 0.0
    gap_pts = round(open_price - prev_close, 2)

    orb_candles = today_df[today_df["date"].dt.time < ORB_END]
    orb_high = orb_candles["high"].max() if not orb_candles.empty else live_price
    orb_low = orb_candles["low"].min() if not orb_candles.empty else live_price

    ema_9 = float(df["ema9"].iloc[-1])
    ema_21 = float(df["ema21"].iloc[-1])
    adx = round(compute_adx(df), 1)
    rsi = round(float(df["rsi"].iloc[-1]), 1)

    atm = round(live_price / meta["strike_step"]) * meta["strike_step"]
    try:
        opt_data = get_option_chain_data(
            kite, instruments_map, meta["opt_exchange"], meta["opt_name"], live_price, meta["strike_step"]
        )
    except Exception:
        opt_data = {
            "ce_sym": f"{meta['opt_name']} {atm} CE", "ce_ltp": 0.0, "ce_oi": 0,
            "pe_sym": f"{meta['opt_name']} {atm} PE", "pe_ltp": 0.0, "pe_oi": 0,
            "pcr": 1.0, "expiry": "Nearest Weekly", "chain_rows": [],
        }

    all_crossovers = build_all_intraday_crossovers(today_df, name, meta["opt_name"], meta["strike_step"])
    tomorrow_plan = build_tomorrows_plan(name, meta, live_price, day_high, day_low, vwap_val, ema_9, ema_21, rsi)

    ce_sym, ce_ltp = opt_data["ce_sym"], opt_data["ce_ltp"]
    pe_sym, pe_ltp = opt_data["pe_sym"], opt_data["pe_ltp"]
    pcr = opt_data["pcr"]
    has_live_pcr = (feed_mode == "Kite Live")

    base_out = {
        "Index": name,
        "Open": round(open_price, 2),
        "Prev_Close": round(prev_close, 2),
        "Gap_Pts": gap_pts,
        "Spot": round(live_price, 2),
        "Day_Diff": day_diff,
        "Day_Pct": day_pct,
        "Day_High": day_high,
        "Day_Low": day_low,
        "Day_Range": round(day_high - day_low, 2),
        "VWAP": vwap_val,
        "PCR": pcr if has_live_pcr else "N/A (Personal)",
        "ADX": adx,
        "RSI": rsi,
        "ORB_High": round(orb_high, 2),
        "ORB_Low": round(orb_low, 2),
        "Chart_DF": today_df if len(today_df) >= 5 else df.tail(60),
        "Opt_Data": opt_data,
        "All_Crossovers": all_crossovers,
        "Tomorrow_Plan": tomorrow_plan,
    }

    if now_time < ORB_END:
        return {**base_out, "Signal": "ORB RANGE WAIT", "Trade Plan": "Marking 9:15-9:30 High/Low", "Risk Sizing": "-", "Targets & SL": "-", "Why": f"[{feed_mode}] ORB ({round(orb_low, 1)} - {round(orb_high, 1)})"}

    if now_time >= NO_NEW_ENTRIES:
        return {**base_out, "Signal": "NO NEW TRADES", "Trade Plan": "Manage / Exit Open Positions", "Risk Sizing": "-", "Targets & SL": "-", "Why": "After 2:45 PM IST (Late-day theta decay)"}

    bullish_pcr_ok = (pcr >= 1.10) if has_live_pcr else True
    bearish_pcr_ok = (pcr <= 0.90) if has_live_pcr else True

    if live_price > orb_high and ema_9 > ema_21 and adx >= 18 and bullish_pcr_ok and 50 <= rsi <= 75:
        sizing = calculate_safe_lots(ce_ltp, meta["lot_size"])
        t1, t2, sl = round(ce_ltp * 1.20, 1), round(ce_ltp * 1.40, 1), round(ce_ltp * 0.85, 1)
        return {
            **base_out,
            "Signal": "STRONG BUY CALL",
            "Trade Plan": f"BUY {ce_sym} @ ₹{ce_ltp}" if ce_ltp > 0 else f"BUY {ce_sym} (or {meta['etf']})",
            "Risk Sizing": sizing,
            "Targets & SL": f"T1: ₹{t1} | T2: ₹{t2} | SL: ₹{sl}" if ce_ltp > 0 else f"Spot Target: {round(live_price * 1.005, 1)} | SL: {round(live_price * 0.997, 1)}",
            "Why": f"[{feed_mode}] Bullish Breakout (EMA9 > EMA21, ADX {adx}, RSI {rsi})",
            "Active_Symbol": f"{meta['opt_exchange']}:{ce_sym}",
            "Entry_LTP": ce_ltp,
        }

    if live_price < orb_low and ema_9 < ema_21 and adx >= 18 and bearish_pcr_ok and 25 <= rsi <= 50:
        sizing = calculate_safe_lots(pe_ltp, meta["lot_size"])
        t1, t2, sl = round(pe_ltp * 1.20, 1), round(pe_ltp * 1.40, 1), round(pe_ltp * 0.85, 1)
        return {
            **base_out,
            "Signal": "STRONG BUY PUT",
            "Trade Plan": f"BUY {pe_sym} @ ₹{pe_ltp}" if pe_ltp > 0 else f"BUY {pe_sym} (or SELL {meta['etf']})",
            "Risk Sizing": sizing,
            "Targets & SL": f"T1: ₹{t1} | T2: ₹{t2} | SL: ₹{sl}" if pe_ltp > 0 else f"Spot Target: {round(live_price * 0.995, 1)} | SL: {round(live_price * 1.003, 1)}",
            "Why": f"[{feed_mode}] Bearish Breakdown (EMA9 < EMA21, ADX {adx}, RSI {rsi})",
            "Active_Symbol": f"{meta['opt_exchange']}:{pe_sym}",
            "Entry_LTP": pe_ltp,
        }

    bias = "Bullish Lean (EMA9 > EMA21)" if ema_9 > ema_21 else "Bearish Lean (EMA9 < EMA21)"
    return {
        **base_out,
        "Signal": "WAIT / NO BREAKOUT",
        "Trade Plan": f"{bias} • Watch {ce_sym if ema_9 > ema_21 else pe_sym}",
        "Risk Sizing": "-",
        "Targets & SL": f"ORB Range: {round(orb_low, 1)} – {round(orb_high, 1)}",
        "Why": f"[{feed_mode}] ADX {adx} | RSI {rsi} | Waiting for ORB breakout",
    }
