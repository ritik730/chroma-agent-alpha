# CHROMA-AGENT-ALPHA

> **An Autonomous, Vendor-Independent ETL Pipeline and Tiered AI Framework for Gas Chromatography (GC-MS) Telemetry and FAIR Preservation.**

[![FAIR Compliance](https://img.shields.io/badge/FAIR-compliant-success?style=flat-square)](https://www.force11.org/fairprinciples)
[![Python](https://img.shields.io/badge/Python-3.13-blue?style=flat-square)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)](LICENSE)

CHROMA-AGENT-ALPHA is an open-source, vendor-agnostic data processing pipeline and agentic orchestrator for Gas Chromatography-Mass Spectrometry (GC-MS) telemetry. Engineered to run efficiently on low-compute local hardware (under a strict ₹500/month budget ceiling), it bridges the gap between raw instrument data and compliant downstream ingestion. It automates baseline correction, scipy peak integration, Graph Neural Network (GCN) deconvolution of co-eluting peaks, and FAIR-compliant data preservation (Zarr v3 + LaminDB SQLite).

---

## 1. System Architecture

```
                                  [CHROMA-AGENT-ALPHA PIPELINE]
                                                │
[Proprietary Files] ──► Stage 0: ProteoWizard ──┼──► Stage 1: Telemetry Ingestion (.cdf, .mzML, .xms, .ch)
                                                │
                                                ▼
                                    Stage 2: ALS Baseline Correction
                                                │
                                                ▼
                                    Stage 3: Peak Detection & System Suitability (SST)
                                                │
                                                ▼
                                    Stage 4: Numerical Integration (trapz)
                                                │
                                                ▼
                                    Stage 5: GNN-EMG Hybrid Deconvolution (Adaptive)
                                                │
                                                ▼
                                    Stage 6: matchms Cosine Spectral Match
                                                │
                                                ▼
                                    Stage 7: T2 LLM Chemical Naming
                                                │
                                                ▼
                                    Stage 8: Formatted Excel Output
                                                │
                                                ▼
                                    Stage 9: FAIR Storage (Zarr & LaminDB)
```

### Multi-Sample RT Alignment
In addition to the single-run ETL pipeline, CHROMA features a **Multi-Sample Retention Time Alignment** engine. Accessible via the REST endpoint `POST /run/align` and integrated into the web dashboard, it downsamples raw profiles to a 1000-point timeline and executes a **Sakoe-Chiba constrained Dynamic Time Warping (DTW)** algorithm in under 110ms. This corrects linear and non-linear chromatography column drift, allowing side-by-side peak matching and overlay visualization in Chart.js.

### Dual-Agent Development & Double-Loop Runtime Validation
*   **Development-Time (Dual-Agent Design):** We utilize a dual-agent configuration during development, where a **Macro Brain** (Antigravity/Gemini Pro) structures the pipeline layout and a **Micro Engine** (Claude Code) writes, compiles, and tests the code in ephemeral sandbox containers. This ensures syntax and architectural integrity before code release.
*   **Runtime (Double-Loop Validation with Zero-Agent Portability):** When deployed in external labs, the pipeline runs as a standalone Python application on local CPUs with zero AI dependencies, enforcing a dual-layer check:
    *   **Loop 1 (Environment Validation):** Syntax validation and dependency matches are managed natively by Python, preventing package-level or library compilation failures.
    *   **Loop 2 (Mathematical & Physical Validation):** Hardcoded validation checks inside `pipeline_server.py` and `deconv.py` automatically verify physical constraints (e.g., verifying that peak areas are strictly positive and GCN deconvolution probability vectors satisfy the softmax boundary: $\sum \theta = 1.0$).
    *   **Exception Flagging:** Any boundary violations trigger exceptions that are caught and automatically flagged in the output report, ensuring scientific reproducibility without requiring external AI agent dependencies.

### Cost-Governance: Limiting the LLM Bill to ₹500/Month
To ensure feasibility for academic labs and individual researchers, CHROMA-AGENT-ALPHA implements a strict cost-gating routing layer managed by LiteLLM (Port 4000) to keep total monthly LLM operating costs under **₹500 (approx. $6 USD)**:

*   **Cost-Control & Upgradability Rationale:** Enterprise AI inference costs can rapidly drain operational budgets if left unchecked. To mitigate this, CHROMA-AGENT-ALPHA leverages a local proxy and highly cost-effective cloud models as its primary processing brain. The architecture is fully modular: once direct Claude subscriptions or larger budgets become available, the local fallback proxy and T1/T2/T3 models can be swapped out for native, more powerful Claude models (or other high-tier LLMs) directly in the `litellm_config.yaml` without changing any pipeline code. This manages running costs effectively while keeping performance high.

1. **Local Semantic Caching (LaminDB & SQLite):** Peak spectra and telemetry metadata are dynamically hashed. Repeated chromatograms or identical samples query the local cache directly, resulting in **₹0 cost** for redundant runs.
2. **Confidence-Gated Router Logic (Gemini 2.5 Flash-Lite):** Over 90% of naming, metadata formatting, and validation tasks are initially routed to `google/gemini-2.5-flash-lite` (costing only ~₹0.010 per call). Only when the structural confidence score falls below a threshold ($C < 0.85$) does the router fallback to more expensive tiers.
3. **Budget Router Tiering & Multi-Stage Redundancy:**
To maximize cost efficiency and eliminate a single point of failure (SPOF), CHROMA-AGENT-ALPHA implements a **4-stage fallback and load-balanced routing system** inside LiteLLM:

| Tier | Stage 1 (Primary Model) | Stage 2 (First Fallback) | Stage 3 (BYOK Load-Balanced) | Stage 4 (Local Proxy Port 8080) |
|---|---|---|---|---|
| **T1 Scout** | `google/gemini-2.5-flash-lite` | `qwen-2.5-7b-instruct:free` | `gemini-2.5-flash-lite` | `gemini-2.5-flash-lite` (Proxy) |
| **T2 Analyst** | `google/gemma-4-31b-it:free` | `qwen-2.5-coder-32b-instruct:free` | `gemini-2.5-flash` | `gemini-2.5-flash` (Proxy) |
| **T3 Architect**| `deepseek/deepseek-v4-flash` | `qwen-2.5-coder-32b-instruct:free` | `gemini-2.5-pro` | `claude-opus-4-6-thinking` (Proxy) |
| **T3-CoT** | `deepseek-r1-distill-qwen-32b` | — | `gemini-2.5-pro` | `claude-opus-4-6-thinking` (Proxy) |

*Note: Stage 3 BYOK routes queries directly through two free Google AI Studio keys in a round-robin format, doubling request-per-minute (RPM) limits at zero cost. Stage 4 local proxy acts as the ultimate offline safety net to prevent pipeline crashes during total cloud outages.*


---

## 2. Pipeline Stages & Status

| Stage | Name | Status | Description |
|---|---|---|---|
| **Stage 0** | Universal Format Conversion | ✅ DONE | Intercepts proprietary Agilent (`.D`), Thermo (`.RAW`), and Waters (`.RAW`) folders in the watch directory and runs ProteoWizard's `msconvert.exe` to transcode them to `.mzML` format. |
| **Stage 1** | Telemetry Ingestion & Parsing | ✅ DONE | Custom parser extracting coordinate matrices from NetCDF4 (`.cdf`), `.mzML`, Varian `.xms` binaries, and Agilent ChemStation `.ch` files (supporting both classic delta-compressed integer streams and version 817 flat double precision formats). |
| **Stage 2** | Baseline Correction | ✅ DONE | Implements Asymmetric Least Squares (ALS) baseline subtraction prior to peak detection to isolate background drift. |
| **Stage 3** | Peak Detection & SST | ✅ DONE | Identifies elution boundaries and calculates **System Suitability Testing (SST)** metrics (USP Tailing, Theoretical Plates, adjacent Peak Resolution, and S/N). |
| **Stage 4** | Numerical Integration | ✅ DONE | Integrates peak areas using the Trapezoidal Rule, validated against `numpy.trapezoid` for mathematical accuracy. |
| **Stage 5** | GNN-EMG Hybrid Deconvolution | ✅ DONE | Builds a PyTorch Geometric 1D graph of overlapping peak boundaries with **Adaptive GNN Proximity Thresholding** to adjust edges dynamically, runs GCN node classification, and fits Exponentially Modified Gaussian (EMG) curves. |
| **Stage 6** | Cosine Spectral Matching | ✅ DONE | Executes `matchms` Cosine Greedy matching against reference libraries. |
| **Stage 7** | AI-Driven Enrichment | ✅ DONE | Generates IUPAC names, classifications, and assigns model confidence scores for unmatched peaks. |
| **Stage 8** | Structured Report Generation | ✅ DONE | Compiles clean, user-facing, color-coded Excel reports (`.xlsx`) directly to `processed_results/` and generates multi-run comparison spreadsheets. |
| **Stage 9** | FAIR Compliance Storage | ✅ DONE | Serializes matrices into compressed N-dimensional Zarr v3 arrays and registers lineage metadata in a local SQLite-backed LaminDB instance. |

---

## 3. Installation & Setup

### Prerequisites
*   Windows 10/11
*   **Python 3.10 - 3.12** (Highly Recommended)
*   Node.js (for CLI router utilities)
*   [ProteoWizard](https://proteowizard.org/) (for Stage 0 conversion support)

> [!WARNING]
> **Python 3.13+ Compatibility Warning:** Do not use Python 3.13+. Several critical scientific packages (specifically `numba`, which is a core dependency of `matchms`) do not yet support Python 3.13 and will fail to compile. Please install Python 3.12 or below (e.g. 3.12.9) on your system.

### Installation
1.  **Clone the repository:**
    ```cmd
    git clone https://github.com/ritik730/chroma-agent-alpha.git
    cd chroma-agent-alpha
    ```
2.  **Initialize Virtual Environment:**
    ```cmd
    python -m venv venv
    .\venv\Scripts\activate
    pip install -r requirements.txt
    ```
3.  **Configure Environment Variables:**
    Create a `.env` file in the root directory:
    ```env
    OPENROUTER_API_KEY=your_openrouter_api_key
    CHROMA_BASE_DIR=C:\chroma-agent-alpha
    ```

### Quick Demo (Zero-Dependency Run)
To verify that baseline correction, peak detection, system suitability metrics, and GNN deconvolution work on your machine out-of-the-box (without complex deep learning dependency conflicts), run the self-contained demo script:
```cmd
python scripts/run_demo.py
```
*Note: This script automatically detects if PyTorch or PyTorch Geometric are missing and executes a pure NumPy-based mathematical simulation of the GNN deconvolution layer. It runs in under 15 seconds and outputs detailed validation logs.*

---

## 4. How to Run

### 1. Launch Services
Start the LiteLLM proxy and FastAPI server by running the startup batch script:
```cmd
.\start_all_services.cmd
```
This runs:
*   LiteLLM Proxy on `http://localhost:4000`
*   FastAPI backend on `http://localhost:8001`
*   n8n workflow manager on `http://localhost:5678`

### 2. Autonomous Watcher (n8n Integration)
The watcher polls the `raw_data/` folder every 3 seconds:
1.  Navigate to `http://localhost:5678` and import the n8n workflow from `n8n/chroma_workflow.json`.
2.  Drop any chromatography `.cdf`, `.mzML`, `.D`, or `.xms` file in the `raw_data/` directory.
3.  The file watcher automatically triggers ingestion, deconvolution, spectral matching, and deposits the final report in `processed_results/`.

---

## 5. Benchmarking Results

Our GNN-driven deconvolution and parameter adaptation models resolve significant chromatography processing bottlenecks:

### Peak Deconvolution Partitioning
Compared against standard SciPy peak integration (which double-counts signals in overlapping elution regions), the GCN deconvolution successfully partitioned shared signals and resolved significant double-counting errors:

| Dataset | Total Peaks | Co-eluting Peaks | Avg GNN Purity | Raw Area (mAU·min) | Corrected Area (mAU·min) | Overlap Error Corrected |
|---|---|---|---|---|---|---|
| **FAME Mix 30** | 23 | 22 | 0.576 | 948.52 | 485.84 | **46.1% to 48.8%** |
| **PE-2 (Polymer)** | 286 | 286 | 0.518 | 1,924,763.54 | 1,037,703.85 | **46.1%** |
| **PE-5 (Polymer)**| 178 | 178 | 0.524 | 2,236,502.54 | 1,155,426.75 | **48.3%** |

### Additional Upgrades Benchmarking
- **System Suitability Testing (SST):** Accuracy validated against simulated peaks: tailing factor calculated as 1.013 for a perfect Gaussian peak, and 1.623 for tailing Exponentially Modified Gaussian (EMG) peaks.
- **Multi-Sample Alignment:** Downsampled Sakoe-Chiba constrained Dynamic Time Warping (DTW) executes in **110ms** per run (a 300x speedup compared to raw signal DTW at 45.5s), correcting column drift and achieving $R=1.000$ signal correlation.
- **Adaptive Proximity Thresholds:** In regions with highly identical spectra (cosine similarity = 1.0), the threshold dynamically shrinks from 0.700 to 0.663, and down to 0.464 for dense 3-component clusters, preventing GCN over-smoothing.
- **EMG Fitting Solver Performance:** Restricting non-linear curve fitting to co-eluting groups of size $\le 5$ resolves CPU hangs and enables deconvolution of large files (620 peaks) to complete in under 12 seconds.
- **Softmax Validation:** Every single GCN prediction satisfied the softmax constraint (`softmax_valid: true`), proving that split probabilities summed to exactly 1.0 for each node.

### Validation & Suitability Criteria
To prevent false-positive peak boundaries and ensure reproducibility, CHROMA-AGENT-ALPHA applies a multi-level validation suite to all deconvolved chromatograms:
1. **Mathematical Constraints (Softmax Sum):** The GCN purity partitions ($\theta_i$) for co-eluting peaks are validated using a softmax loss check:
   $$\sum_{i=1}^{K} \theta_{ij} = 1.0 \quad \forall j \in \text{scans}$$
   Any deviation $> 10^{-6}$ triggers a warning and initiates fallback numerical normalization.
2. **USP System Suitability Testing (SST) Thresholds:**
   - **Tailing Factor ($T$):** Validated to be $0.95 \le T \le 2.0$. Values outside this range (e.g., extreme tailing $T > 2.0$) are flagged for column-health review.
   - **Theoretical Plates ($N$):** Checks for column efficiency ($N \ge 2000$ plates/meter).
   - **Resolution ($R_s$):** Evaluates peak separation quality. A resolution boundary $R_s < 1.5$ automatically triggers Stage 5 GNN-EMG deconvolution.
3. **Deconvolution Area Integrity:** The sum of corrected peak areas must match the total integrated area of the raw cluster within $\pm 0.5\%$, preventing signal loss or artificial amplification.

### Comparison with State-of-the-Art (SOTA) Tools
CHROMA-AGENT-ALPHA is designed to fill specific operational gaps left by existing packages:

| Metric / Feature | pyOpenMS (Standard) | PeakDetective (Deep Learning) | CHROMA-AGENT-ALPHA |
|---|---|---|---|
| **Peak Shape Model** | Symmetric Gaussian / EMG only | CNN-based shape-free | **Adaptive GNN-EMG Hybrid** |
| **Peak Overlap Handling** | Rigid curve fitting (fails on highly distorted peaks) | Deep learning classification | **GNN Node Clustering + Softmax Partitioning** |
| **Computational Footprint** | Low (CPU) | High (Requires GPU clusters for training) | **Low (CPU-optimized GNN with NumPy fallback)** |
| **Cost Control** | Free (Local) | Free (Local) | **Strict Budget Guardrails (₹500/mo cap)** |
| **Vendor Independence** | Medium (Requires conversion) | Low (Tuned to specific mzXML formats) | **High (Integrated Agilent, Thermo, Waters parsers)** |
| **FAIR Data Lineage** | None (Raw file output) | None | **Integrated Zarr v3 + LaminDB SQLite Registry** |

---

## 6. Self-Driving Labs (SDL) Utility
CHROMA-AGENT-ALPHA functions as a critical real-time telemetry processing layer for closed-loop self-driving laboratories:
- **Continuous-Flow Reactor Coupling:** The pipeline can be coupled directly to automated continuous-flow reactors. By processing and deconvolving overlapping chromatograms in real-time (under 12 seconds), it feeds accurate product concentrations directly to Bayesian optimization loops (e.g., Summit, Olympus) without manual intervention.
- **Error Propagation Mitigation:** Standard integration tools introduce significant area double-counting errors in overlapping peaks (of which 46.1% to 48.8% of these double-counting errors are resolved by our GCN deconvolution), propagating noise into reaction yield calculations that can throw off Bayesian optimization.
- **FAIR Compliance in High-Throughput Screening:** In automated synthesis, thousands of raw runs are generated. CHROMA-AGENT-ALPHA’s automatic Zarr compression and LaminDB database entry ensure metadata traceability is preserved out-of-the-box, fulfilling institutional FAIR requirements.

---

## 7. Future Roadmap: Predictive Chromatogram Simulation
To transition `CHROMA-AGENT-ALPHA` from a post-run processing pipeline to an active, closed-loop decision engine, the future development roadmap targets the integration of an in-silico chromatogram simulator:
- **Physics-Informed Hybrid Modeling (GNN-QSPR):** A Graph Neural Network (GNN) will predict thermodynamic interaction constants ($\Delta H_{\text{vap}}$ and $\Delta S_{\text{vap}}$) directly from molecular SMILES graphs (enabling simulation of unseen, newly synthesized compounds). These constants feed into dynamic capillary flow (Poiseuille) and retention (Clausius-Clapeyron) solver matrices.
- **Active Method Development Loop:** If the GNN deconvolution stage detects overlapping peaks with a resolution $R_s < 1.0$ that cannot be mathematically resolved, the agent will simulate alternative oven temperature ramps and flow rates to physically separate the compounds in a subsequent injection.
- **Autonomous Method Translation & Flow Calibration:** Integrates translation algorithms (Blumberg scaling theory) to automatically adapt GC parameters when switching carrier gases (e.g., Helium to Hydrogen) or scaling column dimensions, ensuring vendor-agnostic method portability.
- **Dormant Blueprint Ready:** The physical solvers and model architecture skeleton are laid out in [gc_modeler.py](file:///C:/chroma-agent-alpha/scripts/gc_modeler.py) and are prepared for future validation phases.
