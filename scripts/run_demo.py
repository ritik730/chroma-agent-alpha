"""
run_demo.py - Self-contained deterministic demo for CHROMA-AGENT-ALPHA Phase 3.
Calls real chroma_phase3.deconv_v2.deconv_region (NNLS/MCR-ALS + VarPro-EMG)
and chroma_phase3.spectral_match_v2.match_query (Stein-Scott) on synthetic data.
No torch, no matchms, no GNN. Runs in <15s.
"""
from __future__ import annotations

import os
import sys
import time

import numpy as np

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from chroma_phase3.deconv_v2 import deconv_region, emg_profile, scans_to_matrix
from chroma_phase3.spectral_match_v2 import MatchConfig, match_query

np.set_printoptions(precision=4, suppress=True)


def build_synthetic_run():
    """Two co-eluting EMG components with distinct EI spectra on RT grid 0..6 min."""
    rt = np.arange(0.0, 6.0, 0.05)
    mz_axis = np.array([43, 57, 73, 74, 87, 101, 115, 143], dtype=float)
    s1 = np.array([0.4, 0.3, 0.0, 1.0, 0.7, 0.2, 0.0, 0.3], dtype=float)
    s2 = np.array([0.9, 1.0, 0.0, 0.1, 0.1, 0.5, 0.4, 0.0], dtype=float)
    c1 = emg_profile(rt, 2.50, 0.12, 0.06, 100.0)
    c2 = emg_profile(rt, 2.75, 0.12, 0.06, 80.0)
    X = np.outer(c1, s1) + np.outer(c2, s2)
    scans = [(mz_axis.tolist(), X[i].tolist()) for i in range(len(rt))]
    return rt, scans, mz_axis


def build_library():
    """Tiny CSR-indexed synthetic EI library matching the two component spectra."""
    entries = [
        ("Methyl hexanoate (synthetic)", "AAAAAAAAAAAAAA-UHFFFAOYSA-N", "C7H14O2",
         [43, 57, 74, 87, 101, 143], [40, 30, 100, 70, 20, 30], 920.0, "kovats_alkane"),
        ("Octane-like (synthetic)", "BBBBBBBBBBBBBB-UHFFFAOYSA-N", "C8H18",
         [43, 57, 101, 115], [90, 100, 50, 40], 800.0, "kovats_alkane"),
    ]
    rows, lib_mz, lib_inten, offsets = [], [], [], {}
    for i, (name, inchikey, formula, mzs, intens, ri, scale) in enumerate(entries):
        off = len(lib_mz)
        lib_mz.extend(mzs)
        lib_inten.extend(intens)
        offsets[i] = (off, len(mzs))
        rows.append({
            "id": i,
            "name": name,
            "inchikey": inchikey,
            "key14": inchikey.split("-")[0],
            "formula": formula,
            "ri_consensus": ri,
            "ri_scale": scale,
            "provenance": "public_library",
        })
    return rows, np.array(lib_mz, float), np.array(lib_inten, float), offsets


def main():
    t0 = time.time()
    print("====================================================")
    print("   CHROMA-AGENT-ALPHA: PHASE 3 DETERMINISTIC DEMO   ")
    print("====================================================")

    rt, scans, mz_axis = build_synthetic_run()
    rows, lib_mz, lib_inten, offsets = build_library()
    X, _ = scans_to_matrix(scans, mz_axis)

    print(f"[1/3] Synthetic co-eluting run: {len(rt)} scans x {len(mz_axis)} m/z")
    comps = deconv_region(rt, X, mz_axis, max_components=3)
    print(f"[2/3] Deconv (NNLS/MCR-ALS + VarPro-EMG): {len(comps)} components")
    for c in comps:
        print(
            f"      RT={c.rt_min:.2f} area={c.area:.3f} src={c.area_source} "
            f"emg_fb={c.emg_fallback} resid={c.residual_fraction:.4f}"
        )

    print("[3/3] Spectral match (Stein-Scott cosine, MSI 1-4):")
    cfg = MatchConfig()
    for c in comps:
        res = match_query(
            np.array(c.mz_values, float),
            np.array(c.intensity_values, float),
            rows,
            lib_mz,
            lib_inten,
            offsets,
            cfg,
            ri_calibrated=False,
        )
        top_name = res.get("compound_name", "unidentified")
        score = res.get("final_score", res.get("cos_fwd"))
        print(
            f"      RT={c.rt_min:.2f} -> {top_name} "
            f"(MSI-{res.get('msi_level')}, score={score:.4f}, reason={res.get('abstain_reason')})"
        )

    dt = time.time() - t0
    print("----------------------------------------------------")
    print(f"Demo complete in {dt:.2f}s (<15s target): PASS")
    assert len(comps) >= 2, f"expected >=2 components, got {len(comps)}"
    assert dt < 15.0, f"demo too slow: {dt:.2f}s"


if __name__ == "__main__":
    main()
