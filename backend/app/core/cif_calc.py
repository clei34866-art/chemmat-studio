from __future__ import annotations

import math
import re
from typing import Any
import numpy as np


_ATOMIC_Z: dict[str, int] = {
    "H": 1, "He": 2, "Li": 3, "Be": 4, "B": 5, "C": 6, "N": 7, "O": 8, "F": 9, "Ne": 10,
    "Na": 11, "Mg": 12, "Al": 13, "Si": 14, "P": 15, "S": 16, "Cl": 17, "Ar": 18, "K": 19, "Ca": 20,
    "Sc": 21, "Ti": 22, "V": 23, "Cr": 24, "Mn": 25, "Fe": 26, "Co": 27, "Ni": 28, "Cu": 29, "Zn": 30,
    "Ga": 31, "Ge": 32, "As": 33, "Se": 34, "Br": 35, "Rb": 37, "Sr": 38, "Y": 39, "Zr": 40, "Nb": 41,
    "Mo": 42, "Ru": 44, "Rh": 45, "Pd": 46, "Ag": 47, "Cd": 48, "In": 49, "Sn": 50, "Sb": 51, "Te": 52,
    "I": 53, "Cs": 55, "Ba": 56, "La": 57, "Ce": 58, "Pr": 59, "Nd": 60, "Sm": 62, "Eu": 63, "Gd": 64,
    "Tb": 65, "Dy": 66, "Er": 68, "Yb": 70, "Hf": 72, "Ta": 73, "W": 74, "Re": 75, "Os": 76, "Ir": 77,
    "Pt": 78, "Au": 79, "Hg": 80, "Tl": 81, "Pb": 82, "Bi": 83,
}


def _strip_uncertainty(token: str) -> float:
    """Parse CIF numeric value such as '5.4310(2)' -> 5.431."""
    clean = re.sub(r"\([^)]*\)", "", token.strip())
    return float(clean)


def _extract_scalar(text: str, tag: str) -> str | None:
    m = re.search(rf"(?m)^{re.escape(tag)}\s+([^\r\n#]+)", text)
    if not m:
        return None
    val = m.group(1).strip()
    if (val.startswith("'") and val.endswith("'")) or (val.startswith('"') and val.endswith('"')):
        val = val[1:-1].strip()
    return val


def _parse_cif_loops(text: str) -> list[tuple[list[str], list[list[str]]]]:
    """Parse CIF loop_ blocks into (headers, rows)."""
    lines = text.splitlines()
    loops: list[tuple[list[str], list[list[str]]]] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        if line.lower() == "loop_":
            i += 1
            headers: list[str] = []
            while i < n and lines[i].strip().startswith("_"):
                headers.append(lines[i].strip().split()[0])
                i += 1
            rows: list[list[str]] = []
            while i < n:
                raw = lines[i].strip()
                if not raw or raw.startswith("#"):
                    i += 1
                    continue
                if raw.startswith("_") or raw.lower().startswith("loop_") or raw.lower().startswith("data_"):
                    break
                # Tokenize respecting quoted strings (e.g. symmetry operations 'x, y, z')
                tokens = re.findall(r"'[^']*'|\"[^\"]*\"|\S+", raw)
                tokens = [t[1:-1] if (len(t) >= 2 and t[0] == t[-1] and t[0] in ("'", '"')) else t for t in tokens]
                if len(tokens) >= len(headers) and headers:
                    rows.append(tokens[: len(headers)])
                i += 1
            if headers and rows:
                loops.append((headers, rows))
        else:
            i += 1
    return loops


def _eval_symop_expr(expr: str, x: float, y: float, z: float) -> float:
    e = expr.lower().replace(" ", "")
    # Parse linear affine combination of x, y, z and rational fractions like 1/2, 1/4, 3/4
    val = 0.0
    for term in re.findall(r"[+-]?[^+-]+", e):
        if "x" in term or "y" in term or "z" in term:
            var = "x" if "x" in term else ("y" if "y" in term else "z")
            coord = x if var == "x" else (y if var == "y" else z)
            coef_str = term.replace(var, "").replace("*", "")
            if coef_str in ("", "+"):
                coef = 1.0
            elif coef_str == "-":
                coef = -1.0
            elif "/" in coef_str:
                num, den = coef_str.split("/", 1)
                coef = float(num) / float(den)
            else:
                coef = float(coef_str)
            val += coef * coord
        else:
            if "/" in term:
                num, den = term.split("/", 1)
                val += float(num) / float(den)
            else:
                val += float(term)
    return val % 1.0


