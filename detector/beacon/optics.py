"""Daylight radiometry shared by the link- and power-budget studies.

Coarse, piecewise-linear textbook spectra (5 nm grid). Ratios between configurations are good
to about +/-2x; absolute values are order of magnitude. The OV9281's visible QE is ASSUMED;
QE(940)/QE(850) = 0.5 follows the datasheet sensitivities.
"""
from __future__ import annotations

import numpy as np

LAM = np.arange(400, 1001, 5.0)       # wavelength grid (nm)
DLAM = 5.0


def _curve(points):
    """Piecewise-linear curve through (nm, value) points, sampled on LAM."""
    return np.interp(LAM, [p[0] for p in points], [p[1] for p in points])


# clear-sky global irradiance on the ground, noon, mid-latitude (relative; water-vapour dip at 940 nm)
E_SUN = _curve([(400, 1.10), (450, 1.45), (500, 1.50), (550, 1.50), (600, 1.48), (650, 1.42), (700, 1.30),
                (750, 1.18), (800, 1.08), (850, 0.98), (890, 0.85), (900, 0.70), (920, 0.45), (940, 0.35),
                (960, 0.50), (980, 0.65), (1000, 0.68)])

# Lambertian ground reflectance
GROUNDS = {
    "grass": _curve([(400, 0.04), (500, 0.05), (550, 0.11), (600, 0.07), (660, 0.04), (690, 0.05), (720, 0.25),
                     (750, 0.45), (800, 0.48), (900, 0.48), (1000, 0.46)]),   # red dip, NIR plateau
    "concrete": _curve([(400, 0.20), (600, 0.28), (800, 0.32), (1000, 0.34)]),
    "asphalt": _curve([(400, 0.06), (700, 0.08), (1000, 0.10)]),
    "soil": _curve([(400, 0.08), (600, 0.15), (800, 0.22), (1000, 0.27)]),
}

# quantum efficiency of the mono OV9281 without an IR-cut filter
QE = _curve([(400, 0.35), (500, 0.55), (600, 0.58), (700, 0.52), (800, 0.42), (850, 0.36), (900, 0.27),
             (940, 0.18), (1000, 0.08)])

NO_FILTER = np.ones_like(LAM)


def bandpass(center: float, fwhm: float = 50.0, peak: float = 0.9) -> np.ndarray:
    """Ideal band-pass filter transmission."""
    return np.where(np.abs(LAM - center) <= fwhm / 2, peak, 0.0)


def footprint(height_m: float, hfov_deg: float = 70.0, width_px: int = 1280) -> float:
    """Ground size of one pixel (m) for a nadir camera."""
    return 2 * height_m * np.tan(np.radians(hfov_deg / 2)) / width_px


def contrast(intensity_w_sr: float, led_nm: float, filt: np.ndarray, ground: np.ndarray,
             footprint_m: float, eta: float = 0.4) -> float:
    """LED pixel / sunlit ground pixel. Aperture and exposure cancel, leaving
    C = pi * eta * I * QE(led) * T(led) / (footprint^2 * integral(rho * E_sun * QE * T)),
    with eta the share of the LED's image that lands in its brightest pixel."""
    ground_signal = (ground * E_SUN * QE * filt).sum() * DLAM
    led = np.interp(led_nm, LAM, QE) * np.interp(led_nm, LAM, filt)
    return np.pi * eta * intensity_w_sr * led / (footprint_m ** 2 * ground_signal)
