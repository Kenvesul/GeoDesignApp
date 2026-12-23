# Engineering corrections and repeat verification

**AI-assisted software verification, not design approval.** On
`codex/engineering-verification`, both incorrect slope PASS decisions are now
FAIL. The strict Windows audit went from **41 HOLD, 28 REVIEW** to **0 HOLD,
13 REVIEW**. A HOLD is a blocking numerical or input-contract discrepancy.
A REVIEW calls for examination of a mechanism, assumption, or mismatch.
Counts are rule hits, not counts of safe designs. Rules were added during
correction, so fewer warnings were never the objective.

Recalculate affected projects from their original inputs. Keep the previous
outputs as superseded records, not as a basis for a correction multiplier.
No archived user projects were changed. No field performance or regulatory
compliance is certified here.

## Change history

[Original investigation](ENGINEERING_VERIFICATION.md) and
[baseline evidence](../verification/warnings.json) were retained. Each row below
is a separate run of the strict audit. The [comparison CSV](../verification/correction_history.csv)
contains the recorded values at each commit. The [final evidence](../verification/corrected/cases.json)
is from `8b874ec`. The first row is the audit stored in `42c05ed` against the
`9c35024` solver.

The static column is the circular result for `grid_12_20`, not the static
result of the earthquake case. EQ is the independently searched
`earthquake_limit` result. The threshold is applied before display rounding.

| Step | Commit | HOLD | REVIEW | Static | EQ | Difference from preceding run |
|---|---|---:|---:|---:|---:|---|
| Baseline | 42c05ed | 41 | 28 | 1.6766 PASS | 1.3827 PASS | 50 of 72 bench arcs missed the ground by over 0.05 m. |
| 1 | 39b574a | 30 | 25 | 1.2644 FAIL | 1.1040 PASS | Signed Bishop and centroid inertia. The earthquake search still missed an adverse circle. 44 open bench arcs remained. |
| 2 | 2a6c9bd | 13 | 7 | 1.2155 FAIL | 1.0685 FAIL | Closed adjacent intersections, face-based bounds and multiple search starts. Zero open bench arcs. |
| 3 | 88ad03c | 12 | 9 | 1.2161 FAIL | 1.0696 FAIL | Integrate layers and split at load edges. Narrow load at 20 slices went from 0 to 2 kN/m. |
| 4 | 9b80150 | 12 | 11 | 1.2161 | 1.0696 | Independent Spencer equilibrium equations; two contact warnings added. |
| 5 | 51dabda | 4 | 11 | 1.2161 | 1.0696 | Six mid-prop moment errors and two nonconverged passes cleared. |
| 6 | 1471b57 | 2 | 10 | 1.2161 | 1.0696 | Foundation input guards, settlement geometry and correct time labels. |
| 7 | 88a58ca | 0 | 10 | 1.2161 | 1.0696 | Smooth inclined backfill included; no bearing pressure after loss of contact. |
| 8 | 97e2324 | 0 | 9 | 1.2161 | 1.0696 | Withheld thin-toe PASS and added explicit clay adhesion input. |
| 9 | e9717fc | 0 | 9 | 1.2161 | 1.0696 | Current-input desktop results and frozen reports; no numerical regression. |
| 10 | 6146b3b | 0 | 13 | 1.2161 | 1.0696 | Four Bishop tensile-contact warnings added; no FoS change. |
| 11 | 8b874ec | 0 | 13 | 1.2161 | 1.0696 | Interface tangencies: James Bay 1.4981 to 1.4580, Low 1.4360 to 1.4305. James Bay deviation replaced by deep-arc review. |

## Bishop and earthquake

