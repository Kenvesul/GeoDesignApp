"""Freeze the calculation trail at run time. Exporters only render these strings."""
from core.design_basis import SOFTWARE, DesignBasis
from core.foundation_check import CLAY_SLICES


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
        yield _bishop(c["label"], c, "fos_circular")
    crack = r["crack"]
    if crack:
        yield (f"Tension crack {crack['depth']:g} m deep with {crack['water']:g} m of water: a surface ends at the crack "
               "bottom on the uphill side. Water thrust 0.5 x 9.81 x "
               f"{crack['water']:g}^2 = {9.81*crack['water']**2/2:.4g} kN/m acts {crack['water']/3:.4g} m above the "
               "crack bottom, is added to sum D by its moment about the circle centre, and is not factored in C1 or C2. "
               "Every surface is also solved without the crack; the lower factor is kept.")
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
        if seismic["vertical_direction"] != "none":
            yield ("Both vertical directions are searched, kv positive upward and negative downward. F: "
                   + ", ".join(f"{name} {value:.4f}" for name, value in seismic["fos_by_direction"].items())
                   + f". Governing: {seismic['vertical_direction']}.")
            beside = r["methods"]["seismic_noncircular_tbdy2018"]
            if beside.get("enabled"):
                yield ("Non-circular, both vertical directions. F: "
                       + ", ".join(f"{name} " + ("no valid surface" if value is None else f"{value:.4f}")
                                   for name, value in beside["fos_by_direction"].items())
                       + f". Governing: {beside['vertical_direction']}.")
        yield _bishop("Seismic", seismic, "fos")
    if r["noncircular_requested"]:
        yield ("Non-circular check: Spencer (1967), sum Fx = sum Fy = sum M = 0 with parallel interslice forces, on convex "
               "surfaces of straight pieces. Back at most 75 deg, toe at most 45 deg. Tension between slices at most "
               "2 c^2/(gamma F^2), which cohesion can carry. A numerical "
               "search cannot prove that no lower surface exists.")
        rows = [(c["label"], c["noncircular"]) for c in (r["comb1"], r["comb2"])]
        rows.append(("Seismic", r["methods"]["seismic_noncircular_tbdy2018"] if seismic["enabled"] else None))
        for label, found in rows:
            if found and found.get("enabled", True):
                yield (f"{label} non-circular: F={found['fos']:.4f}, inclination={found['theta_deg']:.3f} deg, "
                       f"{found['n_tested']} surfaces tested, " + ("ends in the crack. " if found["crack_used"] else "no crack. ")
                       + "Corners (m): " + ", ".join(f"({x:.2f}, {y:.2f})" for x, y in found["surface"]) + ".")


def _foundation(r):
    a = r["actions"]
    unit = "kN" if r["foundation"]["L"] is not None else "kN/m"
    yield (f"6.5.2, Annex D: Gk={a['Gk']:g}, Qk={a['Qk']:g}, Hk={a['Hk']:g} {unit}. "
           "Vd = gG Gk + gQ Qk; also test Gk alone for inclined loading. Hd = gQ Hk along B.")
    if a["Hk"]:
        yield ("Height of Hk above the base not given: its moment is NOT included." if a["Hk_height"] is None else
               f"Hk acts {a['Hk_height']:g} m above the base: design e_B = |{r['foundation']['e_B']:g}| + "
               f"Hd x {a['Hk_height']:g} / Vd in each case.")
    yield ("Rd = Aeff (c_d Nc fc + q Nq fq + 0.5 gamma B' Ng fg), B' = the shorter effective side; f includes shape, "
           "load and inclination corrections. 6.5.3 sliding: R = Gk tan(2 phi_d / 3) "
           "or min(Aeff cu_d, 0.4 Gk) for undrained strength.")
    for c in (r["comb1"], r["comb2"]):
        yield (f"{c['label']}: phi_d={c['phi_d']:.3f} deg, c_d={c['c_d']:.3f} kPa; "
               f"Nc/Nq/Ng={c['Nc']:.4g}/{c['Nq']:.4g}/{c['Ng']:.4g}. "
               f"e_B={c['e_B']:g} m, effective sides {c['B_eff']:g}" + (f" x {c['L_eff']:g}" if c["L_eff"] else "")
               + f" m; Vd/Rd={c['Vd']}/{c['Rd']} = {c['utilisation']}; "
               f"Hd/R={c['Hd']}/{c['R_slide']} = {c['sliding_utilisation']}. Limit 1.").replace("= inf", "= ∞")
    e = r["elastic"]
    if e is None:
        yield "6.6 serviceability: no settlement calculated, because the footing tips over under Gk + Qk + Hk."
        return
    yield (f"6.6 serviceability: {r['immediate_method']}, elastic centre settlement "
           f"si = 2 q B (1 - nu^2) Is f / Es. q=(Gk+Qk)/Aeff={e['q_net']:.5g} kPa; "
           f"B/L={e['B']:.5g}/{e['L']:.5g} m; nu={e['nu']:g}, Is={e['I_s']:.5g}, "
           f"f={e['rigid_factor']:g}, Es={e['Es']:g} kPa. si={r['s_immediate_mm']} mm.")
    if r["s_consolidation_mm"] is not None:
        yield ("Primary consolidation: sc = sum[H C log10(sigma2'/sigma1')/(1+e0)], "
               "split at preconsolidation stress, C = Cs or Cc. t = Tv Hdr^2/cv. "
               f"si + sc = {r['s_immediate_mm']} + {r['s_consolidation_mm']} mm, "
               f"limit {r['s_lim_mm']} mm.")
        yield (f"Boussinesq stress under the centre, summed over {CLAY_SLICES} slices per layer. Stress before loading: "
               "straight line from gamma Df at the underside of the footing through the values at mid-depth. "
               "The preconsolidation pressure keeps either its distance or its ratio to that stress; the larger "
               "settlement counts. Drained at top and bottom; if on one side only, 4 times the time.")
        for i, layer in enumerate(r["consolidation_inputs"], 1):
            cv = layer["cv"]
            drainage = f"cv={cv:g} m2/year." if cv is not None else "cv not supplied."
            yield (f"Layer {i}: H={layer['H']:g} m; Cc/Cs/e0={layer['Cc']:g}/{layer['Cs']:g}/{layer['e0']:g}; "
                   f"initial/final/preconsolidation stress at mid-depth = {layer['sigma_v0']:g}/{layer['sigma_vf']:.6g}/"
                   f"{layer['sigma_pc']:g} kPa; sc={layer['s_c_mm']:.3f} mm. {drainage}")
        if r["t_target_years"] is not None:
            yield (f"Hdr=H/2; target U={r['t_target_U']:g}; time={r['t_target_years']} years. "
                   "Tv=pi U^2/4 up to 60%, otherwise 1.781 - 0.933 log10(100(1-U)).")
    else:
        yield f"No consolidation included. Immediate settlement limit {r['s_lim_mm']} mm."


