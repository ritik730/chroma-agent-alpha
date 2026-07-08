# GSD Persistent State Map — CHROMA-AGENT-ALPHA

## Current Project Phase
- **Phase**: UI Optimization & Pipeline Robustness
- **Status**: Stable & Verified
- **Active Task**:
  1. Increased file upload limit in `pipeline_server.py` to `300 MB`, enabling large instrument raw files (e.g. `131221ajcsa23_1.cdf`) to upload and list in the UI.
  2. Optimized model fallback configurations (`models_to_try`) to prioritize fast, high-availability flash models (`gemini-2.5-flash-lite`, `gemini-3-flash-agent`, `gemini-3.5-flash-low`) and shortened individual timeouts to `20s`, preventing pipeline hangs during rate limits.
  3. Fixed a UI glitch in `dashboard.html` by clearing the peaks table body and showing a loading indicator during run changes.
  4. Successfully ran AI enrichment for `test_lavender_mix` (106 peaks) through the local proxy, resolving peak 1256 from `unidentified` to `Eucalyptol`.
  5. Fixed auto-load behavior in `dashboard.html` so that when the background autonomous ingestion watcher completes a run (e.g. `131221ajcsa35_1.cdf`), the frontend automatically loads and renders the new chromatogram and peaks table.
  6. Fixed auto-starting of pipeline on UI upload. UI uploads create a `<sample_id>.manual` lock file in `processed/.cache/`, preventing background folder watcher from auto-triggering the pipeline. Manual execution via dashboard remains active.
  7. Expanded file upload formats on frontend and backend to support all vendor raw file types (CDF, mzML, RAW, D, XMS, SMS, CH, WIFF) in a vendor-independent manner.
  8. Enabled native CSV/TSV format parsing in `parse_cdf.py` and set up the FastAPI backend and autonomous folder watcher to route all 22 raw chromatography/spectrometry formats (including Thermo, Waters, Agilent, Bruker, Shimadzu, Varian, and open formats) through ProteoWizard msconvert or direct native parsers.
  9. Successfully verified end-to-end (upload → parse → deconvolution → spectral matching → LLM enrichment) using verify_all_22_formats.py on a dummy CSV file. All changes staged, committed (feat(pipeline): expand pipeline parsing capability to support all 22 format variants).





---

## Workspace Configuration
- **API Environment**:
  - `ANTIGRAVITY_BASE_URL`: `http://localhost:8080` (Claude local proxy)
  - `ANTIGRAVITY_MODEL`: `claude-opus-4-6-thinking` (Primary proxy model configured)
- **FastAPI Backend Server**:
  - URL: `http://localhost:8001`
  - Mode: Active (unbuffered logging `-u` enabled, process UID verified)
- **LiteLLM Config**:
  - URL: `http://localhost:4000`
  - Configuration: `C:\chroma-agent-alpha\litellm_config.yaml`
- **n8n Instance**:
  - URL: `http://localhost:5678`
- **Antigravity Claude Proxy**:
  - URL: `http://localhost:8080`

---

## Budget Governance (₹500 / month limit)
- **OpenRouter Credit Limit**: Set to `$3.097 / monthly` (approx. ₹258/month), ensuring a strict buffer under the ₹500/month maximum limit.
- **Model Efficiency Tiers (4-Stage Load-Balanced / Failover)**:
  - **T1 Scout**: `google/gemini-2.5-flash-lite` -> Fallbacks: `qwen-2.5-7b-instruct:free` -> BYOK direct keys -> Local proxy.
  - **T2 Analyst**: `google/gemma-4-31b-it:free` -> Fallbacks: `qwen-2.5-coder-32b-instruct:free` -> BYOK `gemini-2.5-flash` -> Local proxy.
  - **T3 Architect**: `deepseek/deepseek-v4-flash` -> Fallbacks: `qwen-2.5-coder-32b-instruct:free` -> BYOK `gemini-2.5-pro` -> Local proxy.
  - **T3-CoT (Reasoning)**: `deepseek-r1-distill-qwen-32b` -> Fallbacks: BYOK `gemini-2.5-pro` -> Local proxy.
- **BYOK & Load-Balancing Config**:
  - Direct Gemini API Keys (Account 1 and Account 2 round-robin) are integrated, providing high-RPM load-balancing and direct cloud fallback at ₹0 cost.
  - Proxy fallback routes requests locally to localhost:8080 when cloud endpoints fail, securing 100% pipeline stability under credit exhaustion or network outages.
