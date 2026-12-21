# CONTEXT.md — GeoDesignApp AI Session Guide

> **Read [AGENTS.md](../AGENTS.md) first: licensing rules.** This page describes v3.0 and is partly out of date.

**Last updated:** 2026-11-28 | **Version:** 3.0

---

## 1. Project Identity

| Item | Value |
|---|---|
| App | GeoDesignApp v3.0 — PySide6 Desktop Geotechnical Suite |
| Standards | Eurocode 7 (EN 1997-1:2004 DA1/DA2/DA3/EQU) & TBDY 2018 |
| Language | Python 3.12+ |
| UI | PySide6 6.6+ (Light/Dark QSS themes, `.geoproj` save/load, threaded `QThreadPool`) |
| Modules | Dashboard, Slope, Foundation, Wall, Pile, Sheet Pile (all 6 complete) |

---

## 2. Architecture Rules — Never Break These

```text
models/ → core/ → api.py → desktop/pages/  (PySide6)
                        ↘ exporters/       (Matplotlib, ReportLab, python-docx, pypdf)
```

| Layer | Hard rule |
|---|---|
| `models/` | stdlib only; no imports from `core/` |
| `core/` | stdlib + numpy only; NO UI, NO Qt, NO reportlab |
| `api.py` | accepts/returns plain dicts/primitives/bytes only; NO Qt; single definition per public function |
| `exporters/` | matplotlib + reportlab + python-docx + pypdf; NO Qt |
| `desktop/` | PySide6 only; imports ONLY `api` (and `desktop.*`) — never `core/` or `matplotlib.pyplot` directly |

---

## 3. Calibration Values — Never Break These

| Analysis | Value | Tolerance | Source |
|---|---|---|---|
| Slope infinite-slope FoS (Craig Ex. 9.1) | 1.4004 | ±0.5% | `tan 35° / tan 26.57°` |
| ACADS simple slope Bishop FoS | 0.95–1.02 | band | GeoStudio 0.963 / RS2 0.987 |
| Greco layered slope Bishop FoS | 1.412 | ±1% | GeoStudio Manual §2.13 |
| Arai-Tagyo phreatic Bishop FoS | 1.190 | ±1% | GeoStudio Manual §2.12 |
| Cutting-in-clay surcharge Bishop FoS | 1.173 | ±1% | GeoStudio Manual §2.45 |
| Sheet pile d (DA1-C2) | 2.1363 m | <0.002% | Craig Ex. 12.1 |
| Sheet pile T (DA1-C2) | 54.780 kN/m | <0.002% | Craig Ex. 12.1 |
| Sheet pile M (DA1-C2) | 154.221 kN·m/m | <0.002% | Craig Ex. 12.1 |
| Foundation q_ult_k | 1010–1050 kPa | ±5% | EC7 Annex D, φ=30°, γ=18, B=2m, Df=1m |

---

## 4. Verification Commands

```bash
cd GeoDesignApp
set QT_QPA_PLATFORM=offscreen
.\.venv\Scripts\python.exe -m pytest --ignore=tests/test_pyslope_parity.py -q
.\.venv\Scripts\python.exe -m pytest tests/test_pyslope_parity.py -q
```
