import os
import struct
import numpy as np
import zipfile
from io import BytesIO
from pathlib import Path

# Segmented delta decoder for Agilent ChemStation version 130/30/8/81
def decode_delta(file_bytes, offset):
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

def parse_file(filepath):
    path = Path(filepath)
    suffix = path.suffix.lower()
    
    with open(path, 'rb') as f:
        file_bytes = f.read()
        
    if file_bytes.startswith(b'PK\x03\x04'):
        print(f'[DX ZIP Archive] {path.name}')
        # OpenLab DX ZIP archive, extract the first .CH file inside
        with zipfile.ZipFile(path, 'r') as z:
            ch_names = [name for name in z.namelist() if name.lower().endswith('.ch')]
            if not ch_names:
                raise ValueError(f'No .CH file found in DX archive {path.name}')
            ch_data = z.read(ch_names[0])
            print(f'  → Extracted {ch_names[0]} ({len(ch_data)} bytes)')
            # Parse ch_data bytes
            return parse_ch_bytes(ch_data, ch_names[0])
            
    if suffix in ('.ch', '.CH'):
        return parse_ch_bytes(file_bytes, path.name)
    elif suffix in ('.sms', '.SMS', '.xms', '.XMS'):
        return parse_varian_bytes(file_bytes, path.name)
    else:
        print(f'Skipping other format: {path.name}')
        return None

def parse_ch_bytes(file_bytes, filename):
    version_len = file_bytes[0]
    version = file_bytes[1:1+version_len].decode('ascii', errors='ignore')
    print(f'[AGILENT CH] {filename} | Version: {version}')
    
    # Try reading RT range and scaling factor
    try:
        start_time = struct.unpack('>f', file_bytes[282:286])[0]
        end_time = struct.unpack('>f', file_bytes[286:290])[0]
    except Exception:
        start_time = 0.0
        end_time = 60.0
        
    try:
        scale = struct.unpack('>d', file_bytes[580:588])[0]
    except Exception:
        scale = 1.333e-4
        
    offset_val = (struct.unpack('>I', file_bytes[264:268])[0] - 1) * 512
    if offset_val <= 0 or offset_val >= len(file_bytes):
        offset_val = 6144
        
    if version in ('130', '30', '8', '81'):
        intensity = decode_delta(file_bytes, offset_val) * scale
    else:
        # Version 179/181 or default flat doubles
        data_bytes = file_bytes[offset_val:]
        n = len(data_bytes) // 8
        y_values = struct.unpack(f'< {n}d', data_bytes[:n*8])
        intensity = np.array(y_values, dtype=np.float64) * scale
        
    n = len(intensity)
    rt = np.linspace(start_time, end_time, n) if n > 1 else np.array([start_time])
    print(f'  → Read {n} values | RT: {rt[0]:.4f} - {rt[-1]:.4f} min | Int: {intensity.min():.1f} - {intensity.max():.1f}')
    return rt, intensity

def parse_varian_bytes(file_bytes, filename):
    print(f'[VARIAN MS] {filename}')
    f = open('C:/chroma-agent-alpha/raw_data/' + filename, 'rb')
    f.seek(38)
    msdata = None
    for _ in range(64):
        data = f.read(50)
        if len(data) < 50:
            break
        start, end, _ = struct.unpack('<IIH', data[:10])
        name = data[18:50].split(b'\x00')[0].decode('ascii', errors='ignore')
        if name == 'MSData':
            msdata = (start, end)
            break
    if not msdata:
        raise ValueError('MSData section not found in Varian file')
        
    msdata_bytes = file_bytes[msdata[0]:msdata[1]]
    f_mem = BytesIO(msdata_bytes)
    
    # Read scan count from MSData header
    f_mem.seek(30)
    n_scan = struct.unpack('<H', f_mem.read(2))[0]
    
    # Parse chromatograms table
    f_mem.seek(184)
    rts = []
    tics = []
    bpcs = []
    for _ in range(n_scan):
        rec = f_mem.read(39)
        scan = struct.unpack('<I', rec[0:4])[0]
        rt = struct.unpack('<d', rec[4:12])[0]
        tic = struct.unpack('<I', rec[14:18])[0]
        bpc = struct.unpack('<I', rec[24:28])[0]
        rts.append(rt)
        tics.append(tic)
        bpcs.append(bpc)
        
    # Find acq_delay
    zeros = [i for i, t in enumerate(tics) if t == 0]
    acq_delay = max(zeros) + 1 if zeros else 0
    
    # Parse spectra stream
    from parse_cdf import skip_null_bytes, read_ms_block
    skip_null_bytes(f_mem)
    
    n_scans_to_read = n_scan - acq_delay
    spectra = []
    for i in range(n_scans_to_read):
        spec = read_ms_block(f_mem)
        skip_null_bytes(f_mem)
        filtered = [(mz, val) for mz, val in spec if 45.0 <= mz <= 650.0]
        spectra.append(filtered)
        
    print(f'  → Read {n_scan} chromatogram scans, {n_scans_to_read} spectra scans | RT: {rts[0]:.4f} - {rts[-1]:.4f} min')
    return rts, tics, spectra

def main():
    raw_dir = Path('C:/chroma-agent-alpha/raw_data')
    for f in raw_dir.iterdir():
        if f.suffix.lower() in ('.sms', '.xms', '.ch', '.dx'):
            try:
                parse_file(f)
            except Exception as e:
                print(f'  → FAILED to parse {f.name}: {e}')

if __name__ == '__main__':
    main()
