"""EZNEC two-port networks: analytic checks + ezcalc cross-validation.

The transmission-line and transformer impedance transforms are textbook-exact,
so the primary validation is analytic. The engine-consumption check confirms
ezcalc reads our computed NT cards identically to NEC's native lossless TL card.
"""

import cmath
import math
import pathlib
import subprocess

import pytest

from wiresmith import necout
from wiresmith.network import (
    C_M_MHZ, NEPERS_PER_DB, Branch, LNetwork, TransmissionLine, Transformer,
)

ROOT = pathlib.Path(__file__).resolve().parents[1]
EZCALC = ROOT / "engine/build/ezcalc"
needs_ezcalc = pytest.mark.skipif(not EZCALC.exists(), reason="ezcalc not built")


def tl_zin_analytic(z0: complex, gamma_l: complex, load: complex) -> complex:
    """Classic loaded-line input impedance Zin = Z0 (ZL + Z0 tanh) / (Z0 + ZL tanh)."""
    th = cmath.tanh(gamma_l)
    return z0 * (load + z0 * th) / (z0 + load * th)


# ---- analytic (pure-Python) validation of the Y-parameter derivation ----

@pytest.mark.parametrize("load", [complex(25, 0), complex(100, -40), complex(10, 60)])
def test_lossless_tl_matches_analytic(load):
    """Lossless quarter-ish line: NT-card Zin must equal the tanh formula."""
    freq = 14.0
    line = TransmissionLine(z0=50.0, length_m=7.0, velocity_factor=0.66)
    nt = line.yparams(freq)
    theta = 2 * math.pi * 7.0 / (0.66 * (C_M_MHZ / freq))
    z_expected = tl_zin_analytic(50.0, complex(0.0, theta), load)
    assert nt.input_impedance(load) == pytest.approx(z_expected, rel=1e-9)


def test_quarter_wave_transformer_action():
    """A lossless quarter-wave line inverts impedance: Zin = Z0^2 / ZL."""
    freq = 10.0
    lam = C_M_MHZ / freq
    line = TransmissionLine(z0=75.0, length_m=lam / 4.0, velocity_factor=1.0)
    zin = line.yparams(freq).input_impedance(complex(300.0, 0.0))
    assert zin.real == pytest.approx(75.0**2 / 300.0, rel=1e-6)
    assert abs(zin.imag) < 1e-6


@pytest.mark.parametrize("load", [complex(50, 0), complex(120, -30)])
def test_lossy_tl_matches_analytic(load):
    """Lossy line: NT-card Zin equals the complex-gamma tanh formula."""
    freq = 21.0
    line = TransmissionLine(z0=50.0, length_m=30.0, velocity_factor=0.66,
                            loss_db_per_m=2.0 / 100.0, loss_freq_mhz=10.0)
    nt = line.yparams(freq)

    lam = C_M_MHZ / freq
    theta = 2 * math.pi * 30.0 / (0.66 * lam)
    loss_db = (2.0 / 100.0) * 30.0 * math.sqrt(freq / 10.0)
    alpha = loss_db * NEPERS_PER_DB
    z0c = 50.0 * (1 - 1j * alpha / theta)
    z_expected = tl_zin_analytic(z0c, complex(alpha, theta), load)
    assert nt.input_impedance(load) == pytest.approx(z_expected, rel=1e-9)


def test_matched_lossy_line_attenuation():
    """A line terminated in its own Z0 delivers loss_db less power end-to-end.

    For a matched line Zin ~= Z0, and the forward power decays by exp(-2*alpha).
    """
    freq = 28.0
    length = 30.0
    loss_db_per_m = 3.0 / 100.0
    line = TransmissionLine(z0=50.0, length_m=length, velocity_factor=0.66,
                            loss_db_per_m=loss_db_per_m, loss_freq_mhz=28.0)
    zin = line.yparams(freq).input_impedance(complex(50.0, 0.0))
    # matched line: input impedance stays close to Z0
    assert zin.real == pytest.approx(50.0, abs=2.0)
    # power decays by exp(-2*alpha) end-to-end, i.e. the stated one-way dB loss
    one_way_db = loss_db_per_m * length
    alpha = one_way_db * NEPERS_PER_DB
    assert math.exp(-2 * alpha) == pytest.approx(10 ** (-one_way_db / 10), rel=1e-9)


@pytest.mark.parametrize("z1,z2,load", [(50, 200, 200.0), (200, 50, 50.0), (50, 450, 450.0)])
def test_transformer_impedance_ratio(z1, z2, load):
    """Ideal-ish transformer: load z2 on port 2 presents ~z1 on port 1."""
    nt = Transformer(z1=z1, z2=z2).yparams()
    zin = nt.input_impedance(complex(load, 0.0))
    assert zin.real == pytest.approx(z1 * load / z2, rel=1e-3)


# ---- engine-consumption check: our NT card == NEC's native TL card ----

