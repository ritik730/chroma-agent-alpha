# CHROMA-AGENT-ALPHA // SESSION CONTEXT v5
# Auto-read by Claude Code at session start. Do not delete.
# Updated: 2026-05-19 | Source: CHROMA-AGENT-ALPHA-CONTEXT.md v3.0

## IDENTITY
System: CHROMA-AGENT-ALPHA
Environment: Dell Latitude 5300 | i5-8th Gen | 16GB RAM | No GPU | Windows 11
Inference: Cloud-only (OpenRouter) — no local compute or Ollama required

## PIPELINE
.cdf/.mzML/.D → netCDF4/xarray → ALS baseline → scipy.find_peaks → np.trapz → GNN deconv → JSON → n8n → FAIR store
*Future Upgrade (Dormant Blueprint): Stage -1 Modeler (SMILES → GNN-QSPR → Poiseuille/Clausius-Clapeyron Solver) in [gc_modeler.py](file:///C:/chroma-agent-alpha/scripts/gc_modeler.py)*

## CODING RULES (enforced every script)
1. All functions: docstring with chemical context
2. Integration: always validated with np.trapz()
3. Baseline (ALS) always runs BEFORE peak detection
4. Commit format: feat(ingestion): parse .cdf retention_time array
5. Output JSON: {sample_id, retention_time, peak_area_mAU, baseline_corrected: bool}

## THREE-TIER ROUTER (LiteLLM proxy on port 4000)

| Tier | Stage 1 (Primary Model) | Stage 2 (First Fallback) | Stage 3 (BYOK Load-Balanced) | Stage 4 (Local Proxy Port 8080) |
|---|---|---|---|---|
| **T1 Scout** | `google/gemini-2.5-flash-lite` | `qwen-2.5-7b-instruct:free` | `gemini-2.5-flash-lite` (Direct) | `gemini-2.5-flash-lite` (Proxy) |
| **T2 Analyst** | `google/gemma-4-31b-it:free` | `qwen-2.5-coder-32b-instruct:free` | `gemini-2.5-flash` (Direct) | `gemini-2.5-flash` (Proxy) |
| **T3 Architect**| `deepseek/deepseek-v4-flash` | `qwen-2.5-coder-32b-instruct:free` | `gemini-2.5-pro` (Direct) | `claude-opus-4-6-thinking` (Proxy) |
| **T3-CoT** | `deepseek-r1-distill-qwen-32b` | — | `gemini-2.5-pro` (Direct) | `claude-opus-4-6-thinking` (Proxy) |

Budget ceiling: ≤₹500/month | Projected actual under normal conditions: ~₹52/month OpenRouter (with $3.097/month strict limits).
*Cost Governance & Failovers:* Redundant multi-cloud paths bypass OpenRouter rate limits or credit blocks. Direct Google BYOK keys (Account 1 & 2 round-robin) and local fallback proxies ensure 100% pipeline uptime at ₹0 extra cost. Tiers are fully modular inside `litellm_config.yaml`.

### Mid-session model switch
```
/model claude-t1    # T1: Gemini Flash Lite (scout/classify)
/model claude-t2    # T2: Gemma 4 31B free (analysis)
/model claude-t3    # T3: DeepSeek V4 Flash paid (coding/science)
```

### ROUTING RULES
- Default session model: claude-t2 (free, plenty of context)
- T1 for short mechanical tasks only (classify, label, reformat)
- T3 for all code writing, debugging, GNN, pipeline decisions
- Antigravity (Claude via proxy :8080): Final fallback tier if T1/T2/T3 calls fail in any process

## ANTIGRAVITY (SEPARATE — DO NOT CONFUSE WITH T1/T2/T3)
- Claude Sonnet/Opus via proxy at localhost:8080 (Final fallback tier for any pipeline process failures)
- Weekly token budget enforced via memory/antigravity-budget.json
- Commands: claude-opus / claude-sonnet (separate PowerShell aliases)

## DUAL-AGENT ARCHITECTURE
| Layer | Tool | Model | Role |
|-------|------|-------|------|
| Macro coordinator | Antigravity | Gemini Pro (free) | Structure, indexing, docs |
| Execution engine | Claude Code | T1/T2/T3 via LiteLLM | File edits, bash, code |

## LEXICON
RT=Retention Time | mAU=milli-Absorbance Units | ALS=Asymmetric Least Squares
FAIR=Findable Accessible Interoperable Reusable | AIA/NetCDF=.cdf format
Trapz: $A \approx \sum_{i} \frac{y_{i-1} + y_i}{2} (x_i - x_{i-1})$

## LAUNCH & INSTALLATION
- **Deployment**: Double-click `install.cmd` (runs `install.ps1` as Administrator) to build the virtual environment, setup junctions, install n8n, and create desktop shortcuts.
- **Python Version**: Install Python 3.10 - 3.12 (e.g. 3.12.9) only. *Do not use Python 3.13+ due to numba/matchms package build incompatibilities.*
- **Startup**: Double-click `Start_All_Chroma_Services.cmd` on the Desktop to launch LiteLLM, the FastAPI Pipeline Server, and n8n in hidden background processes.
- **Shutdown**: Double-click `Stop_All_Chroma_Services.cmd` on the Desktop.
- **Manual Launch**:
  ```cmd
  cd C:\chroma-agent-alpha
  .\start_all_services.cmd
  ```

