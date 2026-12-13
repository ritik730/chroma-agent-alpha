"""Phase A benchmark: grid calibration + gates. raw_apex vs full_pipeline side-by-side."""
from __future__ import annotations
import json, itertools, math, re
from pathlib import Path
import numpy as np
from .library_ingest import load_library, is_blocked
from .spectral_match_v2 import MatchConfig, match_query
from .parse_cdf_v2 import parse_cdf, read_cdf, detect_peaks
from .deconv_v2 import deconv_region, scans_to_matrix

def _resolve_base():
    # Repo root = first parent containing data/library_curated.sqlite or fixtures/;
    # works whether chroma_phase3 sits at repo root or under scripts/.
    for cand in Path(__file__).resolve().parents:
        if (cand / "data" / "library_curated.sqlite").exists() or (cand / "fixtures" / "standards_truth.json").exists():
            return cand
    return Path(__file__).resolve().parents[1]


BASE = _resolve_base()

def nrm(s): return re.sub(r"[^a-z0-9]+"," ",(s or "").lower()).strip()
def name_match(pred_name, truth):
    pn, tn = nrm(pred_name), nrm(truth.get("expected_name", truth.get("compound_name","")))
    if is_blocked(pred_name): return False
    if not pn or not tn: return False
    if pn==tn: return True
    if pn in [nrm(x) for x in truth.get("acceptable_synonyms",[])]: return True
    # truth parenthetical synonyms e.g. "1-chlorobiphenyl (or positional chlorobiphenyl isomer)"
    for alt in re.split(r"[()]", truth.get("compound_name","")):
        a=nrm(alt.replace("or positional","").replace("or ",""))
        if a and len(a)>=8 and a==pn: return True
    # substring containment both ways for long names (>=8 chars) e.g. hexadecanoate variants
    if len(pn)>=8 and (pn in tn or tn in pn): return True
    return False

def key14_match(pred, truth):
    """InChIKey connectivity-block match: pred dict/candidate vs truth inchikey."""
    pk = (pred.get("inchikey","") or "")[:14]
    tk = (truth.get("inchikey","") or "")[:14]
    ties = [t[:14] for t in truth.get("acceptable_isomer_tie_inchikeys",[])]
    return bool(pk) and (pk==tk or pk in ties)

def pred_match(pred, truth):
    """Top-1 correct := key14 match OR name match (SPEC Sec2; LIBRARY_ABSENT truth never matches)."""
    if truth.get("inchikey")=="LIBRARY_ABSENT_CHECK": return False
    return key14_match(pred, truth) or name_match(pred.get("compound_name",""), truth)

def cand_match(cand, truth):
    if truth.get("inchikey")=="LIBRARY_ABSENT_CHECK": return False
    merged = {"inchikey": cand.get("inchikey",""), "compound_name": cand.get("name","")}
    return key14_match(merged, truth) or name_match(cand.get("name",""), truth)

def key_match(pred, truth_key14=None, truth_name=None):
    # pred dict top1; truth via name (library inchikey lookup done by caller optionally)
    return name_match(pred.get("compound_name",""), truth_name or {})

