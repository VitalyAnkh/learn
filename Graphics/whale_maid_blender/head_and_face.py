"""AAA anime sculpted bishoujo-moe head, 3D-printable relief eyes, cute open smile, 34-deg whale ear-fins & headdress."""

from __future__ import annotations
import math
import bpy
import bmesh
import numpy as np
from mathutils import Vector

from mesh_utils import (
    link_object,
    shade_smooth,
    add_subsurf,
    create_lofted_mesh,
    create_pleated_ruffle_strip,
    create_ribbon_bow,
)
from materials import apply_anime_outline


HEAD_CENTER = Vector((0.0, 0.008, 1.446))
EYE_Z = 1.403
EYE_X = 0.0415
NOSE_Z = 1.379
MOUTH_Z = 1.363
CHIN_Z = 1.338


def eval_head_point(theta: float, v_norm: float) -> Vector:
    """Evaluate C-infinity analytical bishoujo-moe anime head surface point.

    Key AAA anime & 3D garage-kit structure:
      - Upper cranium & occipital skull match exact hair crown/bang attachment envelope.
      - Soft upper apple cheeks right under the eyes (z ~ 1.388) that taper gracefully
        inward along a delicate feminine V-oval curve to a petite, softly-rounded anime
        chin at CHIN_Z = 1.338 (+3mm softer bottom chin rounding, zero cone cusp at x=0!).
      - Defined upper/lower eyelid rims framing deep recessed orbital sockets (+6.8mm)
        and a deep recessed oral cavity pocket (+3.8mm) behind Mouth_Smile so 3D clay
        prints have genuine recessed eyes & flush fang-free mouth corners!
    """
    v_clamped = max(0.0, min(1.0, v_norm))
    phi = (-0.492 + 0.982 * v_clamped) * math.pi
    cos_p = max(0.0, math.cos(phi))
    sin_p = math.sin(phi)

    dx = -math.sin(theta)
    dy = math.cos(theta)
    # C-infinity azimuth weights: s_front=1 at -Y (front), 0.5 at +-X (temples), 0 at +Y (back)
    s_front = 0.5 * (1.0 - dy)
    s_back = 0.5 * (1.0 + dy)

    rx = 0.0910
    ry = 0.085 * s_front + 0.100 * s_back

    if sin_p >= 0.0:
        x = rx * cos_p * dx
        y = ry * cos_p * dy
        z = HEAD_CENTER.z + 0.118 * sin_p
    else:
        t = -sin_p  # 0 at mid-head (z=1.446) -> 1 at neck-center bottom pole

        # Strictly convex bishoujo-moe heart-oval cheek & jaw taper with +3mm softer chin-tip rounding:
        az_jaw = 0.38 + 0.62 * (s_front ** 1.05)
        jaw_taper = 1.0 - (0.148 * (t ** 2.70) + 0.048 * (t ** 4.50)) * az_jaw
        x = rx * cos_p * jaw_taper * dx

        # Smooth forward anime facial plane & petite chin tip, tucking under the jaw into Body_Neck
        y_base = ry * cos_p * dy
        chin_fwd = -0.076 * (cos_p ** 0.86) * (t ** 2.15) * (s_front ** 2.15)
        nape_tuck = -0.036 * cos_p * (t ** 1.60) * (s_back ** 2.0)
        y = y_base + chin_fwd + nape_tuck

        # C2-continuous vertical contour across sin_p=0 reaching exact CHIN_Z = 1.338 at front chin apex
        # with broader, softer bishoujo-moe curvature in x (s_front ** 1.55 -> +3mm wider soft chin curve!)
        z_base = HEAD_CENTER.z - (0.118 * t - 0.023 * (t * t))
        chin_drop = -0.0715 * (cos_p ** 1.08) * (t ** 2.70) * (s_front ** 1.55)
        nape_lift = 0.015 * cos_p * (t ** 1.60) * (s_back ** 2.0)
        z = z_base + chin_drop + nape_lift

    # Gently flatten front eye/bridge plane for crisp 3/4 anime profile
    face_band = math.exp(-((z - 1.405) / 0.046) ** 2) * (s_front ** 3.0)
    y += 0.0038 * face_band

    # Subtle 3D supraorbital brow arch & soft upper apple cheeks right under the outer eyes!
    for sx in (-1.0, 1.0):
        brow_arch = math.exp(-(((x - sx * 0.039) / 0.025) ** 2 + ((z - 1.425) / 0.0075) ** 2)) * (s_front ** 2.8)
        y -= 0.0014 * brow_arch

        apple_w = math.exp(-(((x - sx * 0.045) / 0.026) ** 2 + ((z - 1.383) / 0.018) ** 2)) * (s_front ** 2.0)
        y -= 0.0044 * apple_w

    # Smooth almond-matched orbital sockets (+2.65mm) framed by defined upper/lower eyelid rims
    # (gentle slope < 9 deg prevents AnimeOutline creases on winking lids while keeping Eye_R/L recessed!)
    for sx in (-1.0, 1.0):
        s_io_h = ((x - sx * EYE_X) * sx) / 0.0242
        sc_h = max(-1.0, min(1.0, s_io_h))
        alm_u = math.sqrt(max(0.0, 1.0 - 0.88 * sc_h * sc_h))
        alm_l = math.sqrt(max(0.0, 1.0 - 0.90 * sc_h * sc_h))
        z_up_e = EYE_Z + 0.0188 * 0.79 * alm_u + 0.0018 * (1.0 - sc_h * sc_h) - 0.0022 * sc_h
        z_lo_e = EYE_Z - 0.0188 * 0.67 * alm_l + 0.0013 * (1.0 - sc_h * sc_h) - 0.0006 * sc_h
        z_mid_e = 0.5 * (z_up_e + z_lo_e)
        zh_e = max(0.0045, 0.5 * (z_up_e - z_lo_e))
        r_eye = math.hypot(s_io_h / 1.02, (z - z_mid_e) / (zh_e * 1.04))
        sock_in = (1.0 / (1.0 + (r_eye ** 4.2))) * (s_front ** 2.5)
        lid_rim = (
            math.exp(-(((r_eye - 1.12) / 0.18) ** 2))
            * (0.50 + 0.50 * min(1.0, abs(z - z_mid_e) / (zh_e * max(0.20, r_eye))))
            * (s_front ** 2.8)
        )
        y += 0.00265 * sock_in - 0.00045 * lid_rim

    # Master-sculpted cute upturned anime button nose at (x = 0, z = NOSE_Z = 1.379)
    nose_bridge = math.exp(-((x / 0.0054) ** 2 + ((z - 1.389) / 0.0105) ** 2)) * (s_front ** 4.0)
    nose_tip = math.exp(-((x / 0.0044) ** 2 + ((z - (NOSE_Z + 0.0005)) / 0.0052) ** 2)) * (s_front ** 4.0)
    nose_under = 0.34 + 0.66 * (0.5 + 0.5 * math.tanh((z - (NOSE_Z - 0.0011)) / 0.0018))
    nostril_wings = (
        math.exp(-(((abs(x) - 0.0036) / 0.0022) ** 2 + ((z - (NOSE_Z - 0.0012)) / 0.0024) ** 2))
        * (s_front ** 4.0)
    )
    y -= (0.0022 * nose_bridge + 0.0076 * nose_tip * nose_under + 0.0009 * nostril_wings)
    z += 0.0012 * nose_tip

    # Delicate philtrum, lip cushions, smooth recessed oral pocket (+2.4mm inside open D-smile!) & soft chin pad
    lip_up = math.exp(-((x / 0.0215) ** 2 + ((z - 1.3692) / 0.0042) ** 2)) * (s_front ** 4.0)
    philtrum = math.exp(-((x / 0.0028) ** 2 + ((z - 1.3732) / 0.0040) ** 2)) * (s_front ** 4.0)
    smile_corner = (
        math.exp(-(((abs(x) - 0.0210) / 0.0055) ** 2 + ((z - 1.3666) / 0.0048) ** 2))
        * (s_front ** 4.0)
    )
    mx_o = x / 0.0152
    mz_o = (z - 1.3596) / 0.0062
    oral_pocket = (1.0 / (1.0 + ((mx_o * mx_o + mz_o * mz_o) ** 2.8))) * (s_front ** 4.0)
    lip_lo = math.exp(-((x / 0.0178) ** 2 + ((z - 1.3466) / 0.0038) ** 2)) * (s_front ** 4.0)
    labio_groove = math.exp(-((x / 0.0165) ** 2 + ((z - 1.3420) / 0.0032) ** 2)) * (s_front ** 4.0)
    chin_pad = math.exp(-((x / 0.0168) ** 2 + ((z - 1.3388) / 0.0048) ** 2)) * (s_front ** 4.0)
    y -= (
        0.0018 * lip_up
        - 0.0007 * philtrum
        + 0.0007 * smile_corner
        - 0.0024 * oral_pocket
        + 0.0013 * lip_lo
        - 0.0009 * labio_groove
        + 0.0018 * chin_pad
    )

    return Vector((x, y + HEAD_CENTER.y, z))


def project_onto_head_front(head_obj: bpy.types.Object, x: float, z: float, offset: float = 0.0018) -> float:
    """Raycast from -Y onto the evaluated Head_Mesh surface so facial features never clip or float."""
    origin = Vector((x, -0.50, z))
    direction = Vector((0.0, 1.0, 0.0))
    try:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eval_obj = head_obj.evaluated_get(depsgraph)
        hit, loc, _norm, _idx = eval_obj.ray_cast(origin, direction)
        if hit:
            return loc.y - offset
    except Exception:
        pass

    hit, loc, _norm, _idx = head_obj.ray_cast(origin, direction)
    if hit:
        return loc.y - offset
    return -0.078 - offset


def _apply_anime_proxy_face_normals(head_obj: bpy.types.Object) -> None:
    """Blend front-face vertex normals 65% toward a smooth front-biased spheroid proxy normal.

    Eliminates cel-shading eye-socket / mouth-corner blotches across the cheeks & forehead
    while preserving a delicate crisp anime nose highlight/shadow contour at NOSE_Z!
    """
    mesh = head_obj.data
    proxy_center = Vector((0.0, 0.012, 1.405))

    custom_verts: list[Vector] = []
    for v in mesh.vertices:
        co = v.co
        g_norm = v.normal.copy()
        if g_norm.length < 1e-6:
            g_norm = Vector((0.0, -1.0, 0.0))
        else:
            g_norm.normalize()

        rel = co - HEAD_CENTER
        dy_approx = rel.y / max(0.035, math.hypot(rel.x, rel.y))
        frontness = max(0.0, -dy_approx)

        if frontness > 0.25 and 1.334 < co.z < 1.520:
            f_ramp = min(1.0, (frontness - 0.25) / 0.45)
            f_ramp = f_ramp * f_ramp * (3.0 - 2.0 * f_ramp)
            z_fade = min(1.0, max(0.0, (co.z - 1.336) / 0.014)) * min(1.0, max(0.0, (1.515 - co.z) / 0.045))

            p_vec = Vector((
                (co.x - proxy_center.x) / 0.092,
                (co.y - proxy_center.y) / 0.072 - 0.56,
                (co.z - proxy_center.z) / 0.135 + 0.06,
            ))
            if p_vec.length > 1e-6:
                p_vec.normalize()
            else:
                p_vec = Vector((0.0, -1.0, 0.0))

            # Preserve crisp geometric normal right on the upturned button nose tip!
            nose_detail = math.exp(-((co.x / 0.0068) ** 2 + ((co.z - NOSE_Z) / 0.0068) ** 2))
            blend = 0.65 * f_ramp * z_fade * (1.0 - 0.86 * nose_detail)
            n_final = g_norm * (1.0 - blend) + p_vec * blend
            if n_final.length > 1e-6:
                n_final.normalize()
            else:
                n_final = g_norm
            custom_verts.append(n_final)
        else:
            custom_verts.append(g_norm)

    mesh.normals_split_custom_set_from_vertices(custom_verts)


