import os, subprocess
from pathlib import Path

def scan_installed_stack():
    def ver(cmd):
        try:
            out = subprocess.check_output(cmd, stderr=subprocess.STDOUT, text=True, timeout=2).strip()
            return out.splitlines()[0] if out else "Installed"
        except Exception:
            return "Not Installed"

    php_list = sorted([f.name for f in Path("/usr/bin").glob("php[0-9]*") if "." in f.name and not f.name.endswith("-config")])
    py_list = sorted([f.name for f in Path("/usr/bin").glob("python3.[0-9]*") if not f.name.endswith("-config") and not f.name.endswith("-dbg")])

    return [
        {"name": "PHP", "cat": "Language", "active": ver(["php", "-v"]), "versions": php_list, "tool": "php"},
        {"name": "Python", "cat": "Language", "active": ver(["python3", "--version"]), "versions": py_list, "tool": "python3"},
        {"name": "Node.js", "cat": "Language", "active": ver(["node", "-v"]), "versions": [], "tool": ""},
        {"name": "Go", "cat": "Language", "active": ver(["go", "version"]), "versions": [], "tool": ""},
        {"name": "Java", "cat": "Language", "active": ver(["java", "-version"]), "versions": [], "tool": ""},
        {"name": "MySQL / MariaDB", "cat": "Database", "active": ver(["mysql", "--version"]), "versions": [], "tool": ""},
        {"name": "PostgreSQL", "cat": "Database", "active": ver(["psql", "--version"]), "versions": [], "tool": ""},
        {"name": "Redis", "cat": "Database", "active": ver(["redis-server", "--version"]), "versions": [], "tool": ""},
        {"name": "Docker", "cat": "DevOps", "active": ver(["docker", "--version"]), "versions": [], "tool": ""},
        {"name": "Git", "cat": "DevOps", "active": ver(["git", "--version"]), "versions": [], "tool": ""},
    ]

def change_system_version(tool_name: str, target_ver: str) -> str:
    if tool_name not in ("php", "python3") or not target_ver:
        return "Invalid version selection."
    bin_path = f"/usr/bin/{target_ver}"
    if not os.path.exists(bin_path):
        return f"Binary {bin_path} not found."
    res = subprocess.run(["sudo", "-n", "update-alternatives", "--set", tool_name, bin_path], capture_output=True, text=True)
    if res.returncode == 0:
        return f"Success! Active {tool_name} switched to {target_ver}."
    subprocess.Popen(["gnome-terminal", "--", "bash", "-c", f"sudo update-alternatives --set {tool_name} {bin_path}; read -p 'Version updated. Press Enter to close...'"])
    return f"Opened terminal window to confirm password and switch {tool_name} to {target_ver}."
