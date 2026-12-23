# Review by a geotechnical engineer

Software checks show that the equations are programmed as described. They cannot show that the methods, factors and
defaults are right for design. This list is for a chartered (or equivalent) geotechnical engineer who did not write
the software. **No such review has taken place yet.**

## What to read first

1. [VALIDATION.md](VALIDATION.md): the app against published examples, with every difference and its reason.
2. [INPUT_LIMITS.md](INPUT_LIMITS.md): accepted inputs and the cases where a PASS is withheld.
3. [ENGINEERING_CORRECTIONS.md](ENGINEERING_CORRECTIONS.md): what was corrected and what is still open.
4. [OPEN_POINTS.md](OPEN_POINTS.md): unclear points that are not engineering questions.

To repeat the evidence:

```powershell
python -m pytest -q
python -m verification.benchmarks
python -m verification.audit --strict --output ../audit
```

## Decisions that need an engineer

| # | Question | What the app does now | Decision |
|---|---|---|---|
| 1 | Which National Annexes must be supported? | EN defaults or sourced project DA1 factors. Confirm the Turkish project basis and fixed assumptions; no official Turkish National Annex values verified. | |
| 2 | Model factor for calculated pile resistance (7.6.2.3(8)) | The user enters it. Blank withholds a PASS. | |
| 3 | EQU overturning: should soil strength be factored (γφ' = 1.25)? | Yes, tan φ' is divided by 1.25. The value can be changed in the National Annex window. | |
| 4 | Slopes, Combination 1: should soil weight take 1.35? | Characteristic actions. Combination 2 still governed with the factor in 18 trial slopes. | |
| 5 | Friction under a wall or footing base | 2/3 of the design friction angle entered. EN 1997-1 6.5.3(10) allows the full critical state design angle for concrete cast on the ground. | |
| 6 | Wall friction on sheet piles | None (Rankine). The app needs 40% more depth than JRC A.7, which uses 20°. | |
| 7 | Bored piles in sand | End bearing limited to 0.5·pa·Nq·tanφ' and halved. | |
| 8 | Immediate settlement | Rigid footing, 0.8 times the flexible centre value. 25% below Orr's Example 1. | |
| 9 | Slope limits FoS 1.30 static and 1.10 earthquake (TBDY 2018) | See the [16.13 comparison](CALCULATION_BASIS.md). Static target is project-defined. Seismic 1.10 is conditional. Both vertical directions are run. Verify ST, load inertia, soil behaviour, displacement and applicability. | |
| 10 | Cantilever sheet piles: depth and toe | Moments about the toe give d0. The depth is then increased by at least 20%. In 96 trial walls the full force and moment solution needed at most 10.5% more than d0, and at most 9% more in 54 walls with seepage. | |
| 11 | Tension crack in slopes | Depth and water are entered, not derived, and take no partial factor. A blank water depth means a full crack. | |
| 12 | Non-circular surfaces | Spencer on convex surfaces, back at most 75°, toe at most 45°, at most 20% of the base and interslice force in tension, and no more between slices than cohesion can carry. In deep uniform clay (φ = 0) the result is below the circle: 7% with 10 m of clay under a 10 m slope, 15% with 40 m. | |
| 13 | Layered slopes | No PASS without the non-circular check. | |
| 14 | Input ranges and NOT ASSESSED rules | Screening values chosen for this software. | |
| 15 | Seepage and heave at sheet piles | Half of the head difference is lost on each side of the toe. A PASS needs an excavation at least 4 times as wide as the wall is deep below it. Uniform ground. | |
| 16 | Direction of the earth pressure above a heel | At most the slope of the ground, so level for level ground. If the ground falls away, parallel to it, so it lifts the wall. The stem itself is designed without that lift. | |
| 17 | Soil in front of a wall | Counts for bearing only, and only the depth entered. No passive resistance. | |
| 18 | Counterforts | Triangles, full height at the stem and zero at the end of the heel. Weight only, no structural check. | |
| 19 | Bored and CFA piles in clay | Adhesion at most 0.55 cu, falling to 0.45 cu from 150 to 250 kPa. The whole shaft counts. Some methods leave out the top and the lowest part. | |
| 20 | Limit of shaft friction in sand | 110 kPa · tanφ'k at any depth, for every pile type and material. A limit tied to the interface angle would be lower, above all for steel. | |
| 21 | Preconsolidation pressure over the depth of a clay layer | Entered at mid-depth. Same distance or same ratio to the present stress, whichever settles more. | |
| 22 | Weight of the pile | Not added to the load. A note gives the weight and how much heavier it is than the soil it replaces (EN 1997-1, 7.6.2.1). | |

## Not covered by the software

- Water pressure behind retaining walls. Uplift under a less permeable layer. Seepage in layered ground or narrow excavations.
- Reinforced slopes, and soil layers that are not level.
- Sloping ground together with layered backfill.
- Movement of sheet pile walls, load-tested piles, pile groups and pile settlement.
- Negative skin friction on piles, and weaker soil below the toe.
- Structural design of concrete or steel.
- Earthquake design other than the pseudo-static slope check.

## Suggested checks

- [ ] Repeat two examples per module by hand, one of them not in VALIDATION.md.
- [ ] Rerun one real, completed project per module and compare with the approved calculation.
- [ ] Try wrong units and unusual ground, and judge whether the messages are clear enough.
- [ ] Read one PDF report per module as if it were submitted for approval.
- [ ] Decide each question above and state for which uses the software is acceptable.

## Record

| Name and qualification | Date | Version (commit) | Modules reviewed | Accepted for | Conditions |
|---|---|---|---|---|---|
| | | | | | |
