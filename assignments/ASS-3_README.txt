FINAL SAND MODEL - MINIMAL RHINO 8 HANDOFF

Required runtime files (keep together):
  Final-Sand.gh
  dense-state.bin

Open Rhino 8, start Grasshopper, then open Final-Sand.gh.
Keep RUN / PAUSE set to False to inspect the saved final state.
Enable the Grasshopper solver and the Python component if prompted.
The definition loads all 512,000 particles at physical time 0.770 s.
RUN=True continues the calculation in memory. RESET starts a fresh
full-plate release. Count=512000 loads the supplied final snapshot.

Requirements: Rhino 8 with Grasshopper, Python 3 Script and the bundled
Kangaroo 2 solver library available. Verified on Rhino 8.37 for macOS.
Other Rhino 8 versions and Windows have not been tested. Do not use Rhino 9.
The Python component embeds the compiled C# contact solver and board
geometry. The two runtime files are sufficient; no separate Rhino model,
DLL, Python file, scene JSON or animation is loaded. README.txt explains use.

Physics: gravity 9.81 m/s^2, sphere diameters uniformly distributed from
0.64 to 0.96 mm, material density 2650 kg/m^3, static friction 0.60,
dynamic friction 0.45, rolling resistance 0.025, restitution 0 and
step size 0.0005 s. No springs or independent air-drag term.
The custom rigid-contact solver accounts for rotation and contact impulses;
Kangaroo transports the particle positions. This is not a stock Kangaroo
granular-material model. Material parameters are not experimentally calibrated.

The preview uses up to 180,000 points and supported sand-surface meshes.
Physics and the saved state contain all 512,000 particles. Dimensions are mm.
Upper plate: 287.498 x 238.313 x 3. Lower tray: 311.498 x 262.313 x 2.
Clear distance between plates: 45. At the recorded endpoint, 91.4% of the
particles satisfy the near-rest speed thresholds. Startup contact diagnostics
refresh after stepping; a zero startup value does not mean exact zero overlap.

All component labels, embedded Python comments and these instructions are
in English. Embedded binary and geometry payloads are intentionally retained.