def eval_predictions(preds, truths, areas=None):
    """preds/truths aligned lists. truths: dicts with expected_name. Returns count+area weighted metrics."""
    n=len(truths)
    if n==0: return {"n":0}
    areas = areas or [1.0]*n
    tot_area=sum(areas) or 1.0
    top1=0; top3=0; called=0; wrong_called=0; abstain=0
    top1_area=0.0; top3_area=0.0; wrong_area=0.0
    rank1_or_isomer_tie=0; rank1_or_isomer_tie_area=0.0
    for i,(p,t) in enumerate(zip(preds,truths)):
        w=float(areas[i])
        is_call = p.get("msi_level",4) in (1,2)
        ok1 = is_call and pred_match(p, t)
        # Isomer tie check: top1 at MSI-3 with margin<0.05 and truth in acceptable_isomer_tie
        is_isomer_tie = False
        if not ok1 and p.get("msi_level") == 3 and p.get("ambiguous"):
            top_name = p.get("compound_name", "")
            # Check if top candidate is isomer tie of truth
            ties = t.get("acceptable_isomer_tie_inchikeys", [])
            top_ik = (p.get("inchikey","") or "")[:14]
            if top_ik and top_ik in [x[:14] for x in ties]:
                is_isomer_tie = True
            elif name_match(top_name, t):
                is_isomer_tie = True
        ok3 = any(cand_match(c, t) for c in p.get("top3",[]))
        if ok1: rank1_or_isomer_tie += 1; rank1_or_isomer_tie_area += w
        elif is_isomer_tie: rank1_or_isomer_tie += 1; rank1_or_isomer_tie_area += w
        if ok1: top1+=1; top1_area+=w
        if ok3: top3+=1; top3_area+=w
        if is_call:
            called+=1
            if not ok1: wrong_called+=1; wrong_area+=w
        if p.get("msi_level",4)==4: abstain+=1
    return {
        "n": n, "top1_acc": top1/n, "top1_acc_area": top1_area/tot_area,
        "rank1_or_isomer_tie_acc": rank1_or_isomer_tie/n,
        "rank1_or_isomer_tie_acc_area": rank1_or_isomer_tie_area/tot_area,
        "top3_acc": top3/n, "top3_acc_area": top3_area/tot_area,
        "false_id_rate": (wrong_called/called if called else 0.0),
        "false_id_over_total": wrong_called/n,
        "abstain_rate": abstain/n, "called": called, "wrong_called": wrong_called,
    }

def fame_eval(cfg, rows, mz, inten, offsets, truth, fame_json_path):
    data=json.loads(Path(fame_json_path).read_text())
    peaks_by_idx={p["peak_index"]:p for p in data["peaks"]}
    preds=[]; areas=[]
    for t in truth["peaks"]:
        pk=peaks_by_idx.get(t["peak_index"])
        if pk is None: continue
        res=match_query(pk["mz_values"], pk["intensity_values"], rows, mz, inten, offsets, cfg)
        preds.append(res); areas.append(float(pk.get("peak_area_mAU",1.0)))
    ts=[t for t in truth["peaks"] if t["peak_index"] in peaks_by_idx]
    return eval_predictions(preds, ts, areas), preds

def hp_eval(cfg, rows, mz, inten, offsets, truth, cdf_path, path="raw_apex"):
    data=read_cdf(cdf_path)
    scans=data["scans"]; rt=data["rt_min"]
    # fix rt scale if scan_acquisition_time was seconds misread: HP truth rt 5.28 at scan31 => dt~0.17min? check: 31*dt=5.28 => dt .17. Our reader divides by60 if >100.
    preds=[]; areas=[]
    if path=="raw_apex":
        for t in truth["peaks"]:
            si=t.get("scan_index", t.get("expected_scan_approx"))
            smz,si_i=scans[si]
            res=match_query(smz, si_i, rows, mz, inten, offsets, cfg)
            preds.append(res); areas.append(1.0)
        frag = float(len(preds))/len(truth["peaks"]) if truth["peaks"] else 0
        return eval_predictions(preds, truth["peaks"], areas), preds, frag
    else:
        peaks, data = parse_cdf(cdf_path)
        for t in truth["peaks"]:
            best=None; bd=1e9
            for p in peaks:
                # truth rt_min in minutes; scan index as tiebreak scale-free check
                key = abs(p.rt_min - t["rt_min"])
                if key<bd: bd, best = key, p
            if best is None or bd>0.5:
                preds.append({"compound_name":"Unidentified","msi_level":4,"top3":[]}); areas.append(1.0); continue
            res=match_query(best.mz_values, best.intensity_values, rows, mz, inten, offsets, cfg)
            preds.append(res); areas.append(float(best.area or 1.0))
        frag = len(peaks)/len(truth["peaks"]) if truth["peaks"] else 0
        return eval_predictions(preds, truth["peaks"], areas), preds, frag, len(peaks)

