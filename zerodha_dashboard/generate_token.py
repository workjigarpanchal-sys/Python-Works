from urllib.parse import urlparse, parse_qs
from kiteconnect import KiteConnect
import config

kite = KiteConnect(api_key=config.KITE_API_KEY)

if __name__ == "__main__":
    login_url = kite.login_url()
    print("\n1. Copy and open this link in Chrome/Firefox:")
    print(login_url)
    print("\n2. Log in with your Zerodha ID, password, and 2FA.")
    print("3. After login, your browser will jump to a page (even if it says 'Unable to connect' or 'Site can't be reached').")
    redirected_url = input("\n4. Copy the FULL URL from your browser's address bar and paste it here:\n> ").strip()

    query = parse_qs(urlparse(redirected_url).query)
    request_token = query.get("request_token", [None])[0]

    if not request_token:
        print("\n[ERROR] Could not find 'request_token=' in the URL you pasted. Make sure you copied the entire address bar.")
    else:
        data = kite.generate_session(request_token, api_secret=config.KITE_API_SECRET)
        with open(config.TOKEN_FILE, "w") as f:
            f.write(data["access_token"])
        print(f"\n[SUCCESS] Token saved to {config.TOKEN_FILE}!")
