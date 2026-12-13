import numpy as np
from chroma_phase3.deconv_v2 import deconv_region
from chroma_phase3.parse_cdf_v2 import detect_peaks
from chroma_phase3.spectral_match_v2 import MatchConfig, match_query

def _lib_row(i, name, key):
    return {"id": i, "name": name, "inchikey": key + "-UHFFFAOYSA-N", "key14": key,
            "formula": "", "ri_consensus": None, "ri_scale": "none", "source_file": "test",
            "exactmass": None}

def test_single_peak_deconv_and_match():
    rng = np.random.default_rng(1)
    rt = np.arange(60) * 0.02
    mz = np.array([74., 87., 143., 55., 57.])
    s1 = np.array([100., 60., 40., 20., 10.])
    prof = np.exp(-0.5 * ((rt - 0.6) / 0.04) ** 2) * 1000
    X = np.maximum(np.outer(prof, s1 / 100) + rng.normal(0, 1, (60, 5)), 0)
    comps = deconv_region(rt, X, mz, max_components=2)
    assert len(comps) >= 1
    rows = [_lib_row(0, "methyl testanoate", "AAAAAAAAAAAAAA")]
    offsets = np.array([[0, 5]])
    res = match_query(comps[0].mz_values, comps[0].intensity_values, rows, mz.copy(), s1.copy(), offsets, MatchConfig())
    assert res["top3"] and res["top3"][0]["key14"] == "AAAAAAAAAAAAAA"

def test_detect_rejects_noise_only():
    rt = np.arange(200) * 0.02
    rng = np.random.default_rng(2)
    tic = rng.normal(100, 2, 200)
    scans = [(np.array([74.]), np.array([100.])) for _ in rt]
    peaks = detect_peaks(rt, tic, scans, prominence_frac=0.5)
    assert peaks == []