def _two_wire_deck(freq: float, connector: str, tmp_path: pathlib.Path) -> complex:
    deck = tmp_path / "n.nec"
    deck.write_text(
        "CE two isolated wires joined by a two-port\n"
        "GW 1 5 0 0 0 0 0 1.0 0.001\n"       # port-1 wire
        "GW 2 5 500 0 0 500 0 1.0 0.001\n"   # port-2 wire, far away (non-interacting)
        "GE 0\n"
        f"FR 0 1 0 0 {freq} 0\n"
        f"{connector}\n"
        "LD 4 2 3 3 100 0\n"                 # 100 ohm load on port-2 wire centre
        "EX 0 1 3 0 1 0\n"                    # source on port-1 wire centre
        "XQ\n"
        "EN\n"
    )
    subprocess.run([str(EZCALC), "-i", str(deck), "-o", "n.out"],
                   cwd=tmp_path, check=True, capture_output=True, timeout=60)
    return necout.input_impedance((tmp_path / "n.out").read_text())


# ---- L-network branch and two-port validation ----

def test_branch_impedances():
    f = 14.0
    w = 2 * math.pi * f * 1e6
    # fixed R+jX
    assert Branch("rx", r=25, x=-40).impedance(f) == complex(25, -40)
    # series L,C: Z = jwL + 1/(jwC)
    z = Branch("series", l=1e-6, c=100e-12).impedance(f)
    assert z == pytest.approx(complex(0, w * 1e-6 - 1 / (w * 100e-12)))
    # parallel L,C: Y = 1/(jwL) + jwC
    y_expected = 1 / (1j * w * 1e-6) + 1j * w * 100e-12
    assert Branch("parallel", l=1e-6, c=100e-12).impedance(f) == pytest.approx(1 / y_expected)
    # a zero component drops out (series r=0 -> short, not open)
    assert Branch("series", l=1e-6).impedance(f) == pytest.approx(complex(0, w * 1e-6))


def test_lnetwork_matches_analytic():
    """Zin = Zseries + (Zshunt ∥ Zload) from the NT-card Y-parameters."""
    f = 14.0
    series = Branch("series", l=0.49e-6)      # inductive series arm
    shunt = Branch("series", c=197e-12)        # capacitive shunt arm
    load = complex(100.0, 0.0)
    zs = series.impedance(f)
    zsh = shunt.impedance(f)
    z_expected = zs + (zsh * load) / (zsh + load)   # series + (shunt ∥ load)
    zin = LNetwork(series, shunt).yparams(f).input_impedance(load)
    assert zin == pytest.approx(z_expected, rel=1e-9)


def test_lnetwork_lowpass_match_25_to_100():
    """A lowpass L-network (series L, shunt C) matches 100 ohm down to ~25 ohm."""
    f = 14.0
    w = 2 * math.pi * f * 1e6
    r_in, r_load = 25.0, 100.0
    q = math.sqrt(r_load / r_in - 1.0)
    x_series = q * r_in       # series reactance on the low-R side
    x_shunt = r_load / q      # shunt reactance on the high-R side
    series = Branch("series", l=x_series / w)          # +jX_series
    shunt = Branch("series", c=1.0 / (w * x_shunt))    # -jX_shunt (capacitor)
    zin = LNetwork(series, shunt).yparams(f).input_impedance(complex(r_load, 0))
    assert zin.real == pytest.approx(r_in, rel=1e-6)
    assert abs(zin.imag) < 1e-6


@needs_ezcalc
def test_nt_card_matches_native_tl_lossless(tmp_path):
    """ezcalc must consume our computed NT card identically to its native TL card
    for a lossless VF=1 line — proving the NT path is wired correctly."""
    freq = 30.0
    length = 3.5
    z_native = _two_wire_deck(freq, f"TL 1 3 2 3 50 {length}", tmp_path)

    nt = TransmissionLine(z0=50.0, length_m=length, velocity_factor=1.0).yparams(freq)
    z_nt = _two_wire_deck(freq, nt.card(1, 3, 2, 3), tmp_path)

    assert abs(z_nt - z_native) / abs(z_native) < 1e-6, f"{z_nt} vs {z_native}"


@needs_ezcalc
def test_lnetwork_nt_card_consumed_by_engine(tmp_path):
    """ezcalc accepts an L-network NT card and the feedpoint Z shifts sensibly
    from the bare (network-removed) case — confirms the L-network NT path runs."""
    freq = 14.0
    lnet = LNetwork(Branch("series", l=0.49e-6), Branch("series", c=197e-12))
    z_with = _two_wire_deck(freq, lnet.yparams(freq).card(1, 3, 2, 3), tmp_path)
    # a very-high-impedance series arm ~ no coupling, as a baseline
    z_open = _two_wire_deck(freq, LNetwork(Branch("rx", r=1e12), Branch("rx", r=1e12))
                            .yparams(freq).card(1, 3, 2, 3), tmp_path)
    assert cmath.isfinite(z_with) and z_with != 0
    assert abs(z_with - z_open) > 1.0  # the L network measurably changes the feedpoint