def build_head_mesh(mats: dict, collection: bpy.types.Collection) -> bpy.types.Object:
    """Create the 112x76 high-density sculpted bishoujo-moe head mesh with proxy cel normals & blush UVs."""
    n_u = 112
    n_v = 76
    rings: list[list[Vector]] = []
    for j in range(n_v):
        v_norm = 0.006 + 0.986 * (j / (n_v - 1))
        ring: list[Vector] = []
        for i in range(n_u):
            u = i / n_u
            theta = u * 2.0 * math.pi
            ring.append(eval_head_point(theta, v_norm))
        rings.append(ring)

    head = create_lofted_mesh(
        name="Head_Mesh",
        rings=rings,
        cyclic_u=True,
        cap_start=True,
        cap_end=True,
        material=mats["face_skin"],
        collection=collection,
    )

    # Align V UV cleanly with textures_gen.generate_face_skin_texture:
    # upper apple-cheek blush & hash ticks at v~0.323 (z~1.388), nose glow at v~0.292 (NOSE_Z=1.379),
    # lip warmth at v~0.250 (MOUTH_Z=1.362).
    uv_layer = head.data.uv_layers.active
    if uv_layer is not None:
        for poly in head.data.polygons:
            for li in poly.loop_indices:
                u0, v0 = uv_layer.data[li].uv
                v_mapped = max(0.0, min(1.0, v0)) ** 1.03
                uv_layer.data[li].uv = (u0, v_mapped)

    _apply_anime_proxy_face_normals(head)

    sub_mod = add_subsurf(head, levels=1, render_levels=2)
    if hasattr(sub_mod, "use_custom_normals"):
        sub_mod.use_custom_normals = True

    apply_anime_outline(head, mats["outline_skin"], thickness=0.0010)
    bpy.context.view_layer.update()
    return head


def _add_zeroed_shape_key(obj: bpy.types.Object, name: str) -> bpy.types.ShapeKey:
    """Add a shape key and immediately force .value = 0.0 (Blender 5.2 defaults new keys to 1.0!)."""
    sk = obj.shape_key_add(name=name, from_mix=False)
    sk.value = 0.0
    return sk


