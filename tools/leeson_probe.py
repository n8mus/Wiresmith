"""Leeson probe (single-frequency): recover EZNEC's stepped-diameter substitution.

For each 2-section stepped dipole, harvest EZNEC's corrected feedpoint Z at one
frequency, then backsolve in ezcalc for the uniform (h_eq, a_eq) that reproduces
that Z. Compare EZNEC's recovered substitution to our leeson.py recipe.
"""
import subprocess, sys, os, time, math
sys.path.insert(0, '/home/jon/Wiresmith')
from wiresmith import ezfile, necout, lastz
from wiresmith.leeson import Section, correct_symmetric_element, equivalent_half

WINE = dict(os.environ, WINEPREFIX=os.path.expanduser('~/.wine-eznec'),
            DISPLAY=':99', WINEDEBUG='-all')
EZMSG = '/home/jon/Wiresmith/tools/ezmsg.exe'
DOCS = os.path.expanduser('~/.wine-eznec/drive_c/EZNEC 7.0/Docs')
R, P = '65664', '65662'
EZCALC = '/home/jon/Wiresmith/engine/build/ezcalc'
FREQ = 14.0


def msg(cmd, timeout=90):
    return subprocess.run([EZMSG, R, P, cmd], env=WINE, capture_output=True,
                          text=True, timeout=timeout).stdout.strip()


def stepped_model(centre_dia, tip_dia, l1, l2, nc=11, nt=7):
    H = l1 + l2
    m = ezfile.Model(title="leeson probe", freq_mhz=FREQ, ground="F", ltype="Z")
    m.wires = [ezfile.Wire((0, -l1, 0), (0, l1, 0), centre_dia, nc),
               ezfile.Wire((0, l1, 0), (0, H, 0), tip_dia, nt),
               ezfile.Wire((0, -H, 0), (0, -l1, 0), tip_dia, nt)]
    m.sources = [ezfile.Source(1, 50.0, 1.0, 0.0, "V")]
    return m


def harvest_eznec_Z(model):
    ezpath = DOCS + "/Ant/probe.ez"
    ezfile.write(model, ezpath,
                 sweep_paths=(r"C:\EZNEC 7.0\Docs\$Freqs$.txt",
                              r"C:\EZNEC 7.0\Docs\$Sweep$.txt"))
    with open(DOCS + "/$Freqs$.txt", "w") as f:
        f.write(f"{FREQ}\n")
    if os.path.exists(DOCS + "/LastZ.txt"):
        os.remove(DOCS + "/LastZ.txt")
    assert msg("1|C:\\EZNEC 7.0\\Docs\\Ant\\probe.ez") == "0"
    msg("4|&H2125")
    assert msg("3|&H2|&H1") == "0"
    time.sleep(0.4)
    return lastz.parse(open(DOCS + "/LastZ.txt").read())[0].impedance


def ezcalc_uniform_Z(half_len, dia, nseg=21):
    deck = (f"CE u\nGW 1 {nseg} 0 {-half_len:.6f} 0 0 {half_len:.6f} 0 {dia/2:.8f}\n"
            f"GE 0\nFR 0 1 0 0 {FREQ:.6f} 0\nEX 0 1 {nseg//2+1} 0 1 0\nXQ\nEN\n")
    open("/tmp/u.nec", "w").write(deck)
    subprocess.run([EZCALC, "-i", "/tmp/u.nec", "-o", "/tmp/u.out"],
                   capture_output=True, timeout=60)
    return necout.input_impedance(open("/tmp/u.out").read())


def backsolve(z_target, dia_guess, half_guess, nseg=21):
    """Find (half_len, dia) so a uniform dipole gives z_target. 2D Newton."""
    x = [half_guess, dia_guess]
    for _ in range(40):
        z = ezcalc_uniform_Z(x[0], x[1], nseg)
        f = [z.real - z_target.real, z.imag - z_target.imag]
        if abs(f[0]) < 1e-3 and abs(f[1]) < 1e-3:
            break
        dh, dd = x[0] * 1e-4, x[1] * 1e-3
        z1 = ezcalc_uniform_Z(x[0] + dh, x[1], nseg)
        z2 = ezcalc_uniform_Z(x[0], x[1] + dd, nseg)
        J = [[(z1.real - z.real) / dh, (z2.real - z.real) / dd],
             [(z1.imag - z.imag) / dh, (z2.imag - z.imag) / dd]]
        det = J[0][0] * J[1][1] - J[0][1] * J[1][0]
        if det == 0:
            break
        x[0] -= (J[1][1] * f[0] - J[0][1] * f[1]) / det
        x[1] -= (-J[1][0] * f[0] + J[0][0] * f[1]) / det
        x[1] = max(x[1], 1e-4)
    return x[0], x[1], z


GEOMS = [
    (0.03175, 0.0127, 2.6, 2.6),
    (0.0254,  0.0127, 3.5, 1.7),
    (0.03175, 0.00635, 2.0, 3.2),
    (0.0381,  0.0127, 2.4, 2.9),
]

print(f"{'centre/tip mm':>16} {'l1,l2':>10} | "
      f"{'EZNEC h_eq':>10} {'EZNEC a_eq':>10} | "
      f"{'ours h_eq':>10} {'ours a_eq':>10} | {'dh%':>6} {'da%':>6}")
for cd, td, l1, l2 in GEOMS:
    m = stepped_model(cd, td, l1, l2)
    z_ez = harvest_eznec_Z(m)
    half = [Section(l1, cd / 2), Section(l2, td / 2)]
    full, a_ours = correct_symmetric_element(half, FREQ)
    h_ours = full / 2
    # backsolve EZNEC's equivalent, seeded from ours
    h_ez, a_ez, zchk = backsolve(z_ez, a_ours, h_ours)
    dh = (h_ez - h_ours) / h_ours * 100
    da = (a_ez - a_ours) / a_ours * 100
    print(f"{cd*1000:.2f}/{td*1000:.2f}      {l1},{l2:<4} | "
          f"{h_ez:>10.4f} {a_ez*1000:>9.4f}m {h_ours:>10.4f} {a_ours*1000:>9.4f}m | "
          f"{dh:>6.2f} {da:>6.2f}   (EZNEC Z {z_ez.real:.2f}{z_ez.imag:+.2f}j, backsolve {zchk.real:.2f}{zchk.imag:+.2f}j)")
