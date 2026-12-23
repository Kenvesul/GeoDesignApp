# Phase 4: checking a calculation

This is a review aid, not an approval. A numerical PASS applies only to the
named calculation. A limited method can give NOT ASSESSED, and a numerical
failure is still a failure. See the [open review](REVIEW_CHECKLIST.md) and
[published comparisons](VALIDATION.md). A chartered geotechnical engineer has
not signed off these assumptions.

## Selecting the project basis

1. In **Analysis > National Annex**, inspect the EN recommended values. These
   are the unchanged first-generation DA1 defaults, **not** national values.
2. For a Turkish project select **Türkiye (TR) | Project factors**. Enter the
   project or annex identifier, source edition and table reference, then the
   complete action, strength, EQU, HYD and pile factors. The EN column is for
   comparison only. Check the fixed assumptions below before confirming.
3. Enter pile model factors on the pile page. Enable the earthquake screen
   separately on the slope page. Neither follows from selecting Türkiye.
4. Run the analyses. A change of basis invalidates displayed and in-flight
   results. A saved project retains the selection. Older projects, new projects
   and the sample project select EN. Recalculate before comparing.
5. Read the calculation basis and warnings in each PDF or Word section, also
   in the combined PDF. The calculation freezes the software and API versions,
   design basis, formulas, assumptions and applicable factors. A legacy result
   without this record is not evidence of which factors were used.

