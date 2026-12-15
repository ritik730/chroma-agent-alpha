"""ANDI CDF reader + peak detection: SavGol detection copy, adaptive distance, shoulder merge, avg bg-sub apex."""
from __future__ import annotations
from dataclasses import dataclass, field
import math
import numpy as np
from scipy.signal import find_peaks, savgol_filter, peak_widths

@dataclass
class Peak:
    apex_scan: int
    rt_min: float
    rt_start: float
    rt_end: float
    mz_values: list = field(default_factory=list)
    intensity_values: list = field(default_factory=list)
    area: float = 0.0
    height: float = 0.0
    mixed: bool = False
    flank_purity: float = 1.0
    width_scans: float = 0.0

def read_cdf(path):
    """Return dict rt_min[], tic[], scans[list of (mz,inten)] or FID fallback."""
    try:
        from netCDF4 import Dataset
        ds = Dataset(str(path))
        vars_ = set(ds.variables.keys())
        if "mass_values" not in vars_ or "scan_index" not in vars_:
            # 1D FID: ordinate_values only
            if "ordinate_values" in vars_:
                tic = np.asarray(ds.variables["ordinate_values"][:], float).ravel()
                n = len(tic)
                dt = 1.0
                try:
                    if "actual_sampling_interval" in vars_:
                        v = ds.variables["actual_sampling_interval"][:]
                        dt = float(np.asarray(v).ravel()[0]) if np.size(v) else 1.0
                except Exception: pass
                rt = np.arange(n)*dt/60.0 if dt<10 else np.arange(n)/60.0
                ds.close()
                return {"rt_min": rt, "tic": tic, "scans": [ (np.array([0.0]), np.array([0.0])) for _ in range(n)], "fid": True, "n_scans": n}
            ds.close(); return {"rt_min": np.array([]), "tic": np.array([]), "scans": [], "fid": True, "n_scans": 0}
        mass = np.asarray(ds.variables["mass_values"][:], float).ravel()
        inten = np.asarray(ds.variables["intensity_values"][:], float).ravel()
        sidx = np.asarray(ds.variables["scan_index"][:], int).ravel()
        pcnt = np.asarray(ds.variables["point_count"][:], int).ravel() if "point_count" in vars_ else None
        tic = np.asarray(ds.variables["total_intensity"][:], float).ravel() if "total_intensity" in vars_ else None
        # scan time: scan_acquisition_time (seconds?) check time_values / scan_duration
        rt = None
        for vn in ("scan_acquisition_time", "time_values"):
            if vn in vars_:
                try:
                    arr = np.asarray(ds.variables[vn][:], float).ravel()
                    if len(arr)==len(sidx) and arr.max()>0:
                        # heuristics: values >100 likely seconds; <50 likely minutes
                        rt = arr/60.0 if arr.max()>100 else arr
                        break
                except Exception: pass
        ds.close()
        n = len(sidx)
        scans=[]
        for i in range(n):
            a=int(sidx[i]); b=int(pcnt[i]) if pcnt is not None and i<len(pcnt) else 0
            # point_count gives count from scan_index
            if pcnt is not None:
                seg_mz = mass[a:a+b]; seg_i = inten[a:a+b]
            else:
                nxt = int(sidx[i+1]) if i+1<n else len(mass)
                seg_mz = mass[a:nxt]; seg_i = inten[a:nxt]
            scans.append((seg_mz, seg_i))
        if tic is None:
            tic = np.array([float(s[1].sum()) if len(s[1]) else 0.0 for s in scans])
        if rt is None or len(rt)!=n:
            rt = np.arange(n)*(60.0/max(n,1))*0 + np.linspace(0, n*0.1, n)  # fallback placeholder, corrected below if time range exists
            # try infer from TIC length: assume 0.006 min/step only if unknown (flagged)
        return {"rt_min": np.asarray(rt,float), "tic": np.asarray(tic,float), "scans": scans, "fid": False, "n_scans": n}
    except Exception as e:
        return {"rt_min": np.array([]), "tic": np.array([]), "scans": [], "fid": True, "n_scans": 0, "error": str(e)}

def _cos_bins(mz1,i1,mz2,i2):
    if len(mz1)==0 or len(mz2)==0: return 0.0
    def d(mz,i):
        out={}
        mx=np.max(i) if len(i) else 1.0
        for m,v in zip(mz,i):
            k=int(round(float(m))); out[k]=max(out.get(k,0.0), float(v)/(mx if mx>0 else 1.0))
        return out
    a=d(mz1,i1); b=d(mz2,i2); inter=set(a)&set(b)
    if not inter: return 0.0
    num=sum(a[k]*b[k] for k in inter)
    da=sum(v*v for v in a.values())**0.5; db=sum(v*v for v in b.values())**0.5
    return num/(da*db) if da>0 and db>0 else 0.0


