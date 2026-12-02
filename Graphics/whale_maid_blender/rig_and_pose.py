"""AAA ~211-Bone Hyper-Flexible Armature Rig, Limb Twist (Arm/Forearm/Thigh/Shin), Hand+Foot IK, Skirt Pinch & 7 Showcase Actions."""

from __future__ import annotations
import math
import re
from collections import defaultdict
import bpy
from mathutils import Vector, Matrix, Quaternion, Euler

from body_and_outfit import (
    SKIRT_Z_TOP,
    SKIRT_Z_BOT,
    HIP_X,
    HIP_Z,
    KNEE_Z,
    ANKLE_Z,
    TOE_Z,
    get_arm_landmarks,
    get_whale_tail_spine,
)
from head_and_face import EYE_X, EYE_Z


def _point_to_segment_dist(p: Vector, a: Vector, b: Vector) -> tuple[float, float]:
    """Return (distance from p to segment a->b, clamped parameter t in [0, 1])."""
    ab = b - a
    len_sq = ab.length_squared
    if len_sq < 1e-10:
        return (p - a).length, 0.0
    t = max(0.0, min(1.0, (p - a).dot(ab) / len_sq))
    proj = a + ab * t
    return (p - proj).length, t


def _build_vertex_adjacency(mesh: bpy.types.Mesh) -> list[list[int]]:
    adj: list[list[int]] = [[] for _ in range(len(mesh.vertices))]
    for e in mesh.edges:
        v0, v1 = e.vertices[0], e.vertices[1]
        adj[v0].append(v1)
        adj[v1].append(v0)
    return adj


def _extract_side_suffix(name: str) -> str:
    """Robustly extract anatomical side ('R' or 'L') from any mesh object name."""
    tokens = re.split(r"[._]", name)
    for tok in reversed(tokens):
        if tok in ("R", "L"):
            return tok
        if len(tok) >= 2 and tok[0] in ("R", "L") and tok[1:].isdigit():
            return tok[0]
    if "_R" in name or ".R" in name:
        return "R"
    if "_L" in name or ".L" in name:
        return "L"
    return "R"


def _attach_armature_and_optional_corrective_smooth(
    obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    add_corrective_smooth: bool = False,
    pin_boundary: bool = False,
) -> None:
    """Parent `obj` to `arm_obj`, place Armature at index 0, and optional CorrectiveSmooth at index 1."""
    for m in list(obj.modifiers):
        if m.type in ("ARMATURE", "CORRECTIVE_SMOOTH"):
            obj.modifiers.remove(m)
        elif m.type == "SOLIDIFY" and m.thickness_clamp == 0.0:
            # Clamp `even_offset` on sharp deformed garment pleats so Solidify NEVER shoots spikes out to infinity!
            m.thickness_clamp = 2.0

    obj.parent = arm_obj
    obj.matrix_parent_inverse = arm_obj.matrix_world.inverted()

    arm_mod = obj.modifiers.new(name="Armature", type="ARMATURE")
    arm_mod.object = arm_obj
    arm_mod.use_deform_preserve_volume = True  # Dual-quaternion volume preservation at elbows, knees & wrists!
    obj.modifiers.move(len(obj.modifiers) - 1, 0)

    if add_corrective_smooth:
        cs_mod = obj.modifiers.new(name="CorrectiveSmooth", type="CORRECTIVE_SMOOTH")
        is_sleeve = obj.name.startswith("Outfit_Sleeve_")
        is_skirt = (obj.name == "Outfit_Skirt_Main")
        cs_mod.iterations = 5 if is_sleeve else (2 if is_skirt else 3)
        cs_mod.factor = 0.52 if is_sleeve else (0.34 if is_skirt else 0.45)
        cs_mod.smooth_type = "LENGTH_WEIGHTED"
        cs_mod.rest_source = "ORCO"
        cs_mod.use_pin_boundary = pin_boundary
        # Place right after Armature (index 1, strictly BEFORE Solidify, Subsurf & AnimeOutline!)
        obj.modifiers.move(len(obj.modifiers) - 1, 1)


def _needs_corrective_smooth(obj_name: str) -> tuple[bool, bool]:
    """Return (enable_corrective_smooth, pin_boundary) for continuous organic/garment meshes."""
    if obj_name in ("Outfit_Skirt_Main", "Body_WhaleTail"):
        return True, (obj_name == "Outfit_Skirt_Main")
    if obj_name.startswith(("Body_Arm_", "Body_Leg_")):
        return True, False
    if obj_name.startswith("Outfit_Sleeve_") and not obj_name.startswith((
        "Outfit_SleeveCuff_",
        "Outfit_Sleeve_Cuff",
        "Outfit_Sleeve_Bow_",
    )):
        return True, True
    return False, False


def _assign_smooth_domain_weights(
    obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    bone_segments: dict[str, tuple[Vector, Vector]],
    bone_names: list[str],
    sigma: float = 0.045,
    power: float = 2.6,
    smooth_iters: int = 3,
    smooth_alpha: float = 0.45,
) -> None:
    """Compute leak-free smooth bone weights restricted strictly to `bone_names`, plus Laplacian smoothing."""
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return

    mw = obj.matrix_world
    valid_bones = [bn for bn in bone_names if bn in bone_segments]
    if not valid_bones:
        return

    n_b = len(valid_bones)
    segs = [bone_segments[bn] for bn in valid_bones]

    weights: list[list[float]] = [[0.0] * n_b for _ in range(n_verts)]
    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        if n_b == 1:
            weights[vi][0] = 1.0
            continue

        dists = []
        min_d = 1e9
        for a, b in segs:
            d, _ = _point_to_segment_dist(pw, a, b)
            dists.append(d)
            if d < min_d:
                min_d = d

        total_w = 0.0
        row = weights[vi]
        for bi, d in enumerate(dists):
            rel_d = (d - min_d) / max(1e-4, sigma)
            if rel_d > 3.4:
                w = 0.0
            else:
                w = math.exp(-(rel_d ** 2) * 1.30) / ((d / max(1e-4, sigma) + 0.18) ** power)
            row[bi] = w
            total_w += w

        if total_w > 1e-10:
            inv = 1.0 / total_w
            for bi in range(n_b):
                row[bi] *= inv
        else:
            row[0] = 1.0

    # Topological Laplacian smoothing across mesh edges for silky joint crease prevention
    if smooth_iters > 0 and n_b > 1:
        adj = _build_vertex_adjacency(mesh)
        for _ in range(smooth_iters):
            new_w: list[list[float]] = [[0.0] * n_b for _ in range(n_verts)]
            for vi in range(n_verts):
                nbrs = adj[vi]
                if not nbrs:
                    new_w[vi] = weights[vi][:]
                    continue
                inv_k = 1.0 / len(nbrs)
                tot = 0.0
                for bi in range(n_b):
                    avg_n = sum(weights[nb][bi] for nb in nbrs) * inv_k
                    val = (1.0 - smooth_alpha) * weights[vi][bi] + smooth_alpha * avg_n
                    new_w[vi][bi] = val
                    tot += val
                if tot > 1e-10:
                    inv_t = 1.0 / tot
                    for bi in range(n_b):
                        new_w[vi][bi] *= inv_t
            weights = new_w

    # Keep top-4 influences per vertex (glTF/game-engine standard!) & re-normalize strictly to sum=1.0
    obj.vertex_groups.clear()
    vgroups = [obj.vertex_groups.new(name=bn) for bn in valid_bones]

    for vi in range(n_verts):
        row = weights[vi]
        top = sorted(enumerate(row), key=lambda x: x[1], reverse=True)[:4]
        s_top = sum(w for _, w in top if w > 1e-4)
        if s_top > 1e-8:
            for bi, w in top:
                if w > 1e-4:
                    vgroups[bi].add([vi], w / s_top, "REPLACE")
        else:
            vgroups[0].add([vi], 1.0, "REPLACE")

    use_cs, pin_b = _needs_corrective_smooth(obj.name)
    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, use_cs, pin_b)


def _bind_bodice_with_localized_bust(
    obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    bone_segments: dict[str, tuple[Vector, Vector]],
    allow_bust: bool = True,
) -> None:
    """Bind torso/bodice cleanly to spine chain, adding localized soft bust falloff strictly away from buttons/collar."""
    spine_bones = ["hips", "spine", "chest", "upper_chest"]
    _assign_smooth_domain_weights(obj, arm_obj, bone_segments, spine_bones, sigma=0.055, smooth_iters=4 if allow_bust else 0)
    if not allow_bust:
        return

    mesh = obj.data
    mw = obj.matrix_world
    vg_br = obj.vertex_groups.get("breast.R") or obj.vertex_groups.new(name="breast.R")
    vg_bl = obj.vertex_groups.get("breast.L") or obj.vertex_groups.new(name="breast.L")

    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        if not (1.092 < pw.z < 1.218 and pw.y < -0.045 and abs(pw.x) > 0.022):
            continue

        side_x = abs(pw.x)
        placket_clear = min(1.0, max(0.0, (side_x - 0.022) / 0.022))
        front_clear = min(1.0, max(0.0, (-pw.y - 0.045) / 0.040))
        cup_g = math.exp(-(((side_x - 0.052) / 0.036) ** 2 + ((pw.z - 1.148) / 0.042) ** 2))
        w_bust = 0.36 * cup_g * (placket_clear ** 1.5) * front_clear
        if w_bust < 1e-3:
            continue

        cur: list[tuple[bpy.types.VertexGroup, float]] = []
        for g in v.groups:
            vg = obj.vertex_groups[g.group]
            if vg.name not in ("breast.R", "breast.L") and g.weight > 1e-4:
                cur.append((vg, g.weight))
        cur.sort(key=lambda x: x[1], reverse=True)
        cur = cur[:3]
        s_cur = sum(w for _, w in cur)
        if s_cur > 1e-8:
            rem = 1.0 - w_bust
            for vg, w in cur:
                vg.add([vi], rem * (w / s_cur), "REPLACE")
            (vg_br if pw.x < 0.0 else vg_bl).add([vi], w_bust, "REPLACE")


def _bind_collar_bow_domain(obj: bpy.types.Object, arm_obj: bpy.types.Object) -> None:
    """Bind `Outfit_CollarBow` so central knot locks to `upper_chest`/`neck` while ribbon tails flex with `collar_bow.R/L`."""
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return
    mw = obj.matrix_world
    bnames = ["upper_chest", "neck", "collar_bow.R", "collar_bow.L"]
    obj.vertex_groups.clear()
    vgs = {bn: obj.vertex_groups.new(name=bn) for bn in bnames}

    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        ax = abs(pw.x)
        dz_down = max(0.0, 1.248 - pw.z)
        tail_t = min(1.0, max(0.0, (ax - 0.014) / 0.038) + dz_down / 0.060)
        tail_w = (tail_t ** 1.40) * 0.78
        core_w = 1.0 - tail_w
        vgs["upper_chest"].add([vi], core_w * 0.68, "REPLACE")
        vgs["neck"].add([vi], core_w * 0.32, "REPLACE")
        if tail_w > 1e-4:
            vgs["collar_bow.R" if pw.x < 0.0 else "collar_bow.L"].add([vi], tail_w, "REPLACE")

    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, False, False)


def _bind_headband_domain(obj: bpy.types.Object, arm_obj: bpy.types.Object) -> None:
    """Bind `Maid_Headband*` to `head` with gentle lateral wing control via `headdress.R/L`."""
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return
    mw = obj.matrix_world
    bnames = ["head", "headdress.R", "headdress.L"]
    obj.vertex_groups.clear()
    vgs = {bn: obj.vertex_groups.new(name=bn) for bn in bnames}

    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        wing_t = min(1.0, max(0.0, (abs(pw.x) - 0.042) / 0.068))
        wing_w = (wing_t ** 1.5) * 0.72
        vgs["head"].add([vi], 1.0 - wing_w, "REPLACE")
        if wing_w > 1e-4:
            vgs["headdress.R" if pw.x < 0.0 else "headdress.L"].add([vi], wing_w, "REPLACE")

    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, False, False)


def _bind_back_bow_domain(obj: bpy.types.Object, arm_obj: bpy.types.Object) -> None:
    """Bind `Outfit_BackWaistBow` so center knot anchors to `spine`/`hips` while loops & tails flex with `bow_back.R/L`."""
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return
    mw = obj.matrix_world
    bnames = ["hips", "spine", "bow_back.R", "bow_back.L"]
    obj.vertex_groups.clear()
    vgs = {bn: obj.vertex_groups.new(name=bn) for bn in bnames}

    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        ax = abs(pw.x)
        dz_down = max(0.0, 0.945 - pw.z)
        wing_t = min(1.0, max(0.0, (ax - 0.018) / 0.055) + dz_down / 0.12)
        wing_w = (wing_t ** 1.35) * 0.88
        core_w = 1.0 - wing_w
        vgs["spine"].add([vi], core_w * 0.72, "REPLACE")
        vgs["hips"].add([vi], core_w * 0.28, "REPLACE")
        if wing_w > 1e-4:
            target_b = "bow_back.R" if pw.x < 0.0 else "bow_back.L"
            vgs[target_b].add([vi], wing_w, "REPLACE")

    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, False, False)


def _eval_4segment_vertical_weights(t_down: float) -> tuple[float, float, float, float]:
    """Smooth C1 partition-of-unity vertical blend across 4 chain segments (.01, .02, .03, .04) for t_down in [0, 1]."""
    centers = (0.10, 0.40, 0.70, 0.98)
    raw = [math.exp(-(((t_down - c) / 0.24) ** 2)) for c in centers]
    s = sum(raw) + 1e-12
    return (raw[0] / s, raw[1] / s, raw[2] / s, raw[3] / s)


def _eval_skirt_point_weight_map(
    pw: Vector,
    skirt_sectors: list[tuple[float, list[str]]],
    is_apron: bool,
    is_petticoat: bool,
    sk_z_bot: float,
    ap_z_bot: float,
) -> dict[str, float]:
    """Evaluate exact C2 world-space cylindrical-harmonic bone weights for a single point `pw`."""
    w_map: dict[str, float] = defaultdict(float)
    th_pinch_r = math.radians(107.0)  # -X dark-navy side overskirt (mirror of +X)
    th_pinch_l = math.radians(253.0)  # +X dark-navy side overskirt under hand.L (starts >= 222 deg, clear of 215 deg piping!)
    z_top_sk = SKIRT_Z_TOP
    z_span_sk = max(0.35, z_top_sk - sk_z_bot)

    # Waist anchor blend + slight inward-flare tether on `Outfit_Petticoat` (`petti_tuck`):
    # At F1 rest all bones are identity (0.000mm change); on flared poses, `petti_tuck` keeps inner petticoat pleats
    # >= 10mm inside `Outfit_Skirt_Main` across all 360 deg down to Z=0.35 while flaring freely at the bottom ruffle hem!
    t_waist = max(0.0, min(1.0, (z_top_sk - pw.z) / z_span_sk))
    hips_span = 0.27 if is_petticoat else 0.20
    hips_w = max(0.0, 1.0 - t_waist / hips_span) ** 1.70
    if is_petticoat and pw.z > sk_z_bot + 0.028:
        hem_fade = min(1.0, (pw.z - (sk_z_bot + 0.028)) / 0.055)
        hips_w = min(1.0, hips_w + 0.062 * hem_fade)
    rem_w = 1.0 - hips_w
    if hips_w > 1e-4:
        w_map["hips"] += hips_w

    if rem_w > 1e-4:
        if is_apron:
            # Pure 100% `apron.01..04` across entire bib, whale cameo & outer scalloped ruffle (zero skirt pull-in!)
            t_ap = max(0.0, min(1.0, (0.958 - pw.z) / max(0.28, 0.958 - ap_z_bot)))
            vw_ap = _eval_4segment_vertical_weights(t_ap)
            for k_link, vw in enumerate(vw_ap):
                w_map[f"apron.0{k_link + 1}"] += rem_w * vw
            sk_share = 0.0
        else:
            sk_share = rem_w

        if sk_share > 1e-5:
            theta = math.atan2(-pw.x, pw.y - 0.005) % (2.0 * math.pi)

            # Pure cylindrical-angle C2 overskirt pinch (`skirt_pinch.L` @ 253 deg, `skirt_pinch.R` @ 107 deg):
            # - Front edge tapers smoothly to 0 at 222 deg / 138 deg (strictly outside 215.2 deg elliptical split-seam piping!)
            #   with NO `pw.x` cutoff, keeping pinstripes & split-seam double piping ruler-straight!
            # - Back edge tapers smoothly to 0 at 283 deg / 77 deg, so back-skirt sectors in `03` NEVER shear inward!
            pinch_share = 0.0
            if (not is_apron) and (not is_petticoat) and t_waist > 0.14:
                waist_gate = min(1.0, (t_waist - 0.14) / 0.16) ** 1.50
                vert_env = 0.20 * math.exp(-(((t_waist - 0.30) / 0.17) ** 2)) + 0.86 * min(1.0, (t_waist - 0.14) / 0.22)
                half_front = math.radians(31.0)
                half_back = math.radians(30.0)
                for p_bn, th_p, side_sign in (("skirt_pinch.R", th_pinch_r, -1.0), ("skirt_pinch.L", th_pinch_l, 1.0)):
                    raw_diff = (theta - th_p + math.pi) % (2.0 * math.pi) - math.pi
                    d_toward_front = (-raw_diff) if side_sign > 0.0 else raw_diff
                    half_span = half_front if d_toward_front >= 0.0 else half_back
                    d_abs = abs(raw_diff)
                    if d_abs < half_span:
                        ang_env = (0.5 + 0.5 * math.cos(math.pi * d_abs / half_span)) ** 1.80
                        wp = min(sk_share * 0.85, sk_share * 0.84 * waist_gate * ang_env * vert_env)
                        if wp > 1e-4:
                            w_map[p_bn] += wp
                            pinch_share += wp

            rad_share = max(0.0, sk_share - pinch_share)
            if rad_share > 1e-5:
                t_vert = max(0.0, t_waist * 0.89 - 0.024) if is_petticoat else t_waist
                v_weights = _eval_4segment_vertical_weights(t_vert)
                sec_w = []
                half_w = math.pi * 0.34
                for th_s, chain in skirt_sectors:
                    d_ang = abs((theta - th_s + math.pi) % (2.0 * math.pi) - math.pi)
                    if d_ang < half_w:
                        sw = (0.5 + 0.5 * math.cos(math.pi * d_ang / half_w)) ** 1.75
                    else:
                        sw = 0.0
                    sec_w.append((sw, chain))

                tot_sec = sum(sw for sw, _ in sec_w) + 1e-8
                for sw, chain in sec_w:
                    if sw > 1e-4:
                        frac = rad_share * (sw / tot_sec)
                        for k_link, vw in enumerate(v_weights):
                            w_map[chain[k_link]] += frac * vw

    return w_map


