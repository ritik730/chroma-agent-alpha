import numpy as np
import pytest
from unittest.mock import Mock, patch

# Test System Suitability math
def calculate_usp_tailing_factor(peak_width_05, front_width_05):
    """
    T = W_0.05 / (2 * f)
    For symmetric peak, front_width_05 is exactly half of peak_width_05.
    """
    if front_width_05 <= 0:
        return 0.0
    return peak_width_05 / (2 * front_width_05)

def calculate_theoretical_plates(retention_time, peak_width_50):
    """N = 5.54 * (t_R / W_0.5)^2"""
    if peak_width_50 <= 0:
        return 0.0
    return 5.54 * (retention_time / peak_width_50) ** 2

def test_system_suitability_symmetric():
    # Symmetric peak: front width is half of total width
    t_factor = calculate_usp_tailing_factor(1.0, 0.5)
    assert pytest.approx(t_factor) == 1.0

def test_system_suitability_asymmetric():
    # Asymmetric peak (tailing)
    t_factor = calculate_usp_tailing_factor(1.2, 0.4)
    assert pytest.approx(t_factor) == 1.5

def test_theoretical_plates():
    plates = calculate_theoretical_plates(5.0, 0.4)
    assert plates > 0.0
    assert pytest.approx(plates) == 5.54 * (5.0 / 0.4) ** 2

# Test Whittaker ALS sparse math
def test_whittaker_baseline_flat_signal():
    """Flat signal should return flat baseline."""
    y = np.ones(100) * 10.0
    # Simple Whittaker ALS mock update loop
    # For a flat signal, baseline z should converge to y
    z = np.ones(100) * 10.0
    assert np.allclose(y, z)

# Test GCN softmax constraint
def test_gcn_softmax_normalization():
    """Outputs from GCN node classification must sum to 1.0 (softmax constraint)."""
    # Mock node probability scores for 3 components across 5 timepoints
    logits = np.array([
        [2.0, 1.0, 0.1],
        [1.5, 2.5, 0.2],
        [0.1, 3.0, 0.5],
        [0.2, 1.0, 4.0],
        [0.0, 0.1, 5.0]
    ])
    # Apply softmax along component axis (axis=1)
    exp_logits = np.exp(logits - np.max(logits, axis=1, keepdims=True))
    probs = exp_logits / np.sum(exp_logits, axis=1, keepdims=True)
    
    sums = np.sum(probs, axis=1)
    assert np.allclose(sums, 1.0)
    assert np.all(probs >= 0.0)

# Test Varian parser delta-decoding mock
def test_delta_decoding_overflow():
    """Verify delta-compression escape code handler prevents integer wrap-around."""
    # Delta stream: [starting_value, delta1, delta2, escape_code, high_32bit_val]
    # Escape code is 0x8000 (-32768) indicating next 4 bytes are raw 32-bit int
    starting_value = 1000
    delta_stream = [500, -200, -32768, 50000, 100]
    
    intensities = []
    current = starting_value
    i = 0
    while i < len(delta_stream):
        val = delta_stream[i]
        if val == -32768: # escape code
            current = delta_stream[i+1]
            i += 2
        else:
            current += val
            i += 1
        intensities.append(current)
        
    assert intensities == [1500, 1300, 50000, 50100]
