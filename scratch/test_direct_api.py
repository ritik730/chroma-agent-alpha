import os
import requests
from pathlib import Path
from dotenv import load_dotenv

base_dir = Path("C:/chroma-agent-alpha")
load_dotenv(dotenv_path=base_dir / ".env")

key1 = os.environ.get("GEMINI_API_KEY_ACCOUNT_1")
key2 = os.environ.get("GEMINI_API_KEY_ACCOUNT_2")

for k_name, api_key in [("Account 1", key1), ("Account 2", key2)]:
    if not api_key:
        print(f"{k_name} not found in .env")
        continue
    
    print(f"\nTesting {k_name} with gemini-3.5-flash...")
    model = "gemini-3.5-flash"
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": "Return a JSON object containing a 'status' key with value 'ok'."}
                ]
            }
        ],
        "generationConfig": {
            "responseMimeType": "application/json"
        }
    }
    try:
        r = requests.post(url, json=payload, headers={"Content-Type": "application/json"}, timeout=10)
        print("Status:", r.status_code)
        if r.status_code == 200:
            res = r.json()
            print("Response text:")
            print(res["candidates"][0]["content"]["parts"][0]["text"])
        else:
            print("Error response:", r.text)
    except Exception as e:
        print("Exception:", e)