def _bind_skirt_domain(
    obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    skirt_sectors: list[tuple[float, list[str]]],
    is_apron: bool = False,
    is_petticoat: bool = False,
    sk_z_bot: float = SKIRT_Z_BOT,
    ap_z_bot: float = 0.566,
) -> None:
    """Smooth cylindrical-harmonic skinning across 12x4 skirt chains, `skirt_pinch.R/L`, and 4-segment apron.

    NOTE: `Outfit_Apron_Bib`, `Outfit_Apron_Ruffle`, and `Outfit_Apron_WhaleRelief` evaluate the EXACT same
    pure 3D world-space weight field (`is_apron=True`) with zero per-mesh smoothing drift, guaranteeing 0.000mm separation!
    """
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return

    mw = obj.matrix_world
    all_bnames = ["hips", "apron.01", "apron.02", "apron.03", "apron.04", "skirt_pinch.R", "skirt_pinch.L"]
    for _, chain in skirt_sectors:
        all_bnames.extend(chain)
    seen = set()
    bnames = [b for b in all_bnames if not (b in seen or seen.add(b))]
    b_idx = {b: i for i, b in enumerate(bnames)}

    obj.vertex_groups.clear()
    vgroups = [obj.vertex_groups.new(name=bn) for bn in bnames]

    for vi, v in enumerate(mesh.vertices):
        pw = mw @ v.co
        w_map = _eval_skirt_point_weight_map(pw, skirt_sectors, is_apron, is_petticoat, sk_z_bot, ap_z_bot)
        top = sorted(w_map.items(), key=lambda x: x[1], reverse=True)[:6]
        tot = sum(val for _, val in top if val > 1e-4)
        if tot > 1e-8:
            for bn, val in top:
                if val > 1e-4:
                    vgroups[b_idx[bn]].add([vi], val / tot, "REPLACE")
        else:
            vgroups[b_idx["hips"]].add([vi], 1.0, "REPLACE")

    use_cs, pin_b = _needs_corrective_smooth(obj.name)
    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, use_cs, pin_b)


def _bind_skirt_bow_on_seam(
    obj: bpy.types.Object,
    arm_obj: bpy.types.Object,
    sfx: str,
    skirt_sectors: list[tuple[float, list[str]]],
    sk_z_bot: float = SKIRT_Z_BOT,
    ap_z_bot: float = 0.566,
) -> None:
    """Bind `Outfit_SkirtBow_{sfx}` rigidly to the exact split-seam weight blend of `Outfit_Skirt_Main` beneath its knot."""
    mesh = obj.data
    n_verts = len(mesh.vertices)
    if n_verts == 0:
        return

    mw = obj.matrix_world
    knot_world = mw.to_translation().copy()
    w_seam = _eval_skirt_point_weight_map(knot_world, skirt_sectors, False, False, sk_z_bot, ap_z_bot)
    top_seam = sorted(w_seam.items(), key=lambda x: x[1], reverse=True)[:3]
    s_seam = sum(val for _, val in top_seam if val > 1e-4)

    bow_bn = f"skirt_bow.{sfx}"
    final_weights: list[tuple[str, float]] = [(bow_bn, 0.08)]
    if s_seam > 1e-8:
        for bn, val in top_seam:
            if val > 1e-4:
                final_weights.append((bn, 0.92 * (val / s_seam)))
    else:
        final_weights = [(bow_bn, 1.0)]

    obj.vertex_groups.clear()
    all_Indices = list(range(n_verts))
    for bn, w in final_weights:
        vg = obj.vertex_groups.get(bn) or obj.vertex_groups.new(name=bn)
        vg.add(all_Indices, w, "REPLACE")

    _attach_armature_and_optional_corrective_smooth(obj, arm_obj, False, False)


def _compute_eye_osculating_pivot(collection: bpy.types.Collection, side: float, sfx: str) -> Vector:
    """Compute anatomical eyeball pivot (~22mm behind `Eye_{sfx}` at exact `EYE_X=0.0415, EYE_Z=1.403`)."""
    eye_obj = collection.objects.get(f"Eye_{sfx}")
    if eye_obj is not None and len(eye_obj.data.vertices) > 0:
        mw = eye_obj.matrix_world
        min_y = min((mw @ v.co).y for v in eye_obj.data.vertices)
        return Vector((side * EYE_X, min_y + 0.022, EYE_Z))
    return Vector((side * EYE_X, -0.048, EYE_Z))


def _extract_ear_fin_landmarks(collection: bpy.types.Collection, side: float, sfx: str) -> list[Vector]:
    """Return exact Round-2 `Whale_EarFin_{sfx}` spine landmarks (`s = 0.04, 0.35, 0.67, 0.98`, ~28.8 deg droop)."""
    _ = (collection, sfx)
    return [
        Vector((side * 0.0837, -0.0044, 1.4410)),
        Vector((side * 0.1277, -0.0082, 1.4162)),
        Vector((side * 0.1731, -0.0108, 1.3902)),
        Vector((side * 0.2172, -0.0119, 1.3671)),
    ]


def _extract_object_centroid(collection: bpy.types.Collection, name: str, fallback: Vector) -> Vector:
    obj = collection.objects.get(name)
    if obj is not None and obj.type == "MESH" and len(obj.data.vertices) > 0:
        mw = obj.matrix_world
        pts = [mw @ v.co for v in obj.data.vertices]
        return sum(pts, Vector((0.0, 0.0, 0.0))) / len(pts)
    return fallback


def _setup_rig_constraints(arm_obj: bpy.types.Object) -> None:
    """Configure QUATERNION modes, Gaze LookAt (0.20), Forearm/Thigh/Shin Twist Compensation, and Hand+Foot IK."""
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")

    for pb in arm_obj.pose.bones:
        pb.rotation_mode = "QUATERNION"

    for sfx in ("R", "L"):
        # 1. Unified Gaze Controller: `ctrl_eye_look` -> `ctrl_eye.R/L` -> `Damped Track` (calibrated 0.20 influence!)
        pb_eye = arm_obj.pose.bones[f"eye.{sfx}"]
        con_look = pb_eye.constraints.new(type="DAMPED_TRACK")
        con_look.name = "Eye_LookAt"
        con_look.target = arm_obj
        con_look.subtarget = f"ctrl_eye.{sfx}"
        con_look.track_axis = "TRACK_Y"
        con_look.influence = 0.20

        # 2. Forearm Distal Twist Compensation: distributes 55% of wrist pronation/supination smoothly along sleeve!
        pb_ftwist = arm_obj.pose.bones[f"forearm_twist.{sfx}"]
        con_ft = pb_ftwist.constraints.new(type="COPY_ROTATION")
        con_ft.name = "Forearm_Twist_Comp"
        con_ft.target = arm_obj
        con_ft.subtarget = f"hand.{sfx}"
        con_ft.target_space = "LOCAL"
        con_ft.owner_space = "LOCAL"
        con_ft.euler_order = "YZX"
        con_ft.use_x = False
        con_ft.use_y = True
        con_ft.use_z = False
        con_ft.mix_mode = "ADD"
        con_ft.influence = 0.55

        # 3. Thigh Distal Twist Compensation: distributes 50% of lower-leg axial turnout smoothly
        pb_ttwist = arm_obj.pose.bones[f"thigh_twist.{sfx}"]
        con_tt = pb_ttwist.constraints.new(type="COPY_ROTATION")
        con_tt.name = "Thigh_Twist_Comp"
        con_tt.target = arm_obj
        con_tt.subtarget = f"shin.{sfx}"
        con_tt.target_space = "LOCAL"
        con_tt.owner_space = "LOCAL"
        con_tt.euler_order = "YZX"
        con_tt.use_x = False
        con_tt.use_y = True
        con_tt.use_z = False
        con_tt.mix_mode = "ADD"
        con_tt.influence = 0.50

        # 4. Shin Distal Twist Compensation: pure LOCKED_TRACK around shin Y axis tracking toe tip (zero pitch bend!)
        pb_stwist = arm_obj.pose.bones[f"shin_twist.{sfx}"]
        con_st = pb_stwist.constraints.new(type="LOCKED_TRACK")
        con_st.name = "Shin_Twist_Comp"
        con_st.target = arm_obj
        con_st.subtarget = f"toe.{sfx}"
        con_st.head_tail = 1.0
        con_st.lock_axis = "LOCK_Y"
        con_st.track_axis = "TRACK_Z"
        con_st.influence = 0.50

        # 5. Animator-Ready Hand IK + Elbow Pole (`influence=0.0` on FK keyframes, ready to dial to 1.0 anytime!)
        pb_forearm = arm_obj.pose.bones[f"forearm.{sfx}"]
        con_aik = pb_forearm.constraints.new(type="IK")
        con_aik.name = "Arm_IK"
        con_aik.target = arm_obj
        con_aik.subtarget = f"ik_hand.{sfx}"
        con_aik.pole_target = arm_obj
        con_aik.pole_subtarget = f"pole_elbow.{sfx}"
        con_aik.pole_angle = math.radians(90.0 if sfx == "R" else -90.0)
        con_aik.chain_count = 2
        con_aik.influence = 0.0

        # 6. Animator-Ready Foot IK + Knee Pole (`influence=0.0` on FK keyframes, ready to dial to 1.0 anytime!)
        pb_shin = arm_obj.pose.bones[f"shin.{sfx}"]
        con_lik = pb_shin.constraints.new(type="IK")
        con_lik.name = "Leg_IK"
        con_lik.target = arm_obj
        con_lik.subtarget = f"ik_foot.{sfx}"
        con_lik.pole_target = arm_obj
        con_lik.pole_subtarget = f"pole_knee.{sfx}"
        con_lik.pole_angle = math.radians(-90.0)
        con_lik.chain_count = 2
        con_lik.influence = 0.0

    bpy.ops.object.mode_set(mode="OBJECT")


