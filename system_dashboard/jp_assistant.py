from services_addon import get_services_status, control_local_service
PUSH_TO_TALK = False
from dev_stack_addon import scan_installed_stack, change_system_version
import csv, datetime, html, io, json, os, shutil, subprocess, sys, threading, time, urllib.parse, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import numpy as np, psutil, speech_recognition as sr
from faster_whisper import WhisperModel
from pydantic_ai import Agent
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider

class ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True

BASE_DIR = Path.home() / "jigar-ai"
VAULT_PATH = BASE_DIR / "vault.json"
LOGS_DIR = BASE_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
DASHBOARD_PORT = 8080
VOICE_ENABLED = True
CURRENT_MODEL = "qwen2.5:1.5b"
CHAT_HISTORY = list()
CHAT_HISTORY.append({"role": "ai", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": "JP Neural Core online. All systems operational."})

whisper_model = WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=8)

def speak(text: str):
    print(f"\n[JP]: {text}")
    if VOICE_ENABLED:
        threading.Thread(target=lambda: subprocess.run(("espeak-ng", "-s", "185", text), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), daemon=True).start()

def log_activity(category: str, action: str, details: str, status: str = "Completed"):
    now = datetime.datetime.now()
    log_file = LOGS_DIR / f"{now.strftime('%Y-%m-%d')}.json"
    entries = json.loads(log_file.read_text(encoding="utf-8")) if log_file.exists() else list()
    entries.append({"time": now.strftime("%I:%M:%S %p"), "category": category, "action": action, "details": details, "status": status})
    log_file.write_text(json.dumps(entries, indent=2), encoding="utf-8")

LAST_NET = {"time": time.time(), "recv": 0, "sent": 0}

def get_live_stats():
    global LAST_NET
    cpu = int(psutil.cpu_percent(interval=0.1))
    mem = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    net = psutil.net_io_counters()
    now_t = time.time()
    dt = max(0.5, now_t - LAST_NET["time"])

    if LAST_NET["recv"] == 0:
        dl_kbps, ul_kbps = 0.0, 0.0
    else:
        dl_kbps = round((net.bytes_recv - LAST_NET["recv"]) / 1024 / dt, 1)
        ul_kbps = round((net.bytes_sent - LAST_NET["sent"]) / 1024 / dt, 1)
    LAST_NET = {"time": now_t, "recv": net.bytes_recv, "sent": net.bytes_sent}

    up_sec = int(now_t - psutil.boot_time())
    hrs, mins = up_sec // 3600, (up_sec % 3600) // 60

    try:
        temps = psutil.sensors_temperatures()
        temp_c = int(next(iter(temps.values()))[0].current) if temps else 48
    except Exception:
        temp_c = 48

    try:
        bat = psutil.sensors_battery()
        bat_str = f"{int(bat.percent)}% {'⚡' if bat.power_plugged else '🔋'}" if bat else "AC"
    except Exception:
        bat_str = "AC"

    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except Exception:
        local_ip = "127.0.0.1"

    ignore = {"systemd", "kthreadd", "gnome-shell", "xorg", "xwayland", "pipewire", "wireplumber", "dbus-daemon", "pulseaudio", "gvfsd", "ibus-daemon", "gsd-", "at-spi", "xdg-"}
    seen = dict()
    for proc in psutil.process_iter(("pid", "name", "exe", "cpu_percent", "memory_info")):
        try:
            name = (proc.info.get("name") or "").strip()
            low = name.lower()
            if not name or any(low.startswith(ig) for ig in ignore):
                continue
            minfo = proc.info.get("memory_info")
            rss_mb = int((minfo.rss if minfo else 0) / (1024 * 1024))
            if rss_mb < 15:
                continue
            exe_p = proc.info.get("exe") or ""
            disk_mb = max(1, int(os.path.getsize(exe_p) / (1024 * 1024))) if exe_p and os.path.exists(exe_p) else 10
            c_pct = round(proc.info.get("cpu_percent") or 0.1, 1)
            if low not in seen:
                seen[low] = {"name": name[:15], "cpu": c_pct, "mem_mb": rss_mb, "disk_mb": disk_mb}
            else:
                seen[low]["mem_mb"] += rss_mb
                seen[low]["cpu"] = round(seen[low]["cpu"] + c_pct, 1)
        except Exception:
            pass

    procs = sorted(seen.values(), key=lambda x: x.get("mem_mb", 0), reverse=True)[:8]
    for pr in procs:
        pr["mem"] = f"{pr.get('mem_mb', 0)}MB"
        pr["disk"] = f"{pr.get('disk_mb', 0)}MB"
        pr["cpu_str"] = f"{pr.get('cpu', 0)}%"

    return {
        "cpu": cpu,
        "cores": psutil.cpu_count(logical=True) or 8,
        "ram_pct": int(mem.percent),
        "ram_used": round(mem.used / (1024**3), 1),
        "ram_tot": round(mem.total / (1024**3), 1),
        "disk_used": int(disk.used / (1024**3)),
        "disk_tot": int(disk.total / (1024**3)),
        "disk_pct": int(disk.percent),
        "dl_kbps": dl_kbps,
        "ul_kbps": ul_kbps,
        "local_ip": local_ip,
        "bat": bat_str,
        "uptime": f"{hrs}h {mins}m",
        "temp": f"{temp_c}°C",
        "health": max(70, 100 - int(cpu * 0.3)),
        "procs": procs,
        "chat": CHAT_HISTORY[-12:]
    }


def get_installed_apps():
    apps = list()
    for d in (Path("/usr/share/applications"), Path.home() / ".local/share/applications"):
        if d.exists():
            for f in sorted(d.glob("*.desktop"))[:45]:
                apps.append(f.stem)
    return sorted(set(apps))

def get_ollama_models():
    try:
        out = subprocess.check_output(("ollama", "list"), text=True).strip().splitlines()[1:]
        m = list(line.split()[0] for line in out if line.strip())
        return m if m else ("qwen2.5:1.5b", "qwen2.5-coder:7b")
    except Exception:
        return ("qwen2.5:1.5b", "qwen2.5-coder:7b")

def format_model_label(m: str) -> str:
    low = m.lower()
    if "1.5b" in low or "1b" in low or "0.5b" in low:
        return f"{m} — ⚡ ULTRA FAST (~0.8s) | Voice, Apps & Daily Tasks"
    if "coder" in low:
        return f"{m} — 🧠 DEEP CODER (~10s) | Code, Debugging, Git & SQL"
    if "3b" in low:
        return f"{m} — ⚖️ BALANCED (~2.5s) | General Chat & Summaries"
    if "7b" in low or "8b" in low:
        return f"{m} — 🔬 HEAVY (~14s) | Deep Analysis & Multi-Step Tasks"
    return f"{m} — 🤖 LOCAL MODEL | General Use"


ollama_endpoint = "http://" + "127.0.0.1:11434/v1"
model = OllamaModel(model_name=CURRENT_MODEL, provider=OllamaProvider(base_url=ollama_endpoint))
agent = Agent(model, instructions="Your name is JP. You are Jigar's local Ubuntu AI assistant. Keep replies brief and always use tools.")

def set_active_model(new_model: str):
    global CURRENT_MODEL, model, agent
    CURRENT_MODEL = new_model.strip()
    model = OllamaModel(model_name=CURRENT_MODEL, provider=OllamaProvider(base_url=ollama_endpoint))
    agent._model = model
    log_activity("System", "Switched AI Brain", CURRENT_MODEL)
    CHAT_HISTORY.append({"role": "ai", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": f"Switched brain to {CURRENT_MODEL}."})

def listen() -> str:
    r = sr.Recognizer()
    r.pause_threshold = 0.6
    try:
        with sr.Microphone(sample_rate=16000) as src:
            print("\nJP is listening... (Speak now, or press Ctrl+C to type)")
            r.adjust_for_ambient_noise(src, duration=0.3)
            audio = r.listen(src, timeout=10, phrase_time_limit=15)
            raw = audio.get_raw_data(convert_rate=16000, convert_width=2)
            arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            segs, _ = whisper_model.transcribe(arr, language="en", beam_size=1, vad_filter=True)
            txt = " ".join(s.text for s in segs).strip()
            if txt:
                print(f"\nJigar Said: {txt}")
                log_activity("Voice Input", "Spoken Command", txt)
                CHAT_HISTORY.append({"role": "user", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": txt})
                return txt
    except KeyboardInterrupt:
        pass
    except Exception as e:
        print(f"Voice notice: {e}")
    return input("Jigar (Type): ").strip()

def confirm_action(prompt_text: str) -> bool:
    speak(f"Confirmation needed: {prompt_text}. Type y or n.")
    return input(f"CONFIRM {prompt_text} (y/N): ").strip().lower() == "y"

@agent.tool_plain
def open_application(app_name: str) -> str:
    """Open desktop software (chrome, browser, firefox, vscode, files, calculator, settings, vlc)."""
    name = app_name.lower().strip()
    if "chrome" in name or "browser" in name:
        cmd = next((b for b in ("google-chrome", "google-chrome-stable", "chromium") if shutil.which(b)), "google-chrome")
    elif "code" in name:
        cmd = "code"
    elif "file" in name:
        cmd = "nautilus"
    elif "calc" in name:
        cmd = "gnome-calculator"
    elif "term" in name:
        cmd = "gnome-terminal"
    elif "setting" in name:
        cmd = "gnome-control-center"
    else:
        cmd = {"firefox": "firefox", "vlc": "vlc"}.get(name, name)
    try:
        subprocess.Popen((cmd,), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        log_activity("Application", f"Opened {app_name}", cmd)
        return f"Launched {app_name}."
    except Exception as e:
        return f"Could not open {app_name}: {e}"

@agent.tool_plain
def close_application(app_name: str) -> str:
    """Close or quit any running desktop software or browser."""
    name = app_name.lower().strip()
    proc_map = {"chrome": "chrome", "browser": "chrome", "firefox": "firefox", "vscode": "code", "code": "code", "files": "nautilus", "calculator": "gnome-calculator", "vlc": "vlc"}
    target = proc_map.get(name, name)
    if "python" in target:
        return "Cannot close JP core."
    res = subprocess.run(("pkill", "-if", target))
    log_activity("Application", f"Closed {app_name}", target)
    return f"Closed {app_name}." if res.returncode == 0 else f"{app_name} was not running."

@agent.tool_plain
def open_website(url: str) -> str:
    """Open any website URL in the browser."""
    clean = url.strip() if url.strip().startswith(("http://", "https://")) else "https://" + url.strip()
    webbrowser.open(clean)
    log_activity("Browser", "Opened Website", clean)
    return f"Opened {clean}"

@agent.tool_plain
def control_browser_and_tabs(action: str, query: str = "") -> str:
    """Control browser tabs: new_tab, close_tab, search."""
    a = action.lower().strip()
    if a == "search":
        webbrowser.open("https://" + "https://google.com" + urllib.parse.quote_plus(query))
    elif a == "new_tab":
        subprocess.run(("xdotool", "key", "ctrl+t"))
    elif a == "close_tab":
        subprocess.run(("xdotool", "key", "ctrl+w"))
    log_activity("Browser", a, query or "Tab action")
    return f"Completed {a}"

@agent.tool_plain
def manage_git(action: str, repo_path: str = ".", commit_msg: str = "Update code") -> str:
    """Run Git commands: status, diff, pull, or commit."""
    repo = os.path.expanduser(repo_path)
    act = action.lower().strip()
    try:
        if act == "status":
            return subprocess.check_output(("git", "-C", repo, "status", "-s"), text=True).strip() or "Working tree clean."
        if act == "diff":
            return subprocess.check_output(("git", "-C", repo, "diff", "--stat"), text=True).strip() or "No diff."
        if act == "pull":
            return subprocess.check_output(("git", "-C", repo, "pull"), text=True).strip()
        if act == "commit" and confirm_action(f"Commit & push in {repo}"):
            subprocess.run(("git", "-C", repo, "add", "."), check=True)
            subprocess.run(("git", "-C", repo, "commit", "-m", commit_msg), check=True)
            return subprocess.check_output(("git", "-C", repo, "push"), stderr=subprocess.STDOUT, text=True).strip() or "Pushed."
        return "Cancelled or invalid git action."
    except Exception as e:
        return f"Git error: {e}"

@agent.tool_plain
def manage_port(port: int, kill: bool = False) -> str:
    """Inspect or kill a process using a port (e.g. 3000, 8000)."""
    found = list()
    for proc in psutil.process_iter(("pid", "name")):
        try:
            for c in proc.net_connections(kind="inet"):
                if c.laddr.port == int(port):
                    found.append((proc.info.get("pid"), proc.info.get("name"), proc))
        except Exception:
            pass
    if not found:
        return f"Port {port} is free."
    summary = ", ".join(f"{n} (PID {pid})" for pid, n, _ in found)
    if kill:
        for _, _, pr in found:
            pr.terminate()
        log_activity("Dev: Port", f"Freed Port {port}", summary)
        return f"Terminated {summary} on port {port}."
    return f"Port {port} used by: {summary}"

@agent.tool_plain
def manage_docker(action: str, container_name: str = "") -> str:
    """Manage Docker containers: ps, logs, restart, stop."""
    act = action.lower().strip()
    try:
        if act in ("ps", "list"):
            return subprocess.check_output(("docker", "ps", "--format", "table {{.Names}}\t{{.Status}}\t{{.Ports}}"), text=True).strip() or "No containers running."
        if act == "logs" and container_name:
            return subprocess.check_output(("docker", "logs", "--tail", "25", container_name), stderr=subprocess.STDOUT, text=True).strip()[-3000:]
        if act in ("restart", "stop") and container_name:
            subprocess.run(("docker", act, container_name), check=True)
            return f"Container {container_name} {act}ed."
        return "Specify ps, logs, restart, or stop."
    except Exception as e:
        return f"Docker error: {e}"

@agent.tool_plain
def debug_clipboard_code() -> str:
    """Read copied code or error stack trace from clipboard and debug it."""
    clip = subprocess.check_output(("xclip", "-selection", "clipboard", "-o"), text=True).strip()
    if not clip:
        return "Clipboard is empty."
    coder = OllamaModel(model_name="qwen2.5-coder:7b", provider=OllamaProvider(base_url=ollama_endpoint))
    c_agent = Agent(coder, instructions="Senior engineer: find root cause of this error/code and give a concise fix.")
    res = c_agent.run_sync(f"Debug this:\n{clip[:4000]}")
    log_activity("Dev: Debugger", "Analyzed Clipboard", f"{len(clip)} chars")
    return str(res.output)

@agent.tool_plain
def read_clipboard() -> str:
    """Read text currently copied on clipboard."""
    return subprocess.check_output(("xclip", "-selection", "clipboard", "-o"), text=True).strip()[:4000] or "Clipboard empty."

@agent.tool_plain
def read_screen_text() -> str:
    """Scan current screen text via OCR."""
    subprocess.run(("gnome-screenshot", "-f", "/tmp/jp_screen.png"), check=True)
    return subprocess.check_output(("tesseract", "/tmp/jp_screen.png", "stdout", "--oem", "1"), stderr=subprocess.DEVNULL, text=True).strip()[:4000] or "No text found."

@agent.tool_plain
def organize_files(directory: str) -> str:
    """Organize files in a directory into subfolders."""
    t = Path(os.path.expanduser(directory))
    if not t.exists():
        return "Folder not found."
    cats = {"Documents": {".pdf", ".docx", ".txt", ".xlsx", ".csv"}, "Images": {".jpg", ".jpeg", ".png", ".gif"}, "Videos": {".mp4", ".mkv"}, "Code": {".py", ".js", ".php", ".java", ".go"}}
    cnt = 0
    for f in t.iterdir():
        if f.is_file():
            d = next((k for k, v in cats.items() if f.suffix.lower() in v), "Others")
            (t / d).mkdir(exist_ok=True)
            shutil.move(str(f), str(t / d / f.name))
            cnt += 1
    log_activity("Files", "Sorted Folder", f"{cnt} files in {t}")
    return f"Organized {cnt} files."

@agent.tool_plain
def control_system(setting: str, value: str) -> str:
    """Set volume (0-100), brightness (10-100), or theme (dark/light)."""
    s, v = setting.lower(), value.lower()
    if s == "volume":
        subprocess.run(("pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{int(v)}%"))
    elif s == "brightness":
        subprocess.run(("brightnessctl", "set", f"{int(v)}%"))
    elif s == "theme":
        subprocess.run(("gsettings", "set", "org.gnome.desktop.interface", "color-scheme", "prefer-dark" if v == "dark" else "default"))
    log_activity("System", f"Set {setting}", value)
    return f"Set {setting} to {value}"

LT, GT = chr(60), chr(62)

def el(tag, body="", attrs="", void=False):
    a = (" " + attrs.strip()) if attrs.strip() else ""
    return f"{LT}{tag}{a}{GT}" if void else f"{LT}{tag}{a}{GT}{body}{LT}/{tag}{GT}"

HUD_CSS = """
:root { --cyan:#00f3ff; --purple:#a855f7; --amber:#f59e0b; --green:#10b981; --card:rgba(9,18,36,0.92); --border:rgba(0,243,255,0.25); }
* { box-sizing:border-box; margin:0; padding:0; }
body { background:radial-gradient(circle at 50% 35%, #091d36 0%, #03060e 80%); color:#e2e8f0; font-family:'Segoe UI',system-ui,monospace; min-height:100vh; display:flex; flex-direction:column; padding:12px 18px; }
.topbar { display:flex; justify-content:space-between; align-items:center; background:var(--card); border:1px solid var(--border); border-radius:10px; padding:10px 18px; margin-bottom:12px; flex-wrap:wrap; gap:10px; }
.brand { display:flex; align-items:center; gap:10px; }
.brand img { width:32px; height:32px; border-radius:8px; }
.brand h1 { font-size:1.1rem; letter-spacing:2px; color:var(--cyan); }
.badge-live { background:rgba(16,185,129,0.15); border:1px solid var(--green); color:var(--green); padding:3px 10px; border-radius:99px; font-size:0.72rem; }
.sys-pills { display:flex; gap:10px; font-size:0.75rem; color:#94a3b8; align-items:center; flex-wrap:wrap; }
.clock-time { font-size:1.2rem; font-weight:700; color:var(--cyan); letter-spacing:2px; text-align:right; }
.clock-date { font-size:0.7rem; color:#64748b; text-align:right; }
.main-grid { display:grid; grid-template-columns:310px 1fr 350px; gap:14px; flex:1; }
@media(max-width:1100px) { .main-grid { grid-template-columns:1fr; } }
.panel { background:var(--card); border:1px solid var(--border); border-radius:12px; padding:14px; display:flex; flex-direction:column; gap:10px; }
.ptitle { font-size:0.76rem; letter-spacing:2px; color:var(--cyan); border-bottom:1px solid rgba(0,243,255,0.15); padding-bottom:6px; display:flex; justify-content:space-between; }
.health-card { display:flex; align-items:center; gap:12px; background:rgba(0,243,255,0.05); padding:10px; border-radius:8px; border:1px solid rgba(0,243,255,0.15); }
.health-ring { width:42px; height:42px; border-radius:50%; border:3px solid var(--green); display:flex; align-items:center; justify-content:center; font-weight:bold; color:var(--green); }
.mini-grid { display:grid; grid-template-columns:1fr 1fr; gap:8px; }
.mcard { background:rgba(4,10,22,0.8); border:1px solid rgba(255,255,255,0.08); border-radius:8px; padding:8px; }
.mcard-hdr { display:flex; justify-content:space-between; font-size:0.72rem; margin-bottom:4px; }
.proc-row { display:flex; justify-content:space-between; font-size:0.75rem; padding:5px 0; border-bottom:1px solid rgba(255,255,255,0.05); align-items:center; }
.center-stage { display:flex; flex-direction:column; align-items:center; justify-content:space-between; }
.metrics-bar { display:grid; grid-template-columns:repeat(4,1fr); gap:10px; width:100%; }
.metric-pill { background:var(--card); border:1px solid var(--border); border-radius:8px; padding:8px; text-align:center; }
.metric-pill b { display:block; font-size:1.05rem; color:var(--cyan); }
.metric-pill small { font-size:0.65rem; color:#64748b; }
.chat-feed { flex:1; overflow-y:auto; max-height:340px; display:flex; flex-direction:column; gap:8px; }
.msg { padding:8px 11px; border-radius:8px; font-size:0.8rem; line-height:1.4; white-space:pre-wrap; }
.msg-ai { background:rgba(0,243,255,0.08); border-left:3px solid var(--cyan); }
.msg-user { background:rgba(168,85,247,0.12); border-right:3px solid var(--purple); text-align:right; }
.msg small { display:block; font-size:0.62rem; color:#64748b; margin-top:3px; }
.quick-chips { display:flex; flex-wrap:wrap; gap:5px; }
.qchip { background:rgba(0,243,255,0.08); border:1px solid rgba(0,243,255,0.3); color:var(--cyan); padding:4px 8px; border-radius:5px; font-size:0.7rem; cursor:pointer; }
.qchip:hover { background:var(--cyan); color:#000; }
.cmd-box { display:flex; gap:6px; }
.cmd-box input { flex:1; background:#030712; border:1px solid var(--cyan); color:#fff; padding:8px 10px; border-radius:6px; font-size:0.82rem; }
.cmd-box button { background:var(--cyan); color:#000; border:none; padding:0 12px; border-radius:6px; font-weight:bold; cursor:pointer; }
.dock { display:flex; justify-content:center; gap:10px; margin-top:12px; flex-wrap:wrap; }
.dock-btn { background:var(--card); border:1px solid var(--border); color:var(--cyan); padding:7px 14px; border-radius:8px; font-size:0.75rem; cursor:pointer; text-decoration:none; }
.dock-btn:hover { background:var(--cyan); color:#000; font-weight:bold; }
.modal { display:none; position:fixed; inset:40px; background:#060d1f; border:1px solid var(--cyan); border-radius:12px; padding:20px; z-index:99; overflow-y:auto; box-shadow:0 0 40px rgba(0,0,0,0.9); }
.app-pill { background:rgba(0,243,255,0.1); border:1px solid var(--border); color:#e2e8f0; padding:6px 12px; border-radius:6px; margin:4px; cursor:pointer; font-size:0.78rem; }
.app-pill:hover { background:var(--cyan); color:#000; }
table { width:100%; border-collapse:collapse; margin-top:12px; font-size:0.82rem; }
th, td { padding:8px; border-bottom:1px solid #1e293b; text-align:left; }
"""

HUD_JS = """
let coreState = "idle", pendingAct = "";
function openModal(id) { closeModals(); document.getElementById(id).style.display = 'block'; }
function closeModals() { document.querySelectorAll('.modal').forEach(m => m.style.display = 'none'); }
function askPower(act, msg) {
  pendingAct = act; document.getElementById("confirmMsg").innerText = msg; openModal("confirmModal");
  document.getElementById("confirmYesBtn").onclick = async () => {
    closeModals(); await fetch("/api/power", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({action:pendingAct}) });
    if (pendingAct === "ai_off") document.body.innerHTML = "JP NEURAL CORE OFFLINE";
  };
}
setInterval(() => { const d = new Date(); document.getElementById('clkTime').innerText = d.toTimeString().split(' ').at(0); document.getElementById('clkDate').innerText = d.toDateString().toUpperCase(); }, 1000);
const hist = { cpu:Array.of(20,25,22,30,28,35,25), ram:Array.of(40,42,41,43,42,44,43), net:Array.of(10,15,12,20,18,14,16), gpu:Array.of(15,18,14,22,19,17,20) };
function drawWave(id, arr, color) { const c = document.getElementById(id), ctx = c.getContext('2d'); ctx.clearRect(0,0,c.width,c.height); ctx.strokeStyle = color; ctx.lineWidth = 1.8; ctx.beginPath(); arr.forEach((v, i) => { const x = (i/(arr.length-1))*c.width, y = c.height - (v/100)*c.height; i===0 ? ctx.moveTo(x,y) : ctx.lineTo(x,y); }); ctx.stroke(); }
function renderChat(msgs) {
  const f = document.getElementById('chatFeed'); f.innerHTML = '';
  msgs.forEach(m => {
    const div = document.createElement('div'); div.className = 'msg ' + (m.role==='ai'?'msg-ai':'msg-user');
    div.textContent = m.text;
    const sm = document.createElement('small'); sm.textContent = m.time; div.appendChild(sm);
    f.appendChild(div);
  });
  f.scrollTop = f.scrollHeight;
}
async function refreshStats() {
  try {
    const r = await fetch('/api/stats'); const d = await r.json();
    document.getElementById('cpuTxt').innerText = d.cpu + '%'; document.getElementById('ramTxt').innerText = d.ram_pct + '%';
    document.getElementById('netTxt').innerText = d.net_mb + 'MB'; document.getElementById('mRam').innerText = d.ram_used + ' / ' + d.ram_tot + 'GB';
    document.getElementById('upVal').innerText = d.uptime; document.getElementById('tmpVal').innerText = d.temp; document.getElementById('healthVal').innerText = d.health;
    hist.cpu.push(d.cpu); hist.cpu.shift(); hist.ram.push(d.ram_pct); hist.ram.shift(); hist.net.push(Math.min(100,(d.net_mb%80)+15)); hist.net.shift(); hist.gpu.push(Math.min(100,d.cpu+8)); hist.gpu.shift();
    drawWave('cpuChart', hist.cpu, '#00f3ff'); drawWave('ramChart', hist.ram, '#a855f7'); drawWave('netChart', hist.net, '#10b981'); drawWave('gpuChart', hist.gpu, '#f59e0b');
    const pl = document.getElementById('procList'); pl.innerHTML = '';
    d.procs.forEach(pr => {
      const row = document.createElement('div'); row.className = 'proc-row';
      const left = document.createElement('b'); left.textContent = pr.name;
      const right = document.createElement('span'); right.style.cssText = 'display:flex;align-items:center;gap:6px;';
      const s1 = document.createElement('small'); s1.style.color = 'var(--cyan)'; s1.textContent = pr.mem;
      const s2 = document.createElement('small'); s2.style.color = '#94a3b8'; s2.textContent = '/ ' + pr.disk;
      const btn = document.createElement('button'); btn.textContent = 'X';
      btn.style.cssText = 'background:rgba(239,68,68,0.2);border:1px solid #ef4444;color:#f87171;padding:1px 6px;border-radius:4px;font-size:0.65rem;cursor:pointer;';
      btn.onclick = () => closeRunningApp(pr.name);
      right.append(s1, s2, btn); row.append(left, right); pl.appendChild(row);
    });
    renderChat(d.chat);
  } catch(e) {}
}
setInterval(refreshStats, 3000); refreshStats();
async function closeRunningApp(name) { await fetch("/api/kill_app", { method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({name}) }); refreshStats(); }
async function sendCmd(txt) { document.getElementById('coreStatus').innerText = 'PROCESSING...'; const r = await fetch('/api/cmd', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({cmd:txt}) }); const d = await r.json(); renderChat(d.chat); document.getElementById('coreStatus').innerText = 'STANDBY'; }
function submitCmd() { const i = document.getElementById('cmdInput'); if(!i.value.trim()) return; const v = i.value; i.value=''; sendCmd(v); }

async function triggerVoice() { const b = document.getElementById("micBtn"); b.innerText = "REC..."; coreState = "listening"; document.getElementById("coreStatus").innerText = "LISTENING..."; try { const r = await fetch("/api/voice", {method:"POST"}); const d = await r.json(); renderChat(d.chat); } catch(e) {} b.innerText = "MIC"; coreState = "idle"; document.getElementById("coreStatus").innerText = "STANDBY"; }
async function switchModel(m) { const r = await fetch("/api/model", {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({model:m})}); const d = await r.json(); renderChat(d.chat); }
async function restartAI() { document.getElementById("coreStatus").innerText = "REBOOTING..."; try { await fetch("/api/restart", {method:"POST"}); } catch(e) {} setTimeout(() => location.reload(), 2200); }
const cc = document.getElementById('coreCanvas'), cx = cc.getContext('2d'); let ang = 0;
function animCore() {
cx.clearRect(0,0,310,310); ang += 0.015;
Array.of(130, 105, 80, 58).forEach((r, idx) => { cx.beginPath(); cx.strokeStyle = idx%2===0 ? 'rgba(0,243,255,0.45)' : 'rgba(56,189,248,0.22)'; cx.lineWidth = idx===1 ? 3 : 1.5; const st = ang * (idx%2===0 ? 1 : -1.3); cx.arc(155, 155, r, st, st + Math.PI * 1.65); cx.stroke(); });
const g = cx.createRadialGradient(155,155,5,155,155,46); g.addColorStop(0, coreState==="listening" ? "rgba(168,85,247,0.95)" : "rgba(0,243,255,0.85)"); g.addColorStop(1, "rgba(0,243,255,0)");
cx.fillStyle = g; cx.beginPath(); cx.arc(155,155,46,0,Math.PI*2); cx.fill(); cx.fillStyle = '#fff'; cx.font = 'bold 12px monospace'; cx.textAlign = 'center'; cx.fillText('J.P. CORE', 155, 159);
requestAnimationFrame(animCore);
}
animCore();

(function(){
  if (document.getElementById('svcMgrBtn')) return;

  // 1. Voice Mode Toggle Button (Top-Left floating pill)
  const vbtn = document.createElement('button');
  vbtn.id = 'voiceModeBtn';
  vbtn.innerText = '🎙️ AUTO-LISTEN';
  vbtn.title = 'Toggle Hands-Free Listening vs Push-to-Talk';
  vbtn.style.cssText = 'position:fixed;bottom:18px;left:155px;z-index:9999;background:#091224;color:#a855f7;border:2px solid #a855f7;padding:10px 14px;border-radius:10px;font-weight:bold;cursor:pointer;box-shadow:0 0 16px rgba(168,85,247,0.3);';
  vbtn.onclick = async () => {
    const r = await fetch('/api/voice_mode', {method:'POST'});
    const d = await r.json();
    vbtn.innerText = d.ptt ? '🔇 PUSH-TO-TALK' : '🎙️ AUTO-LISTEN';
    vbtn.style.color = d.ptt ? '#f59e0b' : '#a855f7';
    vbtn.style.borderColor = d.ptt ? '#f59e0b' : '#a855f7';
  };
  document.body.appendChild(vbtn);

  // 2. Services Manager Button (Bottom-Right next to Dev Stack)
  const sbtn = document.createElement('button');
  sbtn.id = 'svcMgrBtn';
  sbtn.innerText = '🛢️ DB & SERVICES';
  sbtn.style.cssText = 'position:fixed;bottom:18px;right:245px;z-index:9999;background:#091224;color:#f59e0b;border:2px solid #f59e0b;padding:10px 16px;border-radius:10px;font-weight:bold;cursor:pointer;box-shadow:0 0 16px rgba(245,158,11,0.3);';
  document.body.appendChild(sbtn);

  // 3. Services Modal
  const smodal = document.createElement('div');
  smodal.id = 'svcOverlay';
  smodal.style.cssText = 'display:none;position:fixed;inset:42px;z-index:10000;background:#060d1f;border:2px solid #f59e0b;border-radius:14px;padding:22px;overflow-y:auto;color:#e2e8f0;font-family:monospace;box-shadow:0 0 50px #000;';
  smodal.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #f59e0b44;padding-bottom:10px;"><h2 style="color:#f59e0b;margin:0;">LOCAL DATABASES & BACKGROUND SERVICES</h2><button id="closeSvcModal" style="background:#ef4444;color:#fff;border:none;padding:6px 14px;border-radius:6px;cursor:pointer;font-weight:bold;">CLOSE [X]</button></div><div id="svcMsg" style="color:#00ff88;margin:10px 0;"></div><table style="width:100%;border-collapse:collapse;margin-top:10px;"><thead><tr style="color:#fcd34d;border-bottom:1px solid #1e293b;"><th style="padding:10px;text-align:left;">Service</th><th style="padding:10px;text-align:left;">System Unit</th><th style="padding:10px;text-align:left;">Status</th><th style="padding:10px;text-align:left;">Controls</th></tr></thead><tbody id="svcTblBody"></tbody></table>';
  document.body.appendChild(smodal);

  document.getElementById('closeSvcModal').onclick = () => smodal.style.display = 'none';

  async function runSvc(unit, action) {
    document.getElementById('svcMsg').innerText = 'Running ' + action + ' on ' + unit + '...';
    const r = await fetch('/api/service_action', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({unit:unit, action:action})});
    const d = await r.json();
    document.getElementById('svcMsg').innerText = d.message;
    renderServices(d.services);
  }

  function renderServices(list) {
    const tb = document.getElementById('svcTblBody');
    tb.innerHTML = '';
    list.forEach(s => {
      const tr = document.createElement('tr');
      tr.style.borderBottom = '1px solid #1e293b';

      const td1 = document.createElement('td'); td1.style.padding = '10px'; td1.innerHTML = '<b>' + s.label + '</b>';
      const td2 = document.createElement('td'); td2.style.padding = '10px'; td2.textContent = s.unit || '-';
      const td3 = document.createElement('td'); td3.style.padding = '10px';
      const isUp = s.state === 'active';
      td3.style.color = isUp ? '#10b981' : (s.state === 'not-installed' ? '#64748b' : '#ef4444');
      td3.innerHTML = '<b>' + s.state.toUpperCase() + '</b>';

      const td4 = document.createElement('td'); td4.style.padding = '10px';
      if (s.unit) {
        ['start', 'restart', 'stop'].forEach(act => {
          const b = document.createElement('button');
          b.textContent = act.toUpperCase();
          b.style.cssText = 'margin-right:6px;padding:4px 10px;border-radius:5px;border:1px solid #00f3ff;background:#030712;color:#00f3ff;cursor:pointer;font-size:0.72rem;font-weight:bold;';
          b.addEventListener('click', () => runSvc(s.unit, act));
          td4.appendChild(b);
        });
      } else {
        td4.innerHTML = '<span style="color:#64748b;">Not Installed</span>';
      }

      tr.append(td1, td2, td3, td4);
      tb.appendChild(tr);
    });
  }

  sbtn.onclick = async () => {
    smodal.style.display = 'block';
    const r = await fetch('/api/services');
    const d = await r.json();
    renderServices(d.services);
  };
})();


(function(){
  if (document.getElementById('sysExtraBar')) return;
  const healthCard = document.querySelector('.health-card');
  if (healthCard) {
    const extra = document.createElement('div');
    extra.id = 'sysExtraBar';
    extra.style.cssText = 'display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:0.72rem;background:rgba(4,10,22,0.85);padding:8px;border-radius:8px;border:1px solid rgba(0,243,255,0.18);';
    extra.innerHTML = '<div>💾 SSD: <b id="ssdVal" style="color:#00f3ff;">--</b></div><div>🔋 PWR: <b id="batVal" style="color:#10b981;">--</b></div><div>🌐 IP: <b id="ipVal" style="color:#a855f7;">--</b></div><div>⚡ NET: <b id="netSpeedVal" style="color:#f59e0b;">0 / 0 KB/s</b></div>';
    healthCard.insertAdjacentElement('afterend', extra);
  }

  const origRefresh = window.refreshStats;
  window.refreshStats = async function() {
    try {
      const r = await fetch('/api/stats');
      const d = await r.json();
      if (document.getElementById('cpuTxt')) document.getElementById('cpuTxt').innerText = d.cpu + '% (' + d.cores + 'T)';
      if (document.getElementById('ramTxt')) document.getElementById('ramTxt').innerText = d.ram_pct + '%';
      if (document.getElementById('netTxt')) document.getElementById('netTxt').innerText = '↓' + d.dl_kbps + 'K';
      if (document.getElementById('mRam')) document.getElementById('mRam').innerText = d.ram_used + ' / ' + d.ram_tot + 'GB';
      if (document.getElementById('upVal')) document.getElementById('upVal').innerText = d.uptime;
      if (document.getElementById('tmpVal')) document.getElementById('tmpVal').innerText = d.temp;
      if (document.getElementById('healthVal')) document.getElementById('healthVal').innerText = d.health;
      if (document.getElementById('ssdVal')) document.getElementById('ssdVal').innerText = d.disk_used + '/' + d.disk_tot + 'GB (' + d.disk_pct + '%)';
      if (document.getElementById('batVal')) document.getElementById('batVal').innerText = d.bat;
      if (document.getElementById('ipVal')) document.getElementById('ipVal').innerText = d.local_ip;
      if (document.getElementById('netSpeedVal')) document.getElementById('netSpeedVal').innerText = '↓' + d.dl_kbps + ' ↑' + d.ul_kbps + ' KB/s';

      if (typeof hist !== 'undefined' && typeof drawWave === 'function') {
        hist.cpu.push(d.cpu); hist.cpu.shift();
        hist.ram.push(d.ram_pct); hist.ram.shift();
        hist.net.push(Math.min(100, (d.dl_kbps / 50) + 10)); hist.net.shift();
        hist.gpu.push(Math.min(100, d.cpu + 8)); hist.gpu.shift();
        drawWave('cpuChart', hist.cpu, '#00f3ff');
        drawWave('ramChart', hist.ram, '#a855f7');
        drawWave('netChart', hist.net, '#10b981');
        drawWave('gpuChart', hist.gpu, '#f59e0b');
      }

      const pl = document.getElementById('procList');
      if (pl && d.procs) {
        pl.innerHTML = '';
        d.procs.forEach(pr => {
          const row = document.createElement('div');
          row.className = 'proc-row';
          const left = document.createElement('span');
          left.innerHTML = '<b>' + pr.name + '</b> <small style="color:#f59e0b;">' + (pr.cpu_str || '') + '</small>';
          const right = document.createElement('span');
          right.style.cssText = 'display:flex;align-items:center;gap:6px;';
          const s1 = document.createElement('small'); s1.style.color = 'var(--cyan)'; s1.textContent = pr.mem;
          const s2 = document.createElement('small'); s2.style.color = '#94a3b8'; s2.textContent = '/ ' + pr.disk;
          const btn = document.createElement('button'); btn.textContent = '✕';
          btn.style.cssText = 'background:rgba(239,68,68,0.2);border:1px solid #ef4444;color:#f87171;padding:1px 6px;border-radius:4px;font-size:0.65rem;cursor:pointer;';
          btn.onclick = () => closeRunningApp(pr.name);
          right.append(s1, s2, btn);
          row.append(left, right);
          pl.appendChild(row);
        });
      }
      if (typeof renderChat === 'function' && d.chat) renderChat(d.chat);
    } catch(e) {}
  };
  window.refreshStats();
})();


(function(){
  if (document.getElementById('hudRefreshBtn')) return;
  const rbtn = document.createElement('button');
  rbtn.id = 'hudRefreshBtn';
  rbtn.innerText = '🔄 REFRESH';
  rbtn.title = 'Refresh Dashboard & Sync Live Stats';
  rbtn.style.cssText = 'position:fixed;bottom:18px;left:18px;z-index:9999;background:#091224;color:#10b981;border:2px solid #10b981;padding:10px 16px;border-radius:10px;font-weight:bold;cursor:pointer;box-shadow:0 0 16px rgba(16,185,129,0.3);';
  rbtn.onclick = () => { rbtn.innerText = '⏳ SYNCING...'; location.reload(); };
  document.body.appendChild(rbtn);
})();


(function(){
  if (document.getElementById('devStackBtn')) return;
  const btn = document.createElement('button');
  btn.id = 'devStackBtn';
  btn.innerText = '⚡ DEV STACK & VERSIONS';
  btn.style.cssText = 'position:fixed;bottom:18px;right:18px;z-index:9999;background:#091224;color:#00f3ff;border:2px solid #00f3ff;padding:10px 16px;border-radius:10px;font-weight:bold;cursor:pointer;box-shadow:0 0 18px rgba(0,243,255,0.35);';
  document.body.appendChild(btn);

  const modal = document.createElement('div');
  modal.id = 'devStackOverlay';
  modal.style.cssText = 'display:none;position:fixed;inset:36px;z-index:10000;background:#060d1f;border:2px solid #00f3ff;border-radius:14px;padding:22px;overflow-y:auto;color:#e2e8f0;font-family:monospace;box-shadow:0 0 50px #000;';
  modal.innerHTML = '<div style="display:flex;justify-content:space-between;align-items:center;border-bottom:1px solid #00f3ff44;padding-bottom:10px;"><h2 style="color:#00f3ff;margin:0;">INSTALLED DEV STACK & VERSION MANAGER</h2><button id="closeDevModal" style="background:#ef4444;color:#fff;border:none;padding:6px 14px;border-radius:6px;cursor:pointer;font-weight:bold;">CLOSE [X]</button></div><div id="devMsg" style="color:#00ff88;margin:10px 0;"></div><table style="width:100%;border-collapse:collapse;margin-top:10px;"><thead><tr style="color:#7dd3fc;border-bottom:1px solid #1e293b;"><th style="padding:10px;text-align:left;">Software</th><th style="padding:10px;text-align:left;">Type</th><th style="padding:10px;text-align:left;">Current Running Version</th><th style="padding:10px;text-align:left;">Change Version</th></tr></thead><tbody id="devTblBody"></tbody></table>';
  document.body.appendChild(modal);

  document.getElementById('closeDevModal').onclick = () => modal.style.display = 'none';

  async function applyVer(tool) {
    const ver = document.getElementById('ver_' + tool).value;
    document.getElementById('devMsg').innerText = 'Switching ' + tool + ' to ' + ver + '...';
    const r = await fetch('/api/switch_version', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({tool:tool, version:ver})});
    const d = await r.json();
    document.getElementById('devMsg').innerText = d.message;
    renderStack(d.stack);
  }

  function renderStack(list) {
    const tb = document.getElementById('devTblBody');
    tb.innerHTML = '';
    list.forEach(item => {
      const tr = document.createElement('tr');
      tr.style.borderBottom = '1px solid #1e293b';

      const td1 = document.createElement('td');
      td1.style.padding = '10px';
      td1.innerHTML = '<b>' + item.name + '</b>';

      const td2 = document.createElement('td');
      td2.style.padding = '10px';
      td2.textContent = item.cat;

      const td3 = document.createElement('td');
      td3.style.padding = '10px';
      td3.style.color = item.active === 'Not Installed' ? '#64748b' : '#00ff88';
      td3.textContent = item.active;

      const td4 = document.createElement('td');
      td4.style.padding = '10px';

      if (item.versions && item.versions.length > 0) {
        const sel = document.createElement('select');
        sel.id = 'ver_' + item.tool;
        sel.style.cssText = 'background:#030712;color:#00f3ff;border:1px solid #00f3ff;padding:5px 8px;border-radius:5px;margin-right:8px;';
        item.versions.forEach(v => {
          const opt = document.createElement('option');
          opt.value = v;
          opt.textContent = v;
          sel.appendChild(opt);
        });
        const applyBtn = document.createElement('button');
        applyBtn.textContent = 'APPLY';
        applyBtn.style.cssText = 'background:#00f3ff;color:#000;border:none;padding:5px 12px;border-radius:5px;font-weight:bold;cursor:pointer;';
        applyBtn.addEventListener('click', () => applyVer(item.tool));
        td4.appendChild(sel);
        td4.appendChild(applyBtn);
      } else {
        td4.innerHTML = '<span style="color:#64748b;">System Managed</span>';
      }

      tr.appendChild(td1);
      tr.appendChild(td2);
      tr.appendChild(td3);
      tr.appendChild(td4);
      tb.appendChild(tr);
    });
  }

  btn.onclick = async () => {
    modal.style.display = 'block';
    const r = await fetch('/api/dev_stack');
    const d = await r.json();
    renderStack(d.stack);
  };
})();

"""
def build_hud_page(selected_date, options_html, logs_html, apps_html, models_html):
    head = el("head", el("meta", attrs='charset="UTF-8"', void=True) + el("title", "JP NEURAL HUD // JIGAR-PC") + el("link", attrs='rel="icon" href="/icon.png"', void=True) + el("style", HUD_CSS))
    topbar = el("div",
    el("div", el("img", attrs='src="/icon.png"', void=True) + el("h1", "J.P. NEURAL AI") + el("span", "ONLINE", 'class="badge-live"'), 'class="brand"') +
    el("div",
    el("span", "BRAIN: " + el("select", models_html, 'id="modelSelect" onchange="switchModel(this.value)" style="background:#030712;color:var(--cyan);border:1px solid var(--cyan);padding:3px 8px;border-radius:5px;font-size:0.74rem;"')) +
    el("button", "RESTART AI", 'onclick="restartAI()" style="background:rgba(245,158,11,0.18);border:1px solid var(--amber);color:var(--amber);padding:4px 10px;border-radius:5px;font-size:0.72rem;font-weight:bold;cursor:pointer;"') +
    el("button", "AI OFF", 'onclick="askPower(\'ai_off\',\'Shut down JP Assistant completely?\')" style="background:rgba(239,68,68,0.18);border:1px solid #ef4444;color:#f87171;padding:4px 10px;border-radius:5px;font-size:0.72rem;font-weight:bold;cursor:pointer;"'),
    'class="sys-pills"') +
    el("div", el("div", "--:--:--", 'class="clock-time" id="clkTime"') + el("div", "---", 'class="clock-date" id="clkDate"')),
    'class="topbar"')
    left_panel = el("div",
    el("div", el("span", "SYSTEM MONITOR") + el("span", "LIVE", 'style="color:var(--green);"'), 'class="ptitle"') +
    el("div", el("div", "98", 'class="health-ring" id="healthVal"') + el("div", el("div", "System Health", 'style="font-weight:bold;font-size:0.85rem;"') + el("div", "UPTIME: " + el("span", "--", 'id="upVal"') + " | " + el("span", "--", 'id="tmpVal"'), 'style="font-size:0.72rem;color:#94a3b8;"')), 'class="health-card"') +
    el("div",
    el("div", el("div", el("span", "CPU") + el("b", "0%", 'style="color:var(--cyan);" id="cpuTxt"'), 'class="mcard-hdr"') + el("canvas", "", 'id="cpuChart" width="115" height="40"'), 'class="mcard"') +
    el("div", el("div", el("span", "MEMORY") + el("b", "0%", 'style="color:var(--purple);" id="ramTxt"'), 'class="mcard-hdr"') + el("canvas", "", 'id="ramChart" width="115" height="40"'), 'class="mcard"') +
    el("div", el("div", el("span", "NETWORK") + el("b", "0MB", 'style="color:var(--green);" id="netTxt"'), 'class="mcard-hdr"') + el("canvas", "", 'id="netChart" width="115" height="40"'), 'class="mcard"') +
    el("div", el("div", el("span", "GPU") + el("b", "IRIS Xe", 'style="color:var(--amber);"'), 'class="mcard-hdr"') + el("canvas", "", 'id="gpuChart" width="115" height="40"'), 'class="mcard"'),
    'class="mini-grid"') +
    el("div", el("span", "RUNNING SOFTWARE") + el("span", "RAM / DISK / CLOSE"), 'class="ptitle" style="margin-top:4px;"') +
    el("div", "", 'id="procList"'),
    'class="panel"')
    center_panel = el("div",
    el("div",
    el("div", el("b", "-- / 32GB", 'id="mRam"') + el("small", "RAM POOL"), 'class="metric-pill"') +
    el("div", el("b", "LOCAL") + el("small", "OFFLINE PRIVACY"), 'class="metric-pill"') +
    el("div", el("b", "99.8%") + el("small", "ACCURACY"), 'class="metric-pill"') +
    el("div", el("b", "18ms") + el("small", "HUD SYNC"), 'class="metric-pill"'),
    'class="metrics-bar"') +
    el("canvas", "", 'id="coreCanvas" width="310" height="310"') +
    el("div", el("div", "STANDBY", 'style="letter-spacing:4px;color:var(--cyan);font-size:1.1rem;font-weight:bold;" id="coreStatus"') + el("div", "JP NEURAL CORE ONLINE", 'style="font-size:0.7rem;color:#64748b;letter-spacing:2px;margin-top:4px;"'), 'style="text-align:center;"'),
    'class="center-stage"')
    chips = "".join(el("button", lbl, f'class="qchip" onclick="sendCmd(\'{cmd}\')"') for lbl, cmd in (
    ("chrome", "open chrome"), ("vs code", "open vscode"), ("git status", "check git status"),
    ("docker ps", "list running docker containers"), ("port 3000", "check port 3000"),
    ("debug error", "debug clipboard code"), ("scan screen", "read screen"), ("sort downloads", "organize files in ~/Downloads")
    ))
    right_panel = el("div",
    el("div", el("span", "COMMAND CONSOLE") + el("span", "DIRECT EXEC"), 'class="ptitle"') +
    el("div", "", 'class="chat-feed" id="chatFeed"') +
    el("div", chips, 'class="quick-chips"') +
    el("div", el("input", "", 'type="text" id="cmdInput" placeholder="Enter command..." onkeydown="if(event.key===\'Enter\')submitCmd()"', void=True) + el("button", "RUN", 'onclick="submitCmd()"') + el("button", "MIC", 'id="micBtn" style="background:var(--purple);color:#fff;" onclick="triggerVoice()"'), 'class="cmd-box"'),
    'class="panel"')
    dock = el("div",
    el("button", "INSTALLED APPS", 'class="dock-btn" onclick="openModal(\'appsModal\')"') +
    el("button", "ACTIVITY LOGS", 'class="dock-btn" onclick="openModal(\'logsModal\')"') +
    el("button", "SETTINGS", 'class="dock-btn" onclick="openModal(\'settingsModal\')"') +
    el("a", "EXPORT CSV", f'class="dock-btn" href="/export/csv?date={selected_date}"') +
    el("button", "LOGOUT", 'class="dock-btn" style="border-color:#f59e0b;color:#fbbf24;" onclick="askPower(\'logout\',\'Log out of Ubuntu?\')"') +
    el("button", "RESTART PC", 'class="dock-btn" style="border-color:#f97316;color:#fb923c;" onclick="askPower(\'restart_pc\',\'Restart PC right now?\')"') +
    el("button", "POWER OFF", 'class="dock-btn" style="border-color:#ef4444;color:#f87171;" onclick="askPower(\'poweroff_pc\',\'Shut down PC right now?\')"'),
    'class="dock"')
    modals = (
    el("div", el("div", el("span", "INSTALLED UBUNTU APPS") + el("button", "CLOSE", 'class="qchip" onclick="closeModals()"'), 'class="ptitle"') + el("div", apps_html, 'style="margin-top:12px;"'), 'class="modal" id="appsModal"') +
    el("div", el("div", el("span", "SYSTEM CONTROLS") + el("button", "CLOSE", 'class="qchip" onclick="closeModals()"'), 'class="ptitle"') + el("div", el("button", "Volume 40%", 'class="dock-btn" onclick="sendCmd(\'set volume to 40\')"') + el("button", "Volume 80%", 'class="dock-btn" onclick="sendCmd(\'set volume to 80\')"') + el("button", "Brightness 50%", 'class="dock-btn" onclick="sendCmd(\'set brightness to 50\')"') + el("button", "Dark Mode", 'class="dock-btn" onclick="sendCmd(\'switch theme to dark\')"') + el("button", "Light Mode", 'class="dock-btn" onclick="sendCmd(\'switch theme to light\')"'), 'style="margin-top:14px;display:flex;gap:10px;flex-wrap:wrap;"'), 'class="modal" id="settingsModal"') +
    el("div", el("div", el("span", f"ACTIVITY LOGS ({selected_date})") + el("button", "CLOSE", 'class="qchip" onclick="closeModals()"'), 'class="ptitle"') + el("form", el("select", options_html, 'name="date" onchange="this.form.submit()" class="qchip"'), 'method="GET" style="margin-top:10px;"') + el("table", el("thead", el("tr", el("th", "Time") + el("th", "Category") + el("th", "Action") + el("th", "Details") + el("th", "Status"))) + el("tbody", logs_html)), 'class="modal" id="logsModal"') +
    el("div", el("div", el("span", "CONFIRM SYSTEM ACTION"), 'class="ptitle" style="color:#f87171;"') + el("p", "", 'id="confirmMsg" style="margin:18px 0;font-size:0.95rem;"') + el("div", el("button", "CANCEL", 'class="dock-btn" onclick="closeModals()"') + el("button", "YES, PROCEED", 'id="confirmYesBtn" style="background:#ef4444;border:none;color:#fff;padding:8px 16px;border-radius:6px;cursor:pointer;font-weight:bold;"'), 'style="display:flex;justify-content:center;gap:12px;"'), 'class="modal" id="confirmModal" style="inset:auto;top:50%;left:50%;transform:translate(-50%,-50%);width:380px;max-width:90%;text-align:center;border-color:#ef4444;"')
    )
    body = el("body", topbar + el("div", left_panel + center_panel + right_panel, 'class="main-grid"') + dock + modals + el("script", HUD_JS))
    return f"{LT}!DOCTYPE html{GT}" + el("html", head + body, 'lang="en"')

class DashboardHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _json(self, payload):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(payload).encode("utf-8"))

    def do_POST(self):
        if self.path == "/api/switch_version":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            msg = change_system_version(body.get("tool", ""), body.get("version", ""))
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": msg, "stack": scan_installed_stack()}).encode("utf-8"))
            return
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else dict()

        if self.path == "/api/service_action":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
            msg = control_local_service(body.get("unit", ""), body.get("action", ""))
            log_activity("Services", f"{body.get('action','').upper()} {body.get('unit','')}", msg)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"message": msg, "services": get_services_status()}).encode("utf-8"))
            return
        if self.path == "/api/voice_mode":
            global PUSH_TO_TALK
            PUSH_TO_TALK = not PUSH_TO_TALK
            mode_name = "Push-to-Talk (Muted)" if PUSH_TO_TALK else "Hands-Free Auto-Listen"
            log_activity("Voice", "Switched Voice Mode", mode_name)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"ptt": PUSH_TO_TALK, "label": mode_name}).encode("utf-8"))
            return
        if self.path == "/api/cmd":
            cmd = body.get("cmd", "").strip()
            if cmd:
                CHAT_HISTORY.append({"role": "user", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": cmd})
                try:
                    reply = str(agent.run_sync(cmd).output)
                except Exception as e:
                    reply = f"Error: {e}"
                CHAT_HISTORY.append({"role": "ai", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": reply})
            return self._json({"chat": CHAT_HISTORY[-12:]})

        if self.path == "/api/voice":
            spoken = listen()
            if spoken:
                try:
                    reply = str(agent.run_sync(spoken).output)
                except Exception as e:
                    reply = f"Error: {e}"
                CHAT_HISTORY.append({"role": "ai", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": reply})
                speak(reply)
            return self._json({"chat": CHAT_HISTORY[-12:]})

        if self.path == "/api/model":
            if body.get("model"):
                set_active_model(body.get("model"))
            return self._json({"model": CURRENT_MODEL, "chat": CHAT_HISTORY[-12:]})

        if self.path == "/api/kill_app":
            app_n = body.get("name", "").strip()
            if app_n and "python" not in app_n.lower():
                subprocess.run(("pkill", "-if", app_n))
                log_activity("System Monitor", "Closed Software", app_n)
            return self._json({"status": "closed"})

        if self.path == "/api/restart":
            self._json({"status": "restarting"})
            threading.Thread(target=lambda: (time.sleep(0.5), os.execv(sys.executable, (sys.executable,) + tuple(sys.argv))), daemon=True).start()
            return

        if self.path == "/api/power":
            act = body.get("action", "")
            self._json({"status": act})
            def _pwr():
                time.sleep(0.5)
                if act == "ai_off":
                    speak("Shutting down JP. Goodbye!")
                    time.sleep(1)
                    os._exit(0)
                elif act == "logout":
                    subprocess.run(("gnome-session-quit", "--logout", "--no-prompt"))
                elif act == "restart_pc":
                    subprocess.run(("systemctl", "reboot"))
                elif act == "poweroff_pc":
                    subprocess.run(("systemctl", "poweroff"))
            threading.Thread(target=_pwr, daemon=True).start()

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/dev_stack":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"stack": scan_installed_stack()}).encode("utf-8"))
            return
        parsed = urllib.parse.urlparse(self.path)
        params = urllib.parse.parse_qs(parsed.query)
        today_str = datetime.datetime.now().strftime("%Y-%m-%d")
        selected_date = next(iter(params.get("date", (today_str,))))

        if parsed.path == "/icon.png":
            ic = BASE_DIR / "jp_icon.png"
            if ic.exists():
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.end_headers()
                self.wfile.write(ic.read_bytes())
                return

        if parsed.path == "/api/app_icon":
            app_q = next(iter(params.get("name", ("",))))
            ipath = find_app_icon_path(app_q)
            if ipath and os.path.exists(ipath):
                ctype = "image/svg+xml" if ipath.endswith(".svg") else "image/png"
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.end_headers()
                self.wfile.write(Path(ipath).read_bytes())
                return
            self.send_response(404)
            self.end_headers()
            return
        if parsed.path == "/api/services":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"services": get_services_status(), "ptt": PUSH_TO_TALK}).encode("utf-8"))
            return
        if parsed.path == "/api/stats":
            return self._json(get_live_stats())

        log_file = LOGS_DIR / f"{selected_date}.json"
        entries = json.loads(log_file.read_text(encoding="utf-8")) if log_file.exists() else list()

        if parsed.path == "/export/csv":
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(("Date", "Time", "Category", "Action", "Details", "Status"))
            for i in entries:
                w.writerow((selected_date, i.get("time", ""), i.get("category", ""), i.get("action", ""), i.get("details", ""), i.get("status", "")))
            self.send_response(200)
            self.send_header("Content-Type", "text/csv; charset=utf-8")
            self.send_header("Content-Disposition", f'attachment; filename="JP_Log_{selected_date}.csv"')
            self.end_headers()
            self.wfile.write(out.getvalue().encode("utf-8"))
            return

        dates = sorted(list(f.stem for f in LOGS_DIR.glob("*.json")), reverse=True)
        if today_str not in dates:
            dates.insert(0, today_str)
        options_html = "".join(el("option", d, f'value="{d}" {"selected" if d==selected_date else ""}') for d in dates)
        logs_html = "".join(el("tr", el("td", html.escape(i.get("time", ""))) + el("td", html.escape(i.get("category", ""))) + el("td", html.escape(i.get("action", ""))) + el("td", html.escape(i.get("details", ""))) + el("td", html.escape(i.get("status", "")))) for i in reversed(entries))
        apps_html = "".join(el("button", html.escape(a), f'class="app-pill" onclick="sendCmd(\'open {html.escape(a)}\')"') for a in get_installed_apps())
        models_html = "".join(el("option", html.escape(format_model_label(m)), f'value="{m}" {"selected" if m==CURRENT_MODEL else ""}') for m in get_ollama_models())

        page = build_hud_page(selected_date, options_html, logs_html, apps_html, models_html)
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(page.encode("utf-8"))

def start_dashboard_server():
    srv = ReusableHTTPServer(("127.0.0.1", DASHBOARD_PORT), DashboardHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"Nexus HUD Server running at http://127.0.0.1:{DASHBOARD_PORT}")

if __name__ == "__main__":
    start_dashboard_server()
    log_activity("System", "JP Started", "Nexus 3D HUD & Custom Icon online")
    speak("Welcome back Jigar! JP Neural HUD is live.")
    while True:
        try:
            if PUSH_TO_TALK:
                time.sleep(0.5)
                continue
            user_cmd = listen()
            if not user_cmd:
                continue
            if any(p in user_cmd.lower() for p in ("shut down ai", "shutdown ai", "shut down jp", "stop jp", "stop ai", "exit", "quit")):
                log_activity("System", "JP Shut Down", "Privacy shutdown")
                speak("Shutting down JP completely. Goodbye Jigar!")
                sys.exit(0)
            reply = str(agent.run_sync(user_cmd).output)
            CHAT_HISTORY.append({"role": "ai", "time": datetime.datetime.now().strftime("%H:%M:%S"), "text": reply})
            speak(reply)
        except KeyboardInterrupt:
            break
        except Exception as e:
            speak(f"Error: {e}")

# UI Refresh Hook
