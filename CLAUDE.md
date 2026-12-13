# CHROMA-AGENT-ALPHA // SESSION CONTEXT v6 (Phase 3 Verified)
# Auto-read by Claude Code at session start. Do not delete.
# Updated: 2026-12-13 | Ground truth verified at 64/64 passing pytest tests

## IDENTITY & WORKSPACE
- Repo: `C:\chroma-agent-alpha` (Python `venv\Scripts\python.exe`, Python 3.13 + pytest 9.1.1; no `torch_geometric` needed).
- Isolated R&D origin: `C:\Users\yaduv\Desktop\Claude COde\chroma-phase3` (its `phaseb_fixes\` staging patches were reviewed, fixed, and promoted into `C:\chroma-agent-alpha` on 2026-12-13).
- Inference/Router: LiteLLM proxy (`:4000`, `litellm_config.yaml`), Phase 2 AI enrichment sidecar (`:8002`), Phase 3 vector index sidecar (`:8003`), FastAPI server (`:8001`, `scripts/pipeline_server.py`), n8n (`:5678`). Never touch Antigravity Claude proxy `:8080` unprompted.

## PHASE 3 ARCHITECTURE (CURRENT PRODUCTION PATH)
Canonical package sits at repo root `C:\chroma-agent-alpha\chroma_phase3\` (single copy; removed old duplicate `scripts/chroma_phase3/`):
- `chroma_phase3/parse_cdf_v2.py`: NetCDF MS + FID parsing, ALS baseline, Savitzky-Golay smoothing, peak boundaries (`rt_start`, `rt_end`), `np.trapezoid` area validation.
- `chroma_phase3/deconv_v2.py`: Overlapping-region SVD + BIC rank estimation, `NNLS/MCR-ALS` spectral unmixing + overflow-safe `VarPro-EMG` (`emg_profile`), component conservation.
- `chroma_phase3/library_ingest.py`: Curated SQLite/NPZ builder (`data/library_curated.sqlite`, `12,731` records / `10,056` unique key14) + `is_blocked()` vague-label blocklist + `SILOXANE` ion set.
- `chroma_phase3/spectral_match_v2.py`: Stein-Scott weighted cosine (`a=2.0`, `b=0.5`, siloxane down-weight `0.20`), Kovats RI `ri_penalty` & hard reject (`|delta_RI| > 50` when calibrated), `MSI 1-4` abstention (`thr_id = 0.70`), zero LLM-fabricated cosines.
- `chroma_phase3/ri_calibration.py`: `KovatsCalibrator` Van den Dool & Kratz interpolation + clamping.
- `chroma_phase3/benchmark.py`: Reproducible evaluator (`python -m chroma_phase3.benchmark`), `_resolve_base()` auto-detects repo root, outputs `outputs/benchmark_results.json`.

Wired entrypoints in `scripts/`:
- `scripts/parse_cdf.py`: Routes `.cdf` to `chroma_phase3.parse_cdf_v2`; retains real loaders for `.mzML`, `.qgd`, `.dx`, `.ch`, `.xms`/`.sms`, `.csv`/`.tsv`.
- `scripts/gnn_deconv.py`: Routes 2D/MS overlap regions to `deconv_v2`; routes 1D/FID overlap regions to `_deconv_1d_region` (`deconv_status="emg_1d_fit"`, `component_purity=None`) or `"skipped_1d_no_ms"` (never `"insufficient_data"` or V1 GCN). Enriches peaks with `sst_metrics`.
- `scripts/spectral_match.py`: Runs `MatchConfig` against `data/library_curated.sqlite`; preserves Chroma output keys plus `msi_level`, `cos_fwd`, `cos_rev`, `top3`, `abstentions`.
- `scripts/pipeline_server.py`: FastAPI `:8001` wrapping parse/deconv/match/enrich/align/export. Proprietary conversion (`check_and_convert_proprietary_file`) fails loudly (`400` missing `msconvert`, `500` conversion failed, `504` timeout) with dummy XML fallback deleted.
- `scripts/alignment.py` & `scripts/data_store.py`: Sakoe-Chiba DTW signal/peak alignment + Zarr/LaminDB FAIR persistence.
- `scripts/loop1_ghost_runtime.py` & `scripts/test_software_track.py`: Updated to enforce Phase 3 NNLS/VarPro-EMG & Stein-Scott contracts (rejects V1 `PeakDeconvGCN`/`GCNConv`).

## NON-NEGOTIABLE GUARDRAILS (DO NOT REVERT)
1. Never re-introduce dummy `2,557`-byte `.mzML` fallback XML in `scripts/pipeline_server.py`. Four historical poisoned files (`AF1-1.mzML`, `AF1-2.mzML`, `B4NF.7_C23.mzML`, `FS19_214.mzML`) are quarantined in `_phase3_backup_20261211/quarantined_dummy_mzml/`.
2. Never use V1 `torch_geometric` / `PeakDeconvGCN` / `matchms` requirements in `gnn_deconv.py` or `spectral_match.py`.
3. Never emit LLM-hallucinated cosine scores or vague library names (`is_blocked()` enforces boundary). FID (`mz=[0.0]`) must abstain at `MSI-4` with `cosine_similarity=None` during matching.
4. Keep `chroma_phase3/` ONLY at repo root `C:\chroma-agent-alpha\chroma_phase3\` (never duplicate back under `scripts/`).
5. In `tests/`, never write to live `processed/` or `processed/chroma_store.zarr` (always isolate via `tmp_path`, `CHROMA_BASE_DIR`, and monkeypatch `watchdog`/`start_folder_watcher` in `TestClient` tests).

## VERIFIED COMMANDS & CURRENT STATE
Run from `C:\chroma-agent-alpha`:
- Full test suite (all 64 unit, integration, HTTP, format, Zarr, DTW, scientific-invariant tests):
  `venv\Scripts\python.exe -m pytest -q` -> `64 passed, 3 warnings` (0 failed, 0 skipped)
- Custom non-circular E2E suite (`tests/test_phase3_custom_e2e.py`):
  `venv\Scripts\python.exe -m pytest tests\test_phase3_custom_e2e.py -v` -> `8 passed`
- Reproducible benchmark (`outputs/benchmark_results.json`):
  `venv\Scripts\python.exe -m chroma_phase3.benchmark`
  Key metrics: `SYNTHETIC_AGG_FULL` top1 `0.792` / rank1-or-tie `1.0` / FDR `0.0` / `frag_ratio=1.0`, `SYNTHETIC_RI_CAL` top1 `0.958`, `FAME_SERIES_MODE` top3 `0.739`, `ETHANOL_FID` `all_msi4_fid=True`, `bio_131221ajcsa06_1` `95` peaks (`MSI-2=30`, `MSI-3=65`, `0` vague).
- Contract validators:
  `venv\Scripts\python.exe scripts\test_software_track.py` (`5/5 passed`)
  `venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\gnn_deconv.py` (`PASS`)
  `venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\spectral_match.py` (`PASS`)

## ROUTING & MODEL GOVERNANCE
- LiteLLM `:4000` (`litellm_config.yaml`): `T1` `google/gemini-2.5-flash-lite`, `T2` `google/gemma-4-31b-it:free`, `T3` `deepseek/deepseek-v4-flash` / `qwen-2.5-coder-32b-instruct:free`, plus direct Gemini BYOK load-balanced keys in `.env` (never committed).
- Launch full stack: `.\start_all_services.cmd` | Shutdown: `.\stop_all_services.cmd`.
