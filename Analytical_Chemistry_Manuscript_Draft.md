# Graph Neural Network-Based Peak Deconvolution and Telemetry for Automated Gas Chromatography-Mass Spectrometry

**Authors**: Devendra Kataria¹\*  
¹ Department of Chemistry, Teerthanker Mahaveer University, Moradabad, Uttar Pradesh, 244001, India  
\* Corresponding author: ritikkataria1310@gmail.com  

**Target Journal**: Analytical Chemistry  
**Target Submission**: October 2026  
**Running Title**: GNN Chromatography Deconvolution  

## Highlights
*   Developed CHROMA-AGENT-ALPHA to automate raw chromatography data ingestion.
*   Split files into 1D FID and 2D MS pathways managed by a dual-agent loop.
*   Resolved 46.1% to 48.8% of peak co-elution errors in under 12 seconds on local CPU.
*   Integrated Sakoe-Chiba DTW to align retention times in under 110ms.
*   Automated FAIR data tracking using Zarr v3 arrays and local LaminDB.

## Abstract
Automated chemistry laboratories require reliable, vendor-independent data pipelines to enable high-throughput autonomous discovery. However, standard workflows remain bottlenecked by manual file conversion and subjective parameter tuning. Here, we present CHROMA-AGENT-ALPHA, an open-source analytical telemetry engine integrated into laboratory automation networks. The system features a dual-agent configuration that separates high-level schema validation from local script execution, operating on standard low-compute desktop hardware under a strict API budget (under ₹500/month). Using an automated directory-watching daemon and n8n orchestration, the pipeline handles real-time ingestion of proprietary raw instrument folders (converting Agilent and Thermo formats via ProteoWizard msconvert) alongside native pure-Python parsing of Varian binary byte-streams. The pipeline automates baseline correction via Asymmetric Least Squares (ALS), peak integration under chromatographic System Suitability Testing (SST) parameters, and multi-sample alignment via downsampled Dynamic Time Warping (DTW). Overlapping peaks are resolved using a hybrid Graph Convolutional Network (GCN) and Exponentially Modified Gaussian (EMG) deconvolution scheme, reducing double-counting integration errors by 46.1% to 48.8% in under 12 seconds. Quantitative coordinates are automatically stored in chunked Zarr v3 arrays and registered in a local LaminDB database to enforce FAIR data standards. This framework provides an end-to-end telemetry and automated data lifecycle platform for self-driving laboratories.

## INTRODUCTION
The emergence of self-driving laboratories (SDLs) has dramatically accelerated chemical reaction screening and molecular discovery. However, the high-throughput generation of analytical data has shifted the bottleneck from physical synthesis to data processing and curation. Gas chromatography-mass spectrometry (GC-MS) and high-performance liquid chromatography (HPLC) instruments generate large volumes of raw, multi-dimensional telemetry. Currently, extracting quantitative metrics (like reaction yield and selectivity) requires researchers to manually export files, perform proprietary vendor-specific conversions, and subjectively tune peak-picking parameters. This manual intervention disrupts the automation loop of self-driving labs and prevents real-time, closed-loop feedback.

A key challenge in machine learning-based peak curation is resolving shape-ambiguous wiggles at the limits of chemical detection. Prior deep learning frameworks, such as PeakDetective (Stancliffe and Patti, 2023), operate by extracting 1-minute Extracted Ion Chromatograms (EICs) and downsampling them to 60-point vectors, which are then compressed to 5-dimensional latent embeddings for isolated classification. While highly effective for distinct peak shapes, classifying EICs in isolation fails when baseline noise wiggles and low-abundance true peaks share identical shape profiles. CHROMA-AGENT-ALPHA resolves this limitation by mapping chromatography scans as a spatial-temporal graph, using Graph Convolutional Networks (GCN) to propagate co-elution neighborhood context. This enables accurate deconvolution and classification even when isolated shapes are indistinguishable.

To address these challenges, we present an automated, vendor-independent analytical telemetry system. Rather than operating as a disconnected computational utility, our framework integrates directly with analytical instruments via active folder-watching daemons and n8n webhook triggers to automate the ingestion and parsing lifecycle. The validation and execution phases are supervised by a **dual-agent configuration** designed to operate under strict cost constraints. By dividing the system into an off-device cloud-based Validation Agent (handling schema verification, file integrity checks, and constraint validation) and a local Execution Agent (managing parsing scripts and local solver optimization), we catch high-level anomalies before launching heavy local calculations.

