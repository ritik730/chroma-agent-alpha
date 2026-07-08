import os
import sys
import requests
from pathlib import Path

TEST_FILES = {
    "1": {
        "name": "CirA.raw",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/CirA.raw",
        "desc": "Thermo Fisher Scientific .raw chromatography format (1.4 MB)"
    },
    "2": {
        "name": "DCM1.SMS",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/DCM1.SMS",
        "desc": "Varian Workstation .SMS GC-MS format (2.8 MB)"
    },
    "3": {
        "name": "STRD15.SMS",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/STRD15.SMS",
        "desc": "Varian Workstation .SMS GC-MS format (2.4 MB)"
    },
    "4": {
        "name": "chemstation_179_mustang.ch",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/chemstation_179_mustang.ch",
        "desc": "Agilent ChemStation .ch GC-FID format (95 KB)"
    },
    "5": {
        "name": "chemstation_130.ch",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/chemstation_130.ch",
        "desc": "Agilent ChemStation .ch format (70 KB)"
    },
    "6": {
        "name": "chemstation_81.ch",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/chemstation_81.ch",
        "desc": "Agilent ChemStation .ch format (8 KB)"
    },
    "7": {
        "name": "openlab_179.ch",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/openlab_179.ch",
        "desc": "Agilent OpenLab .ch format (90 KB)"
    },
    "8": {
        "name": "agilent.dx",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/agilent.dx",
        "desc": "Agilent JCAMP-DX .dx format (150 KB)"
    },
    "9": {
        "name": "MeOH1.dx",
        "url": "https://raw.githubusercontent.com/ethanbass/chromConverterExtraTests/main/inst/MeOH1.dx",
        "desc": "JCAMP-DX .dx format (32 KB)"
    },
    "10": {
        "name": "TMT_Erwinia_1uLSike_Top10HCD_isol2_45stepped_60min_01.raw",
        "url": "https://ftp.pride.ebi.ac.uk/pride/data/archive/2012/03/PXD000001/TMT_Erwinia_1uLSike_Top10HCD_isol2_45stepped_60min_01.raw",
        "desc": "Thermo Fisher Scientific .raw format (220 MB - Large file)"
    },
    "11": {
        "name": "T122_log_K_C1_IDA_1.wiff",
        "url": "https://ftp.pride.ebi.ac.uk/pride/data/archive/2014/11/PXD000922/T122_log_K_C1_IDA_1.wiff",
        "desc": "AB Sciex .wiff format metadata file (29.5 MB)"
    },
    "12": {
        "name": "T122_log_K_C1_IDA_1.wiff.scan",
        "url": "https://ftp.pride.ebi.ac.uk/pride/data/archive/2014/11/PXD000922/T122_log_K_C1_IDA_1.wiff.scan",
        "desc": "AB Sciex .wiff.scan format spectral data file (1.2 GB - Warning: very large file)"
    }
}

def download_file(choice, dest_dir):
    file_info = TEST_FILES.get(choice)
    if not file_info:
        print("Invalid choice.")
        return False
        
    dest_path = Path(dest_dir) / file_info["name"]
    print(f"Downloading {file_info['name']} ({file_info['desc']})...")
    print(f"URL: {file_info['url']}")
    
    try:
        response = requests.get(file_info["url"], stream=True)
        response.raise_for_status()
        
        total_size = int(response.headers.get('content-length', 0))
        block_size = 1024 * 1024  # 1 MB blocks
        
        with open(dest_path, "wb") as f:
            downloaded = 0
            for data in response.iter_content(block_size):
                f.write(data)
                downloaded += len(data)
                if total_size:
                    percent = (downloaded / total_size) * 100
                    print(f"Progress: {percent:.1f}% ({downloaded / (1024*1024):.1f} MB / {total_size / (1024*1024):.1f} MB)", end='\r')
                else:
                    print(f"Downloaded: {downloaded / (1024*1024):.1f} MB", end='\r')
        print("\nDownload complete!")
        print(f"Saved to: {dest_path.absolute()}")
        return True
    except Exception as e:
        print(f"\nFailed to download file: {e}")
        return False

def main():
    dest_dir = "C:/chroma-agent-alpha/raw_data"
    
    if len(sys.argv) > 1:
        choice = sys.argv[1]
        if choice in TEST_FILES:
            download_file(choice, dest_dir)
            return
            
    print("=== Chromatography Test Files Downloader ===")
    for k, v in TEST_FILES.items():
        print(f" [{k:2}] {v['name']} - {v['desc']}")
        
    choice = input("\nSelect a file to download (1-12): ").strip()
    if choice in TEST_FILES:
        download_file(choice, dest_dir)
    else:
        print("Invalid selection.")

if __name__ == "__main__":
    main()
