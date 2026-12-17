#!/usr/bin/env bash
cd ~/jigar-ai
source .venv/bin/activate

URL="http://127.0.0.1"":8080"

if ! curl -s "$URL" >/dev/null 2>&1; then
    nohup python3 ~/jigar-ai/jp_assistant.py > ~/jigar-ai/jp_runtime.log 2>&1 &
    for i in {1..20}; do
        sleep 0.5
        if curl -s "$URL" >/dev/null 2>&1; then
            break
        fi
    done
fi

BROWSER=$(command -v google-chrome || command -v google-chrome-stable || command -v chromium || command -v chromium-browser)
if [ -n "$BROWSER" ]; then
    "$BROWSER" --app="$URL" --user-data-dir="$HOME/.config/jp-hud-app" --class="JP-Neural-HUD" >/dev/null 2>&1 &
else
    xdg-open "$URL"
fi