- Use the original coordinates. Low-left to high-right is preferred;
  high-left generates a warning. Signed base angle is positive when dipping
  downslope. Solve the Bishop residual above the denominator poles without
  dropping slices. See [USACE EM 1110-2-1902, Appendix F](https://www.publications.usace.army.mil/Portals/76/Publications/EngineerManuals/EM_1110-2-1902.pdf#page=152)
  for static equilibrium. Under the adopted pseudo-static convention
  `V = (1-kv) Wsoil + Q`, `H = kh Wsoil`, and driving moment divided by radius
  is the sum of `V sin(alpha) + H (yc-ysoil_centroid)/R`. Positive kv acts
  upwards. Surcharge is vertical only; no seismic inertia on Q or change to
  pore pressures is assumed. Review these choices for the project.
- Static circular and applicable dry planar checks use **FoS >= 1.30**.
  The separately searched earthquake circle uses **FoS >= 1.10**. These
  are project thresholds, not blanket code minima. Compare each unrounded
  FoS with its own threshold, govern by the lowest FoS/threshold ratio, and
  keep DA checks separate. The legacy core 1.25 flag is not the app criterion.
- The 3 m, 1V:2H, gamma=19, phi=24 degrees, c=1 kPa static example has a
  two-intersection trial at 1.2202. The corrected search finds 1.2161
  with each of the three 20-slice grids, 1.2163 with 80 slices. For
  phi=26.5 degrees, c=1 and kh=0.10, static 1.3345 meets 1.30, but EQ
  1.0696 is below 1.10. The static and seismic radii are 8.9252 and
  9.2448 m. Independent centroid trial: 1.0747. A feasible lower trial
  can disprove a PASS; a finite search cannot guarantee a global minimum.
- [TBDY 2018](https://www.resmigazete.gov.tr/eskiler/2018/03/20180318M1-2-1.pdf#page=378)
  remains a user-supplied coefficient check. SDS, FS and ground class are
  traceability inputs, not a coefficient generator. **kh was supplied by
  the user/engineer and must be verified against the project-specific TBDY
  2018 seismic design data.** Earthquake and static circles are not forced
  to coincide. No automatic kh derivation or full code check is implied.

The [Loukidis checks](../verification/corrected/loukidis.json) use prescribed
coefficients, not fabricated Turkish seismic data. References:
[GeoStudio Tables 104-106](https://files.seequent.com/PDFs/Geostudio-Slope%20Stability%20Verification%20Manual-Oct2022.pdf#page=89)
and [Slide example 62](https://www.rocscience.com/downloads/slide/Slide_VerificationManual_Part2.pdf#page=53).
The fixed trial is the independent toe-search selection; the free search
is a different problem.

| ru | kh | Published | Old fixed | Corrected fixed | Independent same arc | Corrected free |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | 0.432 | 0.993 | 5.9493 | 0.991358 | 0.991358 | 0.991089 |
| 0.5 | 0.132 | 0.988 | 3.1846 | 0.986477 | 0.986477 | 0.985991 |

## Geometry and loading

[Bench matrix](../verification/corrected/bench_matrix.json): toe and crest
lengths 2, 6 and 9 m independently, both orientations, gamma=19 kN/m3,
phi=35 degrees, c in kPa, 12 x 12 x 8 grid and nominally 20 slices.
Spread is max/min minus one within one orientation. Largest endpoint gap
in the final core matrix was below 1e-12 m.

| c | Circular low-left range | Low-left spread | High-left spread |
|---:|---:|---:|---:|
| 0 | 1.403059 to 1.408261 | 0.371% | 0.415% |
| 1 | 1.776081 | <0.001% | <0.001% |
| 5 | 2.552584 | <0.001% | <0.001% |
| 10 | 3.315158 | <0.001% | <0.001% |

For the exact inputs (0,0), (6,0), (12,3), (end,3) with end=14,18,21
and c=0, each API call gave **1.4083 circular**, centre (3.1161,14.2373),
R=14.1028 m, and **1.4004 governing dry planar**. Both the low-left
stepped slope (0,0), (10,0), (24,5), (26,7), (end,7) and its reflection gave
**2.0976** for end=39,40,45, with representative gamma=20, phi=25 and c=10.
These illustrative properties are not a reconstruction of unknown site soil.

Keep deep arcs visible even if less than half of the span is on sloping
ground. This is a deliberate change from a blanket bench rejection: a deep
weak interface may control. Only adjacent, below-ground intersections qualify.
Set the model floor to a defensible elevation and check boundaries. The
automatic floor is a search bound, not an inferred bedrock surface.
Flat extensions can genuinely admit new mechanisms or change a loaded area.

[Layer checks](../verification/corrected/layered_trials.json): 18 trials,
zero base-soil errors, maximum segment-weight/pore-pressure discrepancy
below 1e-8 and no load discrepancy. The 20 kPa footprint from x=5.9 to
6 m gives 2 kN/m at all six resolutions. The old 10/20/40-slice results
were 0/0/3.84. Use the full soil column for weight and inertia, the base
soil for strength, and soil-only ru or the phreatic line for water pressure.
Midpoint integration still needs mesh review. Permanent/variable surcharge
factoring is not automated.

## Published cases

The last column is **not another search**. It is an independent 1,920-slice
replay on the app's selected circle and span, using the input reconstruction
in [the audit runner](../verification/slopes.py). Published comparisons
screen at 2%, same-arc replays at 0.5%. All seven selected-circle replays
are within 0.5%; six searches are within 2% of the published values.

| Problem | Published | Old app | Corrected | Independent search, 480-slice replay | App arc, 1,920-slice replay |
|---|---:|---:|---:|---:|---:|
| [ACADS 1(a)](https://www.rocscience.com/assets/verification-and-theory/RS2/RS2_SlopeStabilityVerification_Part1.pdf#page=5) | 0.987 | 1.2046 | 0.9849 | 0.9859 | 0.9850 |
| [Li and Lumb](https://www.rocscience.com/assets/verification-and-theory/RS2/RS2_SlopeStabilityVerification_Part1.pdf#page=69) | 1.339 | 0.5981 | 1.3324 | 1.3337 | 1.3336 |
| [Arai and Tagyo](https://www.rocscience.com/assets/verification-and-theory/RS2/RS2_SlopeStabilityVerification_Part1.pdf#page=30) | 1.117 | 0.3374 | 1.1103 | 1.1130 | 1.1130 |
| [Low](https://www.rocscience.com/assets/verification-and-theory/RS2/RS2_SlopeStabilityVerification_Part1.pdf#page=47) | 1.439 | 1.6862 | 1.4305 | 1.4550 | 1.4360 |
| [Greco, four layers](https://files.seequent.com/PDFs/Geostudio-Slope%20Stability%20Verification%20Manual-Oct2022.pdf#page=32) | 1.412 | 0.8569 | 1.4472 | 1.4506 | 1.4484 |
| [Lodalen No. 2](https://bentleysystems.service-now.com/sys_attachment.do?sys_id=09696321976e125081d373b0f053af62#page=130) | 0.951 | 0.3167 | 0.9463 | 0.9464 | 0.9465 |
| [James Bay](https://files.seequent.com/PDFs/Geostudio-Slope%20Stability%20Verification%20Manual-Oct2022.pdf#page=97) | 1.461 | 0.9340 | 1.4580 | 1.4806 | 1.4596 |

**James Bay.** Before the tangent trials, the default result was 1.4981
with both endpoints at domain limits. Setting a 5.5 m floor and using 80
slices gave 1.497665; adding 60 m on both sides with a 16 x 16 x 8 grid
gave 1.507337. The new search includes trial circles tangent to layer
boundaries and the floor. At 80 slices the original and extended profiles
both give 1.459094. At 160 slices the original gives 1.459139. The selected
20-slice arc spans x=4.397 to 149.701 m and reaches y=5.5 m. Only 24.8%
of that span overlaps inclined ground. Check the assumed till elevation,
contact, water and extent before interpreting this mechanism.

**Greco.** App +2.5%, independent search +2.7%. With a zero-elevation
floor, the result changes from 1.447218 at 20 slices to 1.448376 at 80 and
1.448407 at 160. Extending the low bench 60 m gives 1.448376 at 80 slices.
Neither refinement nor the interface trials resolve the difference.
Reconcile the original search window, back flank, material interfaces
and source model with an independent program. Do not fit the soil strengths
to the printed result.

**Scope.** Lodalen and James Bay are reconstructions of published models,
not independent reproductions of field failure or proof of site safety.
The geometry, water and material limitations in the [baseline report](ENGINEERING_VERIFICATION.md)
still apply. No new site records or authenticated textbook pages were supplied.
**Zero exact edition-matched Craig solutions are claimed.** Existing
Craig-style exercises and the student hand check remain separate from
the comparisons above.

## Other checks

- [Fixed trials](../verification/corrected/fixed_trials.json): 36 paired
  static and seismic cases in both directions. Largest Bishop discrepancy
  from the centroid reference was 0.0773%. Spencer solves its own coupled
  force and moment equations on a **Bishop-selected circle**, not a Spencer
  critical-circle search. Maximum absolute relative residuals were
  2.31e-8 and 3.65e-8 or smaller, respectively. Convergence does not
  establish compressive contact.
- [PySlope replays](../verification/corrected/replays.json): four of five
  trials used matching endpoints. Their PySlope/reference differences were
  below 1e-8 FoS. Exclude the c=1 sweep: the adjacent arc ended at x=12 m,
  whereas PySlope used x=13.5992 m. Agreement on a circle centre and radius
  alone does not establish parity.
- [Sheet piles](../verification/corrected/structures.json): integrate piecewise
  net pressure over the whole wall, including the shear jump at the actual
  prop. Evaluate extrema and check free-toe residuals before enveloping depth,
  force and absolute moment separately. Dry mid-prop C1/C2 moments changed
  from 224.9973/314.6210 to 30.8693/50.2770 kN m/m; wet q=12, water depth
  2 m C2 changed from 635.3834 to 139.4716. All 36 independent force,
  depth and moment comparisons passed. The 1 and 3 degree stress tests no
  longer publish designs at a nonconverged depth. This is a free-earth
  model, not a full anchored-wall design; see [USACE EM 1110-2-2504](https://www.publications.usace.army.mil/portals/76/publications/engineermanuals/em_1110-2-2504.pdf#page=50).
- Foundations reject explicit L=0 and unsupported groundwater, including
  z_w=0. Effective dimensions use absolute eccentricities. Four centre
  quadrants replace a single quarter in the rectangular influence method.
  At U=0.50 the requested time is 0.79 years, not t95, which remains 4.52
  years. [JRC A.3.4](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf#page=125)
  reports 14 mm using another settlement model; the app moved from 4.99 to
  16.87 mm. Check net pressure, soil stiffness and the rigidity adjustment.
- Walls now use Coulomb for sloping fill even at zero friction, resolve
  resultant components and include wedge weight over the heel. Horizontal
  coefficients 0.342566 and 0.457067 compare with 0.343 and 0.457 in
  [JRC A.4](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf#page=130).
  The pressure plane ended at the slab top, not the JRC full virtual height
  (corrected in December 2026, see below).
  The stem diagram is not a factored structural envelope. Battered backs are
  unsupported. The no-contact case now returns no pressures instead of
  134800000000 kPa.
- Piles: [JRC A.8.2](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf#page=166)
  shaft component with specified alpha=0.4 gives 152.68 versus 153 kN/m.
  The default alpha=0.5 still gives 190.85 kN/m; it was not tuned.
  Moving the tip 1 mm into stronger clay changes raw end bearing from
  28.63 to 143.14 kN. A numerical PASS is now withheld as REVIEW when
  penetration into the changed material is less than one diameter. This
  is a software screen only, not a standard or a validated influence zone.
  Investigate material below the toe and use project evidence or load tests.

## Calculation corrections, December 2026

These change results. Recalculate every wall, footing, pile, sheet pile and
undrained slope from its inputs. The tables and evidence above predate them.
Tests: [test_calculation_corrections.py](../tests/test_calculation_corrections.py).

"JRC" is the [Eurocode 7 worked examples](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf)
report. Factors were read from it, not from EN 1997-1 or a National Annex.

| Module | Before | Now | Checked against |
|---|---|---|---|
| Wall | Thrust stopped at the top of the base | Acts down to the base underside | JRC A.4: 274.6 / 274.7 kN/m, app within 0.1% (was 222) |
| Wall | Surcharge on the heel resisted sliding and overturning | Excluded there. Bearing takes the worst of surcharge on or off the heel and weight factor 1.0 or 1.35 | Hand sums |
| Wall | Cohesion added to base sliding | Neglected (JRC 3.3.2). Undrained base: min(B' cu,d, 0.4 V) | Hand sums |
| Footing | No sliding check; Hk factored as permanent | Sliding is part of the ULS verdict. Hk is variable, V is Gk only, base friction is 2/3 of the design angle. Bearing is repeated at that lighter V | Hand Annex D |
| Footing, wall | Undrained inclination factor from a linear formula | JRC / Annex D: 0.5 (1 + sqrt(1 - H/(A' cu))) | Hand Annex D |
| Footing, wall, slope | Undrained strength divided by 1.25 in C2 | Divided by 1.40 wherever phi = 0, layer by layer | JRC Table 3.3.2 |
| Footing | A strip settled less than a square | Rectangle of L/B = 10, with a warning | Long rectangle |
| Settlement | Finite-layer influence factor did not vanish at zero depth | Formula corrected. The app itself uses deep ground only | Integrated Newmark stresses |
| Pile | Sand base limit used 1000 instead of 100 kPa | 0.5 pa Nq tan(phi) | Hand sum |
| Pile | Groundwater ignored | Optional depth; warns when blank and sand is present | Integration |
| Pile | C1 base factor 1.0 for every type | 1.25 bored, 1.10 CFA | JRC Tables, section 5 |
| Pile | Steel piles used the concrete friction ratio | 1/2 of phi, as the screen already stated | Hand sum |
| Sheet pile | Dry soil in front even with water behind | Water at excavation level in front, submerged passive soil, hydrostatic both sides | Integration |
| Sheet pile | Action factors defined but unused | C1 1.35 / 1.5, C2 1.0 / 1.3; 1.35 applies to both sides (single source, JRC A.7) | Integration |
| Sheet pile | No unplanned excavation | 10% of the height below the prop, at most 0.5 m, adjustable | JRC 5, A.7 |

Sheet pile depth is measured from the planned excavation level and includes the
over-dig. The key `T_k` is kept for compatibility but holds the design force.

**Built-in examples that no longer pass:** shear-key wall and counterfort wall
(sliding), CFA pile in layered sand, and the strip footing (settlement, which
depends on the L/B = 10 convention).

## Corrections found by comparing with published examples (21 December 2026)

[VALIDATION.md](VALIDATION.md) compares 83 values from 30 published examples.
Three gaps came out of it:

| Module | Before | Now | Source |
|---|---|---|---|
| Pile | No model factor on resistance calculated from soil strength, so JRC A.8.2 showed 57% use where the source shows 100% | Optional input that divides base and shaft resistance. Blank withholds a PASS | EN 1997-1 7.6.2.3(8); 1.75 in JRC A.8.2, 1.5 in Orr Example 3 |
| Slope | Surcharge unfactored in Combination 2 | Variable loads times 1.3 (default), permanent loads times 1.0 | [Orr 2013](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/05-Orr-Slope-stability.pdf#page=10), page 10 |
| Wall | Stem moment and shear shown without load factors or a note | Factored values for both combinations on the screen and in reports | Orr Example 5 |

A surcharge on the slope lowers the Combination 2 factor compared with earlier
versions unless it is marked permanent. Pile projects saved earlier show NOT
ASSESSED instead of PASS until a model factor is entered.

**Combination 1 for slopes** still uses characteristic actions. Orr applies 1.35
to the soil weight. For drained soil that equals dividing cohesion by 1.35. In
18 trial slopes (13 published) the result stayed 3% to 23% above Combination 2,
so Combination 2 governed. Kept as a question for the reviewing engineer.

**Still open.** Water behind retaining walls is not modelled. EQU overturning,
seepage and heave were changed later, see the next section. For the later [TBDY 2018 slope clause comparison and limits on
national factors](CALCULATION_BASIS.md), see Phase 4. All open decisions are in
[REVIEW_CHECKLIST.md](REVIEW_CHECKLIST.md).

## Corrections after the December audit

Seven findings made results look safer than they are. Recalculate footings with
e_L or Hk, walls with a heel and friction or counterforts, sheet piles with water,
and slopes with kv or deep clay.

| # | Before | Now | Effect in a trial case |
|---|---|---|---|
| 1 | Footing: the side along B was always taken as the effective width | The shorter effective side is used for shape factors and the width term. Hk still acts along B | 2 x 2 m, e_L = 0.8 m, C2: 711 kN PASS is now 316 kN FAIL, the same as for e_B = 0.8 m |
| 2 | Footing: Hk had no overturning moment and no message | Height of Hk above the base is an input. Hd x height is added to e_B in every load case. Blank withholds a PASS | 2 x 3 m, Hk = 60 kN at 3 m: use rises from 0.18 to 0.43. Orr Example 2 can now be run on the screen |
| 3 | Counterforts and soil filled the same space, and ribs had full height over the whole heel | Triangular ribs that replace soil | Resisting moment was 8 to 16% too high |
| 4 | Wall friction reduced the pressure on the vertical plane above the heel | With a heel, friction is at most the ground slope. Without a heel, the entered value | Of 24 trial walls that passed with 20 degrees, 15 did not pass without it |
| 5 | The slab thickness always counted as soil cover in front | Cover in front is an input. Blank counts none | Orr Example 5 bearing: within 0.4% of the source when its 0.75 m is entered |
| 6 | EQU overturning used the characteristic soil strength | tan(phi') divided by 1.25 (Table A.2) | In 473 trial walls this row failed 51 times more. The overall result did not change |
| 7 | Sheet pile with water: still water only, heave not checked | Solved for still water and for seepage, the larger depth, force and moment count. Heave check with Table A.17 | 6 m wall, propped, light sand: 6.9 m is now 8.8 m. The old depth reached 103% in the heave check |
| 8 | Earthquake check of slopes: upward kv only | Upward and downward, the lower factor counts, also for non-circular surfaces | Clay slope, kh 0.15, kv 0.075: 0.778 upward, 0.709 downward |
| 9 | Non-circular check in deep clay drifted with the number of slices | Tension between slices is limited to 2c'²/(γF²), which cohesion can carry. The result is recalculated with twice the slices; a change above 2% withholds a PASS | 10 m slope, 40 m of clay below the toe, 40/60/80/120 slices: 0.99/0.80/0.81/0.94. Now 1.09 for all |

**Sheet pile water.** Half of the head difference is lost on each side of the toe.
A separate flow calculation (`verification/flow.py`) gives a mean head of 0.29 to
0.38 of the difference in front of the wall if the excavation is 4 times as wide as
the wall is deep below it, and up to about 0.5 with horizontal permeability 4 times
the vertical. In a
narrower excavation the upward flow is stronger and a PASS is withheld. In 324
propped trial walls the depth grew by 4 to 34%. Uniform ground is assumed. Uplift
of a less permeable layer is not checked.

**Older projects** open as before. A saved National Annex gets the EN values for the
three new factors, and a message names them.

## Slope verdicts

A second audit found slopes that were shown as passing although one check failed. No
factor of safety changes. Only the verdict changes.

| # | Before | Now | Trial case |
|---|---|---|---|
| 1 | The status counted the static, dry planar, earthquake and non-circular checks, but not DA1 | DA1-C1 and DA1-C2 count as well | Clay slope, cu = 30 kPa, 8 m high: characteristic 1.369, C2 0.978. PASS is now FAIL |
| 2 | The stamp in PDF and Word reports counted DA1 only | The stamp covers every check that was run and lists each one that is not met | kh = 0.4: earthquake factor 0.93, stamped PASS. Now stamped FAIL |
| 3 | An earthquake check without a vertical load could pass | A PASS needs kv of at least half of kh (TBDY 2018, 16.13.9). The value is not changed for the user. Screen and example start with half of kh | kh = 0.22: 1.105 with kv = 0, 1.069 with kv = 0.11 |
| 4 | The slope page showed "Review checks" for met and for failed checks | FAIL in red with the checks that are not met. A slope that meets every check keeps the neutral badge | |
| 5 | The student exercise said that the circle at 26.4 degrees meets its threshold | It does not: 1.0097 against 1.30 | |

An undrained slope needs a characteristic factor of 1.40 for C2 (EN 1997-1 Table A.4), so
the static target of 1.30 alone was not enough. Results made before this change cannot be
exported. Run them again from the saved inputs.

## Walls with falling ground and tapered stems

The second audit found walls that passed although they slide. Recalculate walls with a
negative backfill slope and walls with a tapered stem.

| # | Before | Now | Trial case |
|---|---|---|---|
| 1 | If the ground falls away behind a wall with a heel, the pressure at the rear of the heel was level | It acts parallel to the ground, so it also lifts the wall (Rankine) | H 5 m, B 3.3 m, phi' 30, slope -20, C2 sliding: 1.275 PASS is now 0.721 FAIL. The true value is at most 0.902 |
| 2 | Falling ground steeper than the design friction angle was accepted | Refused, like rising ground | phi' 28, slope -25: 1.76 PASS |
| 3 | A tapered stem was weighed at the wrong point and the soil on its back was left out | Vertical front and sloping back as drawn, with the soil on it. Without a heel, the pressure acts on the sloping back | Built-in 4 m example, C2 sliding: 0.600 is now 0.611, still FAIL |
| 4 | A wall that slides so far that no bearing resistance is left gave an input error | FAIL, with bearing use shown as infinite | H 4 m, B 2.4 m, toe 2 m |

**How the first point was checked.** `verification/ec7.py` gives the same forces with
separate code. `verification/wall_wedges.py` gives an upper limit: soil blocks that slide
with the wall. Before the change, 144 of 739 passing trial walls with a slope of -1 to -25
degrees were above that limit with a true factor below 1. After it, none of 850. With a long
heel both limits are the same. With a short heel the app can be up to 31% below the upper
limit, which is on the safe side.

**Less cautious than before:** the soil on the back of a tapered stem adds weight, so
these walls gain a little in sliding and overturning. In the three built-in tapered
examples C2 sliding rose by 1 to 3%.

A wall that tips over still gives a message instead of a result, because there is no base
pressure to calculate. The message now says so. Walls with a uniform stem and level or
rising ground do not change (557 trial walls compared).

## Footings on clay and pile shafts

The second audit and a check of its findings showed footings and piles that passed with too
little margin. Recalculate footings with clay layers, bored and CFA piles in clay, and long
piles in sand.

| # | Before | Now | Trial case |
|---|---|---|---|
| 1 | Clay settlement used the footing pressure at mid-depth for the whole layer. In thick clay this is far too low | The settlement is summed over 200 thin slices per layer. The stress before loading is a straight line from the underside of the footing through the values entered at mid-depth | Built-in clay example (2.5 m wide, 4 m of clay): 37.5 mm is now 82.9 mm, FAIL both times |
| 2 | One preconsolidation pressure counted for the whole layer | It keeps either its distance or its ratio to the present stress over the depth. The larger settlement counts, and a note gives both if they differ by more than 10% | The same example: 67.7 and 82.9 mm |
| 3 | A footing that tips over or slides far gave an input error | FAIL, with the use shown as infinite | B 2 m, Hk 60 kN at 8 m height |
| 4 | Bored and CFA piles in clay used the adhesion of driven piles, up to 1.0 cu | At most 0.55 cu up to cu = 150 kPa, falling to 0.45 cu at 250 kPa, and never above the driven value. A value entered by the user still counts, but not above 1 | Soft clay, cu = 25 kPa: 1.0 is now 0.55. Built-in bored pile with 2 m of it over stiff clay, model factor 1.4: use 1.097 is now 1.138, FAIL both times |
| 5 | Shaft friction in sand grew with depth without a limit | At every depth at most 110 kPa tan(phi'), and at most 47.8 kPa below 28 degrees | Driven, D 0.5 m, phi' 35, water at 2 m: the shaft was 14% too high at 25 m, 26% at 30 m and 52% at 40 m |
| 6 | The screen did not say that the clay is assumed to drain at top and bottom | Screen and reports give the time for both cases. One side only takes 4 times as long | |
| 7 | The note on the halved base also appeared for bored piles in clay and was missing for CFA. The pile weight was never mentioned | Notes match the pile. A new note gives the pile weight and lists what is not included | |

**Sources.** The adhesion follows O'Neill and Reese (1999) as quoted in LibreTexts,
Fundamentals of Foundation Engineering, [section 6.14](https://eng.libretexts.org/Bookshelves/Civil_Engineering/Fundamentals_of_Foundation_Engineering_and_their_Applications_2e/06%3A_PILE_FOUNDATIONS/6.14%3A_Ultimate_geotechnical_strength_of_drilled_shafts_subjected_to_axial_compressive_loads).
The friction limits are the API RP 2A values of 47.8, 67, 81.3, 95.7 and 114.8 kPa from very
loose to very dense sand, as quoted in [section 6.10](https://eng.libretexts.org/Bookshelves/Civil_Engineering/Fundamentals_of_Foundation_Engineering_and_their_Applications_2e/06%3A_PILE_FOUNDATIONS/6.10%3A_Ultimate_geotechnical_strength_of_piles_subjected_to_axial_compressive_load_under_drained_conditions_%28-Method%29)
and on a [SINTEF page](https://sima.sintef.no/docs/latest/riflex/sima/context/Sand.html). The
friction angles for each density come from the
[edafos notes](https://nickmachairas.github.io/temp-edafos-docs/_sources/deepfoundations/capacity.rst.txt).
The originals were not read. The formula stays at or below each value.

**How it was checked.** `verification/ec7.py` calculates both parts with separate code. The
same 3000 random footings and piles were run before and after. Of 144 footings on clay that
passed, 134 now fail, and the separate code confirms each. These trials contain many thick
layers (median 4.9 times the footing width). Of 559 piles that passed, 23 now fail. No footing
without clay changed. All 294 footings that gave an error now show FAIL.

**Less cautious than before:** if the clay is no thicker than about 1.1 times the footing
width, the settlement can be up to 4% lower, because the pressure at mid-depth is then above
the average.

**Old test values.** Two sand piles in `tests/test_pile.py` reach the friction limit. Their
hand calculations were redone with it. The test that shows a passing sand pile uses 280/140 kN
instead of 300/150 kN, because the pile fails C2 at the old load. Orr Example 3 now needs 28.8 m instead of 27.9 m
(source: 14.9 m, without limits).

## Release gate

The [13 remaining review flags](../verification/corrected/warnings.json)
are four Bishop contacts, two Spencer orientation groups, one James Bay
deep mechanism, two Greco discrepancies, one mismatched PySlope arc,
two model differences (foundation settlement and pile shaft), and one
pile-tip sensitivity. Bishop flags the first slice in grid_12_80, Li and
Lumb, Arai and Low. Spencer flagged 30 of 72 fixed trials. Review tensile
bases, water, possible tension cracks and no-tension assumptions with a
qualified geotechnical engineer before relying on these results. No
negative force was silently clipped to obtain agreement.

The desktop invalidates results after edits, project changes and failed runs.
Late responses are ignored. Projects store inputs, not trusted verdicts.
A superseded slope result must be recalculated before export. Tests ran
the PySide student preset, reloaded and reran a seismic Arai project,
compared the recorded results, and read the generated PDF and DOCX with
new solver calls disabled. These were offscreen checks, not a human visual
inspection. No automatic seismic coefficient derivation, action-factor
selection, or independent review of actual project files was performed.

**Windows reproduction** (Python 3.14.3, NumPy 2.4.3, PySlope 1.4.0):

```powershell
$env:QT_QPA_PLATFORM = "offscreen"
python -m pytest -q -rs
python -m verification.audit --strict --output ../engineering-repeat
```

386 passed, 1 skipped (absent Flask UI). The strict audit exited 0 with
25 slope cases, 72 bench searches, 36 paired fixed trials, 18 layered
load trials, 2 Loukidis comparisons, 5 PySlope replays and 84 structural
and foundation rows. All 13 matched published component rows passed.
The final repeat produced byte-identical JSON across all eight evidence
files. Exit 0 means no HOLDs under these checks, not design acceptance.
Keep each new run in its own output directory.