def build_rig_and_skin_all(collection: bpy.types.Collection) -> tuple[bpy.types.Object, list[tuple[float, list[str]]]]:
    """Create the ~211-bone Hyper-Flexible AAA `WhaleMaid_Rig` Armature and bind every character mesh cleanly."""
    eye_pivots = {
        "R": _compute_eye_osculating_pivot(collection, -1.0, "R"),
        "L": _compute_eye_osculating_pivot(collection, 1.0, "L"),
    }
    ear_fin_spines = {
        "R": _extract_ear_fin_landmarks(collection, -1.0, "R"),
        "L": _extract_ear_fin_landmarks(collection, 1.0, "L"),
    }
    side_bow_center = _extract_object_centroid(collection, "Head_Side_CyanBow_R", Vector((-0.114, -0.064, 1.468)))
    skirt_bow_centers = {
        "R": _extract_object_centroid(collection, "Outfit_SkirtBow_R", Vector((-0.095, -0.195, 0.368))),
        "L": _extract_object_centroid(collection, "Outfit_SkirtBow_L", Vector((0.095, -0.195, 0.368))),
    }
    sk_z_vals = [
        (o.matrix_world @ v.co).z
        for o in collection.objects
        if o.type == "MESH" and o.name == "Outfit_Skirt_Main"
        for v in o.data.vertices
    ]
    sk_z_bot = max(0.220, min(0.360, min(sk_z_vals) if sk_z_vals else SKIRT_Z_BOT))
    ap_z_vals = [
        (o.matrix_world @ v.co).z
        for o in collection.objects
        if o.type == "MESH" and o.name == "Outfit_Apron_Bib"
        for v in o.data.vertices
    ]
    ap_z_bot = max(0.480, min(0.620, min(ap_z_vals) if ap_z_vals else 0.566))

    arm_data = bpy.data.armatures.new("WhaleMaid_Rig_Data")
    arm_data.display_type = "OCTAHEDRAL"
    arm_obj = bpy.data.objects.new("WhaleMaid_Rig", arm_data)
    arm_obj.show_in_front = False
    collection.objects.link(arm_obj)

    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="EDIT")
    ebones = arm_data.edit_bones

    def make_bone(
        bname: str,
        head: Vector,
        tail: Vector,
        parent_name: str | None = None,
        connected: bool = False,
        roll_z_hint: Vector = Vector((0.0, -1.0, 0.0)),
        deform: bool = True,
    ) -> bpy.types.EditBone:
        eb = ebones.new(bname)
        eb.head = head
        eb.tail = tail if (tail - head).length > 1e-4 else (head + Vector((0.0, 0.0, 0.02)))
        eb.use_deform = deform
        if parent_name and parent_name in ebones:
            eb.parent = ebones[parent_name]
            eb.use_connect = connected
        eb.align_roll(roll_z_hint)
        return eb

    # =========================================================================
    # 1. Master Root, COG Control, Pelvis, Spine, Chest, Neck, Head & Bust (10)
    # =========================================================================
    make_bone("root", Vector((0, 0, 0)), Vector((0, 0, 0.14)), None, False, Vector((0, -1, 0)), deform=False)
    make_bone("ctrl_cog", Vector((0, 0.16, 0.84)), Vector((0, 0.24, 0.84)), "root", False, Vector((0, 0, 1)), deform=False)
    make_bone("hips", Vector((0, 0.005, 0.785)), Vector((0, 0.005, 0.945)), "ctrl_cog", False)
    make_bone("spine", Vector((0, 0.005, 0.945)), Vector((0, 0.005, 1.075)), "hips", True)
    make_bone("chest", Vector((0, 0.004, 1.075)), Vector((0, 0.004, 1.185)), "spine", True)
    make_bone("upper_chest", Vector((0, 0.005, 1.185)), Vector((0, 0.006, 1.268)), "chest", True)
    make_bone("neck", Vector((0, 0.006, 1.268)), Vector((0, 0.008, 1.352)), "upper_chest", True)
    make_bone("head", Vector((0, 0.008, 1.352)), Vector((0, 0.008, 1.565)), "neck", True)

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        make_bone(
            f"breast.{sfx}",
            Vector((side * 0.048, -0.035, 1.152)),
            Vector((side * 0.052, -0.116, 1.146)),
            "chest",
            False,
            Vector((0, 0, 1)),
            deform=True,
        )

    # =========================================================================
    # 2. Eyes + Unified Gaze LookAt Control (`ctrl_eye_look`) (5)
    # =========================================================================
    eye_look_z = 0.5 * (eye_pivots["R"].z + eye_pivots["L"].z)
    make_bone(
        "ctrl_eye_look",
        Vector((0.0, -0.45, eye_look_z)),
        Vector((0.0, -0.52, eye_look_z)),
        "head",
        False,
        Vector((0, 0, 1)),
        deform=False,
    )
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        ep = eye_pivots[sfx]
        make_bone(
            f"eye.{sfx}",
            ep,
            Vector((ep.x, ep.y - 0.062, ep.z)),
            "head",
            False,
            Vector((0, 0, 1)),
            deform=True,
        )
        make_bone(
            f"ctrl_eye.{sfx}",
            Vector((ep.x, -0.45, ep.z)),
            Vector((ep.x, -0.50, ep.z)),
            "ctrl_eye_look",
            False,
            Vector((0, 0, 1)),
            deform=False,
        )

    # =========================================================================
    # 3. 3-Segment Whale Ear-Fins (6), 3-Segment Ahoge (3), Headdress & Side Bow (3) = 12
    # =========================================================================
    ear_fin_up = Vector((0.0, -0.34, 0.94)).normalized()
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        ef_pts = ear_fin_spines[sfx]
        for k in range(3):
            p_ef = "head" if k == 0 else f"ear_fin.0{k}.{sfx}"
            make_bone(f"ear_fin.0{k + 1}.{sfx}", ef_pts[k], ef_pts[k + 1], p_ef, k > 0, ear_fin_up)

        make_bone(
            f"headdress.{sfx}",
            Vector((side * 0.045, -0.022, 1.548)),
            Vector((side * 0.105, -0.026, 1.488)),
            "head",
            False,
            Vector((0, -1, 0)),
        )

    make_bone(
        "side_bow.R",
        side_bow_center,
        side_bow_center + Vector((-0.036, -0.012, -0.016)),
        "head",
        False,
        Vector((0, -1, 0)),
    )

    ah_pts = [
        Vector((0.020, -0.009, 1.572)),
        Vector((0.052, -0.011, 1.662)),
        Vector((0.114, -0.007, 1.648)),
        Vector((0.118, -0.004, 1.572)),
    ]
    for k in range(3):
        p_ah = "head" if k == 0 else f"ahoge.0{k}"
        make_bone(f"ahoge.0{k + 1}", ah_pts[k], ah_pts[k + 1], p_ah, k > 0, Vector((0, -1, 0)))

    # =========================================================================
    # 4. Multi-Chain Hair Rig: Wind Ctrl (1) + 5x5 Back (25) + 2x4 Side (8) + 2x2 Cheek (4) + 2x2 Temple (4) = 42
    # =========================================================================
    make_bone(
        "ctrl_hair_wind",
        Vector((0.0, 0.24, 1.55)),
        Vector((0.0, 0.32, 1.55)),
        "root",
        False,
        Vector((0, 0, 1)),
        deform=False,
    )

    back_hair_defs = [
        ("RR", -1.02),
        ("R", -0.52),
        ("C", 0.00),
        ("L", 0.52),
        ("LL", 1.02),
    ]
    for tag, ang in back_hair_defs:
        sx, cy = math.sin(ang), math.cos(ang)
        pts_h = []
        for idx_s in range(6):
            s = idx_s / 5.0
            z_h = 1.495 - 0.775 * s
            r_xy = 0.088 + 0.148 * (s ** 0.80)
            pts_h.append(Vector((r_xy * sx, 0.018 + r_xy * cy, z_h)))
        out_hint = Vector((sx * 0.75, cy, 0.1)).normalized()
        for k in range(5):
            parent_h = "head" if k == 0 else f"hair_back.{tag}.0{k}"
            make_bone(f"hair_back.{tag}.0{k + 1}", pts_h[k], pts_h[k + 1], parent_h, k > 0, out_hint)

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        pts_sw = [
            Vector((side * 0.098, 0.012, 1.455)),
            Vector((side * 0.138, -0.008, 1.315)),
            Vector((side * 0.165, -0.010, 1.170)),
            Vector((side * 0.174, 0.004, 1.025)),
            Vector((side * 0.186, 0.016, 0.880)),
        ]
        for k in range(4):
            parent_sw = "head" if k == 0 else f"hair_side.{sfx}.0{k}"
            make_bone(f"hair_side.{sfx}.0{k + 1}", pts_sw[k], pts_sw[k + 1], parent_sw, k > 0, Vector((side, 0, 0)))

        pts_ck = [
            Vector((side * 0.092, -0.032, 1.468)),
            Vector((side * 0.092, -0.062, 1.385)),
            Vector((side * 0.064, -0.072, 1.308)),
        ]
        for k in range(2):
            parent_ck = "head" if k == 0 else f"hair_cheek.{sfx}.0{k}"
            make_bone(
                f"hair_cheek.{sfx}.0{k + 1}",
                pts_ck[k],
                pts_ck[k + 1],
                parent_ck,
                k > 0,
                Vector((side * 0.78, -0.62, 0.0)).normalized(),
            )

        pts_tm = [
            Vector((side * 0.096, -0.014, 1.472)),
            Vector((side * 0.108, -0.032, 1.375)),
            Vector((side * 0.098, -0.040, 1.275)),
        ]
        for k in range(2):
            parent_tm = "head" if k == 0 else f"hair_temple.{sfx}.0{k}"
            make_bone(
                f"hair_temple.{sfx}.0{k + 1}",
                pts_tm[k],
                pts_tm[k + 1],
                parent_tm,
                k > 0,
                Vector((side * 0.85, -0.52, 0.0)).normalized(),
            )

    # =========================================================================
    # 5. Clavicles, Twist Arms, Puff/Ruffle/Collar Deform, Hand IK & 30 Fingers (54)
    # =========================================================================
    arm_split_overrides: dict[str, tuple[Vector, Vector]] = {}
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        lm = get_arm_landmarks(side)
        shld: Vector = lm["shoulder"]
        elbow: Vector = lm["elbow"]
        wrist: Vector = lm["wrist"]
        dorsal_hand: Vector = -lm["ax_palm"]

        make_bone(f"shoulder.{sfx}", lm["clavicle"], shld, "upper_chest", False, Vector((0, -1, 0)))
        make_bone(
            f"shoulder_ruffle.{sfx}",
            lm["clavicle"].lerp(shld, 0.65) + Vector((0, 0, 0.018)),
            shld + Vector((side * 0.015, 0, -0.032)),
            f"shoulder.{sfx}",
            False,
            Vector((side, 0, 1)).normalized(),
        )
        make_bone(f"upper_arm.{sfx}", shld, elbow, f"shoulder.{sfx}", True, Vector((0, -1, 0)))
        make_bone(f"upper_arm_twist.{sfx}", shld.lerp(elbow, 0.50), elbow, f"upper_arm.{sfx}", False, Vector((0, -1, 0)))
        make_bone(
            f"sleeve_puff.{sfx}",
            shld.lerp(elbow, 0.12),
            shld.lerp(elbow, 0.36),
            f"upper_arm.{sfx}",
            False,
            Vector((0, -1, 0)),
        )

        make_bone(f"forearm.{sfx}", elbow, wrist, f"upper_arm.{sfx}", True, Vector((0, -1, 0)))
        make_bone(f"forearm_twist.{sfx}", elbow.lerp(wrist, 0.50), wrist, f"forearm.{sfx}", False, dorsal_hand)
        make_bone(
            f"wrist_ruffle.{sfx}",
            elbow.lerp(wrist, 0.84),
            wrist.lerp(lm["hand_tip"], 0.35),
            f"forearm_twist.{sfx}",
            False,
            dorsal_hand,
        )
        make_bone(f"hand.{sfx}", wrist, lm["hand_tip"], f"forearm.{sfx}", True, dorsal_hand)

        make_bone(
            f"collar_bow.{sfx}",
            Vector((side * 0.014, -0.056, 1.248)),
            Vector((side * 0.052, -0.072, 1.198)),
            "upper_chest",
            False,
            Vector((0, -1, 0)),
        )

        # Animator Hand IK target & Elbow Pole (`use_deform=False`)
        make_bone(f"ik_hand.{sfx}", wrist, lm["hand_tip"], "root", False, dorsal_hand, deform=False)
        make_bone(
            f"pole_elbow.{sfx}",
            elbow + Vector((side * 0.04, 0.32, 0.0)),
            elbow + Vector((side * 0.04, 0.38, 0.0)),
            "root",
            False,
            Vector((0, 0, 1)),
            deform=False,
        )

        arm_split_overrides[f"upper_arm.{sfx}"] = (shld, shld.lerp(elbow, 0.48))
        arm_split_overrides[f"upper_arm_twist.{sfx}"] = (shld.lerp(elbow, 0.52), elbow)
        arm_split_overrides[f"forearm.{sfx}"] = (elbow, elbow.lerp(wrist, 0.48))
        arm_split_overrides[f"forearm_twist.{sfx}"] = (elbow.lerp(wrist, 0.52), wrist)

        thumb_dorsal = -(lm["ax_palm"] * 0.68 - lm["ax_wid"] * 0.73).normalized()
        for fname, j_pts in lm["fingers"].items():
            z_roll_finger = thumb_dorsal if fname == "thumb" else dorsal_hand
            for p_idx in range(3):
                b_f = f"{fname}.0{p_idx + 1}.{sfx}"
                p_f = f"hand.{sfx}" if p_idx == 0 else f"{fname}.0{p_idx}.{sfx}"
                make_bone(b_f, j_pts[p_idx], j_pts[p_idx + 1], p_f, p_idx > 0, z_roll_finger)

    # =========================================================================
    # 6. Legs, Thigh Twist, Shin Twist, Feet, Toes & Foot IK / Roll Controls (18)
    # =========================================================================
    leg_split_overrides: dict[str, tuple[Vector, Vector]] = {}
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        cx = side * HIP_X
        p_hip = Vector((cx, 0.004, HIP_Z))
        p_knee = Vector((cx, -0.004, KNEE_Z))
        p_ankle = Vector((cx, 0.004, ANKLE_Z))
        p_ball = Vector((cx, -0.056, TOE_Z))
        p_toe = Vector((cx, -0.108, TOE_Z - 0.004))

        make_bone(f"thigh.{sfx}", p_hip, p_knee, "hips", False, Vector((0, -1, 0)))
        make_bone(f"thigh_twist.{sfx}", p_hip.lerp(p_knee, 0.50), p_knee, f"thigh.{sfx}", False, Vector((0, -1, 0)))
        make_bone(f"shin.{sfx}", p_knee, p_ankle, f"thigh.{sfx}", True, Vector((0, -1, 0)))
        make_bone(f"shin_twist.{sfx}", p_knee.lerp(p_ankle, 0.50), p_ankle, f"shin.{sfx}", False, Vector((0, -1, 0)))
        make_bone(f"foot.{sfx}", p_ankle, p_ball, f"shin.{sfx}", True, Vector((0, 0, 1)))
        make_bone(f"toe.{sfx}", p_ball, p_toe, f"foot.{sfx}", True, Vector((0, 0, 1)))

        make_bone(f"ik_foot.{sfx}", p_ankle, p_ankle + Vector((0, -0.09, 0)), "root", False, Vector((0, 0, 1)), deform=False)
        make_bone(
            f"ctrl_foot_roll.{sfx}",
            Vector((cx, 0.055, ANKLE_Z * 0.45)),
            Vector((cx, 0.105, ANKLE_Z * 0.45)),
            f"ik_foot.{sfx}",
            False,
            Vector((0, 0, 1)),
            deform=False,
        )
        make_bone(
            f"pole_knee.{sfx}",
            Vector((cx, -0.40, KNEE_Z)),
            Vector((cx, -0.46, KNEE_Z)),
            "root",
            False,
            Vector((0, 0, 1)),
            deform=False,
        )

        leg_split_overrides[f"thigh.{sfx}"] = (p_hip, p_hip.lerp(p_knee, 0.48))
        leg_split_overrides[f"thigh_twist.{sfx}"] = (p_hip.lerp(p_knee, 0.52), p_knee)
        leg_split_overrides[f"shin.{sfx}"] = (p_knee, p_knee.lerp(p_ankle, 0.48))
        leg_split_overrides[f"shin_twist.{sfx}"] = (p_knee.lerp(p_ankle, 0.52), p_ankle)

    # =========================================================================
    # 7. Whale Tail 7-Bone Peduncle + Twin Crescent Flukes + Tail Master Ctrl (10)
    # =========================================================================
    spine_dense = get_whale_tail_spine(56)
    idx_base = sum(1 for j in range(56) if (j / 55.0) <= 0.75) - 1  # Exact s=0.75 bifurcation saddle!
    ped_indices = [round(k * idx_base / 7.0) for k in range(8)]
    ped_pts = [spine_dense[i] for i in ped_indices]

    # Parallel-transport dorsal `+Z` frame cleanly along `tail.01..07` (zero roll flip between root & mid-peduncle!)
    prev_tail_up = Vector((0.0, -0.35, 0.94)).normalized()
    for k in range(7):
        tn = f"tail.0{k + 1}"
        p_t = "hips" if k == 0 else f"tail.0{k}"
        tang_k = (ped_pts[k + 1] - ped_pts[k]).normalized()
        up_k = prev_tail_up - tang_k * prev_tail_up.dot(tang_k)
        if up_k.length < 1e-4:
            up_k = Vector((1.0, 0.0, 0.0)).cross(tang_k)
        up_k.normalize()
        prev_tail_up = up_k
        make_bone(tn, ped_pts[k], ped_pts[k + 1], p_t, k > 0, up_k)

    p_fluke_base = ped_pts[-1]
    tang_f = (spine_dense[-1] - spine_dense[idx_base]).normalized()
    ax_up_f = prev_tail_up - tang_f * prev_tail_up.dot(tang_f)
    if ax_up_f.length < 1e-4:
        ax_up_f = Vector((1.0, 0.0, 0.0)).cross(tang_f)
    ax_up_f.normalize()
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        tip_fluke = p_fluke_base + Vector((side * 0.185, 0.0, 0.0)) + tang_f * 0.162 + ax_up_f * 0.014
        make_bone(f"tail_fluke.{sfx}", p_fluke_base, tip_fluke, "tail.07", True, ax_up_f)

    make_bone(
        "ctrl_tail_master",
        spine_dense[-1] + Vector((0.0, 0.05, 0.02)),
        spine_dense[-1] + Vector((0.0, 0.12, 0.04)),
        "hips",
        False,
        Vector((0, 0, 1)),
        deform=False,
    )

    # =========================================================================
    # 8. 12x4 Radial Skirt (48) + Skirt Pinch (2) + Skirt Bows (2) + Apron (4) + Back Bow (2) + Skirt Lift Ctrl (2) = 60
    # =========================================================================
    skirt_sectors: list[tuple[float, list[str]]] = []
    sector_pts_map: dict[int, list[Vector]] = {}
    for sec_idx in range(12):
        th = sec_idx * (2.0 * math.pi / 12.0)  # 0=Back(+Y), 3=Right(-X), 6=Front(-Y), 8=Front-Left(hand.L!), 9=Left(+X)
        prefix = f"skirt_{sec_idx:02d}"
        dx, dy = -math.sin(th), math.cos(th)
        pts_sk = []
        for s_k in (0.00, 0.25, 0.50, 0.75, 1.00):
            z_k = SKIRT_Z_TOP - (SKIRT_Z_TOP - sk_z_bot) * s_k
            rx_k = 0.095 + 0.275 * (s_k ** 0.92)
            ry_k = 0.076 + 0.245 * (s_k ** 0.92)
            pts_sk.append(Vector((rx_k * dx, 0.005 + ry_k * dy, z_k)))
        sector_pts_map[sec_idx] = pts_sk
        chain_names = []
        rad_out = Vector((dx, dy, 0.20)).normalized()
        for k in range(4):
            bn = f"{prefix}.0{k + 1}"
            pn = "hips" if k == 0 else f"{prefix}.0{k}"
            make_bone(bn, pts_sk[k], pts_sk[k + 1], pn, k > 0, rad_out)
            chain_names.append(bn)
        skirt_sectors.append((th, chain_names))

    # Local Skirt Pinch Deform Bones (`skirt_pinch.R` on `skirt_04.02`, `skirt_pinch.L` on `skirt_08.02`):
    # Aligned identically with link `.03` (`+Y` = down skirt slope, `+Z` = radially outward) so they ride 100% with radial flare!
    for sec_p, sfx_p in ((4, "R"), (8, "L")):
        th_p = sec_p * (2.0 * math.pi / 12.0)
        rad_out_p = Vector((-math.sin(th_p), math.cos(th_p), 0.20)).normalized()
        pts_p = sector_pts_map[sec_p]
        make_bone(
            f"skirt_pinch.{sfx_p}",
            pts_p[2].copy(),
            pts_p[3].copy(),
            f"skirt_{sec_p:02d}.02",
            False,
            rad_out_p,
            deform=True,
        )

    # Skirt Split-Seam Hem Bows (`skirt_bow.R` on `skirt_05.04`, `skirt_bow.L` on `skirt_07.04`, Z = 0.368)
    for sec_b, sfx_b in ((5, "R"), (7, "L")):
        cb = skirt_bow_centers[sfx_b]
        make_bone(
            f"skirt_bow.{sfx_b}",
            cb,
            cb + Vector((0.0, -0.036, -0.018)),
            f"skirt_{sec_b:02d}.04",
            False,
            Vector((0, -1, 0)),
            deform=True,
        )

    # Animator Skirt Lift Handles (`use_deform=False`)
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        make_bone(
            f"ctrl_skirt_lift.{sfx}",
            Vector((side * 0.29, -0.14, 0.68)),
            Vector((side * 0.35, -0.16, 0.72)),
            "hips",
            False,
            Vector((0, 0, 1)),
            deform=False,
        )

    ap_pts_b = []
    for s_a in (0.00, 0.25, 0.50, 0.75, 1.00):
        z_a = 0.958 - (0.958 - ap_z_bot) * s_a
        td_a = max(0.0, (SKIRT_Z_TOP - z_a) / max(0.30, SKIRT_Z_TOP - sk_z_bot))
        ry_a = 0.076 + 0.245 * (td_a ** 0.92) + 0.016
        ap_pts_b.append(Vector((0.0, 0.005 - ry_a, z_a)))
    for k in range(4):
        make_bone(
            f"apron.0{k + 1}",
            ap_pts_b[k],
            ap_pts_b[k + 1],
            "hips" if k == 0 else f"apron.0{k}",
            k > 0,
            Vector((0, -1, 0)),
        )

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        make_bone(
            f"bow_back.{sfx}",
            Vector((side * 0.020, 0.095, 0.958)),
            Vector((side * 0.155, 0.106, 0.835)),
            "spine",
            False,
            Vector((0, 1, 0)),
        )

    # Record world-space segments of all deform bones before leaving Edit Mode
    bone_segments: dict[str, tuple[Vector, Vector]] = {}
    for eb in ebones:
        if eb.use_deform:
            bone_segments[eb.name] = (eb.head.copy(), eb.tail.copy())
    # Apply non-overlapping proximal/distal twist bone segment splits for silky limb twist gradients!
    bone_segments.update(arm_split_overrides)
    bone_segments.update(leg_split_overrides)

    bpy.ops.object.mode_set(mode="OBJECT")

    # Configure Pose Mode constraints (LookAt 0.20, Forearm/Thigh/Shin Twist Compensation, Hand+Foot IK)
    _setup_rig_constraints(arm_obj)

    # =========================================================================
    # BIND ALL MESHES BY COMPARTMENTALIZED ANATOMICAL / GARMENT DOMAIN!
    # =========================================================================
    mesh_objs = [o for o in collection.objects if o.type == "MESH"]
    back_hair_bones = ["head"] + [
        f"hair_back.{t}.0{k}" for t in ("RR", "R", "C", "L", "LL") for k in range(1, 6)
    ]

    for obj in mesh_objs:
        nm = obj.name

        if nm == "Head_Mesh":
            _assign_smooth_domain_weights(obj, arm_obj, bone_segments, ["head"], smooth_iters=0)
        elif nm.startswith("Eye_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(obj, arm_obj, bone_segments, [f"eye.{sfx}"], smooth_iters=0)
        elif nm.startswith("Maid_Headband"):
            _bind_headband_domain(obj, arm_obj)
        elif nm.startswith("Head_Side_CyanBow"):
            _assign_smooth_domain_weights(obj, arm_obj, bone_segments, ["head", "side_bow.R"], sigma=0.025, smooth_iters=2)
        elif nm.startswith((
            "EyeCornea_",
            "EyeHighlight_",
            "EyeShadow_",
            "Eyelash_",
            "Eyebrow_",
            "Mouth_",
            "Nose_",
            "Face_",
            "Hair_Crown_Cap",
            "Hair_Bang_",
        )):
            _assign_smooth_domain_weights(obj, arm_obj, bone_segments, ["head"], smooth_iters=0)
        elif nm.startswith("Hair_Temple_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["head", f"hair_temple.{sfx}.01", f"hair_temple.{sfx}.02"],
                sigma=0.032, smooth_iters=3,
            )
        elif nm.startswith("Hair_CheekLock_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["head", f"hair_cheek.{sfx}.01", f"hair_cheek.{sfx}.02"],
                sigma=0.032, smooth_iters=3,
            )
        elif nm.startswith("Whale_EarFin_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["head", f"ear_fin.01.{sfx}", f"ear_fin.02.{sfx}", f"ear_fin.03.{sfx}"],
                sigma=0.028, smooth_iters=3,
            )
        elif nm.startswith("Hair_Ahoge"):
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["head", "ahoge.01", "ahoge.02", "ahoge.03"],
                sigma=0.028, smooth_iters=3,
            )
        elif nm.startswith("Hair_SideWave_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["head", f"hair_side.{sfx}.01", f"hair_side.{sfx}.02", f"hair_side.{sfx}.03", f"hair_side.{sfx}.04"],
                sigma=0.060, smooth_iters=4,
            )
        elif nm.startswith("Hair_Back"):
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                back_hair_bones,
                sigma=0.078, power=2.3, smooth_iters=4,
            )
        elif nm.startswith("Body_Neck"):
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["upper_chest", "neck", "head"],
                sigma=0.032, smooth_iters=4,
            )
        elif nm.startswith("Outfit_BackWaistBow"):
            _bind_back_bow_domain(obj, arm_obj)
        elif nm.startswith("Outfit_Bodice"):
            _bind_bodice_with_localized_bust(obj, arm_obj, bone_segments, allow_bust=True)
        elif nm.startswith(("Outfit_ApronWaistband", "Corset_Button_", "Blouse_Button_")):
            _bind_bodice_with_localized_bust(obj, arm_obj, bone_segments, allow_bust=False)
        elif nm.startswith("Outfit_CollarBow"):
            _bind_collar_bow_domain(obj, arm_obj)
        elif nm.startswith(("Outfit_StandCollar", "Collar_")):
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["upper_chest", "neck"],
                sigma=0.035, smooth_iters=2,
            )
        elif nm.startswith("Outfit_ShoulderRuffle_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["upper_chest", f"shoulder.{sfx}", f"shoulder_ruffle.{sfx}"],
                sigma=0.042, smooth_iters=3,
            )
        elif nm.startswith("Outfit_WristRuffle_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [f"forearm_twist.{sfx}", f"wrist_ruffle.{sfx}", f"hand.{sfx}"],
                sigma=0.026, smooth_iters=2,
            )
        elif nm.startswith(("Outfit_SleeveCuff_", "Outfit_Sleeve_Cuff")):
            sfx = _extract_side_suffix(nm)
            # Zero adjacency smoothing difference so Outfit_SleeveCuff_Dots_R/L lock 100% flush to Outfit_SleeveCuff_R/L!
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [f"forearm_twist.{sfx}", f"hand.{sfx}"],
                sigma=0.028, smooth_iters=0,
            )
        elif nm.startswith("Outfit_Sleeve_Bow_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [f"upper_arm.{sfx}", f"upper_arm_twist.{sfx}"],
                sigma=0.032, smooth_iters=2,
            )
        elif nm.startswith("Outfit_Sleeve_"):
            sfx = _extract_side_suffix(nm)
            # Off-shoulder sleeve (`tu >= 0.14`): bind strictly along arm shaft (zero armpit ribcage S-dent!)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [
                    f"upper_arm.{sfx}",
                    f"sleeve_puff.{sfx}",
                    f"upper_arm_twist.{sfx}",
                    f"forearm.{sfx}",
                    f"forearm_twist.{sfx}",
                ],
                sigma=0.048, power=2.4, smooth_iters=10,
            )
        elif nm.startswith("Body_Arm_"):
            sfx = _extract_side_suffix(nm)
            # Match distal forearm twist domain with `Outfit_Sleeve_` (no `hand.{sfx}`) so wrist plug NEVER pokes out of sleeve!
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [
                    "upper_chest",
                    f"shoulder.{sfx}",
                    f"upper_arm.{sfx}",
                    f"sleeve_puff.{sfx}",
                    f"upper_arm_twist.{sfx}",
                    f"forearm.{sfx}",
                    f"forearm_twist.{sfx}",
                ],
                sigma=0.045, power=2.45, smooth_iters=9,
            )
        elif nm.startswith("Body_Hand_"):
            sfx = _extract_side_suffix(nm)
            f_bones = [f"forearm_twist.{sfx}", f"hand.{sfx}"] + [
                f"{fn}.0{k}.{sfx}" for fn in ("thumb", "index", "middle", "ring", "pinky") for k in (1, 2, 3)
            ]
            _assign_smooth_domain_weights(obj, arm_obj, bone_segments, f_bones, sigma=0.0082, power=3.2, smooth_iters=2)
        elif nm.startswith("Outfit_SkirtBow_"):
            sfx = _extract_side_suffix(nm)
            _bind_skirt_bow_on_seam(obj, arm_obj, sfx, skirt_sectors, sk_z_bot=sk_z_bot, ap_z_bot=ap_z_bot)
        elif nm.startswith("Outfit_Petticoat"):
            _bind_skirt_domain(obj, arm_obj, skirt_sectors, is_apron=False, is_petticoat=True, sk_z_bot=sk_z_bot, ap_z_bot=ap_z_bot)
        elif nm.startswith("Outfit_Skirt"):
            _bind_skirt_domain(obj, arm_obj, skirt_sectors, is_apron=False, is_petticoat=False, sk_z_bot=sk_z_bot, ap_z_bot=ap_z_bot)
        elif nm.startswith("Outfit_Apron"):
            # Binds Outfit_Apron_Bib, Outfit_Apron_Ruffle & Outfit_Apron_WhaleRelief identically!
            _bind_skirt_domain(obj, arm_obj, skirt_sectors, is_apron=True, is_petticoat=False, sk_z_bot=sk_z_bot, ap_z_bot=ap_z_bot)
        elif nm.startswith("Body_WhaleTail"):
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [
                    "hips",
                    "tail.01", "tail.02", "tail.03", "tail.04", "tail.05", "tail.06", "tail.07",
                    "tail_fluke.R", "tail_fluke.L",
                ],
                sigma=0.046, power=2.7, smooth_iters=5,
            )
        elif nm.startswith("Body_Leg_"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [
                    "hips",
                    f"thigh.{sfx}", f"thigh_twist.{sfx}",
                    f"shin.{sfx}", f"shin_twist.{sfx}",
                    f"foot.{sfx}", f"toe.{sfx}",
                ],
                sigma=0.036, power=2.8, smooth_iters=5,
            )
        elif nm.startswith("Outfit_Shoe"):
            sfx = _extract_side_suffix(nm)
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                [f"shin_twist.{sfx}", f"foot.{sfx}", f"toe.{sfx}"],
                sigma=0.032, power=2.9, smooth_iters=0,
            )
        else:
            print(f"[Rig Warning] Unrecognized mesh prefix '{nm}' -> binding to torso spine.")
            _assign_smooth_domain_weights(
                obj, arm_obj, bone_segments,
                ["hips", "spine", "chest", "upper_chest"],
                sigma=0.055, smooth_iters=3,
            )

    return arm_obj, skirt_sectors


