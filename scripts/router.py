"""
Chroma-Agent-Alpha Python Router v2
Routes chromatography pipeline tasks to correct model tier.
T1=OpenRouter Gemini/Llama | T2=OpenRouter free | T3=OpenRouter paid
Bug fixed: _call_openrouter now passes headers and json separately.
"""
import os, requests
from dotenv import load_dotenv

load_dotenv(dotenv_path=os.environ.get("CHROMA_DOTENV", ".env"))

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
        print(f"[ROUTER] OpenRouter call failed ({err}). Trying direct Gemini API...")

        # 1. Fallback to official Direct Google Gemini API keys
        direct_keys = [
            k for k in (os.getenv(f"GEMINI_API_KEY_ACCOUNT_{i}") for i in range(1, 5)) if k
        ]
        if not direct_keys and os.getenv("GEMINI_API_KEY"):
            direct_keys = [os.getenv("GEMINI_API_KEY")]  # type: ignore[list-item]
        full_prompt = f"System: {system}\n\nPrompt: {prompt}" if system else prompt
        for gmodel in ("gemini-3.5-flash-lite", "gemini-3.8-flash", "gemini-4-hydrogen", "gemini-2.5-flash-lite"):
            for api_key in direct_keys:
                try:
                    direct_url = f"https://generativelanguage.googleapis.com/v1beta/models/{gmodel}:generateContent?key={api_key}"
                    payload2 = {
                        "contents": [{"parts": [{"text": full_prompt}]}],
                        "generationConfig": {"temperature": 0.1},
                    }
                    r3 = requests.post(direct_url, json=payload2, headers={"Content-Type": "application/json"}, timeout=45)
                    if r3.status_code == 200:
                        content = r3.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                        print(f"[ROUTER] Fallback to direct Gemini API ({gmodel}) succeeded.")
                        return {"tier": f"{tier.upper()}-DIRECT-FALLBACK", "model": gmodel, "response": content}
                except Exception as direct_err:
                    print(f"[ROUTER] Direct API fallback ({gmodel}) failed: {direct_err}")

        # 2. Optional opt-in local proxy (disabled by default to prevent account bans)
        if os.getenv("ENABLE_CLAUDE_PROXY", "false").lower() == "true":
            antigravity_model = os.getenv("ANTIGRAVITY_MODEL", "claude-opus-4-6-thinking")
            for current_model in ("gemini-3.8-flash", "gemini-3.5-flash-lite", antigravity_model):
                try:
                    antigravity_base = os.getenv("ANTIGRAVITY_BASE_URL", "").strip()
                    if not antigravity_base:
                        continue
                    url = f"{antigravity_base}/messages" if "/v1" in antigravity_base else f"{antigravity_base}/v1/messages"
                    r2 = requests.post(
                        url,
                        headers={"Content-Type": "application/json"},
                        json={
                            "model": current_model,
                            "messages": [{"role": "user", "content": full_prompt}],
                            "max_tokens": 4000,
                            "temperature": 0.1,
                        },
                        timeout=30,
                        proxies={"http": None, "https": None},
                    )
                    r2.raise_for_status()
                    res_json = r2.json()
                    content = (
                        "".join(c["text"] for c in res_json["content"] if c.get("type") == "text").strip()
                        if "content" in res_json
                        else res_json.get("text", "").strip()
                    )
                    if content:
                        return {"tier": f"{tier.upper()}-PROXY-FALLBACK", "model": current_model, "response": content}
                except Exception as proxy_err:
                    print(f"[ROUTER] Proxy fallback failed for model {current_model}: {proxy_err}")

        raise err

def math_verify(y: list, x: list) -> float:
    """Trapezoidal Rule verification: A = sum (y_{i-1}+y_i)/2 * (x_i - x_{i-1})"""
    import numpy as np
    area = float(np.trapezoid(y=y, x=x))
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