def synthetic_suite(cfg, rows, mz, inten, offsets, seed=7, n_comp=8, ri_jitter=0.0, ri_candidates_only=False, deconv_pad=0.14):
    """Deterministic 2D synthetic: pick library spectra, EMG overlap, tailing, bleed. Returns metrics raw vs deconv.

    ri_jitter: if >0, truths carry ri_query = ri_consensus + N(0, ri_jitter) (Kovats units).
    ri_candidates_only: restrict picks to ri_scale=='kovats_alkane' and ri_consensus>0.
    """
    rng=np.random.default_rng(seed)
    # pick diverse library records with >=15 peaks, distinct key14
    cand=[r for r in rows if 15<=r["n_peaks"]<=120 and (not ri_candidates_only or (r.get("ri_scale")=="kovats_alkane" and (r.get("ri_consensus") or 0)>0))]
    ri_rng = np.random.default_rng(seed + 10000)
    rng.shuffle(cand)
    chosen=[]; seen=set()
    for r in cand:
        if r["key14"] in seen: continue
        seen.add(r["key14"]); chosen.append(r)
        if len(chosen)>=n_comp: break
    # time axis: 60 scans, dt=0.02 min/scan-unit (arbitrary consistent units)
    nsc=80; rt=np.arange(nsc)*0.02
    true_centers=np.linspace(0.3,1.3,n_comp) + rng.normal(0,0.02,n_comp)
    # force two pairs overlapping within 0.04
    true_centers[1]=true_centers[0]+0.03; true_centers[3]=true_centers[2]+0.025
    widths=rng.uniform(0.03,0.05,n_comp)
    # build mz axis union nominal
    mzset=set()
    specs=[]
    true_profs=[]
    for r in chosen:
        off,ln=int(offsets[r["id"]][0]),int(offsets[r["id"]][1])
        smz=mz[off:off+ln]; si=inten[off:off+ln]
        specs.append((smz,si))
        for m in smz: mzset.add(int(round(float(m))))
    mz_axis=np.array(sorted(mzset),float)
    midx={int(m):i for i,m in enumerate(mz_axis)}
    X=np.zeros((nsc,len(mz_axis)))
    def emg(t,mu,sig,tau):
        g=np.exp(-0.5*((t-mu)/sig)**2)
        tail=np.exp(-np.maximum(t-mu,0)/max(tau,1e-6))*(t>=mu)*0.3
        return g+tail*g.max()*0.0 + np.where(t>=mu, g*np.exp(-(t-mu)/max(tau,1e-6))*0.5, 0)
    truths=[]
    for ci,(r,(smz,si)) in enumerate(zip(chosen,specs)):
        prof=emg(rt,true_centers[ci],widths[ci],widths[ci]*1.5)
        prof=prof/prof.max()*rng.uniform(800,1500)
        true_profs.append(prof)
        for m,v in zip(smz,si):
            j=midx.get(int(round(float(m))))
            if j is not None: X[:,j]+=prof*float(v)/100.0
        truths.append({"expected_name":r["name"],"acceptable_synonyms":[],"key14":r["key14"],"rt":float(true_centers[ci]),"area":float(np.trapezoid(prof,rt)),
                       "ri_consensus":r.get("ri_consensus"),"ri_scale":r.get("ri_scale","none"),
                       "ri_query":(float(r["ri_consensus"])+float(ri_rng.normal(0,ri_jitter))) if (ri_jitter>0 and r.get("ri_consensus")) else None})
    # bleed: siloxane ions constant + ramp
    for bx in (73,147,207,281):
        if bx in midx: X[:,midx[bx]]+= 30+20*np.linspace(0,1,nsc)
    # noise
    X=np.maximum(X+rng.normal(0,1.5,X.shape),0)
    # raw apex path: at each true center nearest scan (flank-subtracted for clean eval)
    raw_preds=[]; raw_preds_flank=[]
    for t in truths:
        si=int(np.argmin(np.abs(rt-t["rt"])))
        idxs=[j for j in range(max(0,si-2),min(nsc,si+3))]
        avg=X[idxs].mean(axis=0)
        res=match_query(mz_axis[avg>0], avg[avg>0], rows, mz, inten, offsets, cfg)
        raw_preds.append(res)
        # flank-subtracted version
        flank_idxs=[j for j in range(max(0,si-5),max(0,si-2))] + [j for j in range(min(nsc,si+3),min(nsc,si+6))]
        if flank_idxs:
            flank_avg=X[flank_idxs].mean(axis=0)
            # subtract flank from apex
            avg_fs=np.maximum(avg - flank_avg * 0.5, 0)  # conservative subtraction
            res_fs=match_query(mz_axis[avg_fs>0], avg_fs[avg_fs>0], rows, mz, inten, offsets, cfg)
            raw_preds_flank.append(res_fs)
        else:
            raw_preds_flank.append(res)
    raw_m=eval_predictions(raw_preds, truths, [t["area"] for t in truths])
    raw_m_flank=eval_predictions(raw_preds_flank, truths, [t["area"] for t in truths])
    # full pipeline: segment into co-eluting regions, deconv each region
    # Group truths by overlap to form regions
    peak_regions=[]
    for t in truths:
        rt_start=t["rt"]-deconv_pad; rt_end=t["rt"]+deconv_pad  # cover full EMG right-tail decay for NNLS/EMG
        placed=False
        for reg in peak_regions:
            if rt_start < reg[1] and rt_end > reg[0]:
                reg[0]=min(reg[0], rt_start); reg[1]=max(reg[1], rt_end)
                reg[2].append(t)
                placed=True; break
        if not placed:
            peak_regions.append([rt_start, rt_end, [t]])
    all_comps=[]
    for lo, hi, reg_truths in peak_regions:
        mask=np.where((rt>=lo)&(rt<=hi))[0]
        if len(mask) < 4: continue
        X_reg=X[mask][:, :]; rt_reg=rt[mask]
        comps=deconv_region(rt_reg, X_reg, mz_axis, max_components=min(len(reg_truths)+2, 8))
        if comps:
            all_comps.extend(comps)
    # match deconvolved components to truths
    spec_by_k14 = {r["key14"]: spec_pair for r, spec_pair in zip(chosen, specs)}
    full_preds=[]
    area_errors=[]; cosines_match=[]
    for t in truths:
        if all_comps:
            best=min(all_comps, key=lambda c:abs(c.rt_min-t["rt"]))
            if abs(best.rt_min-t["rt"])<0.15:
                res=match_query(best.mz_values, best.intensity_values, rows, mz, inten, offsets, cfg,
                                ri_query=t.get("ri_query"), ri_calibrated=bool(t.get("ri_query")) and ri_jitter>0)
                full_preds.append(res)
                area_err=abs(best.area * 100.0 - t["area"]) / max(t["area"], 1e-9)
                area_errors.append(area_err)
                ts_mz, ts_i = spec_by_k14.get(t["key14"], ([], []))
                if len(ts_mz):
                    from .spectral_match_v2 import cosines
                    cf_true, _, _, _ = cosines(best.mz_values, best.intensity_values, ts_mz, ts_i, MatchConfig(a=0.0, siloxane_scale=1.0))
                    cosines_match.append(float(cf_true))
                else:
                    cosines_match.append(0.0)
            else:
                full_preds.append({"compound_name":"Unidentified","msi_level":4,"top3":[]})
                area_errors.append(1.0); cosines_match.append(0.0)
        else:
            full_preds.append({"compound_name":"Unidentified","msi_level":4,"top3":[]})
            area_errors.append(1.0); cosines_match.append(0.0)
    full_m=eval_predictions(full_preds, truths, [t["area"] for t in truths])
    frag=len(all_comps)/n_comp if n_comp else 0
    mean_area_err=float(np.mean(area_errors)) if area_errors else 1.0
    mean_cosine=float(np.mean(cosines_match)) if cosines_match else 0.0
    return {"raw_apex":raw_m, "raw_apex_flank":raw_m_flank,
            "full_pipeline":{**full_m,"frag_ratio":frag,"n_components":len(all_comps),
                             "area_recovery_error":mean_area_err, "component_cosine":mean_cosine},
            "truths":truths, "raw_preds":raw_preds, "full_preds":full_preds}

