"""Freeze the calculation trail at run time. Exporters only render these strings."""
from core.design_basis import SOFTWARE, DesignBasis


def _bishop(label, row, key):
    return (f"{label}: sum R / sum D = {row['sum_resist']:.6g} / "
            f"{row['sum_driving']:.6g} = {row[key]:.4f} (forces in kN/m).")


def _slope(r):
    yield ("11.5 overall stability; Bishop simplified (1955), circular slips. "
           "F = sum[(c b + (V - u b) tan(phi)) / m] / sum D; "
           "m = cos(a) + sin(a) tan(phi)/F. Signed base angle a; b is horizontal width.")
    yield ("Static V = soil weight W + vertical surcharge Q; D = V sin(a). "
           "Layer weights are integrated; strength is taken at the base. "
           f"{r['num_slices']} requested slices; " +
           ("phreatic pressure." if r["phreatic_surface_points"] else f"ru = {r['ru']:g}."))
    yield _bishop("Static", r["methods"]["static_bishop"], "fos")
    yield ("DA1 circular check: C1 uses characteristic loads and strength; C2 uses M2 and "
           f"{r['surcharge_factor_c2']:g} x surcharge. Both require F >= 1, separately from app targets.")
    for c in (r["comb1"], r["comb2"]):
        yield _bishop(c["label"], c, "fos_d")
    yield (f"Additional comparisons only: DA2 = Fchar / {r['da2']['gamma_R']:g} "
           f"= {r['da2']['fos_d']:.4f}; DA3 approximation = C2 = {r['da3']['fos_d']:.4f}. "
           "No National Annex selection for DA2 or DA3.")
    ordinary, spencer = r["methods"]["ordinary"], r["methods"]["spencer"]
    if ordinary["enabled"]:
        yield ("Ordinary, same static circle: l=b/cos(a); F=sum[c l + (V cos(a) - u l) tan(phi)]"
               f" / sum[V sin(a)] = {ordinary['fos']:.4f}.")
    if spencer["enabled"]:
        yield ("Spencer, same static circle: parallel interslice forces, solve sum Fx = sum M = 0; "
               f"F={spencer['fos']:.4f}, inclination={spencer['theta_deg']:.3f} deg.")
    seismic = r["methods"]["seismic_bishop_tbdy2018"]
    if seismic["enabled"]:
        yield ("Pseudo-static Bishop: V = (1 - kv) W + Q; D = V sin(a) + kh W (yc - yw)/R. "
               "yc is circle centre elevation, yw soil centroid elevation. Coefficients supplied, not derived.")
        yield _bishop("Seismic", seismic, "fos")


