"""Display-unit conversion. The model stores everything in metres; the UI shows
the model's chosen units (M/L/F/I/W = m/mm/ft/in/wavelength)."""

from __future__ import annotations

C_M_MHZ = 299.7924

_XYZ = {"M": 1.0, "L": 0.001, "F": 0.3048, "I": 0.0254}
_DIA = {"M": 0.001, "L": 0.001, "F": 0.0254, "I": 0.0254}
NAMES = {"M": "m", "L": "mm", "F": "ft", "I": "in", "W": "wl"}
DIA_NAMES = {"M": "mm", "L": "mm", "F": "in", "I": "in", "W": "wl"}


def xyz_factor(units: str, freq_mhz: float) -> float:
    if units == "W":
        return C_M_MHZ / freq_mhz
    return _XYZ.get(units, 1.0)


def dia_factor(units: str, freq_mhz: float) -> float:
    if units == "W":
        return C_M_MHZ / freq_mhz
    return _DIA.get(units, 0.001)


def m_to_disp(v_m: float, units: str, freq_mhz: float) -> float:
    return v_m / xyz_factor(units, freq_mhz)


def disp_to_m(v: float, units: str, freq_mhz: float) -> float:
    return v * xyz_factor(units, freq_mhz)


def dia_m_to_disp(v_m: float, units: str, freq_mhz: float) -> float:
    return v_m / dia_factor(units, freq_mhz)


def dia_disp_to_m(v: float, units: str, freq_mhz: float) -> float:
    return v * dia_factor(units, freq_mhz)
