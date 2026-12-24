"""Core unit tests with REAL imports (replaces legacy mock-array tests).

Covers: parse_cdf.als_baseline + decode_delta + load_agilent_ch (real .ch),
sst_metrics tailing/plates/resolution, KovatsCalibrator, alignment DTW.
"""
import os
from pathlib import Path

import numpy as np
import pytest

import parse_cdf
import sst_metrics
from alignment import dtw_sakoe_chiba
from chroma_phase3.ri_calibration import KovatsCalibrator

RAW = (Path(os.environ["CHROMA_BASE_DIR"]) / "raw_data") if os.environ.get("CHROMA_BASE_DIR") else (Path(__file__).resolve().parents[1] / "raw_data")
FID_CH = RAW / "FID1A.ch"


def _gauss(rt, mu, sig, amp):
    return amp * np.exp(-0.5 * ((rt - mu) / sig) ** 2)


def test_als_baseline_removes_drift_keeps_peak():
    rt = np.linspace(0, 10, 500)
    y = _gauss(rt, 5.0, 0.15, 1000.0) + 50 + 2 * rt  # drift + peak
    base = parse_cdf.als_baseline(y, lam=1e5, p=0.01, n_iter=10)
    assert base.shape == y.shape and np.all(np.isfinite(base))
    corrected = y - base
    assert corrected.max() > 800  # peak preserved
    assert base[int(np.argmax(corrected))] < 0.3 * corrected.max()  # baseline well below apex


def test_decode_delta_roundtrip():
    import struct
    # segment: header 0x10, len 3, deltas +100, -40, absolute marker -32768 -> 777
    buf = bytes([0x10, 3]) + struct.pack(">h", 100) + struct.pack(">h", -40) \
        + struct.pack(">h", -32768) + struct.pack(">i", 777)
    out = parse_cdf.decode_delta(buf, 0)
    assert list(out) == [100.0, 60.0, 777.0]


def test_load_agilent_ch_real_file():
    if not FID_CH.exists():
        pytest.skip(f"real .ch fixture missing: {FID_CH}")
    rt, intensity, meta = parse_cdf.load_agilent_ch(str(FID_CH))
    assert len(rt) > 0 and len(rt) == len(intensity)
    assert np.all(np.isfinite(intensity))


def test_sst_tailing_and_plates_symmetric_peak():
    rt = np.linspace(0, 10, 1001)
    y = _gauss(rt, 5.0, 0.1, 5000.0)
    pk = int(np.argmax(y))
    tf = sst_metrics.calculate_tailing_factor(rt, y, pk, 0, len(rt) - 1)
    assert 0.8 <= tf <= 1.25  # symmetric Gaussian -> USP tailing ~1
    n = sst_metrics.calculate_theoretical_plates(rt, y, pk, 0, len(rt) - 1)
    assert n > 1000


def test_sst_resolution_formula():
    p1 = {"retention_time": 5.0, "rt_start": 4.9, "rt_end": 5.1}
    p2 = {"retention_time": 5.5, "rt_start": 5.4, "rt_end": 5.6}
    assert sst_metrics.calculate_resolution(p1, p2) == pytest.approx(2.5)


def test_kovats_calibrator_interpolation_and_clamp():
    cal = KovatsCalibrator([8, 9, 10, 11], [2.0, 3.0, 4.5, 6.0])
    assert cal.ri(3.0) == pytest.approx(900.0)
    assert cal.ri(3.75) == pytest.approx(950.0)  # halfway 9->10
    assert cal.ri(99.0) == pytest.approx(1100.0)  # clamp above ladder
    assert cal.ri(-5.0) == pytest.approx(800.0)  # clamp below ladder


def test_dtw_identical_sequences():
    a = np.array([0., 1., 5., 9., 5., 1., 0.])
    path = dtw_sakoe_chiba(a, a.copy(), window=10)
    assert path[0][0] == 0 and path[-1][0] == len(a) - 1
    assert all(i <= j + 10 and j <= i + 10 for i, j in path)
