"""Stein-Scott forward/reverse matching, RI penalty, MSI assignment, vague-label blocklist."""
from __future__ import annotations
import math
from dataclasses import dataclass, field
import numpy as np
from .library_ingest import is_blocked, SILOXANE
from scipy.sparse import csr_matrix

@dataclass
class MatchConfig:
    a: float = 2.0
    b: float = 0.5
    tol: float = 0.3
    siloxane_scale: float = 0.20   # down-weight 73/147 (0.35 bio grid variant)
    w_fwd: float = 0.50
    w_rev: float = 0.50
    thr_id: float = 0.70           # below -> MSI-4 abstain (legacy spec_score floor)
    margin_thr: float = 0.05
    min_mw: float = 25.0
    min_rel: float = 0.01
    fames_mp_boost: bool = False   # SPEC gate: FAME M+/elution-order consistency tie-break (disabled by default)
    fame_series_mode: bool = False  # opt-in legacy 6-ion FAME series evaluation (homologous RT + M+ + McLafferty)
    ri_filter_mode: str = "hard"   # SPEC 4.3: "hard" rejects |delta_RI|>50; "soft" only penalizes

JUNK_MZ = {18, 28, 32, 40, 44}  # air/water/CO2 background ions in centroided extracts

def _prep(mz, inten, cfg: MatchConfig):
    mz = np.asarray(mz, float); inten = np.asarray(inten, float)
    if len(mz)==0: return mz, inten
    m = inten.max()
    if m>0: inten = inten/m
    keep = (mz>=cfg.min_mw) & (inten>=cfg.min_rel)
    mz, inten = mz[keep], inten[keep]
    # drop residual noise <0.5% max (after norm)
    keep2 = inten >= 0.005
    mz, inten = mz[keep2], inten[keep2]
    # junk-ion removal only when enough real ions remain (pre-extracted top-10 spectra)
    kb = np.array([int(round(float(x))) not in JUNK_MZ for x in mz])
    if kb.sum() >= 5:
        mz, inten = mz[kb], inten[kb]
    return mz, inten

def _weights(mz, inten, cfg: MatchConfig, siloxane_scale=None):
    s = cfg.siloxane_scale if siloxane_scale is None else siloxane_scale
    mzr = np.round(mz).astype(int)  # nominal bins for EI unit-mass vectors
    w = (mz.astype(float)**cfg.a) * (inten.astype(float)**cfg.b)
    # TMS guard: scale 73/147 (and 74/75/148/149 lightly via same factor on 73/147 only)
    for i,mm in enumerate(mzr):
        if mm in (73,147): w[i]*=s
    return mzr, w

def cosines(qmz, qi, rmz, ri_, cfg: MatchConfig, siloxane_scale=None):
    qmz, qi = _prep(qmz, qi, cfg); rmz, ri2 = _prep(rmz, ri_, cfg)
    if len(qmz)==0 or len(rmz)==0: return 0.0,0.0,0, {}
    qk, qw = _weights(qmz, qi, cfg, siloxane_scale)
    rk, rw = _weights(rmz, ri2, cfg, siloxane_scale)
    qd={int(k):float(v) for k,v in zip(qk,qw)}; rd={int(k):float(v) for k,v in zip(rk,rw)}
    # merge duplicate nominal bins by max (already dict keeps first; take max)
    # (rebuild with max)
    for k,v in zip(qk,qw): qd[int(k)]=max(qd.get(int(k),0.0),float(v))
    for k,v in zip(rk,rw): rd[int(k)]=max(rd.get(int(k),0.0),float(v))
    inter=set(qd)&set(rd)
    dot=sum(qd[k]*rd[k] for k in inter)
    nq=math.sqrt(sum(v*v for v in qd.values())); nr=math.sqrt(sum(v*v for v in rd.values()))
    nq_inter=math.sqrt(sum(qd[k]**2 for k in inter))
    cos_fwd = dot/(nq*nr) if nq>0 and nr>0 else 0.0
    cos_rev = dot/(nq_inter*nr) if nq_inter>0 and nr>0 else 0.0
    matched_non_sil = sum(1 for k in inter if k not in SILOXANE)
    # entropy similarity (Shannon, diagnostic only)
    def ent(d):
        vals=np.array(list(d.values())); p=vals/vals.sum() if vals.sum()>0 else vals
        return float(-(p*np.log(p+1e-12)).sum())
    eq, er = ent(qd), ent(rd)
    ent_sim = 1.0-abs(eq-er)/max(eq,er,1e-9) if max(eq,er)>0 else 0.0
    return float(cos_fwd), float(cos_rev), int(matched_non_sil), {"entropy_sim": float(ent_sim), "n_matched": len(inter)}

