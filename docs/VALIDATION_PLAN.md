# GeoDesignApp education and validation plan

**Scope:** classroom verification of equations, numerical algorithms and input /
output mappings. Do not advertise professional-use validation or compliance.
Reference code for this pass: `4e41ce3`. Results from one check apply only to
the tested model family and conditions.

## What this pass found and changed

- **Slope:** A dry 1V:2H test with `phi' = 26.4°` previously returned a
  governing static FoS of 0.9928 alongside a green PASS (circular Bishop
  FoS 1.5881 and circular DA1 pass). It now displays separate checks and calls
  attention to the below-unity result. Wet, loaded, layered, or cohesive cases
  no longer receive a value from the deliberately narrow dry planar check.
- **Reports:** Slope PDF/DOCX label the DA1 verdict as circular only and include
  the check explanation. Reports now use the run's slice count when rebuilding
  the DA1 table. This does not yet replace reconstruction with a full-precision,
  frozen result snapshot. The dashboard and combined report avoid a generic
  slope pass stamp. Failed slope reruns clear the old exportable result.
- **Retaining-wall input:** Explicit zero cohesion or friction angle for the
  foundation soil no longer silently inherits a non-zero value from backfill.
  A model that can't handle a zero-strength combination should report an
  error, not repair the input silently.
- **Sheet pile:** The old dry 6 m example gave the same 2.1363 m embedment
  and a 54.7795 kN/m prop force for both a top-propped wall and a supposed
  cantilever. At 6.5 m water depth (below excavation but above the computed
  toe), the diagram drew water pressure but the solver returned the dry
  embedment and prop force. The patch rejects cantilevers and water at or
  below excavation instead of returning those numbers. Implement and verify
  those cases before enabling them again.
- **Coverage:** Calculator cases now run through the five public analysis
  entry points. These are small analytic checks, not proof of all options.
  Some existing slope fixtures replace geometry or tune parameters to match a
  published target (e.g. ACADS/Greco). Treat them as regression checks or
  analogues. An error band straddling FoS 1.0 cannot verify the failure-side
  classification. The old README's percentage for sheet piles was not a
  global error bound.

## Build in this order

| Phase | Work | Gate before advancing |
|---|---|---|
| 1. Explain and verify one path | Dry slope learner exercise, API trace, UI check, PDF/DOCX parity plus calculator baselines for the other modules. | The student can predict the answer, see it in the app, and explain the near-unity counterexample. |
| 2. Reproduce published examples | Pin **Craig's Soil Mechanics**, 9th ed.; start with bearing and shallow-foundation examples, Ch. 10 for piles, Ch. 11 for retaining/embedded walls and the slope-stability material. Check exact edition, problem/page and solution using publisher/student materials or legitimate book access. Add one exact published case per module, starting with the spread-foundation JRC example. Do not label the existing numbered presets as verified 9th-edition reproductions. Use the JRC Annex worked examples (A.3 footings, A.4 retaining wall, A.7 anchored sheet pile, A.8 piles) where assumptions match. | Inputs, edition, method, partial factors and key intermediate results agree without tuning. If a method or geometry differs, label “analogue” or compare only the explicitly matched subcalculation. |
| 3. Test limits and failures | Slope: groundwater, clay layers, failure surface touching bounds, mirrored geometry, and grid/slice sensitivity. Foundation: eccentricity at and beyond the effective-area limit, load inclination, groundwater and immediate vs consolidation. Wall: active/passive assumptions, water, loss of base contact and separate soil properties. Pile: tip on a layer boundary, short piles and measured load-settlement data. Sheet pile: non-converged root, differing water levels, near-vanishing passive resistance and staged-support incompatibility. Use Oso and Nicoll Highway as model-limit cases, not numerical pass targets. | Inputs outside scope yield “not assessed” or a clear error. Search/resolution or assumption changes near a decision boundary show an explicit caution. No silent substitution or unsafe default. |
| 4. Make evidence travel across the app | Reuse a versioned, immutable result snapshot across UI/project/PDF/DOCX. Record normalized inputs, units, method, code edition/annex and factors, solver settings, intermediates, comparisons and warnings. Extend stale-input blocking to edits before rerun and all modules. Set up reproducible CI on Windows and offscreen Linux, and capture a minimal class install guide. | Same inputs, settings, checks and pass conditions across entry points. Student can repeat the results on a clean Windows install. |
| 5. Pilot before release | Ask two students and one geotechnical instructor to complete the dry case and one failed/out-of-scope case without coaching. Note where each struggles, then fix the bottleneck. | Each student can explain the force units and state why a number does or does not answer the engineering question; independent instructor checks the published cases and wording. |

### Benchmark record

Use one checked fixture per source and method: case ID and type (analytic /
exact published / analogue / model-limit), source edition and precise locator,
units, loads and soil inputs, drainage/water assumptions, design approach and
National Annex if relevant, method, discretization, expected intermediate and
final values, tolerance per quantity, observed errors, reviewer, and scope.
Set tolerances before running. Use absolute tolerances near zero (e.g.
equilibrium residual) and a case-specific rounding or relative tolerance for
nonzero outputs. Record the effect of refining mesh/search before adopting a
tolerance for numerical examples; never rely on a single percentage.

**Public references:** [Craig companion (ninth edition)](https://routledgetextbooks.com/textbooks/9781138070066/),
[JRC worked examples](https://publications.jrc.ec.europa.eu/repository/handle/JRC85029),
[JRC slope-stability lecture](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/05-Orr-Slope-stability.pdf).
Cite copyrighted problems by location, create your own teaching fixtures, and
do not redistribute instructor-only solutions. Verify the intended Eurocode
edition, its National Annex, and the TBDY provision/profile separately before
claiming any code interpretation. Do not use this teaching fork for project
decisions.

### First published comparison: bearing-capacity factors only

[JRC85029, Annex A.3.3, Table A.3.1, printed p. 112](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf#page=122)
uses characteristic friction angle 38°. Using the app's Annex D factors and
DA1 material factors (1.00 / 1.25 on tangent), the C1/C2 output is:

| Factor | App C1 | Published C1 | App C2 | Published C2 |
|---|---:|---:|---:|---:|
| Nq | 48.933 | 48.87 | 23.195 | 23.17 |
| Nγ | 74.899 | 74.80 | 27.745 | 27.72 |

The differences are about 0.09–0.14%. The precise source of the difference
has not been established; do not silently tune the inputs to match. This is
a check on two intermediate factors, not a reproduction of A.3 bearing
resistance or settlement.
