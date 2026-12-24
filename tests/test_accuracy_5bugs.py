"""Regression tests for 2026-12-13_BRIEF_fix_accuracy_5_bugs (Bugs 1-5).

All local: synthetic .qgd bytes in tmp_path, real downloaded files read-only,
tmp dirs for pipeline/enrich. Never touches live Chroma dirs or ports.
"""
import os
import struct
from pathlib import Path

import numpy as np
import pytest

import parse_cdf
from chroma_phase3.library_ingest import is_blocked

_EXT_GC_DIR = Path(os.environ.get("CHROMA_EXT_GC_DIR", str(Path(__file__).resolve().parents[1] / "raw_data" / "downloaded_gc")))
DL = _EXT_GC_DIR
N163 = DL / "N163.qgd"


def _qgd_scan(scan_type, peaks):
    """Build one 32B-header scan + body. peaks: list[(mz_da, inten)] true values."""
    hdr = bytearray(32)
    struct.pack_into("<H", hdr, 20, scan_type)
    struct.pack_into("<H", hdr, 22, len(peaks))
    body = bytearray()
    for mz, inten in peaks:
        mz_raw = int(round(mz * 20.0))
        if scan_type == 2:
            body += struct.pack("<HH", mz_raw, int(inten))
        elif scan_type == 3:
            body += struct.pack("<H", mz_raw) + int(inten).to_bytes(3, "little")
        elif scan_type == 1:
            body += struct.pack("<HI", mz_raw, int(inten))
        elif scan_type == 0:
            body += struct.pack("<HI", int(round(mz * 100.0)), int(inten))
    return bytes(hdr) + bytes(body)


# ── Bug 1: scan_type decoding ─────────────────────────────────────────────────

