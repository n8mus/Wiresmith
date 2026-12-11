"""Reader/writer for EZNEC .EZ binary model files (v5–v7).

Format derived from AutoEZ's VBA (ReadWriteEZ module, ac6la.com), which writes
.ez files that EZNEC itself reads, and cross-checked byte-for-byte against the
54-model corpus shipped with EZNEC (tests/golden + reference/examples).

Layout (all little-endian, VB6 packed records, 170 bytes each):
  offset 0        EzType1 header (170 B) — counts, freq, title, ground, plot cfg
  170 + i*170     record i (EzType2, 170 B): PARALLEL arrays — record i holds
                  medium i, wire i, source i, load i, and trans-line i fields
                  side by side; MaxMWSL = max(NM, Nw, NSrc, NL, NT) records
  then            EzType3 near-field record (170 B), EzType4 filler (170 B)
  then            typed tail blocks until EOF, each starting with an 11-byte
                  header {type:i16, len:i32, rev:u8, numberOf:i32}:
                    11 sweep setup   12 wire insulation (per wire: DielC,Thk,LTan)
                    13 wire loss (Rho,Mu)          14 TL loss (all Loss f32s,
                    then all LossFreq f32s; stored dB per METER)
                    15 transformers  17 L networks  18 virtual segments
                  Blocks 15/17 are column-major with a dummy leading entry
                  per column.

Values are stored in METERS regardless of the display Units field ('M' m,
'L' mm, 'F' ft, 'I' in, 'W' wavelength; DiaUnits likewise). The file magic is
Ck == 1304 (int16 at offset 63). EZNEC's file layer uses c = 299.7924 m·MHz
for wavelength conversion (display only).

Source types: 'V' voltage, 'I' current, 'W' split-voltage, 'J' split-current.
Loads: LType 'Z' (R+jX), 'R' (RLC with config S/P/T = series/parallel/trap),
else Laplace (numerator/denominator s-polynomials); LConn 'S' series /
'P' parallel-connected. Trans lines: wire -1 = shorted stub, -2 = open stub;
TLZ0 < 0 means reversed connection; TLLength > 0 metres, < 0 electrical
degrees ×(−1), 0 = physical distance between connection points.
Ground: Gtype 'F' free space, 'P' perfect, 'R' real with GAnal 'H'/'F' high
accuracy (Sommerfeld) else MININEC-type.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

MAGIC_CK = 1304
REC = 170

_T1 = struct.Struct(
    "<hh1sf1sff30s"   # MaxMWSL, NM, BdryType, FMHz, OldPType, Pangle, PStep, Title
    "hhh1sh f h h 1s1s1s f ff 1s ff 1s fff f hh f h 1s1s hh 1s1s fff f l l f hhhh 10s"
    .replace(" ", "")
)
# EzType1 field names in order:
_T1_FIELDS = (
    "maxmwsl nm bdrytype fmhz oldptype pangle pstep title nw nsrc nl gtype "
    "nr rdia rdiaga ck units prange oldppol ordb pstart pend oldltype gwdist "
    "gwz lnettype analres refdb wrho wmu np arrayfiles swrz0 vercode diaunits "
    "ltype ppol nt ptype ganal zsum visum dbsum pstep3d miscflags pgmvercode "
    "linrange nx nn nlnet nvirt reserved"
).split()

_T2 = struct.Struct(
    "<ffff ffffff f hh h fff 1s h f ff ffffff ffffff h f h f fff 1s1s ffff 3s"
    .replace(" ", "")
)
_T2_FIELDS = (
    "msigma meps mcoord mht e1x e1y e1z e2x e2y e2z wiredia wdiaga wsegs "
    "swnr swpct smp_m smp_pdeg stype lwnr lwpct lz_r lz_i "
    "ln0 ln1 ln2 ln3 ln4 ln5 ld0 ld1 ld2 ld3 ld4 ld5 "
    "tlwnr1 tlwpct1 tlwnr2 tlwpct2 tlz0 tllength tlvf lconn rlctype "
    "rlc_r rlc_l rlc_c rlc_f reserved"
).split()

_BH = struct.Struct("<hlBl")  # BlockType, BlockLen, BlockRev, NumberOf (11 B)

assert _T1.size == REC, _T1.size
assert _T2.size == REC, _T2.size
assert _BH.size == 11, _BH.size


@dataclass
class Wire:
    end1: tuple[float, float, float]
    end2: tuple[float, float, float]
    diameter_m: float          # metres; ignored if gauge >= 0
    segments: int
    gauge: int = -1            # AWG number, or -1 = explicit diameter


@dataclass
class Source:
    wire: int                  # 1-based wire number
    percent: float             # % from End 1
    magnitude: float           # RMS volts or amps
    phase_deg: float
    stype: str = "V"           # V, I, W (split V), J (split I)


@dataclass
class Load:
    wire: int
    percent: float
    kind: str                  # 'Z', 'RLC', 'Laplace'
    z: complex = 0j
    r: float = 0.0
    l: float = 0.0             # henries
    c: float = 0.0             # farads
    rfreq_mhz: float = 0.0
    rlc_config: str = "S"      # S, P, T
    conn: str = "S"            # S series / P parallel-connected
    num: tuple = ()            # Laplace numerator s^0..s^5
    den: tuple = ()


@dataclass
class TransLine:
    wnr1: int                  # wire number, or -1 shorted stub, -2 open stub
    pct1: float
    wnr2: int
    pct2: float
    z0: float                  # positive; `reversed` carries the sign
    length_m: float | None     # None = actual distance
    length_deg: float | None = None
    vf: float = 1.0
    reversed: bool = False
    loss_db_per_m: float = 0.0
    loss_freq_mhz: float = 0.0


@dataclass
class Transformer:
    """Ideal transformer: two ports, each (wire, percent) + port impedance."""
    p1_wire: int
    p1_pct: float
    p2_wire: int
    p2_pct: float
    p1_z: float = 50.0
    p2_z: float = 50.0


@dataclass
class LNetwork:
    """L network: port1 (series-branch side), port2 (shunt across).
    kind 'Z': branches are fixed R+jX; kind 'RLC': R/L/C + config S/P/T."""
    p1_wire: int
    p1_pct: float
    p2_wire: int
    p2_pct: float
    kind: str = "Z"
    b1_z: complex = 0j
    b2_z: complex = 0j
    b1_r: float = 0.0
    b1_l: float = 0.0
    b1_c: float = 0.0
    b1_f: float = 0.0
    b1_cfg: str = "S"
    b2_r: float = 0.0
    b2_l: float = 0.0
    b2_c: float = 0.0
    b2_f: float = 0.0
    b2_cfg: str = "S"


@dataclass
class Medium:
    sigma: float
    epsr: float
    coord_m: float = 0.0
    height_m: float = 0.0


@dataclass
class Model:
    title: str = "Untitled"
    freq_mhz: float = 14.0
    ground: str = "F"          # F, P, R
    ganal: str = "H"           # for ground R: H/F = Sommerfeld, else MININEC
    bdrytype: str = "R"        # 2-media boundary: R radial / X linear
    media: list[Medium] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    loads: list[Load] = field(default_factory=list)
    tlines: list[TransLine] = field(default_factory=list)
    transformers: list[Transformer] = field(default_factory=list)
    lnets: list[LNetwork] = field(default_factory=list)
    lnettype: str = "Z"
    virtual_wire: int | None = None      # wire number acting as virtual-segment host
    vseg_segments: list[int] = field(default_factory=list)  # seg no. per V in file order
    insulation: list[tuple[float, float, float]] = field(default_factory=list)  # per wire
    wire_rho: float = 0.0      # resistivity (0 = lossless)
    wire_mu: float = 1.0
    n_virtual: int = 0
    units: str = "M"           # display only; file values are metres
    ltype: str = "Z"
    pstep: float = 1.0
    pangle: float = 0.0
    ptype: str = "A"
    swr_z0: float = 50.0          # SWR reference (EZNEC "Alt SWR Z0")
    swr_start: float | None = None  # SWR sweep range, MHz (None = unset)
    swr_stop: float | None = None
    swr_steps: int = 21
    raw_header: dict = field(default_factory=dict)  # full parsed header

    # distant virtual-node / current-source host wires are not part of the
    # physical antenna; ignore them for height purposes
    _FAR_M = 1000.0

    def is_antenna_wire(self, w: Wire) -> bool:
        return max(abs(c) for c in (*w.end1[:2], *w.end2[:2])) < self._FAR_M

    def antenna_wires(self) -> list[Wire]:
        """The physical antenna: every wire except distant virtual nodes."""
        return [w for w in self.wires if self.is_antenna_wire(w)]

    def antenna_min_z(self) -> float:
        """Lowest point of the physical antenna, metres."""
        ws = self.antenna_wires() or self.wires
        return min(min(w.end1[2], w.end2[2]) for w in ws) if ws else 0.0

    def raise_to(self, z_m: float) -> float:
        """Shift the physical antenna vertically so its lowest point sits at
        z_m (distant virtual wires untouched). Returns the applied delta."""
        delta = z_m - self.antenna_min_z()
        if delta:
            for i, w in enumerate(self.wires):
                if self.is_antenna_wire(w):
                    self.wires[i] = Wire(
                        (w.end1[0], w.end1[1], w.end1[2] + delta),
                        (w.end2[0], w.end2[1], w.end2[2] + delta),
                        w.diameter_m, w.segments, w.gauge)
        return delta


def _s(b: bytes) -> str:
    return b.decode("latin1")


def read(path: str) -> Model:
    data = open(path, "rb").read()
    h = dict(zip(_T1_FIELDS, _T1.unpack_from(data, 0)))
    if h["ck"] != MAGIC_CK:
        raise ValueError(f"not an EZNEC .EZ file (Ck={h['ck']}, want {MAGIC_CK})")

    m = Model(
        title=_s(h["title"]).rstrip() or "Untitled",
        freq_mhz=h["fmhz"],
        ground=_s(h["gtype"]) if _s(h["gtype"]) in "FPR" else "F",
        ganal=_s(h["ganal"]),
        bdrytype=_s(h["bdrytype"]),
        wire_rho=h["wrho"], wire_mu=h["wmu"],
        n_virtual=h["nvirt"],
        units=_s(h["units"]),
        ltype=_s(h["ltype"]),
        pstep=h["pstep"],
        pangle=h["pangle"],
        swr_z0=h["swrz0"] if h["swrz0"] and h["swrz0"] > 0 else 50.0,
        ptype=_s(h["ptype"]) if _s(h["ptype"]) in "AE3" else "A",
        raw_header={k: (v.decode("latin1", "replace") if isinstance(v, bytes) else v)
                    for k, v in h.items()},
    )

    def rec(i: int) -> dict:  # 1-based record index
        return dict(zip(_T2_FIELDS, _T2.unpack_from(data, i * REC)))

    for i in range(1, h["nm"] + 1):
        r = rec(i)
        m.media.append(Medium(r["msigma"], r["meps"], r["mcoord"], r["mht"]))
    for i in range(1, h["nw"] + 1):
        r = rec(i)
        m.wires.append(Wire((r["e1x"], r["e1y"], r["e1z"]),
                            (r["e2x"], r["e2y"], r["e2z"]),
                            r["wiredia"], r["wsegs"], r["wdiaga"]))
    for i in range(1, h["nsrc"] + 1):
        r = rec(i)
        st = _s(r["stype"])
        m.sources.append(Source(r["swnr"], r["swpct"], r["smp_m"], r["smp_pdeg"],
                                st if st in "VIWJ" else "V"))
    ltype = _s(h["ltype"])
    for i in range(1, h["nl"] + 1):
        r = rec(i)
        if ltype == "Z":
            m.loads.append(Load(r["lwnr"], r["lwpct"], "Z",
                                z=complex(r["lz_r"], r["lz_i"]),
                                conn=_s(r["lconn"]) or "S"))
        elif ltype == "R":
            m.loads.append(Load(r["lwnr"], r["lwpct"], "RLC",
                                r=r["rlc_r"], l=r["rlc_l"], c=r["rlc_c"],
                                rfreq_mhz=r["rlc_f"],
                                rlc_config=_s(r["rlctype"]) or "S",
                                conn=_s(r["lconn"]) or "S"))
        else:
            m.loads.append(Load(r["lwnr"], r["lwpct"], "Laplace",
                                num=tuple(r[f"ln{k}"] for k in range(6)),
                                den=tuple(r[f"ld{k}"] for k in range(6)),
                                conn=_s(r["lconn"]) or "S"))
    for i in range(1, h["nt"] + 1):
        r = rec(i)
        tl = TransLine(r["tlwnr1"], r["tlwpct1"], r["tlwnr2"], r["tlwpct2"],
                       abs(r["tlz0"]), None, vf=r["tlvf"],
                       reversed=r["tlz0"] < 0)
        if r["tllength"] > 0:
            tl.length_m = r["tllength"]
        elif r["tllength"] < 0:
            tl.length_deg = -r["tllength"]
        m.tlines.append(tl)

    # tail blocks
    start = REC + h["maxmwsl"] * REC + REC + REC
    pos = start
    while pos + _BH.size <= len(data):
        btype, blen, brev, nof = _BH.unpack_from(data, pos)
        if blen < _BH.size:
            break
        if btype == 14 and m.tlines:  # TL loss: all Loss then all LossFreq
            p = pos + _BH.size
            for i in range(min(nof, len(m.tlines))):
                m.tlines[i].loss_db_per_m = struct.unpack_from("<f", data, p + 4 * i)[0]
            p += 4 * nof
            for i in range(min(nof, len(m.tlines))):
                m.tlines[i].loss_freq_mhz = struct.unpack_from("<f", data, p + 4 * i)[0]
        elif btype == 13:
            rho, mu = struct.unpack_from("<ff", data, pos + _BH.size)
            m.wire_rho, m.wire_mu = rho, mu
        elif btype == 12:  # per-wire insulation records (DielC, Thk, LTan)
            p = pos + _BH.size
            m.insulation = [struct.unpack_from("<fff", data, p + 12 * i)
                            for i in range(nof)]
        elif btype == 15 and nof > 0:  # transformers, column-major w/ dummy rows
            pa = pos + _BH.size + 8               # skip dummy 15a
            pb = pos + _BH.size + (nof + 1) * 8 + 8
            pc = pos + _BH.size + (nof + 1) * 16 + 8
            for i in range(nof):
                w1, w2 = struct.unpack_from("<ll", data, pa + 8 * i)
                q1, q2 = struct.unpack_from("<ff", data, pb + 8 * i)
                z1, z2 = struct.unpack_from("<ff", data, pc + 8 * i)
                m.transformers.append(Transformer(w1, q1, w2, q2, z1, z2))
        elif btype == 17 and nof > 0:  # L networks: a,b,c[,d,e,f] columns
            lnettype = m.raw_header.get("lnettype", "Z")
            m.lnettype = lnettype if lnettype in ("Z", "R") else "Z"
            base = pos + _BH.size
            pa = base + 8
            pb = base + (nof + 1) * 8 + 8
            pc = base + (nof + 1) * 16 + 16
            for i in range(nof):
                w1, w2 = struct.unpack_from("<ll", data, pa + 8 * i)
                q1, q2 = struct.unpack_from("<ff", data, pb + 8 * i)
                ln = LNetwork(w1, q1, w2, q2, kind="Z" if m.lnettype == "Z" else "RLC")
                if m.lnettype == "Z":
                    r1, x1, r2, x2 = struct.unpack_from("<ffff", data, pc + 16 * i)
                    ln.b1_z, ln.b2_z = complex(r1, x1), complex(r2, x2)
                else:
                    pe = base + (nof + 1) * 32 + 4 + 32
                    pf = base + (nof + 1) * 64 + 4 + 2
                    (ln.b1_r, ln.b2_r, ln.b1_l, ln.b2_l, ln.b1_c, ln.b2_c,
                     ln.b1_f, ln.b2_f) = struct.unpack_from("<8f", data, pe + 32 * i)
                    c1, c2 = struct.unpack_from("<1s1s", data, pf + 2 * i)
                    ln.b1_cfg = _s(c1) if _s(c1) in "SPT" else "S"
                    ln.b2_cfg = _s(c2) if _s(c2) in "SPT" else "S"
                m.lnets.append(ln)
        elif btype == 11 and blen == 340:  # AutoEZ-style sweep block (ours)
            _t, _l, _r, _dl, _fif, _pp, _sc, _df, _af, _fl, fstart, fstop, fstep = \
                struct.unpack_from("<hlBlhhhhhlfff", data, pos)
            if fstop > 0:
                m.swr_start, m.swr_stop = fstart, fstop
                m.swr_steps = int(round((fstop - fstart) / fstep)) + 1 if fstep > 0 else 21
        elif btype == 18 and nof > 0:  # virtual segments: VWnr once, then segs
            p = pos + _BH.size
            m.virtual_wire = struct.unpack_from("<l", data, p)[0]
            m.vseg_segments = [struct.unpack_from("<l", data, p + 4 + 4 * i)[0]
                               for i in range(nof)]
            m.n_virtual = nof
        pos += blen
    return m


def _seg_for_pct(pct: float, nsegs: int) -> int:
    """EZNEC '% from End 1' to a 1-based segment index."""
    import math
    return min(max(1, math.ceil(pct / 100.0 * nsegs)), nsegs)


_T5 = struct.Struct("<hlBlhhhhhlfff301sh")
assert _T5.size == 340, _T5.size
SWEEP_FLAGS = 0x2125  # far-field sweep, source data, read freqs from file


def _one_load_type(model: Model) -> Model:
    """An .EZ file holds ONE load type for all its loads (header `ltype`), so
    pick it from the loads themselves — the Model's `ltype` field alone let an
    RLC load be written as Z = 0. Fixed-Z loads mixed with RLC ones become
    series RLC (exact for a resistor; a reactance is matched at the model's
    frequency). Laplace mixed with anything else cannot be stored."""
    import copy
    import math
    kinds = {ld.kind for ld in model.loads}
    if not kinds:
        return model
    if "Laplace" in kinds and len(kinds) > 1:
        raise ValueError("an .EZ file cannot mix Laplace loads with Z/RLC loads")
    m = copy.copy(model)
    if kinds == {"Z"}:
        m.ltype = "Z"
    elif kinds == {"Laplace"}:
        m.ltype = model.ltype if model.ltype not in ("Z", "R") else "L"
    else:
        m.ltype = "R"
        w = 2 * math.pi * model.freq_mhz * 1e6
        loads = []
        for ld in model.loads:
            if ld.kind == "Z":
                x = ld.z.imag
                ld = copy.copy(ld)
                ld.kind, ld.r, ld.rlc_config = "RLC", ld.z.real, "S"
                ld.l = x / w if x > 0 else 0.0
                ld.c = -1 / (w * x) if x < 0 else 0.0
            loads.append(ld)
        m.loads = loads
    return m


def write(model: Model, path: str,
          sweep_paths: tuple[str, str] | None = None) -> None:
    """Write a v7-compatible .EZ file (metres units, AutoEZ-equivalent header).

    If `sweep_paths` = (freqs_file, data_file) — Windows paths as EZNEC sees
    them — a Block-11 sweep setup is embedded exactly as AutoEZ does
    (Flags=0x2125, EndTest=12345), so EZNEC can run the sweep entirely via the
    automation protocol with no GUI configuration.
    """
    m = _one_load_type(model)
    nm = len(m.media) if m.ground == "R" else 0
    maxmwsl = max(len(m.wires), len(m.sources), len(m.loads), len(m.tlines), nm, 1)

    hdr = dict.fromkeys(_T1_FIELDS, 0)
    hdr.update(
        maxmwsl=maxmwsl, nm=nm, bdrytype=m.bdrytype.encode()[:1] or b"R",
        fmhz=m.freq_mhz, oldptype=m.ptype.encode()[:1], pangle=m.pangle, pstep=m.pstep,
        title=m.title[:30].ljust(30).encode("latin1"),
        nw=len(m.wires), nsrc=len(m.sources), nl=len(m.loads),
        gtype=m.ground.encode()[:1], nr=0, rdia=0.0, rdiaga=-1,
        ck=MAGIC_CK, units=b"M", prange=b"F", oldppol=b"T", ordb=1304.0,
        pstart=0.0, pend=360.0, oldltype=b"Z", gwdist=0.0, gwz=0.0,
        lnettype=m.lnettype.encode()[:1] or b"Z", analres=m.pstep, refdb=0.0,
        wrho=m.wire_rho, wmu=m.wire_mu, np=0, arrayfiles=0, swrz0=m.swr_z0,
        vercode=49, diaunits=b"L", ltype=m.ltype.encode()[:1], ppol=1,
        nt=len(m.tlines), ptype=m.ptype.encode()[:1], ganal=m.ganal.encode()[:1] or b"H",
        zsum=0.0, visum=0.0, dbsum=0.0, pstep3d=5.0, miscflags=0,
        pgmvercode=50000200, linrange=40.0, nx=len(m.transformers), nn=0,
        nlnet=len(m.lnets),
        nvirt=m.n_virtual, reserved=b"\0" * 10,
    )
    out = bytearray(_T1.pack(*(hdr[f] for f in _T1_FIELDS)))

    blank = dict.fromkeys(_T2_FIELDS, 0)
    for k in ("stype", "lconn", "rlctype"):
        blank[k] = b"\0"
    blank["reserved"] = b"\0" * 3
    blank["wdiaga"] = -1

    recs = [dict(blank) for _ in range(maxmwsl)]
    for i, md in enumerate(m.media[:nm]):
        recs[i].update(msigma=md.sigma, meps=md.epsr, mcoord=md.coord_m, mht=md.height_m)
    for i, w in enumerate(m.wires):
        recs[i].update(e1x=w.end1[0], e1y=w.end1[1], e1z=w.end1[2],
                       e2x=w.end2[0], e2y=w.end2[1], e2z=w.end2[2],
                       wiredia=w.diameter_m, wdiaga=w.gauge, wsegs=w.segments)
    for i, s in enumerate(m.sources):
        recs[i].update(swnr=s.wire, swpct=s.percent, smp_m=s.magnitude,
                       smp_pdeg=s.phase_deg, stype=s.stype.encode()[:1])
    for i, ld in enumerate(m.loads):
        recs[i].update(lwnr=ld.wire, lwpct=ld.percent,
                       lconn=ld.conn.encode()[:1])
        if ld.kind == "Z":
            recs[i].update(lz_r=ld.z.real, lz_i=ld.z.imag)
        elif ld.kind == "RLC":
            recs[i].update(rlc_r=ld.r, rlc_l=ld.l, rlc_c=ld.c,
                           rlc_f=ld.rfreq_mhz, rlctype=ld.rlc_config.encode()[:1])
        else:
            for k in range(6):
                recs[i][f"ln{k}"] = ld.num[k] if k < len(ld.num) else 0.0
                recs[i][f"ld{k}"] = ld.den[k] if k < len(ld.den) else 0.0
    for i, t in enumerate(m.tlines):
        z0 = -t.z0 if t.reversed else t.z0
        if t.length_m is not None:
            tll = t.length_m
        elif t.length_deg is not None:
            tll = -t.length_deg
        else:
            tll = 0.0
        recs[i].update(tlwnr1=t.wnr1, tlwpct1=t.pct1, tlwnr2=t.wnr2,
                       tlwpct2=t.pct2, tlz0=z0, tllength=tll, tlvf=t.vf)
    for r in recs:
        out += _T2.pack(*(r[f] for f in _T2_FIELDS))

    out += b"\0" * REC  # EzType3 near-field defaults
    out += b"\0" * REC  # EzType4 filler

    if sweep_paths is not None:
        fif, df = sweep_paths
        specs = (fif + df).encode("latin1").ljust(301, b"\0")[:301]
        out += _T5.pack(11, 340, 1, 16, len(fif), 0, 0, len(df), 0,
                        SWEEP_FLAGS, m.freq_mhz, 0.0, 0.0, specs, 12345)
    elif m.swr_start is not None and m.swr_stop is not None:
        step = ((m.swr_stop - m.swr_start) / (m.swr_steps - 1)) if m.swr_steps > 1 else 0.0
        out += _T5.pack(11, 340, 1, 16, 0, 0, 0, 0, 0, 0,
                        m.swr_start, m.swr_stop, step, b"\0" * 301, 12345)

    if any(t.loss_db_per_m for t in m.tlines):
        nt = len(m.tlines)
        out += _BH.pack(14, 11 + nt * 8, 1, nt)
        for t in m.tlines:
            out += struct.pack("<f", t.loss_db_per_m)
        for t in m.tlines:
            out += struct.pack("<f", t.loss_freq_mhz)

    if m.insulation:
        n = len(m.wires)
        out += _BH.pack(12, 11 + n * 12, 1, n)
        for i in range(n):
            d, t, lt = m.insulation[i] if i < len(m.insulation) else (1.0, 0.0, 0.0)
            out += struct.pack("<fff", d, t, lt)

    if m.wire_rho > 0.0:
        out += _BH.pack(13, 11 + 8, 1, 1)
        out += struct.pack("<ff", m.wire_rho, m.wire_mu)

    if m.transformers:
        nx = len(m.transformers)
        out += _BH.pack(15, 11 + (nx + 1) * 24, 1, nx)
        out += struct.pack("<ll", 0, 0)
        for t in m.transformers:
            out += struct.pack("<ll", t.p1_wire, t.p2_wire)
        out += struct.pack("<ff", 0.0, 0.0)
        for t in m.transformers:
            out += struct.pack("<ff", t.p1_pct, t.p2_pct)
        out += struct.pack("<ff", 0.0, 0.0)
        for t in m.transformers:
            out += struct.pack("<ff", t.p1_z, t.p2_z)

    if m.lnets:
        nn = len(m.lnets)
        if m.lnettype == "Z":
            out += _BH.pack(17, 11 + (nn + 1) * 32 + 4, 1, nn)
        else:
            out += _BH.pack(17, 11 + (nn + 1) * 66 + 4, 1, nn)
        out += struct.pack("<ll", 0, 0)
        for ln in m.lnets:
            out += struct.pack("<ll", ln.p1_wire, ln.p2_wire)
        out += struct.pack("<ff", 0.0, 0.0)
        for ln in m.lnets:
            out += struct.pack("<ff", ln.p1_pct, ln.p2_pct)
        out += struct.pack("<ffff", 0.0, 0.0, 0.0, 0.0)
        for ln in m.lnets:
            out += struct.pack("<ffff", ln.b1_z.real, ln.b1_z.imag,
                               ln.b2_z.real, ln.b2_z.imag)
        out += struct.pack("<l", 0)  # 17d
        if m.lnettype != "Z":
            out += struct.pack("<8f", *([0.0] * 8))
            for ln in m.lnets:
                out += struct.pack("<8f", ln.b1_r, ln.b2_r, ln.b1_l, ln.b2_l,
                                   ln.b1_c, ln.b2_c, ln.b1_f, ln.b2_f)
            out += struct.pack("<1s1s", b"S", b"S")
            for ln in m.lnets:
                out += struct.pack("<1s1s", ln.b1_cfg.encode()[:1],
                                   ln.b2_cfg.encode()[:1])

    if m.vseg_segments and m.virtual_wire:
        nv = len(m.vseg_segments)
        out += _BH.pack(18, 11 + 4 + nv * 4, 1, nv)
        out += struct.pack("<l", m.virtual_wire)
        for s in m.vseg_segments:
            out += struct.pack("<l", s)

    with open(path, "wb") as f:
        f.write(out)
