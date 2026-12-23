# Input limits and NOT ASSESSED

These limits catch typing and unit mistakes. They are **screening values chosen for this software, not limits from
Eurocode 7 or TBDY 2018**, and need review by a geotechnical engineer. A value inside a range can still be wrong for the site.

- **Accepted**: outside this range the run is refused and the message names the field.
- **Usual**: outside this range the run goes ahead with an "Unusual value" warning.
- Both are set in `core/guards.py`. A test fails if this page and the code differ.

The unit weight range leaves out lightweight fill such as expanded clay or EPS.

## Statuses

| Status | Meaning |
|---|---|
| PASS | The checks the software makes are satisfied. |
| FAIL | At least one check is not satisfied. Never changed by the rules below. |
| NOT ASSESSED | The numbers would pass, but the method does not cover this case. |

## When a PASS becomes NOT ASSESSED

| Analysis | Case |
|---|---|
| Footing | φ = 0 (clay) without consolidation data: long-term settlement is unknown. |
| Footing | A horizontal load without its height above the base: the overturning moment is unknown. |
| Retaining wall | φ = 0 backfill: water-filled tension cracks and long-term pressure are not covered. |
| Retaining wall | The wall passes only because of cohesion in the backfill. |
| Pile | Length below 5 diameters. |
| Pile | The toe enters the bearing layer by less than one diameter. |
| Pile | No model factor was entered (EN 1997-1, 7.6.2.3(8)). The National Annex sets the value. |
| Sheet pile | Cantilever higher than 6 m: movement normally governs and is not calculated. |
| Sheet pile | φ'k below 20°: probably clay, and undrained behaviour is not covered. |
| Sheet pile | Water without the excavation width, or an excavation narrower than 4 times the wall depth below it: upward flow is stronger than assumed. |
| Slope | The lowest static or earthquake factor of safety is at the edge of the search. |
| Slope | The water line is above ground level. |
| Slope | The earthquake check has kh = 0. |
| Slope | The earthquake check has kv below half of kh (TBDY 2018, 16.13.9). |
| Slope | The layers differ in strength and the non-circular check is off. A surface along a weak layer can have a much lower factor. |
| Slope | The non-circular search found no surface as low as the critical circle, or its lowest surface meets the edge of the ground profile. |
| Slope | The non-circular factor changes by more than 2 % with twice as many slices, or no surface was found for one vertical earthquake direction. |

## Checks between inputs

- Footing: shorter side is B; the vertical load stays inside the footing (if the moment of the horizontal load moves it out, the result is FAIL); bearing pressure is plausible; consolidation data are complete and consistent, also for each clay layer.
- Wall: toe and stem fit on the base; counterforts are thinner than their spacing; soil in front is lower than the wall; the backfill slope, up or down, is flatter than the design friction angle and wall friction does not exceed it.
- Pile: layer thicknesses add up to the pile length; clay has cu and sand has a friction angle.
- Wall with layers: only the last layer has no bottom depth; the foundation soil is entered separately; ground is level.
- Sheet pile: prop is on the wall; a cantilever has no prop; water is above the excavation level.
- Slope: size is plausible in metres; the surcharge is on the slope and not near the toe, where it would help; circles × slices is at most 5,000,000.
- Tension crack: shallower than the slope is high; water is not deeper than the crack. A blank water depth means a full crack. A crack deeper than half the slope or more than 10% deeper than the theoretical depth 2c'/(γ(1 - ru)√Ka) gives a warning.
- All: c'k above 200 kPa together with a friction angle is refused; use φ = 0 to enter cu.

## Ranges

### Footing

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| Unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| Friction angle φ'k | ° | 5 to 44.9 or 0 | 15 to 42 |
| Cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
| Width B | m | 0.2 to 60 | 0.4 to 12 |
| Length L | m | 0.2 to 200 | 0.4 to 60 |
| Embedment Df | m | 0.05 to 20 or 0 | 0.05 to 5 |
| Eccentricity e_B | m | -30 to 30 | -30 to 30 |
| Eccentricity e_L | m | -100 to 100 | -100 to 100 |
| Permanent load Gk | kN or kN/m | 1 to 500000 or 0 | 1 to 500000 |
| Variable load Qk | kN or kN/m | 1 to 500000 or 0 | 1 to 500000 |
| Horizontal load Hk | kN or kN/m | 1 to 500000 or 0 | 1 to 500000 |
| Height of Hk above the base | m | 0.05 to 100 or 0 | 0.1 to 20 |
| Elastic modulus Es | kPa | 500 to 1000000 | 2000 to 200000 |
| Poisson's ratio ν | - | 0.01 to 0.499 | 0.1 to 0.499 |
| Settlement limit s_lim | m | 0.001 to 0.3 | 0.005 to 0.05 |
| Clay thickness H | m | 0.1 to 60 | 0.3 to 30 |
| Compression index Cc | - | 0.005 to 10 | 0.05 to 1.5 |
| Swelling index Cs | - | 0.001 to 3 or 0 | 0.005 to 0.3 |
| Initial void ratio e0 | - | 0.1 to 15 | 0.3 to 3 |
| Initial σ'v0 | kPa | 1 to 5000 | 5 to 1000 |
| Preconsolidation σ'pc | kPa | 1 to 10000 | 5 to 3000 |
| Consolidation cv | m²/year | 0.01 to 1000 | 0.1 to 100 |
| Target consolidation U | - | 0.01 to 0.999 | 0.1 to 0.99 |

