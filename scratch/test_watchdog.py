import os
import subprocess
from pathlib import Path

user_profile = os.environ.get("USERPROFILE", "")
npm_acc = Path(user_profile) / "AppData" / "Roaming" / "npm" / "acc.cmd"
cmd_path = str(npm_acc) if npm_acc.exists() else "acc.cmd"

print("Checking acc.cmd at:", cmd_path)
try:
    res = subprocess.run(f'"{cmd_path}" start --log', shell=True, capture_output=True, text=True, timeout=5)
    print("Return code:", res.returncode)
    print("STDOUT:")
    print(res.stdout)
    print("STDERR:")
    print(res.stderr)
except Exception as e:
    print("ERROR:", e)

litellm_exe = r"C:\chroma-agent-alpha\venv\Scripts\litellm.exe"
config_path = r"C:\chroma-agent-alpha\litellm_config.yaml"
print("\nChecking litellm.exe...")
try:
    res = subprocess.run(f'"{litellm_exe}" --config "{config_path}" --port 4000', shell=True, capture_output=True, text=True, timeout=5)
    print("Return code:", res.returncode)
    print("STDOUT:")
    print(res.stdout)
    print("STDERR:")
    print(res.stderr)
except subprocess.TimeoutExpired as te:
    print("LiteLLM timeout (this means it started and stayed running successfully!)")
    print("STDOUT:")
    print(te.stdout)
    print("STDERR:")
    print(te.stderr)
except Exception as e:
    print("ERROR:", e)
