# Release State & Change Summary — CHROMA-AGENT-ALPHA

- **Current Phase:** Phase 3 V3 Production Verified (`2026-12-24` pristine public cleanup)
- **Status:** Verified (`109` passed, `0` failed, `0` skipped in pytest; `5/5` software track; ghost runtime `PASS`)

## Verified Revisions Summary

1. **Multi-Format Ingestion & Peak Picking (`scripts/parse_cdf.py`, `chroma_phase3/parse_cdf_v2.py`)**:
   - Fixed high-baseline NetCDF FWHM collapse using prominence-relative `peak_widths`, scan-rate adaptive SavGol smoothing (`7-21` odd), `np.nan_to_num` sanitization, and baseline-relative apex averaging (`Alkane_2.cdf`: `0 -> 33` peaks, `25/25` C10-C34 monotonic ladder; `EMILY_FAMESTANDARD01.CDF`: `4 -> 38` peaks, `36/38` matched; `Cont13_1.cdf`: `40 -> 48` peaks, `45/48` matched).
   - Hardened dense `.mzML` peak picking with 2nd-difference MAD `noise_sigma` (`S/N >= 3`), scan-density adaptive distance, and dynamic TIC caps (`Dg41.mzML`: `929 -> 166` ripples, `-82.1%`; runtime `281.56s -> 95.9s`, `-65.9%`).
   - Added Shimadzu `.qgd` multi-encoding decoder (`scan_type` 0-3 at `mz/20.0` and `mz/100.0`).
   - Removed silent dummy `.mzML` fallback on proprietary conversion failures (now fails loudly with HTTP `400`/`500`/`504`).

2. **Deterministic Deconvolution (`scripts/gnn_deconv.py`, `chroma_phase3/deconv_v2.py`)**:
   - Replaced V1 graph neural network runtime with `SVD+BIC` rank selection, `NNLS / MCR-ALS` unmixing, and overflow-safe `VarPro-EMG` fitting (`MAX_REGION_PEAKS=6`, `MAX_REGION_SPAN=0.6` min).
   - Retained `scripts/gnn_deconv.py` filename strictly as a compatibility entrypoint.
   - Separated 1D FID handling (`emg_1d_fit` / `skipped_1d_no_ms`, `component_purity=None`).

3. **Spectral Matching, RI Gating & Library Hygiene (`scripts/spectral_match.py`, `chroma_phase3/spectral_match_v2.py`, `library_ingest.py`)**:
   - Stein-Scott weighted cosine similarity (`a=2.0, b=0.5`, siloxane down-weight `0.20`), `cos_fwd`/`cos_rev`/`ambiguous` metadata, Sumner `MSI 1-4` abstention (`thr_id=0.70`), and `KovatsCalibrator` Van den Dool-Kratz interpolation (`|delta_RI| > 50` hard reject).
   - Added opt-in blank subtraction (`subtract_blank_peaks` and CLI `--blank <json>`) excluding carry-over artifacts as `MSI-4` (`blank_artifact`).
   - Purged vague, contamination, and annotation rows (`very close to`, `double bin`) from `data/library_curated.sqlite` -> **`12,721` records (`10,053` unique `key14`)** while preserving `5` `z C* FAME internal standard` entries.
   - Enforced zero LLM calls on Stage 3 cosines and excluded 1D FID peaks from Stage 4 enrichment (`_is_fid_no_spectrum`).

4. **Public Repository Hygiene (`2026-12-24`)**:
   - Added MIT `LICENSE`, removed scratch/test `.docx`, internal logs (`agent_exchange/`, `STUDY_JOURNAL.md`, `memory/`), legacy JS helpers (`lib/`), and outdated V1 `Analytical_Chemistry_Manuscript_Draft.md` (replaced with [MANUSCRIPT_STATUS.md](MANUSCRIPT_STATUS.md)).
   - Updated `setup.py`, `requirements.txt`, `install.ps1`, `scripts/dashboard.html`, `scripts/run_demo.py`, `scripts/pipeline_server.py`, `scripts/router.py`, `scripts/gc_modeler.py`, `GROUNDING.md`, `start.cmd`, `start_all_services.cmd`, `data/library_meta.json`, and test fixtures to remove legacy V1 framework labels, outdated Python version warnings, and hardcoded user paths.
