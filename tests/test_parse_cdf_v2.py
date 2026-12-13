import numpy as np
from chroma_phase3.parse_cdf_v2 import detect_peaks

def _synth_scans(rt, centers):
    scans=[]
    for t in rt:
        mz=[74,87,143,55]; inten=[]
        tot=0.0
        vals=[]
        for c in centers:
            v=np.exp(-0.5*((t-c)/0.03)**2)*1000; vals.append(v); tot+=v
        for k in mz:
            inten.append(tot*(1.0 if k==74 else 0.6))
        scans.append((np.array(mz,float), np.array(inten,float)))
    return scans

def test_detect_clean():
    rt=np.arange(200)*0.02; tic=np.zeros(200)
    for c in (1.0,2.0,3.0): tic+=np.exp(-0.5*((rt-c)/0.03)**2)*1000
    scans=_synth_scans(rt,(1.0,2.0,3.0))
    peaks=detect_peaks(rt,tic,scans)
    assert len(peaks)>=2

def test_shoulder_merge(tmp_path=None):
    # two apexes close with identical spectrum -> merged to 1
    rt=np.arange(200)*0.02; tic=np.exp(-0.5*((rt-1.0)/0.03)**2)*1000+np.exp(-0.5*((rt-1.06)/0.03)**2)*900
    scans=_synth_scans(rt,(1.0,1.06))
    peaks=detect_peaks(rt,tic,scans)
    assert len(peaks)==1