def _wall(r):
    layers = r.get("backfill_layers") or []
    yield (f"9.5 and 9.7: drained, vertical pressure plane; {r['active_model']} active pressure. "
           "Hd = cos(delta) (gG Pa + gQ Ka q h) at the heel plane. "
           f"delta on the plane={r['plane_friction']:g} deg (wall friction entered: {r['delta_wall']:g} deg); "
           f"q={r['surcharge_kpa']:g} kPa.")
    w = r["wall"]
    if r["plane_friction"] < 0:
        yield ("Ground falling away: Ka = cos b (cos b - s)/(cos b + s), s = sqrt(cos^2 b - cos^2 phi_d), b = beta. "
               "The thrust is parallel to the ground and lifts the wall. On the stem: Coulomb without wall friction.")
    if w["t_stem_base"] != w["t_stem_top"]:
        yield ("Tapered stem: vertical front, sloping back. " + (
            f"The pressure acts on the back, which leans {r['back_lean']:g} deg; delta is measured from its normal."
            if r["back_lean"] else "The soil on the back counts as weight above the heel."))
    if r["wall"]["wall_type"] == "counterfort":
        yield ("Counterforts: triangles over the heel, thickness/spacing = "
               f"{r['wall']['counterfort_thickness']:g}/{r['wall']['counterfort_spacing']:g} m. Concrete added, "
               "displaced soil deducted.")
    if layers:
        yield ("Level layers: in each layer p = max(0, Ka sigma_v - 2 c_d sqrt(Ka)) with its own Ka and the weight "
               "of all soil above; Pa and its moment are exact sums over the layers, and Ka q h is the sum of "
               "Ka q times layer thickness.")
        for a in layers:
            yield (f"{a['name']}, {a['top']:g} to {a['bottom']:g} m: gamma={a['gamma']:g} kN/m3, "
                   f"phi_k={a['phi_k']:g} deg, c_k={a['c_k']:g} kPa; Ka C1/C2={a['ka_c1']}/{a['ka_c2']}.")
    yield ("6.5.3 sliding: R = N tan(delta_base) or min(Beff cu_d, 0.4 N). "
           "Overturning: MR/MO >= 1 and e <= B/3 (app limit). 6.5.2 and Annex D: "
           "bearing = (N/Beff)/q_ult <= 1; envelope dead weight and heel surcharge separately. "
           f"Soil cover beside the base: {r['wall']['cover_front']:g} m.")
    for key in ("comb1", "comb2"):
        c = r[key]
        s, o, b = c["sliding"], c["overturn"], c["bearing"]
        yield (f"{c['label']}: sliding R/Hd = {s['R_slide']}/{s['H_drive']} = {s['fos_d']}; "
               f"MR/MO = {o['MR']}/{o['MO']} = {o['fos_d']}; e={o['e']} m. "
               f"Bearing = {b['q_applied']}/{b['q_ult']} = {b['utilisation'] if b['q_ult'] else '∞'}.")
    eq = r["equ_overturn"]
    yield ("2.4.7.2 EQU, Ka from tan(phi_k)/gphi, no cohesion credit: MR = gGfav MRperm; "
           f"MO = gGunfav MOperm + gQ MOvar; MR/MO = {eq['MR_equ']}/{eq['MO_equ']} "
           f"= {eq['fos_d']}; e={eq['e']} m, limit {eq['e_limit']} m. "
           f"EQU: {'PASS' if eq['passes'] else 'FAIL'}.")
    yield ("Stem actions per metre, no section check: k=Ka cos(delta), a=gG k gamma, "
           "p=gQ k q. V=a H^2/2+p H; M=a H^3/6+p H^2/2. No cohesion credit." +
           (" Layers: the same integrals, layer by layer." if layers else ""))


