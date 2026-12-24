# CHROMA-AGENT-ALPHA

> An autonomous, vendor-independent GC-MS / 1D-FID processing pipeline with deterministic VarPro-EMG deconvolution, Stein-Scott spectral matching, Kovats retention index gating, and FAIR Zarr + LaminDB preservation.

[![FAIR Compliance](https://img.shields.io/badge/FAIR-compliant-success?style=flat-square)](https://www.force11.org/fairprinciples)
[![Python](https://img.shields.io/badge/Python-3.13-blue?style=flat-square)](https://www.python.org/)
[![Tests](https://img.shields.io/badge/pytest-109%20passed-brightgreen?style=flat-square)](tests/)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

CHROMA-AGENT-ALPHA is an open-source, vendor-agnostic data processing pipeline and local telemetry stack built for low-compute CPU hardware. It automates multi-format ingestion, Asymmetric Least Squares (ALS) baseline subtraction, chromatographic System Suitability Testing (SST), `SVD+BIC` rank selection with `NNLS / MCR-ALS + VarPro-EMG` deconvolution (`chroma_phase3`), Stein-Scott (`a=2.0, b=0.5`, siloxane `0.20`) cosine library matching with Van den Dool-Kratz Kovats RI gating (`MSI 1-4` abstention), optional Stage 4 sidecar triage (`:8002` / `:8003`), Excel export, and FAIR lineage storage (`Zarr v3` + `LaminDB`).

## 1. Pipeline Architecture (Phase 3 V3)

```text
[Raw Instrument Files: .cdf, .mzML, .qgd, .ch, .dx, .xms, .sms, .csv/.tsv]
                                   │
                                   ▼
   Stage 1: Multi-Format Ingestion & ALS Baseline + Peak Picking (scripts/parse_cdf.py, chroma_phase3/parse_cdf_v2.py)
            - NetCDF (.cdf): Adaptive SavGol (7-21) + prominence-relative peak_widths FWHM + NaN guard
            - Orbitrap/TOF (.mzML): SavGol detection + 2nd-diff MAD S/N >= 3 + >1e6 dynamic TIC caps
            - Shimadzu (.qgd): Multi-encoding decoder (types 0-3 at mz/20.0 & mz/100.0)
            - 1D FID (.ch, .cdf): Extracted without synthetic MS ions
                                   │
                                   ▼
   Stage 2: Deterministic Peak Deconvolution & SST (scripts/gnn_deconv.py, chroma_phase3/deconv_v2.py)
            - Bounded region splitting (MAX_REGION_PEAKS=6, MAX_REGION_SPAN=0.6 min)
            - 2D MS: SVD + BIC rank -> NNLS / MCR-ALS + overflow-safe VarPro-EMG fitting
            - 1D FID: emg_1d_fit or skipped_1d_no_ms (component_purity=None)
                                   │
                                   ▼
   Stage 3: Deterministic Spectral Matching & RI Gating (scripts/spectral_match.py, chroma_phase3/spectral_match_v2.py)
            - Curated SQLite EI library (12,721 records / 10,053 unique key14) + blocklist hygiene
            - Stein-Scott cosine (cos_fwd, cos_rev, ambiguous flag), MSI Levels 1-4 (thr_id=0.70)
            - KovatsCalibrator Van den Dool-Kratz interpolation (|delta_RI| > 50 hard reject)
            - Opt-in --blank <blank.json> matrix/carry-over artifact exclusion (MSI-4)
            - 1D FID peaks stay strictly MSI-4 Unidentified (zero LLM hallucinations)
                                   │
                                   ▼
   Stage 4: Optional AI Triage, Excel Reports & FAIR Storage (scripts/pipeline_server.py, scripts/data_store.py)
            - LiteLLM (:4000) + Phase 2 Sidecar (:8002, TypeSafe Jev /v1/systemone + SQLite cache) + Phase 3 Critic (:8003)
            - Multi-sample Sakoe-Chiba DTW RT alignment (POST /run/align)
            - Zarr v3 arrays + LaminDB lineage + formatted Excel (.xlsx) exports
```

### Canonical vs Legacy Guardrails
- Active Phase 3 production runs strictly on deterministic numerical math (`NNLS/MCR-ALS + VarPro-EMG` and Stein-Scott matching in `chroma_phase3/`). Legacy `torch_geometric` / `PeakDeconvGCN` / `matchms` paths are removed from production and rejected by `scripts/loop1_ghost_runtime.py` and `scripts/test_software_track.py`. The entrypoint filename `scripts/gnn_deconv.py` is retained strictly as a backward-compatible CLI/API wrapper around `chroma_phase3.deconv_v2`.
- Proprietary `.D`/`.raw` folders convert via external `msconvert` where present and fail loudly (`400`/`500`/`504`) if missing or corrupted (no silent dummy `.mzML` XML fallback).
- Stage 3 spectral matching never relies on LLM-generated cosines; Stage 4 optional enrichment (`:8002` / `:4000`) skips 1D FID peaks completely (`_is_fid_no_spectrum`).

### Preprint Lineage & AI Disclosure
- **ChemRxiv V1 (non-peer-reviewed preprint, 31 August 2026):** Kataria, D. DOI [10.26434/chemrxiv.15008097/v1](https://doi.org/10.26434/chemrxiv.15008097/v1). See [MANUSCRIPT_STATUS.md](MANUSCRIPT_STATUS.md) for the transition from the archived V1 draft to the Phase 3 V2 manuscript in preparation.
- **AI Tool Usage Disclosure:** Generative AI coding and editorial assistants (Claude Code and Gemini/Antigravity) were used for software verification, refactoring, and documentation editing under direct author supervision. All mathematical formulations, test validations, and reported benchmarks were verified by Devendra Kataria. Stage 3 spectral matching remains strictly deterministic.

### LLM Cost Governance & Routing (`:4000`, `:8002`, `:8003`)
- LiteLLM proxy (`http://127.0.0.1:4000`, [litellm_config.yaml](litellm_config.yaml)) routes optional Stage 4 unresolved peak queries free-first (`openrouter/meta/muse-ember-1.1:free`, `openrouter/nvidia/nemotron-3.5-super-vl:free`, `openrouter/nvidia/nemotron-3-ultra-550b-a55b:free`, `openrouter/free`), failing over quickly (`num_retries: 1`, `retry_after: 2`) to ultra-cheap OpenRouter backups (`upstage/solar-mini-4-5`, `deepseek/deepseek-v4.1-flash-1017`, `qwen/qwen4-35b-a3b`) and `.env` BYOK Google Gemini keys.
- Removed local OAuth proxy (`:8080`) fallbacks (`watchdog.py` keeps `:8080` disabled behind `ENABLE_CLAUDE_PROXY=true`).
- Phase 2 Sidecar (`:8002`) runs `TypeSafe Jev` `/v1/systemone` bleed/analyte triage (`JEV_ENABLED=true`, ~$0.000021/peak) with prompt compression (`38.9%-44.4%` reduction) and local SQLite caching.

## 2. Pipeline Stages & Components

| Stage | Module(s) | Capabilities |
|---|---|---|
| **Stage 1** | `scripts/parse_cdf.py`, `chroma_phase3/parse_cdf_v2.py` | Multi-format ingestion (`.cdf`, `.mzML`, `.qgd`, `.ch`, `.dx`, `.xms`, `.sms`, `.csv`, `.tsv`), ALS baseline (`spsolve`), prominence-relative FWHM (`peak_widths`), MAD S/N `>= 3`, `np.trapezoid` check |
| **Stage 2** | `scripts/gnn_deconv.py`, `chroma_phase3/deconv_v2.py` | Scan-reloaded matrix extraction, chain splitting (`MAX_REGION_PEAKS=6`, `MAX_REGION_SPAN=0.6` min), `SVD+BIC` rank, `NNLS/MCR-ALS` + `VarPro-EMG`, SST (`T`, `N`, `R_s`, `S/N`) |
| **Stage 3** | `scripts/spectral_match.py`, `chroma_phase3/spectral_match_v2.py`, `ri_calibration.py`, `library_ingest.py` | Curated `12,721`-record SQLite/NPZ EI library (`10,053` `key14`), Stein-Scott weighted cosines, Kovats RI calibration, `MSI 1-4` abstention, opt-in `--blank` subtraction |
| **Stage 4** | `scripts/pipeline_server.py`, `scripts/alignment.py`, `scripts/data_store.py` | FastAPI `:8001` UI/API, startup-safe folder watcher (`baseline_stats`), Sakoe-Chiba DTW alignment, Sidecar `:8002` / `:8003`, Excel + `Zarr v3` + `LaminDB` |

## 3. Installation & Setup

### Prerequisites
- Windows 10/11
- **Python 3.13+** (verified on **Python 3.13** with `venv\Scripts\python.exe`; pure SciPy/NumPy/netCDF4/Pyteomics Phase 3 engine has zero `numba`/`torch_geometric` build blockers)
- Node.js (optional, for n8n workflow `:5678`)
- [ProteoWizard](https://proteowizard.org/) (optional, for proprietary `.D`/`.raw` `msconvert` conversion)

### Installation
1. Clone the repository:
   ```cmd
   git clone https://github.com/ritik730/chroma-agent-alpha.git
   cd chroma-agent-alpha
   ```
2. Create and activate the virtual environment:
   ```cmd
   python -m venv venv
   .\venv\Scripts\activate
   pip install -r requirements.txt
   ```
3. Configure `.env` in the repository root (optional keys for Stage 4 LLM/sidecar enrichment only):
   ```env
   OPENROUTER_API_KEY=your_openrouter_api_key
   CHROMA_BASE_DIR=C:\chroma-agent-alpha
   ```

## 4. Verification & Reproducible Benchmarks

### Automated Tests & Contract Gates
Run from `C:\chroma-agent-alpha`:
```powershell
.\venv\Scripts\python.exe -m pytest -q
# 109 passed, 3 warnings (0 failed, 0 skipped)

.\venv\Scripts\python.exe scripts\test_software_track.py          # 5/5 passed
.\venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\gnn_deconv.py       # PASS
.\venv\Scripts\python.exe scripts\loop1_ghost_runtime.py scripts\spectral_match.py   # PASS
.\venv\Scripts\python.exe -m chroma_phase3.benchmark --quick       # writes outputs/benchmark_results.json
```

### Benchmark Suite Summary (`outputs/benchmark_results.json`, `12,721` Curated Records)

| Suite / Dataset | Key Verified Metrics |
|---|---|
| `SYNTHETIC_AGG_FULL` (3 seeds, `a=2.0`) | `top1=0.750`, `rank1_or_isomer_tie=0.9167`, `top3=1.000`, `FDR=0.0556`, `frag_ratio=1.0`, `component_cosine=0.9621` |
| `SYNTHETIC_RI_CAL` (Kovats calibrated vs uncalibrated) | `top1=0.8333` vs `0.750`, `top3=0.9583` vs `0.9167`, **`FDR=0.000`** vs `0.1111`, `area_recovery_error=0.0601` |
| `HP_MS.CDF` (`n=4`) | `top1=0.500`, `rank1_or_isomer_tie=1.000`, `top3=1.000`, `FDR=0.000`, `frag_ratio=1.0` |
| `FAME_SERIES_MODE` (`n=23`) | `top1=0.1739`, `rank1_or_isomer_tie=0.3043`, `top3=0.7391`, `FDR=0.200`, `abstain_rate=0.4348` |
| `ETHANOL_FID` | `all_msi4_fid=True` (`0` hallucinated IDs on 1D FID) |
| Biological stress (`bio_a0806_079`, `bio_131221ajcsa06_1`) | `24/24` (`MSI-2=6, MSI-3=18, 0` vague) and `87/87` (`MSI-2=24, MSI-3=63, 0` vague) |

### Live Instrument & Public Repository Validation (V3, `2026-12-14`)

| File / Format | Source | Observed V3 Pipeline Outcome |
|---|---|---|
| `Alkane_2.cdf` | Zenodo `10604540` | `33` peaks (`0 -> 33` after FWHM fix), **`25/25` C10-C34 n-alkanes matched** (`mono=True`), `20/33` spectral matches (`3.9s`) |
| `EMILY_FAMESTANDARD01.CDF` | MetaboLights `MTBLS27` | `38` peaks (`4 -> 38` after FWHM fix), **`36/38` matched** (`MSI-2=10, MSI-3=26`), **`21` FAME/methyl hits** (`1.0s`) |
| `Cont13_1.cdf` | Zenodo `10604540` | `48` peaks (`40 -> 48`), **`45/48` matched** (`MSI-2=7, MSI-3=38, MSI-4=3`) (`2.7s`) |
| `Dg41.mzML` (`108.7 MB`) | MetaboLights `MTBLS16826` | Noise ripples cut **`929 -> 166` (-82.1%)**, runtime **`281.56s -> 95.9s` (-65.9%)**, `144/164` matched (`0` artifact names) |
| `N163.qgd` vs `Blank1.qgd` | MetaboLights `MTBLS16810` | Multi-encoding `.qgd` fix lifted N163 to `150/151` matched; opt-in `--blank` filters carry-over artifacts (`85 -> 82` raw, `102 -> 98` deconv) keeping all `37/37` `MSI-2` analytes |
| `VARIAN1.CDF`, `openlab_179.ch`, `chemstation_30.ch` | 1D FID benchmarks | `9/9`, `14/14`, and `26/26` remain `Unidentified` (`MSI-4`, `0` LLM calls wasted) |

Known scope boundary: Agilent binary `P2_1.D` (`MSPeak.bin`) remains outside pure-Python parsing and requires external ProteoWizard `msconvert`.

## 5. How to Run Services

Start LiteLLM (`:4000`), FastAPI Dashboard/API (`:8001`), Phase 2 Sidecar (`:8002`, `JEV_ENABLED=true`), Phase 3 Sidecar (`:8003`), and n8n (`:5678`):
```cmd
.\start_all_services.cmd
```
Stop all services cleanly:
```cmd
.\stop_all_services.cmd
```
Dashboard: `http://localhost:8001` (`raw_data/` startup baseline prevents pre-existing files from re-running on boot; newly added files auto-trigger once).

## 6. Scientific Roadmap
- [gc_modeler.py](scripts/gc_modeler.py) provides the skeleton for future in-silico chromatogram modeling and closed-loop oven/flow method optimization.