@pytest.mark.parametrize("scan_type,exp_inten", [(2, 500), (3, 70000), (1, 90000)])
def test_qgd_scan_types(scan_type, exp_inten):
    peaks = [(73.0, exp_inten), (147.0, exp_inten // 2), (55.5, 123)]
    mz, inten = parse_cdf._decode_qgd_scan(_qgd_scan(scan_type, peaks))
    assert list(mz) == pytest.approx([73.0, 147.0, 55.5])
    assert list(inten) == pytest.approx([exp_inten, exp_inten // 2, 123])


def test_qgd_scan_type0_legacy():
    peaks = [(73.0, 500), (280.0, 42)]
    mz, inten = parse_cdf._decode_qgd_scan(_qgd_scan(0, peaks))
    assert list(mz) == pytest.approx([73.0, 280.0])
    assert list(inten) == pytest.approx([500, 42])


def test_qgd_real_files_valid_mz():
    for f in (N163, DL / "Blank1.qgd"):
        if not f.exists():
            pytest.skip(f"missing {f}")
        _, _, _, spectra = parse_cdf.load_qgd(str(f))
        all_mz = np.concatenate([s[0] for s in spectra if len(s[0])]) if spectra else np.array([])
        assert len(all_mz) > 1000
        assert all_mz.min() >= 10.0, f"{f.name} min mz {all_mz.min()}"
        assert np.median(all_mz) > 35.0


# ── Bug 2: mega-region chaining + reload scans ────────────────────────────────

def test_group_regions_bounds_mega_chain():
    import gnn_deconv
    peaks = []
    for i in range(20):
        peaks.append({"peak_index": i, "retention_time": float(i),
                      "rt_start": float(i), "rt_end": float(i) + 1.05,
                      "mz_values": [73.0], "intensity_values": [100.0]})
    regions = gnn_deconv._group_regions(peaks)
    total = sum(len(r) for r in regions)
    assert total == 20
    assert max(len(r) for r in regions) <= gnn_deconv.MAX_REGION_PEAKS


def test_reload_scans_mzml():
    import gnn_deconv
    f = DL / "Dg41.mzML"
    if not f.exists():
        pytest.skip("Dg41.mzML missing")
    scans = gnn_deconv._reload_scans({"meta": {"source_file": str(f)}})
    assert scans is not None and len(scans) > 1000


def test_reload_scans_qgd():
    import gnn_deconv
    if not N163.exists():
        pytest.skip("N163.qgd missing")
    scans = gnn_deconv._reload_scans({"meta": {"source_file": str(N163)}})
    assert scans is not None and len(scans) > 100


# ── Bug 3: peak-level ambiguous/cosines ───────────────────────────────────────

def test_match_peaks_writes_peak_fields():
    import spectral_match
    peaks_data = {
        "sample_id": "hp", "deconvolution": "nnls_mcrals_varpro_emg",
        "peaks": [
            {"peak_index": 175, "retention_time": 6.43, "peak_area_mAU": 100.0,
             "peak_height_mAU": 10.0, "mz_values": [0.0], "intensity_values": [0.0]},
            {"peak_index": 31, "retention_time": 5.28, "peak_area_mAU": 100.0,
             "peak_height_mAU": 10.0,
             "mz_values": [57.0, 71.0, 85.0, 99.0, 113.0, 142.0],
             "intensity_values": [100.0, 60.0, 80.0, 50.0, 30.0, 20.0]},
        ],
    }
    out = spectral_match.match_peaks(peaks_data)
    for p in out["peaks"]:
        assert "ambiguous" in p
        assert "cos_fwd" in p and "cos_rev" in p
    fid_peak = out["peaks"][0]
    assert fid_peak["ambiguous"] is False
    assert fid_peak["cos_fwd"] is None and fid_peak["cos_rev"] is None


# ── Bug 4: enrich skips FID peaks ─────────────────────────────────────────────

def test_enrich_skips_fid_peaks_no_calls(monkeypatch):
    import pipeline_server as ps

    captured = []

    class FakeResp:
        status_code = 500
        text = "fake failure"

    def fake_post(url, **k):
        captured.append((url, k.get("json") or {}))
        return FakeResp()

    monkeypatch.setattr(ps.requests, "post", fake_post)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    peaks = [
        {"peak_index": 0, "compound_name": "Unidentified", "abstain_reason": "fid_no_spectrum",
         "mz_values": [0.0], "intensity_values": [10.0], "peak_area_mAU": 100.0},
        {"peak_index": 1, "compound_name": "Unidentified", "abstain_reason": "below_threshold",
         "mz_values": [73.0, 147.0], "intensity_values": [100.0, 50.0], "peak_area_mAU": 50.0},
    ]
    req = ps.EnrichRequest(sample_id="t", peaks=peaks, context="")
    resp = ps.run_enrich(req, username="test")
    # Sidecar payload must exclude FID peak 0, include real-spectrum peak 1
    sidecar_payloads = [j for u, j in captured if "enrich_cached" in str(u)]
    assert sidecar_payloads, "sidecar enrich_cached not called"
    sent_idx = [p.get("peak_index") for p in sidecar_payloads[0].get("peaks", [])]
    assert 0 not in sent_idx, f"FID peak leaked into enrich payload: {sent_idx}"
    assert 1 in sent_idx
    # FID peak stays Unidentified (never overwritten)
    assert peaks[0]["compound_name"] == "Unidentified"


# ── Bug 5: blocklist purge ────────────────────────────────────────────────────

JUNK14 = [
    'z artifact', '44178 mz116 with formonetin contamination ions',
    '94705 mz 171 with formonetin contamination ions', '133164 some TBS compound',
    '133166 some TBS derivative', '133297 some TBS compound', '16819 glycerolphosphate',
    '84922 sim to UMP', '41682 acc mass = ketodeoxyhexonate', '97455 maybe EPA',
    '610256', '704730', '62246 dimethyluric acid',
    # 14th slot in brief list pairs; 'z artifact' dup counted in sqlite x2
    'z artifact',
]
REAL_OK = ['1,2-dichlorobenzene', '4-methylphenol', '2,3-dihydroxybenzoate', 'Glycine', 'Ornithine_3TMS']


@pytest.mark.parametrize("name", JUNK14)
def test_blocklist_junk14(name):
    assert is_blocked(name), name


@pytest.mark.parametrize("name", REAL_OK)
def test_blocklist_real_names_pass(name):
    assert not is_blocked(name), name
