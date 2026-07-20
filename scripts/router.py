"""
Chroma-Agent-Alpha Python Router v2
Routes chromatography pipeline tasks to correct model tier.
T1=OpenRouter Gemini/Llama | T2=OpenRouter free | T3=OpenRouter paid
Bug fixed: _call_openrouter now passes headers and json separately.
"""
import os, requests
from dotenv import load_dotenv

load_dotenv(dotenv_path=r"C:\chroma-agent-alpha\.env")

OR_URL     = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
OR_KEY     = os.getenv("OPENROUTER_API_KEY", "")

MODELS = {
    "t1_code"   : os.getenv("TIER1_MODEL"),
    "t1_reason" : os.getenv("TIER1_FALLBACK"),
    "t2_code"   : os.getenv("TIER2_MODEL"),
    "t2_fb"     : os.getenv("TIER2_FALLBACK"),
    "t2_summ"   : os.getenv("TIER2_MODEL"),
    "t3"        : os.getenv("TIER3_MODEL"),
    "t3_cot"    : os.getenv("TIER3_COT_MODEL"),
}

ROUTING = {
    "parse_cdf"    : ("t1", "t1_code"),
    "parse_mzml"   : ("t1", "t1_code"),
    "baseline_als" : ("t1", "t1_code"),
    "peak_detect"  : ("t1", "t1_code"),
    "trapz_verify" : ("t1", "t1_reason"),
    "debug_math"   : ("t1", "t1_reason"),
    "n8n_workflow" : ("t2", "t2_code"),
    "gnn_design"   : ("t3", "t3_cot"),
    "literature"   : ("t2", "t2_summ"),
    "phd_email"    : ("t2", "t2_summ"),
    "manuscript"   : ("t3", "t3"),
    "full_pipeline": ("t3", "t3"),
    "cadet_design" : ("t3", "t3"),
}

def route(task: str, prompt: str, system: str = None) -> dict:
    """Route task to tier. Baseline correction always precedes peak detection."""
    if task not in ROUTING:
        raise ValueError(f"Unknown task: '{task}'. Valid: {list(ROUTING.keys())}")
    tier, mkey = ROUTING[task]
    model = MODELS[mkey]
    print(f"[ROUTER] {task} → {tier.upper()} | {model}")
    return _call_openrouter(model, prompt, system, tier=tier)


def _call_openrouter(model: str, prompt: str, system: str = None, tier: str = "T2/T3") -> dict:
    """T1/T2/T3: OpenRouter. Fully migrated pipeline with fallback routing."""
    msgs = []
    if system: msgs.append({"role": "system", "content": system})
    msgs.append({"role": "user", "content": prompt})
    headers = {
        "Authorization": f"Bearer {OR_KEY}",
        "HTTP-Referer": "https://github.com/chroma-agent-alpha",
        "X-Title": "Chroma-Agent-Alpha",
        "Content-Type": "application/json"
    }
    payload = {"model": model, "messages": msgs}
    
    try:
        r = requests.post(f"{OR_URL}/chat/completions",
                          headers=headers,
                          json=payload,
                          timeout=60)
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"]
        return {"tier": tier.upper(), "model": model, "response": text}
    except Exception as err:
        print(f"[ROUTER] OpenRouter call failed ({err}). Attempting fallback to local Claude Proxy...")
        
        # 1. Fallback to local load-balanced Claude Proxy
        antigravity_model = os.getenv("ANTIGRAVITY_MODEL", "claude-opus-4-6-thinking")
        models_to_try = ["gemini-2.5-flash", "gemini-3.5-flash-low", "gemini-3-flash", antigravity_model]
        for current_model in models_to_try:
            try:
                antigravity_base = os.getenv("ANTIGRAVITY_BASE_URL", "http://localhost:8080")
                url = f"{antigravity_base}/messages" if "/v1" in antigravity_base else f"{antigravity_base}/v1/messages"
                messages = []
                if system:
                    messages.append({"role": "user", "content": f"System: {system}\n\nPrompt: {prompt}"})
                else:
                    messages.append({"role": "user", "content": prompt})
                    
                r2 = requests.post(
                    url,
                    headers={"Content-Type": "application/json"},
                    json={
                        "model": current_model,
                        "messages": messages,
                        "max_tokens": 4000,
                        "temperature": 0.1,
                    },
                    timeout=30,
                    proxies={"http": None, "https": None},
                )
                r2.raise_for_status()
                res_json = r2.json()
                content = ""
                if "content" in res_json:
                    content = "".join([c["text"] for c in res_json["content"] if c.get("type") == "text"]).strip()
                elif "text" in res_json:
                    content = res_json["text"].strip()
                    
                if content:
                    print(f"[ROUTER] Fallback to load-balanced Claude Proxy succeeded using model {current_model}.")
                    return {"tier": f"{tier.upper()}-PROXY-FALLBACK", "model": current_model, "response": content}
            except Exception as proxy_err:
                print(f"[ROUTER] Proxy fallback failed for model {current_model}: {proxy_err}")

        # 2. Fallback to direct Gemini API Cloud Call
        try:
            key1 = os.getenv("GEMINI_API_KEY_ACCOUNT_1")
            key2 = os.getenv("GEMINI_API_KEY_ACCOUNT_2")
            for api_key in [key1, key2]:
                if not api_key:
                    continue
                full_prompt = f"System: {system}\n\nPrompt: {prompt}" if system else prompt
                direct_url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash:generateContent?key={api_key}"
                payload2 = {
                    "contents": [{"parts": [{"text": full_prompt}]}],
                    "generationConfig": {"temperature": 0.1}
                }
                r3 = requests.post(direct_url, json=payload2, headers={"Content-Type": "application/json"}, timeout=60)
                if r3.status_code == 200:
                    content = r3.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                    print("[ROUTER] Fallback to direct Gemini API succeeded.")
                    return {"tier": f"{tier.upper()}-DIRECT-FALLBACK", "model": "gemini-3.5-flash", "response": content}
        except Exception as direct_err:
            print(f"[ROUTER] Direct API fallback failed: {direct_err}")

        raise err

def math_verify(y: list, x: list) -> float:
    """Trapezoidal Rule verification: A = sum (y_{i-1}+y_i)/2 * (x_i - x_{i-1})"""
    import numpy as np
    area = float(np.trapz(y=y, x=x))
    print(f"[MATH CHECK] Trapezoidal area = {area:.4f} mAU·min")
    return area

if __name__ == "__main__":
    print("=== T1 Router Test ===")
    result = route(
        task="parse_cdf",
        prompt="Write Python: open netCDF4 file, print variable names. 5 lines max.",
        system="You are a chromatography data engineer. Output code only."
    )
    print(f"Tier: {result['tier']} | Model: {result['model']}")
    print(f"Response:\n{result['response']}")
