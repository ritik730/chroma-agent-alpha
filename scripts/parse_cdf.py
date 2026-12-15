"""
parse_cdf.py — Extract chromatographic peaks from AIA/ANDI netCDF (.cdf) files.
Pipeline: load → ALS baseline correction → peak detection → np.trapezoid integration → JSON.
"""
import json
import os
import struct
import sys
from io import BytesIO
from pathlib import Path

import netCDF4 as nc
import numpy as np
from scipy import sparse
from scipy.signal import find_peaks, savgol_filter
from scipy.sparse.linalg import spsolve

# Patch pyteomics MzML._handle_binary to avoid ValueError: The truth value of an empty array is ambiguous on empty binary arrays
try:
    import pyteomics.mzml
    old_handle_binary = pyteomics.mzml.MzML._handle_binary
    def patched_handle_binary(self, info, **kwargs):
        if 'binary' in info:
            binary = info['binary']
            if isinstance(binary, np.ndarray):
                if binary.size == 0:
                    info['binary'] = b''
            elif hasattr(binary, '__len__') and len(binary) == 0:
                info['binary'] = b''
        return old_handle_binary(self, info, **kwargs)
    pyteomics.mzml.MzML._handle_binary = patched_handle_binary
except Exception:
    pass


def load_cdf(filepath: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """Load retention time and intensity arrays from an AIA/ANDI .cdf chromatogram."""
    ds = nc.Dataset(filepath, "r")
    meta = {"source": Path(filepath).name}

    if "ordinate_values" in ds.variables:
        intensity = np.array(ds.variables["ordinate_values"][:], dtype=np.float64)
        meta["format"] = "NetCDF-1D"
        if "actual_delay_time" in ds.variables and "actual_sampling_interval" in ds.variables:
            delay = float(ds.variables["actual_delay_time"][:])
            interval = float(ds.variables["actual_sampling_interval"][:])
            n = len(intensity)
            rt = delay + np.arange(n) * interval
        elif "raw_data_retention" in ds.variables:
            rt = np.array(ds.variables["raw_data_retention"][:], dtype=np.float64)
        else:
            n = len(intensity)
            run_length = float(ds.variables.get("actual_run_time_length", [n - 1])[0])
            rt = np.linspace(0.0, run_length, n)
            meta["rt_reconstructed"] = True
            
        # Default unit for 1D chromatography is mAU (UV/Vis) unless specified/overridden
        meta["unit"] = "mAU"
        if "detector_unit" in ds.ncattrs():
            meta["unit"] = ds.getncattr("detector_unit")
        elif "detector_unit" in ds.variables["ordinate_values"].ncattrs():
            meta["unit"] = ds.variables["ordinate_values"].getncattr("detector_unit")
            
        detector_name = ""
        if "detector_name" in ds.ncattrs():
            detector_name = str(ds.getncattr("detector_name")).upper()
        elif "detector_name" in ds.variables["ordinate_values"].ncattrs():
            detector_name = str(ds.variables["ordinate_values"].getncattr("detector_name")).upper()
            
        if "FID" in detector_name or "FLAME" in detector_name:
            meta["unit"] = "pA"
            
    elif "total_intensity" in ds.variables:
        intensity = np.array(ds.variables["total_intensity"][:], dtype=np.float64)
        meta["format"] = "GC-MS (NetCDF)"
        meta["unit"] = "Abundance"
        if "scan_acquisition_time" in ds.variables:
            # Typically scan_acquisition_time is in seconds, convert to minutes
            rt = np.array(ds.variables["scan_acquisition_time"][:], dtype=np.float64) / 60.0
        else:
            n = len(intensity)
            rt = np.linspace(0.0, n - 1, n)
            meta["rt_reconstructed"] = True
            
        if "detector_unit" in ds.ncattrs():
            meta["unit"] = ds.getncattr("detector_unit")
    else:
        raise KeyError(f"No ordinate_values or total_intensity in {filepath}. Variables: {list(ds.variables)}")

    # Clean up unit formatting
    if "unit" in meta:
        u = str(meta["unit"]).strip()
        if u.lower() in ("mau", "millivolts", "mv", "millivolt", "abs", "absorbance"):
            meta["unit"] = "mAU"
        elif u.lower() in ("pa", "picoamperes", "picoampere", "amp", "amps"):
            meta["unit"] = "pA"
        elif u.lower() in ("abundance", "counts", "count", "intensity", "counts/sec", "cps"):
            meta["unit"] = "Abundance"

    ds.close()
    return rt, intensity, meta


def load_mzml(filepath: str) -> tuple[np.ndarray, np.ndarray, dict, list]:
    """Load retention time, intensity arrays (TIC), metadata, and scan spectra from an mzML file."""
    from pyteomics import mzml
    
    rt_list = []
    intensity_list = []
    spectra_data = []
    
    with mzml.read(filepath) as reader:
        for spec in reader:
            # 1. Extract retention time
            scan_time = None
            if 'scanList' in spec and 'scan' in spec['scanList']:
                scan = spec['scanList']['scan'][0]
                if 'scan start time' in scan:
                    scan_time = scan['scan start time']
                    
                    # Convert to minutes if scan start time is in seconds
                    unit_str = str(getattr(scan_time, 'unit_info', '')).lower()
                    unit_name = ""
                    scan_start_time_val = scan.get('scan start time', {})
                    if isinstance(scan_start_time_val, dict):
                        unit_name = scan_start_time_val.get('unitName', '').lower()
                    if 'second' in unit_str or 'second' in unit_name:
                        scan_time = float(scan_time) / 60.0
                    else:
                        scan_time = float(scan_time)
            
            if scan_time is None:
                # Default fallback index-based retention time
                scan_time = len(rt_list) * 0.01
                
            rt_list.append(scan_time)
            
            # 2. Extract total intensity (TIC)
            tic = spec.get('total ion current')
            if tic is not None:
                intensity_list.append(float(tic))
            else:
                # Sum the intensity array if TIC is missing
                intensities = spec.get('intensity array')
                if intensities is not None and len(intensities) > 0:
                    intensity_list.append(float(np.sum(intensities)))
                else:
                    intensity_list.append(0.0)
                    
            # 3. Store m/z and intensity arrays
            mz_arr = spec.get('m/z array')
            int_arr = spec.get('intensity array')
            if mz_arr is not None and int_arr is not None:
                spectra_data.append((mz_arr, int_arr))
            else:
                spectra_data.append((np.array([]), np.array([])))
                
    rt = np.array(rt_list, dtype=np.float64)
    # Heuristic fallback: if maximum RT is extremely large, it's in seconds
    if len(rt) > 0 and rt.max() > 150:
        rt = rt / 60.0
        
    intensity = np.array(intensity_list, dtype=np.float64)
    meta = {
        "source": Path(filepath).name,
        "format": "mzML (GC-MS)",
        "unit": "Abundance"
    }
    return rt, intensity, meta, spectra_data


def decode_sms_val(first_byte: int, additional_bytes: bytes) -> int:
    """
    Decode variable-width packed mass spectrometry telemetry values using the Varian 
    bit-masking logic. Converts packed binary structures into numeric peak 
    intensities or m/z delta steps for chemical fragment reconstruction.
    """
    val = first_byte
    for b in additional_bytes:
        val = (val << 8) | b
    length = 1 + len(additional_bytes)
    value_bits = 8 * length - 4
    d = (val >> value_bits) & 0xF
    # Custom mask override for Varian .xms files (d >= 8 uses 12-bit mask to prevent integer overflow)
    bit_map = {
        4: 13, 5: 13,
        6: 14, 7: 14,
        8: 12, 9: 12, 10: 12, 11: 12,
        12: 12, 13: 12, 14: 12, 15: 12
    }
    n_bits = bit_map.get(d, 12)
    mask = (1 << n_bits) - 1
    return val & mask


def parse_val(f) -> int | None:
    """
    Read and parse a single variable-width chunk from the Varian binary 
    mass spectra stream. Decodes telemetry offsets and peak intensities representing 
    eluted chemical fragments.
    """
    b = f.read(1)
    if not b or b == b'\x00':
        return None
    first_byte = b[0]
    hex1 = first_byte >> 4
    if hex1 < 4:
        return first_byte
    else:
        add_len = hex1 // 4
        add_bytes = f.read(add_len)
        if len(add_bytes) < add_len:
            return None
        return decode_sms_val(first_byte, add_bytes)


def read_ms_block(f) -> list[tuple[float, int]]:
    """
    Read a single scan block from the Varian spectra stream, decoding 
    sequential peaks. Reconstructs cumulative m/z values and matching 
    intensities for chemical compound identification.
    """
    mz_accum = 0
    spectrum = []
    
    b = f.read(1)
    if not b or b == b'\x00':
        return []
    f.seek(-1, 1)
    
    is_first = True
    while True:
        b_next = f.read(1)
        if not b_next or b_next == b'\x00':
            break
        f.seek(-1, 1)
        
        mz_delta = parse_val(f)
        if mz_delta is None:
            break
        intensity = parse_val(f)
        if intensity is None:
            break
            
        if is_first:
            mz_accum = mz_delta
            is_first = False
        else:
            mz_accum += mz_delta
            
        spectrum.append((mz_accum / 10.0, intensity))
        
    return spectrum


def skip_null_bytes(f) -> None:
    """
    Skip padding null bytes between sequential mass spectra blocks in the 
    instrument telemetry data stream to align scan reading heads.
    """
    while True:
        b = f.read(1)
        if not b:
            break
        if b != b'\x00':
            f.seek(-1, 1)
            break


def load_xms(filepath: str) -> tuple[np.ndarray, np.ndarray, dict, list]:
    """
    Parse a proprietary Varian .xms/.sms chromatography data file to extract 
    retention times, total ion chromatogram (TIC) intensities, file metadata, 
    and mass spectra. This native parser acts as a vital tool for recovering 
    chemical profiles directly from instrument telemetry when external 
    preprocessors (like ProteoWizard msconvert) are unavailable.
    """
    with open(filepath, "rb") as f:
        # Directory entries start at offset 38
        f.seek(38)
        entries = []
        for _ in range(64):
            data = f.read(50)
            if len(data) < 50:
                break
            start_off, end_off, idx = struct.unpack("<IIH", data[:10])
            if start_off == 0 and end_off == 0:
                break
            name = data[18:50].split(b"\x00")[0].decode("ascii", errors="ignore")
            entries.append({"name": name, "start": start_off, "end": end_off})
            
        msdata = next((e for e in entries if e["name"] == "MSData"), None)
        if not msdata:
            raise ValueError("MSData section not found in Varian file.")
            
        f.seek(msdata["start"])
        msdata_bytes = f.read(msdata["end"] - msdata["start"])
        
    f_mem = BytesIO(msdata_bytes)
    
    # Read scan count from MSData header (offset 30)
    f_mem.seek(30)
    n_scan = struct.unpack("<H", f_mem.read(2))[0]
    
    # Parse chromatograms table (starts at offset 184 relative to MSData start)
    f_mem.seek(184)
    rts = []
    tics = []
    bpcs = []
    for _ in range(n_scan):
        rec = f_mem.read(39)
        scan = struct.unpack("<I", rec[0:4])[0]
        rt = struct.unpack("<d", rec[4:12])[0]
        tic = struct.unpack("<I", rec[14:18])[0]
        bpc = struct.unpack("<I", rec[24:28])[0]
        rts.append(rt)
        tics.append(tic)
        bpcs.append(bpc)
        
    # Find acq_delay (number of initial scans with TIC = 0)
    zeros = [i for i, t in enumerate(tics) if t == 0]
    acq_delay = max(zeros) + 1 if zeros else 0
    
    # Telemetry starts at 7966 relative to MSData start. Spectra starts after telemetry.
    start_offset = 7966
    stride = 282
    spectra_start = start_offset + n_scan * stride
    
    # Seek to start of spectra stream and skip null padding
    f_mem.seek(spectra_start)
    skip_null_bytes(f_mem)
    
    # Read active spectra blocks
    n_active = n_scan - acq_delay
    rt_list = []
    intensity_list = []
    spectra_data = []
    
    for i in range(n_active):
        rt_val = rts[acq_delay + i]
        spec = read_ms_block(f_mem)
        skip_null_bytes(f_mem)
        
        # Filter peaks to standard GC-MS mass range [45.0, 650.0]
        filtered = [(mz, val) for mz, val in spec if 45.0 <= mz <= 650.0]
        
        # TIC is sum of intensities of filtered peaks
        tic = sum(val for mz, val in filtered)
        
        rt_list.append(rt_val)
        intensity_list.append(tic)
        
        if filtered:
            mz_arr = np.array([p[0] for p in filtered], dtype=np.float64)
            int_arr = np.array([p[1] for p in filtered], dtype=np.float64)
        else:
            mz_arr = np.array([], dtype=np.float64)
            int_arr = np.array([], dtype=np.float64)
            
        spectra_data.append((mz_arr, int_arr))
        
    rt = np.array(rt_list, dtype=np.float64)
    intensity = np.array(intensity_list, dtype=np.float64)
    meta = {
        "source": Path(filepath).name,
        "format": "Varian MS (GC-MS)",
        "unit": "Abundance"
    }
    return rt, intensity, meta, spectra_data


def decode_delta(file_bytes: bytes, offset: int) -> np.ndarray:
    """Decode segmented delta-compressed 16-bit/32-bit values from Agilent .ch files."""
    idx = offset
    signal = []
    curr_val = 0
    last_val = 0
    while idx < len(file_bytes):
        head = file_bytes[idx]
        idx += 1
        if head != 0x10:
            break
        curr_val = last_val
        segment_length = file_bytes[idx]
        idx += 1
        for _ in range(segment_length):
            if idx + 2 > len(file_bytes):
                break
            delta16 = struct.unpack('>h', file_bytes[idx : idx+2])[0]
            idx += 2
            if delta16 != -32768:
                curr_val += delta16
            else:
                if idx + 4 > len(file_bytes):
                    break
                delta32 = struct.unpack('>i', file_bytes[idx : idx+4])[0]
                idx += 4
                curr_val = delta32
            signal.append(curr_val)
        last_val = curr_val
    return np.array(signal, dtype=np.float64)


def load_agilent_ch(filepath: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """
    Parse a proprietary Agilent ChemStation/OpenLab .ch chromatography binary file.
    Supports versions 130, 30, 8, 81 (segmented delta compression) and 179/181 (flat doubles).
    """
    with open(filepath, "rb") as f:
        file_bytes = f.read()

    if len(file_bytes) < 4:
        raise ValueError("Empty or invalid Agilent .ch file.")

    # Read version as Pascal string at offset 0
    version_len = file_bytes[0]
    version = file_bytes[1:1+version_len].decode("ascii", errors="ignore")

    # Define offsets based on version
    is_817 = version.startswith("1\x00\x00") or version == "817"
    
    if version in ("130", "30", "8", "81"):
        intercept_offset = 4110 if version == "130" else 636
        scale_offset = 4732 if version == "130" else 644
        rt_first_offset = 282
        rt_last_offset = 286
    else:
        # Version 179 / 181 or default
        intercept_offset = 4724
        scale_offset = 4732
        rt_first_offset = 282
        rt_last_offset = 286

    # Unpack scaling factor and intercept (big-endian doubles)
    if is_817:
        scale = 1.0
        intercept = 0.0
    else:
        try:
            scale = struct.unpack(">d", file_bytes[scale_offset:scale_offset+8])[0]
        except Exception:
            scale = 1.333e-4
            
        try:
            intercept = struct.unpack(">d", file_bytes[intercept_offset:intercept_offset+8])[0]
            if np.isnan(intercept):
                intercept = 0.0
        except Exception:
            intercept = 0.0

    # Unpack retention times (millisecond time-stamps)
    try:
        if version in ("130", "30", "8"):
            start_time = struct.unpack(">i", file_bytes[rt_first_offset:rt_first_offset+4])[0] / 60000.0
            end_time = struct.unpack(">i", file_bytes[rt_last_offset:rt_last_offset+4])[0] / 60000.0
        else:
            start_time = struct.unpack(">f", file_bytes[rt_first_offset:rt_first_offset+4])[0] / 60000.0
            end_time = struct.unpack(">f", file_bytes[rt_last_offset:rt_last_offset+4])[0] / 60000.0
    except Exception:
        start_time = 0.0
        end_time = 60.0

    # Determine start of data
    if version in ("130", "30", "8", "81"):
        try:
            data_offset = (struct.unpack(">I", file_bytes[264:268])[0] - 1) * 512
            if data_offset <= 0 or data_offset >= len(file_bytes):
                data_offset = 6144
        except Exception:
            data_offset = 6144
    else:
        # Flat double/float files (version 179/181) always start data at offset 6144
        data_offset = 6144

    # Decode intensity values
    if version in ("130", "30", "8", "81"):
        intensity = decode_delta(file_bytes, data_offset) * scale + intercept
    else:
        # Flat doubles (8-byte LE floats)
        data_bytes = file_bytes[data_offset:]
        n = len(data_bytes) // 8
        y_values = struct.unpack(f"<{n}d", data_bytes[:n*8])
        intensity = np.array(y_values, dtype=np.float64) * scale + intercept

    n = len(intensity)
    if n > 1:
        rt = np.linspace(start_time, end_time, n)
    else:
        rt = np.array([start_time])

    meta = {
        "source": Path(filepath).name,
        "format": f"Agilent .ch (Version {version})",
        "points": n,
        "version": version,
        "unit": "pA"
    }
    return rt, intensity, meta


def load_csv_tsv(filepath: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """Parse a simple CSV/TSV file containing Time/RT and Intensity columns."""
    import csv
    rt = []
    intensity = []
    
    path = Path(filepath)
    suffix = path.suffix.lower()
    default_delimiters = ['\t', ',', ';'] if suffix == '.tsv' else [',', '\t', ';']
    
    with open(filepath, 'r', encoding='utf-8') as f:
        # Sniff delimiter from first line
        first_line = f.readline()
        f.seek(0)
        
        delimiter = ','
        for d in default_delimiters:
            if d in first_line:
                delimiter = d
                break
                
        reader = csv.reader(f, delimiter=delimiter)
        for row in reader:
            if not row or len(row) < 2:
                continue
            try:
                t_val = float(row[0].strip())
                i_val = float(row[1].strip())
                rt.append(t_val)
                intensity.append(i_val)
            except ValueError:
                continue
                
    rt = np.array(rt, dtype=np.float64)
    intensity = np.array(intensity, dtype=np.float64)
    
    if len(rt) > 0 and np.max(rt) > 100.0:
        rt = rt / 60.0
        
    meta = {
        "source": path.name,
        "format": f"CSV/TSV ({'Tab' if delimiter == '\t' else delimiter})",
        "unit": "Abundance"
    }
    return rt, intensity, meta


def _decode_qgd_scan(scan_bytes):
    """Decode one Shimadzu .qgd/.gcd scan (32B header + peak records).

    u16[10] (bytes 20:22) = encoding scan_type, u16[11] (bytes 22:24) = n_peaks.
    Types 1/2/3 are full-scan with mz_raw/20.0 Da:
      type 2: 4B/peak <HH (uint16 intensity)
      type 3: 5B/peak <H + uint24le intensity
      type 1: 6B/peak <HI (uint32 intensity)
    Type 0 (legacy SIM/MRM): 6B/peak <HI with mz_raw/100.0.
    Returns (mz_array, intensity_array).
    """
    mz_vals, int_vals = [], []
    if len(scan_bytes) < 32:
        return np.array(mz_vals, dtype=np.float64), np.array(int_vals, dtype=np.float64)
    peak_bytes = scan_bytes[32:]
    scan_type, n_peaks_hdr = struct.unpack("<HH", scan_bytes[20:24])
    if scan_type == 2:
        rec_size, mz_div = 4, 20.0
    elif scan_type == 3:
        rec_size, mz_div = 5, 20.0
    elif scan_type == 1:
        rec_size, mz_div = 6, 20.0
    else:
        rec_size, mz_div = 6, 100.0
    n_peaks = min(n_peaks_hdr, len(peak_bytes) // rec_size) if n_peaks_hdr else len(peak_bytes) // rec_size
    for p_idx in range(n_peaks):
        rec = peak_bytes[p_idx * rec_size : (p_idx + 1) * rec_size]
        mz_raw = struct.unpack("<H", rec[0:2])[0]
        if scan_type == 2:
            int_val = struct.unpack("<H", rec[2:4])[0]
        elif scan_type == 3:
            int_val = int.from_bytes(rec[2:5], "little")
        else:
            int_val = struct.unpack("<I", rec[2:6])[0]
        mz_vals.append(round(mz_raw / mz_div, 2))
        int_vals.append(float(int_val))
    return np.array(mz_vals, dtype=np.float64), np.array(int_vals, dtype=np.float64)


def load_qgd(filepath: str) -> tuple[np.ndarray, np.ndarray, dict, list]:
    """Load retention time, intensity arrays (TIC), metadata, and scan spectra from a Shimadzu GC-MS .qgd or .gcd file."""
    import olefile
    
    path = Path(filepath)
    ole = olefile.OleFileIO(filepath)
    
    idx_raw = ole.openstream(['GCMS Raw Data', 'Spectrum Index']).read()
    if len(idx_raw) % 16 == 2:
        idx_raw = idx_raw[2:]
    ms_raw = ole.openstream(['GCMS Raw Data', 'MS Raw Data']).read()
    rt_raw = ole.openstream(['GCMS Raw Data', 'Retention Time']).read()
    tic_raw = ole.openstream(['GCMS Raw Data', 'TIC Data']).read()
    
    rts_all = np.frombuffer(rt_raw, dtype=np.uint32) / 60000.0
    tic_u32 = np.frombuffer(tic_raw, dtype=np.uint32)[0::2]
    ms_tics = tic_u32[1::2].astype(np.float64)
    ms_rts = rts_all[1::2]
    
    n_scans = min(len(ms_rts), len(idx_raw) // 16)
    ms_rts = ms_rts[:n_scans]
    ms_tics = ms_tics[:n_scans]
    spectra_data = []
    
    for i in range(n_scans):
        offset, _, end_offset, _ = struct.unpack('<IIII', idx_raw[i*16 : (i+1)*16])
        scan_bytes = ms_raw[offset:end_offset]
        
        mz_arr, int_arr = _decode_qgd_scan(scan_bytes)
        mz_vals, int_vals = mz_arr.tolist(), int_arr.tolist()
                
        spectra_data.append((np.array(mz_vals, dtype=np.float64), np.array(int_vals, dtype=np.float64)))
        
    meta = {
        "source": path.name,
        "format": "Shimadzu GC-MS (.qgd)",
        "unit": "Abundance",
        "points": n_scans
    }
    ole.close()
    return ms_rts, ms_tics, meta, spectra_data


def load_any_file(filepath: str) -> tuple[np.ndarray, np.ndarray, dict]:
    """
    Unified loader that routes to the correct format parser (.cdf, .mzml, .xms, .qgd, or .ch) 
    based on the file suffix. Serves as a single entry point for all raw instrument files.
    """
    path = Path(filepath)
    if path.is_dir():
        ch_files = list(path.glob("*.ch")) + list(path.glob("*.CH"))
        if ch_files:
            filepath = str(ch_files[0])
            path = Path(filepath)
        else:
            raise FileNotFoundError(f"No .ch files found in directory {filepath}")

    suffix = path.suffix.lower()
    if suffix == ".mzml":
        rt, intensity, meta, _ = load_mzml(str(path))
    elif suffix in (".xms", ".sms"):
        rt, intensity, meta, _ = load_xms(str(path))
    elif suffix in (".qgd", ".gcd"):
        rt, intensity, meta, _ = load_qgd(str(path))
    elif suffix in (".ch", ".CH"):
        rt, intensity, meta = load_agilent_ch(str(path))
    elif suffix in (".csv", ".tsv"):
        rt, intensity, meta = load_csv_tsv(str(path))
    else:
        rt, intensity, meta = load_cdf(str(path))
    return rt, intensity, meta



def als_baseline(y: np.ndarray, lam: float = 1e6, p: float = 0.01, n_iter: int = 10) -> np.ndarray:
    """Asymmetric Least Squares baseline estimation (Eilers & Boelens 2005).
    Separates slowly-varying baseline drift from sharp chromatographic peaks."""
    m = len(y)
    D = sparse.diags([1, -2, 1], [0, -1, -2], shape=(m, m - 2), dtype=np.float64)
    H = lam * D.dot(D.T).tocsc()
    w = np.ones(m)
    for _ in range(n_iter):
        W = sparse.spdiags(w, 0, m, m)
        Z = W + H
        baseline = spsolve(Z, w * y)
        w = np.where(y > baseline, p, 1 - p)
    return baseline


def detect_peaks(rt: np.ndarray, corrected: np.ndarray,
                 height_pct: float = 0.01, distance_pts: int = 10,
                 prominence_pct: float = 0.005) -> list[dict]:
    """Find chromatographic peaks in baseline-corrected signal.
    height_pct and prominence_pct are fractions of max corrected intensity.
    Adaptive thresholds: caps relative threshold and smooths detection only (raw corrected kept for area)."""
    max_val = corrected.max()
    if max_val <= 0:
        return []

    n = len(corrected)
    if n >= 15:
        win, poly = 7, 2
    elif n >= 11:
        win, poly = 5, 2
    else:
        win, poly = 3, 1
    smooth = savgol_filter(corrected, win, poly) if n >= win else corrected

    if max_val > 1e6:
        height_cap = max(10000.0, max_val * 0.004)
        prom_cap = max(5000.0, max_val * 0.002)
    else:
        height_cap, prom_cap = 10000.0, 5000.0

    height_threshold = min(max_val * height_pct, height_cap)
    prominence_threshold = min(max_val * prominence_pct, prom_cap)

    dt = float(np.median(np.diff(rt))) if n > 1 else 0.006
    eff_dist = max(distance_pts, int(round(0.025 / dt))) if dt > 0 else distance_pts

    indices, props = find_peaks(
        smooth,
        height=height_threshold,
        distance=eff_dist,
        prominence=prominence_threshold,
    )

    d2 = np.diff(corrected, n=2) if n >= 5 else np.array([0.0])
    mad_d2 = float(np.median(np.abs(d2 - np.median(d2))))
    noise_sigma = mad_d2 / (0.67449 * np.sqrt(6.0))

    peaks = []
    for i, idx in enumerate(indices):
        left = int(props["left_bases"][i])
        right = int(props["right_bases"][i])

        # Ignore high-frequency noise spikes or electrical artifacts under 3 scan points wide
        if (right - left) < 3:
            continue

        if noise_sigma > 0:
            flank_base = 0.5 * (float(corrected[left]) + float(corrected[right]))
            if (float(corrected[idx]) - flank_base) < 3.0 * noise_sigma:
                continue

        area = float(np.trapezoid(y=corrected[left : right + 1].clip(min=0), x=rt[left : right + 1]))
        peaks.append({
            "peak_index": int(idx),
            "retention_time": round(float(rt[idx]), 4),
            "peak_height_mAU": round(float(corrected[idx]), 4),
            "peak_area_mAU": round(area, 4),
            "rt_start": round(float(rt[left]), 4),
            "rt_end": round(float(rt[right]), 4),
        })
    return peaks


def validate_total_area(rt: np.ndarray, corrected: np.ndarray, peaks: list[dict]) -> float:
    """Cross-check: total trapezoid area of full corrected signal vs sum of peak areas."""
    total = float(np.trapezoid(y=corrected.clip(min=0), x=rt))
    peak_sum = sum(p["peak_area_mAU"] for p in peaks)
    return round(total, 4), round(peak_sum, 4)


def _v2_chroma_peak_dict(p: object) -> dict:
    return {
        "peak_index": int(p.apex_scan),
        "retention_time": round(float(p.rt_min), 4),
        "peak_height_mAU": round(float(p.height), 4),
        "peak_area_mAU": round(float(p.area), 4),
        "peak_start_time": round(float(p.rt_start), 4),
        "peak_end_time": round(float(p.rt_end), 4),
        "rt_start": round(float(p.rt_start), 4),
        "rt_end": round(float(p.rt_end), 4),
        "mz_values": [round(float(m), 2) for m in (p.mz_values or [])],
        "intensity_values": [round(float(v), 1) for v in (p.intensity_values or [])],
        "mixed": bool(p.mixed),
        "flank_purity": round(float(p.flank_purity), 4),
        "width_scans": float(p.width_scans),
    }


def _parse_cdf_v2(filepath: str) -> dict:
    """NetCDF-MS / NetCDF-FID extraction via isolated chroma_phase3.parse_cdf_v2."""
    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)  # root-level chroma_phase3 layout (Phase B Package 1)
    from chroma_phase3.parse_cdf_v2 import detect_peaks as detect_peaks_v2, read_cdf

    resolved = str(Path(filepath).resolve())
    sample_id = Path(filepath).stem
    data = read_cdf(resolved)
    rt = np.asarray(data.get("rt_min", np.array([])), float)
    tic = np.asarray(data.get("tic", np.array([])), float)
    scans = data.get("scans", [])
    fid = bool(data.get("fid", False))
    meta = {
        "source": Path(filepath).name,
        "format": "NetCDF-FID" if fid else "NetCDF-MS",
        "n_scans": int(data.get("n_scans", 0)),
        "source_file": resolved,
    }
    if data.get("error"):
        meta["read_error"] = data["error"]

    peaks = detect_peaks_v2(rt, tic, scans) if len(tic) > 4 else []
    peak_dicts = []
    for p in peaks:
        d = _v2_chroma_peak_dict(p)
        if fid:
            d["mz_values"] = [0.0]
            d["intensity_values"] = [round(float(p.height), 1)]
        peak_dicts.append(d)

    total_area = float(np.trapezoid(np.maximum(tic, 0), rt)) if len(rt) > 1 else 0.0
    peak_sum = float(sum(d["peak_area_mAU"] for d in peak_dicts))
    return {
        "sample_id": sample_id,
        "retention_time": [round(float(t), 4) for t in rt],
        "peaks": peak_dicts,
        "peak_area_mAU": [d["peak_area_mAU"] for d in peak_dicts],
        "baseline_corrected": True,
        "trapz_validation": {
            "total_signal_area": round(total_area, 4),
            "sum_peak_areas": round(peak_sum, 4),
            "n_peaks": len(peak_dicts),
        },
        "meta": meta,
        "_scans_rt": rt,
        "_scans_mzinten": scans,
    }


def parse_cdf(filepath: str) -> dict:
    """Full pipeline: NetCDF via Phase 3 v2; legacy formats via original loaders."""
    import zipfile

    filepath_path = Path(filepath)
    original_filepath_path = filepath_path

    if filepath_path.is_dir():
        ch_files = list(filepath_path.glob("*.ch")) + list(filepath_path.glob("*.CH"))
        if ch_files:
            filepath_path = ch_files[0]
            filepath = str(filepath_path)
            original_filepath_path = filepath_path

    suffix = filepath_path.suffix.lower()

    is_zip = False
    if suffix == ".dx":
        is_zip = True
    elif filepath_path.is_file():
        try:
            with open(filepath_path, "rb") as f_check:
                if f_check.read(4) == b"PK\x03\x04":
                    is_zip = True
        except Exception:
            pass

    if not is_zip and suffix == ".cdf":
        return _parse_cdf_v2(str(filepath_path))
            
    temp_ch_path = None
    if is_zip:
        with zipfile.ZipFile(filepath, "r") as z:
            ch_files = [name for name in z.namelist() if name.lower().endswith(".ch")]
            if not ch_files:
                raise ValueError(f"No .CH files found in DX archive: {filepath_path.name}")
            # Extract the first .CH file to raw_data directory under a temp name
            extracted_name = f"temp_extracted_{Path(ch_files[0]).name}"
            temp_ch_path = filepath_path.parent / extracted_name
            with open(temp_ch_path, "wb") as f_out:
                f_out.write(z.read(ch_files[0]))
            # Update filepath and filepath_path to point to the temporary extracted file
            filepath = str(temp_ch_path)
            filepath_path = temp_ch_path
            suffix = ".ch"

    spectra_data = None
    if suffix == ".mzml":
        rt, intensity, meta, spectra_data = load_mzml(filepath)
    elif suffix in (".xms", ".sms"):
        rt, intensity, meta, spectra_data = load_xms(filepath)
    elif suffix in (".qgd", ".gcd"):
        rt, intensity, meta, spectra_data = load_qgd(filepath)
    elif suffix in (".ch", ".CH", ".uv", ".fid"):
        rt, intensity, meta = load_agilent_ch(filepath)
    elif suffix in (".csv", ".tsv"):
        rt, intensity, meta = load_csv_tsv(filepath)
    else:
        rt, intensity, meta = load_cdf(filepath)

    baseline = None
    corrected = intensity
    peaks = []
    total_area = 0.0
    peak_sum = 0.0

    if len(intensity) >= 3:
        baseline = als_baseline(intensity)
        corrected = intensity - baseline
        peaks = detect_peaks(rt, corrected)

        if suffix in (".mzml", ".xms", ".sms", ".qgd", ".gcd"):
            if spectra_data:
                for p in peaks:
                    idx = p["peak_index"]
                    if idx < len(spectra_data):
                        mz_vals, int_vals = spectra_data[idx]
                        if len(mz_vals) > 0:
                            p["mz_values"] = [round(float(m), 2) for m in mz_vals]
                            p["intensity_values"] = [round(float(val), 1) for val in int_vals]

        elif suffix in (".ch", ".CH", ".uv", ".fid", ".csv", ".tsv") or meta.get("format") == "NetCDF-1D":
            # For FID/CSV/TSV signals, there are no mass spectra fragments.
            # We set default peak mz/intensity values to represent FID detection.
            for p in peaks:
                p["mz_values"] = [0.0]
                p["intensity_values"] = [round(p["peak_height_mAU"], 1)]
        else:
            ds = nc.Dataset(filepath, "r")
            if "scan_index" in ds.variables and "mass_values" in ds.variables and "intensity_values" in ds.variables and "point_count" in ds.variables:
                for p in peaks:
                    idx = p["peak_index"]
                    if idx < len(ds.variables["scan_index"]):
                        start_ptr = int(ds.variables["scan_index"][idx])
                        count = int(ds.variables["point_count"][idx])
                        if count > 0:
                            p["mz_values"] = [round(float(m), 2) for m in ds.variables["mass_values"][start_ptr : start_ptr + count]]
                            p["intensity_values"] = [round(float(val), 1) for val in ds.variables["intensity_values"][start_ptr : start_ptr + count]]
            else:
                # Fallback for NetCDF files without mass spectra
                for p in peaks:
                    p["mz_values"] = [0.0]
                    p["intensity_values"] = [round(p["peak_height_mAU"], 1)]
            ds.close()

        total_area, peak_sum = validate_total_area(rt, corrected, peaks)

    # Clean up temp extracted file if we used one
    if temp_ch_path and temp_ch_path.exists():
        try:
            temp_ch_path.unlink()
        except Exception:
            pass

    sample_id = original_filepath_path.stem

    result = {
        "sample_id": sample_id,
        "retention_time": [round(float(t), 4) for t in rt],
        "peaks": peaks,
        "peak_area_mAU": [p["peak_area_mAU"] for p in peaks],
        "baseline_corrected": True if baseline is not None else False,
        "trapz_validation": {
            "total_signal_area": total_area,
            "sum_peak_areas": peak_sum,
            "n_peaks": len(peaks),
        },
        "meta": meta,
    }
    return result


def main():
    try:
        import watchdog
        watchdog.ensure_services_running()
    except Exception as e:
        print(f"[WATCHDOG ERROR] Could not run service check: {e}")

    if len(sys.argv) < 2:
        cdf_dir = Path(r"C:\chroma-agent-alpha\raw_data")
        files = (list(cdf_dir.glob("*.cdf")) + list(cdf_dir.glob("*.CDF")) + 
                 list(cdf_dir.glob("*.mzml")) + list(cdf_dir.glob("*.mzML")) +
                 list(cdf_dir.glob("*.qgd")) + list(cdf_dir.glob("*.QGD")) +
                 list(cdf_dir.glob("*.gcd")) + list(cdf_dir.glob("*.GCD")) +
                 list(cdf_dir.glob("*.xms")) + list(cdf_dir.glob("*.XMS")) +
                 list(cdf_dir.glob("*.sms")) + list(cdf_dir.glob("*.SMS")) +
                 list(cdf_dir.glob("*.ch")) + list(cdf_dir.glob("*.CH")) +
                 list(cdf_dir.glob("*.d")) + list(cdf_dir.glob("*.D")))
        if not files:
            print(f"Usage: python parse_cdf.py <file.cdf/.mzml/.xms>")
            print(f"   or: place chromatogram files in {cdf_dir}")
            sys.exit(1)
    else:
        files = [Path(a) for a in sys.argv[1:]]

    base_dir = Path(os.environ.get("CHROMA_BASE_DIR", Path(__file__).resolve().parent.parent))
    out_dir = base_dir / "processed" / ".cache"
    out_dir.mkdir(parents=True, exist_ok=True)

    for f in files:
        print(f"[PARSE] {f.name}")
        result = parse_cdf(str(f))
        clean = {k: v for k, v in result.items() if not k.startswith("_")}
        out_path = out_dir / f"{clean['sample_id']}.json"
        with open(out_path, "w") as fp:
            json.dump(clean, fp, indent=2)
        n = clean["trapz_validation"]["n_peaks"]
        total = clean["trapz_validation"]["total_signal_area"]
        print(f"  -> {n} peaks | total area {total:.2f} mAU*min | {out_path.name}")


if __name__ == "__main__":
    main()
