"""MSP library ingest: parse, EI-filter, blocklist, dedup, RI consensus -> SQLite + NumPy index."""
from __future__ import annotations
import hashlib, json, re, sqlite3, statistics
from dataclasses import dataclass, field
from pathlib import Path
import numpy as np

SILOXANE = {73, 74, 75, 147, 148, 149}
BLOCK_PATTERNS = [
    re.compile(p, re.I) for p in [
        r"^(unknown|unidentified|artifact|noise|bleed|column bleed|siloxane|background|blank)\b",
        r"^(tms|trimethylsilyl|tert-butyldimethylsilyl|tbdms)\s+(derivative|ester|ether|compound|peak)$",
        r"\b(unknown\s+tms|tms\s+derivative\s*#?\d*)\b",
        r"\b(similar to|could also be|overload|\+\s*1\s*da)\b",
        r"\bcontamination\b",
        r"\b(some\s+tbs|maybe\s+epa|sim\s+to|acc\s+mass\s*=)\b",
        r"^\d+$",
        r"^\d{5,}\s+(?![\d,])",
        r"^\d{5,}\s+is\s+",
        r"^(unknown|unidentified|n/a|none|null|placeholder|artifact|noise|column bleed|siloxane)$",
        r"^(trimethylsilyl|tms|tbdms|methoxime|methyl)\s+(derivative|ester|ether|amine)s?$",
        r"\bartifact(s)?\b",
        r"\bvery\s+close\s+to\b",
        r"\bdouble\s+bin\b",
        r"^bis\(trimethylsilyl\)\s+derivative$",
        r"^tris\(trimethylsilyl\)\s+derivative$",
    ]
]
def is_blocked(name: str) -> bool:
    n = (name or "").strip()
    return any(p.search(n) for p in BLOCK_PATTERNS)

def _norm_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()

EI_INCLUDE = ("EI",)
EI_EXCLUDE = ("ESI", "APCI", "APPI", "FAB", "MALDI", "LC-", "LCMS", "LC-MS", "CI-", "chemical ionization")
def passes_ei_filter(instr: str, filename: str = "") -> bool:
    u = (instr or "").upper()
    if "MASSBANK" in filename.upper():
        if any(x in u for x in EI_EXCLUDE): return False
        # GC_EI pre-filtered file: keep all (already EI-curated); unfiltered RIKEN needs EI tag
        if "GC_EI" in filename.upper(): return True
        return ("EI" in u) or ("GC-EI" in u) or ("ELECTRON" in u)
    # MS-DIAL libraries are EI by construction; keep unless explicit non-EI tag
    if u and any(x in u for x in ("ESI", "APCI")): return False
    return True

@dataclass
class Record:
    name: str = ""
    inchikey: str = ""
    formula: str = ""
    smiles: str = ""
    exactmass: float | None = None
    ri_raw: float | None = None
    ri_scale: str = "none"
    instrumenttype: str = ""
    license: str = ""
    source_file: str = ""
    mz: np.ndarray = field(default_factory=lambda: np.array([], float))
    inten: np.ndarray = field(default_factory=lambda: np.array([], float))
    ri_consensus: float | None = None
    ri_outlier: bool = False

