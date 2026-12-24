# Manuscript Status — CHROMA-AGENT-ALPHA

The previous working draft (`Analytical_Chemistry_Manuscript_Draft.md`) has been removed from this repository because it described the superseded V1 architecture and contained outdated benchmark figures. Keeping outdated claims in the public root risked misleading external reviewers.

## Preprint Lineage

- **ChemRxiv V1 (posted 31 August 2026, non-peer-reviewed preprint):**
  Kataria, D. *CHROMA-AGENT-ALPHA: An Open-Source Agentic Workflow Engine for Automated Chromatography Preprocessing, GNN-Based Peak Deconvolution, and FAIR Data Lineage.*
  DOI: [10.26434/chemrxiv.15008097/v1](https://doi.org/10.26434/chemrxiv.15008097/v1)

## V2 Manuscript Preparation

The revised V2 manuscript (targeting ChemRxiv V2 first, followed by *Analytical Chemistry*) is in preparation using the verified Phase 3 codebase and metrics recorded in [README.md](README.md) and [outputs/benchmark_results.json](outputs/benchmark_results.json):

- Deterministic `SVD+BIC` rank selection with `NNLS / MCR-ALS + VarPro-EMG` deconvolution (`chroma_phase3/deconv_v2.py`), replacing V1 graph neural network deconvolution in production.
- Stein-Scott (`a=2.0, b=0.5`, siloxane `0.20`) cosine similarity matching with Van den Dool-Kratz Kovats RI gating and Sumner `MSI 1-4` abstention across `12,721` curated EI spectra (`10,053` unique InChIKey first blocks).
- Open-access multi-instrument validation across `Alkane_2.cdf` (`25/25` C10-C34 monotonic ladder), `EMILY_FAMESTANDARD01.CDF` (`38` peaks, `36/38` matched), `Cont13_1.cdf` (`48` peaks, `45/48` matched), `Dg41.mzML` (`929 -> 166` ripples, `281.56s -> 95.9s`), `N163.qgd` vs `Blank1.qgd` opt-in blank subtraction, and `100%` `MSI-4` abstention on 1D FID controls.
- Full reproducible test suite passing (`109` passed, `0` failed, `0` skipped) and transparent scope limit noting Agilent binary `P2_1.D` (`MSPeak.bin`) requires external ProteoWizard `msconvert`.

## AI Tool Usage Disclosure

Generative AI coding and editorial assistants (Claude Code and Gemini/Antigravity) were used for software engineering verification, code refactoring, documentation editing, and optional Stage 4 sidecar prototyping under direct author supervision. All study design, mathematical implementations, test validations, and public benchmark claims were verified by Devendra Kataria, who assumes full responsibility for repository content. Stage 3 spectral similarity scoring remains strictly deterministic.