def _foundation(r):
    a = r["actions"]
    unit = "kN" if r["foundation"]["L"] is not None else "kN/m"
    yield (f"6.5.2, Annex D: Gk={a['Gk']:g}, Qk={a['Qk']:g}, Hk={a['Hk']:g} {unit}. "
           "Vd = gG Gk + gQ Qk; also test Gk alone for inclined loading. Hd = gQ Hk.")
    yield ("Rd = Aeff (c_d Nc fc + q Nq fq + 0.5 gamma Beff Ng fg); f includes shape, "
           "load and inclination corrections. 6.5.3 sliding: R = Gk tan(2 phi_d / 3) "
           "or min(Aeff cu_d, 0.4 Gk) for undrained strength.")
    for c in (r["comb1"], r["comb2"]):
        yield (f"{c['label']}: phi_d={c['phi_d']:.3f} deg, c_d={c['c_d']:.3f} kPa; "
               f"Nc/Nq/Ng={c['Nc']:.4g}/{c['Nq']:.4g}/{c['Ng']:.4g}. "
               f"Vd/Rd={c['Vd']}/{c['Rd']} = {c['utilisation']}; "
               f"Hd/R={c['Hd']}/{c['R_slide']} = {c['sliding_utilisation']}. Limit 1.")
    e = r["elastic"]
    yield (f"6.6 serviceability: {r['immediate_method']}, elastic centre settlement "
           f"si = 2 q B (1 - nu^2) Is f / Es. q=(Gk+Qk)/Aeff={e['q_net']:.5g} kPa; "
           f"B/L={e['B']:.5g}/{e['L']:.5g} m; nu={e['nu']:g}, Is={e['I_s']:.5g}, "
           f"f={e['rigid_factor']:g}, Es={e['Es']:g} kPa. si={r['s_immediate_mm']} mm.")
    if r["s_consolidation_mm"] is not None:
        yield ("Primary consolidation: sc = sum[H C log10(sigma2'/sigma1')/(1+e0)], "
               "split at preconsolidation stress, C = Cs or Cc. t = Tv Hdr^2/cv. "
               f"si + sc = {r['s_immediate_mm']} + {r['s_consolidation_mm']} mm, "
               f"limit {r['s_lim_mm']} mm. Boussinesq stress at each layer midpoint; double drainage.")
        for i, layer in enumerate(r["consolidation_inputs"], 1):
            cv = layer["cv"]
            drainage = f"cv={cv:g} m2/year." if cv is not None else "cv not supplied."
            yield (f"Layer {i}: H={layer['H']:g} m; Cc/Cs/e0={layer['Cc']:g}/{layer['Cs']:g}/{layer['e0']:g}; "
                   f"initial/final/preconsolidation stress = {layer['sigma_v0']:g}/{layer['sigma_vf']:.6g}/"
                   f"{layer['sigma_pc']:g} kPa; sc={layer['s_c_mm']:.3f} mm. {drainage}")
        if r["t_target_years"] is not None:
            yield (f"Hdr=H/2; target U={r['t_target_U']:g}; time={r['t_target_years']} years. "
                   "Tv=pi U^2/4 up to 60%, otherwise 1.781 - 0.933 log10(100(1-U)).")
    else:
        yield f"No consolidation included. Immediate settlement limit {r['s_lim_mm']} mm."


def _wall(r):
    yield (f"9.5 and 9.7: drained, vertical pressure plane; {r['active_model']} active pressure. "
           "Hd = cos(delta) (gG Pa + gQ Ka q h) at the heel plane. "
           f"delta={r['delta_wall']:g} deg; q={r['surcharge_kpa']:g} kPa.")
    yield ("6.5.3 sliding: R = N tan(delta_base) or min(Beff cu_d, 0.4 N). "
           "Overturning: MR/MO >= 1 and e <= B/3 (app limit). 6.5.2 and Annex D: "
           "bearing = (N/Beff)/q_ult <= 1; envelope dead weight and heel surcharge separately.")
    for key in ("comb1", "comb2"):
        c = r[key]
        s, o, b = c["sliding"], c["overturn"], c["bearing"]
        yield (f"{c['label']}: sliding R/Hd = {s['R_slide']}/{s['H_drive']} = {s['fos_d']}; "
               f"MR/MO = {o['MR']}/{o['MO']} = {o['fos_d']}; e={o['e']} m. "
               f"Bearing = {b['q_applied']}/{b['q_ult']} = {b['utilisation']}.")
    eq = r["equ_overturn"]
    yield ("2.4.7.2 EQU, characteristic strength, no cohesion credit: MR = gGfav MRperm; "
           f"MO = gGunfav MOperm + gQ MOvar; MR/MO = {eq['MR_equ']}/{eq['MO_equ']} "
           f"= {eq['fos_d']}; e={eq['e']} m, limit {eq['e_limit']} m. "
           f"EQU: {'PASS' if eq['passes'] else 'FAIL'}.")
    yield ("Stem actions per metre, no section check: k=Ka cos(delta), a=gG k gamma, "
           "p=gQ k q. V=a H^2/2+p H; M=a H^3/6+p H^2/2. No cohesion credit.")


