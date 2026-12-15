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

import numpy as np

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


def subtract_blank_peaks(peaks, blank_peaks, rt_tol=0.15, min_cos=0.90, max_ratio=3.0):
    """Opt-in blank artifact subtraction.

    Sample peak matching a blank peak within rt_tol AND cosine >= min_cos
    AND sample_area <= max_ratio * blank_area -> blank_subtracted=True,
    msi_level=4, abstain_reason="blank_artifact" (excluded from matches).
    Returns new list; inputs unchanged.
    """
    if not blank_peaks:
        return list(peaks)

    def _cos(p1, p2):
        mz1 = np.array(p1.get("mz_values", []) or [], float)
        i1 = np.array(p1.get("intensity_values", []) or [], float)
        mz2 = np.array(p2.get("mz_values", []) or [], float)
        i2 = np.array(p2.get("intensity_values", []) or [], float)
        if len(mz1) == 0 or len(mz2) == 0:
            return 0.0

        def norm(mz_arr, inten_arr):
            if len(inten_arr) == 0 or inten_arr.max() <= 0:
                return mz_arr, inten_arr
            scaled = inten_arr / inten_arr.max()
            keep = scaled >= 0.01
            return mz_arr[keep], scaled[keep]

        mz1, i1 = norm(mz1, i1)
        mz2, i2 = norm(mz2, i2)
        if len(mz1) == 0 or len(mz2) == 0:
            return 0.0
        d1 = {int(round(float(m))): float(v) for m, v in zip(mz1, i1)}
        d2 = {int(round(float(m))): float(v) for m, v in zip(mz2, i2)}
        inter = set(d1) & set(d2)
        if not inter:
            return 0.0
        dot = sum(d1[k] * d2[k] for k in inter)
        n1 = float(np.sqrt(sum(v * v for v in d1.values())))
        n2 = float(np.sqrt(sum(v * v for v in d2.values())))
        return float(dot / (n1 * n2)) if n1 > 0 and n2 > 0 else 0.0

    out = []
    for p in peaks:
        p = dict(p)
        for b in blank_peaks:
            if abs(float(p.get("retention_time", 0.0)) - float(b.get("retention_time", 0.0))) > rt_tol:
                continue
            if _cos(p, b) < min_cos:
                continue
            a_s = float(p.get("peak_area_mAU") or 0.0)
            a_b = float(b.get("peak_area_mAU") or 0.0)
            if a_b > 0 and a_s <= max_ratio * a_b:
                p.update({
                    "blank_subtracted": True,
                    "compound_name": "Unidentified",
                    "compound_class": "unknown",
                    "msi_level": 4,
                    "abstain_reason": "blank_artifact",
                    "cosine_similarity": None,
                    "cos_fwd": None,
                    "cos_rev": None,
                    "ambiguous": False,
                    "n_fragments_matched": 0,
                })
                break
        out.append(p)
    return out


def match_peaks(peaks_data: dict, library=None, *, _library_path: str | None = None, blank_peaks=None) -> dict:
    """Match all peaks against curated library (Stein-Scott fwd/rev composite)."""
    sample_id = peaks_data.get("sample_id", "unknown")
    peaks = peaks_data.get("peaks", [])
    if blank_peaks:
        peaks = subtract_blank_peaks(peaks, blank_peaks)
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
        if peak.get("blank_subtracted"):
            reason = peak.get("abstain_reason") or "blank_artifact"
            unmatched.append(i)
            abstentions.append({
                "peak_index": peak.get("peak_index"),
                "retention_time": peak.get("retention_time"),
                "compound_name": "Unidentified",
                "msi_level": 4,
                "abstain_reason": reason,
                "cosine_similarity": None,
                "cos_fwd": None,
                "cos_rev": None,
                "top3": [],
            })
            peak["compound_name"] = "Unidentified"
            peak["compound_class"] = "unknown"
            peak["cosine_similarity"] = None
            peak["cos_fwd"] = None
            peak["cos_rev"] = None
            peak["ambiguous"] = False
            peak["n_fragments_matched"] = 0
            peak["msi_level"] = 4
            peak["abstain_reason"] = reason
            continue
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
            peak["cos_fwd"] = rec["cos_fwd"]
            peak["cos_rev"] = rec["cos_rev"]
            peak["ambiguous"] = rec["ambiguous"]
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
            peak["cos_fwd"] = None if res.get("cos_fwd") is None else round(float(res["cos_fwd"]), 4)
            peak["cos_rev"] = None if res.get("cos_rev") is None else round(float(res["cos_rev"]), 4)
            peak["ambiguous"] = False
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


def run_spectral_match(input_path: str, library_path: str = None, blank_path: str = None) -> dict:
    import json
    data = json.loads(Path(input_path).read_text())
    blank_peaks = None
    if blank_path:
        blank_data = json.loads(Path(blank_path).read_text())
        blank_peaks = blank_data.get("peaks", [])
    lib_override = str(library_path) if library_path and Path(library_path).suffix.lower() == ".sqlite" else None
    return match_peaks(data, _library_path=lib_override, blank_peaks=blank_peaks)


def _parse_cli_args(argv):
    lib, blank, rest = None, None, []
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
        if a == "--blank" and i + 1 < len(argv):
            blank = argv[i + 1]
            i += 2
            continue
        if a.startswith("--blank="):
            blank = a.split("=", 1)[1]
            i += 1
            continue
        rest.append(a)
        i += 1
    if lib is None and rest:
        lib = rest[0]
    return lib, blank


def _parse_library_arg(argv):
    lib, _ = _parse_cli_args(argv)
    return lib


def main():
    import json
    if len(sys.argv) < 2:
        print("usage: spectral_match.py <peaks.json> [--library <library.sqlite>] [--blank <blank.json>]")
        sys.exit(1)
    lib_path, blank_path = _parse_cli_args(sys.argv[2:])
    result = run_spectral_match(sys.argv[1], lib_path, blank_path=blank_path)
    base_dir = Path(os.environ.get("CHROMA_BASE_DIR", Path(__file__).resolve().parent.parent))
    out = base_dir / "processed" / ".cache" / f"{result['sample_id']}_matched.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(f"[spectral_match v2] {result['sample_id']}: {result['match_count']}/{result['total_peaks']} matched -> {out}")


if __name__ == "__main__":
    main()