def ri_penalty(ri_query, ri_ref, ri_scale_ref, ri_calibrated=True, ri_filter_mode="hard"):
    """SPEC 4.3: 0.0 if |delta|<=20 else min(0.25, ((|delta|-20)/100)*0.25).

    Hard mode (default): caller must pre-filter reject when returned reason is
    'ri_hard_reject' (|delta|>50). Soft mode never hard-rejects.
    """
    if not ri_calibrated or ri_query is None or ri_query != ri_query or ri_ref is None or not (float(ri_ref) > 0):
        return 0.0, "no_ri_calibration" if not ri_calibrated else ""
    if ri_scale_ref != "kovats_alkane":
        return 0.0, "ri_scale_mismatch"
    d = abs(float(ri_query) - float(ri_ref))
    if d <= 20:
        return 0.0, ""
    pen = float(min(0.25, ((d - 20.0) / 100.0) * 0.25))
    if d > 50 and ri_filter_mode != "soft":
        return pen, "ri_hard_reject"
    return pen, ""

@dataclass
class Candidate:
    name: str; inchikey: str; key14: str; formula: str
    cos_fwd: float; cos_rev: float; spec_score: float; final_score: float
    ri_penalty: float; n_non_siloxane_matched: int; entropy_sim: float
    ri_ref: float|None = None; source_file: str = ""; exactmass: float|None = None
    has_mp: bool = False; mp_bonus: float = 0.0; sparse_ok: bool = False

def assign_msi(top, cfg: MatchConfig, ri_query=None, ri_calibrated=False, provenance="public_library",
               formula=""):
    """Return (msi_level, abstain_reason_or_None). Implements EXCHANGE SPEC Sec3 + workspace SPEC Sec3."""
    if top is None: return 4, "no_candidate"
    if is_blocked(top.name): return 4, "vague_label_blocked"
    # FAME exception: 74/87 McLafferty + M+ present -> siloxane floor waived handled by caller via n count incl 74/87? spec says exclude set unless FAME verified.
    spec = top.spec_score
    # diagnostic floor
    min_diag = 2 if False else 3
    if top.n_non_siloxane_matched < min_diag and not _is_fame(top):
        return 4, "insufficient_diagnostic_ions"
    if provenance=="in_house_standard":
        if top.cos_fwd>=0.85 and top.cos_rev>=0.88 and not getattr(top,"ambiguous",False):
            return 1, None
    if spec>=0.85 and top.cos_fwd>=0.80 and top.cos_rev>=0.85:
        return 2, None
    # Sparse-query FAME path (SPEC Sec1 gate 3: M+/elution-order consistency):
    # pre-extracted <=12-ion queries cannot reach cos_fwd>=0.80 vs rich refs;
    # reverse match + exact M+ + McLafferty 74/87 + margin gate instead.
    if getattr(top, "sparse_ok", False) and top.cos_rev>=0.65 and top.final_score>=0.80:
        return 2, None
    if spec>=0.65:
        # SPEC workspace: 0.70-0.85 -> L3; EXCHANGE: 0.65-0.80 -> L3. Use 0.65 floor for L3, L4 below.
        return 3, None
    return 4, "below_threshold"

def _is_fame(top) -> bool:
    n=(top.name or "").lower()
    return ("fame" in n or "methyl " in n and ("ester" in n or "oate" in n or "anoate" in n or "enoate" in n))

_CSR_CACHE: dict = {}


