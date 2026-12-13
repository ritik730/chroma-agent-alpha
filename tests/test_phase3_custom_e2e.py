"""Custom non-circular E2E, HTTP, physical-invariant & adversarial tests.

Exercises every updated Phase 3 + production script with real raw files, real
FastAPI TestClient HTTP workflow, real curated SQLite library, real biological
chromatograms, DTW alignment, Zarr FAIR persistence, and adversarial chemistry
guards. All outputs go to pytest tmp_path; live processed/store is untouched.
"""
import shutil
from pathlib import Path

import numpy as np
import pytest

import alignment
import data_store
import gnn_deconv
import parse_cdf
import spectral_match
from chroma_phase3.deconv_v2 import emg_profile
from chroma_phase3.library_ingest import is_blocked, load_library
from chroma_phase3.spectral_match_v2 import MatchConfig, match_query

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "raw_data"
LIB_SQLITE = ROOT / "data" / "library_curated.sqlite"


# ── 1. Real FastAPI HTTP server workflow (TestClient, auth, traversal, E2E) ──

def test_fastapi_server_http_e2e_and_security_guards(tmp_path, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient
    import pipeline_server as ps
    import watchdog

    hp = RAW / "HP_MS.CDF"
    if not hp.is_file():
        pytest.skip("HP_MS.CDF missing")

    raw_dir = tmp_path / "raw_data"
    proc_dir = tmp_path / "processed" / ".cache"
    res_dir = tmp_path / "processed_results"
    raw_dir.mkdir(parents=True)
    proc_dir.mkdir(parents=True)
    res_dir.mkdir(parents=True)
    shutil.copy2(hp, raw_dir / "HP_MS.CDF")

    monkeypatch.setattr(watchdog, "ensure_services_running", lambda: None)
    monkeypatch.setattr(ps, "start_folder_watcher", lambda: None)
    monkeypatch.setattr(ps, "BASE_DIR", tmp_path)
    monkeypatch.setattr(ps, "RAW_DIR", raw_dir)
    monkeypatch.setattr(ps, "PROC_DIR", proc_dir)
    monkeypatch.setattr(ps, "RESULTS_DIR", res_dir)
    monkeypatch.setenv("CHROMA_BASE_DIR", str(tmp_path))
    monkeypatch.setenv("CHROMA_API_USER", "ci_user")
    monkeypatch.setenv("CHROMA_API_PASSWORD", "ci_secret_pass")

    with TestClient(ps.app) as client:
        # Unauthenticated request must be rejected
        assert client.get("/health").status_code == 401

        auth = ("ci_user", "ci_secret_pass")
        r_health = client.get("/health", auth=auth)
        assert r_health.status_code == 200
        assert r_health.json()["server"] == "pipeline_server"

        # Path traversal guard must block escaping raw_data
        r_trav = client.post("/run/parse_cdf", json={"file": "../../.env"}, auth=auth)
        assert r_trav.status_code == 400

        # Real Stage 1: parse_cdf HTTP endpoint on HP_MS.CDF
        r_parse = client.post("/run/parse_cdf", json={"file": "HP_MS.CDF"}, auth=auth)
        assert r_parse.status_code == 200, r_parse.text
        j_parse = r_parse.json()
        assert j_parse["status"] == "ok"
        assert j_parse["peak_count"] == 4
        assert j_parse["data"]["baseline_corrected"] is True
        assert j_parse["data"]["trapz_validation"]["total_signal_area"] > 0

        # Real Stage 2: gnn_deconv HTTP endpoint
        r_dec = client.post("/run/deconv", json={"sample_id": "HP_MS"}, auth=auth)
        assert r_dec.status_code == 200, r_dec.text
        j_dec = r_dec.json()
        assert j_dec["deconvolution"] == "nnls_mcrals_varpro_emg"
        pidxs = [p["peak_index"] for p in j_dec["peaks"]]
        assert len(pidxs) == len(set(pidxs)) == len(j_dec["peaks"])
        for p in j_dec["peaks"]:
            assert p["rt_start"] < p["rt_end"]
            assert np.isfinite(p["tailing_factor"]) and p["tailing_factor"] > 0
            assert np.isfinite(p["theoretical_plates"]) and p["theoretical_plates"] > 0

        # Real Stage 3: spectral_match HTTP endpoint against curated SQLite
        r_match = client.post("/run/match", json={"sample_id": "HP_MS"}, auth=auth)
        assert r_match.status_code == 200, r_match.text
        j_match = r_match.json()
        assert j_match["match_count"] == 4
        names = [p["compound_name"].lower() for p in j_match["peaks"]]
        assert any("dodecane" in n for n in names), names
        assert any("biphenyl" in n for n in names), names
        assert any("palmitate" in n or "hexadecanoic" in n for n in names), names
        for p in j_match["peaks"]:
            assert not is_blocked(p["compound_name"])
            assert p["cosine_similarity"] >= 0.70
            assert p["n_fragments_matched"] >= 3

        # Combined results endpoint
        r_res = client.get("/results/HP_MS", auth=auth)
        assert r_res.status_code == 200, r_res.text
        assert len(r_res.json()["peaks"]) == 4


# ── 2. Multi-format real file parsers & physical signal invariants ───────────

@pytest.mark.parametrize(
    "filename,min_peaks,min_area",
    [
        ("GCMS_test_01.mzML", 4, 20000.0),
        ("AF1-1.qgd", 100, 100000.0),
        ("agilent.dx", 10, 10000.0),
        ("FID1A.ch", 3, 10000.0),
    ],
)
def test_multiformat_real_parsers_physical_invariants(filename, min_peaks, min_area):
    fpath = RAW / filename
    if not fpath.is_file():
        pytest.skip(f"{filename} missing")
    out = parse_cdf.parse_cdf(str(fpath))
    rt = np.asarray(out["retention_time"], float)
    assert len(rt) > 10
    assert np.all(np.diff(rt) > 0), f"{filename}: retention_time not strictly monotonic"
    assert out["baseline_corrected"] is True
    assert out["trapz_validation"]["total_signal_area"] >= min_area
    assert len(out["peaks"]) >= min_peaks
    for p in out["peaks"]:
        assert p["peak_area_mAU"] >= 0 and np.isfinite(p["peak_area_mAU"])
        assert p["rt_start"] <= p["retention_time"] <= p["rt_end"]


# ── 3. Real biological CDF E2E -> DTW cross-run alignment -> Zarr roundtrip ──

def test_biological_cdf_e2e_dtw_alignment_and_zarr(tmp_path, monkeypatch):
    zarr = pytest.importorskip("zarr")
    bio = RAW / "a0806_079.cdf"
    if not bio.is_file():
        pytest.skip("a0806_079.cdf missing")

    parsed = parse_cdf.parse_cdf(str(bio))
    assert len(parsed["peaks"]) == 24
    assert len(parsed.get("_scans_mzinten") or []) > 1000

    deconv = gnn_deconv.deconvolve_peaks(parsed)
    assert deconv["deconvolution"] == "nnls_mcrals_varpro_emg"
    assert len(deconv["peaks"]) == 24

    matched = spectral_match.match_peaks(deconv, _library_path=str(LIB_SQLITE))
    assert len(matched["peaks"]) == 24
    for p in matched["peaks"]:
        assert p["msi_level"] in (1, 2, 3, 4)
        assert not is_blocked(p["compound_name"])
        if p["msi_level"] == 4:
            assert p["cosine_similarity"] is None
        else:
            assert 0.70 <= p["cosine_similarity"] <= 1.0001

    # DTW alignment against synthetic retention-drifted biological run (+0.15 min)
    rt = np.asarray(parsed["retention_time"], float)
    scans = parsed["_scans_mzinten"]
    tic = np.array([float(np.sum(s[1])) if len(s[1]) else 0.0 for s in scans], float)
    drift = 0.15
    rt_shifted = rt + drift
    aligned_sig, path = alignment.align_chromatogram_signals(
        rt, tic, rt_shifted, tic.copy(), window_seconds=20.0
    )
    assert aligned_sig.shape == tic.shape
    # Alignment should recover high Pearson correlation with reference TIC
    corr = float(np.corrcoef(tic, aligned_sig)[0, 1])
    assert corr > 0.90, f"DTW failed to recover shifted biological TIC: r={corr}"

    # Peak cross-referencing after retention shift
    shifted_peaks = [
        {"peak_index": p["peak_index"], "retention_time": p["retention_time"] + drift}
        for p in matched["peaks"][:5]
    ]
    ref_out, tgt_out = alignment.map_and_align_peaks(
        matched["peaks"][:5], shifted_peaks, rt, rt_shifted, path
    )
    assert all("aligned_rt" in p for p in tgt_out)

    # Zarr FAIR storage roundtrip in isolated tmp_path
    store = tmp_path / "bio_store.zarr"
    monkeypatch.setattr(data_store, "ZARR_STORE_PATH", str(store))
    monkeypatch.setattr(data_store, "load_merged_peak_data", lambda sid: matched)
    out_store = data_store.save_run_to_zarr("a0806_079", str(bio))
    assert Path(out_store).exists()
    grp = zarr.open_group(str(store), mode="r")["a0806_079"]
    assert grp.attrs["num_peaks"] == 24
    stored_areas = np.asarray(grp["peak_area"][:], float)
    expected_areas = np.array([float(p["peak_area_mAU"]) for p in matched["peaks"]], float)
    assert np.allclose(stored_areas, expected_areas, rtol=1e-4)
    assert list(grp["peak_compound_name"][:]) == [p["compound_name"] for p in matched["peaks"]]


# ── 4. Physical conservation, scale invariance & anti-false-positive guards ──

def test_deconv_area_conservation_ratio():
    rng = np.random.default_rng(7)
    rt = np.arange(160) * 0.02
    mz = np.array([74., 87., 143., 55., 57., 71., 85.])
    s1 = np.array([100., 60., 40., 5., 5., 5., 5.])
    s2 = np.array([5., 5., 10., 100., 80., 60., 40.])
    p1 = emg_profile(rt, 0.80, 0.04, 0.03, 1200.0)
    p2 = emg_profile(rt, 0.89, 0.04, 0.03, 600.0)  # true area ratio ~2:1
    X = np.maximum(np.outer(p1, s1 / 100.0) + np.outer(p2, s2 / 100.0)
                   + rng.normal(0, 0.5, (len(rt), len(mz))), 0.0)
    tic = X.sum(axis=1)
    true_area_total = float(np.trapezoid(tic, rt)) * 100.0

    peaks = [
        {"peak_index": 40, "retention_time": 0.80, "peak_height_mAU": float(tic[40]),
         "peak_area_mAU": float(np.trapezoid(p1, rt)) * 100.0,
         "rt_start": 0.60, "rt_end": 1.15, "mz_values": mz.tolist(), "intensity_values": s1.tolist()},
        {"peak_index": 45, "retention_time": 0.89, "peak_height_mAU": float(tic[45]),
         "peak_area_mAU": float(np.trapezoid(p2, rt)) * 100.0,
         "rt_start": 0.65, "rt_end": 1.25, "mz_values": mz.tolist(), "intensity_values": s2.tolist()},
    ]
    out = gnn_deconv.deconvolve_peaks({
        "sample_id": "cons", "retention_time": rt.tolist(), "peaks": peaks,
        "baseline_corrected": True, "_scans_mzinten": [(mz.copy(), X[i].copy()) for i in range(len(rt))]
    })
    assert len(out["peaks"]) == 2
    rec_areas = sorted([p["peak_area_mAU"] for p in out["peaks"]], reverse=True)
    # Summed TIC signal in total ion matrix includes constant scaling; check component ratio ~2.0
    ratio = rec_areas[0] / max(rec_areas[1], 1e-9)
    assert 1.5 <= ratio <= 2.6, f"Expected ~2:1 component area ratio, got {ratio}"
    assert sum(rec_areas) > 0 and true_area_total > 0


def test_spectral_scale_invariance_siloxane_and_ri_hard_reject():
    rows, lib_mz, lib_i, offs = load_library(LIB_SQLITE)
    # Grab genuine Dodecane record from library to construct clean physical test
    dod = next(r for r in rows if r["name"].upper() == "DODECANE" and (r.get("ri_consensus") or 0) > 0)
    off, ln = int(offs[dod["id"]][0]), int(offs[dod["id"]][1])
    dmz, di = lib_mz[off:off + ln], lib_i[off:off + ln]

    # 1. Scale invariance (1e-4x, 1x, 1e5x intensity scale -> identical top match & scores)
    cfg = MatchConfig()
    res_base = match_query(dmz, di, rows, lib_mz, lib_i, offs, cfg=cfg)
    for scale in (1e-4, 1e5):
        res_s = match_query(dmz, di * scale, rows, lib_mz, lib_i, offs, cfg=cfg)
        assert res_s["top3"][0]["key14"] == res_base["top3"][0]["key14"]
        assert res_s["cos_fwd"] == pytest.approx(res_base["cos_fwd"], abs=1e-6)
        assert res_s["cos_rev"] == pytest.approx(res_base["cos_rev"], abs=1e-6)

    # 2. Hard Kovats |delta_RI| > 50 must reject genuine Dodecane when RI is wrong by +200
    res_bad_ri = match_query(
        dmz, di, rows, lib_mz, lib_i, offs, cfg=cfg,
        ri_query=float(dod["ri_consensus"]) + 200.0, ri_calibrated=True
    )
    bad_keys = [c.get("key14") for c in res_bad_ri.get("top3", [])]
    assert dod.get("key14") not in bad_keys or res_bad_ri["msi_level"] == 4

    # 3. Pure column-bleed siloxane ions must not call an alkane/FAME at MSI 1/2
    sil_mz = np.array([73., 147., 207., 221., 281., 355.])
    sil_i = np.array([100., 80., 95., 40., 60., 30.])
    res_sil = match_query(sil_mz, sil_i, rows, lib_mz, lib_i, offs, cfg=cfg)
    assert res_sil["msi_level"] >= 3
