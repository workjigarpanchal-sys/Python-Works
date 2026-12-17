import os

BASE_DIR = "/home/jigar/projects/python/zerodha_dashboard"

KITE_API_KEY = "fdb3f2lt2sqjzfef"
KITE_API_SECRET = "ipofxf2y74vuqhbbjak3tprtz2jt7g8e"

TELEGRAM_BOT_TOKEN = "9237175600:AAHFq3vSBEcnQIdUoFTrD_aNsaW_3sesNwA"
TELEGRAM_CHAT_ID = "5701069456"

TOKEN_FILE = os.path.join(BASE_DIR, "kite_token.txt")
MAX_RISK_PER_TRADE_INR = 1500
DAILY_MAX_LOSS_INR = 3000
REFRESH_SECONDS = 15
