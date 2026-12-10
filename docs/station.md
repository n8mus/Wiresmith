# Station facts every antenna model uses

- **QTH:** Saginaw, Michigan (~43.4 N, 84.0 W). Great-circle bearings from
  here: Europe 48–54° (UK 50, Germany 48, Italy 54), Moscow 31°,
  Australia 262–263° (Sydney, Melbourne), Perth 300°, New Zealand 243–247°,
  Japan 326°. US: New England 92°, Florida 171°, Texas 228°, California 262°.
- **Height limit:** 60 ft at the top of any antenna.
- **Feedline: 75 Ω RG-11 for ALL antennas.** SWR in the models is
  referenced to what the RG-11 sees: 75 Ω × the balun/unun's impedance
  ratio (1:1 → 75 Ω, 1.5:1 → 112.5, 2:1 → 150, 4:1 → 300 Ω). A matched
  75 Ω line is 1.5:1 at a 50 Ω rig — the shack tuner takes that out.
- **Ground:** average soil (0.005 S/m, εr 13) unless measured otherwise.
- **Tuner** in the shack (238C).

The super loop runs were first referenced to 200 Ω (4:1 into 50 Ω coax).
On RG-11 through the 4:1 the reference is 300 Ω; the operator's pick, the
3.853 MHz 60 ft version, then reads 1.31 at 3.853 and stays under 2:1 from
3.70 to past 4.0 MHz (1.68 at 4.000) — flatter than at 200 Ω.
