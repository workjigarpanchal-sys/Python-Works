import subprocess

MANAGED_SERVICES = [
    {"id": "mysql", "alt": "mariadb", "label": "MySQL / MariaDB"},
    {"id": "postgresql", "alt": "", "label": "PostgreSQL"},
    {"id": "redis-server", "alt": "redis", "label": "Redis Cache"},
    {"id": "nginx", "alt": "", "label": "Nginx Web Server"},
    {"id": "apache2", "alt": "", "label": "Apache2 Server"},
    {"id": "docker", "alt": "", "label": "Docker Engine"},
]

def resolve_unit(svc_id: str, alt_id: str = "") -> str:
    for name in (svc_id, alt_id):
        if not name:
            continue
        res = subprocess.run(["systemctl", "list-unit-files", f"{name}.service"], capture_output=True, text=True)
        if name in res.stdout:
            return name
    return ""

def get_services_status():
    results = []
    for item in MANAGED_SERVICES:
        unit = resolve_unit(item["id"], item["alt"])
        if not unit:
            results.append({"unit": "", "label": item["label"], "state": "not-installed"})
            continue
        res = subprocess.run(["systemctl", "is-active", unit], capture_output=True, text=True)
        state = res.stdout.strip() or "inactive"
        results.append({"unit": unit, "label": item["label"], "state": state})
    return results

def control_local_service(unit: str, action: str) -> str:
    allowed_units = {"mysql", "mariadb", "postgresql", "redis-server", "redis", "nginx", "apache2", "docker"}
    if unit not in allowed_units or action not in ("start", "stop", "restart"):
        return "Invalid service or action."
    res = subprocess.run(["sudo", "-n", "systemctl", action, unit], capture_output=True, text=True)
    if res.returncode == 0:
        return f"Successfully ran {action} on {unit}."
    subprocess.Popen(["gnome-terminal", "--", "bash", "-c", f"sudo systemctl {action} {unit}; echo 'Done.'; sleep 1"])
    return f"Opened terminal to authenticate {action} for {unit}."