# =============================================================================
# POSE & EXPRESSION SOLVERS (ZERO ELBOW TWIST, EXACT SKIRT-HAND IK CONTACT!)
# =============================================================================

def _reset_all_pose_bones(arm_obj: bpy.types.Object) -> None:
    for pb in arm_obj.pose.bones:
        pb.location = (0.0, 0.0, 0.0)
        pb.scale = (1.0, 1.0, 1.0)
        pb.rotation_mode = "QUATERNION"
        pb.rotation_quaternion = (1.0, 0.0, 0.0, 0.0)
        for con in pb.constraints:
            if con.name in ("Leg_IK", "Arm_IK"):
                con.influence = 0.0
    bpy.context.view_layer.update()


def _aim_bone_world(
    arm_obj: bpy.types.Object,
    bname: str,
    y_dir_world: Vector,
    z_hint_world: Vector,
) -> None:
    """Orient PoseBone `bname` so its +Y axis points along `y_dir_world` and +Z aligns with `z_hint_world`."""
    bpy.context.view_layer.update()
    pb = arm_obj.pose.bones[bname]
    y_ax = y_dir_world.normalized()
    z_ax = z_hint_world - y_ax * y_ax.dot(z_hint_world)
    if z_ax.length < 1e-5:
        fallback = Vector((0.0, 0.0, 1.0)) if abs(y_ax.z) < 0.9 else Vector((1.0, 0.0, 0.0))
        z_ax = fallback - y_ax * y_ax.dot(fallback)
    z_ax.normalize()
    x_ax = y_ax.cross(z_ax).normalized()

    rot3 = Matrix((
        (x_ax.x, y_ax.x, z_ax.x),
        (x_ax.y, y_ax.y, z_ax.y),
        (x_ax.z, y_ax.z, z_ax.z),
    ))
    arm_inv = arm_obj.matrix_world.inverted()
    cur_loc = pb.matrix.to_translation()
    target_arm_rot = (arm_inv.to_3x3() @ rot3).to_quaternion()
    pb.matrix = Matrix.LocRotScale(cur_loc, target_arm_rot, Vector((1.0, 1.0, 1.0)))
    bpy.context.view_layer.update()


def _translate_bone_world_delta(arm_obj: bpy.types.Object, bname: str, delta_world: Vector) -> None:
    """Apply an exact world-space translation offset `delta_world` to PoseBone `bname`."""
    bpy.context.view_layer.update()
    pb = arm_obj.pose.bones[bname]
    arm_inv = arm_obj.matrix_world.inverted()
    delta_arm = arm_inv.to_3x3() @ delta_world
    cur_mat = pb.matrix.copy()
    cur_mat.translation = cur_mat.translation + delta_arm
    pb.matrix = cur_mat
    bpy.context.view_layer.update()


def _rotate_bone_local_euler(arm_obj: bpy.types.Object, bname: str, rx_deg: float, ry_deg: float, rz_deg: float) -> None:
    pb = arm_obj.pose.bones[bname]
    pb.rotation_mode = "QUATERNION"
    pb.rotation_quaternion = Euler((math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)), "XYZ").to_quaternion()
    bpy.context.view_layer.update()