def parse_msp(path: Path) -> list[Record]:
    records: list[Record] = []
    cur: dict = {}
    peaks_mz: list[float] = []; peaks_i: list[float] = []
    in_peaks = False
    fname = Path(path).name
    # RI scale by filename
    if "FukusakiLab" in fname:
        scale = "kovats_alkane"
    else:
        scale = "fiehn_fame" if "FiehnRI" in fname else ("kovats_alkane" if ("Kovats" in fname or "Kovat" in fname) else "none")
    def flush():
        if peaks_mz:
            order = np.argsort(peaks_mz)
            mz = np.array(peaks_mz, float)[order]; inten = np.array(peaks_i, float)[order]
            # merge duplicate nominal m/z bins by max intensity
            rounded = np.round(mz, 3)
            uniq_vals = np.unique(rounded)
            # Build merged arrays by taking max intensity per unique rounded m/z
            merged_mz = []
            merged_inten = []
            for uv in uniq_vals:
                mask = rounded == uv
                best_idx = np.argmax(inten[mask])
                merged_mz.append(mz[mask][best_idx])
                merged_inten.append(inten[mask][best_idx])
            mz = np.array(merged_mz, float)
            inten = np.array(merged_inten, float)
            # normalize to base peak = 100.0
            try:
                mx = inten.max()
            except Exception:
                mx = 1.0
            if mx > 0: inten = inten / mx * 100.0
            # filter peaks >= 1% of base peak, fallback keep top 3
            keep = inten >= 1.0
            if keep.sum() < 3:
                top3_idx = np.argsort(inten)[-3:]
                keep = np.zeros_like(keep, dtype=bool)
                keep[top3_idx] = True
            mz = mz[keep]
            inten = inten[keep]
            cur["_mz"] = mz; cur["_inten"] = inten
            r = Record(
                name=cur.get("name",""), inchikey=(cur.get("inchikey","") or "").strip().upper(),
                formula=cur.get("formula",""), smiles=cur.get("smiles",""),
                exactmass=cur.get("exactmass"), ri_raw=cur.get("ri"),
                ri_scale=scale, instrumenttype=cur.get("instrumenttype",""),
                license=cur.get("license",""), source_file=fname,
                mz=mz, inten=inten)
            records.append(r)
    with open(path, encoding="utf-8", errors="replace") as f:
        for raw in f:
            line = raw.strip()
            if not line:
                if cur or peaks_mz:
                    flush(); cur = {}; peaks_mz = []; peaks_i = []; in_peaks = False
                continue
            if in_peaks:
                # peak line: mz intensity separated by tab/semicolon/space
                parts = re.split(r"[\t; ]+", line)
                if len(parts) >= 2:
                    try:
                        peaks_mz.append(float(parts[0])); peaks_i.append(float(parts[1])); continue
                    except ValueError:
                        in_peaks = False
                else:
                    in_peaks = False
            low = line.lower()
            if re.match(r"^name\s*:", low):
                if cur or peaks_mz:
                    flush(); cur = {}; peaks_mz = []; peaks_i = []; in_peaks = False
                cur["name"] = line.split(":",1)[1].strip().split(";")[0].strip()
            elif re.match(r"^inchikey\s*:", low):
                cur["inchikey"] = line.split(":",1)[1].strip()
            elif re.match(r"^formula\s*:", low):
                cur["formula"] = line.split(":",1)[1].strip()
            elif re.match(r"^smiles\s*:", low):
                cur["smiles"] = line.split(":",1)[1].strip()
            elif re.match(r"^(exactmass|exact\s*mass)\s*:", low):
                try: cur["exactmass"] = float(line.split(":",1)[1].strip().split()[0])
                except Exception: pass
            elif re.match(r"^(retentionindex|retention\s*index|ri)\s*:", low, re.I):
                try: cur["ri"] = float(line.split(":",1)[1].strip().split()[0].strip(";"))
                except Exception: pass
            elif re.match(r"^instrumenttype\s*:", low):
                cur["instrumenttype"] = line.split(":",1)[1].strip()
            elif re.match(r"^license\s*:", low):
                cur["license"] = line.split(":",1)[1].strip()
            elif re.match(r"^num\s*peaks\s*:", low):
                in_peaks = True
            elif re.match(r"^\d", line) and ("\t" in line or ";" in line or " " in line):
                parts = re.split(r"[\t; ]+", line)
                if len(parts) >= 2:
                    try: peaks_mz.append(float(parts[0])); peaks_i.append(float(parts[1])); in_peaks = True
                    except ValueError: pass
    if cur or peaks_mz: flush()
    return records

def cosine_sparse(mz1, i1, mz2, i2, tol=0.3) -> float:
    if len(mz1)==0 or len(mz2)==0: return 0.0
    # nominal binning with tol via rounding to nearest tol grid offset search: use dict on rounded int
    def vec(mz, inten):
        d={}
        for m,v in zip(mz,inten):
            k=int(round(float(m)/tol))
            d[k]=max(d.get(k,0.0), float(v))
        return d
    a=vec(mz1,i1); b=vec(mz2,i2)
    keys=set(a)&set(b)
    if not keys: return 0.0
    num=sum(a[k]*b[k] for k in keys)
    da=sum(v*v for v in a.values())**0.5; db=sum(v*v for v in b.values())**0.5
    return num/(da*db) if da>0 and db>0 else 0.0