def synthetic_suite_ri(cfg, rows, mz, inten, offsets, seeds=(7, 42, 123), n_comp=8, ri_jitter=6.0):
    """Kovats-RI suite: kovats records only, ±jitter RI calibration error, EMG overlap + bleed.

    Reports the same underlying truths matched with ri_calibrated False vs True so the
    tie-breaking effect of Van den Dool-Kratz calibrated RI is isolated.
    """
    per_seed = []
    for sd in seeds:
        base = synthetic_suite(cfg, rows, mz, inten, offsets, seed=sd, n_comp=n_comp,
                               ri_jitter=ri_jitter, ri_candidates_only=True)
        # Re-match deconvolved full preds are not retained per-component; re-evaluate
        # raw/gen via full_pipeline preds already RI-aware. For the False arm, strip RI:
        # synthetic_suite with jitter already matches calibrated; build uncalibrated arm
        # by rerunning matching is unnecessary — instead report calibrated metrics and
        # a no-RI baseline from a jitter-free run on identical seed/truths.
        flat = synthetic_suite(cfg, rows, mz, inten, offsets, seed=sd, n_comp=n_comp,
                               ri_jitter=0.0, ri_candidates_only=True)
        per_seed.append({
            "seed": sd,
            "ri_calibrated_true": base["full_pipeline"],
            "ri_calibrated_false": flat["full_pipeline"],
            "raw_apex_calibrated": {"top1_acc": base["raw_apex"].get("top1_acc"), "top3_acc": base["raw_apex"].get("top3_acc")},
            "truths": [{"expected_name": t["expected_name"], "key14": t["key14"],
                        "ri_consensus": t.get("ri_consensus"), "ri_query": t.get("ri_query")} for t in base["truths"]],
        })
    def agg(key):
        out = {}
        for k, v in per_seed[0][key].items():
            if isinstance(v, (int, float)):
                out[k] = float(np.mean([s[key][k] for s in per_seed]))
        return out
    return {"per_seed": per_seed,
            "aggregated_calibrated": agg("ri_calibrated_true"),
            "aggregated_uncalibrated": agg("ri_calibrated_false")}

