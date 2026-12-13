"""Phase 3 drop-in replacement for Chroma `scripts/spectral_match.py`.

Preserves Chroma contract:
  match_peaks(peaks_data: dict, library=None) -> dict
  run_spectral_match(input_path: str, library_path: str = None) -> dict
  CLI: spectral_match.py <peaks.json> [--library <sqlite>] [library.sqlite]
  Writes `$CHROMA_BASE_DIR/processed/.cache/{sample_id}_matched.json`.
"""
from __future__ import annotations
import os
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if str(_HERE) not in sys.path:
    sys.path.insert(0, str(_HERE))
if str(_HERE.parent) not in sys.path:
    sys.path.insert(0, str(_HERE.parent))

from chroma_phase3.library_ingest import load_library  # noqa: E402
from chroma_phase3.spectral_match_v2 import MatchConfig, match_query  # noqa: E402

SIMILARITY_THRESHOLD = 0.70

_LIB_CACHE = {}


def _default_library():
    if os.environ.get("CHROMA_PHASE3_LIBRARY"):
        return os.environ["CHROMA_PHASE3_LIBRARY"]
    for cand in (_HERE / "data" / "library_curated.sqlite",
                 _HERE.parent / "data" / "library_curated.sqlite"):
        if cand.is_file():
            return str(cand)
    return str(_HERE.parent / "data" / "library_curated.sqlite")


def _load(sqlite_path=None):
    p = sqlite_path or _default_library()
    if p not in _LIB_CACHE:
        _LIB_CACHE[p] = load_library(Path(p))
    return _LIB_CACHE[p]


def _cfg():
    a = float(os.environ.get("CHROMA_PHASE3_A", "2.0"))
    return MatchConfig(a=a, b=0.5, siloxane_scale=0.20,
                       fames_mp_boost=False, fame_series_mode=False)


def match_peaks(peaks_data: dict, library=None, *, _library_path: str | None = None) -> dict:
    """Match all peaks against curated library (Stein-Scott fwd/rev composite)."""
    sample_id = peaks_data.get("sample_id", "unknown")
    peaks = peaks_data.get("peaks", [])
    rows, mz, inten, offsets = _load(_library_path)
    cfg = _cfg()
    ri_calibrated = os.environ.get("CHROMA_PHASE3_RI_CALIBRATED", "0") == "1"

    calibrator = None
    ladder = os.environ.get("CHROMA_PHASE3_ALKANE_LADDER")
    if ri_calibrated and ladder:
        from chroma_phase3.ri_calibration import KovatsCalibrator
        pairs = [kv.split("@") for kv in ladder.split(",")]
        calibrator = KovatsCalibrator([float(c) for c, _ in pairs], [float(t) for _, t in pairs])

    matches, abstentions, unmatched = [], [], []
    for i, peak in enumerate(peaks):
        qmz = peak.get("mz_values") or []
        qi = peak.get("intensity_values") or []
        ri_q = None
        if calibrator is not None:
            try:
                ri_q = calibrator.ri(float(peak.get("retention_time", 0.0)))
            except Exception:
                ri_q = None
        res = match_query(qmz, qi, rows, mz, inten, offsets, cfg,
                          ri_query=ri_q, ri_calibrated=bool(ri_calibrated and ri_q is not None))
        msi = int(res.get("msi_level", 4))
        if msi <= 3 and res.get("compound_name") != "Unidentified":
            top = (res.get("top3") or [{}])[0]
            rec = {
                "peak_index": peak.get("peak_index"),
                "retention_time": peak.get("retention_time"),
                "peak_area_mAU": peak.get("peak_area_mAU"),
                "compound_name": res["compound_name"],
                "compound_class": res.get("compound_class", "unknown"),
                "cosine_similarity": round(float(res.get("final_score") or 0.0), 4),
                "cos_fwd": None if res.get("cos_fwd") is None else round(float(res["cos_fwd"]), 4),
                "cos_rev": None if res.get("cos_rev") is None else round(float(res["cos_rev"]), 4),
                "spec_score": None if res.get("spec_score") is None else round(float(res["spec_score"]), 4),
                "final_score": None if res.get("final_score") is None else round(float(res["final_score"]), 4),
                "msi_level": msi,
                "ambiguous": bool(res.get("ambiguous", False)),
                "inchikey": res.get("inchikey", ""),
                "n_fragments_matched": int(top.get("n_non_siloxane_matched", 0)),
                "top3": res.get("top3", []),
            }
            matches.append(rec)
            peak["compound_name"] = rec["compound_name"]
            peak["compound_class"] = rec["compound_class"]
            peak["cosine_similarity"] = rec["cosine_similarity"]
            peak["msi_level"] = msi
            peak["n_fragments_matched"] = rec["n_fragments_matched"]
        else:
            unmatched.append(i)
            abstentions.append({
                "peak_index": peak.get("peak_index"),
                "retention_time": peak.get("retention_time"),
                "compound_name": "Unidentified",
                "msi_level": 4,
                "abstain_reason": res.get("abstain_reason") or "below_threshold",
                "cosine_similarity": None,
                "cos_fwd": res.get("cos_fwd"),
                "cos_rev": res.get("cos_rev"),
                "top3": res.get("top3", []),
            })
            peak["compound_name"] = "Unidentified"
            peak["compound_class"] = "unknown"
            peak["cosine_similarity"] = None
            peak["n_fragments_matched"] = 0
            peak["msi_level"] = 4
            peak["abstain_reason"] = res.get("abstain_reason")

    return {
        "sample_id": sample_id,
        "deconvolution": peaks_data.get("deconvolution", "incomplete"),
        "n_regions": peaks_data.get("n_regions"),
        "n_coeluting_regions": peaks_data.get("n_coeluting_regions"),
        "peaks": peaks,
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "matches": matches,
        "abstentions": abstentions,
        "unmatched_peaks": unmatched,
        "match_count": len(matches),
        "total_peaks": len(peaks),
        "library_records": len(rows),
        "matcher": "stein_scott_fwd_rev_spec4.2",
    }


def run_spectral_match(input_path: str, library_path: str = None) -> dict:
    import json
    data = json.loads(Path(input_path).read_text())
    lib_override = str(library_path) if library_path and Path(library_path).suffix.lower() == ".sqlite" else None
    return match_peaks(data, _library_path=lib_override)


def _parse_library_arg(argv):
    lib, rest = None, []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--library" and i + 1 < len(argv):
            lib = argv[i + 1]
            i += 2
            continue
        if a.startswith("--library="):
            lib = a.split("=", 1)[1]
            i += 1
            continue
        rest.append(a)
        i += 1
    if lib is None and rest:
        lib = rest[0]
    return lib


def main():
    import json
    if len(sys.argv) < 2:
        print("usage: spectral_match.py <peaks.json> [--library <library.sqlite>]")
        sys.exit(1)
    result = run_spectral_match(sys.argv[1], _parse_library_arg(sys.argv[2:]))
    base_dir = Path(os.environ.get("CHROMA_BASE_DIR", Path(__file__).resolve().parent.parent))
    out = base_dir / "processed" / ".cache" / f"{result['sample_id']}_matched.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(f"[spectral_match v2] {result['sample_id']}: {result['match_count']}/{result['total_peaks']} matched -> {out}")


if __name__ == "__main__":
    main()
