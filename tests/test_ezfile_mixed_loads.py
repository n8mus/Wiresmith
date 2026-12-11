"""An .EZ file holds one load type: an RLC load beside a fixed-Z load must
survive write -> read (it was written as Z = 0, losing a gamma capacitor)."""

import math

import pytest

from wiresmith import ezfile
from wiresmith.ezfile import Load, Model, Source, Wire


def _model(loads):
    m = Model(title="mixed loads", freq_mhz=1.85)
    m.wires = [Wire((0, 0, 0), (0, 0, 10), 0.002, 11)]
    m.sources = [Source(1, 50.0, 1.0, 0.0)]
    m.loads = loads
    return m


def test_rlc_and_z_round_trip(tmp_path):
    p = tmp_path / "m.ez"
    ezfile.write(_model([Load(1, 10.0, "RLC", r=0.02, c=240e-12, rlc_config="S"),
                         Load(1, 90.0, "Z", z=complex(12.0, 0.0))]), str(p))
    back = ezfile.read(str(p))
    assert {ld.kind for ld in back.loads} == {"RLC"}
    cap, res = back.loads
    assert cap.c == pytest.approx(240e-12, rel=1e-5)
    assert res.r == pytest.approx(12.0) and res.c == 0.0 and res.l == 0.0


def test_reactive_z_becomes_rlc_at_model_frequency(tmp_path):
    p = tmp_path / "m.ez"
    ezfile.write(_model([Load(1, 10.0, "RLC", r=1.0, l=1e-6),
                         Load(1, 90.0, "Z", z=complex(5.0, -300.0))]), str(p))
    z = ezfile.read(str(p)).loads[1]
    w = 2 * math.pi * 1.85e6
    assert z.r == pytest.approx(5.0)
    assert -1 / (w * z.c) == pytest.approx(-300.0, rel=1e-5)


def test_all_z_stays_z(tmp_path):
    p = tmp_path / "m.ez"
    ezfile.write(_model([Load(1, 50.0, "Z", z=complex(3.0, 40.0))]), str(p))
    (ld,) = ezfile.read(str(p)).loads
    assert ld.kind == "Z" and ld.z == pytest.approx(complex(3.0, 40.0))