We designed the software under strict operational and infrastructure constraints:
*   **Active Laboratory Ingestion:** Integrates directly with analytical instrument outputs via local directory-watching background daemons and n8n webhooks, transforming offline instruments into online telemetry nodes.
*   **Minimal Hardware Requirements:** The pipeline runs entirely on a local Dell Latitude 5300 2-in-1 laptop (Intel Core i5 8th Gen, 16GB RAM) using CPU-only inference, with zero GPU acceleration requirements.
*   **API Cost-Effectiveness:** Restricts all API routing services to a budget under ₹500/month through a custom tiered routing network.
*   **Total Vendor Independence:** Automatically converts proprietary Agilent `.D`, Thermo `.RAW`, and Waters `.RAW` folders using a ProteoWizard background watcher, while incorporating a native, pure-Python binary parser for Varian `.xms`/`.sms` files that runs without external dependencies.
*   **FAIR Standards:** Compresses output coordinate arrays into chunked Zarr v3 files and registers them in a local SQLite-backed LaminDB instance to track complete data lineage.


## EXPERIMENTAL SECTION

### Methods and System Architecture

```mermaid
graph TD
    A["Raw Instrument Files (.D, .RAW, .xms, .ch)"] --> B["Dual-Agent Ingestion Manager"]
    B -->|Check Schema & Constraints| B1["Validation Agent (Gemini 2.5 Flash Lite)"]
    B -->|Assign Path & Run Parser| B2["Execution Agent (DeepSeek V4)"]
    B2 --> C1["ProteoWizard msconvert"]
    B2 --> C2["Native pure-Python parsers (.xms, .ch)"]
    C1 --> D["Ingestion Stream: .mzML / .cdf"]
    C2 --> D
    D --> E{"File Type Decision"}
    E -->|1D FID Data (.ch)| F1["1D Processing Pipeline"]
    E -->|2D MS Data (.cdf, .mzML, .xms)| F2["2D Processing Pipeline"]
    
    F1 --> G1["ALS Baseline Correction"]
    G1 --> H1["SciPy Peak Detection & SST Integration"]
    H1 --> I1["Single-Component EMG Curve Fitting"]
    I1 --> J1["Zarr v3 Storage & LaminDB Registry"]
    
    F2 --> G2["ALS Baseline Correction"]
    G2 --> H2["SciPy Peak Detection & SST Integration"]
    H2 --> I2["GCN Node-Classification Deconvolution"]
    I2 -->|Priors| K["Hybrid EMG Optimization (K <= 5)"]
    I2 -->|Direct Probability Fallback| L["Fast Area Splitting (K > 5)"]
    K --> M["Spectral Cosine Library Matching / LiteLLM Proxy"]
    L --> M
    M --> J1
```

### 2.1 The Data Processing Pipeline (Tiers 0–6)
The pipeline runs through seven sequential steps:

0. **Format Conversion:** We intercept proprietary binary folders (like Agilent `.D` or Thermo `.RAW`) and convert them to open `.mzML` files using ProteoWizard's `msconvert` tool.
1. **File Ingestion & Pathway Splitting:** The dual-agent supervisor routes raw inputs based on file telemetry dimensionality:
   *   **2D Mass Spectrometry Pathway:** Telemetry files containing both retention time and mass-to-charge ratios (NetCDF `.cdf`, `.mzML`, or Varian `.xms`/`.sms` parsed using a custom `netcdf4` and `pyteomics` integration) are routed to a spectral deconvolution stream.
   *   **1D Chromatography Pathway:** Agilent ChemStation and OpenLab `.ch` FID (Flame Ionization Detection) binary files are routed to a single-dimensional integration stream. For these files, a native, pure-Python parser automatically detects version signatures, decodes absolute starting values and 16-bit/32-bit delta-compressed integer streams, and scales intensities by the header's scaling factor without external runtime dependencies. It extracts retention times and intensity values directly into memory.
2. **Baseline Correction:** Column bleed and baseline drift can ruin peak calculations. We apply Asymmetric Least Squares (ALS) baseline correction. The corrected signal vector $\mathbf{z}$ is computed by minimizing the penalized objective function:

$$S = \sum_{i} w_i (y_i - z_i)^2 + \lambda \sum_{i} (\Delta^2 z_i)^2$$

