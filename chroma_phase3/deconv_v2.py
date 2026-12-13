"""Deterministic NNLS/MCR-ALS XIC deconvolution + EMG gate. Replaces circular GCN."""
from __future__ import annotations
from dataclasses import dataclass, field
import numpy as np
from scipy.optimize import nnls, curve_fit, least_squares
from scipy.special import erfc, erfcx

@dataclass
class Component:
    rt_min: float
    apex_scan: int
    rt_start: float = 0.0
    rt_end: float = 0.0
    mz_values: list = field(default_factory=list)
    intensity_values: list = field(default_factory=list)
    area: float = 0.0
    area_source: str = "trapz"
    emg_fallback: bool = False
    residual_fraction: float = 0.0

def emg_profile(t, mu, sigma, tau, amp):
    # EMG: Gaussian convolved with exponential (tau>0 tailing). Overflow-safe via erfcx.
    t = np.asarray(t, float)
    if tau <= 1e-9 or sigma <= 0:
        return amp * np.exp(-0.5 * ((t - mu) / sigma) ** 2)
    arg1 = (mu + sigma**2 / tau - t) / (np.sqrt(2) * sigma)
    out = np.empty_like(t, dtype=float)
    pos = arg1 >= 0
    # arg1>=0: erfc(arg1)=exp(-arg1^2)*erfcx(arg1); combine exponents analytically to avoid overflow.
    # log term: sigma^2/(2 tau^2)-(t-mu)/tau - arg1^2 = -(t-mu)^2/(2 sigma^2)  (identity)
    if np.any(pos):
        out[pos] = (amp * (sigma * np.sqrt(2 * np.pi)) * (1.0 / (2 * tau))
                    * np.exp(-0.5 * ((t[pos] - mu) / sigma) ** 2) * erfcx(arg1[pos]))
    if np.any(~pos):
        expo = sigma**2 / (2 * tau**2) - (t[~pos] - mu) / tau
        out[~pos] = (amp * (sigma * np.sqrt(2 * np.pi)) * (1.0 / (2 * tau))
                     * np.exp(np.clip(expo, -700, 700)) * erfc(arg1[~pos]))
    return out

def _bic(resid_ss, n, k):
    if resid_ss<=0: return -1e18
    return n*np.log(resid_ss/n) + k*np.log(max(n,2))

def _select_n_components(X, max_k=3):
    """X: scans x mz. SVD rank + BIC on reconstruction."""
    if X.size==0 or X.shape[0]<3: return 1
    try:
        U,S,Vt = np.linalg.svd(X, full_matrices=False)
    except np.linalg.LinAlgError:
        return 1
    n = X.shape[0]
    best_k, best_bic = 1, 1e300
    tot = float((X**2).sum()) or 1.0
    for k in range(1, min(max_k, len(S))+1):
        rec = (U[:,:k]*S[:k]) @ Vt[:k,:]
        ss = float(((X-rec)**2).sum())
        bic = _bic(ss, n*X.shape[1], k*(X.shape[0]+X.shape[1]))
        if bic < best_bic: best_bic, best_k = bic, k
        if ss/tot < 1e-4: break
    return best_k

def enforce_unimodal(v):
    v = np.asarray(v, float).copy()
    if len(v) < 3:
        return np.maximum(v, 0.0)
    apex = int(np.argmax(v))
    for i in range(apex - 1, -1, -1):
        v[i] = min(v[i], v[i + 1])
    for i in range(apex + 1, len(v)):
        v[i] = min(v[i], v[i - 1])
    return np.maximum(v, 0.0)

def _emg_basis(rt, params, k):
    B = np.zeros((len(rt), k))
    for c in range(k):
        col = emg_profile(rt, params[3*c], params[3*c+1], params[3*c+2], 1.0)
        mx = col.max() if len(col) else 0.0
        B[:, c] = col / mx if mx > 0 else col
    return B

