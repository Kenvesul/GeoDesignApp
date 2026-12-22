# Check a calculation before trusting a result

GeoDesignApp is a teaching tool. A result below a reference tolerance verifies
only that calculation under the stated assumptions. Neither a green status nor a
textbook match establishes site suitability or code compliance.

## First exercise: a slope you can check with a calculator

In **Slope**, load **Dry Dense Sand (1V:2H) — Hand Check**, run the analysis and open
**Check this result**. This preset is a **Craig-style analytic exercise**, not an exact
reproduction of a particular edition’s example.

- The face drops 3 m in 6 m: `tan(beta) = 0.5`, so `beta = 26.565°`.
- Dry, homogeneous, cohesionless soil: `phi' = 35°`, `c' = 0`, no surcharge
  and no seismic check. In degree mode, `tan(35°) / 0.5 = 1.400415…`.
- The display should show **1.4004** for the dry planar check. This value is not
  the Bishop circular minimum or the EC7 DA1 design factor. Ordinary and Spencer
  use the circle selected by the Bishop search.
- Change only `phi'` to **26.4°**, rerun and look for **0.9928** and **FAIL**.
  The circular check gives **1.0097**: just above unity, but below the app
  threshold of 1.30. DA1-C2 gives **0.8078**, below 1.00. Explain why the circle
  comes out slightly higher than the planar value, and why neither replaces the
  other. Unity here is a numerical comparison for the exercise, not a design
  acceptance target.
- Switch to a phreatic line or add crest surcharge and rerun. The dry planar
  check should now say **not assessed**, not return a dry value for wet or loaded
  ground. Read the search diagnostics before judging the circular result.
- Export PDF or DOCX. Verify that the document shows the same planar and DA1
  numerical values. Its stamp covers all checks that were run and lists each one
  that is not met. It is not an overall approval.

## Other calculator checks exercised through the public API

These original small fixtures are written out in
[`tests/test_student_reference_cases.py`](../tests/test_student_reference_cases.py).
They check a calculation and its input/output mapping, not every option.

| Module | Assumptions and hand check | Compare |
|---|---|---|
| Spread foundation | Dry 1 m centered strip, depth 1 m, `gamma=18` kN/m³, `phi'=30°`, `c'=0`, vertical load. Use the Annex D rough-base `Nq` and `N_gamma` terms with strip shape factors. | Gross resistance about **512.06 kPa**; per metre run, about **512.06 kN/m** for this 1 m width. C1 vertical action is 135 kN/m in this fixture. This is not a settlement check. |
| Retaining wall | Vertical smooth face, level dry cohesionless backfill, `H=5 m`, `phi'=30°`, `gamma=18 kN/m³`. | `Ka=1/3`; C1 active thrust `Ka gamma H²/2 = 75 kN/m`. The triangular resultant is at H/3 above the base of the retained height. This example does not validate sliding, bearing, water or structural reinforcement. |
| Axial pile | Driven, 0.5 m diameter, 10 m length, one clay layer `cu=20 kPa`; assume the app's `alpha=1` and `Nc=9`. | Shaft `alpha cu pi D L = 314.16 kN`; base `Nc cu pi D²/4 = 35.34 kN`. These assumed coefficients are not calibrated to a site or a load test. |
| Sheet pile | Dry level ground, 6 m retained height, top prop, `phi'=38°`, `gamma=20 kN/m³`, no surcharge. | Compute each combination's `Ka/Kp`. Rebuild active and passive triangular resultants and check horizontal force and moment balance at the returned minimum embedment. It does not check steel resistance, anchor capacity, or staged excavation. |

## Real cases: know when not to use the number

1. **Oso landslide, Washington.** Start with the USGS [soil characterization tables](https://pubs.usgs.gov/of/2015/1089/)
   and [basal-liquefaction study](https://pubs.usgs.gov/publication/70209110).
   Make two columns: measured inputs you can actually justify (e.g. unit weight
   where measured) and quantities not established by those measurements
   (e.g. a time-varying pore-pressure field and post-failure resistance).
   Do not fill gaps from the default soil library. A circular static
   calculation could be an explicitly idealised sensitivity exercise; it
   cannot reproduce the liquefaction mechanism or runout. Expected answer:
   **not assessed by this model**, not “match the observed failure with FoS = 1.”
2. **Nicoll Highway, Singapore.** Read the [Committee of Inquiry executive summary](https://www.nas.gov.sg/archivesonline/data/pdfdoc/20050513987.pdf).
   Make a checklist of staged excavation, multi-level support, and structural
   strut/waler capacity. The app's single-prop free-earth equilibrium model does
   not reproduce those checks. Expected answer: **a converged embedment
   calculation cannot verify that support system**. This is a reading exercise,
   not an automated case reconstruction.

### Boundary exercise you can run

Use the dry 6 m sheet-pile example above with a top prop, set water-table depth
to **6.5 m**, and run. This should give an input explanation, not a design
result. Then clear the water, select **Cantilever** and compare the embedment
and moment with the propped wall. The original software produced
plausible-looking numbers for both cases without covering either.
This is a synthetic edge check inspired by the need to separate the
support and water assumptions, not a simulation of Nicoll Highway.

## Run the checks

Install the normal dependencies plus `pytest` and `pytest-qt` with Python 3.12.
In PowerShell, from the repository:

```powershell
$env:QT_QPA_PLATFORM = 'offscreen'
python -m pytest -q tests/test_student_slope_checks.py tests/test_student_reference_cases.py
```

Use the [Craig ninth-edition companion](https://routledgetextbooks.com/textbooks/9781138070066/)
for edition-matched materials and the [European Commission JRC worked examples](https://publications.jrc.ec.europa.eu/repository/handle/JRC85029)
for public cross-checks. Follow the [development and validation plan](VALIDATION_PLAN.md)
before labelling a fixture an exact published reproduction.