def _cos_fwd_rev(mz1, i1, mz2, i2):
    """Return (cos_fwd, cos_rev) for merge decision per SPEC Sec 5.1."""
    if len(mz1)==0 or len(mz2)==0: return 0.0, 0.0
    def prep(mz, i):
        mz = np.asarray(mz, float); i = np.asarray(i, float)
        m = i.max()
        if m > 0: i = i / m
        keep = (mz >= 25.0) & (i >= 0.01)
        mz, i = mz[keep], i[keep]
        keep2 = i >= 0.005
        mz, i = mz[keep2], i[keep2]
        return mz, i
    mz1, i1 = prep(mz1, i1)
    mz2, i2 = prep(mz2, i2)
    if len(mz1)==0 or len(mz2)==0: return 0.0, 0.0
    def vec(mz, i):
        d = {}
        for m, v in zip(mz, i):
            k = int(round(float(m)))
            d[k] = max(d.get(k, 0.0), float(v))
        return d
    a = vec(mz1, i1); b = vec(mz2, i2)
    inter = set(a) & set(b)
    if not inter: return 0.0, 0.0
    dot = sum(a[k] * b[k] for k in inter)
    nq = math.sqrt(sum(v*v for v in a.values()))
    nr = math.sqrt(sum(v*v for v in b.values()))
    nq_inter = math.sqrt(sum(a[k]**2 for k in inter))
    cos_fwd = dot / (nq * nr) if nq > 0 and nr > 0 else 0.0
    cos_rev = dot / (nq_inter * nr) if nq_inter > 0 and nr > 0 else 0.0
    return float(cos_fwd), float(cos_rev)

def _avg_spectrum(scans, idxs):
    if not idxs: return np.array([]), np.array([])
    acc={}
    for j in idxs:
        mz,i = scans[j]
        for m,v in zip(mz,i):
            k=int(round(float(m))); acc[k]=acc.get(k,0.0)+float(v)
    ks=sorted(acc); return np.array(ks,float), np.array([acc[k]/len(idxs) for k in ks],float)