### Retaining wall

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| Unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| Cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
| Friction angle φ'k | ° | 5 to 50 or 0 | 15 to 42 |
| Foundation unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| Foundation friction angle φ'k | ° | 5 to 44.9 or 0 | 15 to 42 |
| Foundation cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
| Wall height H | m | 0.5 to 20 | 1 to 10 |
| Base width B | m | 0.3 to 30 | 0.6 to 12 |
| Toe width | m | 0.02 to 15 or 0 | 0.02 to 5 |
| Stem base thickness | m | 0.1 to 3 | 0.2 to 1.5 |
| Stem top thickness | m | 0.1 to 3 | 0.2 to 1 |
| Base slab thickness | m | 0.1 to 3 | 0.2 to 1.5 |
| Surcharge q | kPa | 0.1 to 500 or 0 | 1 to 100 |
| Wall friction δ | ° | 0 to 50 | 0 to 35 |
| Wall back face angle | ° | 45.1 to 90 | 70 to 90 |
| Backfill slope β | ° | -30 to 45 | -5 to 35 |
| Shear key depth | m | 0.05 to 3 or 0 | 0.1 to 1.5 |
| Shear key width | m | 0.05 to 3 or 0 | 0.1 to 1.5 |
| Counterfort spacing | m | 0.5 to 15 or 0 | 1.5 to 6 |
| Counterfort thickness | m | 0.1 to 2 or 0 | 0.2 to 1 |
| Soil cover in front, ground to base underside | m | 0.05 to 15 or 0 | 0.2 to 4 |

### Retaining wall backfill layer

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| bottom depth | m | 0.01 to 25 | 0.2 to 15 |
| unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| friction angle φ'k | ° | 5 to 50 or 0 | 15 to 42 |
| cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |

### Pile

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| Diameter D | m | 0.1 to 4 | 0.2 to 2.5 |
| Pile length L | m | 1 to 120 | 3 to 60 |
| Pile unit weight | kN/m³ | 10 to 80 | 22 to 78.5 |
| Groundwater depth z_w | m | 0 to 100 | 0 to 100 |
| Permanent load Gk | kN | 1 to 500000 or 0 | 1 to 500000 |
| Variable load Qk | kN | 1 to 500000 or 0 | 1 to 500000 |
| Model factor on resistance | - | 1 to 3 | 1 to 2 |

### Pile soil layer

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| thickness | m | 0.001 to 120 | 0.2 to 60 |
| unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| friction angle φ'k | ° | 5 to 44.9 or 0 | 15 to 42 |
| undrained strength cu | kPa | 0.1 to 1000 or 0 | 0.1 to 500 |
| earth pressure coefficient K_s | - | 0.1 to 3 | 0.4 to 2 |
| adhesion factor α | - | 0.05 to 1 | 0.2 to 1 |
| interface friction ratio | - | 0.2 to 1 | 0.4 to 0.9 |

### Sheet pile

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| Unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| Friction angle φ'k | ° | 5 to 44.9 | 25 to 42 |
| Cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
| Retained height h | m | 0.5 to 30 | 1.5 to 12 |
| Surcharge q | kPa | 0.1 to 500 or 0 | 1 to 100 |
| Groundwater depth z_w | m | 0 to 100 | 0 to 100 |
| Excavation width | m | 0.5 to 1000 | 2 to 200 |
| Over-dig allowance | m | 0.01 to 3 or 0 | 0.01 to 1 |
| Prop level | m | -30 to 0 | -30 to 0 |

### Slope

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| Unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| Friction angle φ'k | ° | 5 to 60 or 0 | 15 to 45 |
| Cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
| Pore pressure ratio ru | - | 0 to 0.99 | 0 to 0.6 |
| Surcharge q | kPa | 0.1 to 500 or 0 | 1 to 100 |
| SDS | - | 0.01 to 4 | 0.05 to 3 |
| FS | - | 0.3 to 5 | 0.5 to 4 |
| Horizontal coefficient kh | - | 0.001 to 1 or 0 | 0.02 to 0.5 |
| Vertical coefficient kv | - | 0.001 to 0.99 or 0 | 0.005 to 0.35 |
| Grid n_cx | - | 2 to 100 | 6 to 60 |
| Grid n_cy | - | 2 to 100 | 6 to 60 |
| Grid n_r | - | 1 to 100 | 4 to 60 |
| Number of slices | - | 5 to 2000 | 10 to 200 |
| Tension crack depth | m | 0.1 to 50 or 0 | 0.3 to 10 |
| Water depth in the crack | m | 0.01 to 50 or 0 | 0.01 to 10 |
| Search xc min | m | -10000 to 10000 | -10000 to 10000 |
| Search xc max | m | -10000 to 10000 | -10000 to 10000 |
| Search yc min | m | -10000 to 10000 | -10000 to 10000 |
| Search yc max | m | -10000 to 10000 | -10000 to 10000 |
| Search r min | m | -10000 to 10000 | -10000 to 10000 |
| Search r max | m | -10000 to 10000 | -10000 to 10000 |
| Model floor elevation | m | -10000 to 10000 | -10000 to 10000 |
| Surcharge x start | m | -10000 to 10000 | -10000 to 10000 |
| Surcharge x end | m | -10000 to 10000 | -10000 to 10000 |

### Slope soil layer

| Input | Unit | Accepted | Usual |
|---|---|---|---|
| bottom depth | m | 0.01 to 1000 | 0.1 to 200 |
| unit weight γ | kN/m³ | 10 to 25 | 15 to 23 |
| friction angle φ'k | ° | 5 to 60 or 0 | 15 to 45 |
| cohesion c'k (cu if φ = 0) | kPa | 0.1 to 500 or 0 | 0.1 to 500 |