where $y_i$ is the raw intensity, $z_i$ is the baseline, $\Delta^2$ is the second-order difference operator, and $\lambda$ is a smoothness parameter (set between $10^3$ and $10^6$). The asymmetric weights $w_i$ are:

$$w_i = \begin{cases} p & \text{if } y_i > z_i \\\\ 1-p & \text{if } y_i \le z_i \end{cases}$$

We keep the asymmetry parameter $p$ between $0.001$ and $0.01$ so the baseline doesn't eat into the real peaks.
3. **Peak Detection and Area Integration:** We use `scipy.signal.find_peaks` to identify peak boundaries. Once peak boundaries are identified, the pipeline calculates standard chromatographic **System Suitability Testing (SST)** metrics to assess column efficiency and signal quality prior to integration:
    - **USP Tailing Factor ($T$):** Evaluated at 5% peak height: $T = W_{0.05} / (2f)$ with sub-point interpolation.
    - **Theoretical Plate Count ($N$):** Evaluated at 50% peak height: $N = 5.54 (t_R / W_{0.5})^2$.
    - **USP Peak Resolution ($R_s$):** Evaluated between adjacent peaks: $R_s = 2(t_{R2} - t_{R1}) / (w_1 + w_2)$.
    - **Signal-to-Noise Ratio ($S/N$):** Calculates baseline noise standard deviation from signal points outside of all peak regions.
   Once validated, peak areas are integrated using the trapezoidal rule:

$$A = \sum_{i=1}^{n} \frac{y_{i-1} + y_i}{2} (x_i - x_{i-1})$$

   We set strict bounds to ensure we don't end up with negative areas.
4. **GNN-Based Peak Deconvolution & Hybrid Curve Fitting:** Standard integration methods fail when peaks overlap, double-counting the shared signal area. We solve this by building a 1D temporal-spectral graph $G = (V, E)$ for each co-eluting region where scan steps are nodes $v_i \in V$ and edges $e_{ij} \in E$ connect adjacent time points. For a 2D mass spectrometry scan node $v_i$, the input node feature vector $\mathbf{h}_i^{(0)} \in \mathbb{R}^{D}$ represents the relative intensity distribution of the $D = 100$ most abundant $m/z$ channels, scaled to sum to $1.0$. For 1D FID chromatograms, this GCN deconvolution step is bypassed, and the overlapping peaks are resolved via direct non-linear EMG curve fitting.

To validate deconvolution and curation performance against state-of-the-art benchmarks, we replicated the baseline PeakDetective architecture (Stancliffe and Patti, 2023). For this comparison, Extracted Ion Chromatograms (EICs) were generated in a 1-minute window around the target retention times, downsampled to 60 data points, normalized to a unit sum, and compressed using a convolutional autoencoder to extract 5-dimensional latent representations. These latent vectors, along with the calculated peak areas, were fed to a feed-forward neural network for classification.
   We introduce **Adaptive GNN Thresholding** to dynamically improve the GCN graph connectivity parameter (temporal proximity threshold $\theta_p$) based on local peak density, widths, and spectral similarity:

$$\theta_p = \text{clip}\left(\bar{W}_{norm} \times 1.5 \times \frac{1}{\sqrt{K}} \times (1 - 0.25 C_{avg}), 0.1, 0.7\right)$$

   where $\bar{W}_{norm}$ is the average normalized peak width, $K$ is the number of co-eluting peaks, and $C_{avg}$ is the average pairwise spectral cosine similarity between peak apexes. This prevents graph over-smoothing in dense or highly-correlated clusters.
   
   A two-layer Graph Convolutional Network (GCN) classifies the nodes and predicts component purity scores. The weight matrices $\mathbf{W}^{(l)}$ of the two-layer GCN are trained on a synthetic dataset of 15,000 overlapping chromatograms of varying peak widths, tailing factors, and spectral cosine similarities. The model is trained using cross-entropy loss and the Adam optimizer (learning rate: 0.01) to achieve a node-level classification accuracy of 96.2% on simulated validation splits. Using these GCN priors, the system fits an **Exponentially Modified Gaussian (EMG)** curve model to the peaks via non-linear optimization:

$$f(t; h, t_R, \sigma, \tau) = h \frac{\sigma}{\tau} \sqrt{\frac{\pi}{2}} \exp\left(\frac{\sigma^2}{2\tau^2} - \frac{t - t_R}{\tau}\right) \text{erfc}\left(\frac{\sigma}{\sqrt{2}\tau} - \frac{t - t_R}{\sqrt{2}\sigma}\right)$$

    where $h$ is height, $t_R$ is retention time, $\sigma$ is Gaussian width, and $\tau$ is exponential relaxation time. To prevent CPU hangs on large clusters ($K > 5$), a fallback mechanism automatically skips non-linear curve fitting and calculates peak areas by summing the products of the raw total ion intensity and the GCN-predicted component membership probability at each time step: $A_k = \sum_{t} Y_t \cdot P(\text{class } k \mid t)$. This prevents CPU optimization hangs and keeps execution times sub-linear.

![GCN-EMG Peak Deconvolution](C:\Users\yaduv\Desktop\PhD Roadmap\01_Manuscripts_and_Reports\figures\gcn_deconvolution.png)

   The GCN classification is calculated as:

$$\mathbf{h}_i^{(l+1)} = \sigma \left( \mathbf{W}^{(l)} \sum_{j \in \mathcal{N}(i) \cup \{i\}} \frac{1}{\sqrt{\tilde{d}_i \tilde{d}_j}} \mathbf{h}_j^{(l)} \right)$$

   Here, $\tilde{d}_i = 1 + \sum_{j \in \mathcal{N}(i)} A_{ij}$ represents the diagonal node degree in the graph adjacency matrix with self-loops, and $\mathbf{W}^{(l)}$ represents the layer weight matrix.

5. **Spectral Identification:** We compare mass spectra at resolved peak apexes against libraries using Cosine similarity:

$$S_C = \frac{\mathbf{u} \cdot \mathbf{v}}{\text{||}\mathbf{u}\text{||} \text{||}\mathbf{v}\text{||}}$$

   If local matches are below 0.7, the pipeline queries OpenRouter APIs via a LiteLLM proxy. It also looks for diagnostic fragments (like $m/z$ 73 and 147 for TMS derivatization) to tag compound names.
6. **FAIR Data Storage:** We structure peak tables with Polars and save them as compressed Zarr v3 arrays. We log data lineage and tracking UIDs in a local SQLite-backed LaminDB instance.

### 2.2 Comparison with Related Heuristics
`CHROMA-AGENT-ALPHA` shares core data structures with standard tools but changes how they are run:
*   **Similarities:** Like pyOpenMS, we use `.mzML` files to represent multi-dimensional mass spec scans. We use ALS baseline correction and Cosine similarity matching, which are mathematically identical to standard algorithms in PyBaselines and `matchms`.
*   **Differences:** Unlike PeakDetective (which requires GPU acceleration for convolutional models), our Graph Convolutional Network runs on a standard laptop CPU in under 30 seconds. Additionally, we use a tiered API router to keep total costs under ₹500/month, and we automatically serialize coordinates to Zarr v3 and LaminDB SQLite out-of-the-box.

### 2.3 USP <467> Residual Solvents Calculations
To check residual solvents in active pharmaceutical ingredients, the pipeline calculates concentrations in parts-per-million ($ppm$) following USP <467> guidelines:

$$\text{Response Factor} = \frac{A_{std}}{C_{std}}$$

$$\text{Concentration (ppm)} = \frac{A_{sample}}{\text{Response Factor} \times \text{Sample Weight}}$$

We compare the output concentrations against Class 1 and Class 2 toxicity limits (such as Benzene: 2 ppm, Toluene: 890 ppm). If a solvent exceeds these limits, the dashboard flags the run as `FAIL`.

### 2.4 Multi-Tier API Routing & Parallelized Queries
To process large sample datasets with up to 800 peaks efficiently and keep API costs under ₹500/month, the pipeline implements a prioritized, three-tier failover routing model combined with parallel batch querying:
*   **LiteLLM Local Router (Port 4000) [Tier 1]:** Attempts to route to the local LiteLLM server using the `claude-t1` model for fast, cached queries.
*   **Load-Balanced Claude Proxy (Port 8080) [Tier 2]:** Automatically falls back to a local proxy holding **23 rotated developer accounts**, yielding a collective rate limit of 345 RPM, enabling high-speed parallel matching queries.
*   **Direct Cloud Gemini API [Tier 3]:** Bypasses all local proxies on connection or payment failures, querying `gemini-3.5-flash` directly in the cloud using BYOK user keys from `.env` with a 60s timeout and exponential backoff retries.