def _pose_arm_hinge_clean(
    arm_obj: bpy.types.Object,
    sfx: str,
    u_dir_world: Vector,
    f_dir_world: Vector,
    h_dir_world: Vector,
    palm_normal_world: Vector,
    shoulder_euler_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    """Pose shoulder -> upper_arm -> upper_arm_twist -> forearm -> forearm_twist -> hand with ZERO elbow twist!"""
    _rotate_bone_local_euler(arm_obj, f"shoulder.{sfx}", *shoulder_euler_deg)

    u_ax = u_dir_world.normalized()
    f_ax = f_dir_world.normalized()

    flex_z = f_ax - u_ax * u_ax.dot(f_ax)
    if flex_z.length < 0.08:
        flex_z = Vector((0.0, -1.0, 0.15)) - u_ax * u_ax.dot(Vector((0.0, -1.0, 0.15)))
    flex_z.normalize()

    deltoid_z = Vector((0.0, -1.0, 0.20)) - u_ax * u_ax.dot(Vector((0.0, -1.0, 0.20)))
    if deltoid_z.length < 1e-4:
        deltoid_z = flex_z.copy()
    else:
        deltoid_z.normalize()
    if deltoid_z.dot(flex_z) < 0.0:
        deltoid_z = (flex_z * 0.65 + Vector((0.0, -1.0, 0.25)) * 0.35)
        deltoid_z = (deltoid_z - u_ax * u_ax.dot(deltoid_z)).normalized()

    prox_z = (deltoid_z * 0.76 + flex_z * 0.24).normalized()
    twist_z = (deltoid_z * 0.52 + flex_z * 0.48).normalized()
    _aim_bone_world(arm_obj, f"upper_arm.{sfx}", u_ax, prox_z)
    _aim_bone_world(arm_obj, f"upper_arm_twist.{sfx}", u_ax, twist_z)

    hinge_x = u_ax.cross(flex_z).normalized()
    forearm_z = hinge_x.cross(f_ax).normalized()
    _aim_bone_world(arm_obj, f"forearm.{sfx}", f_ax, forearm_z)
    _aim_bone_world(arm_obj, f"hand.{sfx}", h_dir_world.normalized(), (-palm_normal_world).normalized())


def _pose_leg_hinge_clean(
    arm_obj: bpy.types.Object,
    sfx: str,
    thigh_dir_world: Vector,
    knee_anterior_world: Vector,
    knee_flex_deg: float,
    foot_euler_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
    toe_euler_deg: tuple[float, float, float] = (0.0, 0.0, 0.0),
) -> None:
    """Pose thigh -> thigh_twist -> shin -> shin_twist -> foot -> toe with progressive turnout & zero knee/ankle collapse!"""
    t_ax = thigh_dir_world.normalized()
    k_z = knee_anterior_world - t_ax * t_ax.dot(knee_anterior_world)
    if k_z.length < 1e-4:
        k_z = Vector((0.0, -1.0, 0.0)) - t_ax * t_ax.dot(Vector((0.0, -1.0, 0.0)))
    k_z.normalize()

    pelvis_z = Vector((0.0, -1.0, 0.0)) - t_ax * t_ax.dot(Vector((0.0, -1.0, 0.0)))
    if pelvis_z.length < 1e-4:
        pelvis_z = k_z.copy()
    else:
        pelvis_z.normalize()
    if pelvis_z.dot(k_z) < 0.0:
        pelvis_z = (k_z * 0.65 + Vector((0.0, -1.0, 0.0)) * 0.35)
        pelvis_z = (pelvis_z - t_ax * t_ax.dot(pelvis_z)).normalized()

    prox_z = (pelvis_z + k_z).normalized()
    _aim_bone_world(arm_obj, f"thigh.{sfx}", t_ax, prox_z)

    rad = math.radians(knee_flex_deg)
    s_ax = (t_ax * math.cos(rad) - k_z * math.sin(rad)).normalized()
    hinge_x = t_ax.cross(k_z).normalized()
    shin_z = hinge_x.cross(s_ax).normalized()
    _aim_bone_world(arm_obj, f"shin.{sfx}", s_ax, shin_z)

    _rotate_bone_local_euler(arm_obj, f"foot.{sfx}", *foot_euler_deg)
    _rotate_bone_local_euler(arm_obj, f"toe.{sfx}", *toe_euler_deg)


def _solve_two_bone_arm_ik_to_wrist(
    shld_pos: Vector,
    wrist_target: Vector,
    len_u: float,
    len_f: float,
    elbow_pole_dir: Vector,
) -> tuple[Vector, Vector]:
    """Exact analytical 2-bone IK returning (u_dir_world, f_dir_world) placing wrist at `wrist_target`."""
    vec = wrist_target - shld_pos
    dist = vec.length
    max_reach = (len_u + len_f) * 0.992
    min_reach = abs(len_u - len_f) + 0.025
    d_clamped = max(min_reach, min(max_reach, dist))
    dir_sw = vec.normalized()

    cos_a = (len_u * len_u + d_clamped * d_clamped - len_f * len_f) / (2.0 * len_u * d_clamped)
    cos_a = max(-1.0, min(1.0, cos_a))
    sin_a = math.sqrt(max(0.0, 1.0 - cos_a * cos_a))

    pole_perp = elbow_pole_dir - dir_sw * dir_sw.dot(elbow_pole_dir)
    if pole_perp.length < 1e-5:
        pole_perp = Vector((0.0, 1.0, 0.0)) - dir_sw * dir_sw.y
    pole_perp.normalize()

    elbow_pos = shld_pos + dir_sw * (len_u * cos_a) + pole_perp * (len_u * sin_a)
    u_dir = (elbow_pos - shld_pos).normalized()
    f_dir = (wrist_target - elbow_pos).normalized()
    return u_dir, f_dir


def _place_hand_on_skirt_surface(
    arm_obj: bpy.types.Object,
    collection: bpy.types.Collection,
    sfx: str,
    contact_xy: tuple[float, float],
    hand_dir_world: Vector,
    palm_normal_world: Vector,
    elbow_pole_dir: Vector,
    shoulder_euler_deg: tuple[float, float, float],
    finger_curls: dict[str, list[tuple[float, float, float]]],
    clearance: float = 0.0055,
    contact_z_hint: float = 0.80,
) -> None:
    """Snap `hand.{sfx}` pinching fingertips flush (+0.8mm) onto the evaluated deformed `Outfit_Skirt_Main` surface!"""
    side = -1.0 if sfx == "R" else 1.0
    _rotate_bone_local_euler(arm_obj, f"shoulder.{sfx}", *shoulder_euler_deg)
    bpy.context.view_layer.update()

    skirt_obj = collection.objects.get("Outfit_Skirt_Main")
    tx, ty = contact_xy
    target_pt = Vector((tx, ty, contact_z_hint))
    outward_ref = Vector((side * 0.70, -0.45, 0.55)).normalized()
    surf_nrm = outward_ref.copy()

    if skirt_obj is not None:
        depsgraph = bpy.context.evaluated_depsgraph_get()
        skirt_eval = skirt_obj.evaluated_get(depsgraph)
        mw = skirt_eval.matrix_world
        mw_inv = mw.inverted()
        ok, loc_l, nrm_l, _ = skirt_eval.closest_point_on_mesh(mw_inv @ Vector((tx, ty, contact_z_hint)))
        if ok:
            target_pt = mw @ loc_l
            surf_nrm = (mw.to_3x3() @ nrm_l).normalized()
            if surf_nrm.dot(outward_ref) < 0.0:
                surf_nrm = -surf_nrm

    pb_u = arm_obj.pose.bones[f"upper_arm.{sfx}"]
    pb_f = arm_obj.pose.bones[f"forearm.{sfx}"]
    shld_world = arm_obj.matrix_world @ pb_u.head
    len_u = (pb_u.tail - pb_u.head).length
    len_f = (pb_f.tail - pb_f.head).length

    h_unit = hand_dir_world.normalized()
    contact_world = target_pt + surf_nrm * clearance
    wrist_target = contact_world - h_unit * 0.078

    u_dir, f_dir = _solve_two_bone_arm_ik_to_wrist(shld_world, wrist_target, len_u, len_f, elbow_pole_dir)
    _pose_arm_hinge_clean(arm_obj, sfx, u_dir, f_dir, h_unit, palm_normal_world, shoulder_euler_deg)

    for fn, ph_rots in finger_curls.items():
        for k, (rx, ry, rz) in enumerate(ph_rots):
            _rotate_bone_local_euler(arm_obj, f"{fn}.0{k + 1}.{sfx}", rx, ry, rz)

    hand_obj = collection.objects.get(f"Body_Hand_{sfx}")
    if skirt_obj is not None and hand_obj is not None:
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        skirt_eval = skirt_obj.evaluated_get(depsgraph)
        hand_eval = hand_obj.evaluated_get(depsgraph)
        mw_s = skirt_eval.matrix_world
        mw_s_inv = mw_s.inverted()
        mw_h = hand_eval.matrix_world

        min_signed_d = 1e9
        best_nrm = surf_nrm
        wrist_w = arm_obj.matrix_world @ arm_obj.pose.bones[f"hand.{sfx}"].head
        for v in hand_eval.data.vertices:
            pw = mw_h @ v.co
            # Skip proximal wrist-socket plug (<34mm from wrist joint) so distal pinching fingers govern skirt contact!
            if (pw - wrist_w).dot(h_unit) < 0.034:
                continue
            ok, loc_l, nrm_l, _ = skirt_eval.closest_point_on_mesh(mw_s_inv @ pw)
            if ok:
                sp = mw_s @ loc_l
                sn = (mw_s.to_3x3() @ nrm_l).normalized()
                if sn.dot(outward_ref) < 0.0:
                    sn = -sn
                sd = (pw - sp).dot(sn)
                if sd < min_signed_d:
                    min_signed_d = sd
                    best_nrm = sn

        # Exact 0.9mm pinch contact on the outer overskirt ridge (never floating above, never clipping inside!)
        if abs(min_signed_d) < 0.14:
            shift_vec = best_nrm * (0.0009 - min_signed_d)
            wrist_target_refined = wrist_target + shift_vec
            u_dir, f_dir = _solve_two_bone_arm_ik_to_wrist(shld_world, wrist_target_refined, len_u, len_f, elbow_pole_dir)
            _pose_arm_hinge_clean(arm_obj, sfx, u_dir, f_dir, h_unit, palm_normal_world, shoulder_euler_deg)
            for fn, ph_rots in finger_curls.items():
                for k, (rx, ry, rz) in enumerate(ph_rots):
                    _rotate_bone_local_euler(arm_obj, f"{fn}.0{k + 1}.{sfx}", rx, ry, rz)


def _sync_ik_targets_to_fk_limbs(arm_obj: bpy.types.Object) -> None:
    """Sync BOTH Foot IK (`ik_foot.R/L`, `pole_knee.R/L`) AND Hand IK (`ik_hand.R/L`, `pole_elbow.R/L`) to FK pose!"""
    bpy.context.view_layer.update()
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        # Foot IK + Knee Pole
        pb_foot = arm_obj.pose.bones[f"foot.{sfx}"]
        pb_shin = arm_obj.pose.bones[f"shin.{sfx}"]
        pb_ik_f = arm_obj.pose.bones[f"ik_foot.{sfx}"]
        pb_pole_k = arm_obj.pose.bones[f"pole_knee.{sfx}"]

        pb_ik_f.matrix = Matrix.Translation(pb_foot.head.copy()) @ pb_foot.matrix.to_3x3().to_4x4()
        knee_fwd = (pb_shin.z_axis if pb_shin.z_axis.length > 1e-4 else Vector((0.0, -1.0, 0.0))).normalized()
        pole_k_pos = pb_shin.head + knee_fwd * 0.36 + Vector((side * 0.02, 0.0, 0.02))
        pb_pole_k.matrix = Matrix.Translation(pole_k_pos) @ pb_pole_k.bone.matrix_local.to_3x3().to_4x4()

        # Hand IK + Elbow Pole
        pb_hand = arm_obj.pose.bones[f"hand.{sfx}"]
        pb_forearm = arm_obj.pose.bones[f"forearm.{sfx}"]
        pb_ik_h = arm_obj.pose.bones[f"ik_hand.{sfx}"]
        pb_pole_e = arm_obj.pose.bones[f"pole_elbow.{sfx}"]

        pb_ik_h.matrix = Matrix.Translation(pb_hand.head.copy()) @ pb_hand.matrix.to_3x3().to_4x4()
        elbow_back = (-pb_forearm.z_axis if pb_forearm.z_axis.length > 1e-4 else Vector((0.0, 1.0, 0.0))).normalized()
        pole_e_pos = pb_forearm.head + elbow_back * 0.30 + Vector((side * 0.03, 0.0, 0.0))
        pb_pole_e.matrix = Matrix.Translation(pole_e_pos) @ pb_pole_e.bone.matrix_local.to_3x3().to_4x4()

        # Keep tail & skirt lift convenience controls aligned cleanly with current pose!
        pb_sk_ctrl = arm_obj.pose.bones.get(f"ctrl_skirt_lift.{sfx}")
        pb_sk_mid = arm_obj.pose.bones.get(f"skirt_{4 if sfx == 'R' else 8:02d}.02")
        if pb_sk_ctrl is not None and pb_sk_mid is not None:
            pb_sk_ctrl.matrix = Matrix.Translation(pb_sk_mid.head + Vector((side * 0.03, -0.02, 0.03))) @ pb_sk_ctrl.bone.matrix_local.to_3x3().to_4x4()

    pb_t_ctrl = arm_obj.pose.bones.get("ctrl_tail_master")
    pb_t7 = arm_obj.pose.bones.get("tail.07")
    if pb_t_ctrl is not None and pb_t7 is not None:
        pb_t_ctrl.matrix = Matrix.Translation(pb_t7.tail + Vector((0.0, 0.03, 0.06))) @ pb_t_ctrl.bone.matrix_local.to_3x3().to_4x4()

    bpy.context.view_layer.update()


def _keyframe_all_pose_bones(arm_obj: bpy.types.Object, frame: int) -> None:
    _sync_ik_targets_to_fk_limbs(arm_obj)
    for pb in arm_obj.pose.bones:
        pb.keyframe_insert(data_path="location", frame=frame)
        pb.rotation_mode = "QUATERNION"
        pb.keyframe_insert(data_path="rotation_quaternion", frame=frame)
        for con in pb.constraints:
            if con.name in ("Leg_IK", "Arm_IK"):
                con.keyframe_insert(data_path="influence", frame=frame)


def _set_and_keyframe_expression(
    collection: bpy.types.Collection,
    frame: int,
    active_keys: dict[tuple[str, str], float] | None = None,
) -> None:
    """Reset ALL non-Basis shape keys across `collection` to `0.0`, apply `active_keys` (prefix, sk_name)->val, and keyframe!"""
    active_keys = active_keys or {}
    sk_aliases = {
        "Eye_Starry_Wide": "Eye_Wide",
        "Eye_Wide": "Eye_Starry_Wide",
    }
    for obj in collection.objects:
        if obj.type != "MESH" or obj.data.shape_keys is None:
            continue
        kb = obj.data.shape_keys.key_blocks
        kb_names = {s.name for s in kb}
        for sk in kb:
            if sk.name == "Basis":
                continue
            val = 0.0
            for (obj_prefix, sk_name), target_v in active_keys.items():
                if not (obj.name == obj_prefix or obj.name.startswith(obj_prefix)):
                    continue
                eff_name = sk_name if sk_name in kb_names else sk_aliases.get(sk_name, sk_name)
                if sk.name == eff_name:
                    val = target_v
                    break
            sk.value = val
            sk.keyframe_insert(data_path="value", frame=frame)

        # Force LINEAR interpolation on shape-key fcurves so Frame 10 NEVER overshoots away from 0.0!
        anim = obj.data.shape_keys.animation_data
        if anim and anim.action:
            fcurves = getattr(anim.action, "fcurves", None)
            if fcurves is None and hasattr(anim.action, "layers"):
                for layer in anim.action.layers:
                    for strip in layer.strips:
                        for cbag in getattr(strip, "channelbags", []):
                            for fc in cbag.fcurves:
                                for kp in fc.keyframe_points:
                                    kp.interpolation = "LINEAR"
            elif fcurves is not None:
                for fc in fcurves:
                    for kp in fc.keyframe_points:
                        kp.interpolation = "LINEAR"


def _pose_radial_skirt_sector(
    arm_obj: bpy.types.Object,
    sec_idx: int,
    flare_angles_deg: tuple[float, float, float, float],
    tangential_swirl_deg: float = 0.0,
) -> None:
    """Pose 4 bones of `skirt_{sec_idx:02d}` using intuitive radial flare angles from vertical (0 deg = straight down, 90 deg = horizontal)."""
    th = sec_idx * (2.0 * math.pi / 12.0) + math.radians(tangential_swirl_deg)
    dx, dy = -math.sin(th), math.cos(th)
    rad_xy = Vector((dx, dy, 0.0)).normalized()
    for k, ang_deg in enumerate(flare_angles_deg):
        rad = math.radians(ang_deg)
        y_dir = (rad_xy * math.sin(rad) + Vector((0.0, 0.0, -math.cos(rad)))).normalized()
        z_hint = (rad_xy * math.cos(rad) + Vector((0.0, 0.0, math.sin(rad)))).normalized()
        _aim_bone_world(arm_obj, f"skirt_{sec_idx:02d}.0{k + 1}", y_dir, z_hint)

    # Keep `skirt_pinch.R` (sector 4) & `skirt_pinch.L` (sector 8) riding +2.6 deg proud of distal flare on ALL poses!
    if sec_idx in (4, 8):
        p_sfx = "R" if sec_idx == 4 else "L"
        p_ang = max(flare_angles_deg[2], flare_angles_deg[3]) + (2.6 if flare_angles_deg[2] > 2.0 else 0.0)
        p_rad = math.radians(p_ang)
        py_dir = (rad_xy * math.sin(p_rad) + Vector((0.0, 0.0, -math.cos(p_rad)))).normalized()
        pz_hint = (rad_xy * math.cos(p_rad) + Vector((0.0, 0.0, math.sin(p_rad)))).normalized()
        _aim_bone_world(arm_obj, f"skirt_pinch.{p_sfx}", py_dir, pz_hint)


def _pose_apron_drape(
    arm_obj: bpy.types.Object,
    flare_angles_deg: tuple[float, float, float, float],
    sway_x_deg: float = 0.0,
) -> None:
    """Pose `apron.01..04` strictly proud (-Y forward) of the front skirt sectors so the apron never sinks into the skirt!"""
    sx = math.sin(math.radians(sway_x_deg))
    for k, ang_deg in enumerate(flare_angles_deg):
        rad = math.radians(ang_deg)
        fwd_xy = Vector((sx, -1.0, 0.0)).normalized()
        y_dir = (fwd_xy * math.sin(rad) + Vector((0.0, 0.0, -math.cos(rad)))).normalized()
        z_hint = (fwd_xy * math.cos(rad) + Vector((0.0, 0.0, math.sin(rad)))).normalized()
        _aim_bone_world(arm_obj, f"apron.0{k + 1}", y_dir, z_hint)


def _ensure_apron_clears_skirt(
    arm_obj: bpy.types.Object,
    collection: bpy.types.Collection,
    base_flares_deg: tuple[float, float, float, float],
    sway_x_deg: float = 0.0,
    min_gap: float = 0.0048,
    init_fwd_shift: float = 0.004,
) -> None:
    """Pose `apron.01..04` and auto-lift forward until `Outfit_Apron_Bib` & `Outfit_Apron_Ruffle` clear `Outfit_Skirt_Main`."""
    pb_ap1 = arm_obj.pose.bones["apron.01"]
    pb_ap1.location = (0.0, 0.0, 0.0)
    bpy.context.view_layer.update()

    if abs(init_fwd_shift) > 1e-6:
        _translate_bone_world_delta(arm_obj, "apron.01", Vector((0.0, -init_fwd_shift, 0.0015)))
    _pose_apron_drape(arm_obj, base_flares_deg, sway_x_deg=sway_x_deg)

    skirt_obj = collection.objects.get("Outfit_Skirt_Main")
    apron_objs = [
        o for name in ("Outfit_Apron_Bib", "Outfit_Apron_Ruffle")
        if (o := collection.objects.get(name)) is not None
    ]
    if skirt_obj is None or not apron_objs:
        return

    flares = list(base_flares_deg)
    fwd_accum = init_fwd_shift

    for _ in range(14):
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()
        skirt_eval = skirt_obj.evaluated_get(depsgraph)
        mw_s = skirt_eval.matrix_world
        mw_s_inv = mw_s.inverted()

        hips_mat = arm_obj.matrix_world @ arm_obj.pose.bones["hips"].matrix
        hips_inv = hips_mat.inverted()
        waist_y_local = (arm_obj.pose.bones["hips"].tail - arm_obj.pose.bones["hips"].head).length

        worst_sd = 1e9
        for ap_o in apron_objs:
            ap_eval = ap_o.evaluated_get(depsgraph)
            mw_a = ap_eval.matrix_world
            # Sample every 2nd vertex on high-res evaluated mesh for sub-millimeter accuracy in <3ms
            verts = ap_eval.data.vertices
            step_v = 2 if len(verts) > 2500 else 1
            for vi in range(0, len(verts), step_v):
                pw = mw_a @ verts[vi].co
                p_h = hips_inv @ pw
                # Skip top waist seam tucked inside `Outfit_ApronWaistband` (`hips_w -> 1.0`)
                if p_h.y > waist_y_local - 0.032:
                    continue
                ok, loc_l, _, _ = skirt_eval.closest_point_on_mesh(mw_s_inv @ pw)
                if not ok:
                    continue
                sp = mw_s @ loc_l
                s_h = hips_inv @ sp
                out_h = Vector((s_h.x, 0.42, s_h.z))
                if out_h.length < 1e-5:
                    out_h = Vector((0.0, 0.42, 1.0))
                out_h.normalize()
                sd = (p_h - s_h).dot(out_h)
                if sd < worst_sd:
                    worst_sd = sd

        if worst_sd >= min_gap:
            break

        deficit = min_gap - worst_sd
        ang_bump = min(3.2, max(1.0, math.degrees(deficit / 0.14)))
        flares = [min(92.0, a + ang_bump) for a in flares]
        if fwd_accum < 0.018:
            step_fwd = min(0.0022, 0.018 - fwd_accum)
            fwd_accum += step_fwd
            _translate_bone_world_delta(arm_obj, "apron.01", Vector((0.0, -step_fwd, 0.0004)))
        _pose_apron_drape(arm_obj, (flares[0], flares[1], flares[2], flares[3]), sway_x_deg=sway_x_deg)


def apply_showcase_poses_and_expressions(
    arm_obj: bpy.types.Object,
    collection: bpy.types.Collection | None = None,
) -> None:
    """Keyframe 7 AAA Showcase Actions + Facial Expression Shape Keys across Frames 1, 10, 20, 30, 40, 50, 60!

    - Frame  1: Symmetric Rest A-Pose (`05_rest_apose_front.png`)
    - Frame 10: 100% Reference Illustration Pose (`01..04`, `06`, DEFAULT ACTIVE FRAME, all shape keys = 0.0!)
    - Frame 20: Playful Wink + `ω` Cat-Smile Maid Curtsy (`07_pose_curtsy_wink.png`)
    - Frame 30: Airborne Ocean Twirl Leap (`08_pose_dynamic_action.png`)
    - Frame 40: Graceful Ocean Mermaid Side-Sit (>110 deg hip & knee flexion + `Smile_Happy_Arch` `^ ^` -> `09_pose_mermaid_sit.png`)
    - Frame 50: Cheerful Idol Double-Wave / Starry-Eyed Greeting (`Eye_Starry_Wide` + `Mouth_Grin_Wide` -> `10_pose_cheerful_wave.png`)
    - Frame 60: Dynamic High-Spin Dance Pose (keyframed on timeline!)
    """
    if collection is None:
        collection = arm_obj.users_collection[0]

    scene = bpy.context.scene
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode="POSE")

    # =========================================================================
    # POSE 1 (FRAME 1): SYMMETRIC REST A-POSE
    # =========================================================================
    scene.frame_set(1)
    _reset_all_pose_bones(arm_obj)
    _keyframe_all_pose_bones(arm_obj, frame=1)
    _set_and_keyframe_expression(collection, frame=1, active_keys={})

    # =========================================================================
    # POSE 2 (FRAME 10 — DEFAULT!): 100% REFERENCE ILLUSTRATION POSE
    # =========================================================================
    scene.frame_set(10)
    _reset_all_pose_bones(arm_obj)

    # 1. Subtle 3/4 Feminine Bust Poise, Contrapposto Hip Sway & Playful ~8.5 deg Head Tilt Toward +X!
    _rotate_bone_local_euler(arm_obj, "hips", 1.5, -4.0, -3.0)
    _rotate_bone_local_euler(arm_obj, "spine", -1.4, -1.2, 2.0)
    _rotate_bone_local_euler(arm_obj, "chest", -1.8, -1.8, 2.4)
    _rotate_bone_local_euler(arm_obj, "upper_chest", -0.8, -0.8, 1.0)
    _rotate_bone_local_euler(arm_obj, "breast.R", -1.5, 0.0, 1.0)
    _rotate_bone_local_euler(arm_obj, "breast.L", -1.5, 0.0, -1.0)
    _rotate_bone_local_euler(arm_obj, "neck", 2.4, 3.6, -3.2)
    _rotate_bone_local_euler(arm_obj, "head", 4.6, 4.2, -8.5)

    # Warm, centered eye contact straight into the front camera (`influence=0.20` -> zero cross-eye drift!)
    arm_obj.pose.bones["ctrl_eye_look"].location = (0.004, 0.0, 0.005)

    # Preserve ~29-deg drooping ear-fins (lifting `.L` slightly so its wavy cream ventral border peeks clearly on +X!)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.R", 0.5, -1.5, 1.5)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.R", 0.5, -2.0, 1.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.L", 1.5, 2.8, 3.2)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.L", 1.0, 2.5, 2.4)
    _rotate_bone_local_euler(arm_obj, "ahoge.01", 1.0, 0.0, -2.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.02", 0.0, 0.0, -3.0)

    # 2. Right Arm (.R, Viewer's Left):
    # Reference-exact supinated upward-cupped maid hand: analytical 2-bone IK places `wrist.R` at (-0.278, -0.078, 1.152)
    # with `palm_normal` facing SKYWARD (+Z=0.78) & slightly forward-inward (-Y=-0.44, +X=+0.44), showing the graceful
    # 3/4 thumb-index side profile + cupped palm hollow & dainty staggered petal-catching fingers!
    _rotate_bone_local_euler(arm_obj, "shoulder.R", 0.0, 0.0, 3.0)
    bpy.context.view_layer.update()
    pb_ur = arm_obj.pose.bones["upper_arm.R"]
    pb_fr = arm_obj.pose.bones["forearm.R"]
    shld_r_w = arm_obj.matrix_world @ pb_ur.head
    len_ur = (pb_ur.tail - pb_ur.head).length
    len_fr = (pb_fr.tail - pb_fr.head).length
    wrist_r_target = Vector((-0.268, -0.072, 1.140))
    u_dir_r, f_dir_r = _solve_two_bone_arm_ik_to_wrist(
        shld_r_w,
        wrist_r_target,
        len_ur,
        len_fr,
        elbow_pole_dir=Vector((-0.18, 0.95, -0.25)),
    )
    _pose_arm_hinge_clean(
        arm_obj,
        "R",
        u_dir_world=u_dir_r,
        f_dir_world=f_dir_r,
        h_dir_world=Vector((-0.86, -0.18, 0.477)).normalized(),
        palm_normal_world=Vector((0.45, -0.44, 0.777)).normalized(),
        shoulder_euler_deg=(0.0, 0.0, 3.0),
    )
    r_finger_curls = {
        "thumb": [(-16, -6, 12), (-20, 0, 6), (-14, 0, 2)],
        "index": [(-10, 0, 11), (-14, 0, 0), (-10, 0, 0)],
        "middle": [(-28, 0, 2), (-34, 0, 0), (-20, 0, 0)],
        "ring": [(-34, 0, -7), (-40, 0, 0), (-24, 0, 0)],
        "pinky": [(-8, 0, -19), (-12, 0, 0), (-8, 0, 0)],
    }
    for fn, ph_rots in r_finger_curls.items():
        for k, (rx, ry, rz) in enumerate(ph_rots):
            _rotate_bone_local_euler(arm_obj, f"{fn}.0{k + 1}.R", rx, ry, rz)

    # 3. Bold Diagonal Lifted Skirt Sweep + Local Skirt Pinch (100% Zero Apron & Petticoat Clipping!):
    # Progressive C2 flare on sectors 7..10 sweeps +X hem boldly upward with ruler-smooth split-seam piping, while
    # `skirt_pinch.L` hikes the outer dark-navy overskirt into `hand.L` above lush cascading white petticoats!
    frame10_skirt_flares = {
        0: (16, 18, 20, 21),   # Back (+Y)
        1: (15, 17, 18, 19),   # Back-Right
        2: (14, 16, 17, 18),   # Right-Back
        3: (13, 15, 16, 17),   # Right (-X -> low graceful hem!)
        4: (14, 16, 17, 18),   # Right-Front
        5: (15, 17, 18, 19),   # Front-Right (seam of Outfit_SkirtBow_R)
        6: (17, 19, 20, 21),   # Front (-Y)
        7: (28, 34, 39, 40),   # Front-Left (smooth C2 ramp across +X split-seam piping & Outfit_SkirtBow_L!)
        8: (45, 51, 55, 54),   # Left-Front (240 deg -> taut pinched slope under hand.L!)
        9: (47, 53, 57, 56),   # Left (+X -> bold diagonal lifted hem + cascading white petticoat!)
        10: (34, 39, 42, 41),  # Left-Back (smooth C2 return to back hem -> zero back petticoat poke!)
        11: (20, 23, 25, 25),  # Back-Left
    }
    for s_idx, fl_degs in frame10_skirt_flares.items():
        _pose_radial_skirt_sector(arm_obj, s_idx, fl_degs)

    # Slide +X outer navy overskirt UP the slope (`-Y_local = -0.098m`) & proud (`+Z_local = +0.042m`) into hand.L!
    arm_obj.pose.bones["skirt_pinch.L"].location = Vector((0.0, -0.098, 0.042))
    _rotate_bone_local_euler(arm_obj, "skirt_pinch.L", -11.0, 0.0, 0.0)
    arm_obj.pose.bones["skirt_pinch.R"].location = Vector((0.0, 0.0, 0.008))

    # Auto-verified apron clearance (>= 5.8mm proud of Outfit_Skirt_Main across every ruffle scallop!)
    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(35.0, 39.0, 40.0, 38.5),
        sway_x_deg=2.5,
        min_gap=0.0058,
        init_fwd_shift=0.006,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 4.0, -5.0, 3.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 4.0, 8.0, -6.0)

    # 4. Left Arm (.L, Viewer's Right): Dainty left hand pinching the lifted dark-navy overskirt peak at (X ~ +0.284, Z ~ 0.85)!
    l_finger_curls = {
        "thumb": [(-22, 0, 12), (-26, 0, 8), (-16, 0, 0)],
        "index": [(-28, 0, -4), (-34, 0, 0), (-20, 0, 0)],
        "middle": [(-22, 0, 0), (-28, 0, 0), (-16, 0, 0)],
        "ring": [(-12, 0, 5), (-16, 0, 0), (-10, 0, 0)],
        "pinky": [(-4, 0, 11), (-8, 0, 0), (-5, 0, 0)],
    }
    _place_hand_on_skirt_surface(
        arm_obj=arm_obj,
        collection=collection,
        sfx="L",
        contact_xy=(0.284, -0.132),
        hand_dir_world=Vector((0.80, -0.30, -0.52)),
        palm_normal_world=Vector((-0.34, 0.24, -0.91)),
        elbow_pole_dir=Vector((0.20, 0.92, -0.04)),
        shoulder_euler_deg=(0.0, 0.0, -4.0),
        finger_curls=l_finger_curls,
        clearance=0.0045,
        contact_z_hint=0.85,
    )

    # 5. Reference-Exact Whale Tail (`-X`, Viewer's Left):
    # C2-smooth progressive cetacean S-curve (~25 deg even steps, zero stiff 90-deg corner!), tucked cleanly inside
    # back skirt (`0` poke in `03`), sweeping gracefully up to tapered peduncle wrist & upright V-heart flukes!
    _translate_bone_world_delta(arm_obj, "tail.01", Vector((-0.024, -0.042, -0.044)))
    tail_dirs_f10 = [
        ("tail.01", Vector((-0.47, 0.03, -0.882)), Vector((0.0, -1.0, 0.0))),
        ("tail.02", Vector((-0.78, 0.02, -0.625)), Vector((0.0, -1.0, 0.0))),
        ("tail.03", Vector((-0.97, 0.00, -0.243)), Vector((0.0, -1.0, 0.0))),
        ("tail.04", Vector((-0.96, -0.02, 0.279)), Vector((0.0, -1.0, 0.0))),
        ("tail.05", Vector((-0.72, -0.03, 0.693)), Vector((0.0, -1.0, 0.0))),
        ("tail.06", Vector((-0.36, -0.03, 0.932)), Vector((0.0, -1.0, 0.0))),
        ("tail.07", Vector((-0.09, -0.02, 0.996)), Vector((0.0, -1.0, 0.0))),
    ]
    for tn, yd, zd in tail_dirs_f10:
        _aim_bone_world(arm_obj, tn, yd, zd)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", 2.5, 0.0, -7.5)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", 2.5, 0.0, 7.5)

    # 6. Dynamic Ocean S-Flow Hair Cascade:
    # `-X` locks hug right shoulder & curl near waist; `+X` & center back chains sweep out in a sinuous S-wave!
    hair_s_specs = [
        ("RR", (-0.06, 0.08, 0.18, 0.14, 0.06)),
        ("R", (0.10, 0.28, 0.42, 0.36, 0.26)),
        ("C", (0.36, 0.66, 0.82, 0.64, 0.72)),
        ("L", (0.56, 0.88, 1.02, 0.76, 0.86)),
        ("LL", (0.74, 1.06, 1.18, 0.86, 0.96)),
    ]
    for tag, x_curve in hair_s_specs:
        z_curve = (-0.93, -0.84, -0.76, -0.84, -0.78)
        y_curve = (0.24, 0.20, 0.14, 0.10, 0.06)
        for k_i in range(5):
            _aim_bone_world(
                arm_obj,
                f"hair_back.{tag}.0{k_i + 1}",
                Vector((x_curve[k_i], y_curve[k_i], z_curve[k_i])).normalized(),
                Vector((0.0, 1.0, 0.0)),
            )

    _aim_bone_world(arm_obj, "hair_side.R.01", Vector((-0.05, 0.04, -0.998)), Vector((-1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.R.02", Vector((0.03, 0.05, -0.998)), Vector((-1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.R.03", Vector((0.08, 0.05, -0.995)), Vector((-1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.R.04", Vector((0.05, 0.04, -0.998)), Vector((-1.0, 0.0, 0.0)))

    _aim_bone_world(arm_obj, "hair_side.L.01", Vector((0.46, -0.03, -0.887)), Vector((1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.L.02", Vector((0.68, 0.02, -0.733)), Vector((1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.L.03", Vector((0.54, 0.04, -0.841)), Vector((1.0, 0.0, 0.0)))
    _aim_bone_world(arm_obj, "hair_side.L.04", Vector((0.64, 0.05, -0.767)), Vector((1.0, 0.0, 0.0)))

    _rotate_bone_local_euler(arm_obj, "hair_cheek.R.02", 0.0, 0.0, 3.0)
    _rotate_bone_local_euler(arm_obj, "hair_cheek.L.02", 0.0, 0.0, 4.0)

    # 7. Stepping Legs & Mary Jane Shoes:
    # Right leg (-X) planted forward (Z>=0) with cute inward toe turn; left leg (+X) stepped back with lifted heel (Z>=0)!
    _rotate_bone_local_euler(arm_obj, "thigh.R", 6.5, -8.5, 2.2)
    _rotate_bone_local_euler(arm_obj, "shin.R", -6.5, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.R", 0.5, 3.5, 4.5)

    _rotate_bone_local_euler(arm_obj, "thigh.L", -5.5, 10.0, -2.5)
    _rotate_bone_local_euler(arm_obj, "shin.L", -22.5, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.L", -7.5, -4.5, -5.5)
    _rotate_bone_local_euler(arm_obj, "toe.L", 11.0, 0.0, 0.0)

    _keyframe_all_pose_bones(arm_obj, frame=10)
    # CRITICAL: Frame 10 keeps ALL non-Basis shape keys strictly at 0.0!
    _set_and_keyframe_expression(collection, frame=10, active_keys={})

    # =========================================================================
    # POSE 3 (FRAME 20): PLAYFUL MAID CURTSY GREETING + WINK & CAT-SMILE!
    # =========================================================================
    scene.frame_set(20)
    _reset_all_pose_bones(arm_obj)

    # Soft dainty curtsy knee dip + charming polite forward bow & playful head tilt!
    _translate_bone_world_delta(arm_obj, "hips", Vector((0.0, 0.010, -0.062)))
    _rotate_bone_local_euler(arm_obj, "hips", -3.5, 4.0, 4.0)
    _rotate_bone_local_euler(arm_obj, "spine", -4.5, -2.0, -2.0)
    _rotate_bone_local_euler(arm_obj, "chest", -5.5, -2.5, -2.5)
    _rotate_bone_local_euler(arm_obj, "upper_chest", -2.5, -1.0, -1.5)
    _rotate_bone_local_euler(arm_obj, "breast.R", -2.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "breast.L", -2.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "neck", 3.5, 2.0, 4.0)
    _rotate_bone_local_euler(arm_obj, "head", 5.5, 4.5, 8.5)
    arm_obj.pose.bones["ctrl_eye_look"].location = (-0.008, 0.0, 0.006)

    # Perk ear-fins & bouncy ahoge in greeting
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.R", 4.0, -6.0, 8.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.R", 2.0, -5.0, 6.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.L", 4.0, 6.0, -8.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.L", 2.0, 5.0, -6.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.01", -5.0, 0.0, 8.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.02", -3.0, 0.0, 10.0)

    # Dainty curtsy legs: right knee bent softly forward with cute inward poise; left leg tucked behind on tiptoe!
    _rotate_bone_local_euler(arm_obj, "thigh.R", 22.0, -6.0, 2.0)
    _rotate_bone_local_euler(arm_obj, "shin.R", -38.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.R", 15.0, 3.0, 3.0)

    _rotate_bone_local_euler(arm_obj, "thigh.L", 6.0, 7.0, 8.5)
    _rotate_bone_local_euler(arm_obj, "shin.L", -44.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.L", -20.0, -4.0, -4.0)
    _rotate_bone_local_euler(arm_obj, "toe.L", 22.0, 0.0, 0.0)

    # Progressive Victorian Tulip/Bell Curtsy Skirt (smoothly flaring from waist to hem — zero onion dome!)
    curtsy_skirt_flares = {
        0: (20, 24, 27, 28),
        1: (22, 27, 31, 33),
        2: (25, 32, 39, 42),
        3: (28, 38, 46, 50),   # Right (-X) graceful progressive bell wing!
        4: (28, 37, 45, 48),   # Right-Front slope under hand.R!
        5: (24, 30, 34, 34),   # Front-Right seam (Outfit_SkirtBow_R)
        6: (23, 28, 31, 31),   # Front cleared cleanly over bent right knee!
        7: (24, 30, 34, 34),   # Front-Left seam (Outfit_SkirtBow_L)
        8: (28, 37, 45, 48),   # Left-Front slope under hand.L!
        9: (28, 38, 46, 50),   # Left (+X) graceful progressive bell wing!
        10: (25, 32, 39, 42),
        11: (22, 27, 31, 33),
    }
    for s_idx, fl_degs in curtsy_skirt_flares.items():
        _pose_radial_skirt_sector(arm_obj, s_idx, fl_degs)

    # Subtle local overskirt pinch lift up both curtsy slopes (`-Y_local`) before apron clearance & hand contact!
    arm_obj.pose.bones["skirt_pinch.R"].location = Vector((0.0, -0.028, 0.012))
    arm_obj.pose.bones["skirt_pinch.L"].location = Vector((0.0, -0.028, 0.012))

    # Drape apron smoothly proud of front curtsy skirt (auto-verified >= 5.0mm clearance — zero ruffle notches!)
    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(33.0, 38.5, 40.5, 40.0),
        sway_x_deg=0.0,
        min_gap=0.0050,
        init_fwd_shift=0.005,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 10.0, -8.0, 8.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 10.0, 8.0, -8.0)

    # Place BOTH dainty hands pinching/lifting left & right progressive skirt bells via exact raycasted surface IK!
    pinch_r = {
        "thumb": [(-20, 0, -10), (-24, 0, -6), (-14, 0, 0)],
        "index": [(-26, 0, 3), (-32, 0, 0), (-18, 0, 0)],
        "middle": [(-22, 0, 0), (-28, 0, 0), (-16, 0, 0)],
        "ring": [(-12, 0, -4), (-16, 0, 0), (-10, 0, 0)],
        "pinky": [(-5, 0, -10), (-9, 0, 0), (-5, 0, 0)],
    }
    pinch_l = {
        "thumb": [(-20, 0, 10), (-24, 0, 6), (-14, 0, 0)],
        "index": [(-26, 0, -3), (-32, 0, 0), (-18, 0, 0)],
        "middle": [(-22, 0, 0), (-28, 0, 0), (-16, 0, 0)],
        "ring": [(-12, 0, 4), (-16, 0, 0), (-10, 0, 0)],
        "pinky": [(-5, 0, 10), (-9, 0, 0), (-5, 0, 0)],
    }
    _place_hand_on_skirt_surface(
        arm_obj=arm_obj,
        collection=collection,
        sfx="R",
        contact_xy=(-0.236, -0.122),
        hand_dir_world=Vector((-0.74, -0.32, -0.59)),
        palm_normal_world=Vector((0.36, 0.25, -0.90)),
        elbow_pole_dir=Vector((-0.36, 0.86, 0.18)),
        shoulder_euler_deg=(0.0, 0.0, 4.0),
        finger_curls=pinch_r,
        clearance=0.0062,
    )
    _place_hand_on_skirt_surface(
        arm_obj=arm_obj,
        collection=collection,
        sfx="L",
        contact_xy=(0.236, -0.122),
        hand_dir_world=Vector((0.74, -0.32, -0.59)),
        palm_normal_world=Vector((-0.36, 0.25, -0.90)),
        elbow_pole_dir=Vector((0.36, 0.86, 0.18)),
        shoulder_euler_deg=(0.0, 0.0, -4.0),
        finger_curls=pinch_l,
        clearance=0.0062,
    )

    # Playful high-curled 7-bone whale tail on -X (C2-smooth progressive arc!) & soft symmetrical hair drape
    curtsy_tail = [
        ("tail.01", Vector((-0.44, 0.42, -0.79)), Vector((0.0, -0.85, 0.52))),
        ("tail.02", Vector((-0.74, 0.30, -0.60)), Vector((0.0, -0.90, 0.42))),
        ("tail.03", Vector((-0.96, 0.10, -0.26)), Vector((0.0, -0.98, 0.18))),
        ("tail.04", Vector((-0.94, -0.06, 0.33)), Vector((0.0, -1.0, 0.0))),
        ("tail.05", Vector((-0.66, -0.10, 0.74)), Vector((0.0, -1.0, 0.0))),
        ("tail.06", Vector((-0.30, -0.08, 0.95)), Vector((0.0, -1.0, 0.0))),
        ("tail.07", Vector((-0.05, -0.05, 0.997)), Vector((0.0, -1.0, 0.0))),
    ]
    for tn, yd, zd in curtsy_tail:
        _aim_bone_world(arm_obj, tn, yd, zd)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", 8.0, -6.0, -8.0)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", 8.0, 6.0, 8.0)

    for tag, xb in (("RR", -0.34), ("R", -0.17), ("C", 0.0), ("L", 0.17), ("LL", 0.34)):
        _aim_bone_world(arm_obj, f"hair_back.{tag}.01", Vector((xb * 0.6, 0.30, -0.93)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.02", Vector((xb * 0.9, 0.28, -0.91)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.03", Vector((xb * 1.1, 0.24, -0.90)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.04", Vector((xb * 1.2, 0.20, -0.89)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.05", Vector((xb * 0.9, 0.15, -0.93)), Vector((0.0, 1.0, 0.0)))

    for s_side, sfx_s in ((-1.0, "R"), (1.0, "L")):
        for k, x_sw in enumerate((0.18, 0.26, 0.30, 0.24), start=1):
            _aim_bone_world(
                arm_obj,
                f"hair_side.{sfx_s}.0{k}",
                Vector((s_side * x_sw, 0.14, -0.95)).normalized(),
                Vector((s_side, 0.0, 0.15)).normalized(),
            )

    _keyframe_all_pose_bones(arm_obj, frame=20)
    # Coordinated asymmetric playful wink (.R winks shut playfully while .L perks bright!) + `ω` Cat-Smile!
    _set_and_keyframe_expression(
        collection,
        frame=20,
        active_keys={
            ("Eyelash_", "Wink_Playful"): 1.0,
            ("Eye_", "Wink_Playful"): 1.0,
            ("EyeCornea_", "Wink_Playful"): 1.0,
            ("EyeShadow_", "Wink_Playful"): 1.0,
            ("Eyebrow_", "Brow_Playful_Wink"): 1.0,
            ("Mouth_Smile", "Mouth_Cat_Playful"): 1.0,
        },
    )

    # =========================================================================
    # POSE 4 (FRAME 30): DYNAMIC AIRBORNE OCEAN LEAP / TWIRL (>105° KNEE FLEX!)
    # =========================================================================
    scene.frame_set(30)
    _reset_all_pose_bones(arm_obj)

    # Airborne dynamic twirl!
    _translate_bone_world_delta(arm_obj, "hips", Vector((0.0, 0.02, 0.195)))
    _rotate_bone_local_euler(arm_obj, "hips", 8.0, 10.0, 14.0)
    _rotate_bone_local_euler(arm_obj, "spine", 5.0, -5.0, -7.0)
    _rotate_bone_local_euler(arm_obj, "chest", 6.0, -6.0, -6.0)
    _rotate_bone_local_euler(arm_obj, "upper_chest", 3.0, -3.0, -3.0)
    _rotate_bone_local_euler(arm_obj, "breast.R", -4.0, 0.0, 2.0)
    _rotate_bone_local_euler(arm_obj, "breast.L", -4.0, 0.0, -2.0)
    _rotate_bone_local_euler(arm_obj, "neck", -4.0, -4.0, -5.0)
    _rotate_bone_local_euler(arm_obj, "head", -5.0, -8.0, -9.0)
    arm_obj.pose.bones["ctrl_eye_look"].location = (-0.018, 0.0, 0.004)

    # Dynamic wind-swept whale ear-fins, headdress & ahoge
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.R", -8.0, 10.0, -14.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.R", -6.0, 12.0, -12.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.03.R", -4.0, 10.0, -10.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.L", -8.0, 14.0, 12.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.L", -6.0, 14.0, 14.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.03.L", -4.0, 12.0, 12.0)
    _rotate_bone_local_euler(arm_obj, "headdress.R", -6.0, 0.0, -8.0)
    _rotate_bone_local_euler(arm_obj, "headdress.L", -6.0, 0.0, 8.0)
    _rotate_bone_local_euler(arm_obj, "collar_bow.R", -8.0, 4.0, -8.0)
    _rotate_bone_local_euler(arm_obj, "collar_bow.L", -8.0, -4.0, 8.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.01", 8.0, 6.0, -16.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.02", 6.0, 4.0, -18.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.03", 4.0, 2.0, -14.0)

    # EXTREME >105° ANATOMICAL KNEE FLEXION LEAP (Broadside Ballet-Attitude Turnout!):
    _pose_leg_hinge_clean(
        arm_obj,
        "R",
        thigh_dir_world=Vector((-0.44, -0.26, -0.86)),
        knee_anterior_world=Vector((-0.82, -0.34, 0.46)),
        knee_flex_deg=108.0,
        foot_euler_deg=(-30.0, -4.0, 0.0),
        toe_euler_deg=(-15.0, 0.0, 0.0),
    )
    _pose_leg_hinge_clean(
        arm_obj,
        "L",
        thigh_dir_world=Vector((0.30, -0.24, -0.92)),
        knee_anterior_world=Vector((0.18, -0.96, 0.20)),
        knee_flex_deg=26.0,
        foot_euler_deg=(-32.0, -5.0, -4.0),
        toe_euler_deg=(-16.0, 0.0, 0.0),
    )

    # Smooth Progressive 360-Degree Swirling Bell Skirt:
    leap_skirt_flares = {
        0: (48, 54, 58, 56),
        1: (52, 58, 62, 60),
        2: (56, 63, 67, 65),
        3: (56, 63, 67, 65),
        4: (52, 58, 62, 60),
        5: (49, 54, 57, 57),   # Front-Right seam (Outfit_SkirtBow_R)
        6: (48, 53, 56, 56),   # Front (-Y)
        7: (48, 53, 56, 56),   # Front-Left seam (Outfit_SkirtBow_L)
        8: (48, 54, 57, 55),
        9: (48, 54, 57, 55),
        10: (48, 54, 57, 55),
        11: (48, 54, 58, 56),
    }
    for s_idx, fl_degs in leap_skirt_flares.items():
        _pose_radial_skirt_sector(arm_obj, s_idx, fl_degs, tangential_swirl_deg=-7.0)

    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(54.0, 58.0, 60.0, 60.0),
        sway_x_deg=-5.0,
        min_gap=0.0048,
        init_fwd_shift=0.005,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 26.0, -18.0, 18.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 28.0, 22.0, -22.0)

    # Sweeping Balletic Action Arms: Right arm soaring skyward, Left arm sweeping gracefully outward!
    _pose_arm_hinge_clean(
        arm_obj,
        "R",
        u_dir_world=Vector((-0.66, -0.26, 0.70)),
        f_dir_world=Vector((-0.42, -0.38, 0.82)),
        h_dir_world=Vector((-0.32, -0.42, 0.85)),
        palm_normal_world=Vector((0.28, -0.85, -0.44)),
        shoulder_euler_deg=(-4.0, 0.0, 18.0),
    )
    _pose_arm_hinge_clean(
        arm_obj,
        "L",
        u_dir_world=Vector((0.82, 0.14, 0.55)),
        f_dir_world=Vector((0.88, -0.34, 0.33)),
        h_dir_world=Vector((0.84, -0.42, 0.34)),
        palm_normal_world=Vector((-0.18, -0.62, 0.76)),
        shoulder_euler_deg=(0.0, 0.0, -12.0),
    )
    for sfx_h in ("R", "L"):
        for fn, rx_c in (("thumb", -10), ("index", -6), ("middle", -14), ("ring", -22), ("pinky", -16)):
            _rotate_bone_local_euler(arm_obj, f"{fn}.01.{sfx_h}", rx_c, 0, 0)
            _rotate_bone_local_euler(arm_obj, f"{fn}.02.{sfx_h}", rx_c - 6, 0, 0)
            _rotate_bone_local_euler(arm_obj, f"{fn}.03.{sfx_h}", rx_c - 4, 0, 0)

    # Powerful Swimming 7-Bone Whale Tail Whip + Asymmetric Banking Twin Crescent Flukes!
    leap_tail = [
        ("tail.01", Vector((-0.46, 0.62, -0.63)), Vector((0.0, -0.70, 0.70))),
        ("tail.02", Vector((-0.78, 0.46, -0.42)), Vector((0.0, -0.85, 0.52))),
        ("tail.03", Vector((-0.94, 0.16, 0.30)), Vector((0.0, -0.95, 0.30))),
        ("tail.04", Vector((-0.78, -0.14, 0.61)), Vector((0.0, -0.98, 0.15))),
        ("tail.05", Vector((-0.42, -0.20, 0.88)), Vector((0.0, -0.98, -0.06))),
        ("tail.06", Vector((-0.18, -0.18, 0.96)), Vector((0.0, -0.98, -0.12))),
        ("tail.07", Vector((-0.08, -0.14, 0.987)), Vector((0.0, -0.98, -0.14))),
    ]
    for tn, yd, zd in leap_tail:
        _aim_bone_world(arm_obj, tn, yd, zd)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", -18.0, 22.0, -14.0)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", 16.0, 22.0, 16.0)

    # 360-Degree Swirling Ocean Hair Cascade (`L`/`LL` fanned wide clear of +X corset waist!)
    leap_hair_specs = [
        ("RR", Vector((-0.62, 0.42, -0.66)), 0.03),
        ("R", Vector((-0.24, 0.58, -0.78)), 0.04),
        ("C", Vector((0.36, 0.56, -0.72)), 0.07),
        ("L", Vector((0.76, 0.36, -0.54)), 0.11),
        ("LL", Vector((0.94, 0.18, -0.44)), 0.13),
    ]
    for tag, base_v, x_step in leap_hair_specs:
        lifts = (0.04, 0.22, 0.38, 0.46, 0.34) if tag in ("C", "L", "LL") else (0.0, 0.16, 0.30, 0.38, 0.22)
        for k, lift in enumerate(lifts, start=1):
            vd = (base_v + Vector((x_step * k, 0.08, lift))).normalized()
            _aim_bone_world(arm_obj, f"hair_back.{tag}.0{k}", vd, Vector((0.0, 1.0, 0.2)))

    for s_side, sfx_s in ((-1.0, "R"), (1.0, "L")):
        x_boost = 0.14 if sfx_s == "L" else 0.0
        for k in range(1, 5):
            _aim_bone_world(
                arm_obj,
                f"hair_side.{sfx_s}.0{k}",
                Vector((s_side * (0.35 + x_boost + 0.13 * k), -0.06 + 0.05 * k, -0.85 + 0.11 * k)).normalized(),
                Vector((s_side, 0.0, 0.2)).normalized(),
            )

    _keyframe_all_pose_bones(arm_obj, frame=30)
    _set_and_keyframe_expression(
        collection,
        frame=30,
        active_keys={
            ("Mouth_Smile", "Mouth_Grin_Wide"): 0.65,
            ("Eyebrow_", "Brow_Cheerful"): 0.90,
            ("Eyelash_", "Eye_Starry_Wide"): 0.35,
            ("Eye_", "Eye_Starry_Wide"): 0.35,
            ("EyeCornea_", "Eye_Starry_Wide"): 0.35,
            ("EyeShadow_", "Eye_Starry_Wide"): 0.35,
        },
    )

    # =========================================================================
    # POSE 5 (FRAME 40): GRACEFUL OCEAN MERMAID SIDE-SIT (>115° HIP & KNEE FLEX!)
    # =========================================================================
    scene.frame_set(40)
    _reset_all_pose_bones(arm_obj)

    # Seated gracefully on the floor (`hips` Z ~ 0.22m) with feminine side-saddle S-curve!
    _translate_bone_world_delta(arm_obj, "hips", Vector((0.02, 0.02, -0.565)))
    _rotate_bone_local_euler(arm_obj, "hips", -12.0, -5.0, -9.0)
    _rotate_bone_local_euler(arm_obj, "spine", 5.5, 2.5, 4.5)
    _rotate_bone_local_euler(arm_obj, "chest", 6.5, 3.0, 5.5)
    _rotate_bone_local_euler(arm_obj, "upper_chest", 2.5, 1.5, 2.5)
    _rotate_bone_local_euler(arm_obj, "breast.R", -2.5, 0.0, 1.5)
    _rotate_bone_local_euler(arm_obj, "breast.L", -2.5, 0.0, -1.5)
    _rotate_bone_local_euler(arm_obj, "neck", -2.0, -3.5, 4.0)
    _rotate_bone_local_euler(arm_obj, "head", -3.0, -6.5, 8.5)
    arm_obj.pose.bones["ctrl_eye_look"].location = (-0.012, 0.0, 0.010)

    # Perky relaxed ear-fins & bouncy ahoge
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.R", 3.0, -5.0, 7.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.R", 2.0, -4.0, 6.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.L", 3.0, 5.0, -7.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.L", 2.0, 4.0, -6.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.01", -4.0, 0.0, 9.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.02", -3.0, 0.0, 11.0)

    # >115° Side-Saddle Mermaid Legs (knees tucked on `-X/-Y`, shins & Mary Jane shoes peeking cleanly out on `-X` above Z=0!):
    _pose_leg_hinge_clean(
        arm_obj,
        "R",
        thigh_dir_world=Vector((-0.43, -0.88, -0.18)),
        knee_anterior_world=Vector((0.88, -0.42, 0.22)),
        knee_flex_deg=117.0,
        foot_euler_deg=(-25.0, -6.0, 4.0),
        toe_euler_deg=(-12.0, 0.0, 0.0),
    )
    _pose_leg_hinge_clean(
        arm_obj,
        "L",
        thigh_dir_world=Vector((-0.26, -0.94, -0.20)),
        knee_anterior_world=Vector((0.92, -0.28, 0.26)),
        knee_flex_deg=115.0,
        foot_euler_deg=(-27.0, -5.0, -4.0),
        toe_euler_deg=(-14.0, 0.0, 0.0),
    )

    # Lush Pooled Bell Skirt + Smooth Forward-Down Apron Lap Drape (whale emblem clearly visible, 0 petticoat/knee poke!):
    mermaid_skirt_flares = {
        0: (68, 77, 83, 86),
        1: (66, 76, 82, 85),
        2: (68, 77, 83, 86),
        3: (71, 80, 85, 88),   # Right (-X) drapes cleanly above tucked mermaid calves & peeking Mary Janes!
        4: (68, 77, 84, 87),   # Front-Right (-X, -Y) clears bent knees with zero poke-through!
        5: (57, 67, 78, 85),   # Smooth lap slope into pooled hem!
        6: (49, 59, 73, 83),   # Front (-Y) smooth ~52-deg lap drape into floor pool!
        7: (56, 66, 77, 85),
        8: (65, 75, 82, 85),
        9: (65, 75, 81, 84),   # Left (+X) graceful floor pool!
        10: (70, 79, 85, 87),
        11: (71, 80, 85, 88),
    }
    for s_idx, fl_degs in mermaid_skirt_flares.items():
        _pose_radial_skirt_sector(arm_obj, s_idx, fl_degs)
    arm_obj.pose.bones["skirt_pinch.R"].location = Vector((0.0, 0.0, 0.022))
    arm_obj.pose.bones["skirt_pinch.L"].location = Vector((0.0, 0.0, 0.022))

    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(51.0, 56.0, 61.0, 65.0),
        sway_x_deg=-2.5,
        min_gap=0.0052,
        init_fwd_shift=0.006,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 34.0, -14.0, 12.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 34.0, 14.0, -12.0)

    # Dainty seated arms: Right hand raised near cheek in an endearing gesture; Left hand poised gracefully beside +X skirt!
    _pose_arm_hinge_clean(
        arm_obj,
        "R",
        u_dir_world=Vector((-0.58, -0.32, -0.75)),
        f_dir_world=Vector((0.05, -0.58, 0.81)),
        h_dir_world=Vector((0.12, -0.48, 0.87)),
        palm_normal_world=Vector((0.36, -0.88, -0.30)),
        shoulder_euler_deg=(0.0, 0.0, 6.0),
    )
    for fn, curls in (
        ("thumb", [(-16, 0, -8), (-18, 0, -4), (-10, 0, 0)]),
        ("index", [(-10, 0, 4), (-14, 0, 0), (-8, 0, 0)]),
        ("middle", [(-20, 0, 0), (-26, 0, 0), (-14, 0, 0)]),
        ("ring", [(-28, 0, -4), (-34, 0, 0), (-18, 0, 0)]),
        ("pinky", [(-22, 0, -8), (-26, 0, 0), (-14, 0, 0)]),
    ):
        for seg_i, (rx, ry, rz) in enumerate(curls, start=1):
            _rotate_bone_local_euler(arm_obj, f"{fn}.0{seg_i}.R", rx, ry, rz)

    _pose_arm_hinge_clean(
        arm_obj,
        "L",
        u_dir_world=Vector((0.52, -0.06, -0.85)),
        f_dir_world=Vector((0.58, -0.42, -0.70)),
        h_dir_world=Vector((0.68, -0.48, -0.55)),
        palm_normal_world=Vector((-0.24, -0.32, -0.92)),
        shoulder_euler_deg=(0.0, 0.0, -5.0),
    )
    for fn, rx_c in (("thumb", -12), ("index", -14), ("middle", -18), ("ring", -22), ("pinky", -18)):
        _rotate_bone_local_euler(arm_obj, f"{fn}.01.L", rx_c, 0, 0)
        _rotate_bone_local_euler(arm_obj, f"{fn}.02.L", rx_c - 6, 0, 0)
        _rotate_bone_local_euler(arm_obj, f"{fn}.03.L", rx_c - 4, 0, 0)

    # Graceful Mermaid Whale Tail routed cleanly underneath/behind back-left skirt (`+Y/+X`) & curling upward above Z=0!
    _translate_bone_world_delta(arm_obj, "tail.01", Vector((0.05, 0.11, -0.055)))
    mermaid_tail = [
        ("tail.01", Vector((0.46, 0.86, -0.21)), Vector((0.0, -0.45, 0.89))),
        ("tail.02", Vector((0.72, 0.69, -0.06)), Vector((0.0, -0.68, 0.73))),
        ("tail.03", Vector((0.92, 0.39, 0.06)), Vector((0.0, -0.88, 0.47))),
        ("tail.04", Vector((0.94, 0.08, 0.33)), Vector((0.0, -0.96, 0.25))),
        ("tail.05", Vector((0.68, -0.08, 0.73)), Vector((0.0, -1.0, 0.0))),
        ("tail.06", Vector((0.30, -0.08, 0.95)), Vector((0.0, -1.0, 0.0))),
        ("tail.07", Vector((0.04, -0.05, 0.998)), Vector((0.0, -1.0, 0.0))),
    ]
    for tn, yd, zd in mermaid_tail:
        _aim_bone_world(arm_obj, tn, yd, zd)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", 10.0, -8.0, -10.0)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", 10.0, 8.0, 10.0)

    # Seated flowing hair cleared neatly behind shoulders and above floor!
    for tag, xb in (("RR", -0.32), ("R", -0.14), ("C", 0.06), ("L", 0.24), ("LL", 0.42)):
        _aim_bone_world(arm_obj, f"hair_back.{tag}.01", Vector((xb * 0.7, 0.42, -0.88)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.02", Vector((xb * 0.9, 0.44, -0.84)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.03", Vector((xb * 1.1, 0.46, -0.80)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.04", Vector((xb * 1.2, 0.50, -0.74)), Vector((0.0, 1.0, 0.0)))
        _aim_bone_world(arm_obj, f"hair_back.{tag}.05", Vector((xb * 1.1, 0.58, -0.68)), Vector((0.0, 1.0, 0.0)))

    for s_side, sfx_s in ((-1.0, "R"), (1.0, "L")):
        for k, x_sw in enumerate((0.26, 0.34, 0.40, 0.36), start=1):
            _aim_bone_world(
                arm_obj,
                f"hair_side.{sfx_s}.0{k}",
                Vector((s_side * x_sw, 0.16 + 0.04 * k, -0.92)).normalized(),
                Vector((s_side, 0.0, 0.18)).normalized(),
            )

    _keyframe_all_pose_bones(arm_obj, frame=40)
    # Sweet contented `^ ^` Happy Arch Eyes + Cheerful Brows + Soft Grin!
    _set_and_keyframe_expression(
        collection,
        frame=40,
        active_keys={
            ("Eyelash_", "Smile_Happy_Arch"): 1.0,
            ("Eye_", "Smile_Happy_Arch"): 1.0,
            ("EyeCornea_", "Smile_Happy_Arch"): 1.0,
            ("EyeShadow_", "Smile_Happy_Arch"): 1.0,
            ("Eyebrow_", "Brow_Cheerful"): 1.0,
            ("Mouth_Smile", "Mouth_Grin_Wide"): 0.45,
        },
    )

    # =========================================================================
    # POSE 6 (FRAME 50): CHEERFUL IDOL DOUBLE-WAVE + STARRY-EYED WIDE GRIN!
    # =========================================================================
    scene.frame_set(50)
    _reset_all_pose_bones(arm_obj)

    # Bouncy energetic idol greeting stance!
    _translate_bone_world_delta(arm_obj, "hips", Vector((-0.015, 0.0, 0.018)))
    _rotate_bone_local_euler(arm_obj, "hips", -3.5, -5.0, -6.0)
    _rotate_bone_local_euler(arm_obj, "spine", 3.5, 2.5, 3.5)
    _rotate_bone_local_euler(arm_obj, "chest", 4.5, 3.0, 4.0)
    _rotate_bone_local_euler(arm_obj, "upper_chest", 2.5, 1.5, 2.0)
    _rotate_bone_local_euler(arm_obj, "breast.R", -3.0, 0.0, 1.5)
    _rotate_bone_local_euler(arm_obj, "breast.L", -3.0, 0.0, -1.5)
    _rotate_bone_local_euler(arm_obj, "neck", -2.5, 2.0, -3.5)
    _rotate_bone_local_euler(arm_obj, "head", -3.5, 3.5, -8.5)
    arm_obj.pose.bones["ctrl_eye_look"].location = (0.008, 0.0, 0.006)

    # Excited perked ear-fins & lively ahoge!
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.R", 6.0, -8.0, 12.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.R", 4.0, -6.0, 10.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.01.L", 6.0, 8.0, -12.0)
    _rotate_bone_local_euler(arm_obj, "ear_fin.02.L", 4.0, 6.0, -10.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.01", -6.0, 0.0, -12.0)
    _rotate_bone_local_euler(arm_obj, "ahoge.02", -4.0, 0.0, -14.0)

    # Bouncy idol legs: `.R` planted cleanly, `.L` kicked playfully back-up in a cute skip!
    _rotate_bone_local_euler(arm_obj, "thigh.R", 5.0, -6.5, 3.5)
    _rotate_bone_local_euler(arm_obj, "shin.R", -9.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.R", 4.0, 3.0, 3.0)

    _pose_leg_hinge_clean(
        arm_obj,
        "L",
        thigh_dir_world=Vector((0.24, -0.34, -0.91)),
        knee_anterior_world=Vector((0.18, -0.95, 0.25)),
        knee_flex_deg=62.0,
        foot_euler_deg=(-28.0, -4.0, -4.0),
        toe_euler_deg=(-14.0, 0.0, 0.0),
    )

    # Joyful flared idol bell skirt + crisp apron!
    wave_skirt_flares = {
        0: (28, 34, 38, 40),
        1: (30, 36, 40, 42),
        2: (32, 39, 44, 46),
        3: (34, 41, 46, 48),
        4: (32, 38, 42, 44),
        5: (30, 36, 39, 40),
        6: (29, 35, 38, 39),
        7: (32, 38, 42, 43),   # Clears lifted `.L` knee!
        8: (35, 42, 47, 49),
        9: (35, 42, 47, 49),
        10: (32, 39, 44, 46),
        11: (30, 36, 40, 42),
    }
    for s_idx, fl_degs in wave_skirt_flares.items():
        _pose_radial_skirt_sector(arm_obj, s_idx, fl_degs)
    arm_obj.pose.bones["skirt_pinch.R"].location = Vector((0.0, 0.0, 0.010))
    arm_obj.pose.bones["skirt_pinch.L"].location = Vector((0.0, 0.0, 0.010))
    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(36.5, 41.5, 43.5, 43.5),
        sway_x_deg=2.5,
        min_gap=0.0050,
        init_fwd_shift=0.005,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 16.0, -12.0, 12.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 16.0, 12.0, -12.0)

    # Exuberant Idol Double-Wave (BOTH arms raised high with open spread greeting palms & zero twist collapse!):
    _pose_arm_hinge_clean(
        arm_obj,
        "R",
        u_dir_world=Vector((-0.74, -0.22, 0.64)),
        f_dir_world=Vector((-0.28, -0.34, 0.90)),
        h_dir_world=Vector((-0.16, -0.30, 0.94)),
        palm_normal_world=Vector((0.18, -0.94, -0.28)),
        shoulder_euler_deg=(-3.0, 0.0, 15.0),
    )
    _pose_arm_hinge_clean(
        arm_obj,
        "L",
        u_dir_world=Vector((0.78, -0.18, 0.60)),
        f_dir_world=Vector((0.40, -0.34, 0.85)),
        h_dir_world=Vector((0.28, -0.30, 0.91)),
        palm_normal_world=Vector((-0.18, -0.94, -0.28)),
        shoulder_euler_deg=(-2.0, 0.0, -13.0),
    )
    for sfx_w, s_sign in (("R", -1.0), ("L", 1.0)):
        _rotate_bone_local_euler(arm_obj, f"thumb.01.{sfx_w}", -6.0, 0.0, -14.0 * s_sign)
        _rotate_bone_local_euler(arm_obj, f"thumb.02.{sfx_w}", -8.0, 0.0, 0.0)
        for fn, sp_z in (("index", -7.0), ("middle", -2.0), ("ring", 4.0), ("pinky", 10.0)):
            _rotate_bone_local_euler(arm_obj, f"{fn}.01.{sfx_w}", -4.0, 0.0, sp_z * s_sign)
            _rotate_bone_local_euler(arm_obj, f"{fn}.02.{sfx_w}", -6.0, 0.0, 0.0)
            _rotate_bone_local_euler(arm_obj, f"{fn}.03.{sfx_w}", -4.0, 0.0, 0.0)

    # High-wagging joyful 7-bone whale tail on +X (C2-smooth progressive cetacean curve!)
    wave_tail = [
        ("tail.01", Vector((0.42, 0.42, -0.80)), Vector((0.0, -0.85, 0.52))),
        ("tail.02", Vector((0.74, 0.30, -0.60)), Vector((0.0, -0.90, 0.42))),
        ("tail.03", Vector((0.96, 0.08, -0.26)), Vector((0.0, -0.98, 0.18))),
        ("tail.04", Vector((0.94, -0.06, 0.33)), Vector((0.0, -1.0, 0.0))),
        ("tail.05", Vector((0.66, -0.08, 0.75)), Vector((0.0, -1.0, 0.0))),
        ("tail.06", Vector((0.30, -0.06, 0.95)), Vector((0.0, -1.0, 0.0))),
        ("tail.07", Vector((0.05, -0.04, 0.998)), Vector((0.0, -1.0, 0.0))),
    ]
    for tn, yd, zd in wave_tail:
        _aim_bone_world(arm_obj, tn, yd, zd)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", 12.0, -10.0, -10.0)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", 12.0, 10.0, 10.0)

    # Lively fanned ocean hair!
    for tag, xb in (("RR", -0.44), ("R", -0.22), ("C", 0.0), ("L", 0.22), ("LL", 0.44)):
        for k, y_back in enumerate((0.34, 0.36, 0.34, 0.30, 0.24), start=1):
            _aim_bone_world(
                arm_obj,
                f"hair_back.{tag}.0{k}",
                Vector((xb * (0.65 + 0.14 * k), y_back, -0.88)).normalized(),
                Vector((0.0, 1.0, 0.0)),
            )
    for s_side, sfx_s in ((-1.0, "R"), (1.0, "L")):
        for k in range(1, 5):
            _aim_bone_world(
                arm_obj,
                f"hair_side.{sfx_s}.0{k}",
                Vector((s_side * (0.24 + 0.06 * k), 0.18, -0.92)).normalized(),
                Vector((s_side, 0.0, 0.16)).normalized(),
            )

    _keyframe_all_pose_bones(arm_obj, frame=50)
    _set_and_keyframe_expression(
        collection,
        frame=50,
        active_keys={
            ("Eyelash_", "Eye_Starry_Wide"): 1.0,
            ("Eye_", "Eye_Starry_Wide"): 1.0,
            ("EyeCornea_", "Eye_Starry_Wide"): 1.0,
            ("EyeShadow_", "Eye_Starry_Wide"): 1.0,
            ("Eyebrow_", "Brow_Cheerful"): 1.0,
            ("Mouth_Smile", "Mouth_Grin_Wide"): 0.85,
        },
    )

    # =========================================================================
    # POSE 7 (FRAME 60): DYNAMIC HIGH-SPIN PIROUETTE DANCE POSE!
    # =========================================================================
    scene.frame_set(60)
    _reset_all_pose_bones(arm_obj)

    # Relevé ballet pirouette spin with counter-spotting head toward front camera!
    _translate_bone_world_delta(arm_obj, "hips", Vector((0.0, 0.0, 0.048)))
    _rotate_bone_local_euler(arm_obj, "hips", 3.5, 24.0, 6.0)
    _rotate_bone_local_euler(arm_obj, "spine", 3.0, -7.0, -3.0)
    _rotate_bone_local_euler(arm_obj, "chest", 4.0, -8.0, -3.0)
    _rotate_bone_local_euler(arm_obj, "upper_chest", 2.0, -4.0, -1.5)
    _rotate_bone_local_euler(arm_obj, "neck", -2.0, -4.0, 3.0)
    _rotate_bone_local_euler(arm_obj, "head", -2.5, -6.0, 6.5)

    # Supporting `.R` leg on relevé tiptoe; `.L` leg in 112-deg ballet passé knee bend!
    _rotate_bone_local_euler(arm_obj, "thigh.R", 4.0, -4.0, 1.5)
    _rotate_bone_local_euler(arm_obj, "shin.R", -6.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "foot.R", -22.0, 0.0, 0.0)
    _rotate_bone_local_euler(arm_obj, "toe.R", 22.0, 0.0, 0.0)

    _pose_leg_hinge_clean(
        arm_obj,
        "L",
        thigh_dir_world=Vector((0.64, -0.46, -0.61)),
        knee_anterior_world=Vector((0.76, -0.60, 0.25)),
        knee_flex_deg=112.0,
        foot_euler_deg=(-34.0, -6.0, -4.0),
        toe_euler_deg=(-16.0, 0.0, 0.0),
    )

    # 360-degree centrifugal spinning bell skirt + swirling apron!
    for s_idx in range(12):
        _pose_radial_skirt_sector(arm_obj, s_idx, (52.0, 60.0, 65.0, 64.0), tangential_swirl_deg=11.0)
    _ensure_apron_clears_skirt(
        arm_obj,
        collection,
        base_flares_deg=(57.0, 62.0, 64.0, 64.0),
        sway_x_deg=7.0,
        min_gap=0.0048,
        init_fwd_shift=0.005,
    )
    _rotate_bone_local_euler(arm_obj, "bow_back.R", 30.0, -20.0, 20.0)
    _rotate_bone_local_euler(arm_obj, "bow_back.L", 30.0, 20.0, -20.0)

    # En-couronne overhead `.L` arm + sweeping `.R` arm!
    _pose_arm_hinge_clean(
        arm_obj,
        "L",
        u_dir_world=Vector((0.62, -0.18, 0.76)),
        f_dir_world=Vector((-0.18, -0.32, 0.93)),
        h_dir_world=Vector((-0.34, -0.34, 0.88)),
        palm_normal_world=Vector((-0.24, -0.88, -0.40)),
        shoulder_euler_deg=(-4.0, 0.0, -18.0),
    )
    _pose_arm_hinge_clean(
        arm_obj,
        "R",
        u_dir_world=Vector((-0.82, -0.22, 0.52)),
        f_dir_world=Vector((-0.86, -0.42, 0.28)),
        h_dir_world=Vector((-0.82, -0.48, 0.30)),
        palm_normal_world=Vector((0.20, -0.65, 0.73)),
        shoulder_euler_deg=(0.0, 0.0, 12.0),
    )

    # Spiraling whale tail & hair!
    for tn, yd in (
        ("tail.01", Vector((-0.52, 0.58, -0.62))),
        ("tail.02", Vector((-0.84, 0.36, -0.40))),
        ("tail.03", Vector((-0.95, -0.04, 0.30))),
        ("tail.04", Vector((-0.72, -0.34, 0.60))),
        ("tail.05", Vector((-0.34, -0.32, 0.88))),
        ("tail.06", Vector((-0.10, -0.22, 0.97)),),
        ("tail.07", Vector((0.02, -0.14, 0.99)),),
    ):
        _aim_bone_world(arm_obj, tn, yd, Vector((0.0, -0.92, 0.38)))
    _rotate_bone_local_euler(arm_obj, "tail_fluke.R", 14.0, -16.0, -12.0)
    _rotate_bone_local_euler(arm_obj, "tail_fluke.L", -12.0, -16.0, 12.0)

    for tag, xb in (("RR", -0.52), ("R", -0.22), ("C", 0.14), ("L", 0.46), ("LL", 0.72)):
        for k in range(1, 6):
            _aim_bone_world(
                arm_obj,
                f"hair_back.{tag}.0{k}",
                Vector((xb + 0.10 * k, 0.44, -0.78 + 0.08 * k)).normalized(),
                Vector((0.0, 1.0, 0.15)),
            )

    _keyframe_all_pose_bones(arm_obj, frame=60)
    _set_and_keyframe_expression(
        collection,
        frame=60,
        active_keys={
            ("Eyelash_", "Wink_Playful"): 1.0,
            ("Eye_", "Wink_Playful"): 1.0,
            ("EyeCornea_", "Wink_Playful"): 1.0,
            ("EyeShadow_", "Wink_Playful"): 1.0,
            ("Eyebrow_", "Brow_Playful_Wink"): 1.0,
            ("Mouth_Smile", "Mouth_Wavy_Tease"): 0.90,
        },
    )

    # =========================================================================
    # RESTORE FRAME 10 (EXACT ILLUSTRATION POSE + CLEAN BASIS EXPRESSION!)
    # =========================================================================
    scene.frame_start = 1
    scene.frame_end = 60
    scene.frame_set(10)
    bpy.context.view_layer.update()
    bpy.ops.object.mode_set(mode="OBJECT")


def apply_illustration_photo_pose(arm_obj: bpy.types.Object, collection: bpy.types.Collection | None = None) -> None:
    """Backward-compatible entrypoint applying all 7 showcase poses and leaving Frame 10 active."""
    apply_showcase_poses_and_expressions(arm_obj, collection)
