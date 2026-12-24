"""Wave 2 regression tests for dense mzML peak-picking, Alkane RI, and blank subtraction.

All isolated: synthetic TIC / spectra, real downloaded files (read-only), tmp_path isolation.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

import parse_cdf
import spectral_match as sm
from chroma_phase3.ri_calibration import KovatsCalibrator

DL = Path(os.environ.get("CHROMA_EXT_GC_DIR", str(Path(__file__).resolve().parents[1] / "raw_data" / "downloaded_gc")))
ROOT = Path(__file__).resolve().parent.parent


def test_dense_mzml_no_ripple_explosion():
    """Synthetic 1e8 TIC with 10 Gaussians + 0.3% baseline ripples -> 10 peaks, zero ripple explosion."""
    rt = np.linspace(0, 30, 1500)
    amps = np.linspace(2e7, 1e8, 10)
    gausses = sum(
        amp * np.exp(-0.5 * ((rt - mu) / 0.1) ** 2)
        for amp, mu in zip(amps, np.linspace(5, 25, 10))
    )
    ripples = 3e5 * np.sin(rt * 40)
    tic = gausses + ripples
    peaks = parse_cdf.detect_peaks(rt, tic, height_pct=0.01, distance_pts=10, prominence_pct=0.005)
    assert len(peaks) == 10, f"Expected 10, got {len(peaks)}"
    mu_vals = [p["retention_time"] for p in peaks]
    assert np.allclose(sorted(mu_vals), np.linspace(5, 25, 10), atol=0.03)


def test_real_dg41_regression():
    """Dg41.mzML: peak count sharply reduced from 929 noisy detections."""
    f = DL / "Dg41.mzML"
    if not f.exists():
        pytest.skip("Dg41.mzML not downloaded")
    rt, tic, _meta, _ = parse_cdf.load_mzml(str(f))
    baseline = parse_cdf.als_baseline(np.asarray(tic, float))
    corrected = np.asarray(tic, float) - baseline
    peaks = parse_cdf.detect_peaks(np.asarray(rt, float), corrected, height_pct=0.01, distance_pts=10, prominence_pct=0.005)
    assert len(peaks) < 200, f"Dg41 still too many peaks: {len(peaks)}"


def test_alkane_calibrator_monotonic():
    alkane_file = DL / "Alkane_2.cdf"
    dict_file = DL / "Alkane-Dictionary.txt"
    if not alkane_file.exists() or not dict_file.exists():
        pytest.skip("Alkane files missing")
    alkane_map = {}
    for line in dict_file.read_text().splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            alkane_map[int(parts[0])] = float(parts[1])
    rt, tic, _meta = parse_cdf.load_any_file(str(alkane_file))
    baseline = parse_cdf.als_baseline(np.asarray(tic, float))
    corrected = np.asarray(tic, float) - baseline
    peaks = parse_cdf.detect_peaks(np.asarray(rt, float), corrected, height_pct=0.01, distance_pts=10, prominence_pct=0.005)

    matched = []
    peak_rts = np.array([p["retention_time"] for p in peaks]) if peaks else np.array([])
    for carb in sorted(alkane_map):
        expected_rt = alkane_map[carb]
        if len(peak_rts) == 0:
            continue
        idx = int(np.argmin(np.abs(peak_rts - expected_rt)))
        if abs(peak_rts[idx] - expected_rt) < 0.1:
            matched.append((carb, float(peak_rts[idx])))
    assert len(matched) >= 20, f"only {len(matched)} alkanes matched"

    carbons = np.array([c for c, _ in matched], float)
    rts = np.array([r for _, r in matched], float)
    cal = KovatsCalibrator(carbons, rts)
    ris = cal.ri(rts)
    assert np.all(np.diff(ris) > 0), "RI not monotonic"
    errors = [abs(ris[i] - carbons[i] * 100.0) for i in range(len(ris))]
    assert max(errors) < 5.0, f"Max RI residual {max(errors):.1f} > 5"


def test_blank_subtraction_helper_and_match_exclusion(tmp_path):
    """subtract_blank_peaks flags <=3x blank match; match_peaks & --blank CLI exclude it from matches."""
    # Use a real library spectrum for Peak 2 (methyl decanoate) so baseline match would succeed unless excluded
    sample = [
        {
            "peak_index": 1,
            "retention_time": 10.0,
            "peak_area_mAU": 1000.0,
            "mz_values": [74, 87, 143, 55, 43],
            "intensity_values": [100, 65, 30, 45, 50],
        },
        {
            "peak_index": 2,
            "retention_time": 15.0,
            "peak_area_mAU": 100.0,
            "mz_values": [74, 87, 143, 55, 43],
            "intensity_values": [100, 65, 30, 45, 50],
        },
        {
            "peak_index": 3,
            "retention_time": 20.0,
            "peak_area_mAU": 500.0,
            "mz_values": [74, 87, 143, 55, 43],
            "intensity_values": [100, 65, 30, 45, 50],
        },
    ]
    blank = [
        {
            "peak_index": 99,
            "retention_time": 15.0,
            "peak_area_mAU": 50.0,  # Peak 2 is 2x blank (<=3x) -> artifact
            "mz_values": [74, 87, 143, 55, 43],
            "intensity_values": [95, 63, 29, 44, 48],
        },
        {
            "peak_index": 100,
            "retention_time": 20.0,
            "peak_area_mAU": 50.0,  # Peak 3 is 10x blank (>3x) -> true analyte kept
            "mz_values": [74, 87, 143, 55, 43],
            "intensity_values": [95, 63, 29, 44, 48],
        },
    ]

    cleaned = sm.subtract_blank_peaks(sample, blank, rt_tol=0.15, min_cos=0.90, max_ratio=3.0)
    flagged = [p for p in cleaned if p.get("blank_subtracted")]
    kept = [p for p in cleaned if not p.get("blank_subtracted")]
    assert len(flagged) == 1 and flagged[0]["peak_index"] == 2
    assert {p["peak_index"] for p in kept} == {1, 3}

    # Verify match_peaks(blank_peaks=...) actually excludes flagged peak 2 from matches
    base_res = sm.match_peaks({"sample_id": "S_BASE", "peaks": [dict(p) for p in sample]})
    sub_res = sm.match_peaks({"sample_id": "S_SUB", "peaks": [dict(p) for p in sample]}, blank_peaks=blank)
    assert sub_res["match_count"] == base_res["match_count"] - 1
    assert all(m["peak_index"] != 2 for m in sub_res["matches"])
    p2_abs = [a for a in sub_res["abstentions"] if a["peak_index"] == 2]
    assert len(p2_abs) == 1 and p2_abs[0]["abstain_reason"] == "blank_artifact"

    # Verify CLI --blank <json>
    s_json = tmp_path / "sample.json"
    b_json = tmp_path / "blank.json"
    s_json.write_text(json.dumps({"sample_id": "CLI_TEST", "peaks": sample}), encoding="utf-8")
    b_json.write_text(json.dumps({"sample_id": "BLANK_TEST", "peaks": blank}), encoding="utf-8")
    env = dict(os.environ)
    env["CHROMA_BASE_DIR"] = str(tmp_path)
    proc = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "spectral_match.py"), str(s_json), "--blank", str(b_json)],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    out_file = tmp_path / "processed" / ".cache" / "CLI_TEST_matched.json"
    assert out_file.exists(), proc.stdout + proc.stderr
    cli_res = json.loads(out_file.read_text(encoding="utf-8"))
    assert cli_res["match_count"] == sub_res["match_count"]
    assert all(m["peak_index"] != 2 for m in cli_res["matches"])


def test_n163_vs_blank1_smoke():
    """N163 vs Blank1: match_peaks(blank_peaks=...) removes blank artifacts without dropping true analytes."""
    n163 = DL / "N163.qgd"
    blank1 = DL / "Blank1.qgd"
    if not n163.exists() or not blank1.exists():
        pytest.skip("N163/Blank1 missing")

    n163_parsed = parse_cdf.parse_cdf(str(n163))
    b1_parsed = parse_cdf.parse_cdf(str(blank1))

    before_res = sm.match_peaks({"sample_id": "N163", "peaks": [dict(p) for p in n163_parsed["peaks"]]})
    after_res = sm.match_peaks(
        {"sample_id": "N163", "peaks": [dict(p) for p in n163_parsed["peaks"]]},
        blank_peaks=b1_parsed["peaks"],
    )
    before = before_res["match_count"]
    after = after_res["match_count"]
    flagged_n = sum(1 for p in after_res["peaks"] if p.get("blank_subtracted"))

    assert flagged_n >= 1
    assert after < before
    assert after >= int(0.7 * before)
