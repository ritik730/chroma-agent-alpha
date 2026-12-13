import numpy as np
import pytest
from chroma_phase3.spectral_match_v2 import MatchConfig, cosines, ri_penalty, match_query
from chroma_phase3.library_ingest import is_blocked
from chroma_phase3.ri_calibration import KovatsCalibrator

def test_self_cosine():
    cf,cr,n,_=cosines([74,87,55,143],[100,60,40,20],[74,87,55,143],[100,60,40,20],MatchConfig())
    assert cf>0.99 and cr>0.99

def test_reverse_ignores_extra():
    cf,cr,n,_=cosines([74,87,55,999],[100,60,40,90],[74,87,55],[100,60,40],MatchConfig())
    assert cr>cf

def test_ri_penalty():
    # SPEC 4.3 values
    p,r=ri_penalty(1000,1000,"kovats_alkane",True); assert p==0.0 and r==""
    p,r=ri_penalty(1000,1020,"kovats_alkane",True); assert p==0.0 and r==""
    p,r=ri_penalty(1000,1070,"kovats_alkane",True,ri_filter_mode="soft")
    assert p==pytest.approx(min(0.25, ((70-20.0)/100.0)*0.25)) and r==""
    p,r=ri_penalty(1000,1300,"kovats_alkane",True); assert p==pytest.approx(0.25) and r=="ri_hard_reject"
    p,r=ri_penalty(1000,1300,"kovats_alkane",False); assert p==0.0
    p,r=ri_penalty(1000,1300,"fiehn_fame",True); assert p==0.0 and r=="ri_scale_mismatch"

def test_ri_hard_reject_match_query():
    cfg = MatchConfig(a=2.0)
    rows = [
        {"id":0,"name":"alpha compound","inchikey":"AAAAAAAAAAAAAA-UHFFFAOYSA-N","key14":"AAAAAAAAAAAAAA","formula":"C7H14O2","ri_consensus":1000.0,"ri_scale":"kovats_alkane","source_file":"t","exactmass":130.1},
        {"id":1,"name":"beta compound","inchikey":"BBBBBBBBBBBBBB-UHFFFAOYSA-N","key14":"BBBBBBBBBBBBBB","formula":"C7H14O2","ri_consensus":1400.0,"ri_scale":"kovats_alkane","source_file":"t","exactmass":130.1},
    ]
    lib_mz = np.array([74.,87.,43.,55.,41.,74.,87.,43.,55.,41.])
    lib_i  = np.array([100.,55.,50.,30.,20., 100.,52.,48.,27.,18.])
    offsets = np.array([[0,5],[5,5]])
    qmz = np.array([74.,87.,43.,55.,41.]); qi = np.array([150.,79.,73.,41.,27.])
    res_cal = match_query(qmz, qi, rows, lib_mz, lib_i, offsets, cfg, ri_query=1010.0, ri_calibrated=True)
    names = [t["name"] for t in res_cal["top3"]]
    assert "beta compound" not in names  # |delta|=390 > 50 hard rejected
    res_soft = match_query(qmz, qi, rows, lib_mz, lib_i, offsets, MatchConfig(a=2.0, ri_filter_mode="soft"),
                           ri_query=1010.0, ri_calibrated=True)
    assert any(t["name"]=="beta compound" for t in res_soft["top3"])

def test_kovats_calibrator():
    cal = KovatsCalibrator.from_alkane_peaks([8,9,10,11],[2.0,3.0,4.5,6.0])
    assert cal.ri(2.0) == pytest.approx(800.0)
    assert cal.ri(3.0) == pytest.approx(900.0)
    # Van den Dool-Kratz between C9 (3.0) and C10 (4.5): t=3.75 -> 950
    assert cal.ri(3.75) == pytest.approx(950.0)
    assert cal.ri(4.5) == pytest.approx(1000.0)
    arr = cal.ri(np.array([2.0, 6.0])); assert arr[0]==pytest.approx(800.0) and arr[1]==pytest.approx(1100.0)
    with pytest.warns(UserWarning):
        v = cal.ri(1.0)
    assert v == pytest.approx(800.0)  # clamped by default
    cal_lin = KovatsCalibrator([8,9,10],[2.0,3.0,4.5], extrapolate="linear")
    with pytest.warns(UserWarning):
        assert cal_lin.ri(1.0) == pytest.approx(700.0)
    with pytest.raises(ValueError):
        KovatsCalibrator([8],[2.0])

def test_fid_abstain():
    rows=[]; res=match_query([0.0],[0.0],rows,np.array([]),np.array([]),np.array([]),MatchConfig())
    assert res["msi_level"]==4 and res["abstain_reason"]=="fid_no_spectrum" and res["cos_fwd"] is None

def test_blocked_never_called():
    assert is_blocked("Unknown TMS derivative #3")

def test_fames_mp_boost_disabled_by_default():
    cfg = MatchConfig()
    assert cfg.fames_mp_boost is False, "fames_mp_boost must default False (A2 fix)"
    assert cfg.fame_series_mode is False
    assert cfg.ri_filter_mode == "hard"

def _tiny_lib():
    rows = [
        {"id":0,"name":"2-methylhexanoic acid","inchikey":"CVKMFS00000000-UHFFFAOYSA-N","key14":"CVKMFS00000000","formula":"C7H14O2","ri_consensus":None,"ri_scale":"none","source_file":"t","exactmass":130.1},
        {"id":1,"name":"methyl dodecanoate","inchikey":"UQDUPQYQJKYHQI-UHFFFAOYSA-N","key14":"UQDUPQYQJKYHQI","formula":"C13H26O2","ri_consensus":None,"ri_scale":"none","source_file":"t","exactmass":214.2},
    ]
    lib_mz = np.array([74.,87.,43.,55.,41.,74.,87.,43.,55.,41.,214.])
    lib_i  = np.array([100.,55.,50.,30.,20., 100.,52.,48.,27.,18.,15.])
    offsets = np.array([[0,5],[5,6]])
    return rows, lib_mz, lib_i, offsets

def test_csr_matches_scalar_cosines():
    """Live CSR match_query vs scalar cosines() exact parity (atol 1e-6) per top candidate."""
    qmz = np.array([74.,87.,43.,55.,41.,214.]); qi = np.array([150.,79.,73.,41.,27.,22.])
    rows, lib_mz, lib_i, offsets = _tiny_lib()
    cfg = MatchConfig(a=2.0, fames_mp_boost=False)
    res = match_query(qmz, qi, rows, lib_mz, lib_i, offsets, cfg)
    assert res["top3"], "expected candidates"
    for top in res["top3"]:
        row = next(r for r in rows if r["name"] == top["name"])
        off, ln = int(offsets[row["id"]][0]), int(offsets[row["id"]][1])
        cf, cr, nns, _ = cosines(qmz, qi, lib_mz[off:off+ln], lib_i[off:off+ln], cfg)
        assert abs(top["cos_fwd"] - cf) < 1e-6, (top, cf)
        assert abs(top["cos_rev"] - cr) < 1e-6, (top, cr)
        assert top["n_non_siloxane_matched"] == nns