def _get_csr_bundle(library_rows, lib_mz, lib_inten, offsets, cfg: MatchConfig):
    """Cached CSR sparse index built from exact _prep/_weights per nominal bin."""
    key = (id(library_rows), len(library_rows), round(cfg.a, 4), round(cfg.b, 4),
           round(cfg.siloxane_scale, 4), round(cfg.min_mw, 4), round(cfg.min_rel, 4))
    if key in _CSR_CACHE:
        return _CSR_CACHE[key]
    n_rows = len(library_rows)
    if n_rows == 0:
        return None
    row_idx, col_idx, data_vals = [], [], []
    bin_row, bin_col, nonsil_row, nonsil_col = [], [], [], []
    row_norms = np.zeros(n_rows, dtype=np.float64)
    max_col = 2000
    for i, row in enumerate(library_rows):
        off, ln = int(offsets[row["id"]][0]), int(offsets[row["id"]][1])
        rmz, ri2 = _prep(lib_mz[off:off+ln], lib_inten[off:off+ln], cfg)
        if len(rmz) == 0:
            continue
        rk, rw = _weights(rmz, ri2, cfg)
        rd = {}
        for k, w in zip(rk, rw):
            ik = int(k)
            if ik < 0:
                continue
            rd[ik] = max(rd.get(ik, 0.0), float(w))
        if not rd:
            continue
        norm2 = 0.0
        for ik, w in rd.items():
            if ik > max_col:
                max_col = ik
            row_idx.append(i); col_idx.append(ik); data_vals.append(w)
            bin_row.append(i); bin_col.append(ik)
            if ik not in SILOXANE:
                nonsil_row.append(i); nonsil_col.append(ik)
            norm2 += w * w
        row_norms[i] = math.sqrt(norm2) if norm2 > 0 else 0.0
    ncols = max_col + 1
    W = csr_matrix((data_vals, (row_idx, col_idx)), shape=(n_rows, ncols), dtype=np.float64)
    W_bin = csr_matrix((np.ones(len(bin_row), dtype=np.float64), (bin_row, bin_col)), shape=(n_rows, ncols))
    W_ns = csr_matrix((np.ones(len(nonsil_row), dtype=np.float64), (nonsil_row, nonsil_col)), shape=(n_rows, ncols))
    bundle = (W, W_bin, W_ns, row_norms, ncols)
    _CSR_CACHE[key] = bundle
    return bundle


