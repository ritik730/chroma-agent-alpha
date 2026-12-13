import numpy as np
from chroma_phase3.library_ingest import is_blocked, passes_ei_filter, parse_msp, cosine_sparse
from pathlib import Path
BASE=Path(__file__).resolve().parents[1]

def test_blocklist():
    for bad in ["Unknown","TMS derivative","Column bleed","12345 is something","Similar to palmitic"]:
        assert is_blocked(bad), bad
    assert not is_blocked("Methyl palmitate")
    assert not is_blocked("Octamethylcyclotetrasiloxane")

def test_ei_filter():
    assert not passes_ei_filter("LC-ESI-ITFT","MassBank_RIKENformat_2026_11.msp")
    assert passes_ei_filter("GC-EI-TOF","MassBank_RIKENformat_2026_11.msp")
    assert passes_ei_filter("GC-EI-TOF","GCMS_DB_MoNA-Volatile-KovatsRI.msp")

def test_parse_small(tmp_path):
    p=tmp_path/"t.msp"; p.write_text("NAME: Methyl test\nINCHIKEY: AAAAAAAAAAAAAA-UHFFFAOYSA-N\nFORMULA: C2H6O\nRETENTIONINDEX: 900\nINSTRUMENTTYPE: GC-EI-TOF\nNum Peaks: 3\n74\t100\n87\t50\n55\t20\n\n")
    recs=parse_msp(p); assert len(recs)==1 and recs[0].name=="Methyl test" and len(recs[0].mz)==3

def test_cosine(): assert cosine_sparse([74,87],[100,50],[74,87],[100,50])>0.99

def test_intensity_normalization_and_filter(tmp_path):
    """After A2 fix: base peak == 100.0, >=1% filtered, duplicates merged."""
    p=tmp_path/"test.msp"
    p.write_text("NAME: Test compound\nINCHIKEY: AAAAAAAAAAAAAA-UHFFFAOYSA-N\nFORMULA: C2H6O\nRETENTIONINDEX: 900\nINSTRUMENTTYPE: GC-EI-TOF\nNum Peaks: 5\n74\t8735.6\n87\t4367.8\n55\t2183.9\n55\t1000.0\n43\t10.0\n\n")
    recs=parse_msp(p)
    assert len(recs)==1
    r=recs[0]
    # max intensity normalized to 100.0 (was bug: normalized by mz.max()=87)
    assert abs(r.inten.max() - 100.0) < 1e-9, f"max inten {r.inten.max()} != 100.0"
    # duplicate m/z 55 merged to single entry
    mz55 = [m for m in r.mz if abs(m-55) < 0.01]
    assert len(mz55) == 1, f"duplicate mz 55 not merged: {r.mz}"
    # 1% filter: peak at 43 with 10/8735=0.11% should be filtered (fallback keeps top3 if <3)
    assert all(v >= 1.0 for v in r.inten), f"intensities below 1% not filtered: {r.inten}"

def test_fukusaki_ri_scale(tmp_path):
    """FukusakiLab file must be tagged kovats_alkane (610/610 Kovats RIs)."""
    p=tmp_path/"FukusakiLab_GCMSLibraryHe20240606.msp"
    p.write_text("NAME: Test compound\nINCHIKEY: AAAAAAAAAAAAAA-UHFFFAOYSA-N\nFORMULA: C2H6O\nRETENTIONINDEX: 1500\nINSTRUMENTTYPE: GC-EI-TOF\nNum Peaks: 3\n74\t100\n87\t50\n55\t20\n\n")
    recs=parse_msp(p)
    assert len(recs)==1
    assert recs[0].ri_scale == "kovats_alkane", f"FukusakiLab ri_scale={recs[0].ri_scale} != kovats_alkane"
