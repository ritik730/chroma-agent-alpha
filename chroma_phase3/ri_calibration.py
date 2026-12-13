"""Van den Dool & Kratz (1963) linear retention index calibration.

Piecewise-linear interpolation between bracketing n-alkanes on a temperature-
programmed run: RI(x) = 100*n + 100*(t_x - t_n)/(t_{n+1} - t_n) for t_n <= t_x < t_{n+1}.
Operator's alkane ladder .cdf plugs in via `from_alkane_peaks(carbons, rt_min)` or
by supplying sorted (carbon, rt) pairs directly.
"""
from __future__ import annotations
import warnings
import numpy as np


class KovatsCalibrator:
    def __init__(self, alkane_carbons, alkane_rt_min, *, extrapolate="clamp"):
        carbons = np.asarray(alkane_carbons, dtype=float).ravel()
        rts = np.asarray(alkane_rt_min, dtype=float).ravel()
        if carbons.shape != rts.shape or carbons.size < 2:
            raise ValueError("need >=2 paired alkane (carbon, rt) points")
        order = np.argsort(rts)
        carbons, rts = carbons[order], rts[order]
        if np.any(np.diff(rts) <= 0):
            raise ValueError("alkane rt values must be strictly increasing")
        if np.any(np.diff(carbons) <= 0):
            raise ValueError("alkane carbon numbers must be strictly increasing with rt")
        self.carbons = carbons
        self.rt_min = rts
        self.extrapolate = extrapolate  # "clamp" | "linear" | "nan"

    @classmethod
    def from_alkane_peaks(cls, carbons, rt_min, **kw):
        return cls(carbons, rt_min, **kw)

    def ri(self, rt_query):
        """Map retention time(s) to Kovats RI. Scalars -> float, arrays -> ndarray."""
        scalar = np.ndim(rt_query) == 0
        t = np.atleast_1d(np.asarray(rt_query, dtype=float))
        out = np.interp(t, self.rt_min, self.carbons * 100.0)
        lo, hi = self.rt_min[0], self.rt_min[-1]
        below, above = t < lo, t > hi
        if np.any(below | above):
            warnings.warn(
                f"KovatsCalibrator: rt outside ladder range [{lo}, {hi}]; extrapolate={self.extrapolate}",
                UserWarning, stacklevel=2)
            if self.extrapolate == "linear":
                for mask, edge in ((below, 0), (above, -1)):
                    if not mask.any():
                        continue
                    i0 = edge if edge == 0 else -2
                    slope = (self.carbons[i0 + 1] - self.carbons[i0]) * 100.0 / (self.rt_min[i0 + 1] - self.rt_min[i0])
                    out[mask] = self.carbons[edge] * 100.0 + slope * (t[mask] - self.rt_min[edge])
            elif self.extrapolate == "nan":
                out[below | above] = np.nan
            # "clamp": np.interp already clamps to end RI values
        return float(out[0]) if scalar else out

    # alias matching Van den Dool & Kratz naming
    def retention_index(self, rt_query):
        return self.ri(rt_query)

    def __call__(self, rt_query):
        return self.ri(rt_query)
