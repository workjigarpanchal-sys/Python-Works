#!/bin/bash
PROJECT_DIR="/home/jigar/projects/python/zerodha_dashboard"
cd "$PROJECT_DIR"

# Start Streamlit server in headless mode if not already running
if ! pgrep -f "streamlit run zerodha_live_dashboard.py" > /dev/null; then
    nohup "$PROJECT_DIR/venv/bin/streamlit" run "$PROJECT_DIR/zerodha_live_dashboard.py" \
        --server.port 8501 \
        --server.headless true > "$PROJECT_DIR/dashboard.log" 2>&1 &
    sleep 3
fi

# Open as a standalone desktop app window (uses Google Chrome or Chromium)
if command -v google-chrome > /dev/null; then
    google-chrome --app=http://localhost:8501 --class=ZerodhaDashboard &
elif command -v chromium-browser > /dev/null; then
    chromium-browser --app=http://localhost:8501 --class=ZerodhaDashboard &
else
    xdg-open http://localhost:8501 &
fi