def _lattice_centering_translations(hm_symbol: str) -> list[tuple[float, float, float]]:
    sym = (hm_symbol or "P").strip().upper()
    c = sym[0] if sym else "P"
    if c == "F":
        return [(0.0, 0.0, 0.0), (0.0, 0.5, 0.5), (0.5, 0.0, 0.5), (0.5, 0.5, 0.0)]
    if c == "I":
        return [(0.0, 0.0, 0.0), (0.5, 0.5, 0.5)]
    if c == "A":
        return [(0.0, 0.0, 0.0), (0.0, 0.5, 0.5)]
    if c == "B":
        return [(0.0, 0.0, 0.0), (0.5, 0.0, 0.5)]
    if c == "C":
        return [(0.0, 0.0, 0.0), (0.5, 0.5, 0.0)]
    if c == "R":
        return [(0.0, 0.0, 0.0), (2.0 / 3.0, 1.0 / 3.0, 1.0 / 3.0), (1.0 / 3.0, 2.0 / 3.0, 2.0 / 3.0)]
    return [(0.0, 0.0, 0.0)]


def _parse_symop_list(loops: list[tuple[list[str], list[list[str]]]]) -> list[tuple[str, str, str]]:
    ops: list[tuple[str, str, str]] = []
    for headers, rows in loops:
        h_low = [h.lower() for h in headers]
        idx = None
        for tag in ("_space_group_symop_operation_xyz", "_symmetry_equiv_pos_as_xyz"):
            if tag in h_low:
                idx = h_low.index(tag)
                break
        if idx is not None:
            for r in rows:
                parts = [p.strip() for p in r[idx].split(",")]
                if len(parts) == 3:
                    ops.append((parts[0], parts[1], parts[2]))
            if ops:
                return ops
    return [("x", "y", "z")]


def _expand_atoms(
    loops: list[tuple[list[str], list[list[str]]]],
    symops: list[tuple[str, str, str]],
    hm_symbol: str,
) -> list[tuple[int, float, float, float, float]]:
    """Return expanded unit-cell atoms as (Z, fx, fy, fz, occ)."""
    raw_sites: list[tuple[int, float, float, float, float]] = []
    for headers, rows in loops:
        h_low = [h.lower() for h in headers]
        if "_atom_site_fract_x" in h_low and "_atom_site_fract_y" in h_low and "_atom_site_fract_z" in h_low:
            ix = h_low.index("_atom_site_fract_x")
            iy = h_low.index("_atom_site_fract_y")
            iz = h_low.index("_atom_site_fract_z")
            isym = h_low.index("_atom_site_type_symbol") if "_atom_site_type_symbol" in h_low else (
                h_low.index("_atom_site_label") if "_atom_site_label" in h_low else None
            )
            iocc = h_low.index("_atom_site_occupancy") if "_atom_site_occupancy" in h_low else None
            for r in rows:
                try:
                    fx = _strip_uncertainty(r[ix]) % 1.0
                    fy = _strip_uncertainty(r[iy]) % 1.0
                    fz = _strip_uncertainty(r[iz]) % 1.0
                    occ = _strip_uncertainty(r[iocc]) if iocc is not None else 1.0
                    el_raw = r[isym] if isym is not None else "C"
                    m_el = re.match(r"([A-Za-z]{1,2})", el_raw.strip())
                    el = m_el.group(1).capitalize() if m_el else "C"
                    z_num = _ATOMIC_Z.get(el, _ATOMIC_Z.get(el[:1], 14))
                    raw_sites.append((z_num, fx, fy, fz, occ))
                except Exception:
                    continue
            if raw_sites:
                break

    if not raw_sites:
        return []

    # Apply symmetry operations; if CIF only provided identity op, also apply lattice centering translations
    translations = _lattice_centering_translations(hm_symbol) if len(symops) <= 1 else [(0.0, 0.0, 0.0)]
    expanded: list[tuple[int, float, float, float, float]] = []
    for z_num, fx, fy, fz, occ in raw_sites:
        for ox, oy, oz in symops:
            bx = _eval_symop_expr(ox, fx, fy, fz)
            by = _eval_symop_expr(oy, fx, fy, fz)
            bz = _eval_symop_expr(oz, fx, fy, fz)
            for tx, ty, tz in translations:
                nx = (bx + tx) % 1.0
                ny = (by + ty) % 1.0
                nz = (bz + tz) % 1.0
                # Deduplicate atoms within 1e-3 fractional tolerance (wrapping mod 1)
                dup = False
                for _, ex, ey, ez, _ in expanded:
                    dx = min(abs(nx - ex), 1.0 - abs(nx - ex))
                    dy = min(abs(ny - ey), 1.0 - abs(ny - ey))
                    dz = min(abs(nz - ez), 1.0 - abs(nz - ez))
                    if dx < 1e-3 and dy < 1e-3 and dz < 1e-3:
                        dup = True
                        break
                if not dup:
                    expanded.append((z_num, nx, ny, nz, occ))
    return expanded


