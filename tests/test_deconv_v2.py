import numpy as np
from chroma_phase3.deconv_v2 import deconv_region, emg_profile

def test_two_component_recovery():
    rng=np.random.default_rng(0)
    rt=np.arange(80)*0.02
    mz=np.array([74.,87.,143.,55.,57.,71.,85.,99.])
    s1=np.array([100.,60.,40.,10.,5.,5.,5.,5.]); s2=np.array([5.,10.,20.,100.,80.,60.,40.,20.])
    p1=np.exp(-0.5*((rt-0.5)/0.04)**2)*1000; p2=np.exp(-0.5*((rt-0.56)/0.04)**2)*800
    X=np.outer(p1,s1/100)+np.outer(p2,s2/100)+rng.normal(0,1,(len(rt),len(mz)))
    X=np.maximum(X,0)
    comps=deconv_region(rt,X,mz,max_components=3)
    assert len(comps)>=2
    def cos(a,b):
        a=np.array(a); b=np.array(b); return float(a@b/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))
    bests=[]
    for c in comps:
        d={int(round(m)):v for m,v in zip(c.mz_values,c.intensity_values)}
        for t in (s1,s2):
            vec=np.array([d.get(int(m),0.0) for m in mz]); bests.append(cos(vec,t))
    assert max(bests)>=0.9
    for c in comps:
        assert c.area>0

def _emg_like(t, mu, sig, tau, amp):
    return emg_profile(t, mu, sig, tau, amp)

def test_skewed_emg_area_and_cosine():
    """SPEC 6.2 gate on skewed EMG co-elution: mean area error <10%, component cosine >=0.95."""
    rng=np.random.default_rng(42)
    rt=np.arange(120)*0.02
    mz=np.array([74.,87.,143.,55.,57.,71.,85.,99.])
    s1=np.array([100.,60.,40.,10.,5.,5.,5.,5.]); s2=np.array([5.,10.,20.,100.,80.,60.,40.,20.])
    p1=_emg_like(rt, 0.50, 0.04, 0.06, 1000.0)
    p2=_emg_like(rt, 0.58, 0.04, 0.06, 800.0)
    X=np.outer(p1,s1/100)+np.outer(p2,s2/100)+rng.normal(0,1,(len(rt),len(mz)))
    X=np.maximum(X,0)
    comps=deconv_region(rt,X,mz,max_components=3)
    assert len(comps)>=2, f"expected >=2 comps, got {len(comps)}"
    a1_true=float(np.trapezoid(p1, rt)); a2_true=float(np.trapezoid(p2, rt))
    def cos_arr(a,b):
        a=np.array(a); b=np.array(b); return float(a@b/(np.linalg.norm(a)*np.linalg.norm(b)+1e-12))
    area_errs=[]; cosines=[]
    for true_rt, true_spec, true_area in [(float(rt[np.argmax(p1)]), s1, a1_true), (float(rt[np.argmax(p2)]), s2, a2_true)]:
        best=min(comps, key=lambda c:abs(c.rt_min-true_rt))
        area_errs.append(abs(best.area*100.0 - true_area)/max(true_area,1e-9))
        d={int(round(m)):v for m,v in zip(best.mz_values,best.intensity_values)}
        vec=np.array([d.get(int(m),0.0) for m in mz])
        cosines.append(cos_arr(vec, true_spec))
    assert np.mean(area_errs) < 0.10, f"mean area error {np.mean(area_errs):.3f} >= 0.10 (SPEC gate<0.10)"
    assert min(cosines) >= 0.95, f"min component cosine {min(cosines):.3f} < 0.95"

def test_emg_profile_no_overflow_far_tail():
    t = np.linspace(0, 5, 50)
    y = emg_profile(t, 1.0, 0.05, 0.075, 1000.0)
    assert np.all(np.isfinite(y))
    assert np.all(y >= 0)
    assert float(np.max(y)) > 0