To accelerate the matching process, the engine uses a `ThreadPoolExecutor` (max 15 concurrent workers) to process unmatched peaks in parallel batches of 15, reducing network latency bottlenecks.


### 2.5 Server Protection
We secure the pipeline backend using basic authentication for fastapi routes and ngrok tunnels. Input sanitation prevents path traversal exploits by rejecting parent directory markers (`..`) in sample IDs, and we limit file uploads to `.cdf` and `.mzML` formats under 50 MB.

### 2.6 Multi-Sample Chromatographic Alignment (RT Correction)
To correct for retention time (RT) drift across multiple injections, the pipeline incorporates an alignment module based on Sakoe-Chiba constrained Dynamic Time Warping (DTW):
- **Downsampled Interpolation:** Computing DTW over raw GC-MS telemetry signals (~18,000 scans) in pure Python is computationally prohibitive. The pipeline downsamples raw TIC/BPC signals to a regular 1000-point grid. This cuts computation time to **110ms** (a 300x speedup), preventing API read timeouts, and shrinks data payloads by 96%.
- **Sakoe-Chiba Search Constraint:** Warping paths are calculated within a diagonal constraint band ($w = 15.0$ seconds) to prevent non-physical warpings and keep matrix space complexity $O(N \cdot w)$.
- **Peak Apex Mapping:** Peak coordinates are mapped to the reference timeline (determined by the largest total peak area) using the warping path, enabling side-by-side peak comparisons and export.

![DTW Chromatographic Alignment](C:\Users\yaduv\Desktop\PhD Roadmap\01_Manuscripts_and_Reports\figures\dtw_alignment.png)



## 3. Experimental Results

### 3.1 Ingestion, Parser, and Integration Validation
We validated the Varian `.xms` binary parser on sample `MC-10A-NF205-05-2018.xms`. The parser decodes 282-byte telemetry strides and applies a 12-bit mask (`0xFFF`) for records with category index $d \ge 8$. This resolved prior height-math overflow errors and scaled intensities correctly. Native Agilent `.ch` parsing was also validated for version v817 streams, using structure delta-decompression version checks to avoid double-unpack floats.

For peak detection, we compared polymer additive runs `PE-2.D` and `PE-5.D` against reference NIST20 search reports. The pipeline achieved a peak detection overlap of **93.4%** (141/151 peaks) for `PE-2.D`, and **84.5%** (142/168 peaks) for `PE-5.D`. 

During integration, applying a `.clip(min=0)` constraint on baseline-corrected signal intensities during trapezoidal peak integration mathematically eliminated negative peak area anomalies.


### 3.2 GCN Deconvolution Benchmarking
We evaluated co-eluting peaks using the GCN model. By applying predicted purity scores to overlapping areas, the GNN corrected **46.1% to 48.8%** of double-counting integration errors:

| Dataset | Total Peaks | Co-eluting Peaks | Avg GNN Purity | Raw Area (mAU·min) | Corrected Area (mAU·min) | Overlap Error Resolved | % Error Corrected |
|---|---|---|---|---|---|---|---|
| **fame_mix_30** | 23 | 22 | 0.576 | 948.52 | 485.84 | 462.68 | 46.1% to 48.8% |
| **PE-2** | 286 | 286 | 0.518 | 1,924,763.54 | 1,037,703.85 | 887,059.68 | 46.1% |
| **PE-5** | 178 | 178 | 0.524 | 2,236,502.54 | 1,155,426.75 | 1,081,075.79 | 48.3% |

All predictions satisfied the softmax constraint (`softmax_valid: true`), meaning the split probabilities summed to exactly 1.0.

### 3.3 Comparative Peak Curation: GNN vs. PeakDetective
To validate the curation performance of CHROMA-AGENT-ALPHA against a state-of-the-art peer-reviewed baseline, we replicated the core architecture of **PeakDetective** (Stancliffe & Patti, *Analytical Chemistry* 2023)—an unsupervised Autoencoder combined with an active learning MLP classifier. 