def _varpro_emg(rt, Xc, k, dt_med):
    """QR pure-ion init + min-correlation VarPro-EMG. Returns (B, W) or None."""
    n = Xc.shape[0]
    span = float(np.ptp(rt)) if n > 1 else 1.0
    col_norms = np.linalg.norm(Xc, axis=0)
    if col_norms.max() <= 1e-12:
        return None
    Xn = Xc / np.maximum(col_norms, 1e-12)
    sel = [int(np.argmax(col_norms))]
    for _ in range(1, k):
        Q, _ = np.linalg.qr(Xn[:, sel])
        rn = np.linalg.norm(Xc - Q @ (Q.T @ Xc), axis=0)
        rn[sel] = -1.0
        j = int(np.argmax(rn))
        if rn[j] <= 1e-12:
            return None
        sel.append(j)
    mus = [float(rt[int(np.argmax(Xc[:, j]))] - dt_med) for j in sel]
    sig0 = max(dt_med * 1.5, 0.02); tau0 = max(dt_med * 2.0, 0.02)
    x0, lo, hi = [], [], []
    for c in range(k):
        x0 += [mus[c], sig0, tau0]
        lo += [float(rt.min()), max(dt_med * 0.25, 1e-4), 1e-4]
        hi += [float(rt.max()), max(span, dt_med), max(span * 5.0, tau0)]
    x0 = [min(max(x0[i], lo[i]), hi[i]) for i in range(len(x0))]
    xnorm = float(np.linalg.norm(Xc)) + 1e-12
    def resid_fn(p):
        B = _emg_basis(rt, p, k)
        W = np.maximum(np.linalg.lstsq(B, Xc, rcond=None)[0], 0.0)
        Wn = W / np.maximum(np.linalg.norm(W, axis=1, keepdims=True), 1e-12)
        G = Wn @ Wn.T
        off = G[np.triu_indices(k, 1)]
        return np.concatenate([(Xc - B @ W).ravel(), 0.10 * xnorm * off])
    try:
        sol = least_squares(resid_fn, x0, bounds=(lo, hi), max_nfev=100)
    except Exception:
        return None
    B = _emg_basis(rt, sol.x, k)
    W = np.zeros((k, Xc.shape[1]))
    for j in range(Xc.shape[1]):
        W[:, j], _ = nnls(B, Xc[:, j])
    rel = float(np.linalg.norm(Xc - B @ W) / xnorm)
    return (B, W) if rel < 0.25 else None

