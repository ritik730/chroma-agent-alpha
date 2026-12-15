"""
watchdog.py — Self-healing utility for CHROMA-AGENT-ALPHA backend services.
Checks and automatically starts the Claude proxy and LiteLLM proxy in the background if they are offline.
"""
import os
import socket
import subprocess
from pathlib import Path


def is_port_open(port: int) -> bool:
    """Check if a specific TCP port is open on localhost."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        s.connect(('127.0.0.1', port))
        s.close()
        return True
    except Exception:
        return False


def ensure_services_running():
    """Ensure Claude proxy and LiteLLM proxy are running; start them if offline."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0

    # 1. Check Port 8080 (Claude Proxy) — opt-in only to protect Google accounts
    if os.environ.get("ENABLE_CLAUDE_PROXY", "false").lower() == "true" and not is_port_open(8080):
        print("[WATCHDOG] Claude proxy on port 8080 is offline. Starting...")
        user_profile = os.environ.get("USERPROFILE", "")
        npm_acc = Path(user_profile) / "AppData" / "Roaming" / "npm" / "acc.cmd"
        cmd_path = str(npm_acc) if npm_acc.exists() else "acc.cmd"
        
        try:
            # acc start runs as a daemon, so the command exits immediately after starting the service.
            # Using shell=True ensures cmd script executes properly on Windows.
            subprocess.Popen(
                f'"{cmd_path}" start --log',
                shell=True,
                creationflags=flags
            )
        except Exception as e:
            print(f"[WATCHDOG ERROR] Failed to start Claude proxy: {e}")

    # 2. Check Port 4000 (LiteLLM Proxy)
    if not is_port_open(4000):
        print("[WATCHDOG] LiteLLM proxy on port 4000 is offline. Starting...")
        base_dir = Path("C:/chroma-agent-alpha")
        litellm_exe = base_dir / "venv" / "Scripts" / "litellm.exe"
        config_path = base_dir / "litellm_config.yaml"
        
        try:
            # LiteLLM runs as a persistent foreground process, so we keep it alive as a child process.
            subprocess.Popen(
                [str(litellm_exe), "--config", str(config_path), "--port", "4000"],
                cwd=str(base_dir),
                creationflags=flags
            )
        except Exception as e:
            print(f"[WATCHDOG ERROR] Failed to start LiteLLM: {e}")


if __name__ == "__main__":
    ensure_services_running()