def _detect_iris_uv_bounds() -> tuple[float, float, float, float]:
    """Auto-detect exact iris (u_lo, u_hi, v_lo, v_hi) in `eye_iris` image for 0.0mm sclera gap."""
    img = bpy.data.images.get("eye_iris")
    if img is not None and img.size[0] >= 64 and img.size[1] >= 64:
        try:
            w, h = img.size[0], img.size[1]
            arr = np.empty(w * h * 4, dtype=np.float32)
            img.pixels.foreach_get(arr)
            arr = arr.reshape((h, w, 4))
            # Center row (v=0.5) & center column (u=0.5): iris has darker/vivid blue (R < 0.72) vs sclera
            mid_row_r = arr[h // 2, :, 0]
            mid_col_r = arr[:, w // 2, 0]
            u_idx = np.where(mid_row_r < 0.72)[0]
            v_idx = np.where(mid_col_r < 0.72)[0]
            if len(u_idx) > 16 and len(v_idx) > 16:
                u_lo = float(u_idx[0]) / (w - 1)
                u_hi = float(u_idx[-1]) / (w - 1)
                v_lo = float(v_idx[0]) / (h - 1)
                v_hi = float(v_idx[-1]) / (h - 1)
                return u_lo, u_hi, v_lo, v_hi
        except Exception:
            pass
    # Analytical fallback matching textures_gen.py (ix=nx/0.62, iy=ny/0.72)
    return 0.190, 0.810, 0.140, 0.860


def _append_watertight_extruded_grid(
    bm: bmesh.types.BMesh,
    uv_layer,
    front_grid: list[list[Vector]],
    back_grid: list[list[Vector]],
    mat_idx_fn=None,
    uv_fn=None,
    edge_crease_val: float = 0.0,
) -> tuple[list[bmesh.types.BMVert], list[bmesh.types.BMVert]]:
    """Append a closed 2-manifold hexahedral grid solid (front + back + 4 perimeter walls) into `bm`.

    Returns `(flat_front_verts, flat_back_verts)` in exact row-major `(j, i)` order so shape keys
    can update every front & back vertex deterministically!
    """
    nv = len(front_grid)
    nu = len(front_grid[0])
    f_verts: list[list[bmesh.types.BMVert]] = []
    b_verts: list[list[bmesh.types.BMVert]] = []
    flat_f: list[bmesh.types.BMVert] = []
    flat_b: list[bmesh.types.BMVert] = []

    for j in range(nv):
        rf = []
        for i in range(nu):
            vf = bm.verts.new(front_grid[j][i])
            rf.append(vf)
            flat_f.append(vf)
        f_verts.append(rf)

    for j in range(nv):
        rb = []
        for i in range(nu):
            vb = bm.verts.new(back_grid[j][i])
            rb.append(vb)
            flat_b.append(vb)
        b_verts.append(rb)

    created_faces: list[bmesh.types.BMFace] = []

    def _set_face_props(face: bmesh.types.BMFace, m_idx: int, loop_uvs: list[tuple[float, float]]) -> None:
        face.smooth = True
        face.material_index = m_idx
        for lp, uv_c in zip(face.loops, loop_uvs):
            lp[uv_layer].uv = uv_c
        created_faces.append(face)

    # 1. Front & Back quad grids
    for j in range(nv - 1):
        for i in range(nu - 1):
            m_idx = mat_idx_fn(i, j, nu, nv, True) if mat_idx_fn is not None else 0
            m_back = mat_idx_fn(i, j, nu, nv, False) if mat_idx_fn is not None else m_idx
            if uv_fn is not None:
                uv00 = uv_fn(i, j, nu, nv)
                uv10 = uv_fn(i + 1, j, nu, nv)
                uv11 = uv_fn(i + 1, j + 1, nu, nv)
                uv01 = uv_fn(i, j + 1, nu, nv)
            else:
                uv00 = uv10 = uv11 = uv01 = (0.5, 0.5)

            ff = bm.faces.new((f_verts[j][i], f_verts[j][i + 1], f_verts[j + 1][i + 1], f_verts[j + 1][i]))
            _set_face_props(ff, m_idx, [uv00, uv10, uv11, uv01])

            fb = bm.faces.new((b_verts[j][i], b_verts[j + 1][i], b_verts[j + 1][i + 1], b_verts[j][i + 1]))
            _set_face_props(fb, m_back, [uv00, uv01, uv11, uv10])

    # 2. Ordered counterclockwise perimeter loop around grid boundary -> 100% manifold side walls!
    perim_ij: list[tuple[int, int]] = []
    for i in range(nu - 1):
        perim_ij.append((i, 0))
    for j in range(nv - 1):
        perim_ij.append((nu - 1, j))
    for i in range(nu - 1, 0, -1):
        perim_ij.append((i, nv - 1))
    for j in range(nv - 1, 0, -1):
        perim_ij.append((0, j))

    n_p = len(perim_ij)
    crease_layer = None
    if edge_crease_val > 1e-4:
        crease_layer = bm.edges.layers.float.get("crease_edge")
        if crease_layer is None:
            crease_layer = bm.edges.layers.float.new("crease_edge")

    for k in range(n_p):
        i0, j0 = perim_ij[k]
        i1, j1 = perim_ij[(k + 1) % n_p]
        vf0, vb0 = f_verts[j0][i0], b_verts[j0][i0]
        vf1, vb1 = f_verts[j1][i1], b_verts[j1][i1]
        ci = min(nu - 2, max(0, min(i0, i1)))
        cj = min(nv - 2, max(0, min(j0, j1)))
        m_wall = mat_idx_fn(ci, cj, nu, nv, True) if mat_idx_fn is not None else 0
        uv_a = uv_fn(i0, j0, nu, nv) if uv_fn is not None else (0.5, 0.5)
        uv_b = uv_fn(i1, j1, nu, nv) if uv_fn is not None else (0.5, 0.5)
        fw = bm.faces.new((vf1, vb1, vb0, vf0))
        _set_face_props(fw, m_wall, [uv_b, uv_b, uv_a, uv_a])

        if crease_layer is not None:
            e_front = bm.edges.get((vf0, vf1))
            if e_front is not None:
                e_front[crease_layer] = edge_crease_val
            e_back = bm.edges.get((vb0, vb1))
            if e_back is not None:
                e_back[crease_layer] = edge_crease_val

    bmesh.ops.recalc_face_normals(bm, faces=created_faces)
    return flat_f, flat_b


def build_anime_eyes_and_brows(
    head_obj: bpy.types.Object,
    mats: dict,
    collection: bpy.types.Collection,
) -> list[bpy.types.Object]:
    """Build ~18% larger/taller sparkling 3D anime eyes, cornea lens, lid shadow, solid lashes & brows."""
    objs: list[bpy.types.Object] = []

    # Warm bishoujo almond-moe sparkling eye proportions!
    eye_w = 0.0242
    eye_h = 0.0188

    eye_cornea_mat = mats.get("eye_cornea", mats["eye_iris"])
    eye_shadow_mat = mats.get("eye_shadow", mats["eyebrow"])
    has_distinct_cornea_mat = ("eye_cornea" in mats)

    u_iris_lo, u_iris_hi, v_iris_lo, v_iris_hi = _detect_iris_uv_bounds()
    u_iris_span = max(0.20, u_iris_hi - u_iris_lo)
    v_iris_span = max(0.20, v_iris_hi - v_iris_lo)
    u_iris_mid = 0.5 * (u_iris_lo + u_iris_hi)

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        cx = side * EYE_X
        cz = EYE_Z

        def eye_lid_bounds(s_io: float, mode: str = "Basis") -> tuple[float, float]:
            """Return (z_lo, z_up) for normalized inner-to-outer coordinate s_io in [-1, 1]."""
            sc = max(-1.0, min(1.0, s_io))
            almond_up = math.sqrt(max(0.0, 1.0 - 0.88 * (sc * sc)))
            almond_lo = math.sqrt(max(0.0, 1.0 - 0.90 * (sc * sc)))

            # Warm bishoujo almond-moe upper arch + cute outer-corner tareme droop!
            arch_up = 0.0018 * (1.0 - sc * sc) - 0.0022 * sc + 0.0005 * math.sin(sc * math.pi)
            smile_lo_lift = 0.0013 * (1.0 - sc * sc) - 0.0006 * sc

            z_up_base = cz + eye_h * 0.79 * almond_up + arch_up
            z_lo_base = cz - eye_h * 0.67 * almond_lo + smile_lo_lift

            if mode == "Basis":
                return z_lo_base, z_up_base
            if mode == "Eye_Starry_Wide":
                z_up_w = cz + eye_h * 0.94 * almond_up + arch_up + 0.0018 * (1.0 - 0.45 * sc * sc)
                z_lo_w = cz - eye_h * 0.76 * almond_lo + smile_lo_lift - 0.0009 * (1.0 - 0.55 * sc * sc)
                return z_lo_w, z_up_w
            if mode == "Eye_Half_Shy":
                # Cute bashful half-lowered tareme lid + softly raised smiling lower lid
                z_up_h = cz + eye_h * 0.48 * almond_up + 0.0006 * (1.0 - sc * sc) - 0.0022 * sc
                z_lo_h = z_lo_base + 0.0015 * (1.0 - 0.5 * sc * sc)
                return z_lo_h, max(z_lo_h + 0.0025, z_up_h)
            if mode == "Blink":
                z_cl = cz - 0.0048 - 0.0022 * (1.0 - sc * sc) - 0.0011 * sc
                return z_cl - 0.00025, z_cl + 0.00025
            if mode == "Smile_Happy_Arch":
                z_hp = cz + 0.0014 + 0.0056 * (1.0 - sc * sc) - 0.0013 * sc
                return z_hp - 0.00025, z_hp + 0.00025
            if mode == "Wink_Playful":
                if side < 0.0:  # .R eye winks playfully shut in a cheerful tilted chevron-arch!
                    z_wk = cz + 0.0010 + 0.0050 * (1.0 - ((sc + 0.08) ** 2) * 0.88) - 0.0020 * sc
                    return z_wk - 0.00025, z_wk + 0.00025
                else:  # .L companion eye perks up extra lively & bright!
                    z_up_p = z_up_base + 0.0012 * (1.0 - 0.5 * sc * sc)
                    z_lo_p = z_lo_base + 0.0013 * (1.0 - 0.6 * sc * sc)
                    return z_lo_p, z_up_p
            return z_lo_base, z_up_base

        z_lo_c0, z_up_c0 = eye_lid_bounds(0.0, "Basis")
        eye_open_h0 = max(0.012, z_up_c0 - z_lo_c0)
        gaze_shift = -0.008 * side
        v_bot_map = v_iris_lo + 0.075 * v_iris_span
        v_top_map = v_iris_hi - 0.135 * v_iris_span

        def eval_eye_uv(ut_val: float, zz_val: float) -> tuple[float, float]:
            """Map iris to fill ~82% of eye width and tuck bottom rim snugly into lower lid (ZERO sclera gap!)."""
            # ut in [-0.82, +0.82] spans [u_iris_lo, u_iris_hi] -> 82% iris width!
            u_tex = u_iris_mid + (ut_val / 0.82) * (0.5 * u_iris_span) + gaze_shift
            # At zz = z_lo_c0 (lower lid), v_tex = v_bot_map (tucks bottom rim into lower lid!)
            # At zz = z_up_c0 (upper lid), v_tex = v_top_map (hoods top ~13.5% under upper lash!)
            t_z = (zz_val - z_lo_c0) / eye_open_h0
            v_tex = v_bot_map + t_z * (v_top_map - v_bot_map)
            return (max(0.002, min(0.998, u_tex)), max(0.002, min(0.998, v_tex)))

        # Exact concentric inversion of eye_iris.png 10 o'clock & 4 o'clock catchlights
        # (u_hl1=0.3151, v_hl1=0.6613, r=0.094; u_hl2=0.6763, v_hl2=0.3342, r=0.025)
        # so 3D relief discs & 3D catchlight gems align 100% with ZERO duplicate white dots!
        v_map_span = max(0.20, v_top_map - v_bot_map)
        ut_hl1 = 0.82 * (0.3151 - u_iris_mid - gaze_shift) / (0.5 * u_iris_span)
        vt_hl1 = max(0.55, min(0.86, (0.6613 - v_bot_map) / v_map_span))
        ru_hl1 = 0.82 * 0.096 / (0.5 * u_iris_span)
        rv_hl1 = 0.096 / v_map_span

        ut_hl2 = 0.82 * (0.6763 - u_iris_mid - gaze_shift) / (0.5 * u_iris_span)
        vt_hl2 = max(0.18, min(0.45, (0.3342 - v_bot_map) / v_map_span))
        ru_hl2 = 0.82 * 0.027 / (0.5 * u_iris_span)
        rv_hl2 = 0.027 / v_map_span

        def eval_lid_bridge_y(px: float, s_io: float, vt01: float, mode: str = "Basis") -> float:
            """Smooth outer eyelid skin plane bridging upper & lower orbital rims (zero outward bulge!)."""
            z_lo, z_up = eye_lid_bounds(s_io, mode)
            z_lo_rim, z_up_rim = eye_lid_bounds(s_io, "Basis")
            y_lo = project_onto_head_front(head_obj, px, min(z_lo, z_lo_rim) - 0.0022, offset=0.0)
            y_up = project_onto_head_front(head_obj, px, max(z_up, z_up_rim) + 0.0024, offset=0.0)
            return y_lo * (1.0 - vt01) + y_up * vt01

        def eval_eye_solid_pair(ut: float, vt01: float, mode: str) -> tuple[Vector, Vector]:
            """Evaluate front & back vertices of recessed socket `Eye_R/L` (concave iris, limbal, pupil & catchlights)."""
            s_io = ut * side
            is_closed = mode in ("Blink", "Smile_Happy_Arch") or (mode == "Wink_Playful" and side < 0.0)
            z_lo_m, z_up_m = eye_lid_bounds(s_io, mode)
            px = cx + ut * eye_w * (0.86 if is_closed else 1.0)
            pz = z_lo_m + (z_up_m - z_lo_m) * vt01

            if is_closed:
                y_sock = project_onto_head_front(head_obj, px, pz, offset=0.0)
                # Tuck closed eyeball cleanly behind porcelain-peach Head_Mesh eyelid skin (ZERO iris sliver!)
                py_f = y_sock + 0.0014
                py_b = y_sock + 0.0034
                return Vector((px, py_f, pz)), Vector((px, py_b, pz))

            y_br = eval_lid_bridge_y(px, s_io, vt01, mode)
            # Smooth aperture interior envelope (0 at eyelid rim -> 1 inside socket)
            aper_env = (math.sin(vt01 * math.pi) ** 0.55) * (max(0.0, 1.0 - (ut * ut) * 0.98) ** 0.45)

            # Normalized iris coordinates: 82% width, bottom touching lower lid (vt01 ~ 0.0)
            rx_i = (ut + 0.015 * side) / 0.81
            rz_i = (vt01 - 0.44) / 0.52
            r_iris = math.hypot(rx_i, rz_i)

            rim_fade = math.sin(vt01 * math.pi) ** 0.50
            # 1) True -1.12mm concave inward iris bowl (+Y recessed into orbital socket!)
            concave_bowl = 0.00112 * math.exp(-((r_iris / 0.84) ** 2) * 1.30) * rim_fade
            # 2) Crisp 0.48mm raised 3D limbal ring (-Y proud relative to bowl rim!)
            limbal_ring = -0.00048 * math.exp(-(((r_iris - 0.94) / 0.068) ** 2)) * rim_fade
            # 3) Crisp +0.48mm recessed central pupil pit (+Y deeper at pupil center!)
            r_pupil = math.hypot(rx_i / 0.32, (rz_i - 0.03) / 0.34)
            pupil_recess = 0.00048 * (1.0 / (1.0 + (r_pupil ** 4.2))) * rim_fade
            # 4) Raised 0.56mm 10-o'clock primary catchlight disc + 0.36mm 4-o'clock sparkle!
            d_hl1 = math.hypot((ut - ut_hl1) / max(0.08, ru_hl1), (vt01 - vt_hl1) / max(0.08, rv_hl1))
            hl1_relief = -0.00056 * (1.0 / (1.0 + (d_hl1 ** 5.2))) * rim_fade
            d_hl2 = math.hypot((ut - ut_hl2) / max(0.04, ru_hl2), (vt01 - vt_hl2) / max(0.04, rv_hl2))
            hl2_relief = -0.00036 * (1.0 / (1.0 + (d_hl2 ** 4.5))) * rim_fade

            # Eyeball sits genuinely recessed (+0.28..+0.55mm in +Y) behind upper/lower eyelids -> ZERO bug-eyes!
            y_sclera = y_br + 0.00028 + 0.00026 * aper_env
            py_f = y_sclera + concave_bowl + limbal_ring + pupil_recess + hl1_relief + hl2_relief
            y_sock = project_onto_head_front(head_obj, px, pz, offset=0.0)
            # Keep open iris/sclera >= 0.48mm proud of socket back-wall without bulging the outer rim!
            if aper_env > 0.04:
                py_f = min(py_f, y_sock - 0.00048)
            # Solid watertight back anchored >= 1.8mm inside Head_Mesh socket wall (>= 2.4mm thick!)
            py_b = max(py_f + 0.0024, y_sock + 0.0018)
            return Vector((px, py_f, pz)), Vector((px, py_b, pz))

        # =====================================================================
        # 1. Eye_R / Eye_L: Watertight 3D Sclera + Concave Iris + 3D Relief
        # =====================================================================
        bm_eye = bmesh.new()
        uv_eye = bm_eye.loops.layers.uv.new("UVMap")
        nu_e, nv_e = 40, 30
        eye_f_grid: list[list[Vector]] = []
        eye_b_grid: list[list[Vector]] = []
        eye_params: list[tuple[float, float]] = []

        for j in range(nv_e):
            vt01 = j / (nv_e - 1)
            rf_e: list[Vector] = []
            rb_e: list[Vector] = []
            for i in range(nu_e):
                ut = (i / (nu_e - 1)) * 2.0 - 1.0
                pf, pb = eval_eye_solid_pair(ut, vt01, "Basis")
                rf_e.append(pf)
                rb_e.append(pb)
                eye_params.append((ut, vt01))
            eye_f_grid.append(rf_e)
            eye_b_grid.append(rb_e)

        def _eye_uv_fn(ii: int, jj: int, nu_: int, nv_: int) -> tuple[float, float]:
            uu = (ii / (nu_ - 1)) * 2.0 - 1.0
            zlo_l, zup_l = eye_lid_bounds(uu * side, "Basis")
            zz = zlo_l + (zup_l - zlo_l) * (jj / (nv_ - 1))
            return eval_eye_uv(uu, zz)

        _append_watertight_extruded_grid(
            bm_eye,
            uv_eye,
            eye_f_grid,
            eye_b_grid,
            uv_fn=_eye_uv_fn,
            edge_crease_val=0.35,
        )

        eye_mesh = bpy.data.meshes.new(f"Eye_{sfx}")
        bm_eye.to_mesh(eye_mesh)
        bm_eye.free()

        eye_obj = bpy.data.objects.new(f"Eye_{sfx}", eye_mesh)
        eye_obj.data.materials.append(mats["eye_iris"])
        shade_smooth(eye_obj)
        add_subsurf(eye_obj, levels=1, render_levels=2)
        objs.append(link_object(eye_obj, collection))

        # =====================================================================
        # 2. EyeShadow_R / EyeShadow_L: Top 22% Anime Upper-Lid Cast Shadow
        # =====================================================================
        bm_sh = bmesh.new()
        uv_sh = bm_sh.loops.layers.uv.new("UVMap")
        nu_s, nv_s = 30, 5
        sh_grid: list[list[bmesh.types.BMVert]] = []
        sh_params: list[tuple[float, float]] = []

        for j in range(nv_s):
            st01 = j / (nv_s - 1)
            row = []
            for i in range(nu_s):
                ut = (i / (nu_s - 1)) * 2.0 - 1.0
                s_io = ut * side
                vt_low = 0.77 + 0.035 * (1.0 - ut * ut)
                vt01 = vt_low + (1.0 - vt_low) * st01
                z_lo, z_up = eye_lid_bounds(s_io, "Basis")
                px = cx + ut * eye_w * 0.99
                pz = z_lo + (z_up - z_lo) * vt01
                y_bridge = eval_lid_bridge_y(px, s_io, vt01, "Basis")
                py = y_bridge - 0.00048
                row.append(bm_sh.verts.new(Vector((px, py, pz))))
                sh_params.append((ut, vt01))
            sh_grid.append(row)

        for j in range(nv_s - 1):
            for i in range(nu_s - 1):
                f = bm_sh.faces.new((
                    sh_grid[j][i],
                    sh_grid[j][i + 1],
                    sh_grid[j + 1][i + 1],
                    sh_grid[j + 1][i],
                ))
                f.smooth = True
                for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                    loop[uv_sh].uv = (ii / (nu_s - 1), jj / (nv_s - 1))

        bmesh.ops.recalc_face_normals(bm_sh, faces=bm_sh.faces)
        for f in bm_sh.faces:
            if f.normal.y > 0.0:
                f.normal_flip()

        sh_mesh = bpy.data.meshes.new(f"EyeShadow_{sfx}")
        bm_sh.to_mesh(sh_mesh)
        bm_sh.free()

        sh_obj = bpy.data.objects.new(f"EyeShadow_{sfx}", sh_mesh)
        sh_obj.data.materials.append(eye_shadow_mat)
        shade_smooth(sh_obj)
        add_subsurf(sh_obj, levels=1, render_levels=1)
        objs.append(link_object(sh_obj, collection))

        # =====================================================================
        # 3. EyeCornea_R / EyeCornea_L: Crystal-Clear Cornea + 10/4 o'clock Gems
        #    (Natural geometric normals ONLY — zero custom split normals so head tilts never glare!)
        # =====================================================================
        bm_cor = bmesh.new()
        uv_cor = bm_cor.loops.layers.uv.new("UVMap")
        cor_params: list[tuple[float, float, float]] = []

        if has_distinct_cornea_mat:
            nu_c, nv_c = 26, 18
            cor_grid: list[list[bmesh.types.BMVert]] = []
            for j in range(nv_c):
                vt01 = j / (nv_c - 1)
                row = []
                for i in range(nu_c):
                    ut = (i / (nu_c - 1)) * 2.0 - 1.0
                    s_io = ut * side
                    z_lo, z_up = eye_lid_bounds(s_io, "Basis")
                    px = cx + ut * eye_w * 0.98
                    pz = z_lo + (z_up - z_lo) * vt01
                    y_bridge = eval_lid_bridge_y(px, s_io, vt01, "Basis")
                    dome = 0.00105 * math.sin(vt01 * math.pi) * math.sqrt(max(0.0, 1.0 - 0.86 * ut * ut))
                    py = y_bridge - 0.00078 - dome
                    row.append(bm_cor.verts.new(Vector((px, py, pz))))
                    cor_params.append((ut, vt01, dome))
                cor_grid.append(row)

            for j in range(nv_c - 1):
                for i in range(nu_c - 1):
                    f = bm_cor.faces.new((
                        cor_grid[j][i],
                        cor_grid[j][i + 1],
                        cor_grid[j + 1][i + 1],
                        cor_grid[j + 1][i],
                    ))
                    f.smooth = True
                    f.material_index = 0
                    for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                        uu = (ii / (nu_c - 1)) * 2.0 - 1.0
                        zlo_l, zup_l = eye_lid_bounds(uu * side, "Basis")
                        zz = zlo_l + (zup_l - zlo_l) * (jj / (nv_c - 1))
                        loop[uv_cor].uv = eval_eye_uv(uu, zz)

        # Crisp 10 o'clock (upper-left) primary catchlight disc + 4 o'clock (lower-right) sparkle
        # on BOTH .R and .L eyes, 100% concentric with eye_iris.png!
        gem_specs = [
            (ut_hl1, vt_hl1, ru_hl1 * 1.05, rv_hl1 * 1.02, 0.14),
            (ut_hl2, vt_hl2, ru_hl2 * 1.08, rv_hl2 * 1.06, 0.0),
        ]
        gem_mat_idx = 1 if has_distinct_cornea_mat else 0
        for u_c, v_c, ru_g, rv_g, tilt in gem_specs:
            n_ang = 12
            ring_in: list[bmesh.types.BMVert] = []
            ring_out: list[bmesh.types.BMVert] = []
            for r_scale, target_ring in ((0.36, ring_in), (1.0, ring_out)):
                for k_a in range(n_ang):
                    ang = (k_a / n_ang) * 2.0 * math.pi
                    du0 = ru_g * r_scale * math.cos(ang)
                    dv0 = rv_g * r_scale * math.sin(ang)
                    du = du0 * math.cos(tilt) - dv0 * math.sin(tilt)
                    dv = du0 * math.sin(tilt) + dv0 * math.cos(tilt)
                    ut = max(-0.94, min(0.94, u_c + du))
                    vt01 = max(0.06, min(0.95, v_c + dv))
                    s_io = ut * side
                    z_lo, z_up = eye_lid_bounds(s_io, "Basis")
                    px = cx + ut * eye_w
                    pz = z_lo + (z_up - z_lo) * vt01
                    y_bridge = eval_lid_bridge_y(px, s_io, vt01, "Basis")
                    dome = 0.00112 * math.sin(vt01 * math.pi) * math.sqrt(max(0.0, 1.0 - 0.84 * ut * ut)) + 0.00018
                    py = y_bridge - 0.00082 - dome
                    target_ring.append(bm_cor.verts.new(Vector((px, py, pz))))
                    cor_params.append((ut, vt01, dome))

            for k_a in range(n_ang):
                kn = (k_a + 1) % n_ang
                f = bm_cor.faces.new((ring_in[k_a], ring_out[k_a], ring_out[kn], ring_in[kn]))
                f.smooth = True
                f.material_index = gem_mat_idx
                for loop in f.loops:
                    loop[uv_cor].uv = (0.5, 0.5)
            for q_verts in (
                (ring_in[0], ring_in[1], ring_in[2], ring_in[11]),
                (ring_in[11], ring_in[2], ring_in[3], ring_in[10]),
                (ring_in[10], ring_in[3], ring_in[4], ring_in[9]),
                (ring_in[9], ring_in[4], ring_in[5], ring_in[8]),
                (ring_in[8], ring_in[5], ring_in[6], ring_in[7]),
            ):
                fq = bm_cor.faces.new(q_verts)
                fq.smooth = True
                fq.material_index = gem_mat_idx
                for loop in fq.loops:
                    loop[uv_cor].uv = (0.5, 0.5)

        bmesh.ops.recalc_face_normals(bm_cor, faces=bm_cor.faces)
        for f in bm_cor.faces:
            if f.normal.y > 0.0:
                f.normal_flip()

        cor_mesh = bpy.data.meshes.new(f"EyeCornea_{sfx}")
        bm_cor.to_mesh(cor_mesh)
        bm_cor.free()

        cor_obj = bpy.data.objects.new(f"EyeCornea_{sfx}", cor_mesh)
        if has_distinct_cornea_mat:
            cor_obj.data.materials.append(eye_cornea_mat)
            cor_obj.data.materials.append(mats["teeth"])
        else:
            cor_obj.data.materials.append(mats["teeth"])
        shade_smooth(cor_obj)
        add_subsurf(cor_obj, levels=1, render_levels=1)
        objs.append(link_object(cor_obj, collection))

        # =====================================================================
        # 4. Eyelash_R / Eyelash_L: Solid 3D-Printable (>= 1.6mm thick!) Bold
        #    Sweeping Outer-Winged Upper Lash + 3 Feathered Spikes + Lower Ticks + Crease
        # =====================================================================
        bm_l = bmesh.new()
        uv_l = bm_l.loops.layers.uv.new("UVMap")
        # Store (kind, param_a, param_b, back_depth_y) in exact vertex creation order!
        lash_meta: list[tuple[str, float, float, float]] = []

        def eval_upper_lash_pt(s_io: float, kt: float, mode: str) -> Vector:
            sc_clamp = max(-1.0, min(1.0, s_io))
            _, z_up_m = eye_lid_bounds(sc_clamp, mode)
            is_closed = mode in ("Blink", "Smile_Happy_Arch") or (mode == "Wink_Playful" and side < 0.0)

            ut = s_io * side
            px = cx + ut * eye_w

            # Bolder sweeping almond-moe outer wing flick + warm tareme outer contour!
            wing_z = 0.0020 * (max(0.0, s_io - 0.76) ** 1.25) - 0.0014 * max(0.0, s_io - 0.44)
            if is_closed:
                wing_z = 0.0016 * max(0.0, s_io - 0.70)
            inner_dip = -0.0012 * max(0.0, -s_io - 0.84)

            t01 = max(0.0, min(1.0, (s_io + 1.05) / 2.28))
            thick_prof = (math.sin(math.pi * t01) ** 0.60) * (1.0 + 0.72 * math.exp(-((s_io - 0.34) / 0.44) ** 2))
            lash_h = (0.0028 if is_closed else 0.0034) * thick_prof + 0.00026

            base_pz = z_up_m - (0.0018 if is_closed else 0.00155) + wing_z + inner_dip
            pz = base_pz + kt * lash_h
            px_out = px + side * kt * 0.0028 * max(0.0, s_io + 0.06)

            y_bridge = eval_lid_bridge_y(px_out, sc_clamp, 1.0 if not is_closed else 0.5, mode)
            # Smooth garage-kit canopy bevel hugging the outer eyelid cleanly
            camber = 0.00062 * math.sin(kt * math.pi * 0.82) - 0.00068 * (kt ** 1.8)
            py = y_bridge - 0.00105 - camber
            return Vector((px_out, py, pz))

        # 4a. Solid 3D Upper Eyelash Arch (48 span x 4 height rows, extruded +2.4mm into lid!)
        n_lash = 48
        u_lash_f: list[list[Vector]] = []
        u_lash_b: list[list[Vector]] = []
        upper_depth = 0.0024
        for k in range(4):
            kt = k / 3.0
            rf = []
            rb = []
            for i in range(n_lash):
                s_io = -1.05 + 2.28 * (i / (n_lash - 1))
                pf = eval_upper_lash_pt(s_io, kt, "Basis")
                rf.append(pf)
                rb.append(pf + Vector((0.0, upper_depth, 0.0)))
            u_lash_f.append(rf)
            u_lash_b.append(rb)
        _append_watertight_extruded_grid(bm_l, uv_l, u_lash_f, u_lash_b, edge_crease_val=0.58)
        for layer_d in (0.0, upper_depth):
            for k in range(4):
                kt = k / 3.0
                for i in range(n_lash):
                    s_io = -1.05 + 2.28 * (i / (n_lash - 1))
                    lash_meta.append(("upper", s_io, kt, layer_d))

        # 4b. 3 Bold Sweeping Feathered Outer-Lash Spikes Along Almond-Moe Outer Wing (>= 1.6mm thick!)
        spike_defs = [
            (0.73, 0.64, 0.0056, 0.0012, 0.00135),   # Wing Spike 1: bold sweeping upper-outer wing lash!
            (0.86, 0.44, 0.0054, -0.0005, 0.00120),  # Wing Spike 2: sleek mid-outer feathered lash!
            (0.96, 0.24, 0.0042, -0.0017, 0.00102),  # Wing Spike 3: cute lower-outer tareme flick!
        ]
        spike_depth = 0.0018

        def eval_spike_pt(sp_idx: int, u_len: float, v_wid: float, mode: str) -> Vector:
            s_anc, kt_anc, dx_l, dz_l, hw = spike_defs[sp_idx]
            root_p = eval_upper_lash_pt(s_anc, kt_anc, mode)
            is_closed = mode in ("Blink", "Smile_Happy_Arch") or (mode == "Wink_Playful" and side < 0.0)
            dz_eff = (dz_l * 0.35 - 0.0008) if (mode == "Blink") else dz_l
            if mode == "Smile_Happy_Arch" or (mode == "Wink_Playful" and side < 0.0):
                dz_eff = dz_l * 0.65 + 0.0006

            curve_z = dz_eff * (u_len ** 1.15)
            curve_x = side * dx_l * u_len
            taper = max(0.10, (1.0 - u_len) ** 1.28)
            dir_len = math.hypot(dx_l, dz_eff) + 1e-6
            nx_w = -dz_eff / dir_len
            nz_w = dx_l / dir_len

            px = root_p.x + curve_x + side * nx_w * (v_wid * hw * taper)
            pz = root_p.z + curve_z + nz_w * (v_wid * hw * taper)
            camber_y = -0.00025 * (1.0 - v_wid * v_wid) * (1.0 - 0.5 * u_len) + 0.00055 * (u_len ** 1.35)
            py = root_p.y + camber_y + (0.0001 if is_closed else 0.0)
            return Vector((px, py, pz))

        for sp_idx in range(len(spike_defs)):
            sp_f: list[list[Vector]] = []
            sp_b: list[list[Vector]] = []
            for kv in range(3):
                v_wid = (kv / 2.0) * 2.0 - 1.0
                rf = []
                rb = []
                for ku in range(6):
                    u_len = ku / 5.0
                    pf = eval_spike_pt(sp_idx, u_len, v_wid, "Basis")
                    rf.append(pf)
                    rb.append(pf + Vector((0.0, spike_depth, 0.0)))
                sp_f.append(rf)
                sp_b.append(rb)
            _append_watertight_extruded_grid(bm_l, uv_l, sp_f, sp_b, edge_crease_val=0.65)
            for layer_d in (0.0, spike_depth):
                for kv in range(3):
                    v_wid = (kv / 2.0) * 2.0 - 1.0
                    for ku in range(6):
                        u_len = ku / 5.0
                        lash_meta.append((f"spike_{sp_idx}", u_len, v_wid, layer_d))

        # 4c. Delicate Lower-Outer Eyelid Line + 3 Subtle Lower Lash Ticks (solid >= 1.5mm!)
        lower_depth = 0.0017

        def eval_lower_lash_pt(s_io: float, kt: float, mode: str) -> Vector:
            sc_c = max(-1.0, min(1.0, s_io))
            z_lo_m, _ = eye_lid_bounds(sc_c, mode)
            ut = s_io * side
            px = cx + ut * eye_w
            t_local = max(0.0, min(1.0, (s_io - 0.18) / 0.76))
            thick = 0.00080 * math.sin(math.pi * t_local) + 0.00016
            pz = z_lo_m + 0.00015 - kt * thick
            y_bridge = eval_lid_bridge_y(px, sc_c, 0.0, mode)
            py = y_bridge - 0.00055 + 0.00025 * kt
            return Vector((px, py, pz))

        low_f: list[list[Vector]] = []
        low_b: list[list[Vector]] = []
        for k in range(2):
            kt = float(k)
            rf = []
            rb = []
            for i in range(16):
                s_io = 0.18 + 0.76 * (i / 15.0)
                pf = eval_lower_lash_pt(s_io, kt, "Basis")
                rf.append(pf)
                rb.append(pf + Vector((0.0, lower_depth, 0.0)))
            low_f.append(rf)
            low_b.append(rb)
        _append_watertight_extruded_grid(bm_l, uv_l, low_f, low_b, edge_crease_val=0.62)
        for layer_d in (0.0, lower_depth):
            for k in range(2):
                kt = float(k)
                for i in range(16):
                    s_io = 0.18 + 0.76 * (i / 15.0)
                    lash_meta.append(("lower", s_io, kt, layer_d))

        tick_s_list = (0.46, 0.66, 0.83)

        def eval_lower_tick_pt(t_idx: int, u_len: float, v_wid: float, mode: str) -> Vector:
            s_t = tick_s_list[t_idx]
            root_p = eval_lower_lash_pt(s_t, 0.7, mode)
            taper = max(0.14, (1.0 - u_len) ** 1.20)
            hw = 0.00048 * taper
            dx_t = side * (0.00085 + 0.00030 * t_idx) * u_len
            dz_t = -(0.00135 - 0.00015 * t_idx) * u_len
            px = root_p.x + dx_t + v_wid * hw
            pz = root_p.z + dz_t
            py = root_p.y + 0.00025 * u_len
            return Vector((px, py, pz))

        for t_idx in range(len(tick_s_list)):
            tk_f: list[list[Vector]] = []
            tk_b: list[list[Vector]] = []
            for kv in range(2):
                v_wid = float(kv) * 2.0 - 1.0
                rf = []
                rb = []
                for ku in range(4):
                    u_len = ku / 3.0
                    pf = eval_lower_tick_pt(t_idx, u_len, v_wid, "Basis")
                    rf.append(pf)
                    rb.append(pf + Vector((0.0, lower_depth, 0.0)))
                tk_f.append(rf)
                tk_b.append(rb)
            _append_watertight_extruded_grid(bm_l, uv_l, tk_f, tk_b, edge_crease_val=0.65)
            for layer_d in (0.0, lower_depth):
                for kv in range(2):
                    v_wid = float(kv) * 2.0 - 1.0
                    for ku in range(4):
                        u_len = ku / 3.0
                        lash_meta.append((f"tick_{t_idx}", u_len, v_wid, layer_d))

        # 4d. Crisp Beveled Anime Double-Eyelid Crease (Futae) Above Upper Lash (solid >= 1.5mm!)
        crease_depth = 0.0016

        def eval_crease_pt(s_io: float, kt: float, mode: str) -> Vector:
            sc_c = max(-1.0, min(1.0, s_io))
            _, z_up_m = eye_lid_bounds(sc_c, mode)
            is_closed = mode in ("Blink", "Smile_Happy_Arch") or (mode == "Wink_Playful" and side < 0.0)
            ut = s_io * side
            px = cx + ut * eye_w
            t_loc = max(0.0, min(1.0, (s_io + 0.62) / 1.44))
            env_c = math.sin(math.pi * t_loc)
            thick = 0.00066 * env_c + 0.00014
            gap = 0.0044 if is_closed else (0.0055 + 0.0008 * env_c)
            pz = z_up_m + gap + kt * thick
            # Bevel top edge & tips gently toward eyelid skin so clay view reads as an anatomical fold!
            cre_off = (0.00072 - 0.00032 * kt) * (0.25 + 0.75 * env_c)
            py = project_onto_head_front(head_obj, px, pz, offset=cre_off)
            return Vector((px, py, pz))

        cre_f: list[list[Vector]] = []
        cre_b: list[list[Vector]] = []
        for k in range(2):
            kt = float(k)
            rf = []
            rb = []
            for i in range(22):
                s_io = -0.62 + 1.44 * (i / 21.0)
                pf = eval_crease_pt(s_io, kt, "Basis")
                rf.append(pf)
                rb.append(pf + Vector((0.0, crease_depth, 0.0)))
            cre_f.append(rf)
            cre_b.append(rb)
        _append_watertight_extruded_grid(bm_l, uv_l, cre_f, cre_b, edge_crease_val=0.65)
        for layer_d in (0.0, crease_depth):
            for k in range(2):
                kt = float(k)
                for i in range(22):
                    s_io = -0.62 + 1.44 * (i / 21.0)
                    lash_meta.append(("crease", s_io, kt, layer_d))

        lash_mesh = bpy.data.meshes.new(f"Eyelash_{sfx}")
        bm_l.to_mesh(lash_mesh)
        bm_l.free()

        lash_obj = bpy.data.objects.new(f"Eyelash_{sfx}", lash_mesh)
        lash_obj.data.materials.append(mats["eyelash"])
        shade_smooth(lash_obj)
        add_subsurf(lash_obj, levels=1, render_levels=1)
        objs.append(link_object(lash_obj, collection))

        # =====================================================================
        # Synchronized Expression Shape Keys on Eyelash + Eye + Cornea + Shadow
        # Keys: Basis, Blink, Smile_Happy_Arch, Wink_Playful, Eye_Starry_Wide, Eye_Half_Shy
        # =====================================================================
        eye_modes = ("Blink", "Smile_Happy_Arch", "Wink_Playful", "Eye_Starry_Wide", "Eye_Half_Shy")

        lash_obj.shape_key_add(name="Basis", from_mix=False)
        eye_obj.shape_key_add(name="Basis", from_mix=False)
        sh_obj.shape_key_add(name="Basis", from_mix=False)
        cor_obj.shape_key_add(name="Basis", from_mix=False)

        n_eye_grid = nu_e * nv_e
        for mode in eye_modes:
            is_closed = mode in ("Blink", "Smile_Happy_Arch") or (mode == "Wink_Playful" and side < 0.0)

            # 1) Eyelash solid shape key
            sk_l = _add_zeroed_shape_key(lash_obj, mode)
            for idx, (kind, a, b, d_back) in enumerate(lash_meta):
                if kind == "upper":
                    p0 = eval_upper_lash_pt(a, b, mode)
                elif kind.startswith("spike_"):
                    sp_i = int(kind.split("_")[1])
                    p0 = eval_spike_pt(sp_i, a, b, mode)
                elif kind == "lower":
                    p0 = eval_lower_lash_pt(a, b, mode)
                elif kind.startswith("tick_"):
                    tk_i = int(kind.split("_")[1])
                    p0 = eval_lower_tick_pt(tk_i, a, b, mode)
                else:
                    p0 = eval_crease_pt(a, b, mode)
                sk_l.data[idx].co = p0 + Vector((0.0, d_back, 0.0))

            # 2) Eye solid shape key (front n_eye_grid + back n_eye_grid)
            sk_e = _add_zeroed_shape_key(eye_obj, mode)
            for idx, (ut, vt01) in enumerate(eye_params):
                pf, pb = eval_eye_solid_pair(ut, vt01, mode)
                sk_e.data[idx].co = pf
                sk_e.data[n_eye_grid + idx].co = pb

            # 3) EyeShadow lid-follow shape key
            sk_s = _add_zeroed_shape_key(sh_obj, mode)
            for idx, (ut, vt01) in enumerate(sh_params):
                s_io = ut * side
                z_lo_m, z_up_m = eye_lid_bounds(s_io, mode)
                px = cx + ut * eye_w * (0.86 if is_closed else 0.99)
                pz = z_lo_m + (z_up_m - z_lo_m) * vt01
                if is_closed:
                    py = project_onto_head_front(head_obj, px, pz, offset=0.0) + 0.0016
                else:
                    y_br = eval_lid_bridge_y(px, s_io, vt01, mode)
                    py = y_br - 0.00048
                sk_s.data[idx].co = Vector((px, py, pz))

            # 4) EyeCornea + 3D highlight gems lid-follow shape key
            sk_c = _add_zeroed_shape_key(cor_obj, mode)
            for idx, (ut, vt01, dome) in enumerate(cor_params):
                s_io = ut * side
                z_lo_m, z_up_m = eye_lid_bounds(s_io, mode)
                px = cx + ut * eye_w * (0.82 if is_closed else 0.98)
                pz = z_lo_m + (z_up_m - z_lo_m) * vt01
                if is_closed:
                    py = project_onto_head_front(head_obj, px, pz, offset=0.0) + 0.0018
                else:
                    y_br = eval_lid_bridge_y(px, s_io, vt01, mode)
                    py = y_br - 0.00078 - dome
                sk_c.data[idx].co = Vector((px, py, pz))

        # =====================================================================
        # 5. Eyebrow_R / Eyebrow_L: Solid 3D-Printable (>= 2.0mm thick!) Arched
        #    Anime Eyebrows + Shape Keys:
        #    Basis, Brow_Cheerful, Brow_Playful_Wink, Brow_Pout, Brow_Surprised, Brow_Serious, Brow_Sad
        # =====================================================================
        brow_depth = 0.0022

        def eval_brow_pt(t01: float, kt: float, mode: str) -> Vector:
            s_io = -0.64 + 1.48 * t01  # -0.64 inner -> +0.84 outer
            px = cx + (s_io * side) * eye_w
            # Framed cleanly in the arched bang windows above the taller sparkling eyes!
            pz_c = cz + 0.0238 + 0.0042 * math.sin(t01 * math.pi * 0.86) - 0.0022 * (t01 ** 1.3)

            if mode == "Brow_Cheerful":
                pz_c += 0.0028 + 0.0015 * math.sin(t01 * math.pi)
            elif mode == "Brow_Playful_Wink":
                if side < 0.0:
                    pz_c += -0.0034 - 0.0012 * (1.0 - t01) + 0.0012 * math.sin(t01 * math.pi)
                else:
                    pz_c += 0.0015 + 0.0013 * math.sin(t01 * math.pi * 0.88)
            elif mode == "Brow_Pout":
                # Cute sulky moe pout brow: inner dipped & drawn slightly inward, soft outer arch
                pz_c += -0.0032 * ((1.0 - t01) ** 1.2) + 0.0012 * math.sin(t01 * math.pi)
                px -= side * 0.0014 * (1.0 - t01)
            elif mode == "Brow_Surprised":
                # High rounded surprised arch
                pz_c += 0.0042 + 0.0022 * math.sin(t01 * math.pi * 0.90)
            elif mode == "Brow_Serious":
                # Determined angled anime brow (inner dipped, outer swept up)
                pz_c += -0.0042 * ((1.0 - t01) ** 1.15) + 0.0024 * (t01 ** 1.1)
            elif mode == "Brow_Sad":
                pz_c += 0.0028 * ((1.0 - t01) ** 1.3) - 0.0038 * (t01 ** 1.1) - 0.0013 * math.sin(t01 * math.pi)

            thick = 0.00190 * (math.sin(t01 * math.pi) ** 0.58) * (1.14 - 0.28 * t01) + 0.00018
            pz = pz_c + kt * thick
            brow_off = 0.0036 - 0.0010 * (t01 * t01)
            py = project_onto_head_front(head_obj, px, pz, offset=brow_off)
            return Vector((px, py, pz))

        bm_b = bmesh.new()
        uv_b = bm_b.loops.layers.uv.new("UVMap")
        b_f_grid: list[list[Vector]] = []
        b_b_grid: list[list[Vector]] = []
        brow_meta: list[tuple[float, float, float]] = []
        n_brow = 24

        for k in range(3):
            kt = k / 2.0 - 0.5
            rf = []
            rb = []
            for i in range(n_brow):
                t01 = i / (n_brow - 1)
                pf = eval_brow_pt(t01, kt, "Basis")
                rf.append(pf)
                rb.append(pf + Vector((0.0, brow_depth, 0.0)))
            b_f_grid.append(rf)
            b_b_grid.append(rb)

        _append_watertight_extruded_grid(bm_b, uv_b, b_f_grid, b_b_grid, edge_crease_val=0.60)
        for layer_d in (0.0, brow_depth):
            for k in range(3):
                kt = k / 2.0 - 0.5
                for i in range(n_brow):
                    t01 = i / (n_brow - 1)
                    brow_meta.append((t01, kt, layer_d))

        brow_mesh = bpy.data.meshes.new(f"Eyebrow_{sfx}")
        bm_b.to_mesh(brow_mesh)
        bm_b.free()

        brow_obj = bpy.data.objects.new(f"Eyebrow_{sfx}", brow_mesh)
        brow_obj.data.materials.append(mats["eyebrow"])
        shade_smooth(brow_obj)
        add_subsurf(brow_obj, levels=1, render_levels=1)
        objs.append(link_object(brow_obj, collection))

        brow_obj.shape_key_add(name="Basis", from_mix=False)
        for b_mode in ("Brow_Cheerful", "Brow_Playful_Wink", "Brow_Pout", "Brow_Surprised", "Brow_Serious", "Brow_Sad"):
            sk_b = _add_zeroed_shape_key(brow_obj, b_mode)
            for idx, (t01, kt, d_back) in enumerate(brow_meta):
                sk_b.data[idx].co = eval_brow_pt(t01, kt, b_mode) + Vector((0.0, d_back, 0.0))

    # 6. Mouth_NoseTick: Solid Watertight 3D Button-Nose Crescent + Tick + Highlight
    objs.append(_build_anime_nose_tick(head_obj, mats, collection))

    return objs


def _build_anime_nose_tick(
    head_obj: bpy.types.Object,
    mats: dict,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    """Create a watertight 3D anime button-nose warm shadow crescent, fine contour tick & highlight dot."""
    bm_n = bmesh.new()
    uv_n = bm_n.loops.layers.uv.new("UVMap")
    nose_depth = 0.0014

    # Patch A (mat 0): Warm peach triangle/crescent nose shadow on lower-right side
    shd_f: list[list[Vector]] = []
    shd_b: list[list[Vector]] = []
    n_s = 7
    for kv in range(3):
        vw = kv / 2.0 - 0.5
        rf = []
        rb = []
        for ku in range(n_s):
            s = ku / (n_s - 1)
            cx_s = -0.0002 + 0.0018 * math.sin(s * math.pi * 0.88) + 0.0004 * s
            cz_s = (NOSE_Z + 0.0011) - 0.0039 * s
            hw = 0.00115 * (math.sin(s * math.pi) ** 0.70) + 0.00014
            px = cx_s + vw * hw * 1.35
            pz = cz_s + vw * hw * 0.45
            py = project_onto_head_front(head_obj, px, pz, offset=0.00050)
            pf = Vector((px, py, pz))
            rf.append(pf)
            rb.append(pf + Vector((0.0, nose_depth, 0.0)))
        shd_f.append(rf)
        shd_b.append(rb)

    _append_watertight_extruded_grid(
        bm_n, uv_n, shd_f, shd_b, mat_idx_fn=lambda *_a: 0, edge_crease_val=0.55
    )

    # Patch B (mat 1): Crisp warm anime nose-tip contour stroke
    tk_f: list[list[Vector]] = []
    tk_b: list[list[Vector]] = []
    n_t = 6
    for kv in range(2):
        vw = float(kv) - 0.5
        rf = []
        rb = []
        for ku in range(n_t):
            s = ku / (n_t - 1)
            cx_t = -0.00055 + 0.00045 * (s ** 1.45)
            cz_t = (NOSE_Z + 0.0011) - 0.0024 * s
            hw_t = 0.00023 * (math.sin(s * math.pi) ** 0.65) + 0.00007
            px = cx_t + vw * 2.0 * hw_t
            pz = cz_t
            py = project_onto_head_front(head_obj, px, pz, offset=0.00068)
            pf = Vector((px, py, pz))
            rf.append(pf)
            rb.append(pf + Vector((0.0, nose_depth, 0.0)))
        tk_f.append(rf)
        tk_b.append(rb)

    _append_watertight_extruded_grid(
        bm_n, uv_n, tk_f, tk_b, mat_idx_fn=lambda *_a: 1, edge_crease_val=0.65
    )

    # Patch C (mat 2): Tiny glossy moe nose-button highlight gem on upper-left apex
    hl_f: list[list[Vector]] = []
    hl_b: list[list[Vector]] = []
    for kv in range(3):
        vy = kv / 2.0 - 0.5
        rf = []
        rb = []
        for ku in range(3):
            vx = ku / 2.0 - 0.5
            r_round = 1.0 - 0.25 * (vx * vx + vy * vy)
            px = -0.00125 + vx * 0.00078 * r_round
            pz = (NOSE_Z + 0.00068) + vy * 0.00064 * r_round
            py = project_onto_head_front(head_obj, px, pz, offset=0.00064)
            pf = Vector((px, py, pz))
            rf.append(pf)
            rb.append(pf + Vector((0.0, nose_depth, 0.0)))
        hl_f.append(rf)
        hl_b.append(rb)

    _append_watertight_extruded_grid(
        bm_n, uv_n, hl_f, hl_b, mat_idx_fn=lambda *_a: 2, edge_crease_val=0.45
    )

    nose_mesh = bpy.data.meshes.new("Mouth_NoseTick")
    bm_n.to_mesh(nose_mesh)
    bm_n.free()

    nose_obj = bpy.data.objects.new("Mouth_NoseTick", nose_mesh)
    nose_obj.data.materials.append(mats.get("neck_shadow", mats["skin"]))
    nose_obj.data.materials.append(mats.get("mouth_line", mats["outline_skin"]))
    nose_obj.data.materials.append(mats["teeth"])
    shade_smooth(nose_obj)
    add_subsurf(nose_obj, levels=1, render_levels=1)
    return link_object(nose_obj, collection)


def build_happy_anime_mouth(
    head_obj: bpy.types.Object,
    mats: dict,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    """Create the 100% reference joyful toothless open rounded-trapezoid/`D` moe smile + 12 shape keys.

    Key visual & 3D-print relief properties:
      - Basis (`mw = 0.0205`, `mh_bot = 0.0175` at `MOUTH_Z = 1.363`): radiant, super-cute playful
        rounded-trapezoid / `D` open smile with playfully upturned corners, ZERO white teeth bar,
        pure two-tone deeper rose-coral upper oral cavity + plump rounded soft-pink lower tongue
        filling the lower ~62%, and only a delicate thin warm-dark upper lip smile line (zero heavy
        dark outline ring around the bottom lip!).
      - Zero-fang C2 flush side/bottom lip perimeter + true 3D recessed oral cavity (~2.0mm physical
        step behind upper lip!) + raised 3D rounded tongue dome (+1.22mm relief) closed into a
        watertight 2-manifold solid for 3D printing!
    """
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    mw = 0.0205
    mh_bot = 0.0175
    nu, nv = 48, 30
    v_stroke_cut = 27.0 / 29.0  # Top 2 quad rows (j=27,28) form crisp thin upper mouth_line!

    def _smooth_lip_plane_y(px: float, pz: float) -> float:
        """Interpolate outer lip-skin plane across z=1.342..1.373 so oral pocket doesn't warp reference Y."""
        y_lo = project_onto_head_front(head_obj, px, 1.342, offset=0.0)
        y_hi = project_onto_head_front(head_obj, px, 1.373, offset=0.0)
        t = max(0.0, min(1.0, (pz - 1.342) / 0.031))
        return y_lo * (1.0 - t) + y_hi * t

    def eval_mouth_solid_pair(ut: float, vt: float, mode: str) -> tuple[Vector, Vector]:
        u2 = ut * ut
        abs_u = abs(ut)

        # Closed-line expression modes: rows vt >= v_stroke_cut form crisp mouth_line in front,
        # while interior cavity/tongue rows tuck cleanly behind with zero coral bleed!
        if mode in ("Mouth_Closed_Smile", "Mouth_Cat_Playful", "Mouth_Pout_Cute", "Mouth_Wavy_Tease"):
            if mode == "Mouth_Closed_Smile":
                w_m = mw * 0.90
                px_line = ut * w_m
                line_z = MOUTH_Z + 0.0010 + 0.0036 * u2 + 0.0009 * max(0.0, abs_u - 0.75) / 0.25
                stroke_h = 0.00160 * (0.60 + 0.40 * (1.0 - 0.50 * u2))
            elif mode == "Mouth_Cat_Playful":
                # Playful 'ω' (nyan/cat-smile): crisp upward center peak + twin rounded lobes + upturned corners!
                w_m = mw * 0.94
                px_line = ut * w_m
                u_cusp = math.sqrt(ut * ut + 0.0016) - 0.04
                w_arch = (2.0 * min(1.0, u_cusp / 0.96) - 1.0) ** 2
                line_z = (MOUTH_Z - 0.0014) + 0.0052 * w_arch + 0.0011 * u2
                stroke_h = 0.00175 * (0.64 + 0.36 * (1.0 - 0.42 * u2))
            elif mode == "Mouth_Pout_Cute":
                # Adorable puffed narrow moe pout arch
                w_m = mw * 0.58
                px_line = ut * w_m
                line_z = MOUTH_Z + 0.0022 - 0.0022 * u2 + 0.0005 * math.cos(ut * math.pi * 2.0)
                stroke_h = 0.00165 * (0.62 + 0.38 * (1.0 - 0.48 * u2))
            else:  # Mouth_Wavy_Tease
                # Mischievous playful sinusoidal '~' teasing smile
                w_m = mw * 0.88
                px_line = ut * w_m
                line_z = MOUTH_Z + 0.0008 + 0.0019 * math.sin(ut * math.pi * 1.65) + 0.0018 * u2 + 0.0009 * ut
                stroke_h = 0.00160 * (0.60 + 0.40 * (1.0 - 0.48 * u2))

            y_lip_c = _smooth_lip_plane_y(px_line, line_z)
            y_skin_c = project_onto_head_front(head_obj, px_line, line_z, offset=0.0)
            if vt >= v_stroke_cut - 1e-4:
                t_band = (vt - v_stroke_cut) / max(1e-5, 1.0 - v_stroke_cut)
                pz = line_z + (t_band - 0.5) * stroke_h
                corner_tuck = 0.00045 * max(0.0, abs_u - 0.82) / 0.18
                py_f = min(y_lip_c, y_skin_c) - 0.00105 + corner_tuck
                py_b = max(py_f + 0.0028, y_skin_c + 0.0018)
                return Vector((px_line, py_f, pz)), Vector((px_line, py_b, pz))
            else:
                # Tuck interior coral/tongue rows cleanly behind Head_Mesh along the stroke centerline
                # so the j=26->27 transition goes purely inward (+Y) with ZERO coral bleed on the face!
                px_in = px_line * (0.98 if vt > 0.88 else 0.90)
                pz = line_z - stroke_h * 0.45 + (vt - v_stroke_cut) * 0.0004
                y_skin = project_onto_head_front(head_obj, px_in, pz, offset=0.0)
                py_f = y_skin + 0.0018
                py_b = y_skin + 0.0036
                return Vector((px_in, py_f, pz)), Vector((px_in, py_b, pz))

        # Open expression modes
        pucker = 0.0
        x_trap = 1.0
        if mode == "Basis":
            # 100% Reference Joyful Open Rounded-Trapezoid / 'D' Moe Smile!
            # Gently smiling upper arch + cheerful open rounded-trapezoid lower cup (~25% larger than v3)!
            w_cur = mw * 0.92
            corner_flick = 0.0009 * (max(0.0, abs_u - 0.70) / 0.30) ** 1.32
            z_top = MOUTH_Z + 0.0036 + 0.0015 * u2 + corner_flick
            d_cup = (max(0.0, 1.0 - u2) ** 0.38) * (0.97 + 0.05 * (1.0 - u2))
            z_bot = z_top - mh_bot * d_cup
            x_trap = 0.84 + 0.16 * (vt ** 0.76)
        elif mode == "Mouth_Grin_Wide":
            w_cur = mw * 1.12
            corner_flick = 0.0015 * (max(0.0, abs_u - 0.70) / 0.30) ** 1.30
            z_top = MOUTH_Z + 0.0034 + 0.0024 * u2 + corner_flick
            d_cup = max(0.0, 1.0 - u2) ** 0.40
            z_bot = z_top - (mh_bot * 1.08) * d_cup
            x_trap = 0.85 + 0.15 * (vt ** 0.78)
        elif mode == "Mouth_A":
            w_cur = mw * 0.82
            z_top = MOUTH_Z + 0.0048 - 0.0018 * u2
            z_bot = MOUTH_Z + 0.0022 * u2 - 0.0138 * (max(0.0, 1.0 - 0.94 * u2) ** 0.48)
        elif mode == "Mouth_I":
            w_cur = mw * 0.96
            z_top = MOUTH_Z + 0.0026 + 0.0016 * u2
            z_bot = z_top - 0.0068 * (max(0.0, 1.0 - 0.95 * u2) ** 0.46)
        elif mode == "Mouth_U":
            w_cur = mw * 0.38
            z_top = MOUTH_Z + 0.0028 * math.sqrt(max(0.0, 1.0 - 0.90 * u2))
            z_bot = MOUTH_Z - 0.0052 * math.sqrt(max(0.0, 1.0 - 0.90 * u2))
            pucker = 0.00055 * (1.0 - 0.6 * u2)
        elif mode == "Mouth_E":
            w_cur = mw * 0.90
            z_top = MOUTH_Z + 0.0028 + 0.0018 * u2
            z_bot = z_top - 0.0102 * (max(0.0, 1.0 - 0.94 * u2) ** 0.46)
        elif mode == "Mouth_O":
            w_cur = mw * 0.48
            z_top = MOUTH_Z + 0.0052 * math.sqrt(max(0.0, 1.0 - 0.90 * u2))
            z_bot = MOUTH_Z - 0.0102 * math.sqrt(max(0.0, 1.0 - 0.90 * u2))
            pucker = 0.00048 * (1.0 - 0.5 * u2)
        else:  # Mouth_Surprised
            w_cur = mw * 0.58
            z_top = MOUTH_Z + 0.0058 * math.sqrt(max(0.0, 1.0 - 0.92 * u2))
            z_bot = MOUTH_Z - 0.0114 * math.sqrt(max(0.0, 1.0 - 0.92 * u2))

        px = ut * w_cur * x_trap
        # Subtle playful outward smile-corner upturn tip
        if mode in ("Basis", "Mouth_Grin_Wide"):
            px += math.copysign(0.00045, ut) * (max(0.0, abs_u - 0.80) / 0.20) * (vt ** 1.6)

        pz = z_bot * (1.0 - vt) + z_top * vt
        y_lip_ref = _smooth_lip_plane_y(px, pz)
        y_head_actual = project_onto_head_front(head_obj, px, pz, offset=0.0)

        # Lower 62% plump rounded pink tongue boundary!
        tongue_h = 0.64 * (1.0 - 0.34 * u2)

        # Zero-Fang C2 Flush Perimeter + True 3D Garage-Kit Oral Cavity & Tongue Relief:
        #   - Upper lip smile arch: gently proud at center (-0.54mm), tapering flush (+0.08mm) into cheek corners!
        #   - Side & bottom perimeter (|ut| -> 1, vt -> 0): 100% C2 flush (+0.08mm) into Head_Mesh (ZERO fangs!)
        #   - Upper oral cavity: deeply recessed (+1.45mm behind lip plane -> ~2.0mm physical 3D step!)
        #   - Plump 3D rounded tongue: domed forward (+1.22mm proud of oral cavity!)
        if vt >= v_stroke_cut - 1e-4:
            upper_arch = max(0.0, 1.0 - (abs_u ** 3.2))
            py_f = y_lip_ref + 0.00008 - 0.00062 * upper_arch - pucker
        else:
            u_in = max(0.0, min(1.0, (0.935 - abs_u) / 0.165))
            u_in = u_in * u_in * (3.0 - 2.0 * u_in)
            v_in = max(0.0, min(1.0, (vt - 0.045) / 0.135))
            v_in = v_in * v_in * (3.0 - 2.0 * v_in)
            m_in = u_in * v_in

            py_rim = y_lip_ref + 0.00008 - pucker * 0.4
            # Butter-smooth lower tongue cushion (zero narrow bottom trench -> zero voxel stair-beading!)
            # transitioning cleanly across vt ~ tongue_h into the deeply recessed upper oral cavity (+1.62mm)!
            t_norm = max(0.0, min(1.0, (vt - 0.04) / max(0.10, tongue_h - 0.04)))
            dome = math.sin(t_norm * math.pi * 0.82) * (1.0 - 0.38 * u2)
            groove = 0.00016 * math.exp(-((ut / 0.16) ** 2)) * dome
            y_tongue = (y_lip_ref + 0.00056) - 0.00048 * dome + groove
            y_cav = y_lip_ref + 0.00162
            cav_blend = 0.5 + 0.5 * math.tanh((vt - tongue_h) / 0.028)
            y_int = y_tongue * (1.0 - cav_blend) + y_cav * cav_blend

            py_f = py_rim * (1.0 - m_in) + y_int * m_in
            # Guard strictly interior cavity against tall open vowels without touching the flush outer rim!
            if m_in > 0.25:
                py_f = min(py_f, y_head_actual - 0.00042)

        py_b = max(py_f + 0.0032, y_head_actual + 0.0022)
        return Vector((px, py_f, pz)), Vector((px, py_b, pz))

    m_f_grid: list[list[Vector]] = []
    m_b_grid: list[list[Vector]] = []
    mouth_params: list[tuple[float, float]] = []

    for j in range(nv):
        vt = j / (nv - 1)
        rf: list[Vector] = []
        rb: list[Vector] = []
        for i in range(nu):
            ut = (i / (nu - 1)) * 2.0 - 1.0
            pf, pb = eval_mouth_solid_pair(ut, vt, "Basis")
            rf.append(pf)
            rb.append(pb)
            mouth_params.append((ut, vt))
        m_f_grid.append(rf)
        m_b_grid.append(rb)

    def _mouth_mat_fn(ii: int, jj: int, nu_: int, nv_: int, is_front: bool) -> int:
        if not is_front:
            return 4
        u_mid = ((ii + 0.5) / (nu_ - 1)) * 2.0 - 1.0
        v_mid = (jj + 0.5) / (nv_ - 1)
        tongue_dome = 0.64 * (1.0 - 0.34 * (u_mid * u_mid))
        # Delicate thin warm-dark smile line ONLY on upper arch + playful upturned corner flicks!
        # ZERO white teeth on Basis; ZERO dark outline ring around the bottom lip!
        if v_mid > v_stroke_cut or (abs(u_mid) > 0.925 and v_mid > 0.82):
            return 2  # mouth_line
        if v_mid < 0.042 or abs(u_mid) > 0.940:
            return 4  # soft skin lower-lip transition (matches face skin cleanly!)
        if v_mid < tongue_dome:
            return 1  # mouth_tongue (plump soft-pink lower ~62%!)
        return 0      # mouth_inside (rich rose-coral upper oral shade!)

    def _mouth_uv_fn(ii: int, jj: int, nu_: int, nv_: int) -> tuple[float, float]:
        u0 = ii / (nu_ - 1)
        v0 = jj / (nv_ - 1)
        # Keep outer flush rim (v0 <= 0.075) at vv <= 0.050 and interior (v0 >= 0.11) at vv >= 0.095
        # so print_figure's rim-flush (vv < 0.09) and interior-carve (vv > 0.055) never conflict!
        if v0 <= 0.075:
            vv = (v0 / 0.075) * 0.050
        elif v0 < 0.110:
            vv = 0.050 + ((v0 - 0.075) / 0.035) * 0.046
        else:
            vv = 0.096 + ((v0 - 0.110) / 0.890) * 0.904
        return (u0, vv)

    _append_watertight_extruded_grid(
        bm,
        uv_layer,
        m_f_grid,
        m_b_grid,
        mat_idx_fn=_mouth_mat_fn,
        uv_fn=_mouth_uv_fn,
        edge_crease_val=0.45,
    )

    mesh = bpy.data.meshes.new("Mouth_Smile")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("Mouth_Smile", mesh)
    obj.data.materials.append(mats["mouth_inside"])                        # 0: deeper rose-coral upper oral cavity
    obj.data.materials.append(mats["mouth_tongue"])                        # 1: plump soft-pink lower tongue
    obj.data.materials.append(mats.get("mouth_line", mats["outline_skin"]))  # 2: thin warm-dark upper smile line
    obj.data.materials.append(mats["teeth"])                               # 3: preserved teeth slot
    obj.data.materials.append(mats["skin"])                                # 4: seamless porcelain-peach lip transition
    shade_smooth(obj)
    link_object(obj, collection)

    # Expanded 12-Key Mouth Expression Suite (Basis + 11 non-Basis keys strictly set to 0.0!)
    obj.shape_key_add(name="Basis", from_mix=False)
    mouth_modes = (
        "Mouth_Closed_Smile",
        "Mouth_Cat_Playful",
        "Mouth_Grin_Wide",
        "Mouth_Pout_Cute",
        "Mouth_Wavy_Tease",
        "Mouth_A",
        "Mouth_I",
        "Mouth_U",
        "Mouth_E",
        "Mouth_O",
        "Mouth_Surprised",
    )
    n_m_grid = nu * nv
    for m_mode in mouth_modes:
        sk = _add_zeroed_shape_key(obj, m_mode)
        for idx, (ut, vt) in enumerate(mouth_params):
            pf, pb = eval_mouth_solid_pair(ut, vt, m_mode)
            sk.data[idx].co = pf
            sk.data[n_m_grid + idx].co = pb

    return obj


def build_whale_ear_fins(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Create reference-exact ~29-deg drooping broad ovate whale ear-fins with forward-peeking tips & wavy ventral border."""
    objs: list[bpy.types.Object] = []

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        n_span = 42
        n_prof = 48
        rings: list[list[Vector]] = []

        # Local cross-section axes orthogonal to the ~29-deg drooping span axis:
        # `up_dir` tilts upper-leading edge slightly forward (-Y) & upward (+Z) so BOTH .R and .L
        # (including .L under +8.5-deg head tilt!) display their wavy pale-cream ventral border from front view!
        span_axis = Vector((side * 0.875, -0.055, -0.481)).normalized()
        up_hint = Vector((0.0, -0.34, 0.94)).normalized()
        up_dir = (up_hint - span_axis * span_axis.dot(up_hint)).normalized()
        front_dir = span_axis.cross(up_dir).normalized()
        if front_dir.y > 0.0:
            front_dir = -front_dir  # Strictly points toward front camera (-Y)!

        for j in range(n_span):
            s = j / (n_span - 1)
            # ~28.8 deg rest droop: root Z ~ 1.444 -> pointed tip Z ~ 1.366 at |X| = 0.220!
            # Under +8.5 deg head tilt, .R sits at ~20.3 deg and .L sits at ~37.3 deg clearly visible!
            cx = side * (0.078 + 0.142 * s)
            tip_sleek = 0.0028 * (max(0.0, s - 0.72) / 0.28) ** 1.8
            cz = 1.444 - 0.081 * (s ** 1.02) + tip_sleek
            # Root tucks behind Hair_Temple_R/L (-0.004 at |X|=0.078) while outer blade sweeps gently
            # forward (-0.012 at |X|=0.220) cleanly in front of the outer side/back hair curtain!
            cy = -0.004 - 0.008 * (s ** 1.15) - 0.002 * math.sin(s * math.pi)
            spine_pt = Vector((cx, cy, cz))

            # Broad, plush ovate cetacean pectoral chord peaking around s~0.38 and tapering cleanly to a pointed tip!
            ovate_env = ((1.0 - (s ** 1.70)) ** 0.58) * (0.78 + 0.52 * math.sin(s * math.pi * 0.70))
            chord = max(0.0026, 0.060 * ovate_env)
            thick = 0.0168 * ((1.0 - s) ** 0.68) + 0.0026

            # Distinct undulating wavy cetacean scallops along lower pale-cream border & two-tone boundary!
            env_wave = math.sin(s * math.pi) ** 0.65
            border_wave = (
                0.0068 * math.sin(s * 4.4 * math.pi - 0.25)
                + 0.0024 * math.cos(s * 8.8 * math.pi + 0.35)
            ) * env_wave
            bdy_wave = 0.24 * math.sin(s * 4.4 * math.pi - 0.25) * env_wave

            # Sleek cetacean leading dorsal curve (zero banana over-arch!)
            arch_lift = 0.0018 * math.sin(s * math.pi * 0.78)

            ring: list[Vector] = []
            for i in range(n_prof):
                ang = (i / n_prof) * 2.0 * math.pi
                # u_c in [-1, +1]: -1 = upper-leading dorsal margin, +1 = lower-trailing wavy ventral margin
                # v_s in [-1, +1]: +1 = front-facing (-Y) surface, -1 = back-facing (+Y) surface
                u_c = -math.cos(ang)
                v_s = math.sin(ang)

                # Modulate ring lines smoothly near u_c ~ +0.03 so the two-tone navy/cream mesh boundary
                # waves organically across the entire front face from root to tip!
                bdy_pull = math.exp(-(((u_c - 0.03) / 0.35) ** 2))
                u_eff = max(-1.0, min(1.0, u_c + bdy_wave * bdy_pull * (0.35 + 0.65 * max(0.0, v_s))))

                # Hydrofoil thickness envelope: plump rounded upper-leading edge, crisp scalloped lower border
                t_foil = 0.32 + 0.68 * ((0.5 * (1.0 - u_eff)) ** 0.58)
                half_t = 0.5 * thick * t_foil

                # Physical 3D cetacean ventral grooves & boundary step on the lower pale-cream region!
                groove_disp = 0.0
                if u_eff > 0.02 and 0.05 < s < 0.95:
                    g_t = (u_eff - 0.02) / 0.98
                    groove_disp = -0.0015 * math.sin(g_t * 4.0 * math.pi) * env_wave * abs(v_s)
                # Subtle 0.45mm crisp 3D contour step right along the wavy two-tone dorsal/ventral line
                bdy_step = 0.00045 * math.tanh((0.03 - u_c) / 0.06) * env_wave * max(0.0, v_s)

                # Lower border undulating scallops (strongest as u_eff -> +1)
                low_scallop = border_wave * (max(0.0, (u_eff + 0.25) / 1.25) ** 1.6)

                # Position in local (up_dir, front_dir) plane around spine_pt
                pos_up = -u_eff * (0.5 * chord) + arch_lift - low_scallop
                pos_front = v_s * half_t + groove_disp * (1.0 if v_s >= 0.0 else -0.6) + bdy_step

                p = spine_pt + up_dir * pos_up + front_dir * pos_front
                ring.append(p)
            rings.append(ring)

        fin_obj = create_lofted_mesh(
            name=f"Whale_EarFin_{sfx}",
            rings=rings,
            cyclic_u=True,
            cap_start=True,
            cap_end=True,
            material=mats["whale_dorsal"],
            collection=collection,
        )
        fin_obj.data.materials.append(mats["whale_ventral"])

        # Assign mat 0 (whale_dorsal dark slate-navy) to upper ~52% & mat 1 (whale_ventral pale cream)
        # to lower ~48% across front & underside so the full-span wavy cream border shines from front view!
        n_quads = (n_span - 1) * n_prof
        for p_idx, poly in enumerate(fin_obj.data.polygons):
            if p_idx < n_quads:
                i_ring = p_idx % n_prof
                ang_mid = ((i_ring + 0.5) / n_prof) * 2.0 * math.pi
                u_c_mid = -math.cos(ang_mid)
                poly.material_index = 1 if u_c_mid > 0.03 else 0
            else:
                poly.material_index = 0

        add_subsurf(fin_obj, levels=1, render_levels=2)
        apply_anime_outline(fin_obj, mats["outline_dark"], thickness=0.0012)
        objs.append(fin_obj)

    return objs


def build_maid_headdress_and_side_bow(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Create cushioned navy headband, lush Victorian lace ruffle & ~33-deg flush plump 3D cyan side bow."""
    objs: list[bpy.types.Object] = []

    n_pts = 208
    band_pts: list[Vector] = []
    out_dirs: list[Vector] = []
    norm_dirs: list[Vector] = []

    # Watertight 8-point cushioned ribbon cross-section (>= 5mm thick for rock-solid 3D printing!)
    prof_band = [
        (-0.0098, -0.0026),
        (-0.0052, -0.0032),
        (0.0052, -0.0032),
        (0.0098, -0.0026),
        (0.0104, 0.0030),
        (0.0050, 0.0040),
        (-0.0050, 0.0040),
        (-0.0104, 0.0030),
    ]
    band_span_rings: list[list[Vector]] = []

    for i in range(n_pts):
        t = (i / (n_pts - 1)) * 2.0 - 1.0
        # Extend gracefully to +-1.36 rad so lace ends meet the cyan bow & ear-fin roots with zero gap!
        ang = t * 1.36
        end_taper = 0.66 + 0.34 * math.cos(t * math.pi * 0.5)

        px = 0.107 * math.sin(ang)
        pz = 1.464 + 0.125 * math.cos(ang)
        py = -0.026 * math.cos(ang) + 0.005
        p = Vector((px, py, pz))
        band_pts.append(p)

        rad = Vector((math.sin(ang) * 0.90, -0.44, math.cos(ang))).normalized()
        nrm = Vector((-math.sin(ang) * 0.16, -0.90, 0.40 * math.cos(ang))).normalized()
        out_dirs.append(rad)
        norm_dirs.append(nrm)

        ring = [p + nrm * (dy_b * end_taper) + rad * dz_r for dy_b, dz_r in prof_band]
        band_span_rings.append(ring)

    band_obj = create_lofted_mesh(
        name="Maid_Headband_Base",
        rings=band_span_rings,
        cyclic_u=True,
        cap_start=True,
        cap_end=True,
        material=mats["navy_cloth"],
        collection=collection,
    )
    add_subsurf(band_obj, levels=1, render_levels=2)
    apply_anime_outline(band_obj, mats["outline_dark"], thickness=0.0011)
    objs.append(band_obj)

    ruffle_pts: list[Vector] = []
    ruffle_out: list[Vector] = []
    ruffle_nrm: list[Vector] = []
    for i in range(n_pts):
        s01 = i / (n_pts - 1)
        crown_arch = 1.0 + 0.10 * math.sin(s01 * math.pi)
        micro_lace = 0.0011 * math.sin(s01 * 72.0 * math.pi) * math.sin(s01 * math.pi)
        ruffle_pts.append(band_pts[i] + out_dirs[i] * 0.0022)
        ruffle_out.append(out_dirs[i] * crown_arch + norm_dirs[i] * (micro_lace * 18.0))
        ruffle_nrm.append(norm_dirs[i])

    ruffle_obj = create_pleated_ruffle_strip(
        name="Maid_Headband_Ruffle",
        path_pts=ruffle_pts,
        out_dirs=ruffle_out,
        norm_dirs=ruffle_nrm,
        width=0.034,
        n_pleats=24,
        pleat_amp=0.0070,
        cyclic=False,
        v_steps=7,
        solidify_thickness=0.0026,
        material=mats["white_cloth"],
        outline_mat=mats["outline_lace"],
        collection=collection,
    )
    objs.append(ruffle_obj)

    # Flush ~33-deg angled sky-cyan side bow nestled along the right headband-ruffle base & temple
    # just above Whale_EarFin_R's root (with plumper 3D loops >= 2.8mm solidified for 3D printing!)
    cyan_bow = create_ribbon_bow(
        name="Head_Side_CyanBow_R",
        location=Vector((-0.114, -0.064, 1.468)),
        rotation_euler=(0.20, -0.44, -0.26),
        scale=0.72,
        loop_width=0.052,
        loop_height=0.040,
        loop_depth=0.027,
        tail_length=0.044,
        tail_spread=0.40,
        material=mats["cyan_ribbon"],
        outline_mat=mats["outline_dark"],
        collection=collection,
    )
    solid_mod = cyan_bow.modifiers.get("Solidify")
    if solid_mod is not None:
        solid_mod.thickness = 0.0028
    objs.append(cyan_bow)

    return objs
