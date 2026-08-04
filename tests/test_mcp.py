"""wiresmith-mcp: tool functions directly, plus a live stdio round-trip."""

import pathlib

import pytest

pytest.importorskip("mcp")

from wiresmith import ezfile
from wiresmith.design import Goal, TEMPLATES, build
from wiresmith.design import mcp as wmcp

ROOT = pathlib.Path(__file__).resolve().parents[1]
needs_ezcalc = pytest.mark.skipif(not (ROOT / "engine/build/ezcalc").exists(),
                                  reason="ezcalc not built")


def test_list_options_mentions_everything():
    txt = wmcp.list_options()
    for kind in TEMPLATES:
        assert kind in txt
    assert "average" in txt and "#14" in txt


def test_save_design_before_any_design_errors():
    wmcp._last_design = None
    with pytest.raises(ValueError, match="no design yet"):
        wmcp.save_design("/tmp/nope.ez")


def _write_test_dipole(path: pathlib.Path) -> str:
    g = Goal(freq_mhz=14.175, height_m=9.0, ground="free")
    m = build("dipole", g, TEMPLATES["dipole"].start(g))
    ezfile.write(m, str(path))
    return str(path)


@needs_ezcalc
def test_evaluate_and_sweep_ez(tmp_path):
    p = _write_test_dipole(tmp_path / "d.ez")
    txt = wmcp.evaluate_ez(p)
    assert "source 1: Z =" in txt and "SWR" in txt and "dBi" in txt
    txt = wmcp.sweep_ez(p, start_mhz=14.0, stop_mhz=14.35, steps=5)
    assert txt.count("MHz  SWR") == 5 and "min SWR" in txt and "max SWR" in txt


@needs_ezcalc
def test_stdio_round_trip(tmp_path):
    """Spawn the real server over stdio, list tools, run an engine-backed one."""
    import anyio
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client

    params = StdioServerParameters(
        command=str(ROOT / ".venv/bin/wiresmith-mcp"), cwd=str(ROOT))

    async def go():
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as sess:
                await sess.initialize()
                tools = {t.name for t in (await sess.list_tools()).tools}
                assert {"design_antenna", "resonate_antenna", "evaluate_ez",
                        "sweep_ez", "save_design", "list_options"} <= tools
                r = await sess.call_tool(
                    "resonate_antenna",
                    {"kind": "dipole", "freq_mhz": 14.175, "height_m": 9.0},
                    read_timeout_seconds=120)
                assert not r.is_error
                text = r.content[0].text
                assert "resonant at 14.175 MHz" in text and "Ω" in text

    anyio.run(go)


@needs_ezcalc
def test_evaluate_ez_height_and_ground_overrides(tmp_path):
    """What-if height/ground overrides change the physics without saving."""
    p = _write_test_dipole(tmp_path / "d.ez")     # free space, Z=9
    free = wmcp.evaluate_ez(p)
    over = wmcp.evaluate_ez(p, height_m=15.0, ground="average")
    assert "ground 'F'" in free and "ground 'R'" in over
    assert free != over
    assert ezfile.read(p).ground == "F"           # file untouched
