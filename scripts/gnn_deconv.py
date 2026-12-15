"""Phase 3 drop-in replacement for Chroma `scripts/gnn_deconv.py`.

Preserves Chroma contract:
  deconvolve_peaks(peaks_data: dict) -> dict with keys
      sample_id, deconvolution, n_regions, n_coeluting_regions,
      peaks (deconvolved component peak dicts), region_diagnostics, model_config
  Populates SST metrics (`resolution`, `tailing_factor`, `theoretical_plates`,
  `signal_to_noise`) via `sst_metrics` when available.
  CLI writes `$CHROMA_BASE_DIR/processed/.cache/{sample_id}_deconvolved.json`.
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

from chroma_phase3.deconv_v2 import deconv_region, scans_to_matrix  # noqa: E402
from chroma_phase3.parse_cdf_v2 import read_cdf  # noqa: E402

try:
    import sst_metrics  # noqa: E402
except Exception:
    sst_metrics = None


def _reload_scans(peaks_data):
    """Reload raw scans read-only from meta.source_file in subprocess CLI mode.

    Supports .cdf (v2 reader) plus .mzml/.qgd/.gcd/.xms/.sms via Chroma
    parse_cdf loaders, so non-NetCDF inputs keep real XIC matrices instead of
    falling back to apex-only pseudo-matrices.
    """
    src = (peaks_data.get("meta") or {}).get("source_file")
    if not src:
        sample_id = peaks_data.get("sample_id", "")
        base_dir = Path(os.environ.get("CHROMA_BASE_DIR", Path(__file__).resolve().parent.parent))
        for cand in sorted((base_dir / "raw_data").glob(f"{sample_id}.*")):
            if cand.suffix.lower() in (".cdf", ".mzml", ".qgd", ".gcd", ".xms", ".sms"):
                src = str(cand)
                break
    if not src or not Path(src).is_file():
        return None
    suf = Path(src).suffix.lower()
    try:
        if suf == ".cdf":
            data = read_cdf(src)
            return (data.get("scans") or None)
        import parse_cdf as _pc
        if suf == ".mzml":
            _, _, _, scans = _pc.load_mzml(src)
        elif suf in (".qgd", ".gcd"):
            _, _, _, scans = _pc.load_qgd(src)
        elif suf in (".xms", ".sms"):
            _, _, _, scans = _pc.load_xms(src)
        else:
            return None
        return list(scans) if scans else None
    except Exception:
        return None


MAX_REGION_PEAKS = 6
MAX_REGION_SPAN = 0.6  # minutes


def _global_index(local_idx, mask, rt_array, rt_min):
    """Map region-local apex_scan to a global index into the full rt axis."""
    if mask is not None and len(mask):
        return int(mask[int(local_idx)])
    if len(rt_array):
        return int(np.abs(rt_array - float(rt_min)).argmin())
    return int(local_idx)


def _bounds(p):
    """Return (rt_start, rt_end) supporting legacy and alias boundary keys."""
    s = p.get("rt_start", p.get("peak_start_time", p.get("retention_time", 0.0)))
    e = p.get("rt_end", p.get("peak_end_time", p.get("retention_time", 0.0)))
    return float(s), float(e)


def _split_region(idxs, peaks):
    """Split an over-large chained region at its cleanest local valley.

    Valley score between adjacent peaks a|b = gap a.end->b.start (larger =
    cleaner); ties broken by larger apex separation. Recurses until every
    piece satisfies MAX_REGION_PEAKS and MAX_REGION_SPAN (or is a singleton).
    """
    if len(idxs) <= 1:
        return [idxs]
    starts = [_bounds(peaks[i])[0] for i in idxs]
    ends = [_bounds(peaks[i])[1] for i in idxs]
    span = max(ends) - min(starts)
    if len(idxs) <= MAX_REGION_PEAKS and span <= MAX_REGION_SPAN:
        return [idxs]
    best_k, best_key = None, None
    for k in range(1, len(idxs)):
        gap = starts[k] - ends[k - 1]
        apex_sep = abs(peaks[idxs[k]].get("retention_time", starts[k]) - peaks[idxs[k - 1]].get("retention_time", ends[k - 1]))
        key = (gap, apex_sep)
        if best_key is None or key > best_key:
            best_key, best_k = key, k
    return _split_region(idxs[:best_k], peaks) + _split_region(idxs[best_k:], peaks)


def _group_regions(peaks):
    order = sorted(range(len(peaks)), key=lambda i: _bounds(peaks[i])[0])
    raw_regions, cur, cur_end = [], [], -1e18
    for i in order:
        start, end = _bounds(peaks[i])
        if cur and start < cur_end:
            cur.append(i)
            cur_end = max(cur_end, end)
        else:
            if cur:
                raw_regions.append(cur)
            cur = [i]
            cur_end = end
    if cur:
        raw_regions.append(cur)
    regions = []
    for r in raw_regions:
        regions.extend(_split_region(r, peaks))
    return regions



def _is_1d_peak(p):
    mz = p.get("mz_values") or []
    return (not mz) or (len(mz) == 1 and float(mz[0]) == 0.0)


def _deconv_1d_region(rt_array, scans, peaks_data, region_indices, peaks, lo, hi):
    """Deterministic multi-EMG fit on TIC reconstructed from scans (or peaks_data tic keys).

    1D/FID overlapping peaks carry no m/z spectra, so MS deconvolution is
    impossible; fit sum-of-EMG profiles to the TIC instead. Returns [] when
    no TIC signal is available (caller then emits skipped_1d_no_ms).
    Component.area follows gnn_deconv convention (emitted area = area*100).
    """
    from types import SimpleNamespace
    from scipy.optimize import least_squares
    from chroma_phase3.deconv_v2 import emg_profile

    rt_array = np.asarray(rt_array, float)
    tic = None
    if scans is not None and len(scans) == len(rt_array):
        cand = np.array([float(np.sum(s[1])) if len(s[1]) else 0.0 for s in scans], float)
        if cand.max() > 0:
            tic = cand
    if tic is None:
        for key in ("tic", "intensities", "intensity", "signal"):
            v = peaks_data.get(key)
            if v is not None and len(v) == len(rt_array):
                tic = np.asarray(v, float)
                break
    if tic is None or len(rt_array) < 6:
        return []
    mask = np.where((rt_array >= lo) & (rt_array <= hi))[0]
    if len(mask) < 6:
        return []
    x = rt_array[mask]
    y = tic[mask]
    dt = float(np.median(np.diff(x))) if len(x) > 1 else 0.01
    k = len(region_indices)
    x0, lo_b, hi_b = [], [], []
    for i in region_indices:
        mu0 = float(peaks[i].get("retention_time", x[len(x) // 2]))
        amp0 = float(peaks[i].get("peak_height_mAU", y.max() or 1.0))
        x0 += [mu0, max(dt * 2, 1e-4), max(dt * 3, 1e-4), max(amp0, 1e-6)]
        lo_b += [float(x.min()), max(dt * 0.25, 1e-6), 1e-5, 0.0]
        hi_b += [float(x.max()), max(float(np.ptp(x)), dt), max(float(np.ptp(x)) * 5, dt), max(amp0 * 10, 1.0)]

    def model(th):
        out = np.zeros_like(x)
        for c in range(k):
            out = out + emg_profile(x, th[4 * c], th[4 * c + 1], th[4 * c + 2], th[4 * c + 3])
        return out

    try:
        sol = least_squares(lambda th: model(th) - y, x0, bounds=(lo_b, hi_b), max_nfev=2000)
    except Exception:
        return []
    rel = float(np.linalg.norm(model(sol.x) - y) / (np.linalg.norm(y) + 1e-12))
    if rel > 0.35:
        return []
    comps = []
    for c in range(k):
        prof = emg_profile(x, sol.x[4 * c], sol.x[4 * c + 1], sol.x[4 * c + 2], sol.x[4 * c + 3])
        apex_local = int(np.argmax(prof))
        comps.append(SimpleNamespace(
            rt_min=float(x[apex_local]), apex_scan=int(mask[apex_local]),
            mz_values=[0.0], intensity_values=[float(prof.max())],
            area=float(np.trapezoid(np.maximum(prof, 0), x)) / 100.0,
            area_source="emg_1d", emg_fallback=False, residual_fraction=rel))
    return comps


def _attach_sst(out_peaks, rt_array, scans):
    """Attach Chroma SST metrics (resolution, tailing, plates, S/N) when computable."""
    if sst_metrics is None or not out_peaks:
        return
    tic = None
    if scans is not None and len(rt_array) and len(scans) == len(rt_array):
        tic = np.array([float(np.sum(ints)) for _, ints in scans], dtype=float)
    peak_regions = []
    if len(rt_array):
        for p in out_peaks:
            s_idx = int(np.searchsorted(rt_array, float(p.get("rt_start", p["retention_time"])), side="left"))
            e_idx = int(np.searchsorted(rt_array, float(p.get("rt_end", p["retention_time"])), side="right")) - 1
            peak_regions.append((max(0, min(s_idx, len(rt_array) - 1)), max(0, min(e_idx, len(rt_array) - 1))))

    for idx, p in enumerate(out_peaks):
        if tic is not None and len(rt_array):
            pidx = max(0, min(int(p.get("peak_index", 0)), len(rt_array) - 1))
            s_idx, e_idx = peak_regions[idx]
            p["tailing_factor"] = sst_metrics.calculate_tailing_factor(rt_array, tic, pidx, s_idx, e_idx)
            p["theoretical_plates"] = sst_metrics.calculate_theoretical_plates(rt_array, tic, pidx, s_idx, e_idx)
            p["signal_to_noise"] = sst_metrics.calculate_signal_to_noise(
                tic, float(p.get("peak_height_mAU", 0.0)), peak_regions
            )
        else:
            p.setdefault("tailing_factor", 1.0)
            p.setdefault("theoretical_plates", 0)
            p.setdefault("signal_to_noise", 0.0)
        p["resolution"] = sst_metrics.calculate_resolution(out_peaks[idx - 1], p) if idx > 0 else 0.0


def deconvolve_peaks(peaks_data: dict) -> dict:
    """Deconvolve co-eluting regions with deterministic NNLS/MCR-ALS + VarPro-EMG."""
    peaks = peaks_data.get("peaks", [])
    sample_id = peaks_data.get("sample_id", "unknown")
    rt_array = np.asarray(peaks_data.get("retention_time", []), float)
    scans = peaks_data.get("_scans_mzinten")
    if scans is None:
        scans = _reload_scans(peaks_data)

    if len(peaks) < 2:
        _attach_sst(peaks, rt_array, scans)
        return {
            "sample_id": sample_id,
            "deconvolution": "skipped",
            "reason": "fewer than 2 peaks, no co-elution possible",
            "peaks": peaks,
        }
    if not peaks_data.get("baseline_corrected", False):
        return {
            "sample_id": sample_id,
            "deconvolution": "error",
            "reason": "input must be baseline-corrected",
        }

    regions = _group_regions(peaks)
    out_peaks, diagnostics = [], []
    used_idx = set()

    for region_idx, region_indices in enumerate(regions):
        if len(region_indices) < 2:
            for pi in region_indices:
                s_, e_ = _bounds(peaks[pi])
                p = {
                    **peaks[pi],
                    "component_id": 0,
                    "component_purity": 1.0,
                    "coeluting": False,
                    "region_id": region_idx,
                    "rt_start": round(s_, 4),
                    "rt_end": round(e_, 4),
                }
                out_peaks.append(p)
                if p.get("peak_index") is not None:
                    used_idx.add(int(p["peak_index"]))
            continue

        lo = min(_bounds(peaks[i])[0] for i in region_indices)
        hi = max(_bounds(peaks[i])[1] for i in region_indices)
        comps = []
        mask = None
        _region_is_1d = all(_is_1d_peak(peaks[i]) for i in region_indices)
        try:
            if not _region_is_1d and scans is not None and len(rt_array) and len(scans) == len(rt_array):
                mask = np.where((rt_array >= lo) & (rt_array <= hi))[0]
                if len(mask) >= 6:
                    if len(mask) > 120:
                        mask = mask[:: (len(mask) // 120 + 1)]
                    X, mz_axis = scans_to_matrix([scans[i] for i in mask])
                    if X.shape[1] > 150:
                        top_cols = np.sort(np.argpartition(X.sum(axis=0), -150)[-150:])
                        X, mz_axis = X[:, top_cols], mz_axis[top_cols]
                    comps = deconv_region(
                        rt_array[mask], X, mz_axis, max_components=min(len(region_indices) + 2, 6)
                    )
            if not comps:
                apex_rts = [peaks[i].get("retention_time", 0.0) for i in region_indices]
                mzset = sorted(
                    {
                        int(round(float(m)))
                        for i in region_indices
                        for m in (peaks[i].get("mz_values") or [])
                        if float(m) > 0
                    }
                )
                if mzset and len(apex_rts) >= 2:
                    mz_axis = np.asarray(mzset, float)
                    midx = {int(m): j for j, m in enumerate(mz_axis)}
                    X = np.zeros((len(apex_rts), len(mz_axis)))
                    for r, i in enumerate(region_indices):
                        for m, v in zip(peaks[i].get("mz_values") or [], peaks[i].get("intensity_values") or []):
                            j = midx.get(int(round(float(m))))
                            if j is not None:
                                X[r, j] = max(X[r, j], float(v))
                    comps = deconv_region(
                        np.asarray(apex_rts, float), X, mz_axis, max_components=min(len(region_indices) + 2, 6)
                    )
        except Exception as e:
            diagnostics.append({"region_id": region_idx, "error": str(e)})
            comps = []

        if not comps and _region_is_1d:
            try:
                comps = _deconv_1d_region(rt_array, scans, peaks_data, region_indices, peaks, lo, hi)
            except Exception:
                comps = []
        if not comps:
            _status = "skipped_1d_no_ms" if _region_is_1d else "insufficient_data"
            _purity = None if _region_is_1d else 0.5
            for pi in region_indices:
                s_, e_ = _bounds(peaks[pi])
                p = {
                    **peaks[pi],
                    "component_id": 0,
                    "component_purity": _purity,
                    "coeluting": True,
                    "region_id": region_idx,
                    "deconv_status": _status,
                    "rt_start": round(s_, 4),
                    "rt_end": round(e_, 4),
                }
                out_peaks.append(p)
                if p.get("peak_index") is not None:
                    used_idx.add(int(p["peak_index"]))
            continue

        diagnostics.append({"region_id": region_idx, "n_components": len(comps), "input_peaks": len(region_indices)})
        for cid, c in enumerate(comps):
            gidx = _global_index(c.apex_scan, mask, rt_array, c.rt_min)
            probe = gidx
            while probe in used_idx and probe < max(len(rt_array) - 1, gidx):
                probe += 1
            if probe in used_idx and probe > 0:
                probe -= 1
                while probe in used_idx and probe > 0:
                    probe -= 1
            used_idx.add(probe)

            cs = float(getattr(c, "rt_start", 0.0) or 0.0)
            ce = float(getattr(c, "rt_end", 0.0) or 0.0)
            if not (cs < ce):
                cs, ce = float(lo), float(hi)
            if not (cs < ce):
                step = float(rt_array[1] - rt_array[0]) if len(rt_array) > 1 else 0.01
                cs, ce = float(c.rt_min), float(c.rt_min) + abs(step or 0.01)

            out_peaks.append({
                "peak_index": int(probe),
                "retention_time": round(float(c.rt_min), 4),
                "peak_height_mAU": round(float(max(c.intensity_values or [0.0])), 4),
                "peak_area_mAU": round(float(c.area * 100.0), 4),
                "peak_start_time": round(cs, 4),
                "peak_end_time": round(ce, 4),
                "rt_start": round(cs, 4),
                "rt_end": round(ce, 4),
                "mz_values": [round(float(m), 2) for m in c.mz_values],
                "intensity_values": [round(float(v), 1) for v in c.intensity_values],
                "component_id": cid,
                "component_purity": (None if list(getattr(c, "mz_values", []) or []) == [0.0] else 1.0),
                "deconv_status": ("emg_1d_fit" if list(getattr(c, "mz_values", []) or []) == [0.0] else "deconvolved"),
                "coeluting": True,
                "region_id": region_idx,
                "area_source": c.area_source,
                "emg_fallback": bool(c.emg_fallback),
                "residual_fraction": round(float(c.residual_fraction), 4),
                "mixed": False,
                "flank_purity": 1.0,
            })

    _attach_sst(out_peaks, rt_array, scans)
    return {
        "sample_id": sample_id,
        "deconvolution": "nnls_mcrals_varpro_emg",
        "n_regions": len(regions),
        "n_coeluting_regions": sum(1 for r in regions if len(r) >= 2),
        "peaks": out_peaks,
        "region_diagnostics": diagnostics,
        "model_config": {
            "architecture": "NNLS/MCR-ALS + VarPro-EMG (no GCN)",
            "hidden_dim": None,
            "epochs": None,
            "temporal_threshold": "overlap-grouped",
        },
    }


def main():
    import json
    if len(sys.argv) < 2:
        print("usage: gnn_deconv.py <peaks.json>")
        sys.exit(1)
    data = json.loads(Path(sys.argv[1]).read_text())
    result = deconvolve_peaks(data)
    base_dir = Path(os.environ.get("CHROMA_BASE_DIR", Path(__file__).resolve().parent.parent))
    out = base_dir / "processed" / ".cache" / f"{result['sample_id']}_deconvolved.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, default=str))
    print(f"[gnn_deconv v2] {result['sample_id']}: {len(result['peaks'])} components -> {out}")


if __name__ == "__main__":
    main()
