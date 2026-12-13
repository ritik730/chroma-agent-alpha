import numpy as np
from chroma_phase3.spectral_match_v2 import MatchConfig, match_query, _prep

def test_junk_ions_dropped_when_enough_remain():
    mz, it = _prep([74,87,43,55,41,214,18,28,32,44],[150,79,73,41,27,22,7,7,6,7], MatchConfig())
    assert 18 not in [int(round(x)) for x in mz] and len(mz) >= 5

def test_mp_bonus_ranks_true_fame_first():
    # query: sparse FAME-like top-10 with M+ 214; wrong ref shares low-mass pattern, lower exactmass
    qmz = np.array([74.,87.,43.,55.,41.,214.]); qi = np.array([150.,79.,73.,41.,27.,22.])
    rows = [
        {"id":0,"name":"2-methylhexanoic acid","inchikey":"CVKMFS00000000-UHFFFAOYSA-N","key14":"CVKMFS00000000","formula":"C7H14O2","ri_consensus":None,"ri_scale":"none","source_file":"t","exactmass":130.1},
        {"id":1,"name":"methyl dodecanoate","inchikey":"UQDUPQYQJKYHQI-UHFFFAOYSA-N","key14":"UQDUPQYQJKYHQI","formula":"C13H26O2","ri_consensus":None,"ri_scale":"none","source_file":"t","exactmass":214.2},
    ]
    lib_mz = np.array([74.,87.,43.,55.,41.,74.,87.,43.,55.,41.,214.])
    lib_i  = np.array([100.,55.,50.,30.,20., 100.,52.,48.,27.,18.,15.])
    offsets = np.array([[0,5],[5,6]])
    res = match_query(qmz, qi, rows, lib_mz, lib_i, offsets, MatchConfig(a=1.0, fames_mp_boost=True))
    assert res["top3"][0]["key14"] == "UQDUPQYQJKYHQI", res["top3"]
    assert res["top3"][0]["has_mp"] is True