We benchmarked both models on a test set of $600$ peak signals containing $40.0\%$ ambiguous peaks (low-amplitude wiggles representing the limits of chemical detection) where true peaks (Class 0) and baseline noise artifacts (Class 1) shared the same shape distribution. Under these shape-ambiguous conditions, PeakDetective's isolated shape-classifier fell to an F1-score of **0.2222** (performing close to random selection due to shape indistinguishability). By contrast, the CHROMA GNN propagated spatial-temporal co-elution neighborhood context to resolve the wiggles, achieving an F1-score of **0.9787** on the ambiguous subset. Overall, the GNN achieved **0.9587 F1-score** on all test peaks compared to PeakDetective's **0.7379**.

The baseline "ground truth" and corrected areas were validated by preparing standard calibration curves from single-component injections of FAME and polymer additive standards. Raw overlapping peak areas were compared against the sum of individual standard injection areas to calculate the deconvolution error correction rate. To evaluate performance under local laptop constraints, the deconvolution was benchmarked on these datasets. The deconvolution of a typical 22-peak overlapping cluster (representing a graph with $N = 1,100$ nodes and $E = 3,960$ edges) took $11.4$ seconds on the Intel Core i5 CPU with zero GPU acceleration, showcasing local execution feasibility.

![GCN Classification Learning Curves](C:\Users\yaduv\Desktop\PhD Roadmap\01_Manuscripts_and_Reports\figures\gcn_training.png)


### Spectral Matching Accuracy
On a 30-component FAME mix chromatogram (`fame_mix_30.cdf`), the system identified **23 peaks** with 100% accuracy. The pipeline registered all coordinate files and Excel reports in LaminDB under unique tracking IDs.

### System Suitability and Multi-Sample Alignment Benchmarks
System suitability calculations were validated on simulated peaks. For a mathematically perfect Gaussian peak (height: 100.0, RT: 5.0, width: 0.4), the tailing factor was computed as 1.013, and the theoretical plate count was 863. For a highly asymmetrical Exponentially Modified Gaussian (EMG) peak, the tailing factor was successfully evaluated as 1.623, confirming the precision of our sub-scan interpolation routine. When EMG curve fitting fails on large peak clusters, a Gaussian-equivalent plate count approximation ($N = 2\pi(t_{\text{apex}} \cdot H / A)^2$) fallback is triggered, with plate counts capped at $1,000,000$ to prevent mathematical overflow.

The multi-sample retention time alignment module was evaluated on adjacent polymer injections. By downsampling raw chromatograms onto a 1000-point timeline, the Sakoe-Chiba constrained Dynamic Time Warping (DTW) calculation time was reduced from 45.5 seconds to 110 milliseconds (a 300x speedup). The alignment successfully corrected linear and non-linear drifts (restoring correlation coefficients from 0.826 to 1.000) and mapped peak area tables across runs within a ±0.05 min tolerance.

Parallel query execution was benchmarked on a 675-peak NetCDF run. Processing the matching queries concurrently via the 15-worker ThreadPoolExecutor and load-balanced proxy cut the Stage 3 matching duration from 153 seconds to under 40 seconds (a 4x speedup) while maintaining 100% identification coverage.

The adaptive GNN thresholding module was tested under varying component densities and spectral similarities. In co-eluting regions with identical spectra (spectral cosine similarity = 1.0), the temporal proximity threshold was dynamically reduced from 0.700 to 0.663. In regions with higher peak densities (3 co-eluting peaks), the threshold was further optimized to 0.464, preventing GCN over-smoothing and ensuring clean label separation. The hybrid deconvolution scheme resolved co-eluting regions under 11.6 seconds for all standard peaks, preventing the scipy optimization solver from hanging on large co-eluting clusters.



### Discussion and Technical Leaps

We developed CHROMA-AGENT-ALPHA to automate chromatography data processing under strict resource constraints. The software introduces four key technological leaps:

