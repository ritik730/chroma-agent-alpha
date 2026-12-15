# CHROMA-AGENT-ALPHA // SESSION CONTEXT v8 (Phase 3 V3 Verified)
# Auto-read by Claude Code at session start. Do not delete.
# Updated: 2026-12-14 | Ground truth: 109/109 passing pytest tests

## IDENTITY & WORKSPACE
- Repo: `C:\chroma-agent-alpha` (`venv\Scripts\python.exe`, Python 3.13 + pytest 9.1.1; no `torch_geometric`).
- Isolated R&D: `C:\Users\yaduv\Desktop\Claude COde\chroma-phase3` (`phaseb_fixes\` + `EXCHANGE`).
- Services: LiteLLM (`:4000`, `litellm_config.yaml`), Phase 2 sidecar (`:8002`), Phase 3 sidecar (`:8003`), FastAPI (`:8001`, `scripts/pipeline_server.py`), n8n (`:5678`). Skip `:8080` (`watchdog.py` gates behind `ENABLE_CLAUDE_PROXY=true`).

## PHASE 3 ARCHITECTURE (CURRENT PRODUCTION PATH)
Canonical root package `C:\chroma-agent-alpha\chroma_phase3\` (no `scripts/chroma_phase3/` duplicate):
- `chroma_phase3/parse_cdf_v2.py`: NetCDF MS/FID parse, ALS baseline, adaptive SavGol (`7-21`), prominence-relative `peak_widths` FWHM (no high-bleed collapse), `nan_to_num`, (`rt_start`, `rt_end`), `np.trapezoid`.
- `chroma_phase3/deconv_v2.py`: Overlap SVD+BIC rank, `NNLS/MCR-ALS` unmixing + overflow-safe `VarPro-EMG` (`emg_profile`), area conservation.
- `chroma_phase3/library_ingest.py`: SQLite/NPZ builder (`data/library_curated.sqlite`, `12,721` records / `10,053` unique key14) + `is_blocked()` (vague/artifact/contamination/`very close to`/`double bin`, keeps `z C* FAME internal standard`) + `SILOXANE` set + empty-source guard.
- `chroma_phase3/spectral_match_v2.py`: Stein-Scott cosine (`a=2.0`, `b=0.5`, siloxane `0.20`), Kovats RI `ri_penalty` + hard reject (`|delta_RI| > 50`), `MSI 1-4` abstention (`thr_id = 0.70`), zero LLM cosines.
- `chroma_phase3/ri_calibration.py`: `KovatsCalibrator` Van den Dool & Kratz interpolation + clamp.
- `chroma_phase3/benchmark.py`: Reproducible eval (`python -m chroma_phase3.benchmark`), `_resolve_base()`, writes `outputs/benchmark_results.json`.

Wired `scripts/` entrypoints:
- `scripts/parse_cdf.py`: `.cdf` -> `chroma_phase3.parse_cdf_v2`; real loaders for `.mzML`, `.qgd` (`_decode_qgd_scan` types 0/1/2/3 & `mz/20.0`), `.dx`, `.ch`, `.xms`/`.sms`, `.csv`/`.tsv`; SavGol smooth (detect only) + MAD S/N >= 3 + scan-density dist + `>1e6` dynamic TIC caps (`Dg41.mzML` `929 -> 166` peaks).
- `scripts/gnn_deconv.py`: Reloads `.cdf/.mzML/.qgd/.gcd/.xms/.sms` scans; splits chains (`MAX_REGION_PEAKS=6`, `MAX_REGION_SPAN=0.6`, `>120` scan stride, top-`150` m/z); 2D -> `deconv_v2`, 1D -> `_deconv_1d_region` (`emg_1d_fit`, `component_purity=None`) or `skipped_1d_no_ms`; attaches `sst_metrics`.
- `scripts/spectral_match.py`: Runs `MatchConfig` vs `data/library_curated.sqlite`; sets peak `msi_level`, `cos_fwd`, `cos_rev`, `ambiguous`, `top3`, `abstentions`; opt-in `subtract_blank_peaks()` / `blank_peaks` / CLI `--blank <json>` (excludes `blank_subtracted=True` at `MSI-4` `"blank_artifact"`).
- `scripts/pipeline_server.py`: FastAPI `:8001` (`gnn_deconv` timeout `300s`). `watch_raw_data_folder` snapshots startup `baseline_stats` (pre-existing files never auto-fire on boot). `_is_fid_no_spectrum()` excludes FID peaks from `run_enrich`. Proprietary convert (`check_and_convert_proprietary_file`) fails loud (`400`/`500`/`504`); dummy XML deleted.
- `scripts/alignment.py` & `scripts/data_store.py`: Sakoe-Chiba DTW align + Zarr/LaminDB persistence.
- `scripts/loop1_ghost_runtime.py` & `scripts/test_software_track.py`: Enforce Phase 3 NNLS/VarPro-EMG & Stein-Scott contracts (reject V1 `PeakDeconvGCN`/`GCNConv`).

## NON-NEGOTIABLE GUARDRAILS (DO NOT REVERT)
1. No dummy `2,557`-byte `.mzML` fallback in `scripts/pipeline_server.py`. Broken `.mzML`/`.wiff` stubs quarantined in `_phase3_backup_20261211/quarantined_dummy_mzml/`.
2. No V1 `torch_geometric` / `PeakDeconvGCN` / `matchms` in `gnn_deconv.py` or `spectral_match.py`.
3. Zero LLM cosines or vague/contamination labels (`is_blocked()`). FID (`mz=[0.0]`) abstains `MSI-4` (`cosine_similarity=None`) and skips `run_enrich`.
4. Keep `chroma_phase3/` ONLY at repo root `C:\chroma-agent-alpha\chroma_phase3\`.
5. `tests/` must isolate via `tmp_path`, `CHROMA_BASE_DIR`, and monkeypatched `watchdog`/`start_folder_watcher` (never write live `processed/` or `chroma_store.zarr`).

## VERIFIED COMMANDS & CURRENT STATE
Run from `C:\chroma-agent-alpha`:
- Full suite (unit, integration, HTTP, format, watcher, 5-bug, Wave 2 mzML/RI/blank, V3 CDF robustness, Zarr, DTW, invariants):
  `venv\Scripts\python.exe -m pytest -q` -> `109 passed, 3 warnings` (0 failed, 0 skipped)
- Custom E2E (`tests/test_phase3_custom_e2e.py`):
  `venv\Scripts\python.exe -m pytest tests\test_phase3_custom_e2e.py -v` -> `8 passed`
- Benchmark (`outputs/benchmark_results.json`):
  `venv\Scripts\python.exe -m chroma_phase3.benchmark --quick`
  `SYNTHETIC_AGG_FULL` top1 `0.750` / rank1-or-tie `0.917` / top3 `1.000` / FDR `0.056` / `frag_ratio=1.0`, `SYNTHETIC_RI_CAL` top1 `0.833` / FDR `0.000`, `FAME_SERIES_MODE` top3 `0.739`, `ETHANOL_FID` `all_msi4_fid=True`, `bio_a0806_079` `24` (`MSI-2=6`, `MSI-3=18`, `0` vague), `bio_131221ajcsa06_1` `87` (`MSI-2=24`, `MSI-3=63`, `0` vague).
- Contracts:
  `venv\Scripts\python.exe scripts\test_software_track.py` (`5/5 passed`)
  `venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\gnn_deconv.py` (`PASS`)
  `venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\spectral_match.py` (`PASS`)

## ROUTING & MODEL GOVERNANCE
- LiteLLM `:4000` (`litellm_config.yaml`): `T1` `openrouter/meta/muse-ember-1.1:free` / `openrouter/free` / `upstage/solar-mini-4-5`, `T2` `openrouter/nvidia/nemotron-3.5-super-vl:free` / `deepseek/deepseek-v4.1-flash-1017`, `T3` `openrouter/nvidia/nemotron-3-ultra-550b-a55b:free` / `qwen/qwen4-35b-a3b`, plus `.env` Gemini BYOK keys (no `:8080` fallbacks). Sidecar `:8002` `JEV_ENABLED=true` (`jev_systemone`).
- Start: `.\start_all_services.cmd` (or Desktop `Start_All_Chroma_Services.cmd`) | Stop: `.\stop_all_services.cmd`.