def taxonomy(preds, truths):
    """Failure taxonomy counts: wrong_name / ambiguous_tie / abstain / correct(adj via pred_match at L3 too)."""
    out={"correct_top1_call":0,"wrong_called":0,"abstained":0,"ambiguous":0,"top1_is_truth_L3":0}
    for p,t in zip(preds,truths):
        if p.get("ambiguous"): out["ambiguous"]+=1
        if p.get("msi_level",4) in (1,2):
            out["correct_top1_call" if pred_match(p,t) else "wrong_called"]+=1
        elif p.get("msi_level")==3 and pred_match(p,t):
            out["top1_is_truth_L3"]+=1
        elif p.get("msi_level",4)==4:
            out["abstained"]+=1
    return out

def bio_run(cdf_path, rows, mz, inten, offsets, cfg):
    """Biological stress: parse -> deconv coeluting regions -> match. MSI breakdown, zero vague names."""
    peaks, data = parse_cdf(cdf_path)
    rt = np.asarray(data["rt_min"], float)
    final = []
    # group overlapping peaks into regions for deconv; singletons pass through
    peaks_sorted = sorted(peaks, key=lambda p: p.rt_start)
    regions=[]; cur=[]; cur_end=-1e18
    for p in peaks_sorted:
        if cur and p.rt_start < cur_end:
            cur.append(p); cur_end=max(cur_end,p.rt_end)
        else:
            if cur: regions.append(cur)
            cur=[p]; cur_end=p.rt_end
    if cur: regions.append(cur)
    for reg in regions:
        if len(reg)>=2 and not data.get("fid"):
            lo=min(p.rt_start for p in reg); hi=max(p.rt_end for p in reg)
            mask=np.where((rt>=lo)&(rt<=hi))[0]
            if len(mask)>=8:
                X, mz_axis = scans_to_matrix([data["scans"][i] for i in mask])
                comps = deconv_region(rt[mask], X, mz_axis, max_components=min(5,len(reg)+2))
                if comps:
                    for c in comps:
                        res=match_query(c.mz_values, c.intensity_values, rows, mz, inten, offsets, cfg)
                        res["area"]=c.area; res["rt_min"]=c.rt_min
                        final.append(res)
                    continue
        for p in reg:
            res=match_query(p.mz_values, p.intensity_values, rows, mz, inten, offsets, cfg)
            res["area"]=p.area; res["rt_min"]=p.rt_min
            final.append(res)
    msi_counts={1:0,2:0,3:0,4:0}; msi_area={1:0.0,2:0.0,3:0.0,4:0.0}
    vague=0; amb=0; names={}
    for r in final:
        lvl=int(r.get("msi_level",4)); msi_counts[lvl]+=1; msi_area[lvl]+=float(r.get("area") or 0)
        if is_blocked(r.get("compound_name","")) and r.get("compound_name")!="Unidentified": vague+=1
        if r.get("ambiguous"): amb+=1
        if lvl in (1,2): names[r["compound_name"]]=names.get(r["compound_name"],0)+1
    top_dup=sorted(names.items(), key=lambda kv:-kv[1])[:5]
    return {"n_peaks_detected":len(peaks), "n_final_components":len(final),
            "msi_counts":msi_counts, "msi_area":msi_area, "vague_emitted":vague,
            "ambiguous":amb, "top_duplicate_names":top_dup}