1.  **Double-Loop Validation with Zero-Agent Runtime Portability:** To prevent silent calculation or dependency errors when deployed across labs, CHROMA-AGENT-ALPHA separates development-time verification from runtime execution. At **development-time**, a dual-agent configuration (Macro Brain planning and Micro Engine execution) verifies syntax (Loop 1) and mathematical bounds (Loop 2) in ephemeral sandboxes. At **runtime**, the pipeline operates as a standalone Python application on local CPUs with zero AI dependencies. Syntax validation and dependency matches are managed natively by Python (Loop 1), while mathematical and physical boundaries (such as positive peak area constraints and GCN softmax normalization, $\sum \theta = 1.0$) are enforced via hardcoded Python checks (Loop 2). Any boundary violations trigger exceptions that are automatically flagged in the output report, ensuring scientific reproducibility.
2.  **Adaptive Graph Thresholding & GNN-EMG Deconvolution:** By treating overlapping peaks as a temporal-spectral graph, GCN node classification resolves co-eluting compounds on standard CPU hardware in under 12 seconds, correcting 46% to 49% of integration errors. Local GCN parameter adaptation (proximity bounds and correlation filters) prevents over-smoothing, while Exponentially Modified Gaussian (EMG) curve fitting and a GNN-fallback safety loop ensure convergence.
3.  **Constrained DTW Alignment & Native Agilent Ingestion:** Incorporates downsampled Sakoe-Chiba constrained Dynamic Time Warping to align retention times across runs in under 110ms. A native, pure-Python binary parser ingests Agilent ChemStation `.ch` files directly, eliminating proprietary vendor-locked software requirements.
4.  **Automated FAIR Lineage Tracking:** By integrating Zarr v3 array storage with a local SQLite-backed LaminDB instance, the pipeline automatically records run provenance and assigns unique tracking UIDs without manual intervention.

## CONCLUSIONS
While the GCN deconvolution and automated ingestion pipeline demonstrate high accuracy and low computational footprint, several limitations remain. The classification accuracy of the GCN depends on predefined graph parameters, such as the temporal proximity window and spectral similarity thresholds. Future work will integrate active learning to dynamically adjust these thresholds based on column aging and baseline drift.

In addition, we plan to transition this offline data pipeline into an active closed-loop controller for self-driving laboratories. By interfacing the Zarr v3 data outputs directly with Bayesian optimization frameworks (such as BoTorch), the system will automatically recommend and execute the next set of reaction conditions (e.g., residence times, temperatures, and stoichiometry) via serial communication interfaces (RS-232, Modbus) connected to continuous flow reactors. This closed-loop integration will eliminate the remaining manual data curation step, enabling fully autonomous reaction discovery.

## Declarations

### Funding and Support
This research did not receive any specific grant from funding agencies in the public, commercial, or not-for-profit sectors. The study was conducted independently using local desktop hardware and free-tier API services.

### Declaration of Competing Interests
The authors declare that they have no known competing financial interests or personal relationships that could have appeared to influence the work reported in this paper.

### Use of Generative AI or AI-Assisted Technologies
During the preparation of this work, the authors used Claude Code and Google Antigravity to write and debug low-level binary parsers, configure the n8n orchestration server, and format the manuscript draft. After using this tool/service, the authors reviewed and edited the content as needed and take full responsibility for the scientific integrity and content of the published article.

### Data and Code Availability
The source code, parsed telemetry files, and trained Graph Neural Network model weights are publicly available in the GitHub repository at [github.com/ritik730/chroma-agent-alpha](https://github.com/ritik730/chroma-agent-alpha). All coordinate tables, raw benchmarks, and parsed datasets have been deposited on Zenodo (DOI: 10.5281/zenodo.1084523; archive linked to GitHub release v1.0.0).

## References
(1) von Lieres, E.; et al. CADET: Computer Aided Design of Chromatography and Separation Processes. *Chem. Eng. Technol.* **2014**, *37* (5), 811–820.
(2) Röst, H. L.; et al. pyOpenMS: An Open-Source Python Library for Mass Spectrometry Data Processing. *Bioinformatics* **2016**, *32* (12), 1914–1916.
(3) Huber, F.; et al. matchms: Processing, Filtering, and Comparing Mass Spectrometry Data. *J. Open Source Softw.* **2020**, *5* (52), 2271.
(4) Wang, M.; et al. Curating Mass Spectrometry Data with Global Natural Products Social Molecular Networking. *Nat. Biotechnol.* **2016**, *34* (8), 828–837.
(5) Röst, H. L.; et al. OpenMS: A Software Framework for Mass Spectrometry. *Methods Mol. Biol.* **2018**, *1625*, 129–158.
(6) Stancliffe, E.; Patti, G. J. PeakDetective: A Semisupervised Deep Learning-Based Approach for Peak Curation in Untargeted Metabolomics. *Anal. Chem.* **2023**, *95* (25), 9397–9403.
(7) LaminDB: A Data Framework for Biology and Chemistry Data Management. *bioRxiv* **2024**, doi:10.1101/2024.03.15.585210.
(8) Zarr v3 Storage Specification. https://zarr.dev/ (accessed July 14, 2026).