def deconv_region(rt, X, mz_axis, max_components=3):
    """X scans x mz (nonneg). Returns list[Component] with NNLS spectra + EMG-gated areas."""
    rt=np.asarray(rt,float); X=np.asarray(X,float)
    if X.ndim!=2 or X.shape[0]<3 or X.shape[1]==0: return []
    # baseline: bleed ions (both flanks elevated) get linear ramp; analyte ions get min flank (never chop EMG tail)
    if X.shape[0] >= 4:
        left_b = X[:2].mean(axis=0); right_b = X[-2:].mean(axis=0)
        min_b = np.minimum(left_b, right_b)
        alpha = (rt - rt[0]) / max(float(np.ptp(rt)) if len(rt) > 1 else 1.0, 1e-12)
        ramp = left_b[None, :] + alpha[:, None] * (right_b - left_b)[None, :]
        bleed = min_b > 5.0
        base_mat = np.where(bleed[None, :], ramp, min_b[None, :])
    else:
        base_mat = np.min(X, axis=0)[None, :]
    Xc = np.maximum(X - base_mat, 0.0)
    k = _select_n_components(Xc, max_components)
    # Initialization: NMF-like via SVD + NNLS spectra refinement (MCR-ALS, deterministic)
    try:
        U,S,Vt = np.linalg.svd(Xc, full_matrices=False)
    except np.linalg.LinAlgError:
        return []
    # concentration init: purest-scan (SIMPLISMA-style) seeding. Positive-part SVD
    # init collapses: one component is all-negative -> zeroed -> ALS dead comp.
    # Seed C columns at maximally concentrated scans (deterministic), Sp via NNLS.
    dt_med0 = float(np.median(np.diff(rt))) if len(rt) > 1 else 0.01
    varpro = _varpro_emg(rt, Xc, k, dt_med0) if (k >= 2 and len(rt) >= 6) else None
    C = np.zeros((Xc.shape[0], k))
    resid_X = Xc.copy()
    apex0 = int(np.argmax(resid_X.sum(axis=1)))
    C[apex0, 0] = 1.0
    for c in range(1, k):
        # purest remaining scan: farthest normalized scan spectrum from seeded apex scans
        seeded = [int(np.argmax(C[:, j])) for j in range(c)]
        best_j, best_d = apex0, -1.0
        norms = np.linalg.norm(Xc, axis=1)
        for j in range(Xc.shape[0]):
            if j in seeded or norms[j] <= 0:
                continue
            dmin = min(float(np.linalg.norm(Xc[j]/norms[j] - Xc[s]/max(norms[s], 1e-12))) for s in seeded)
            score = dmin * norms[j]
            if score > best_d:
                best_d, best_j = score, j
        C[best_j, c] = 1.0
    Sp = np.zeros((Xc.shape[1], k))
    for j in range(Xc.shape[1]):
        sol, _ = nnls(C, Xc[:, j]); Sp[j, :] = sol
    # ALS iterations (skipped when VarPro-EMG already accepted; its result would be discarded)
    for _ in range(60 if varpro is None else 0):
        # solve spectra given C: NNLS per ion row? Solve Sp = argmin ||Xc - C Sp^T|| -> per mz
        for j in range(Xc.shape[1]):
            sol,_ = nnls(C, Xc[:,j]); Sp[j,:]=sol
        for i in range(Xc.shape[0]):
            sol,_ = nnls(Sp, Xc[i,:]); C[i,:]=sol
        for c in range(k):
            C[:, c] = enforce_unimodal(C[:, c])
        # normalize spectra to max=100, scale C accordingly
        for c in range(k):
            mx = Sp[:,c].max() if Xc.shape[1] else 0
            if mx>0: Sp[:,c]*=100.0/mx; C[:,c]*=mx/100.0
    varpro_ok = False
    if varpro is not None:
        B, W = varpro
        C, Sp = B.copy(), W.T.copy()
        varpro_ok = True
        for c in range(k):
            mx = Sp[:,c].max() if Xc.shape[1] else 0
            if mx>0: Sp[:,c]*=100.0/mx; C[:,c]*=mx/100.0
    rec = C @ Sp.T
    resid = float(np.linalg.norm(Xc-rec)/ (np.linalg.norm(Xc)+1e-12))
    comps=[]
    for c in range(k):
        conc = C[:,c]
        if conc.max()<=0: continue
        apex = int(np.argmax(conc))
        spec = Sp[:,c]
        keep = spec>0
        mz_v = np.asarray(mz_axis,float)[keep]; in_v = spec[keep]
        # trapz area of concentration profile vs rt
        area_trapz = float(np.trapezoid(np.maximum(conc,0), rt)) if len(rt)>1 else 0.0
        # component support bounds: contiguous span around apex above 5% of apex (Chroma rt_start/rt_end contract)
        thr = 0.05 * float(conc.max())
        lo_i = apex
        while lo_i > 0 and conc[lo_i - 1] >= thr: lo_i -= 1
        hi_i = apex
        while hi_i < len(conc) - 1 and conc[hi_i + 1] >= thr: hi_i += 1
        if hi_i == lo_i:  # degenerate single-scan support: widen by one scan each side
            lo_i = max(0, apex - 1); hi_i = min(len(conc) - 1, apex + 1)
        comp_rt_start, comp_rt_end = float(rt[lo_i]), float(rt[hi_i])
        if comp_rt_end <= comp_rt_start: comp_rt_end = comp_rt_start + (float(rt[1] - rt[0]) if len(rt) > 1 else 0.01)
        # EMG gate
        area_source="trapz"; fb=False; area=area_trapz
        if varpro_ok:
            area_source="emg"; fb=False
            comps.append(Component(rt_min=float(rt[apex]), apex_scan=apex,
                rt_start=comp_rt_start, rt_end=comp_rt_end,
                mz_values=mz_v.tolist(), intensity_values=in_v.tolist(), area=float(area),
                area_source=area_source, emg_fallback=fb, residual_fraction=resid))
            continue
        try:
            mu0=float(rt[apex]); sig0=max(float(np.median(np.diff(rt))) if len(rt)>1 else 0.01, 1e-4)
            def model(t,mu,sig,tau,amp): return emg_profile(t,mu,abs(sig),abs(tau),amp)
            p0=[mu0, sig0, sig0*2, float(conc.max())]
            span = float(np.ptp(rt)) if len(rt) > 1 else 1.0
            dt_med = float(np.median(np.diff(rt))) if len(rt) > 1 else 0.01
            lo = [float(rt.min()), max(dt_med * 0.25, 1e-6), 1e-5, 0.0]
            hi = [float(rt.max()), max(span, dt_med), span * 5.0 if span > 0 else 1.0, float(conc.max()) * 10.0 + 1.0]
            p0 = [min(max(p0[i], lo[i]), hi[i]) for i in range(4)]
            popt,_=curve_fit(model, rt, conc, p0=p0, bounds=(lo, hi), maxfev=4000)
            pred=model(rt,*popt)
            ss_res=float(((conc-pred)**2).sum()); ss_tot=float(((conc-conc.mean())**2).sum()) or 1.0
            r2=1-ss_res/ss_tot
            area_emg=float(np.trapezoid(np.maximum(pred,0), rt))
            ratio = area_emg/area_trapz if area_trapz>0 else 0
            if r2>=0.95 and 0.70<=ratio<=1.30:
                area_source="emg"; area=area_emg; fb=False
            else:
                fb=True
        except Exception:
            fb=True
        comps.append(Component(rt_min=float(rt[apex]), apex_scan=apex,
            rt_start=comp_rt_start, rt_end=comp_rt_end,
            mz_values=mz_v.tolist(), intensity_values=in_v.tolist(), area=float(area),
            area_source=area_source, emg_fallback=fb, residual_fraction=resid))
    # post-deconv merge: dRT<0.02min AND cos>=0.95
    comps.sort(key=lambda x:x.rt_min)
    merged=[]
    for c in comps:
        if merged and abs(c.rt_min-merged[-1].rt_min)<0.02:
            a=merged[-1]
            def cos1(m1,i1,m2,i2):
                d1={int(round(m)):v for m,v in zip(m1,i1)}; d2={int(round(m)):v for m,v in zip(m2,i2)}
                inter=set(d1)&set(d2)
                if not inter: return 0.0
                num=sum(d1[k]*d2[k] for k in inter); da=sum(v*v for v in d1.values())**0.5; db=sum(v*v for v in d2.values())**0.5
                return num/(da*db) if da>0 and db>0 else 0.0
            if cos1(a.mz_values,a.intensity_values,c.mz_values,c.intensity_values)>=0.95:
                if c.area>a.area: merged[-1]=c
                continue
        merged.append(c)
    return merged

def scans_to_matrix(scans, mz_axis=None):
    if mz_axis is None:
        allmz=set()
        for mz,_ in scans:
            for m in mz: allmz.add(int(round(float(m))))
        mz_axis=np.array(sorted(allmz),float)
    idx={int(m):i for i,m in enumerate(mz_axis)}
    X=np.zeros((len(scans), len(mz_axis)))
    for r,(mz,i) in enumerate(scans):
        for m,v in zip(mz,i):
            j=idx.get(int(round(float(m))))
            if j is not None: X[r,j]=max(X[r,j], float(v))
    return X, mz_axis
