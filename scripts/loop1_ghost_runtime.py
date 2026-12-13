"""
loop1_ghost_runtime.py
Antigravity (Macro Brain) Ghost Runtime Framework.
Usage: python loop1_ghost_runtime.py <target_script.py>

Purpose: 
Validates Claude Code's scripts (Loop 1) before production deployment.
Tests for module imports, syntax, deprecation warnings (e.g. np.trapz), and schema matching.
Outputs PASS/FAIL strictly aligned with CHROMA-AGENT-ALPHA Loop 1 protocol.
"""

import sys
import importlib.util
import warnings
import traceback
import json
from pathlib import Path

def validate_script(script_path: str):
    print(f"=== LOOP 1 GHOST RUNTIME VAL: {script_path} ===")
    path = Path(script_path)
    
    if not path.exists():
        print(f"[LOOP1] val: FAIL — {path.name} — File not found — [DATE]")
        return False

    module_name = path.stem
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    
    if spec is None or spec.loader is None:
        print(f"[LOOP1] val: FAIL — {path.name} — Cannot load module spec — [DATE]")
        return False

    module = importlib.util.module_from_spec(spec)
    
    try:
        # Catch deprecation warnings (e.g., numpy)
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            
            # Execute the module to check for syntax and import errors
            spec.loader.exec_module(module)
            
            # Check warnings
            for warning in w:
                if issubclass(warning.category, DeprecationWarning):
                    filename = str(warning.filename)
                    # Ignore warnings from external packages (site-packages or venv)
                    if "site-packages" not in filename and "venv" not in filename:
                        print(f"[LOOP1] val: FAIL — {path.name} — DeprecationWarning: {warning.message} — [DATE]")
                        return False
                
    except ImportError as e:
        print(f"[LOOP1] val: FAIL — {path.name} — ImportError: {str(e)} — [DATE]")
        return False
    except Exception as e:
        err_msg = "".join(traceback.format_exception_only(type(e), e)).strip()
        print(f"[LOOP1] val: FAIL — {path.name} — Runtime crash: {err_msg} — [DATE]")
        return False

    # Phase 3 contract checks (no matchms / torch_geometric requirements)
    if module_name == "spectral_match":
        if not hasattr(module, 'match_peaks') or not hasattr(module, 'match_query'):
            print(f"[LOOP1] val: FAIL \u2014 {path.name} \u2014 Phase 3 spectral_match contract missing (match_peaks/match_query) \u2014 [DATE]")
            return False

    elif module_name == "gnn_deconv":
        if not hasattr(module, 'deconvolve_peaks') or not hasattr(module, 'deconv_region'):
             print(f"[LOOP1] val: FAIL \u2014 {path.name} \u2014 Phase 3 gnn_deconv contract missing (deconvolve_peaks/deconv_region) \u2014 [DATE]")
             return False
        if hasattr(module, 'PeakDeconvGCN') or hasattr(module, 'GCNConv'):
             print(f"[LOOP1] val: FAIL \u2014 {path.name} \u2014 GCN remnants present (Phase 3 uses NNLS/VarPro-EMG) \u2014 [DATE]")
             return False

    print(f"[LOOP1] val: PASS — {path.name} — No import or syntax errors — [DATE]")
    return True

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python loop1_ghost_runtime.py <path_to_script.py>")
        sys.exit(1)
        
    validate_script(sys.argv[1])