**Why not a built-in Turkish table?** The Turkish Society for Soil Mechanics
and Geotechnical Engineering reported no national annex for EN 1997 at the
time of its [2024-25 activity report, pp. 5 and 8](https://zmgm.org.tr/storage/zmgm/content-files/17-04-2025-ZMGM%20Faaliyet%20Raporu%202024%20-%202025.pdf#page=8).
No later official factor set was verified for this implementation. This is not
a claim about current legal status. Obtain the applicable TSE publications,
contract documents and engineer's instructions before using a project set.
The program does not authenticate a source or determine the governing
jurisdiction. Leave the default labelled EN for educational comparisons.

### Factor scope

The [JRC first-generation worked examples](https://eurocodes.jrc.ec.europa.eu/sites/default/files/2022-06/2013_06_WS_GEO.pdf)
guide the clause references and comparisons. Clause numbers identify checks;
they do not imply that the standard prescribes every model choice below.
See the [JRC explanation of national parameters](https://eurocodes.jrc.ec.europa.eu/en-eurocodes-implementation/nationally-determined-parameters).

| Module | What uses selected values | Boundaries to check |
|---|---|---|
| Footing | A1 adverse G/Q, A2 Q, M2 friction, cohesion or cu; Annex D and 6.5 | Favourable G alone for sliding and alternate inclined bearing; 6.6 settlements use characteristic loads. Clay is summed in thin slices, with the less favourable of two profiles of preconsolidation pressure. |
| Retaining wall | Same GEO factors, including the wall angle limit and stem actions; EQU G adverse/favourable, Q and tan(phi) | 9.5, 9.7 and 2.4.7.2; EQU divides tan(phi) by its own factor (EN 1.25), without cohesion credit. Friction above a heel is limited to the ground slope; if the ground falls away, the pressure acts parallel to it. Soil in front counts only if entered. No hydrostatic pressure behind the wall. |
| Pile | A1 G/Q and A2 Q, R1 and R4 base/shaft separately for driven, bored and CFA | M1 in both combinations. Check the extra resistance model divisor under 7.6.2.3(8) separately. Missing divisor withholds a pass. Shaft: at most 0.55 cu for bored and CFA piles in clay, and at most 110 kPa · tan(phi) in sand. |
| Sheet pile | A1 adverse G/Q, A2 Q, M2 friction; HYD G adverse/favourable | 9.3.2.2, 9.5, 9.7 and 10.3; one prop or a cantilever, Rankine, still water and seepage in uniform ground. Embedment, prop load and bending have independent envelopes. |
| Slope | M2 for each layer plus A2 Q for variable surcharge in C2 | 11.5; characteristic loads in C1 remain an open review item. Permanent surcharge factor 1. DA2/DA3 are comparison approximations, not independent national checks. No changes to characteristic or seismic search. |

Fixed at 1: M1, A2 G, GEO favourable G where used, non-pile R1. M2
divides tan(phi) and cohesion, treating zero friction as undrained strength.
Do not use this DA1 subset if the project needs a different approach, partial
factors outside the supported set or other load cases. Numeric input bounds
(0.5 to 1 for favourable EQU and HYD G, 1 to 3 otherwise) are software limits, **not**
approved ranges.

API: omit `national_annex` or use null for EN. For a custom set, start from the
**schema** of `api.get_design_basis()`, set `jurisdiction` to `TR` or
`PROJECT`, and replace name, edition, source and the complete factors mapping
with reviewed data. Pass it to `api.get_design_basis(profile)` to validate it,
then as `national_annex` to any analysis. Partial or unknown factors, invalid
numbers and other standards are rejected. The output `calculation_basis`
includes a detached record, not an input profile. Historic `get_ec7_factors()`
is reference data only. The tests use synthetic values, not national tables.

## Methods added in Phase 6

Each was compared with [published examples](VALIDATION.md) and with separate code in `verification/`.

**Layered backfill.** Rankine pressure in each level layer: Ka(σ'v + q) - 2c√Ka, never below zero. No wall friction and
no sloping ground. The soil under the base is entered separately. Drained backfill only, as for one soil.

**Cantilever sheet pile.** Simplified fixed-earth method: moments about a point O near the toe give the depth d0. The
soil below O supplies the reaction R that closes horizontal equilibrium. The depth below O is the larger of 0.2 d0 and
the length needed to supply R. Movement is not calculated and often governs.

**Seepage and heave at sheet piles.** Water stands at z_w behind the wall and at the design level in front. Half of the
head difference Δh is lost on each side of the toe, evenly over the depth. The wall is solved with still water and with
this seepage, and the larger depth, prop force and moment count. Heave: 1.35 · γw · Δh/2 must not exceed 0.90 · γ' · d
(EN 1997-1 eq. 2.9b and Table A.17), d below the design level. The excavation must be at least 4 d wide; otherwise a PASS
is withheld.

**Tension crack.** The surface ends at the crack bottom on its uphill side. Soil above gives no strength. Water of depth
hw pushes with ½ · 9.81 · hw², hw/3 above the crack bottom. Neither depth nor water is factored in C1 or C2. Every surface
is also solved without the crack and the lower factor counts, because a crack deeper than the tension zone would
otherwise raise the result.

**Non-circular surfaces.** Spencer (1967): parallel interslice forces that satisfy force and moment equilibrium. The
search starts from circles and from blocks along each layer boundary and moves the corners of surfaces made of straight
pieces. Final surfaces are recalculated with exact slices. Surfaces are convex, at most 75° steep at the back and 45° at
the toe, and need little tension. Between slices it may not exceed 2c²/(γF²), the most that cohesion can carry on a
vertical face. The lowest factor is recalculated with twice as many slices. Points to watch:

- It is a numerical search. It does not prove that no lower surface exists.
- In deep uniform clay (φ = 0) it is on the safe side of the circle, which is close to the known solution: 7% below it
  with 10 m of clay under a 10 m slope, 15% with 40 m and 19% with 80 m. The result says so.
- In eight ordinary slopes the factor was within 0.03% of separate code, in the deep clay slopes above within 0.2%.
- In steep clay every surface may need tension near the crest. The app then asks for a tension crack and withholds a PASS.

## TBDY 2018 scope check

Reviewed against the [official regulation, Annex, section 16.13, printed
pp. 357-359, PDF pp. 378-380](https://www.resmigazete.gov.tr/eskiler/2018/03/20180318M1-2-1.pdf#page=378).
Scope: **slope stability only**, not certification of the suite or of a site.
The standing project target is 1.30 static. The optional, independently
searched pseudo-static Bishop screen compares unrounded FoS with 1.10.
The result's `standards.TBDY2018.passes` means the numerical target only;
`compliance_status` is **NOT ASSESSED** even if that target is met.

| Provisions | Engineering review | App boundary |
|---|---|---|
| 16.13.1-2 | Determine building and slope scope, safety and serviceability, applicability of the DTS=4 exception and interaction with structural supports. | No DTS assignment, exemption or soil-structure interaction check. |
| 16.13.3-4, Eq. 16.27 | Review design resistance, governing failure mode and the comparison of driving and resisting effects. | Circular search, plus non-circular surfaces when switched on. No automatic selection of an appropriate mechanism or separate seismic material factors. Do not double-factor mobilised strength. |
| 16.13.5-6 | Check total-stress undrained clay versus effective-stress sand, large-strain strength of old slides and cyclic pore-pressure rise. | Entered strengths and water conditions only; none inferred from ground class. |
| 16.13.7-8 | Do not use the equivalent-static method for abrupt terrain/stratigraphic irregularities or liquefiable/sensitive soils subject to major cyclic stiffness loss. Assess permanent movement where required. | No automatic eligibility, cyclic softening or displacement assessment. |
| 16.13.9, Eq. 16.28 | Horizontal action is 0.2 W SDS ST; both signs of half the horizontal force apply vertically. Review participation of forces on the slope. | Inertia acts on soil mass. Surcharge acts vertically only. The supplied kv is run upward and downward and the lower factor is kept. |
| 16.13.10 | Review topographic amplification for DTS 1, 1a, 2, 2a and the specified geometry, ridge and potential slip location conditions. | No automatic ST selection. Site factor FS is not ST. |
| 16.13.11, Eqs. 16.29-32 | Review iterative mobilisation, slice equilibrium, coefficient convention (kh = 0.2 SDS and kv = +/- 0.5 kh in the slice description) together with 16.13.9-10. The 1.10 value is conditional, excluding special risks. | Bishop uses signed angles and the soil centroid lever arm. It is a screening calculation, not a complete clause-by-clause implementation. |

The engineer supplies SDS, FS, ground class, kh and optionally kv. The first
three are recorded, **not used to derive kh**. The software flags a deviation
from half kh for the vertical magnitude without changing the input. With kv
blank or zero no vertical load is run. A kv below half of kh withholds a PASS. Determine the project coefficients,
select an appropriate method and check all governing cases independently.

## Second-generation transition

[BSI's BS EN 1997-1:2024 notice](https://knowledge.bsigroup.com/products/eurocode-7-geotechnical-design-general-rules-1)
places UK withdrawal of first-generation Eurocodes on 30 March 2028. That is
not a Turkish adoption date. See also the
[JRC second-generation programme](https://eurocodes.jrc.ec.europa.eu/second-generation-eurocodes).

1. Obtain the applicable adopted parts, National Annexes and effective dates.
   Map actions, limit states, material/resistance models and structure-specific
   rules independently of the first-generation factor set.
2. Add a separate edition identifier, input validation, equations and report
   references. Do not relabel a DA1 calculation or silently migrate a project.
3. Establish edition-specific independent benchmarks and side-by-side regression
   evidence. Require external engineering review before enabling the edition.
   Until then the 2024 standard is rejected, not simulated by changing factors.