def _pile(r):
    a = r["actions"]
    yield ("7.6.2.3(8), ground parameters, single pile compression. "
           "Rb,k = Ab qb; Rs,k = sum(As qs). Clay: qb=9 cu, qs=alpha cu. "
           "Sand: qb=Nq min(sigma'toe, 50 kPa tan(phi)), halved for bored/CFA; "
           "qs=Ks sigma'v tan(delta).")
    yield (f"Fcd = gG Gk + gQ Qk; Gk={a['Gk']:g}, Qk={a['Qk']:g} kN. "
           "No automatic addition of pile weight. Rcd = (Rb,k/gb + Rs,k/gs)/model. "
           "M1 in both combinations, Tables A.6-A.8. Utilisation Fcd/Rcd <= 1.")
    for key, group in (("comb1", "R1"), ("comb2", "R4")):
        c = r[key]
        yield (f"{c['label']} {group}: gb={c['gamma_b']:g}, gs={c['gamma_s']:g}, "
               f"model={c['model_factor']:g}; Rcd={c['R_b_d']}+{c['R_s_d']} kN; "
               f"{c['F_c_d']}/{c['R_c_d']} = {c['utilisation']}.")
    if r["model_factor"] is None:
        yield "Model factor not supplied. The provisional divisor of 1 is not a verified national value."


def _sheet_pile(r):
    wall, soil = r["wall"], r["soil"]
    yield ("9.3.2.2, 9.5 and 9.7: free-earth equilibrium about one prop, uniform sand. "
           f"phi={soil['phi_k']:g} deg, gamma={soil['gamma']:g} kN/m3, q={r['surcharge_kpa']:g} kPa. "
           f"Overdig={wall['overdig']} m. " +
           ("Dry." if wall["z_w"] is None else
            f"Water depth={wall['z_w']} m, front water at dredge, hydrostatic."))
    yield ("Ka=tan^2(45 deg - phi_d/2); Kp=1/Ka. pnet = gG (Ka sigma'a - Kp sigma'p "
           "+ ua - up) + gQ Ka q. Solve integral pnet (z-zprop) dz = 0; T = integral pnet dz. "
           "M from net loads and prop. Embedment measured from nominal excavation.")
    for c in (r["comb1"], r["comb2"]):
        yield (f"{c['label']}: Ka/Kp={c['Ka_d']}/{c['Kp_d']}, d={c['d_min']} m, "
               f"T={c['T_k']} kN/m, peak M={c['M_max']} kNm/m.")
    yield (f"Separate maxima: d from {r['governing_combination']}, T from {r['prop_combination']}, "
           f"M from {r['moment_combination']}. No structural section verification.")


_CHECKS = {"slope": _slope, "foundation": _foundation, "wall": _wall,
           "pile": _pile, "sheet_pile": _sheet_pile}


def build_record(basis: DesignBasis, result: dict) -> dict:
    kind = result["analysis_type"]
    f = basis.factors
    record = basis.snapshot()
    label = {"EN": "EN defaults", "TR": "T\u00fcrkiye (TR) project factors",
             "PROJECT": "Engineer-supplied project factors"}[basis.jurisdiction]
    lines = [f"{SOFTWARE} | {record['standard']} | API {result['version']}",
             f"National Annex selection: {label}. {basis.name}; {basis.edition}. Source: {basis.source}.",
             "Scope: engineer-supplied DA1 factors only. National compliance NOT ASSESSED." if basis.custom else
             "Scope: EN recommended set, not a country-specific National Annex.",
             "Shown numbers are rounded. Verdict uses unrounded values. "
             f"Numerical status: {result['status']}."]
    if basis.jurisdiction == "TR":
        lines.append("No official Turkish National Annex values certified. TBDY 2018 is a separate slope screen.")
    if kind != "slope":
        lines.append(f"Actions (unfavourable G/Q): C1 A1 = {f.a1_g}/{f.a1_q}; "
                     f"C2 A2 = 1/{f.a2_q}. Favourable permanent action factor 1 for GEO.")
    if kind != "pile":
        lines.append(f"M1 = 1; M2 tan(phi), c, cu = {f.m2_phi}, {f.m2_c}, {f.m2_cu}. "
                     "Divide characteristic strengths by their factors; phi=0 denotes cu. R1 = 1."
                     if kind != "sheet_pile" else f"M1 = 1; M2 divides tan(phi) by {f.m2_phi}. R1 = 1.")
    if kind == "wall":
        lines.append(f"EQU G unfavourable/favourable = {f.equ_g_unfav}/{f.equ_g_fav}; Q = {f.equ_q}.")
    lines.extend(_CHECKS[kind](result))
    return {**record, "software": SOFTWARE, "engineer_supplied": basis.custom,
            "national_compliance": "NOT ASSESSED", "lines": lines}
