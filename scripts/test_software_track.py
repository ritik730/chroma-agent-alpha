"""Software-track tests rewritten for Phase 3 (no V1 GCN/EMG APIs).

Real imports only:
  - chroma_phase3.deconv_v2.emg_profile (overflow-safe EMG)
  - sst_metrics (tailing / plates / resolution / S-N)
  - parse_cdf.load_agilent_ch (real Agilent .ch fixture when present)
  - gnn_deconv.deconvolve_peaks (NNLS/MCR-ALS + VarPro-EMG contract)
Run via pytest (repo root) or directly: python scripts/test_software_track.py
"""
import os
from pathlib import Path

import numpy as np

import gnn_deconv
import parse_cdf
import sst_metrics
from chroma_phase3.deconv_v2 import emg_profile

RAW = (Path(os.environ["CHROMA_BASE_DIR"]) / "raw_data") if os.environ.get("CHROMA_BASE_DIR") else (Path(__file__).resolve().parents[1] / "raw_data")


def test_emg_profile_finite_and_integral():
    t = np.linspace(0, 5, 2000)
    y = emg_profile(t, 1.0, 0.05, 0.02, 1000.0)
    assert np.all(np.isfinite(y)) and np.all(y >= 0)
    # EMG integral over full support = amp * sigma * sqrt(2*pi)
    expected = 1000.0 * 0.05 * np.sqrt(2 * np.pi)
    assert abs(np.trapezoid(y, t) - expected) / expected < 0.03


def test_emg_profile_far_tail_no_overflow():
    t = np.linspace(0, 50, 500)
    y = emg_profile(t, 1.0, 0.05, 0.075, 1000.0)
    assert np.all(np.isfinite(y))


def test_sst_metrics():
    rt = np.linspace(0, 10, 1001)
    y = 5000.0 * np.exp(-0.5 * ((rt - 5.0) / 0.1) ** 2) + np.random.default_rng(0).normal(0, 1, len(rt))
    pk = int(np.argmax(y))
    tf = sst_metrics.calculate_tailing_factor(rt, y, pk, 0, len(rt) - 1)
    assert 0.7 <= tf <= 1.4
    assert sst_metrics.calculate_theoretical_plates(rt, y, pk, 0, len(rt) - 1) > 1000
    snr = sst_metrics.calculate_signal_to_noise(y, float(y[pk]), [(pk - 20, pk + 20)])
    assert snr > 100


def test_load_agilent_ch_real():
    f = RAW / "FID1A.ch"
    if not f.exists():
        print(f"[SKIP] {f} not present")
        return
    rt, intensity, meta = parse_cdf.load_agilent_ch(str(f))
    assert len(rt) == len(intensity) > 0


def test_deconvolve_peaks_ms_two_component():
    rng = np.random.default_rng(0)
    rt = np.arange(120) * 0.02
    mz = np.array([74., 87., 143., 55., 57., 71.])
    s1 = np.array([100., 60., 40., 10., 5., 5.])
    s2 = np.array([5., 10., 20., 100., 80., 60.])
    p1 = emg_profile(rt, 0.50, 0.04, 0.06, 1000.0)
    p2 = emg_profile(rt, 0.58, 0.04, 0.06, 800.0)
    X = np.outer(p1, s1 / 100) + np.outer(p2, s2 / 100) + rng.normal(0, 1, (len(rt), len(mz)))
    X = np.maximum(X, 0)
    scans = [(mz, X[i]) for i in range(len(rt))]
    peaks = [
        {"peak_index": 25, "retention_time": 0.50, "peak_height_mAU": float(p1.max()),
         "peak_area_mAU": float(np.trapezoid(p1, rt)), "rt_start": 0.38, "rt_end": 0.74,
         "mz_values": s1.tolist(), "intensity_values": s1.tolist()},
        {"peak_index": 29, "retention_time": 0.58, "peak_height_mAU": float(p2.max()),
         "peak_area_mAU": float(np.trapezoid(p2, rt)), "rt_start": 0.46, "rt_end": 0.82,
         "mz_values": s2.tolist(), "intensity_values": s2.tolist()},
    ]
    data = {"sample_id": "synth2", "retention_time": rt.tolist(), "peaks": peaks,
            "baseline_corrected": True, "_scans_mzinten": scans}
    out = gnn_deconv.deconvolve_peaks(data)
    assert out["deconvolution"] == "nnls_mcrals_varpro_emg"
    assert len(out["peaks"]) >= 2
    assert not hasattr(gnn_deconv, "PeakDeconvGCN")  # Phase 3: no GCN remnants


def _main():
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for fn in tests:
        try:
            fn()
            print(f"PASS {fn.__name__}")
        except Exception as e:
            failed += 1
            print(f"FAIL {fn.__name__}: {e}")
    print(f"{len(tests) - failed}/{len(tests)} passed")
    return failed


if __name__ == "__main__":
    raise SystemExit(1 if _main() else 0)