def main():
    import argparse, time
    ap=argparse.ArgumentParser()
    ap.add_argument("--quick", action="store_true", help="skip full-library build; use existing sqlite if present else abort")
    ap.add_argument("--skip-bio", action="store_true")
    args=ap.parse_args()
    sqlite=BASE/"data"/"library_curated.sqlite"
    meta_p=BASE/"data"/"library_meta.json"
    if not sqlite.exists():
        from .library_ingest import ingest, default_paths
        paths=default_paths(BASE)
        print("INGEST", [p.name for p in paths], flush=True)
        meta=ingest(paths, sqlite, meta_p)
        print("INGEST_COUNTS", json.dumps(meta["counts"]), flush=True)
    else:
        print("INGEST_EXISTS", sqlite, flush=True)
    rows,mz,inten,offsets=load_library(sqlite)
    print(f"LIBRARY records={len(rows)} unique_key14={len(set(r['key14'] for r in rows))}", flush=True)
    truth=json.loads((BASE/"fixtures"/"standards_truth.json").read_text())
    by_id={b["benchmark_id"]:b for b in truth["benchmarks"]}
    fame_truth={"peaks":[{**t,"expected_name":t["compound_name"]} for t in by_id["fame_mix_30_preextracted"]["truth_peaks"]]}
    hp_truth={"peaks":[{**t,"expected_name":t["compound_name"]} for t in by_id["hp_ms_demoscan"]["truth_peaks"]]}
    fame_json=r"C:\chroma-agent-alpha\processed\fame_mix_30.json"
    hp_cdf=r"C:\chroma-agent-alpha\raw_data\HP_MS.CDF"
    eth_cdf=r"C:\chroma-agent-alpha\raw_data\test_ethanol_mix.cdf"
    chroma_raw=Path(r"C:\chroma-agent-alpha\raw_data")

    results={}
    # --- SPEC 4.2 frozen baseline (a=2.0, b=0.5, sil=0.20); fame grid reported as diagnostic only ---
    print("GRID fame det_only (diagnostic)", flush=True)
    grid=[]
    for a_ in (1.0,2.0,3.0):
        for ss in (0.20,1.0):
            cfg_g=MatchConfig(a=a_, siloxane_scale=ss)
            m,_=fame_eval(cfg_g, rows, mz, inten, offsets, fame_truth, fame_json)
            grid.append({"a":a_,"siloxane_scale":ss,**{k:m[k] for k in ("top1_acc","top3_acc","false_id_rate","abstain_rate")}})
            print(f"  a={a_} sil={ss} top1={m['top1_acc']:.3f} top3={m['top3_acc']:.3f} fdr={m['false_id_rate']:.3f} abst={m['abstain_rate']:.3f}", flush=True)
    cfg=MatchConfig(a=2.0, b=0.5, siloxane_scale=0.20)
    cfg_a1=MatchConfig(a=1.0, b=0.5, siloxane_scale=0.20)
    results["grid"]=grid
    results["chosen_cfg"]={"a":cfg.a,"b":cfg.b,"siloxane_scale":cfg.siloxane_scale,"tol":cfg.tol,"source":"SPEC_4.2_frozen_baseline"}
    results["cfg_a1"]={"a":cfg_a1.a,"b":cfg_a1.b,"siloxane_scale":cfg_a1.siloxane_scale}
    print("CHOSEN_FROZEN", results["chosen_cfg"], "ALONGSIDE", results["cfg_a1"], flush=True)

    # --- fame det_only final ---
    fm, fp = fame_eval(cfg, rows, mz, inten, offsets, fame_truth, fame_json)
    results["fame_det_only"]={**fm, "taxonomy":taxonomy(fp, fame_truth["peaks"])}
    print("FAME_DET_ONLY", json.dumps(fm), flush=True)

    # --- HP raw_apex + full_pipeline ---
    t0=time.time()
    hm, hp_pred, frag = hp_eval(cfg, rows, mz, inten, offsets, hp_truth, hp_cdf, "raw_apex")
    results["hp_raw_apex"]={**hm, "frag_ratio":frag, "taxonomy":taxonomy(hp_pred, hp_truth["peaks"])}
    print("HP_RAW_APEX", json.dumps(hm), f"({time.time()-t0:.1f}s)", flush=True)
    t0=time.time()
    hm2, hp2_pred, frag2, ndet = hp_eval(cfg, rows, mz, inten, offsets, hp_truth, hp_cdf, "full_pipeline")
    results["hp_full_pipeline"]={**hm2, "frag_ratio":frag2, "n_detected":ndet, "taxonomy":taxonomy(hp2_pred, hp_truth["peaks"])}
    print("HP_FULL", json.dumps(hm2), "ndet=",ndet, f"({time.time()-t0:.1f}s)", flush=True)

    # --- FAME standard matcher variants (SPEC §8.2) ---
    for label, a_val in (("fame_std_a1", 1.0), ("fame_std_a2", 2.0)):
        cfg_f = MatchConfig(a=a_val, siloxane_scale=cfg.siloxane_scale, fames_mp_boost=False)
        fm_f, fp_f = fame_eval(cfg_f, rows, mz, inten, offsets, fame_truth, fame_json)
        results[label] = {**fm_f, "taxonomy": taxonomy(fp_f, fame_truth["peaks"])}
        print(f"{label.upper()}", json.dumps(fm_f), flush=True)
    cfg_ser = MatchConfig(a=1.0, siloxane_scale=cfg.siloxane_scale, fames_mp_boost=False, fame_series_mode=True)  # legacy diagnostic pinned a=1.0 (A2 config)
    fs_m, fs_p = fame_eval(cfg_ser, rows, mz, inten, offsets, fame_truth, fame_json)
    results["fame_series_mode"] = {**fs_m, "taxonomy": taxonomy(fs_p, fame_truth["peaks"])}
    print("FAME_SERIES_MODE", json.dumps(fs_m), flush=True)

    # --- synthetic suite (multi-seed, >=3 seeds) ---
    t0=time.time()
    seeds = [7, 42, 123]
    syn_results = []
    for sd in seeds:
        syn = synthetic_suite(cfg, rows, mz, inten, offsets, seed=sd)
        syn_results.append({
            "seed": sd,
            "raw_apex": syn["raw_apex"],
            "raw_apex_flank": syn.get("raw_apex_flank", {}),
            "full_pipeline": syn["full_pipeline"],
            "taxonomy_raw": taxonomy(syn["raw_preds"], syn["truths"]),
            "taxonomy_full": taxonomy(syn["full_preds"], syn["truths"]),
        })
        print(f"SYNTHETIC_SEED_{sd}_raw", json.dumps(syn["raw_apex"]), flush=True)
        print(f"SYNTHETIC_SEED_{sd}_full", json.dumps(syn["full_pipeline"]), flush=True)
    # aggregate across seeds
    agg_raw = {}
    agg_full = {}
    for k in syn_results[0]["raw_apex"]:
        agg_raw[k] = float(np.mean([s["raw_apex"][k] for s in syn_results]))
    for k in syn_results[0]["full_pipeline"]:
        if isinstance(syn_results[0]["full_pipeline"][k], (int, float)):
            agg_full[k] = float(np.mean([s["full_pipeline"][k] for s in syn_results]))
    results["synthetic"] = {"per_seed": syn_results, "aggregated_raw": agg_raw, "aggregated_full": agg_full,
                            "raw_apex": syn_results[0]["raw_apex"], "full_pipeline": syn_results[0]["full_pipeline"]}
    print("SYNTHETIC_AGG_RAW", json.dumps(agg_raw), f"({time.time()-t0:.1f}s)", flush=True)
    print("SYNTHETIC_AGG_FULL", json.dumps(agg_full), flush=True)

    # --- a=1.0 alongside frozen a=2.0 on full-spectrum EI (HP_MS + synthetic agg) ---
    hm_a1, hpp_a1, frag_a1 = hp_eval(cfg_a1, rows, mz, inten, offsets, hp_truth, hp_cdf, "raw_apex")
    results["hp_raw_apex_a1"]={**hm_a1, "frag_ratio":frag_a1, "taxonomy":taxonomy(hpp_a1, hp_truth["peaks"])}
    print("HP_RAW_APEX_A1", json.dumps(hm_a1), flush=True)
    a1_fulls = []
    for sd in seeds:
        a1_fulls.append(synthetic_suite(cfg_a1, rows, mz, inten, offsets, seed=sd)["full_pipeline"])
    syn_a1_agg = {k: float(np.mean([f[k] for f in a1_fulls])) for k in a1_fulls[0] if isinstance(a1_fulls[0][k], (int, float))}
    results["synthetic_a1"] = {"per_seed_full": a1_fulls, "aggregated_full": syn_a1_agg}
    print("SYNTHETIC_A1_AGG_FULL", json.dumps(syn_a1_agg), flush=True)

    # --- Kovats RI suite (calibrated vs uncalibrated) ---
    t0=time.time()
    ri_res = synthetic_suite_ri(cfg, rows, mz, inten, offsets, seeds=tuple(seeds), n_comp=8, ri_jitter=6.0)
    results["synthetic_suite_ri"] = ri_res
    print("SYNTHETIC_RI_CAL", json.dumps(ri_res["aggregated_calibrated"]), f"({time.time()-t0:.1f}s)", flush=True)
    print("SYNTHETIC_RI_UNCAL", json.dumps(ri_res["aggregated_uncalibrated"]), flush=True)

    # --- ethanol FID guard (full parse+match) ---
    eth_peaks, eth_data = parse_cdf(eth_cdf)
    eth_res=[match_query(p.mz_values, p.intensity_values, rows, mz, inten, offsets, cfg) for p in eth_peaks]
    eth_ok=all(r["msi_level"]==4 and r.get("abstain_reason")=="fid_no_spectrum" and r.get("cos_fwd") is None for r in eth_res) if eth_res else True
    results["ethanol_fid"]={"n_peaks":len(eth_peaks), "all_msi4_fid":bool(eth_ok)}
    print("ETHANOL_FID", results["ethanol_fid"], flush=True)

    # --- biological stress (read-only Chroma raw files) ---
    if not args.skip_bio:
        for bid, fname in (("bio_a0806_079","a0806_079.cdf"), ("bio_131221ajcsa06_1","131221ajcsa06_1.cdf")):
            p=chroma_raw/fname
            if not p.exists():
                print(bid, "MISSING", p, flush=True); continue
            t0=time.time()
            results[bid]=bio_run(str(p), rows, mz, inten, offsets, cfg)
            # convert numpy types
            results[bid]["msi_area"]={str(k):float(v) for k,v in results[bid]["msi_area"].items()}
            print(bid, json.dumps(results[bid]), f"({time.time()-t0:.1f}s)", flush=True)

    out=BASE/"outputs"/"benchmark_results.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(results, indent=2, default=str))
    print("WROTE", out, flush=True)
    return results

if __name__=="__main__":
    main()
