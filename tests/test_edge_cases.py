"""Phase B edge-case tests (Package 3.3).

Isolation: all writes go to pytest tmp_path. Live processed/ and
processed/chroma_store.zarr are never touched (data_store path monkeypatched).
Real raw files under C:\\chroma-agent-alpha\\raw_data are read-only inputs.
"""
import os
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

import parse_cdf
from alignment import align_chromatogram_signals, map_and_align_peaks

RAW = (Path(os.environ["CHROMA_BASE_DIR"]) / "raw_data") if os.environ.get("CHROMA_BASE_DIR") else (Path(__file__).resolve().parents[1] / "raw_data")
HP_CDF = RAW / "HP_MS.CDF"


# ── Non-NetCDF loaders on real files ──────────────────────────────────────────

def test_load_agilent_ch_real():
    f = RAW / "FID1A.ch"
    if not f.exists():
        pytest.skip("FID1A.ch fixture missing")
    rt, intensity, meta = parse_cdf.load_agilent_ch(str(f))
    assert len(rt) == len(intensity) > 0
    assert np.all(np.isfinite(intensity))


def test_load_mzml_real():
    pytest.importorskip("pyteomics")
    f = RAW / "GCMS_test_01.mzML"
    if not f.exists():
        pytest.skip("GCMS_test_01.mzML fixture missing")
    rt, intensity, meta, spectra = parse_cdf.load_mzml(str(f))
    assert len(rt) == len(intensity) == len(spectra) > 5


def test_load_xms_real():
    f = RAW / "DCM1.SMS"
    if not f.exists():
        pytest.skip("DCM1.SMS fixture missing")
    rt, intensity, meta, spectra = parse_cdf.load_xms(str(f))
    assert len(rt) == len(intensity) > 0


def test_load_any_file_routes_ch():
    f = RAW / "FID1A.ch"
    if not f.exists():
        pytest.skip("FID1A.ch fixture missing")
    rt, intensity, meta = parse_cdf.load_any_file(str(f))
    assert len(rt) == len(intensity) > 0


# ── pipeline_server: dummy mzML fallback removed ──────────────────────────────

def _setup_proprietary(tmp_path, monkeypatch):
    pipeline_server = pytest.importorskip("pipeline_server")
    pytest.importorskip("fastapi")
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()
    src = raw_dir / "sample.raw"
    src.write_bytes(b"\x00\x01fake-proprietary")
    monkeypatch.setattr(pipeline_server, "RAW_DIR", raw_dir)
    monkeypatch.setattr(shutil, "which", lambda _: "msconvert_fake")
    return pipeline_server, raw_dir


def test_check_and_convert_failure_raises_no_dummy(tmp_path, monkeypatch):
    ps, raw_dir = _setup_proprietary(tmp_path, monkeypatch)

    def fake_run(*a, **k):
        return SimpleNamespace(returncode=1, stderr="msconvert boom", stdout="")

    monkeypatch.setattr(ps.subprocess, "run", fake_run)
    with pytest.raises(ps.HTTPException) as ei:
        ps.check_and_convert_proprietary_file("sample.raw")
    assert ei.value.status_code == 500
    assert not (raw_dir / "sample.mzML").exists()  # zero dummy mzML written


def test_check_and_convert_timeout_raises_no_dummy(tmp_path, monkeypatch):
    ps, raw_dir = _setup_proprietary(tmp_path, monkeypatch)

    def fake_run(*a, **k):
        raise subprocess.TimeoutExpired(cmd="msconvert", timeout=300)

    monkeypatch.setattr(ps.subprocess, "run", fake_run)
    with pytest.raises(ps.HTTPException) as ei:
        ps.check_and_convert_proprietary_file("sample.raw")
    assert ei.value.status_code == 504
    assert not (raw_dir / "sample.mzML").exists()


def test_check_and_convert_missing_msconvert_raises_400(tmp_path, monkeypatch):
    import glob
    ps, raw_dir = _setup_proprietary(tmp_path, monkeypatch)
    monkeypatch.setattr(shutil, "which", lambda _: None)
    monkeypatch.setattr(glob, "glob", lambda _: [])
    with pytest.raises(ps.HTTPException) as ei:
        ps.check_and_convert_proprietary_file("sample.raw")
    assert ei.value.status_code == 400
    assert not (raw_dir / "sample.mzML").exists()


# ── alignment ─────────────────────────────────────────────────────────────────

