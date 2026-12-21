# Rules for AI agents and contributors

Read this before you change anything. It applies to every AI tool that works in this folder.

## Warning: licences and copyright

This project is public under the MIT License. One wrong copy can put the owner in breach. **If you are not sure that
something is allowed, do not add it, do not commit it and do not push it.** Write a note as described under
[If something is questionable](#if-something-is-questionable).

1. **Code.** Write it yourself. Never copy or translate code from GPL, AGPL, LGPL, unlicensed or commercial sources,
   answers on forums included. Known GPL or AGPL projects in this field: groundhog, openpile, sheetpilewall,
   OGR-Slip2D. Use them only to compare results.
2. **MIT, BSD or Apache code** may be used if the licence text and the copyright line go into
   [THIRD_PARTY_NOTICES.md](docs/THIRD_PARTY_NOTICES.md) in the same commit, with a comment at the code.
3. **Standards, books and manuals** (Eurocode, TSE, Craig, Rocscience, GeoStudio and others) are protected. Do not
   copy sentences, tables, figures or scans. Use your own words, single values and formulas, and cite the page.
   Never commit their PDF files.
4. **New package or new version.** Read its licence first. Add it to THIRD_PARTY_NOTICES.md. Do not add GPL or AGPL
   packages to the app. Tools used only for tests must stay out of `requirements.in`.
5. **Qt** is used under the LGPL. Allowed modules: Core, GUI, Network, SVG and Widgets. Several others are GPL only,
   for example Qt Graphs, Qt Virtual Keyboard and Qt Quick 3D. Keep the Qt notice in the About window. Keep Qt as
   separate files, never linked into the program.
6. **Windows package.** Do not upload, release or share one unless the owner asks for that package. Never remove
   anything from its `Notices` folder.
7. **Licence files.** Do not edit [LICENSE](LICENSE); extra text stops GitHub from recognising it. Leave the
   copyright line, [DISCLAIMER.md](DISCLAIMER.md) and the AI warnings (`AI_LABEL`, README) as they are unless the
   owner decides otherwise.
8. **Names.** Use product names such as Slide2, GeoStudio or Eurocode only to say what was compared. Do not suggest
   approval, certification or compliance.
9. **Private data.** No passwords, keys, personal emails, client names or real project files in commits.

## If something is questionable

1. Stop. Do not commit or push that part.
2. Write it in `LEGAL_NOTES.local.md` in this folder: what, where, why it is unclear and what you suggest. Git
   ignores files ending in `.local.md`. Never add that file to a commit.
3. Tell the owner and continue with the parts that are clear.

## Before each commit

- Did any text or code come from somewhere else? Check the rules above.
- Is every new package in THIRD_PARTY_NOTICES.md? `tests/test_release.py` checks the runtime packages.
- Commit and push only when the owner asks. Work on the branch the owner names, not on `main`.

## Calculations

- Nobody has approved this software for design. Never remove or soften a warning or a NOT ASSESSED status.
- Never adjust inputs to make a result match a source. Explain the difference in the validation page.
- Unclear engineering points go into [OPEN_POINTS.md](docs/OPEN_POINTS.md) or
  [REVIEW_CHECKLIST.md](docs/REVIEW_CHECKLIST.md).