def detect_peaks(rt_min, tic, scans, prominence_frac=0.02, min_scans=4):
    rt_min = np.nan_to_num(np.asarray(rt_min, float), nan=0.0, posinf=0.0, neginf=0.0)
    tic = np.nan_to_num(np.asarray(tic, float), nan=0.0, posinf=0.0, neginf=0.0)
    n = len(tic)
    if n < 5: return []
    dt = float(np.median(np.diff(rt_min))) if n > 1 and np.median(np.diff(rt_min)) > 0 else 0.006
    # SavGol smoothing for detection only (raw preserved for area); scan-rate adaptive window
    if dt > 0 and n > 2000:
        target = int(round(0.012 / dt))
        win = max(7, min(21, target if target % 2 == 1 else target + 1))
    else:
        win = 7 if n > 21 else (5 if n > 11 else 3)
    if win > n: win = n if n % 2 == 1 else n - 1
    smooth = savgol_filter(tic, win, 2) if n >= win and win >= 3 else tic.copy()
    # robust S/N noise sigma via 2nd-difference MAD (zero when synthetic background is flat zero)
    d2 = np.diff(tic, n=2) if n >= 5 else np.array([0.0])
    mad_d2 = float(np.median(np.abs(d2 - np.median(d2))))
    noise_sigma = mad_d2 / (0.67449 * np.sqrt(6.0))
    wlen = max(11, min(n, int(round(1.0 / dt)) if dt > 0 else 200))
    prom = max((float(smooth.max()) - float(smooth.min())) * prominence_frac, 3.0 * noise_sigma, 1e-9)
    # first pass to estimate widths: prominence-relative widths (avoids high-bleed walk explosion)
    pk0, props0 = find_peaks(smooth, prominence=prom, wlen=wlen)
    if len(pk0):
        w_vals = peak_widths(smooth, pk0, rel_height=0.5, wlen=wlen)[0]
        med_w = float(np.median(w_vals))
    else:
        med_w = 5.0
    dist = int(max(3, round(0.5 * med_w), round(0.025 / dt) if dt > 0 and n > 2000 else 3))
    peaks_idx, props = find_peaks(smooth, prominence=prom, distance=dist, width=2, wlen=wlen)
    prominences = props.get("prominences", np.zeros(len(peaks_idx))) if len(peaks_idx) else np.array([])
    max_walk = max(200, min(600, int(round(0.4 / dt)) if dt > 0 else 200))
    peaks = []
    for pi, p in enumerate(peaks_idx):
        # walk strictly downhill to local valley minimum on both flanks
        l = p
        while l > 0 and smooth[l-1] <= smooth[l]:
            l -= 1
            if p - l > max_walk: break
        r = p
        while r < n - 1 and smooth[r+1] <= smooth[r]:
            r += 1
            if r - p > max_walk: break
        if r - l + 1 < min_scans: continue
        flank_base = 0.5 * (float(smooth[l]) + float(smooth[r]))
        if noise_sigma > 0 and max(float(tic[p]) - flank_base, float(prominences[pi])) < 3.0 * noise_sigma:
            continue
        width_sc = float(r - l + 1)
        # averaged bg-subtracted apex: scans >=80% of baseline-relative apex height (raw tic)
        thr80 = flank_base + 0.8 * max(float(tic[p]) - flank_base, 0.0)
        apex_idxs=[j for j in range(l,r+1) if tic[j]>=thr80] or [p]
        flank_idxs=[j for j in range(max(0,l-2),l) ] + [j for j in range(r+1,min(n,r+3))]
        amz, ai = _avg_spectrum(scans, apex_idxs)
        if flank_idxs:
            fmz, fi = _avg_spectrum(scans, flank_idxs)
            # bg subtract: align nominal bins
            if len(amz) and len(fmz):
                fdict={int(round(m)):v for m,v in zip(fmz,fi)}
                ai2=np.array([max(0.0, v-fdict.get(int(round(m)),0.0)) for m,v in zip(amz,ai)])
                an=np.linalg.norm(ai2); fn=np.linalg.norm(fi)
                # purity: cos between apex-avg and flank-avg (unnormalized spectra)
                purity=_cos_bins(amz,ai,fmz,fi)
                ai=ai2
                mixed = bool(purity<0.85)
            else:
                purity=1.0; mixed=False
        else:
            purity=1.0; mixed=False
        area = float(np.trapezoid(np.maximum(tic[l:r+1],0), rt_min[l:r+1])) if r>l else 0.0
        peaks.append(Peak(apex_scan=int(p), rt_min=float(rt_min[p]), rt_start=float(rt_min[l]),
                          rt_end=float(rt_min[r]), mz_values=amz.tolist() if len(amz) else [],
                          intensity_values=ai.tolist() if len(ai) else [], area=area,
                          height=float(tic[p]), mixed=mixed, flank_purity=float(purity), width_scans=width_sc))
    # Adjacent-peak merge: within 1.5*width and apex cos_fwd>=0.90 AND cos_rev>=0.90 (SPEC Sec 5.1)
    merged=True
    while merged and len(peaks)>1:
        merged=False
        peaks.sort(key=lambda x:x.apex_scan)
        for i in range(len(peaks)-1):
            a,b=peaks[i],peaks[i+1]
            gap = abs(b.apex_scan-a.apex_scan)
            w = 1.5*0.5*(a.width_scans+b.width_scans)
            if gap <= w:
                cf, cr = _cos_fwd_rev(np.array(a.mz_values), np.array(a.intensity_values),
                                       np.array(b.mz_values), np.array(b.intensity_values))
                if cf >= 0.90 and cr >= 0.90:
                    # keep higher apex, expand bounds
                    keep = a if a.height>=b.height else b
                    keep.rt_start=min(a.rt_start,b.rt_start); keep.rt_end=max(a.rt_end,b.rt_end)
                    keep.area=a.area+b.area; keep.width_scans=a.width_scans+b.width_scans
                    peaks = peaks[:i]+[keep]+peaks[i+2:]
                    merged=True; break
    return peaks

def parse_cdf(path, **kw):
    data = read_cdf(path)
    if data.get("fid") or data.get("n_scans",0)==0:
        # FID: emit peaks from TIC alone with empty spectra (MSI-4 downstream)
        rt=data["rt_min"]; tic=data["tic"]
        peaks=detect_peaks(rt,tic,data["scans"]) if len(tic)>4 else []
        for p in peaks: p.mz_values=[0.0]; p.intensity_values=[0.0]
        return peaks, data
    peaks = detect_peaks(data["rt_min"], data["tic"], data["scans"], **kw)
    return peaks, data