def match_query(qmz, qi, library_rows, lib_mz, lib_inten, offsets, cfg: MatchConfig=None,
                ri_query=None, ri_calibrated=False, provenance="public_library", top_n=3):
    cfg = cfg or MatchConfig()
    if qmz is None or len(qmz)==0 or (len(qmz)==1 and float(qmz[0])==0.0):
        return {"compound_name":"Unidentified","compound_class":"unknown","msi_level":4,
                "abstain_reason":"fid_no_spectrum","top3":[],"ambiguous":False,
                "cos_fwd":None,"cos_rev":None,"spec_score":None,"final_score":None}
    qmz2, qi2 = _prep(qmz, qi, cfg)
    if len(qmz2)<3:
        return {"compound_name":"Unidentified","compound_class":"unknown","msi_level":4,
                "abstain_reason":"insufficient_diagnostic_ions","top3":[],"ambiguous":False,
                "cos_fwd":None,"cos_rev":None,"spec_score":None,"final_score":None}
    # Query molecular-ion candidates: highest-m/z ions with rel.int >= 3% (FAME M+ sits in top-10 extract)
    qmax = float(np.max(qi2)) if len(qi2) else 0.0
    q_mp = float(np.max(qmz2[(qi2 >= 0.03 * qmax)])) if len(qmz2) else 0.0
    qbins = set(int(round(float(x))) for x in qmz2)
    qk, qw = _weights(qmz2, qi2, cfg)
    qd = {}
    for k, w in zip(qk, qw):
        ik = int(k)
        if ik >= 0:
            qd[ik] = max(qd.get(ik, 0.0), float(w))

    bundle = _get_csr_bundle(library_rows, lib_mz, lib_inten, offsets, cfg) if len(library_rows) > 0 else None
    cands: list[Candidate] = []
    if bundle is not None:
        W, W_bin, W_ns, row_norms, ncols = bundle
        qvec = np.zeros(ncols, dtype=np.float64)
        qbin_ns = np.zeros(ncols, dtype=np.float64)
        for k, v in qd.items():
            if k < ncols:
                qvec[k] = v
                if k not in SILOXANE:
                    qbin_ns[k] = 1.0
        q_norm = math.sqrt(float(np.dot(qvec, qvec)))
        if q_norm > 0:
            dots = W.dot(qvec)
            q_inter_sq = W_bin.dot(qvec * qvec)
            nns_arr = W_ns.dot(qbin_ns)
            valid = (row_norms > 0) & (dots > 0)
            cf_arr = np.zeros(len(library_rows), dtype=np.float64)
            cr_arr = np.zeros(len(library_rows), dtype=np.float64)
            cf_arr[valid] = dots[valid] / (q_norm * row_norms[valid])
            inter_norms = np.sqrt(np.maximum(q_inter_sq, 0.0))
            rev_ok = valid & (inter_norms > 0)
            cr_arr[rev_ok] = dots[rev_ok] / (inter_norms[rev_ok] * row_norms[rev_ok])
            spec_arr = cfg.w_fwd * cf_arr + cfg.w_rev * cr_arr
            # Apply vectorized RI/MP gate on nonzero hits, only build full Candidate objects for top hits
            nz_idx = np.flatnonzero(valid)
            top_pre = nz_idx[np.argsort(-spec_arr[nz_idx])[:max(120, top_n * 20)]] if len(nz_idx) > 120 else nz_idx
            # Union with exact-M+ FAME candidates when fame_series_mode or fames_mp_boost enabled
            if (cfg.fames_mp_boost or cfg.fame_series_mode) and q_mp >= 100 and len(nz_idx) > 120:
                mp_mask = np.array([
                    bool(library_rows[idx].get("exactmass") and abs(float(library_rows[idx]["exactmass"]) - q_mp) <= 1.0)
                    for idx in nz_idx
                ])
                if mp_mask.any():
                    top_pre = np.unique(np.concatenate([top_pre, nz_idx[mp_mask]]))
            # Entropy helper over top shortlist
            q_vals = np.array(list(qd.values()), dtype=float)
            qp = q_vals / (q_vals.sum() or 1.0)
            eq = float(-(qp * np.log(qp + 1e-12)).sum()) if len(qp) else 0.0
            for idx in top_pre:
                row = library_rows[int(idx)]
                cf = float(cf_arr[idx]); cr = float(cr_arr[idx]); nns = int(round(nns_arr[idx]))
                spec = float(spec_arr[idx])
                pen, pen_reason = ri_penalty(ri_query, row.get("ri_consensus"), row.get("ri_scale", "none"), ri_calibrated,
                                             ri_filter_mode=getattr(cfg, "ri_filter_mode", "hard"))
                if pen_reason == "ri_hard_reject":
                    continue  # SPEC 4.3 hard pre-filter: |delta_RI|>50 rejected (unless soft mode)
                has_mp = False; bonus = 0.0
                em = row.get("exactmass")
                is_fame_ctx = cfg.fames_mp_boost or (cfg.fame_series_mode and len(qmz2) <= 12 and 74 in qbins and 87 in qbins)
                if is_fame_ctx and em and q_mp >= 100:
                    off, ln = int(offsets[row["id"]][0]), int(offsets[row["id"]][1])
                    rmz = lib_mz[off:off+ln]
                    if abs(float(em) - q_mp) <= 1.0:
                        has_mp = True; bonus = 0.15
                    elif float(em) < q_mp - 2.0 and int(round(q_mp)) in set(int(round(float(x))) for x in rmz):
                        bonus = 0.0
                    elif float(em) < q_mp - 14.0:
                        bonus = -0.25
                fin = max(0.0, min(1.0, spec - pen + bonus))
                sparse_ok = bool(is_fame_ctx and len(qmz2) <= 12 and has_mp and 74 in qbins and 87 in qbins and nns >= 4
                                 and ("fame" in row["name"].lower() or "methyl" in row["name"].lower()
                                      or "oate" in row["name"].lower() or "ester" in row["name"].lower()))
                r_vec_nz = W[int(idx)].data
                rp = r_vec_nz / (r_vec_nz.sum() or 1.0) if len(r_vec_nz) else r_vec_nz
                er = float(-(rp * np.log(rp + 1e-12)).sum()) if len(rp) else 0.0
                ent_sim = 1.0 - abs(eq - er) / max(eq, er, 1e-9) if max(eq, er) > 0 else 0.0
                c = Candidate(name=row["name"], inchikey=row.get("inchikey", ""), key14=row.get("key14", "") or (row.get("inchikey", "")[:14]),
                              formula=row.get("formula", ""), cos_fwd=cf, cos_rev=cr, spec_score=spec,
                              final_score=float(fin), ri_penalty=float(pen), n_non_siloxane_matched=nns,
                              entropy_sim=float(ent_sim), ri_ref=row.get("ri_consensus"),
                              source_file=row.get("source_file", ""), exactmass=row.get("exactmass"),
                              has_mp=has_mp, mp_bonus=float(bonus), sparse_ok=sparse_ok)
                cands.append(c)
    # blocklist at match boundary
    cands=[c for c in cands if not is_blocked(c.name)]
    # dedup by key14 keep best final_score
    best={}
    for c in cands:
        k=c.key14 or c.name.lower()
        # FAME exception for bl biphenyl isomer: key14 distinct already
        if k not in best or c.final_score>best[k].final_score: best[k]=c
    ranked=sorted(best.values(), key=lambda c:-c.final_score)
    top3=ranked[:top_n]
    margin = (ranked[0].final_score-ranked[1].final_score) if len(ranked)>=2 else 1.0
    ambiguous = bool(margin < cfg.margin_thr) if ranked else False
    if ranked: ranked[0].ambiguous=ambiguous  # type: ignore
    top = ranked[0] if ranked else None
    msi, reason = assign_msi(top, cfg, ri_query, ri_calibrated, provenance)
    # Margin downgrade: EXCHANGE SPEC L2 requires margin>=0.05 else L3 (or MSI-2-ambiguous tag). Workspace SPEC: downgrade to L3.
    # Apply workspace (stricter file on disk): if msi==2 and ambiguous -> 3 unless RI separates >=20.
    if msi==2 and ambiguous and top is not None and len(ranked)>=2:
        ri_sep = False
        if ri_calibrated and top.ri_ref is not None and ranked[1].ri_ref is not None and ri_query is not None:
            ri_sep = abs(float(ri_query)-float(ranked[1].ri_ref)) - abs(float(ri_query)-float(top.ri_ref)) >= 20
        # sparse-FAME: exact-M+ top1 vs non-M+ top2 separates by molecular weight, not RI
        mp_sep = bool(getattr(top, "sparse_ok", False) and not getattr(ranked[1], "has_mp", False))
        if not ri_sep and not mp_sep: msi=3
    out = {"top3":[{"name":c.name,"inchikey":c.inchikey,"key14":c.key14,"formula":c.formula,
                    "cos_fwd":c.cos_fwd,"cos_rev":c.cos_rev,"spec_score":c.spec_score,
                    "final_score":c.final_score,"score":c.final_score,"ri_penalty":c.ri_penalty,
                    "exactmass":c.exactmass,"source_file":c.source_file,"has_mp":c.has_mp,"mp_bonus":c.mp_bonus,"sparse_ok":c.sparse_ok,
                    "n_non_siloxane_matched":c.n_non_siloxane_matched,"entropy_sim":c.entropy_sim} for c in top3],
           "ambiguous": ambiguous, "margin": float(margin),
           "ambiguous_candidates":[c.name for c in top3[:2]] if ambiguous else []}
    if top is None or msi==4:
        out.update({"compound_name":"Unidentified","compound_class":"unknown","msi_level":4,
                    "abstain_reason":reason or "below_threshold",
                    "cos_fwd": top.cos_fwd if top else None,"cos_rev": top.cos_rev if top else None,
                    "spec_score": top.spec_score if top else None,"final_score": top.final_score if top else None,
                    "inchikey": top.inchikey if top else "", "formula": top.formula if top else ""})
    elif msi==3:
        out.update({"compound_name":top.name,"compound_class":"putative_class","msi_level":3,
                    "abstain_reason":None,"cos_fwd":top.cos_fwd,"cos_rev":top.cos_rev,
                    "spec_score":top.spec_score,"final_score":top.final_score,"inchikey":top.inchikey,"formula":top.formula,
                    "mixed_candidate": bool(getattr(top,"ambiguous",False))})
    else:
        out.update({"compound_name":top.name,"compound_class":"annotated","msi_level":msi,
                    "abstain_reason":None,"cos_fwd":top.cos_fwd,"cos_rev":top.cos_rev,
                    "spec_score":top.spec_score,"final_score":top.final_score,"inchikey":top.inchikey,"formula":top.formula})
    return out
