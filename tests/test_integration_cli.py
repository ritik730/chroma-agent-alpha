"""CLI subprocess contract test (Hop 2 fixes): pipeline_server runs
parse_cdf -> gnn_deconv -> spectral_match as separate processes with
CHROMA_BASE_DIR set, expecting outputs under processed/.cache/ with
{_deconvolved,_matched}.json suffixes, rt_start/rt_end on every peak,
unique global peak_index, and "peaks" in the matched JSON.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
INTEG = ROOT / "scripts"
PY = sys.executable
_RAW_DIR = (Path(os.environ["CHROMA_BASE_DIR"]) / "raw_data") if os.environ.get("CHROMA_BASE_DIR") else (ROOT / "raw_data")
HP_CDF = _RAW_DIR / "HP_MS.CDF"
ETH_CDF = _RAW_DIR / "test_ethanol_mix.cdf"
BIO_CDF = _RAW_DIR / "131221ajcsa06_1.cdf"


def _run_cli(script, args, base):
    env = {**os.environ, "CHROMA_BASE_DIR": str(base)}
    r = subprocess.run([PY, str(INTEG / script), *args], cwd=base, env=env,
                       capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, f"{script} failed:\n{r.stdout}\n{r.stderr}"
    return r


def _chain(cdf, base):
    sid = Path(cdf).stem
    cache = base / "processed" / ".cache"
    _run_cli("parse_cdf.py", [str(cdf)], base)
    parsed_p = cache / f"{sid}.json"
    assert parsed_p.is_file(), f"missing {parsed_p}"
    parsed = json.loads(parsed_p.read_text())
    assert parsed["meta"]["source_file"], "source_file missing (subprocess scan reload)"
    for p in parsed["peaks"]:
        assert "rt_start" in p and "rt_end" in p and p["rt_start"] <= p["rt_end"]
    _run_cli("gnn_deconv.py", [str(parsed_p)], base)
    deconv_p = cache / f"{sid}_deconvolved.json"
    assert deconv_p.is_file(), f"missing {deconv_p} (note: _deconvolved, not _deconv)"
    deconv = json.loads(deconv_p.read_text())
    idxs = [p["peak_index"] for p in deconv["peaks"]]
    assert len(idxs) == len(set(idxs)), f"duplicate peak_index: {idxs}"
    for p in deconv["peaks"]:
        assert p["rt_start"] < p["rt_end"], f"zero-width peak {p}"
        assert 0 <= p["peak_index"] < len(parsed["retention_time"]), \
            f"peak_index {p['peak_index']} not global (n={len(parsed['retention_time'])})"
    _run_cli("spectral_match.py", [str(deconv_p), "--library",
                                   str(ROOT / "data" / "library_curated.sqlite")], base)
    matched_p = cache / f"{sid}_matched.json"
    assert matched_p.is_file(), f"missing {matched_p}"
    matched = json.loads(matched_p.read_text())
    assert "peaks" in matched and matched["peaks"], "matched JSON missing peaks key"
    assert matched.get("similarity_threshold") == 0.70
    for p in matched["peaks"]:
        assert "compound_class" in p and "n_fragments_matched" in p
        if p.get("msi_level") == 4:
            assert p["compound_class"] == "unknown"
            assert p["cosine_similarity"] is None
            assert p["n_fragments_matched"] == 0
    return parsed, deconv, matched


@pytest.mark.skipif(not HP_CDF.is_file(), reason="HP_MS.CDF sample absent (read-only Chroma data)")
def test_cli_chain_hp_ms(tmp_path):
    parsed, deconv, matched = _chain(HP_CDF, tmp_path)
    assert len(parsed["peaks"]) == 4
    assert matched["match_count"] == 4


@pytest.mark.skipif(not ETH_CDF.is_file(), reason="ethanol FID sample absent")
def test_cli_chain_ethanol_fid(tmp_path):
    parsed, deconv, matched = _chain(ETH_CDF, tmp_path)
    assert matched["match_count"] == 0
    assert matched["peaks"][0]["cosine_similarity"] is None
    assert matched["peaks"][0]["msi_level"] == 4


def test_synthetic_coeluting_bounds_and_unique_index():
    """Synthetic 2-component co-elution through deconvolve_peaks with real
    scans supplied in-process: bounds non-zero, peak_index global+unique."""
    sys.path.insert(0, str(INTEG))
    import gnn_deconv as gd

    rng = np.random.default_rng(0)
    rt = np.arange(80) * 0.02
    mz = np.array([74., 87., 143., 55., 57., 71., 85., 99.])
    s1 = np.array([100., 60., 40., 10., 5., 5., 5., 5.])
    s2 = np.array([5., 10., 20., 100., 80., 60., 40., 20.])
    p1 = np.exp(-0.5 * ((rt - 0.5) / 0.04) ** 2) * 1000
    p2 = np.exp(-0.5 * ((rt - 0.56) / 0.04) ** 2) * 800
    X = np.maximum(np.outer(p1, s1 / 100) + np.outer(p2, s2 / 100)
                   + rng.normal(0, 1, (len(rt), len(mz))), 0)
    scans = [(mz.copy(), X[i].copy()) for i in range(len(rt))]

    def pk(rt_apex, rt0, rt1, mzv, iv):
        return {"peak_index": int(np.argmin(np.abs(rt - rt_apex))),
                "retention_time": float(rt_apex), "peak_height_mAU": 100.0,
                "peak_area_mAU": 100.0, "peak_start_time": float(rt0),
                "peak_end_time": float(rt1), "rt_start": float(rt0),
                "rt_end": float(rt1), "mz_values": list(mzv),
                "intensity_values": list(iv), "mixed": True, "flank_purity": 0.5}

    peaks_data = {"sample_id": "synth", "retention_time": list(rt),
                  "baseline_corrected": True,
                  "peaks": [pk(0.5, 0.42, 0.60, mz, s1), pk(0.56, 0.48, 0.66, mz, s2)],
                  "_scans_mzinten": scans, "_scans_rt": rt}
    out = gd.deconvolve_peaks(peaks_data)
    assert out["peaks"], "no components emitted"
    idxs = [p["peak_index"] for p in out["peaks"]]
    assert len(idxs) == len(set(idxs)), f"duplicate peak_index {idxs}"
    for p in out["peaks"]:
        assert p["rt_start"] < p["rt_end"], f"zero-width component {p}"
        assert 0 <= p["peak_index"] < len(rt)
    # region-local indices would be small (< mask width); global apex-based
    # indices for rt 0.50/0.56 at dt=0.02 are ~25/28
    assert max(idxs) >= 20, f"peak_index looks region-local, not global: {idxs}"


def test_library_flag_parsing():
    sys.path.insert(0, str(INTEG))
    import spectral_match as sm
    assert sm._parse_library_arg(["--library", "/x/lib.sqlite"]) == "/x/lib.sqlite"
    assert sm._parse_library_arg(["--library=/x/lib.sqlite"]) == "/x/lib.sqlite"
    assert sm._parse_library_arg(["/x/lib.sqlite"]) == "/x/lib.sqlite"
    assert sm._parse_library_arg([]) is None