def _pile(r):
    a = r["actions"]
    yield ("7.6.2.3(8), ground parameters, single pile compression. "
           "Rb,k = Ab qb; Rs,k = sum(As qs). Clay: qb=9 cu, qs=alpha cu. "
           "Sand: qb=Nq min(sigma'toe, 50 kPa tan(phi)), halved for bored/CFA; "
           "qs=Ks sigma'v tan(delta), at every depth at most 110 kPa tan(phi) (47.8 kPa below 28 deg).")
    yield ("alpha, if not entered: driven 1 to cu=25 kPa, falling to 0.5 at 70 kPa (Tomlinson 1970). Bored/CFA: the "
           "same, but at most 0.55 to 150 kPa, falling to 0.45 at 250 kPa (O'Neill and Reese 1999).")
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
    cantilever = wall["support"] == "free"
    yield (f"9.3.2.2, 9.5 and 9.7: {'cantilever, simplified fixed-earth' if cantilever else 'free-earth equilibrium about one prop'}, uniform sand. "
           f"phi={soil['phi_k']:g} deg, gamma={soil['gamma']:g} kN/m3, q={r['surcharge_kpa']:g} kPa. "
           f"Overdig={wall['overdig']} m. " +
           ("Dry." if wall["z_w"] is None else
            f"Water depth={wall['z_w']} m, front water at the design level."))
    if r["heave"]:
        head = wall["h_retained"] + wall["overdig"] - wall["z_w"]
        yield (f"Water: each case solved twice, still (hydrostatic both sides) and with seepage: head difference dh={head:g} m, "
               "half lost on each side of the toe, so ua = 9.81 (dw)(1 - dh/(2 (dh + d'))) and "
               "up = 9.81 (dw)(1 + dh/(2 d')), dw = depth below each water level, d' = wall depth below the design level. "
               f"Larger depth from: C1 {r['comb1']['water_case']}, C2 {r['comb2']['water_case']}. T and M are the larger of the two.")
        yield (f"10.3 heave, HYD, eq. 2.9b: gdst 9.81 dh/2 <= gstb (gamma - 9.81) d'. Needs d={r['heave']['d_min']:.4g} m; "
               f"utilisation {r['heave']['utilisation']:.3f} at the design depth. Excavation width "
               + ("not given." if r["excavation_width"] is None else f"{r['excavation_width']:g} m."))
    yield ("Ka=tan^2(45 deg - phi_d/2); Kp=1/Ka. pnet = gG (Ka sigma'a - Kp sigma'p "
           "+ ua - up) + gQ Ka q. " +
           ("Turning point O at d0 below the design level, where the moment of pnet above O is zero. "
            "R = -integral pnet dz, supplied below O by the reversed pressure without q. "
            "Added length = max(0.2 d0, length needed for R). Peak M at zero shear. "
            if cantilever else
            "Solve integral pnet (z-zprop) dz = 0; T = integral pnet dz. M from net loads and prop. ") +
           "Embedment measured from nominal excavation.")
    if cantilever:
        for c in (r["comb1"], r["comb2"]):
            yield (f"{c['label']}: Ka/Kp={c['Ka_d']}/{c['Kp_d']}, d0={c['d0']} m, added {c['d_extra']} m, "
                   f"R={c['R_toe']} kN/m, d={c['d_min']} m, peak M={c['M_max']} kNm/m.")
        yield (f"Separate maxima: d from {r['governing_combination']}, M from {r['moment_combination']}. "
               "No structural section or movement verification.")
        return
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
    if kind == "sheet_pile" and result["heave"]:
        lines.append(f"HYD G destabilising/stabilising = {f.hyd_g_dst}/{f.hyd_g_stb}.")
    if kind == "wall":
        lines.append(f"EQU G unfavourable/favourable = {f.equ_g_unfav}/{f.equ_g_fav}; Q = {f.equ_q}; "
                     f"tan(phi) = {f.equ_phi}.")
    lines.extend(_CHECKS[kind](result))
    return {**record, "software": SOFTWARE, "engineer_supplied": basis.custom,
            "national_compliance": "NOT ASSESSED", "lines": lines}