def ingest(paths: list[Path], out_sqlite: Path, out_meta: Path, keep_per_key=3, dedup_cos=0.98) -> dict:
    stats = {"inputs": {}, "total_parsed": 0, "dropped_ei": 0, "dropped_blocked": 0,
             "dropped_sparse": 0, "deduped": 0, "ri_outliers": 0, "kept": 0}
    all_recs: list[Record] = []
    for p in paths:
        recs = parse_msp(Path(p))
        stats["inputs"][Path(p).name] = len(recs)
        stats["total_parsed"] += len(recs)
        for r in recs:
            if len(r.mz) < 3:
                stats["dropped_sparse"] += 1; continue
            if not passes_ei_filter(r.instrumenttype, Path(p).name):
                stats["dropped_ei"] += 1; continue
            if is_blocked(r.name):
                stats["dropped_blocked"] += 1; continue
            all_recs.append(r)
    # RI consensus per InChIKey14 (only kovats scale, valid 100..5000)
    by_key: dict[str, list[Record]] = {}
    for r in all_recs:
        key14 = (r.inchikey[:14] if r.inchikey else _norm_key(r.name))
        r._key14 = key14  # type: ignore
        by_key.setdefault(key14, []).append(r)
    for key14, grp in by_key.items():
        valid = [r.ri_raw for r in grp if r.ri_raw is not None and 100 < r.ri_raw < 5000 and r.ri_scale=="kovats_alkane"]
        med = float(statistics.median(valid)) if valid else None
        for r in grp:
            r.ri_consensus = med
            if med is not None and r.ri_raw is not None and abs(r.ri_raw-med) > 150:
                r.ri_outlier = True; stats["ri_outliers"] += 1
    # Dedup: keep up to keep_per_key diverse (>=5 peaks preferred), pairwise cos < dedup_cos
    kept: list[Record] = []
    for key14, grp in by_key.items():
        # prefer high ion count
        grp_sorted = sorted(grp, key=lambda r: -len(r.mz))
        chosen: list[Record] = []
        for cand in grp_sorted:
            if len(chosen) >= keep_per_key: break
            dup = False
            for c in chosen:
                if cosine_sparse(cand.mz, cand.inten, c.mz, c.inten) >= dedup_cos:
                    dup = True; break
            if dup:
                stats["deduped"] += 1; continue
            chosen.append(cand)
        stats["deduped"] += max(0, len(grp_sorted)-len(chosen)) if False else 0
        kept.extend(chosen)
    # recount deduped honestly
    stats["deduped"] = len(all_recs) - len(kept)
    stats["kept"] = len(kept)
    # write sqlite + packed arrays
    out_sqlite = Path(out_sqlite); out_sqlite.parent.mkdir(parents=True, exist_ok=True)
    if out_sqlite.exists(): out_sqlite.unlink()
    con = sqlite3.connect(str(out_sqlite))
    con.execute("""CREATE TABLE compounds(
        id INTEGER PRIMARY KEY, name TEXT, inchikey TEXT, key14 TEXT, formula TEXT, smiles TEXT,
        exactmass REAL, ri_raw REAL, ri_consensus REAL, ri_scale TEXT, ri_outlier INTEGER,
        instrumenttype TEXT, license TEXT, source_file TEXT, n_peaks INTEGER,
        mz_offset INTEGER, mz_len INTEGER)""")
    offsets=[]; allmz=[]; alli=[]
    for idx, r in enumerate(kept):
        off = len(allmz)
        allmz.extend(r.mz.tolist()); alli.extend(r.inten.tolist())
        offsets.append((off, len(r.mz)))
        con.execute("INSERT INTO compounds VALUES (" + ",".join("?"*17) + ")",
            (idx, r.name, r.inchikey, getattr(r,"_key14",""), r.formula, r.smiles, r.exactmass,
             r.ri_raw, r.ri_consensus, r.ri_scale, int(r.ri_outlier), r.instrumenttype, r.license,
             r.source_file, len(r.mz), off, len(r.mz)))
    con.commit()
    # also store per-record mz/inten blobs via npz sidecar (simple, fast)
    npz_path = out_sqlite.with_suffix(".npz")
    np.savez_compressed(str(npz_path), mz=np.array(allmz,float), inten=np.array(alli,float),
                        offsets=np.array(offsets,int))
    # build hash over source files
    h = hashlib.sha256()
    for p in paths:
        try:
            with open(p,"rb") as f:
                while True:
                    b=f.read(1<<20)
                    if not b: break
                    h.update(b)
        except Exception: pass
    meta = {"build_hash": h.hexdigest(), "counts": stats,
            "sources": [str(p) for p in paths], "sqlite": str(out_sqlite), "npz": str(npz_path)}
    Path(out_meta).write_text(json.dumps(meta, indent=2))
    con.close()
    return meta

def load_library(sqlite_path: Path):
    """Return (records_meta list[dict], mz array, inten array, offsets)."""
    con = sqlite3.connect(str(sqlite_path)); con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute("SELECT * FROM compounds ORDER BY id")]
    con.close()
    z = np.load(str(Path(sqlite_path).with_suffix(".npz")))
    return rows, z["mz"], z["inten"], z["offsets"]

def default_paths(base: Path) -> list[Path]:
    """Brief-sanctioned ingest set: libraries\\ VS3 trio (MassBank pre-filtered
    GC-EI file, NOT the 144k unfiltered RIKEN file) + unique data\\libraries\
    additions (BinBase, MoNA-Volatile, Fukusaki). Duplicates skipped."""
    libs = base / "libraries"
    data = base / "data" / "libraries"
    paths = [libs / "GCMS DB-Public-KovatsRI-VS3.msp",
             libs / "GCMS DB-Public-FiehnRI-VS3.msp",
             libs / "MassBank_GC_EI_2026.11.msp",
             data / "GCMS_DB_FiehnBinbase-KovatRI-VS2.msp",
             data / "GCMS_DB_MoNA-Volatile-KovatsRI.msp",
             data / "FukusakiLab_GCMSLibraryHe20240606.msp"]
    return [p for p in paths if p.exists()]

if __name__ == "__main__":
    base = Path(__file__).resolve().parents[1]
    paths = default_paths(base)
    if not paths:
        raise SystemExit(f"No .msp sources found under {base}; aborting without overwriting sqlite.")
    print("INGEST_SOURCES", [str(p) for p in paths], flush=True)
    out = base/"data"/"library_curated.sqlite"
    meta = ingest(paths, out, base/"data"/"library_meta.json")
    print(json.dumps(meta["counts"], indent=2))
