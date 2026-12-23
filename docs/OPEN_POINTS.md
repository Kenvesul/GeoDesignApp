# Open points

Notes on points that were not clear while this branch was built. Each has the choice made for now, so that testing can
start. Nothing here is decided. Engineering questions 1 to 22 are in [REVIEW_CHECKLIST.md](REVIEW_CHECKLIST.md) and are
not repeated.

## For the project owner

| # | Point | For now |
|---|---|---|
| A1 | `main` is what visitors see first on GitHub. | Since 22 December 2026 it has the same corrected version as `codex/engineering-verification`, with the same AI warning. |
| A2 | Who tests, and which modules first? | Open to anyone. |
| A3 | Is feedback collected in public GitHub issues or privately? | GitHub issues, without project data. |
| A4 | How do later changes reach `main`: the whole test branch at once, or one module at a time after feedback? | The whole branch was merged on 22 December 2026. |
| A5 | When may the AI warning be removed, and who decides? | It stays until a geotechnical engineer has accepted the software. |
| A6 | Which certificate and publisher name sign the Windows installer? | Unsigned. The package builds and passes its own check, but testers run the app from source. |
| A7 | Version number: this branch and `main` both say 3.0. | Testers report the commit. |

## For the software

| # | Point | For now |
|---|---|---|
| B1 | Plots exported alone as PNG do not carry the AI warning. PDF and Word reports do, on every page. | Left as is, to keep the plots readable. |
| B2 | Should the non-circular check be on by default? It makes a run 1 to 4 s long. | Off. A slope with different layers gets no PASS without it. |
| B3 | A tension crack depth could be suggested from the soil values. | The user enters it. A depth above theory gives a warning. |
| B4 | Layered backfill with sloping ground. | Refused. No published example with all inputs was found. Wall friction counts only without a heel. |
| B5 | Movement of cantilever sheet piles. | Not calculated. Walls higher than 6 m are NOT ASSESSED. |
| B6 | Non-circular factor in deep uniform clay is 7 to 19% below the circle. | Reported, with a note that it is on the safe side. |
| B7 | `.ai/CONTEXT.md` describes version 3.0 and is partly out of date. | Kept, with a note at the top. Two older guides were deleted on 23 December 2026. |
| B8 | The slope page shows "Review checks" when a check fails. Reports show FAIL. Should the page also say FAIL? | Yes, since 22 December 2026. The page shows FAIL and names the checks that are not met. |
| B9 | The slope plot is titled "Critical Slip Circle" and lists Bishop first, also when a non-circular surface governs. | Left as is. The box and legend show both factors. |
| B10 | Real counterforts may not be triangles. | Triangles are assumed, and a note says so. |
| B11 | Ground that falls away behind a wall with a short heel. | Safe limit used. In 850 trial walls the sliding factor was 0 to 31% below the upper limit from sliding blocks. The true value lies between the two. |
| B12 | The wall plot draws the soil in front at the top of the slab, not at the cover entered. | Left as is. The reports state the cover. |
| B13 | Hk acts along B only. A horizontal load along L needs its own input. | Not covered. Enter the footing turned round. |
| B14 | Water in front of a sheet pile is always at the design excavation level. | Higher water, tides and pumping levels are not covered. |
| B15 | Clay may drain on one side only, which takes 4 times as long. The user cannot choose. | Both times are shown. The settlement check uses the final value, so it does not change. |
| B16 | The adhesion of bored piles and the friction limits in sand come from pages that quote the originals. | Compare with O'Neill and Reese (1999) and API RP 2A when they are at hand. |

## Feedback received

| Date | Module | Reported by | Point | Result |
|---|---|---|---|---|
| | | | | |