def test_align_signals_and_peaks():
    rt = np.linspace(1, 10, 100)
    sig = np.exp(-0.5 * ((rt - 5.0) / 0.3) ** 2) * 1000
    aligned, path = align_chromatogram_signals(rt, sig, rt.copy(), sig.copy(), window_seconds=15.0)
    assert aligned.shape == sig.shape
    assert np.allclose(aligned, sig, atol=1e-6)
    peaks_ref = [{"peak_index": 7, "retention_time": float(rt[int(np.argmax(sig))])}]
    peaks_tgt = [{"peak_index": 3, "retention_time": float(rt[int(np.argmax(sig))])}]
    ref2, tgt2 = map_and_align_peaks(peaks_ref, peaks_tgt, rt, rt, path)
    assert tgt2[0]["matched_peak_index"] == 7
    assert ref2[0]["matched_peak_index"] == 3
    assert "aligned_rt" in tgt2[0]


# ── data_store zarr round-trip in tmp_path ────────────────────────────────────

def test_data_store_zarr_roundtrip_tmp(tmp_path, monkeypatch):
    zarr = pytest.importorskip("zarr")
    import data_store

    store = tmp_path / "chroma_store.zarr"
    monkeypatch.setattr(data_store, "ZARR_STORE_PATH", str(store))
    peak = {"peak_index": 175, "retention_time": 6.431, "peak_height_mAU": 100.0,
            "peak_area_mAU": 12345.0, "component_purity": 1.0, "coeluting": False,
            "compound_name": "BIPHENYL", "compound_class": "unknown",
            "match_score": 0.99, "confidence": "high"}
    monkeypatch.setattr(data_store, "load_merged_peak_data", lambda sid: {"peaks": [peak]})
    out = data_store.save_run_to_zarr("edge_sample", str(HP_CDF))
    assert Path(out).exists()
    grp = zarr.open_group(str(store), mode="r")["edge_sample"]
    assert grp.attrs["sample_id"] == "edge_sample"
    assert grp.attrs["num_peaks"] == 1
    assert grp["retention_times"].shape[0] > 0
    assert float(grp["peak_area"][0]) == pytest.approx(12345.0)
    assert str(grp["peak_compound_name"][0]) == "BIPHENYL"


# ── gnn_deconv 1D FID overlapping peaks: deterministic, no insufficient_data ──

def _fid_peaks_data(with_scans):
    from chroma_phase3.deconv_v2 import emg_profile
    rt = np.arange(120) * 0.02
    p1 = emg_profile(rt, 0.50, 0.04, 0.03, 1000.0)
    p2 = emg_profile(rt, 0.58, 0.04, 0.03, 800.0)
    tic = p1 + p2
    peaks = [
        {"peak_index": 25, "retention_time": 0.50, "peak_height_mAU": float(tic[25]),
         "peak_area_mAU": float(np.trapezoid(p1, rt)), "rt_start": 0.36, "rt_end": 0.78,
         "mz_values": [0.0], "intensity_values": [float(tic[25])]},
        {"peak_index": 29, "retention_time": 0.58, "peak_height_mAU": float(tic[29]),
         "peak_area_mAU": float(np.trapezoid(p2, rt)), "rt_start": 0.44, "rt_end": 0.86,
         "mz_values": [0.0], "intensity_values": [float(tic[29])]},
    ]
    data = {"sample_id": "fid1d", "retention_time": rt.tolist(), "peaks": peaks,
            "baseline_corrected": True}
    if with_scans:
        data["_scans_mzinten"] = [(np.array([0.0]), np.array([float(v)])) for v in tic]
    return data


def test_gnn_deconv_1d_with_tic_emg_fit():
    import gnn_deconv
    out = gnn_deconv.deconvolve_peaks(_fid_peaks_data(with_scans=True))
    assert len(out["peaks"]) >= 2
    for p in out["peaks"]:
        assert p.get("deconv_status") == "emg_1d_fit"
        assert p.get("component_purity") is None
        assert p.get("deconv_status") != "insufficient_data"


def test_gnn_deconv_1d_without_tic_skipped_status():
    import gnn_deconv
    out = gnn_deconv.deconvolve_peaks(_fid_peaks_data(with_scans=False))
    assert len(out["peaks"]) == 2
    for p in out["peaks"]:
        assert p.get("deconv_status") == "skipped_1d_no_ms"
        assert p.get("component_purity") is None