def calculate_cif_theoretical_peaks(
    cif_text: str,
    *,
    filename: str = "user_structure.cif",
    wavelength_angstrom: float = 1.5406,
    two_theta_min: float = 10.0,
    two_theta_max: float = 80.0,
    max_peaks: int = 40,
) -> dict[str, Any]:
    """Compute theoretical Bragg 2θ, d-spacing, (hkl), and relative intensity strictly from a user-supplied CIF file."""
    a_s = _extract_scalar(cif_text, "_cell_length_a")
    b_s = _extract_scalar(cif_text, "_cell_length_b")
    c_s = _extract_scalar(cif_text, "_cell_length_c")
    if not (a_s and b_s and c_s):
        raise ValueError("CIF 文件缺少晶胞参数 (_cell_length_a/b/c)，无法计算理论峰位。")

    a = _strip_uncertainty(a_s)
    b = _strip_uncertainty(b_s)
    c = _strip_uncertainty(c_s)
    alpha = _strip_uncertainty(_extract_scalar(cif_text, "_cell_angle_alpha") or "90")
    beta = _strip_uncertainty(_extract_scalar(cif_text, "_cell_angle_beta") or "90")
    gamma = _strip_uncertainty(_extract_scalar(cif_text, "_cell_angle_gamma") or "90")

    hm = (
        _extract_scalar(cif_text, "_space_group_name_H-M_alt")
        or _extract_scalar(cif_text, "_symmetry_space_group_name_H-M")
        or "P 1"
    )
    formula = (
        _extract_scalar(cif_text, "_chemical_formula_sum")
        or _extract_scalar(cif_text, "_chemical_name_mineral")
        or filename
    )

    ca, cb, cg = math.cos(math.radians(alpha)), math.cos(math.radians(beta)), math.cos(math.radians(gamma))
    G = np.array(
        [
            [a * a, a * b * cg, a * c * cb],
            [a * b * cg, b * b, b * c * ca],
            [a * c * cb, b * c * ca, c * c],
        ],
        dtype=float,
    )
    vol_sq = float(np.linalg.det(G))
    if vol_sq <= 1e-9:
        raise ValueError("CIF 晶胞体积非法，请检查晶胞参数。")
    G_inv = np.linalg.inv(G)

    loops = _parse_cif_loops(cif_text)
    symops = _parse_symop_list(loops)
    atoms = _expand_atoms(loops, symops, hm)

    lam = float(wavelength_angstrom)
    sin_max = math.sin(math.radians(min(float(two_theta_max), 165.0) / 2.0))
    d_min = lam / (2.0 * max(sin_max, 1e-4))
    h_max = min(14, max(1, int(math.floor(a / d_min)) + 1))
    k_max = min(14, max(1, int(math.floor(b / d_min)) + 1))
    l_max = min(14, max(1, int(math.floor(c / d_min)) + 1))

    # Build grid of (h, k, l)
    hs = np.arange(-h_max, h_max + 1)
    ks = np.arange(-k_max, k_max + 1)
    ls = np.arange(-l_max, l_max + 1)
    H, K, L = np.meshgrid(hs, ks, ls, indexing="ij")
    hkl = np.stack([H.ravel(), K.ravel(), L.ravel()], axis=1)
    nonzero = np.any(hkl != 0, axis=1)
    hkl = hkl[nonzero]

    # Exact reciprocal metric: 1/d^2 = h^T G^{-1} h
    inv_d2 = np.einsum("ij,jk,ik->i", hkl, G_inv, hkl)
    valid = inv_d2 > 1e-12
    hkl = hkl[valid]
    d_vals = 1.0 / np.sqrt(inv_d2[valid])
    sin_theta = lam / (2.0 * d_vals)
    in_bragg = (sin_theta > 0.0) & (sin_theta < 0.999)
    hkl = hkl[in_bragg]
    d_vals = d_vals[in_bragg]
    tt_vals = 2.0 * np.degrees(np.arcsin(sin_theta[in_bragg]))

    in_range = (tt_vals >= float(two_theta_min)) & (tt_vals <= float(two_theta_max))
    hkl = hkl[in_range]
    d_vals = d_vals[in_range]
    tt_vals = tt_vals[in_range]

    if len(tt_vals) == 0:
        raise ValueError(f"在 {two_theta_min}°–{two_theta_max}° 范围内未计算出任何理论布拉格峰。")

    # Compute structure factor |F(hkl)|^2 * Lorentz-Polarization factor
    if atoms:
        coords = np.asarray([[at[1], at[2], at[3]] for at in atoms], dtype=float)  # (N_at, 3)
        weights = np.asarray([at[0] * at[4] for at in atoms], dtype=float)  # Z * occ
        # Form-factor decay with s = sin(theta)/lambda
        s_vals = np.sin(np.radians(tt_vals / 2.0)) / lam
        phase = 2.0 * np.pi * (hkl @ coords.T)  # (N_hkl, N_at)
        f_re = (np.cos(phase) * weights[None, :]).sum(axis=1)
        f_im = (np.sin(phase) * weights[None, :]).sum(axis=1)
        f2 = (f_re ** 2 + f_im ** 2) * np.exp(-2.5 * (s_vals ** 2))
    else:
        f2 = np.ones(len(tt_vals), dtype=float)

    th_rad = np.radians(tt_vals / 2.0)
    lp = (1.0 + np.cos(2.0 * th_rad) ** 2) / (np.sin(th_rad) ** 2 * np.cos(th_rad))
    intens = f2 * lp

    # Group reflections with identical 2θ (within 0.01°) to sum multiplicity
    order = np.argsort(tt_vals)
    tt_s = tt_vals[order]
    d_s = d_vals[order]
    i_s = intens[order]
    hkl_s = hkl[order]

    grouped: list[dict[str, Any]] = []
    idx = 0
    n_ref = len(tt_s)
    while idx < n_ref:
        j = idx + 1
        while j < n_ref and abs(float(tt_s[j] - tt_s[idx])) < 0.015:
            j += 1
        sum_int = float(np.sum(i_s[idx:j]))
        if sum_int > 1e-6:
            # Pick canonical positive-preferring (hkl) representative
            cands = hkl_s[idx:j]
            rep = max(
                cands,
                key=lambda v: (int(v[0] >= 0) + int(v[1] >= 0) + int(v[2] >= 0), int(v[0]), int(v[1]), int(v[2])),
            )
            grouped.append({
                "two_theta_deg": round(float(np.mean(tt_s[idx:j])), 3),
                "d_angstrom": round(float(np.mean(d_s[idx:j])), 4),
                "hkl": f"({int(rep[0])} {int(rep[1])} {int(rep[2])})",
                "multiplicity": int(j - idx),
                "raw_intensity": sum_int,
            })
        idx = j

    if not grouped:
        raise ValueError("所有理论反射均发生系统消光，未产生可见峰（请检查 CIF 对称操作与原子坐标）。")

    max_i = max(g["raw_intensity"] for g in grouped)
    for g in grouped:
        g["rel_intensity_pct"] = round(100.0 * g["raw_intensity"] / max_i, 1)
        del g["raw_intensity"]

    # Filter negligible (<0.5%) forbidden/rounding peaks & cap count
    visible = [g for g in grouped if g["rel_intensity_pct"] >= 0.5]
    visible.sort(key=lambda g: g["two_theta_deg"])
    visible = visible[: max(5, min(int(max_peaks), 120))]

    return {
        "filename": filename,
        "formula": formula,
        "space_group": hm,
        "cell": {
            "a": round(a, 4),
            "b": round(b, 4),
            "c": round(c, 4),
            "alpha": round(alpha, 2),
            "beta": round(beta, 2),
            "gamma": round(gamma, 2),
            "volume_angstrom3": round(math.sqrt(vol_sq), 2),
        },
        "wavelength_angstrom": lam,
        "n_atoms_expanded": len(atoms),
        "n_peaks": len(visible),
        "peaks": visible,
    }
