import os
import numpy as np
import pytest
from pathlib import Path

from chroma_phase3.parse_cdf_v2 import detect_peaks, read_cdf
from chroma_phase3.library_ingest import is_blocked
from chroma_phase3.ri_calibration import KovatsCalibrator

BASE = Path(__file__).resolve().parents[1]
SEARCH_DIRS = [
    BASE / "raw_data",
    BASE / "raw_data" / "downloaded_gc",
    Path(os.environ.get("CHROMA_EXT_GC_DIR", str(BASE / "raw_data" / "downloaded_gc"))),
]


def _find_gc(name: str) -> Path | None:
    for d in SEARCH_DIRS:
        p = d / name
        if p.exists():
            return p
    return None


ALKANE = _find_gc("Alkane_2.cdf")
DICT = _find_gc("Alkane-Dictionary.txt")
EMILY = _find_gc("EMILY_FAMESTANDARD01.CDF")
CONT13 = _find_gc("Cont13_1.cdf")


def _scans_from_tic(tic):
    out = []
    for v in tic:
        v = 0.0 if not np.isfinite(v) else float(v)
        out.append((np.array([57.0, 71.0, 85.0]), np.array([v, 0.6 * v, 0.4 * v])))
    return out


def _detect(path):
    data = read_cdf(path)
    return detect_peaks(data["rt_min"], data["tic"], data["scans"])


def test_high_bleed_ramp_all_detected():
    n = 4000
    rt = np.arange(n) * 0.001
    tic = 600_000.0 + rt * 20_000.0
    centers = [0.5, 1.2, 2.0, 2.8, 3.5]
    for i, c in enumerate(centers):
        tic = tic + (300_000.0 + i * 100_000.0) * np.exp(-0.5 * ((rt - c) / 0.008) ** 2)
    peaks = detect_peaks(rt, tic, _scans_from_tic(tic))
    rts = sorted(p.rt_min for p in peaks)
    for c in centers:
        assert any(abs(r - c) < 0.05 for r in rts), f"missing peak near {c}: {rts}"


def test_edge_inputs_clean():
    rt = np.arange(300) * 0.01
    tic = np.exp(-0.5 * ((rt - 1.5) / 0.03) ** 2) * 1000 + 10.0
    tic[::37] = np.nan
    peaks = detect_peaks(rt, tic, _scans_from_tic(tic))
    assert isinstance(peaks, list)
    peaks = detect_peaks(rt, np.full(300, 500.0), _scans_from_tic(np.full(300, 500.0)))
    assert isinstance(peaks, list)
    assert detect_peaks(np.array([0.0, 1.0]), np.array([1.0, 2.0]), []) == []
    assert detect_peaks(np.array([]), np.array([]), []) == []


@pytest.mark.skipif(ALKANE is None or DICT is None, reason="alkane files missing")
def test_real_alkane_ladder():
    peaks = _detect(ALKANE)
    assert len(peaks) >= 25
    expect = {}
    for line in DICT.read_text().splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit():
            try:
                expect[int(parts[0])] = float(parts[1])
            except ValueError:
                pass
    assert len(expect) >= 25
    carbons, rts = [], []
    for c in sorted(expect):
        best = min((p.rt_min for p in peaks), key=lambda r: abs(r - expect[c]))
        assert abs(best - expect[c]) < 0.05, f"C{c}: {best} vs dict {expect[c]}"
        carbons.append(c)
        rts.append(best)
    cal = KovatsCalibrator(carbons, rts)
    vals = [cal.ri(r) for r in rts]
    assert all(b > a for a, b in zip(vals, vals[1:]))


@pytest.mark.skipif(EMILY is None, reason="EMILY missing")
def test_real_emily_fame():
    peaks = _detect(EMILY)
    assert len(peaks) >= 20


@pytest.mark.skipif(CONT13 is None, reason="Cont13 missing")
def test_real_cont13():
    peaks = _detect(CONT13)
    assert len(peaks) >= 45


def test_blocklist_hygiene_v3():
    assert is_blocked("FAME marker very close to sorbitol")
    assert is_blocked("z double bin 32+1986")
    assert not is_blocked("z C24 FAME internal standard")
    assert not is_blocked("Glycine")
