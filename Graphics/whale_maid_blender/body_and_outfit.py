"""AAA Anime Body, 5-Finger Articulated Hands, Two-Tone Whale Tail, Mary Jane Shoes & Couture Maid Outfit."""

from __future__ import annotations
import math
import bpy
import bmesh
from mathutils import Vector, Matrix

from mesh_utils import (
    link_object,
    shade_smooth,
    add_subsurf,
    add_solidify,
    create_lofted_mesh,
    create_pleated_ruffle_strip,
    create_ribbon_bow,
)
from materials import apply_anime_outline
try:
    from textures_gen import WHALE_UV_CENTER, WHALE_UV_SCALE
except ImportError:
    WHALE_UV_CENTER = (0.426, 0.168)
    WHALE_UV_SCALE = 0.148

SKIRT_Z_TOP = 0.960
SKIRT_Z_BOT = 0.308


# =============================================================================
# SHARED RIG & ANATOMY JOINT LANDMARKS (Symmetric Rest A-Pose, Z-up, -Y Front)
# =============================================================================
A_POSE_ANGLE = math.radians(38.0)  # 38 deg downward from horizontal -> comfortable rigging A-pose

HIP_X = 0.072
HIP_Z = 0.785
KNEE_Z = 0.435
ANKLE_Z = 0.086
TOE_Z = 0.024


def get_arm_landmarks(side: float) -> dict[str, any]:
    """Compute exact 3D joint positions for arm & all 5 fingers (side=-1.0 Right, +1.0 Left)."""
    clav = Vector((side * 0.048, 0.002, 1.258))
    shld = Vector((side * 0.138, 0.006, 1.238))

    # Upper arm axis (38 deg downward A-pose, tiny backward offset at elbow for natural IK pole)
    u_dir = Vector((side * math.cos(A_POSE_ANGLE), 0.025, -math.sin(A_POSE_ANGLE))).normalized()
    elbow = shld + u_dir * 0.212

    # Forearm axis (slight natural 5 deg forward bend toward -Y)
    f_dir = Vector((side * math.cos(A_POSE_ANGLE + 0.03), -0.085, -math.sin(A_POSE_ANGLE + 0.03))).normalized()
    wrist = elbow + f_dir * 0.192

    ax_len = f_dir
    ax_wid = Vector((0.0, -1.0, 0.0))  # thumb/index on front (-Y) side, pinky on back (+Y) side
    ax_wid = (ax_wid - ax_len * ax_wid.dot(ax_len)).normalized()
    ax_palm = ax_len.cross(ax_wid).normalized()
    if ax_palm.z > 0.0:
        ax_palm = -ax_palm

    palm_len = 0.056
    hand_tip = wrist + ax_len * palm_len

    finger_specs = [
        ("index", 0.0185, 0.055, 0.08, 0.0052),
        ("middle", 0.0065, 0.061, 0.01, 0.0054),
        ("ring", -0.0058, 0.056, -0.05, 0.0050),
        ("pinky", -0.0172, 0.045, -0.12, 0.0044),
    ]
    fingers: dict[str, list[Vector]] = {}
    finger_radii: dict[str, float] = {}
    for fname, w_off, flen, splay, r0 in finger_specs:
        arch = -0.0022 * ((w_off / 0.018) ** 2)
        knuckle = wrist + ax_len * (palm_len - 0.003 * abs(w_off / 0.018)) + ax_wid * w_off - ax_palm * arch
        f_axis = (ax_len * math.cos(splay) + ax_wid * math.sin(splay) + ax_palm * 0.06).normalized()
        j1 = knuckle + f_axis * (flen * 0.44)
        j2 = j1 + (f_axis + ax_palm * 0.05).normalized() * (flen * 0.31)
        j3 = j2 + (f_axis + ax_palm * 0.09).normalized() * (flen * 0.25)
        fingers[fname] = [knuckle, j1, j2, j3]
        finger_radii[fname] = r0

    t_base = wrist + ax_len * 0.016 + ax_wid * 0.021 + ax_palm * 0.008
    t_dir1 = (ax_len * 0.68 + ax_wid * 0.62 + ax_palm * 0.38).normalized()
    t_j1 = t_base + t_dir1 * 0.024
    t_dir2 = (ax_len * 0.80 + ax_wid * 0.42 + ax_palm * 0.22).normalized()
    t_j2 = t_j1 + t_dir2 * 0.019
    t_j3 = t_j2 + (ax_len * 0.88 + ax_wid * 0.25 + ax_palm * 0.10).normalized() * 0.015
    fingers["thumb"] = [t_base, t_j1, t_j2, t_j3]
    finger_radii["thumb"] = 0.0058

    return {
        "clavicle": clav,
        "shoulder": shld,
        "elbow": elbow,
        "wrist": wrist,
        "hand_tip": hand_tip,
        "ax_len": ax_len,
        "ax_wid": ax_wid,
        "ax_palm": ax_palm,
        "fingers": fingers,
        "finger_radii": finger_radii,
    }


def _eval_torso_point(theta: float, z: float, extra_offset: float = 0.0) -> Vector:
    """Evaluate exact smooth feminine anime torso + sculpted rounded bust & cinched corset point."""
    prof_table = [
        (0.920, 0.102, 0.078, 0.082, 0.004),
        (0.960, 0.085, 0.066, 0.070, 0.005),  # Trim cinched Victorian hourglass waist
        (1.025, 0.091, 0.072, 0.075, 0.005),  # High-waist corset taper
        (1.086, 0.098, 0.079, 0.079, 0.004),  # Crisp high-waist corset rim / underbust tuck base
        (1.104, 0.110, 0.116, 0.082, 0.003),  # Sculpted rounded lower-bust overhang shelf
        (1.138, 0.119, 0.137, 0.084, 0.003),  # Graceful feminine anime bust apex
        (1.182, 0.114, 0.109, 0.083, 0.004),  # Soft teardrop upper-bust slope
        (1.225, 0.112, 0.079, 0.077, 0.005),  # Upper chest contour
        (1.258, 0.113, 0.066, 0.070, 0.006),  # Collarbone base
        (1.285, 0.050, 0.045, 0.047, 0.006),  # Neck base
    ]

    if z <= prof_table[0][0]:
        _, rx, ryf, ryb, yc = prof_table[0]
    elif z >= prof_table[-1][0]:
        _, rx, ryf, ryb, yc = prof_table[-1]
    else:
        rx = ryf = ryb = yc = 0.0
        for idx in range(len(prof_table) - 1):
            z0, rx0, ryf0, ryb0, yc0 = prof_table[idx]
            z1, rx1, ryf1, ryb1, yc1 = prof_table[idx + 1]
            if z0 <= z <= z1:
                t = (z - z0) / (z1 - z0)
                ts = t * t * (3.0 - 2.0 * t)
                rx = rx0 + (rx1 - rx0) * ts
                ryf = ryf0 + (ryf1 - ryf0) * ts
                ryb = ryb0 + (ryb1 - ryb0) * ts
                yc = yc0 + (yc1 - yc0) * ts
                break

    # Asymmetric vertical envelope: crisp underbust tuck above Z=1.086, soft slope to upper chest Z=1.20
    if z >= 1.085:
        bust_band = math.exp(-((z - 1.138) / 0.046) ** 2) * min(1.0, (z - 1.085) / 0.018)
    else:
        bust_band = 0.0

    dx = -math.sin(theta)
    dy = math.cos(theta)
    frontness = max(0.0, -dy)

    ry = ryf * frontness + ryb * (1.0 - frontness)
    px = (rx + extra_offset) * dx
    py = yc + (ry + extra_offset) * dy

    if frontness > 0.08 and bust_band > 0.005:
        cup = math.exp(-(((abs(dx) - 0.44) / 0.35) ** 2))
        center_dip = math.exp(-((dx / 0.18) ** 2))
        py -= (0.022 * cup - 0.0045 * center_dip) * bust_band * (frontness ** 0.85)
        # Subtle lateral cup fullness so front-view silhouette curves gracefully at bust height
        if abs(dx) > 1e-4:
            px += (0.0085 * (1.0 if dx > 0.0 else -1.0) * cup) * bust_band * (frontness ** 0.75)

    return Vector((px, py, z))


def eval_torso_ring(z: float, n_u: int = 56, extra_offset: float = 0.0) -> list[Vector]:
    """Evaluate anatomical feminine anime torso + bust cross-section at height z."""
    return [_eval_torso_point((i / n_u) * 2.0 * math.pi, z, extra_offset) for i in range(n_u)]


def _dense_limb_samples(n_total: int, joint_center: float = 0.54, joint_width: float = 0.10) -> list[float]:
    """Generate monotonically increasing s in [0, 1] with extra edge-loop density around a bending joint."""
    raw: list[float] = []
    val = 0.0
    for i in range(n_total):
        u = i / (n_total - 1)
        # Smaller step near joint_center -> denser edge loops right across elbow / knee!
        density = 1.0 + 1.45 * math.exp(-(((u - joint_center) / joint_width) ** 2))
        if i > 0:
            val += 1.0 / density
        raw.append(val)
    inv = 1.0 / raw[-1]
    return [v * inv for v in raw]


def build_neck_and_upper_skin(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Build smooth slender neck + dainty bare cold-shoulders, dense deformation arms & 5-finger hands."""
    objs: list[bpy.types.Object] = []

    # 1. Slender Anime Neck (from deep inside bodice Z=1.248 into skull base Z=1.374 — 100% closed solid!)
    neck_rings: list[list[Vector]] = []
    n_u = 56
    for j in range(32):
        t = j / 31.0
        z = 1.248 + 0.126 * t
        flare = 1.0 + 0.64 * ((max(0.0, 0.34 - t) / 0.34) ** 1.8)
        rx = 0.0325 * flare
        ry = 0.0315 * flare
        yc = 0.008 - 0.004 * t
        ring = []
        for i in range(n_u):
            th = (i / n_u) * 2.0 * math.pi
            # Subtle clavicle sternocleidomastoid hollow near base front
            clav_dip = 0.0012 * max(0.0, -math.cos(th)) * math.cos(th * 2.0) * max(0.0, 1.0 - t * 3.2)
            ring.append(Vector((-rx * math.sin(th), yc + ry * math.cos(th) + clav_dip, z)))
        neck_rings.append(ring)

    neck_obj = create_lofted_mesh(
        name="Body_Neck",
        rings=neck_rings,
        cyclic_u=True,
        cap_start=True,
        cap_end=True,
        material=mats["skin"],
        collection=collection,
    )
    neck_obj.data.materials.append(mats["neck_shadow"])
    for poly in neck_obj.data.polygons:
        u_chin = poly.center.x / 0.033
        if poly.center.z > 1.328 + 0.008 * (u_chin * u_chin) and poly.center.y < 0.004:
            poly.material_index = 1
    add_subsurf(neck_obj, levels=1, render_levels=2)
    apply_anime_outline(neck_obj, mats["outline_skin"], thickness=0.0010)
    objs.append(neck_obj)

    # 2. Sleek Cylindrical Cold-Shoulder & Arm Skin (r ~ 0.023-0.025m + +7mm distal wrist-socket plug!)
    s_samples = _dense_limb_samples(46, joint_center=0.56, joint_width=0.09)
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        lm = get_arm_landmarks(side)
        shld = lm["shoulder"]
        elbow = lm["elbow"]
        wrist = lm["wrist"]

        arm_rings: list[list[Vector]] = []
        n_circ = 28
        p_root = Vector((side * 0.088, 0.006, 1.246))
        u_dir = (elbow - shld).normalized()
        f_dir = (wrist - elbow).normalized()
        wrist_ext = wrist + f_dir * 0.0070

        for s in s_samples:
            if s < 0.18:
                ts = s / 0.18
                center = p_root.lerp(shld, ts)
                axis = (shld - p_root).normalized().lerp(u_dir, ts).normalized()
                # Sleek, cylindrical bishoujo shoulder/deltoid (~0.024-0.025m, zero sausage bulge!)
                rad = 0.0252 - 0.0008 * ts
            elif s < 0.56:
                ts = (s - 0.18) / 0.38
                center = shld.lerp(elbow, ts)
                axis = u_dir.lerp(f_dir, max(0.0, (ts - 0.82) / 0.18)).normalized()
                rad = 0.0244 - 0.0024 * (ts ** 0.90)
            else:
                ts = (s - 0.56) / 0.44
                center = elbow.lerp(wrist_ext, ts)
                axis = f_dir
                if ts <= 0.94:
                    tw = ts / 0.94
                    rad = 0.0220 - 0.0038 * (tw ** 0.88)
                else:
                    tp = (ts - 0.94) / 0.06
                    rad = 0.0182 - 0.0028 * (tp * tp)

            ref_up = Vector((0.0, 0.0, 1.0))
            b1 = axis.cross(ref_up).normalized()
            b2 = b1.cross(axis).normalized()
            ring = []
            for i in range(n_circ):
                ang = (i / n_circ) * 2.0 * math.pi
                r_b1 = rad * 0.98
                r_b2 = rad * 1.00
                ring.append(center + b1 * (r_b1 * math.cos(ang)) + b2 * (r_b2 * math.sin(ang)))
            arm_rings.append(ring)

        arm_obj = create_lofted_mesh(
            name=f"Body_Arm_{sfx}",
            rings=arm_rings,
            cyclic_u=True,
            cap_start=True,
            cap_end=True,
            material=mats["skin"],
            collection=collection,
        )
        add_subsurf(arm_obj, levels=1, render_levels=2)
        apply_anime_outline(arm_obj, mats["outline_skin"], thickness=0.00088, offset=-1.0)
        objs.append(arm_obj)

        # 3. Sculpted Dainty 5-Finger Anime Hand
        objs.extend(_build_dainty_hand(side, sfx, lm, mats, collection))

    return objs


def _build_dainty_hand(
    side: float,
    sfx: str,
    lm: dict,
    mats: dict,
    collection: bpy.types.Collection,
) -> list[bpy.types.Object]:
    """Build a sculpted feminine anime palm + 5 slender tapered fingers with dense phalanx joint loops."""
    wrist: Vector = lm["wrist"]
    ax_len: Vector = lm["ax_len"]
    ax_wid: Vector = lm["ax_wid"]
    ax_palm: Vector = lm["ax_palm"]

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    def add_tube(pts: list[Vector], radii: list[tuple[float, float]], up_hint: Vector) -> None:
        m = 14
        v_rings = []
        for idx, (c, (rw, rp)) in enumerate(zip(pts, radii)):
            p_prev = pts[max(0, idx - 1)]
            p_next = pts[min(len(pts) - 1, idx + 1)]
            tang = (p_next - p_prev).normalized()
            b_p = (up_hint - tang * up_hint.dot(tang)).normalized()
            b_w = tang.cross(b_p).normalized()
            v_ring = []
            for k in range(m):
                ang = (k / m) * 2.0 * math.pi
                # Softly flattened dorsal finger/palm back vs rounded palmar pad
                sin_a = math.sin(ang)
                pad = rp * (0.90 if sin_a < 0.0 else 1.06)
                v_ring.append(bm.verts.new(c + b_w * (rw * math.cos(ang)) + b_p * (pad * sin_a)))
            v_rings.append(v_ring)

        for j in range(len(v_rings) - 1):
            for k in range(m):
                kn = (k + 1) % m
                f = bm.faces.new((v_rings[j][k], v_rings[j][kn], v_rings[j + 1][kn], v_rings[j + 1][k]))
                f.smooth = True
                for loop in f.loops:
                    loop[uv_layer].uv = (0.5, 0.5)

        c0 = bm.verts.new(pts[0])
        for k in range(m):
            kn = (k + 1) % m
            f = bm.faces.new((c0, v_rings[0][kn], v_rings[0][k]))
            f.smooth = True
        ce = bm.verts.new(pts[-1] + (pts[-1] - pts[-2]).normalized() * (radii[-1][0] * 0.58))
        for k in range(m):
            kn = (k + 1) % m
            f = bm.faces.new((v_rings[-1][k], v_rings[-1][kn], ce))
            f.smooth = True

    # Contoured dainty anime palm + -10mm cylindrical wrist-socket overlap into distal forearm!
    palm_pts = []
    palm_radii = []
    for k in range(12):
        t = k / 11.0
        pos = wrist + ax_len * (-0.010 + 0.068 * t) + ax_palm * (0.0016 * math.sin(max(0.0, (t - 0.15) / 0.85) * math.pi))
        t_palm = max(0.0, (t - 0.16) / 0.84)
        wrist_blend = max(0.0, 1.0 - t / 0.24)
        rw = 0.0182 + 0.0072 * math.sin(t_palm * math.pi * 0.66)
        rp_palm = 0.0132 - 0.0038 * (t_palm ** 1.1)
        rp = rp_palm * (1.0 - wrist_blend) + 0.0168 * wrist_blend
        if k == 11:
            rw *= 0.88
            rp *= 0.78
        palm_pts.append(pos)
        palm_radii.append((rw, rp))
    add_tube(palm_pts, palm_radii, ax_palm)

    # All 5 delicate tapered anime fingers (14 rings per finger -> silky joint bending!)
    for fname, j_pts in lm["fingers"].items():
        r0 = lm["finger_radii"][fname]
        f_pts: list[Vector] = []
        f_rads: list[tuple[float, float]] = []
        root_ext = j_pts[0] - (j_pts[1] - j_pts[0]).normalized() * 0.007
        dense_ctrl = [root_ext, j_pts[0], j_pts[1], j_pts[2], j_pts[3]]
        seg_samples = [2, 4, 4, 3]
        total_n = sum(seg_samples) + 1
        idx_run = 0
        for seg_i, ns in enumerate(seg_samples):
            pa, pb = dense_ctrl[seg_i], dense_ctrl[seg_i + 1]
            start_k = 0 if seg_i == 0 else 1
            for kk in range(start_k, ns + 1):
                u_s = kk / ns
                s_all = idx_run / (total_n - 1)
                idx_run += 1
                f_pts.append(pa.lerp(pb, u_s))
                taper = 1.0 - 0.44 * (s_all ** 1.22)
                if s_all > 0.88:
                    taper *= 0.66 + 0.34 * ((1.0 - s_all) / 0.12)
                f_rads.append((r0 * taper, r0 * 0.88 * taper))
        add_tube(f_pts, f_rads, ax_palm)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(f"Body_Hand_{sfx}")
    bm.to_mesh(mesh)
    bm.free()

    hand_obj = bpy.data.objects.new(f"Body_Hand_{sfx}", mesh)
    hand_obj.data.materials.append(mats["skin"])
    shade_smooth(hand_obj)
    add_subsurf(hand_obj, levels=1, render_levels=2)
    apply_anime_outline(hand_obj, mats["outline_skin"], thickness=0.00085, offset=-1.0)
    return [link_object(hand_obj, collection)]


def _princess_seam_theta_offset(z: float) -> float:
    """Half-angular width (around front theta=pi) of the wide rounded white pintuck blouse panel."""
    if z < 1.088:
        t = max(0.0, (z - 0.942) / (1.088 - 0.942))
        return 0.72 + 0.08 * (t ** 1.1)
    if z <= 1.242:
        # Wide, rounded feminine anime bust spanning out to slender dark-navy suspender straps!
        tb = (z - 1.088) / (1.242 - 1.088)
        cup_swell = math.sin(tb * math.pi) ** 0.75
        return 0.80 + 0.13 * cup_swell - 0.14 * (tb ** 1.45)
    # Upper collar yoke convergence
    ty = min(1.0, (z - 1.242) / (1.276 - 1.242))
    return 0.66 * (1.0 - 0.30 * ty)


def build_bodice_collar_and_sleeves(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Build sculpted feminine bust pintuck blouse, high-waist corset + 3D piping, collar+brooch & balloon puff sleeves."""
    objs: list[bpy.types.Object] = []

    # =========================================================================
    # 1. SEAM-ALIGNED COUTURE BODICE (Wide Rounded Anime Bust + Horizontal Corset Rim + Cinched Waist!)
    # =========================================================================
    n_u = 104
    i_arm_r0, i_strap_r = 18, 29
    i_seam_r = 34
    i_seam_l = 70
    i_strap_l, i_arm_l1 = 75, 86
    n_front_cols = i_seam_l - i_seam_r  # 36 columns across wide feminine front blouse!

    # Vertical ring layout (n_z = 56), with j_underbust = 22 locked to Z=1.088 high-waist corset seam!
    n_z = 56
    j_underbust = 22
    j_armhole = 32
    j_sweetheart = 49

    def _outer_strap_theta_offset(z: float) -> float:
        """Half-angular width (from front theta=pi) of the outer edge of the dark-navy shoulder strap."""
        if z <= 1.135:
            return 1.20
        tb = min(1.0, (z - 1.135) / (1.276 - 1.135))
        return 1.20 - 0.38 * (tb ** 0.85)

    def ring_z_at(j: int, u_blouse: float) -> float:
        """Compute seam-aligned Z height; u_blouse in [-1, 1] across front blouse."""
        z_ub = 1.088 - 0.006 * (1.0 - min(1.0, u_blouse * u_blouse))
        if j <= j_underbust:
            tj = j / j_underbust
            return 0.942 + (z_ub - 0.942) * tj
        if j <= j_sweetheart:
            tj = (j - j_underbust) / (j_sweetheart - j_underbust)
            z_top = 1.244 + 0.006 * math.cos(min(1.0, abs(u_blouse)) * math.pi * 0.5)
            return z_ub + (z_top - z_ub) * tj
        tj = (j - j_sweetheart) / (n_z - 1 - j_sweetheart)
        z_top = 1.244 + 0.006 * math.cos(min(1.0, abs(u_blouse)) * math.pi * 0.5)
        return z_top + (1.276 - z_top) * tj

    def _blouse_pleat_lift(u_b: float, tj_b: float) -> float:
        """Evaluate physical 3D blouse placket + 8 vertical pintuck pleats + sculpted underbust gather tuck."""
        fade_z = math.sin(min(1.0, max(0.0, tj_b)) * math.pi) ** 0.45
        placket = 0.0028 * math.exp(-((u_b / 0.085) ** 4))
        tuck_ridges = 0.0
        for tuck_u in (0.17, 0.36, 0.57, 0.79):
            tuck_ridges += 0.0036 * math.exp(-(((abs(u_b) - tuck_u) / 0.044) ** 2))
        # Sculpted underbust fabric gather tuck right above the Z=1.088 corset rim!
        gather_env = math.exp(-(((tj_b - 0.08) / 0.075) ** 2)) * (1.0 if tj_b >= 0.0 else 0.0)
        ub_gather = 0.0024 * (0.5 + 0.5 * math.cos(u_b * math.pi * 9.0)) * gather_env * (1.0 - 0.4 * (u_b * u_b))
        return (placket + tuck_ridges) * fade_z + ub_gather

    def theta_at(i: int, z_ref: float) -> tuple[float, float]:
        """Return (theta in [0, 2*pi], u_blouse where [-1, +1] is inside princess seams)."""
        half_th = _princess_seam_theta_offset(z_ref)
        outer_th = max(half_th + 0.15, _outer_strap_theta_offset(z_ref))
        th_strap_r = math.pi - outer_th
        th_strap_l = math.pi + outer_th
        if i <= i_strap_r:
            t_s = i / i_strap_r
            return t_s * th_strap_r, -1.5 - (1.0 - t_s)
        if i < i_seam_r:
            t_s = (i - i_strap_r) / (i_seam_r - i_strap_r)
            return th_strap_r + t_s * ((math.pi - half_th) - th_strap_r), -1.5 + 0.5 * t_s
        if i <= i_seam_l:
            u_b = ((i - i_seam_r) / n_front_cols) * 2.0 - 1.0
            return math.pi + u_b * half_th, u_b
        if i <= i_strap_l:
            t_s = (i - i_seam_l) / (i_strap_l - i_seam_l)
            return (math.pi + half_th) + t_s * (th_strap_l - (math.pi + half_th)), 1.0 + 0.5 * t_s
        t_s = (i - i_strap_l) / (n_u - i_strap_l)
        return th_strap_l + t_s * (2.0 * math.pi - th_strap_l), 1.5 + t_s

    rings: list[list[Vector]] = []
    for j in range(n_z):
        z_nom = 0.942 + (1.276 - 0.942) * (j / (n_z - 1))
        ring: list[Vector] = []
        for i in range(n_u):
            _, ub0 = theta_at(i, z_nom)
            ub_clamped = max(-1.2, min(1.2, ub0))
            z = ring_z_at(j, ub_clamped if abs(ub0) <= 1.05 else 1.0)
            th, u_b = theta_at(i, z)

            p = _eval_torso_point(th, z, extra_offset=0.0026)

            # Sculpt crisp vertical pintuck knife-pleats + underbust gather tuck + center placket on white blouse bust!
            if j_underbust <= j <= j_sweetheart and abs(u_b) <= 1.0:
                tj_b = (j - j_underbust) / (j_sweetheart - j_underbust)
                lift = _blouse_pleat_lift(u_b, tj_b)
                out_nrm = Vector((-math.sin(th), math.cos(th), 0.0)).normalized()
                p = p + out_nrm * lift
            elif abs(abs(u_b) - 1.0) < 0.06 and j <= j_sweetheart:
                out_nrm = Vector((-math.sin(th), math.cos(th), 0.0)).normalized()
                p = p + out_nrm * 0.0016

            ring.append(p)
        rings.append(ring)

    bodice = create_lofted_mesh(
        name="Outfit_Bodice",
        rings=rings,
        cyclic_u=True,
        cap_start=True,
        cap_end=True,
        material=mats["navy_cloth"],
        collection=collection,
    )
    bodice.data.materials.append(mats["white_cloth"])   # slot 1 = white pintuck blouse & princess piping!
    bodice.data.materials.append(mats["skin"])          # slot 2 = bare cold-shoulders!
    bodice.data.materials.append(mats.get("white_crease", mats["whale_ventral"]))  # slot 3 = crisp anime pintuck stitch crease!

    # Assign ALL face materials strictly by exact grid indices (j, i) -> 100% RAZOR-CLEAN SEAMS, ZERO STAIR-STEPS!
    n_quads = (n_z - 1) * n_u
    for poly in bodice.data.polygons:
        if poly.index >= n_quads:
            poly.material_index = 0 if poly.center.z < 1.0 else 1
            continue
        j = poly.index // n_u
        i = poly.index % n_u
        if j < j_underbust:
            poly.material_index = 0  # Dark-navy high-waisted corset!
        elif i_seam_r <= i < i_seam_l:
            poly.material_index = 1  # Crisp white pintuck blouse & upper collar yoke!
        elif j >= j_armhole and ((i_arm_r0 <= i < i_strap_r) or (i_strap_l <= i < i_arm_l1)):
            poly.material_index = 2  # Smooth edge-loop-aligned bare cold-shoulder cutout!
        else:
            poly.material_index = 0  # Smooth edge-loop-aligned dark-navy straps & back bodice!

    # Append watertight capped 3D raised princess piping (slot 1) & pintuck stitch lines (slot 3)
    bm_b = bmesh.new()
    bm_b.from_mesh(bodice.data)
    uv_b = bm_b.loops.layers.uv.active or bm_b.loops.layers.uv.new("UVMap")

    def add_piping_tube(curve_pts: list[Vector], rad_p: float = 0.0016, mat_idx: int = 1) -> None:
        m_p = 8
        v_rings_p = []
        for idx_p, cp in enumerate(curve_pts):
            p_prev = curve_pts[max(0, idx_p - 1)]
            p_next = curve_pts[min(len(curve_pts) - 1, idx_p + 1)]
            tang = (p_next - p_prev).normalized()
            ref = Vector((0.0, -1.0, 0.0)) if abs(tang.y) < 0.9 else Vector((1.0, 0.0, 0.0))
            b1 = (ref - tang * ref.dot(tang)).normalized()
            b2 = tang.cross(b1).normalized()
            v_rings_p.append([
                bm_b.verts.new(cp + (b1 * math.cos(k * 2.0 * math.pi / m_p) + b2 * math.sin(k * 2.0 * math.pi / m_p)) * rad_p)
                for k in range(m_p)
            ])
        for jj in range(len(v_rings_p) - 1):
            for kk in range(m_p):
                kkn = (kk + 1) % m_p
                f = bm_b.faces.new((v_rings_p[jj][kk], v_rings_p[jj][kkn], v_rings_p[jj + 1][kkn], v_rings_p[jj + 1][kk]))
                f.smooth = True
                f.material_index = mat_idx
                for lp in f.loops:
                    lp[uv_b].uv = (0.5, 0.5)
        c0 = bm_b.verts.new(curve_pts[0])
        c1 = bm_b.verts.new(curve_pts[-1])
        for kk in range(m_p):
            kkn = (kk + 1) % m_p
            f_s = bm_b.faces.new((c0, v_rings_p[0][kkn], v_rings_p[0][kk]))
            f_e = bm_b.faces.new((v_rings_p[-1][kk], v_rings_p[-1][kkn], c1))
            f_s.smooth = True
            f_e.smooth = True
            f_s.material_index = mat_idx
            f_e.material_index = mat_idx

    # Upper blouse princess piping framing the slender dark-navy suspender straps (underbust -> collar yoke!)
    for i_seam in (i_seam_r, i_seam_l):
        seam_pts = []
        for j in range(j_underbust, j_sweetheart + 1):
            p_s = rings[j][i_seam]
            nrm_s = Vector((p_s.x, p_s.y - 0.004, 0.0)).normalized()
            seam_pts.append(p_s + nrm_s * 0.0012)
        add_piping_tube(seam_pts, rad_p=0.00160, mat_idx=1)

    # Vertical corset princess-seam piping lines on the high-waisted dark-navy corset (passing through 4 pearl buttons!)
    corset_seam_tracks: dict[str, list[Vector]] = {"R": [], "L": []}
    for sx_c, sfx_c in ((-1.0, "R"), (1.0, "L")):
        c_pts = []
        for j in range(1, j_underbust + 1):
            tj_c = j / j_underbust
            z_c = ring_z_at(j, sx_c * 0.48)
            th_c = math.pi + sx_c * (0.36 + 0.05 * tj_c)
            p_c = _eval_torso_point(th_c, z_c, extra_offset=0.0028)
            nrm_c = Vector((p_c.x, p_c.y - 0.004, 0.0)).normalized()
            c_pts.append(p_c + nrm_c * 0.0012)
            corset_seam_tracks[sfx_c].append(p_c)
        add_piping_tube(c_pts, rad_p=0.00165, mat_idx=1)

    # Wide horizontal/empire underbust piping line spanning right under the full rounded feminine bust!
    ub_pts = []
    for i in range(i_seam_r, i_seam_l + 1):
        p_u = rings[j_underbust][i]
        nrm_u = Vector((p_u.x, p_u.y - 0.004, -0.003)).normalized()
        ub_pts.append(p_u + nrm_u * 0.00135)
    add_piping_tube(ub_pts, rad_p=0.00165, mat_idx=1)

    # 6 vertical anime pintuck valley crease lines + 2 center-placket borders seated proud on curved bust!
    for u_stitch in (-0.68, -0.46, -0.26, -0.090, 0.090, 0.26, 0.46, 0.68):
        st_pts = []
        for j in range(j_underbust + 1, j_sweetheart):
            tj_b = (j - j_underbust) / (j_sweetheart - j_underbust)
            if abs(u_stitch) > 0.58 and tj_b > 0.88:
                continue
            z_s = ring_z_at(j, u_stitch)
            th_s = math.pi + u_stitch * _princess_seam_theta_offset(z_s)
            surf_lift = _blouse_pleat_lift(u_stitch, tj_b)
            p_st = _eval_torso_point(th_s, z_s, extra_offset=0.0028 + surf_lift + 0.00055)
            st_pts.append(p_st)
        if len(st_pts) >= 4:
            add_piping_tube(st_pts, rad_p=0.00060, mat_idx=3)

    bmesh.ops.recalc_face_normals(bm_b, faces=bm_b.faces)
    bm_b.to_mesh(bodice.data)
    bm_b.free()

    add_subsurf(bodice, levels=1, render_levels=2)
    apply_anime_outline(bodice, mats["outline_dark"], thickness=0.00135)
    objs.append(bodice)

    # =========================================================================
    # 2. SCULPTED DOMED CORSET PEARL BUTTONS (4 white) & BLOUSE BUTTONS (3 navy)
    # =========================================================================
    def make_domed_button(
        bname: str,
        pos: Vector,
        rad: float,
        mat: bpy.types.Material,
        out_normal: Vector = Vector((0.0, -1.0, 0.0)),
    ) -> bpy.types.Object:
        bm_btn = bmesh.new()
        uv_btn = bm_btn.loops.layers.uv.new("UVMap")
        m_b = 18
        nrm = out_normal.normalized()
        up_ref = Vector((0.0, 0.0, 1.0)) if abs(nrm.z) < 0.92 else Vector((0.0, -1.0, 0.0))
        ax_r = nrm.cross(up_ref).normalized()
        ax_u = ax_r.cross(nrm).normalized()
        btn_rings = []
        # Back hub tucked -2.0mm inside bodice wall, front dome +2.4mm proud -> watertight solid fusion!
        for s_r, depth_n in ((0.12, 0.0024), (0.68, 0.0020), (1.00, 0.0009), (0.95, -0.0020)):
            row = []
            for i in range(m_b):
                ang = (i / m_b) * 2.0 * math.pi
                pt = pos + ax_r * (rad * s_r * math.cos(ang)) + ax_u * (rad * s_r * math.sin(ang)) + nrm * depth_n
                row.append(bm_btn.verts.new(pt))
            btn_rings.append(row)
        for jj in range(len(btn_rings) - 1):
            for ii in range(m_b):
                iin = (ii + 1) % m_b
                f = bm_btn.faces.new((btn_rings[jj][ii], btn_rings[jj][iin], btn_rings[jj + 1][iin], btn_rings[jj + 1][ii]))
                f.smooth = True
                for lp in f.loops:
                    lp[uv_btn].uv = (0.5, 0.5)
        c_front = bm_btn.verts.new(pos + nrm * 0.0025)
        c_back = bm_btn.verts.new(pos - nrm * 0.0021)
        for ii in range(m_b):
            iin = (ii + 1) % m_b
            f1 = bm_btn.faces.new((c_front, btn_rings[0][iin], btn_rings[0][ii]))
            f2 = bm_btn.faces.new((btn_rings[-1][ii], btn_rings[-1][iin], c_back))
            f1.smooth = True
            f2.smooth = True
        bmesh.ops.recalc_face_normals(bm_btn, faces=bm_btn.faces)
        b_mesh = bpy.data.meshes.new(bname)
        bm_btn.to_mesh(b_mesh)
        bm_btn.free()
        b_obj = bpy.data.objects.new(bname, b_mesh)
        b_obj.data.materials.append(mat)
        shade_smooth(b_obj)
        link_object(b_obj, collection)
        apply_anime_outline(b_obj, mats["outline_dark"], thickness=0.00065)
        return b_obj

    # 4 crisp white pearl buttons aligned cleanly on the vertical corset princess piping (above waistband Z=0.974!)
    for sfx in ("R", "L"):
        track_pts = corset_seam_tracks[sfx]
        for idx_b, k_btn in enumerate((16, 8)):
            p_seam = track_pts[k_btn]
            p_up = track_pts[min(len(track_pts) - 1, k_btn + 1)]
            p_dn = track_pts[max(0, k_btn - 1)]
            tang_z = (p_up - p_dn).normalized()
            horiz_out = Vector((p_seam.x, p_seam.y - 0.004, 0.0)).normalized()
            nrm_btn = (horiz_out - tang_z * horiz_out.dot(tang_z)).normalized()
            objs.append(make_domed_button(
                f"Corset_Button_{sfx}_{idx_b}",
                p_seam + nrm_btn * 0.0008,
                0.0058,
                mats["white_cloth"],
                out_normal=nrm_btn,
            ))

    # 3 dainty dark-navy buttons down the curved center placket of the white pintuck blouse!
    for idx_b, bz in enumerate((1.196, 1.154, 1.114)):
        tj_btn = (bz - 1.082) / (1.250 - 1.082)
        pl_lift = _blouse_pleat_lift(0.0, tj_btn)
        p_ctr = _eval_torso_point(math.pi, bz, extra_offset=0.0028 + pl_lift)
        p_hi = _eval_torso_point(math.pi, bz + 0.005, extra_offset=0.0028 + _blouse_pleat_lift(0.0, tj_btn + 0.03))
        p_lo = _eval_torso_point(math.pi, bz - 0.005, extra_offset=0.0028 + _blouse_pleat_lift(0.0, tj_btn - 0.03))
        tang_b = (p_hi - p_lo).normalized()
        nrm_b = Vector((0.0, -tang_b.z, tang_b.y)).normalized()
        if nrm_b.y > 0.0:
            nrm_b = -nrm_b
        objs.append(make_domed_button(
            f"Blouse_Button_{idx_b}",
            p_ctr + nrm_b * 0.0006,
            0.0042,
            mats["navy_cloth"],
            out_normal=nrm_b,
        ))

    # =========================================================================
    # 3. HIGH VICTORIAN STAND COLLAR + MICRO-FRILL + THROAT BOW + CRYSTAL GEM BROOCH
    # =========================================================================
    col_rings: list[list[Vector]] = []
    for j in range(7):
        t = j / 6.0
        z = 1.270 + 0.048 * t
        rx = 0.0425 - 0.0042 * t
        ry = 0.0405 - 0.0042 * t
        col_rings.append([
            Vector((-rx * math.sin((i / 44) * 2.0 * math.pi), 0.006 + ry * math.cos((i / 44) * 2.0 * math.pi), z))
            for i in range(44)
        ])
    collar = create_lofted_mesh("Outfit_StandCollar", col_rings, cyclic_u=True, material=mats["white_cloth"], collection=collection)
    add_solidify(collar, thickness=0.0032)
    add_subsurf(collar, levels=1, render_levels=2)
    apply_anime_outline(collar, mats["outline_lace"], thickness=0.00095)
    objs.append(collar)

    # Delicate tiny Victorian pleated lace trim crowning the top rim of the stand collar
    n_cr = 96
    cr_pts, cr_out, cr_nrm = [], [], []
    for i in range(n_cr):
        th = (i / n_cr) * 2.0 * math.pi
        dx, dy = -math.sin(th), math.cos(th)
        cr_pts.append(Vector((0.0385 * dx, 0.006 + 0.0365 * dy, 1.317)))
        rad_v = Vector((dx, dy, 0.0)).normalized()
        cr_out.append((Vector((0.0, 0.0, 0.88)) + rad_v * 0.48).normalized())
        cr_nrm.append(rad_v)
    objs.append(create_pleated_ruffle_strip(
        name="Outfit_StandCollar_Ruffle",
        path_pts=cr_pts,
        out_dirs=cr_out,
        norm_dirs=cr_nrm,
        width=0.0092,
        n_pleats=28,
        pleat_amp=0.0020,
        cyclic=True,
        v_steps=5,
        solidify_thickness=0.0022,
        material=mats["white_cloth"],
        outline_mat=mats["outline_lace"],
        collection=collection,
        scallop_amp=0.18,
    ))

    # Tailored dark-navy diamond-keyhole framing straps hugging the upper blouse neckline under the bow
    for sx, sfx in ((-1.0, "R"), (1.0, "L")):
        strap_rings = []
        p_a = Vector((sx * 0.008, -0.042, 1.284))
        p_m = Vector((sx * 0.036, -0.068, 1.258))
        p_b = Vector((sx * 0.058, -0.084, 1.236))
        for k in range(9):
            tk = k / 8.0
            pm = p_a.lerp(p_m, tk * 2.0) if tk < 0.5 else p_m.lerp(p_b, (tk - 0.5) * 2.0)
            pm += Vector((0.0, -0.003 * math.sin(tk * math.pi), 0.0))
            strap_rings.append([
                pm + Vector((sx * -0.0042, -0.001, 0.002)),
                pm + Vector((sx * 0.0042, -0.001, -0.002)),
            ])
        st_obj = create_lofted_mesh(f"Collar_YokeStrap_{sfx}", strap_rings, cyclic_u=False, material=mats["navy_cloth"], collection=collection)
        add_solidify(st_obj, thickness=0.0030)
        apply_anime_outline(st_obj, mats["outline_dark"], thickness=0.0007)
        objs.append(st_obj)

    # Lush Dark-Navy Throat Ribbon Bow (~25% fuller!) + Gleaming Faceted Sky-Blue Crystal Brooch Gem
    collar_bow = create_ribbon_bow(
        name="Outfit_CollarBow",
        location=Vector((0.0, -0.047, 1.283)),
        rotation_euler=(0.18, 0.0, 0.0),
        scale=1.02,
        loop_width=0.065,
        loop_height=0.041,
        loop_depth=0.020,
        tail_length=0.076,
        tail_spread=0.38,
        material=mats["navy_cloth"],
        outline_mat=mats["outline_dark"],
        collection=collection,
    )
    objs.append(collar_bow)

    # Ornate silver brooch bezel + faceted cabochon sky-blue gem seated proudly on fuller knot!
    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.0116, location=(0.0, -0.0645, 1.284))
    bezel = bpy.context.active_object
    bezel.name = "Collar_Brooch_Bezel"
    bezel.data.name = "Collar_Brooch_Bezel"
    bezel.scale = (0.86, 0.42, 1.16)
    bezel.data.materials.append(mats["silver_metal"])
    shade_smooth(bezel)
    link_object(bezel, collection)
    apply_anime_outline(bezel, mats["outline_dark"], thickness=0.0007)
    objs.append(bezel)

    bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=14, radius=0.0094, location=(0.0, -0.0680, 1.284))
    gem = bpy.context.active_object
    gem.name = "Collar_Brooch_Gem"
    gem.data.name = "Collar_Brooch_Gem"
    gem.scale = (0.82, 0.44, 1.12)
    gem.data.materials.append(mats["brooch_gem"])
    shade_smooth(gem)
    link_object(gem, collection)
    objs.append(gem)

    # =========================================================================
    # 4. COLD-SHOULDER SCALLOPED PLEATED RUFFLE STRAPS (Framing bare shoulders!)
    # =========================================================================
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        n_sr = 96
        sr_pts: list[Vector] = []
        sr_out: list[Vector] = []
        sr_nrm: list[Vector] = []
        for i in range(n_sr):
            ang = -0.35 + (i / (n_sr - 1)) * (math.pi + 0.55)
            px = side * (0.094 + 0.014 * math.sin(ang))
            py = -0.098 * math.cos(ang) + 0.006
            pz = 1.184 + 0.078 * math.sin(ang)
            sr_pts.append(Vector((px, py, pz)))
            od = Vector((side * 0.88, -0.25 * math.cos(ang), 0.38 + 0.24 * math.sin(ang))).normalized()
            nd = Vector((-side * 0.24, -0.65 * math.cos(ang), 0.71)).normalized()
            sr_out.append(od)
            sr_nrm.append(nd)

        objs.append(create_pleated_ruffle_strip(
            name=f"Outfit_ShoulderRuffle_{sfx}",
            path_pts=sr_pts,
            out_dirs=sr_out,
            norm_dirs=sr_nrm,
            width=0.036,
            n_pleats=18,
            pleat_amp=0.0076,
            cyclic=False,
            v_steps=7,
            solidify_thickness=0.0030,
            material=mats["white_cloth"],
            outline_mat=mats["outline_lace"],
            collection=collection,
            scallop_amp=0.22,
        ))

    # =========================================================================
    # 5. TRUE BALLOON PUFF-TOP COLD-SHOULDER SLEEVES + BOWS + TURNED CUFFS + FLUFFY WRIST RUFFLES
    # =========================================================================
    slv_samples = _dense_limb_samples(58, joint_center=0.46, joint_width=0.085)
    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        lm = get_arm_landmarks(side)
        shld = lm["shoulder"]
        elbow = lm["elbow"]
        wrist = lm["wrist"]
        u_dir = (elbow - shld).normalized()
        f_dir = (wrist - elbow).normalized()

        slv_rings: list[list[Vector]] = []
        n_c = 44
        for t in slv_samples:
            if t < 0.46:
                tu = 0.14 + 0.86 * (t / 0.46)
                center = shld.lerp(elbow, tu)
                axis = u_dir.lerp(f_dir, max(0.0, (tu - 0.82) / 0.18)).normalized()
                # Snug 0.0252m collar around sleek upper arm swelling into Victorian puff bell & cinching at tu=0.55!
                if tu < 0.56:
                    sp = (tu - 0.14) / (0.56 - 0.14)
                    balloon_bell = (math.sin(sp * math.pi) ** 1.08) * (1.0 + 0.16 * math.sin(sp * math.pi * 2.0 - 0.40))
                    cinch_tuck = -0.0010 * math.exp(-(((sp - 0.96) / 0.08) ** 2))
                    rad = (0.0252 - 0.0004 * sp) + 0.0168 * max(0.0, balloon_bell) + cinch_tuck
                    puff_env = math.sin(sp * math.pi) ** 1.05
                else:
                    rad = 0.0248 - 0.0010 * ((tu - 0.56) / 0.44)
                    puff_env = 0.0
            else:
                # Extended distally to tf=0.955 (+12.5mm deeper into cuff) for 100% solid wrist/cuff overlap!
                tf = ((t - 0.46) / 0.54) * 0.955
                center = elbow.lerp(wrist, tf)
                axis = f_dir
                rad = 0.0238 - 0.0040 * (tf ** 0.92)
                puff_env = 0.0

            b1 = axis.cross(Vector((0.0, 0.0, 1.0))).normalized()
            b2 = b1.cross(axis).normalized()
            ring = []
            for i in range(n_c):
                ang = (i / n_c) * 2.0 * math.pi
                # Cute off-shoulder sweetheart V-dip at top + 10 sculpted longitudinal Victorian lantern puff gathers!
                rim_dip = (0.0052 * math.cos(ang * 2.0)) * max(0.0, 1.0 - t / 0.10)
                puff_flutes = 1.0 + 0.048 * (0.35 + 0.65 * math.cos(ang * 10.0)) * puff_env
                tang_bunch = 0.0014 * math.sin(ang * 10.0) * puff_env
                rad_vec = b1 * math.cos(ang) + b2 * math.sin(ang)
                tang_vec = -b1 * math.sin(ang) + b2 * math.cos(ang)
                ring.append(
                    center
                    + axis * rim_dip
                    + rad_vec * (rad * puff_flutes)
                    + tang_vec * tang_bunch
                )
            slv_rings.append(ring)

        slv_obj = create_lofted_mesh(
            name=f"Outfit_Sleeve_{sfx}",
            rings=slv_rings,
            cyclic_u=True,
            material=mats["navy_cloth"],
            collection=collection,
        )
        add_solidify(slv_obj, thickness=0.0032)
        add_subsurf(slv_obj, levels=1, render_levels=2)
        apply_anime_outline(slv_obj, mats["outline_dark"], thickness=0.00125)
        objs.append(slv_obj)

        # Cute dark-navy + white-trim ribbon bow perched right at the mid-bicep puff cinch (front-visible!)
        tu_bow = 0.540
        c_bow = shld.lerp(elbow, tu_bow)
        rad_bow = 0.0264
        raw_out = Vector((side * 0.48, -0.87, 0.05))
        bow_out = (raw_out - u_dir * raw_out.dot(u_dir)).normalized()
        bow_y = -bow_out
        bow_z = -u_dir
        bow_x = bow_y.cross(bow_z).normalized()
        bow_z = bow_x.cross(bow_y).normalized()
        bow_rot = Matrix((bow_x, bow_y, bow_z)).transposed().to_euler("XYZ")
        puff_gather_pos = c_bow + bow_out * (rad_bow + 0.0048)
        objs.append(create_ribbon_bow(
            name=f"Outfit_Sleeve_Bow_{sfx}",
            location=puff_gather_pos,
            rotation_euler=(bow_rot.x, bow_rot.y, bow_rot.z),
            scale=0.58,
            loop_width=0.046,
            loop_height=0.030,
            loop_depth=0.016,
            tail_length=0.044,
            tail_spread=0.38,
            material=mats["navy_cloth"],
            trim_material=mats["white_cloth"],
            outline_mat=mats["outline_dark"],
            collection=collection,
        ))

        # Flared Turned-Back Dark-Navy Wrist Cuff extended +6.1mm onto wrist socket (tf = 0.856..0.988)!
        cuff_rings: list[list[Vector]] = []
        b1 = f_dir.cross(Vector((0.0, 0.0, 1.0))).normalized()
        b2 = b1.cross(f_dir).normalized()
        n_cuff_r = 12
        n_cuff_u = 36
        for k in range(n_cuff_r):
            tk = k / (n_cuff_r - 1)
            c_pos = elbow.lerp(wrist, 0.856 + 0.132 * tk)
            # Crisp 3D raised piping bead at top rim (k <= 1) and bottom rim (k >= n_cuff_r - 2)!
            piping_bump = 0.0018 if (k <= 1 or k >= n_cuff_r - 2) else 0.0
            c_rad = 0.0210 + 0.0080 * tk + piping_bump
            cuff_rings.append([
                c_pos + (b1 * math.cos((i / n_cuff_u) * 2.0 * math.pi) + b2 * math.sin((i / n_cuff_u) * 2.0 * math.pi)) * c_rad
                for i in range(n_cuff_u)
            ])
        cuff_obj = create_lofted_mesh(
            name=f"Outfit_SleeveCuff_{sfx}",
            rings=cuff_rings,
            cyclic_u=True,
            material=mats["navy_cloth"],
            collection=collection,
        )
        cuff_obj.data.materials.append(mats["white_cloth"])
        for poly in cuff_obj.data.polygons:
            j_c = poly.index // n_cuff_u
            if j_c == 0 or j_c == (n_cuff_r - 2):
                poly.material_index = 1
        add_solidify(cuff_obj, thickness=0.0036)
        add_subsurf(cuff_obj, levels=1, render_levels=2)
        apply_anime_outline(cuff_obj, mats["outline_dark"], thickness=0.00105)
        objs.append(cuff_obj)

        # 6 closed watertight 3D pearl cuff dots shifted +6.1mm in lockstep with Outfit_SleeveCuff!
        bm_dots = bmesh.new()
        uv_dots = bm_dots.loops.layers.uv.new("UVMap")
        mid_c_pos = elbow.lerp(wrist, 0.922)
        mid_c_rad = 0.0248
        for dot_i in range(6):
            ang_d = (dot_i / 6.0) * 2.0 * math.pi + 0.26
            rad_dir = (b1 * math.cos(ang_d) + b2 * math.sin(ang_d)).normalized()
            tang_dir = (-b1 * math.sin(ang_d) + b2 * math.cos(ang_d)).normalized()
            dot_base = mid_c_pos + rad_dir * mid_c_rad
            m_d = 12
            r_dot = 0.0030
            d_rings = []
            for sr_d, dn_d in ((0.22, 0.0031), (0.86, 0.0025), (1.00, 0.0014), (0.94, -0.0022)):
                d_rings.append([
                    bm_dots.verts.new(
                        dot_base
                        + (tang_dir * math.cos(a * 2.0 * math.pi / m_d) + f_dir * math.sin(a * 2.0 * math.pi / m_d)) * (r_dot * sr_d)
                        + rad_dir * dn_d
                    )
                    for a in range(m_d)
                ])
            for jj in range(len(d_rings) - 1):
                for a in range(m_d):
                    an = (a + 1) % m_d
                    fd = bm_dots.faces.new((d_rings[jj][a], d_rings[jj][an], d_rings[jj + 1][an], d_rings[jj + 1][a]))
                    fd.smooth = True
                    for lp in fd.loops:
                        lp[uv_dots].uv = (0.5, 0.5)
            v_top_d = bm_dots.verts.new(dot_base + rad_dir * 0.0033)
            v_bot_d = bm_dots.verts.new(dot_base - rad_dir * 0.0024)
            for a in range(m_d):
                an = (a + 1) % m_d
                f_t = bm_dots.faces.new((v_top_d, d_rings[0][an], d_rings[0][a]))
                f_b = bm_dots.faces.new((d_rings[-1][a], d_rings[-1][an], v_bot_d))
                f_t.smooth = True
                f_b.smooth = True
        bmesh.ops.recalc_face_normals(bm_dots, faces=bm_dots.faces)
        dots_mesh = bpy.data.meshes.new(f"Outfit_SleeveCuff_Dots_{sfx}")
        bm_dots.to_mesh(dots_mesh)
        bm_dots.free()
        dots_obj = bpy.data.objects.new(f"Outfit_SleeveCuff_Dots_{sfx}", dots_mesh)
        dots_obj.data.materials.append(mats["white_cloth"])
        shade_smooth(dots_obj)
        objs.append(link_object(dots_obj, collection))

        # Fluffy Multi-Fold White Wrist Ruffle rooted solidly at r=0.0182m inside cuff/wrist socket (+6.3mm distal)!
        n_wr = 112
        wr_center = elbow.lerp(wrist, 0.978)
        wr_pts, wr_out, wr_nrm = [], [], []
        for i in range(n_wr):
            ang = (i / n_wr) * 2.0 * math.pi
            radial = (b1 * math.cos(ang) + b2 * math.sin(ang)).normalized()
            wr_pts.append(wr_center + radial * 0.0182)
            wr_out.append((f_dir * 0.72 + radial * 0.69).normalized())
            wr_nrm.append(radial)

        objs.append(create_pleated_ruffle_strip(
            name=f"Outfit_WristRuffle_{sfx}",
            path_pts=wr_pts,
            out_dirs=wr_out,
            norm_dirs=wr_nrm,
            width=0.041,
            n_pleats=16,
            pleat_amp=0.0080,
            cyclic=True,
            v_steps=8,
            solidify_thickness=0.0036,
            material=mats["white_cloth"],
            outline_mat=mats["outline_lace"],
            collection=collection,
            scallop_amp=0.19,
        ))

    return objs


def eval_skirt_radius(theta: float, t_down: float) -> tuple[float, float]:
    """Evaluate skirt (rx, ry) + phase-locked couture flutes + physical 3D split-seam step & piping."""
    flare = t_down ** 0.90
    rx = 0.092 + 0.282 * flare
    ry = 0.073 + 0.252 * flare

    u = (theta / (2.0 * math.pi)) % 1.0
    dist_front = abs(u - 0.5)

    # Phase-lock overskirt flutes to 12*theta (matching the 12 radial skirt_00..11 bones 1:1)
    # and keep front pinstripe panel + split-seam piping (dist_front < 0.096) 100% ruler-straight!
    t_over = max(0.0, min(1.0, (dist_front - 0.0825) / 0.0055))
    s_over = t_over * t_over * (3.0 - 2.0 * t_over)
    t_flute_gate = max(0.0, min(1.0, (dist_front - 0.096) / 0.032))
    seam_calm = t_flute_gate * t_flute_gate * (3.0 - 2.0 * t_flute_gate)

    flute_over = 0.0086 * (t_down ** 1.22) * math.cos(theta * 12.0)
    flute = flute_over * s_over * seam_calm

    # Physical 3D overskirt overlap step + raised vertical split-seam double piping cords (3D-print visible!)
    overskirt_step = 0.0022 * s_over * (0.30 + 0.70 * t_down)
    seam_pipe1 = 0.00165 * math.exp(-(((dist_front - 0.0864) / 0.0018) ** 2)) * (0.25 + 0.75 * t_down)
    seam_pipe2 = 0.00110 * math.exp(-(((dist_front - 0.0908) / 0.0015) ** 2)) * (0.25 + 0.75 * t_down)
    total_add = flute + overskirt_step + seam_pipe1 + seam_pipe2

    return rx + total_add, ry + total_add


def _build_apron_whale_3d_relief(
    eval_apron_pt,
    z_top: float,
    z_bot_center: float,
    mats: dict,
    collection: bpy.types.Collection,
) -> bpy.types.Object:
    """Build a 100% watertight 2-manifold physical 3D embossed Whale + Belly + 3-Droplet Spout relief on the apron."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    def map_whale_pt(wx: float, wy: float, d_n: float) -> tuple[Vector, tuple[float, float]]:
        u_tex = WHALE_UV_CENTER[0] - wx * WHALE_UV_SCALE
        v_tex = WHALE_UV_CENTER[1] + wy * WHALE_UV_SCALE
        x_tgt = (u_tex - 0.5) * 0.270
        z_tgt = z_bot_center + v_tex * (0.950 - z_bot_center)

        lo, hi = -0.985, 0.985
        for _ in range(22):
            mid = 0.5 * (lo + hi)
            zb_m = z_bot_center + 0.150 * (abs(mid) ** 2.12)
            vt_m = max(0.002, min(0.998, (z_tgt - zb_m) / (z_top - zb_m)))
            if eval_apron_pt(mid, vt_m).x < x_tgt:
                lo = mid
            else:
                hi = mid
        ut_s = 0.5 * (lo + hi)
        zb_s = z_bot_center + 0.150 * (abs(ut_s) ** 2.12)
        vt_s = max(0.002, min(0.998, (z_tgt - zb_s) / (z_top - zb_s)))

        p0 = eval_apron_pt(ut_s, vt_s)
        du_v = eval_apron_pt(min(1.0, ut_s + 0.004), vt_s) - eval_apron_pt(max(-1.0, ut_s - 0.004), vt_s)
        dv_v = eval_apron_pt(ut_s, min(1.0, vt_s + 0.004)) - eval_apron_pt(ut_s, max(0.0, vt_s - 0.004))
        nrm = du_v.cross(dv_v).normalized()
        if nrm.y > 0.0:
            nrm = -nrm
        uv_clamped = (max(0.01, min(0.99, u_tex)), max(0.01, min(0.99, v_tex)))
        return p0 + nrm * d_n, uv_clamped

    def add_closed_dome(
        boundary_fn,
        center_w: tuple[float, float],
        n_rad: int,
        d_edge: float,
        d_peak: float,
        mat_idx: int,
        d_back: float = -0.00040,
        height_mod_fn=None,
        extra_front_rings: bool = False,
    ) -> None:
        cx_w, cy_w = center_w
        if extra_front_rings:
            prof = [
                (0.32, d_back, False),
                (0.92, d_back, False),
                (1.00, 0.00148, False),
                (0.97, d_edge, True),
                (0.88, d_edge + 0.34 * (d_peak - d_edge), True),
                (0.76, d_edge + 0.60 * (d_peak - d_edge), True),
                (0.62, d_edge + 0.78 * (d_peak - d_edge), True),
                (0.46, d_edge + 0.90 * (d_peak - d_edge), True),
                (0.30, d_edge + 0.97 * (d_peak - d_edge), True),
                (0.14, d_peak, True),
            ]
        else:
            prof = [
                (0.35, d_back, False),
                (0.92, d_back, False),
                (1.00, 0.00148, False),
                (0.96, d_edge, True),
                (0.78, d_edge + 0.56 * (d_peak - d_edge), True),
                (0.48, d_edge + 0.88 * (d_peak - d_edge), True),
                (0.18, d_peak, True),
            ]

        b_pts = [boundary_fn((i / n_rad) * 2.0 * math.pi) for i in range(n_rad)]
        v_rings: list[list[bmesh.types.BMVert]] = []
        uv_rings: list[list[tuple[float, float]]] = []
        mod_rings: list[list[int]] = []

        for r_frac, d_base, is_front in prof:
            vr, uvr, mr = [], [], []
            for bx_p, by_p in b_pts:
                wx = cx_w + (bx_p - cx_w) * r_frac
                wy = cy_w + (by_p - cy_w) * r_frac
                d_val = d_base
                m_i = mat_idx
                if is_front and height_mod_fn is not None:
                    dh, m_override = height_mod_fn(wx, wy, r_frac)
                    d_val += dh
                    if m_override is not None:
                        m_i = m_override
                pt3, uv2 = map_whale_pt(wx, wy, d_val)
                vr.append(bm.verts.new(pt3))
                uvr.append(uv2)
                mr.append(m_i)
            v_rings.append(vr)
            uv_rings.append(uvr)
            mod_rings.append(mr)

        new_faces: list[bmesh.types.BMFace] = []
        for j in range(len(prof) - 1):
            for i in range(n_rad):
                inext = (i + 1) % n_rad
                f = bm.faces.new((v_rings[j][i], v_rings[j][inext], v_rings[j + 1][inext], v_rings[j + 1][i]))
                f.smooth = True
                # Use override material if majority of front quad vertices sit in a carved belly groove
                if mod_rings[j + 1][i] != mat_idx or mod_rings[j][i] != mat_idx:
                    cnt = sum(1 for m_v in (mod_rings[j][i], mod_rings[j][inext], mod_rings[j + 1][inext], mod_rings[j + 1][i]) if m_v != mat_idx)
                    f.material_index = mod_rings[j + 1][i] if cnt >= 2 else mat_idx
                else:
                    f.material_index = mat_idx
                for lp, uvp in zip(f.loops, (uv_rings[j][i], uv_rings[j][inext], uv_rings[j + 1][inext], uv_rings[j + 1][i])):
                    lp[uv_layer].uv = uvp
                new_faces.append(f)

        p_back_c, uv_back_c = map_whale_pt(cx_w, cy_w, d_back)
        v_back_c = bm.verts.new(p_back_c)
        d_front_c = d_peak
        m_front_c = mat_idx
        if height_mod_fn is not None:
            dh_c, m_ov_c = height_mod_fn(cx_w, cy_w, 0.0)
            d_front_c += dh_c
            if m_ov_c is not None:
                m_front_c = m_ov_c
        p_front_c, uv_front_c = map_whale_pt(cx_w, cy_w, d_front_c)
        v_front_c = bm.verts.new(p_front_c)

        for i in range(n_rad):
            inext = (i + 1) % n_rad
            fb = bm.faces.new((v_back_c, v_rings[0][inext], v_rings[0][i]))
            fb.smooth = True
            fb.material_index = mat_idx
            for lp, uvp in zip(fb.loops, (uv_back_c, uv_rings[0][inext], uv_rings[0][i])):
                lp[uv_layer].uv = uvp
            new_faces.append(fb)

            ft = bm.faces.new((v_rings[-1][i], v_rings[-1][inext], v_front_c))
            ft.smooth = True
            ft.material_index = m_front_c
            for lp, uvp in zip(ft.loops, (uv_rings[-1][i], uv_rings[-1][inext], uv_front_c)):
                lp[uv_layer].uv = uvp
            new_faces.append(ft)

        bmesh.ops.recalc_face_normals(bm, faces=new_faces)

    def add_closed_swept_tube(
        spine_2d: list[tuple[float, float, float, float]],
        n_cs: int,
        mat_idx: int,
        d_back: float = -0.00040,
    ) -> None:
        """Sweep a closed capped relief tube along [(wx, wy, rad_w, d_peak), ...]."""
        v_rings: list[list[bmesh.types.BMVert]] = []
        uv_rings: list[list[tuple[float, float]]] = []
        n_st = len(spine_2d)

        for j, (sx, sy, rad_w, d_pk) in enumerate(spine_2d):
            j0 = max(0, j - 1)
            j1 = min(n_st - 1, j + 1)
            tx = spine_2d[j1][0] - spine_2d[j0][0]
            ty = spine_2d[j1][1] - spine_2d[j0][1]
            tlen = max(1e-6, math.hypot(tx, ty))
            nx, ny = -ty / tlen, tx / tlen

            # Taper end-caps slightly for smooth rounded 3D tips
            end_taper = 1.0
            if j == 0 or j == n_st - 1:
                end_taper = 0.42
            elif j == 1 or j == n_st - 2:
                end_taper = 0.84

            vr, uvr = [], []
            for k in range(n_cs):
                phi = (k / n_cs) * 2.0 * math.pi
                c_p = math.cos(phi)
                s_p = math.sin(phi)
                wx = sx + nx * (rad_w * end_taper * c_p)
                wy = sy + ny * (rad_w * end_taper * c_p)
                if s_p >= 0.0:
                    d_n = 0.00148 + (d_pk - 0.00148) * (s_p ** 0.68) * (0.55 + 0.45 * end_taper)
                else:
                    d_n = 0.00148 + (0.00148 - d_back) * s_p
                pt3, uv2 = map_whale_pt(wx, wy, d_n)
                vr.append(bm.verts.new(pt3))
                uvr.append(uv2)
            v_rings.append(vr)
            uv_rings.append(uvr)

        new_faces: list[bmesh.types.BMFace] = []
        for j in range(n_st - 1):
            for k in range(n_cs):
                knext = (k + 1) % n_cs
                f = bm.faces.new((v_rings[j][k], v_rings[j][knext], v_rings[j + 1][knext], v_rings[j + 1][k]))
                f.smooth = True
                f.material_index = mat_idx
                for lp, uvp in zip(f.loops, (uv_rings[j][k], uv_rings[j][knext], uv_rings[j + 1][knext], uv_rings[j + 1][k])):
                    lp[uv_layer].uv = uvp
                new_faces.append(f)

        for is_end, j_idx in ((False, 0), (True, n_st - 1)):
            sx_c, sy_c, _, d_pk_c = spine_2d[j_idx]
            p_c, uv_c = map_whale_pt(sx_c, sy_c, 0.5 * (0.00148 + d_pk_c))
            v_c = bm.verts.new(p_c)
            for k in range(n_cs):
                knext = (k + 1) % n_cs
                verts_tri = (v_rings[j_idx][k], v_rings[j_idx][knext], v_c) if is_end else (v_c, v_rings[j_idx][knext], v_rings[j_idx][k])
                uvs_tri = (uv_rings[j_idx][k], uv_rings[j_idx][knext], uv_c) if is_end else (uv_c, uv_rings[j_idx][knext], uv_rings[j_idx][k])
                fc = bm.faces.new(verts_tri)
                fc.smooth = True
                fc.material_index = mat_idx
                for lp, uvp in zip(fc.loops, uvs_tri):
                    lp[uv_layer].uv = uvp
                new_faces.append(fc)

        bmesh.ops.recalc_face_normals(bm, faces=new_faces)

    # 1. Chubby rounded right-facing Whale Head & Body (exact match to textures_gen.py body_r!)
    def _eval_body_r(wx: float, wy: float) -> float:
        bx = wx + 0.25
        by = wy + 0.05 - 0.075 * (max(-1.0, min(1.0, bx)) ** 2)
        br = math.hypot(bx / 0.63, by / 0.41)
        if wy < -0.265:
            br += (-0.265 - wy) * 2.15
        return br

    def _body_boundary(th: float) -> tuple[float, float]:
        dx, dy = 0.63 * math.cos(th), 0.41 * math.sin(th)
        lo_r, hi_r = 0.15, 1.18
        for _ in range(14):
            mr = 0.5 * (lo_r + hi_r)
            if _eval_body_r(-0.25 + mr * dx, -0.05 + mr * dy) < 0.992:
                lo_r = mr
            else:
                hi_r = mr
        rm = 0.5 * (lo_r + hi_r)
        return -0.25 + rm * dx, -0.05 + rm * dy

    add_closed_dome(_body_boundary, (-0.25, -0.05), n_rad=56, d_edge=0.00255, d_peak=0.00348, mat_idx=0)

    # 2. Sweeping upturned Tail Peduncle curving gracefully to viewer's left
    tail_spine_2d = []
    for k in range(22):
        tk = -0.04 + 1.05 * (k / 21.0)
        tk_c = max(0.0, min(1.0, tk))
        cx_t = 0.09 + 0.65 * tk
        cy_t = -0.115 + 0.60 * (tk_c ** 1.62)
        rad_t = 0.252 * (1.0 - 0.70 * tk_c) + 0.012
        tail_spine_2d.append((cx_t, cy_t, rad_t, 0.00342 - 0.00016 * tk_c))
    add_closed_swept_tube(tail_spine_2d, n_cs=20, mat_idx=0)

    # 3. Twin cute Crescent Tail Flukes
    for f_cx, f_cy, f_ang in ((0.60, 0.58, 0.58), (0.88, 0.53, -0.48)):
        ca, sa = math.cos(f_ang), math.sin(f_ang)

        def _fluke_bound(th: float, cx0=f_cx, cy0=f_cy, c0=ca, s0=sa) -> tuple[float, float]:
            fx = 0.248 * math.cos(th)
            fy = 0.096 * math.sin(th) + 0.02 * (fx * fx)
            return cx0 + fx * c0 - fy * s0, cy0 + fx * s0 + fy * c0

        add_closed_dome(_fluke_bound, (f_cx, f_cy), n_rad=32, d_edge=0.00250, d_peak=0.00338, mat_idx=0)

    # 4. Silky-Smooth Pale Ice-Blue Rorqual Belly Dome + 2 Curve-Swept 3D Ventral Groove Cords!
    def _belly_boundary(th: float) -> tuple[float, float]:
        dx, dy = 0.45 * math.cos(th), 0.19 * math.sin(th)
        lo_r, hi_r = 0.10, 1.05
        for _ in range(14):
            mr = 0.5 * (lo_r + hi_r)
            wx_p, wy_p = -0.38 + mr * dx, -0.220 + mr * dy
            b_ell = math.hypot((wx_p + 0.38) / 0.455, (wy_p + 0.225) / 0.192)
            if max(b_ell / 0.965, _eval_body_r(wx_p, wy_p) / 0.975) < 1.0:
                lo_r = mr
            else:
                hi_r = mr
        rm = 0.5 * (lo_r + hi_r)
        return -0.38 + rm * dx, -0.220 + rm * dy

    add_closed_dome(
        _belly_boundary,
        (-0.38, -0.220),
        n_rad=48,
        d_edge=0.00272,
        d_peak=0.00356,
        mat_idx=1,
    )

    # 2 clean curve-swept 3D ventral belly pleat cords (zero center-fan pinch in macro clay!)
    for wy_off, x_span in ((-0.175, (-0.70, -0.18)), (-0.235, (-0.66, -0.20))):
        rib_spine = []
        for k in range(14):
            tk = k / 13.0
            wx_r = x_span[0] + (x_span[1] - x_span[0]) * tk
            wy_r = wy_off + 0.065 * ((wx_r + 0.38) ** 2)
            rib_spine.append((wx_r, wy_r, 0.017, 0.00382))
        add_closed_swept_tube(rib_spine, n_cs=12, mat_idx=2)

    # 5. Proud Side Pectoral Flipper (stepped physically above the belly so it pops in 3D clay!)
    ca_p, sa_p = math.cos(0.52), math.sin(0.52)

    def _pec_bound(th: float) -> tuple[float, float]:
        px = 0.198 * math.cos(th)
        py = 0.082 * math.sin(th)
        return -0.16 + px * ca_p - py * sa_p, -0.26 + px * sa_p + py * ca_p

    add_closed_dome(_pec_bound, (-0.16, -0.26), n_rad=32, d_edge=0.00305, d_peak=0.00395, mat_idx=0)

    # 6. Cute Crisp Circular White Eye Button on Whale Head
    add_closed_dome(
        lambda th: (-0.57 + 0.056 * math.cos(th), -0.025 + 0.056 * math.sin(th)),
        (-0.57, -0.025),
        n_rad=24,
        d_edge=0.00305,
        d_peak=0.00392,
        mat_idx=3,
    )

    # 7. Twin Joyful Fountain Water-Spout Streams above Blowhole
    for side_s in (-1.0, 1.0):
        spout_spine = []
        for k in range(20):
            tk = k / 19.0
            sx = -0.30 + side_s * (0.025 + 0.25 * (tk ** 1.48))
            sy = 0.39 + 0.35 * math.sin(tk * 2.38)
            rad_s = 0.033 * (1.0 - 0.18 * tk)
            spout_spine.append((sx, sy, rad_s, 0.00342))
        add_closed_swept_tube(spout_spine, n_cs=14, mat_idx=4)

    # 8. 3 Crisp Pointed Teardrop Water Droplets (center-high, right-tilted, left-tilted)
    for dx0, dy0, rw_d, rh_d, ang_d in (
        (-0.30, 0.84, 0.044, 0.064, 0.0),
        (-0.67, 0.58, 0.040, 0.057, -0.65),
        (0.07, 0.58, 0.040, 0.057, 0.65),
    ):
        cd, sd = math.cos(ang_d), math.sin(ang_d)

        def _drop_bound(th: float, x0=dx0, y0=dy0, rw=rw_d, rh=rh_d, c0=cd, s0=sd) -> tuple[float, float]:
            qy = rh * math.sin(th)
            taper_x = rw * (1.0 - 0.35 * max(-0.8, min(1.0, qy / rh)))
            qx = taper_x * math.cos(th)
            return x0 + qx * c0 - qy * s0, y0 + qx * s0 + qy * c0

        add_closed_dome(_drop_bound, (dx0, dy0), n_rad=26, d_edge=0.00255, d_peak=0.00348, mat_idx=4)

    mesh = bpy.data.meshes.new("Outfit_Apron_WhaleRelief")
    bm.to_mesh(mesh)
    bm.free()

    relief_obj = bpy.data.objects.new("Outfit_Apron_WhaleRelief", mesh)
    relief_obj.data.materials.append(mats["navy_cloth"])     # 0: whale body, tail, flukes, pectoral flipper
    relief_obj.data.materials.append(mats["whale_ventral"])  # 1: pale ice-blue belly
    relief_obj.data.materials.append(mats["white_crease"])   # 2: 3 carved ventral belly grooves
    relief_obj.data.materials.append(mats["teeth"])          # 3: crisp white eye dot
    relief_obj.data.materials.append(mats["cyan_ribbon"])    # 4: fountain water-spout & 3 droplets
    shade_smooth(relief_obj)
    return link_object(relief_obj, collection)


def build_skirt_petticoat_and_apron(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Build couture split navy/pinstripe skirt, scalloped double petticoat, 3D-relief whale apron & plump back bow."""
    objs: list[bpy.types.Object] = []

    # =========================================================================
    # 1. MAIN LONG SPLIT MAID SKIRT (336x58 uniform 28*12-bone-locked grid + 3D seam & hem piping!)
    # =========================================================================
    # Pure uniform azimuthal spacing (336 = 28 * 12 radial skirt bones) guarantees ZERO tangential
    # vertex drift under CorrectiveSmooth + Subsurf while resolving physical 3D split-seam & hem piping!
    n_u = 336
    u_samples: list[float] = [k / n_u for k in range(n_u)]

    # Concentrated bottom-hem V samples land directly on v=0.0165 & v=0.0265 double hem piping lines!
    hem_v_dense = [0.0, 0.0060, 0.0115, 0.0165, 0.0215, 0.0265, 0.0315, 0.0380, 0.0465]
    upper_v = [0.056 + (1.0 - 0.056) * (k / 48.0) for k in range(49)]
    v_samples: list[float] = hem_v_dense + upper_v
    n_v = len(v_samples)

    skirt_rings: list[list[Vector]] = []
    # rings[0] = bottom hem (v=0, Z=SKIRT_Z_BOT=0.308), rings[-1] = top waist (v=1, Z=SKIRT_Z_TOP=0.960)
    for v_tex in v_samples:
        t_down = 1.0 - v_tex
        z = SKIRT_Z_TOP - (SKIRT_Z_TOP - SKIRT_Z_BOT) * t_down
        # Physical 3D raised double hem trim cords matching skirt_fabric.png hem_line1 & hem_line2!
        hem_cord = (
            0.00160 * math.exp(-(((v_tex - 0.0165) / 0.0024) ** 2))
            + 0.00115 * math.exp(-(((v_tex - 0.0265) / 0.0020) ** 2))
        )
        ring: list[Vector] = []
        for u_val in u_samples:
            theta = u_val * 2.0 * math.pi
            rx, ry = eval_skirt_radius(theta, t_down)
            rx += hem_cord
            ry += hem_cord
            px = -rx * math.sin(theta)
            py = 0.005 + ry * math.cos(theta)
            ring.append(Vector((px, py, z)))
        skirt_rings.append(ring)

    skirt_obj = create_lofted_mesh(
        name="Outfit_Skirt_Main",
        rings=skirt_rings,
        cyclic_u=True,
        material=mats["skirt_fabric"],
        collection=collection,
    )
    # Assign exact (u_samples, v_samples) to UVMap so UVs align 1:1 with physical 3D piping & hem trim!
    uv_sk = skirt_obj.data.uv_layers.active
    if uv_sk is not None:
        for poly in skirt_obj.data.polygons:
            j = poly.index // n_u
            i = poly.index % n_u
            inext = (i + 1) % n_u
            v0 = v_samples[j]
            v1 = v_samples[j + 1]
            u0 = u_samples[i]
            u1 = 1.0 if inext == 0 else u_samples[inext]
            for li, uv_pt in zip(poly.loop_indices, ((u0, v0), (u1, v0), (u1, v1), (u0, v1))):
                uv_sk.data[li].uv = uv_pt

    add_solidify(skirt_obj, thickness=0.0032)
    add_subsurf(skirt_obj, levels=1, render_levels=2)
    apply_anime_outline(skirt_obj, mats["outline_dark"], thickness=0.00145)
    objs.append(skirt_obj)

    # Two cute Dark-Navy + White-Trim Seam Bows perched right at the bottom corners of the front split panel!
    z_skirt_bow = 0.368
    for side, u_seam, sfx in ((-1.0, 0.413, "R"), (1.0, 0.587, "L")):
        th = u_seam * 2.0 * math.pi
        t_d = (SKIRT_Z_TOP - z_skirt_bow) / (SKIRT_Z_TOP - SKIRT_Z_BOT)
        rx, ry = eval_skirt_radius(th, t_d)
        bx = -rx * math.sin(th)
        by = 0.005 + ry * math.cos(th) - 0.006
        objs.append(create_ribbon_bow(
            name=f"Outfit_SkirtBow_{sfx}",
            location=Vector((bx, by, z_skirt_bow)),
            rotation_euler=(0.14, 0.0, side * 0.28),
            scale=0.75,
            loop_width=0.050,
            loop_height=0.032,
            loop_depth=0.017,
            tail_length=0.058,
            tail_spread=0.35,
            material=mats["navy_cloth"],
            trim_material=mats["white_cloth"],
            outline_mat=mats["outline_dark"],
            collection=collection,
        ))

    # =========================================================================
    # 2. WHITE UNDERSKIRT PETTICOAT + DOUBLE-TIER SCALLOPED VICTORIAN LACE RUFFLES (>=3.0mm print wall!)
    # =========================================================================
    petti_rings: list[list[Vector]] = []
    n_pu = 144
    for j in range(24):
        vt = j / 23.0
        t_down = 1.0 - vt
        z = 0.948 - (0.948 - 0.278) * t_down
        rx = 0.088 + 0.274 * (t_down ** 0.92)
        ry = 0.070 + 0.244 * (t_down ** 0.92)
        ring = []
        for i in range(n_pu):
            th = (i / n_pu) * 2.0 * math.pi
            fl = 0.013 * (t_down ** 1.25) * math.cos(th * 18.0)
            ring.append(Vector((-(rx + fl) * math.sin(th), 0.005 + (ry + fl) * math.cos(th), z)))
        petti_rings.append(ring)

    petti_obj = create_lofted_mesh(
        name="Outfit_Petticoat",
        rings=petti_rings,
        cyclic_u=True,
        material=mats["white_cloth"],
        collection=collection,
    )
    add_solidify(petti_obj, thickness=0.0032)
    add_subsurf(petti_obj, levels=1, render_levels=1)
    apply_anime_outline(petti_obj, mats["outline_lace"], thickness=0.00115)
    objs.append(petti_obj)

    # Lush, deep-pleated scalloped Victorian lace petticoat tiers peeking beneath the raised skirt hem!
    for tier_idx, (z_hem, rad_add, w_ruf, n_pl, p_amp) in enumerate([
        (0.310, 0.006, 0.055, 46, 0.0156),
        (0.278, -0.001, 0.053, 52, 0.0146),
    ]):
        n_pr = 288
        p_pts, p_out, p_nrm = [], [], []
        rx = 0.088 + 0.274 + rad_add
        ry = 0.070 + 0.244 + rad_add
        for i in range(n_pr):
            th = (i / n_pr) * 2.0 * math.pi
            dx = -math.sin(th)
            dy = math.cos(th)
            p_pts.append(Vector((rx * dx, 0.005 + ry * dy, z_hem)))
            n_rad = Vector((dx, dy, 0.0)).normalized()
            p_out.append((Vector((0.0, 0.0, -0.78)) + n_rad * 0.62).normalized())
            p_nrm.append(n_rad)

        objs.append(create_pleated_ruffle_strip(
            name=f"Outfit_PetticoatRuffle_{tier_idx + 1}",
            path_pts=p_pts,
            out_dirs=p_out,
            norm_dirs=p_nrm,
            width=w_ruf,
            n_pleats=n_pl,
            pleat_amp=p_amp,
            cyclic=True,
            v_steps=8,
            solidify_thickness=0.0030,
            material=mats["white_cloth"],
            outline_mat=mats["outline_lace"],
            collection=collection,
            scallop_amp=0.25,
        ))

    # =========================================================================
    # 3. WHITE WAISTBAND + SCULPTED WHALE MAID APRON + 3D WHALE RELIEF + CLOUD U-RUFFLE + BACK BOW
    # =========================================================================
    wb_rings: list[list[Vector]] = []
    for j in range(8):
        z = 0.938 + 0.038 * (j / 7.0)
        ring = eval_torso_ring(z, n_u=72, extra_offset=0.0068)
        wb_rings.append(ring)
    wb_obj = create_lofted_mesh("Outfit_ApronWaistband", wb_rings, cyclic_u=True, material=mats["white_cloth"], collection=collection)
    add_solidify(wb_obj, thickness=0.0034)
    add_subsurf(wb_obj, levels=1, render_levels=2)
    apply_anime_outline(wb_obj, mats["outline_lace"], thickness=0.00105)
    objs.append(wb_obj)

    # Rounded Pear-Bellied U-Apron Bib with sculpted 3D diagonal cloth drapery folds!
    bm_a = bmesh.new()
    uv_a = bm_a.loops.layers.uv.new("UVMap")
    nu_a, nv_a = 68, 52
    a_grid: list[list[bmesh.types.BMVert]] = []
    z_apron_top = 0.958
    z_apron_bot = 0.566

    def eval_apron_pt(ut: float, vt: float) -> Vector:
        """ut in [-1, +1] (-X to +X), vt in [0 (bottom U-curve), 1 (tucked into waistband Z=0.958)]."""
        u_curve = abs(ut) ** 2.12
        z_bot = z_apron_bot + 0.150 * u_curve
        z = z_bot + (z_apron_top - z_bot) * vt

        t_down = (SKIRT_Z_TOP - z) / (SKIRT_Z_TOP - SKIRT_Z_BOT)
        # Trim gathered waist (0.47 rad) -> lush rounded pear-curved mid-bib (0.585 rad) matching reference art!
        pear_swell = math.sin(min(1.0, 0.14 + 0.86 * (1.0 - vt)) * math.pi)
        half_ang = (0.47 + 0.112 * pear_swell) * math.sqrt(max(0.10, 1.0 - 0.26 * ((1.0 - vt) ** 3)))
        theta = math.pi + ut * half_ang

        rx, ry = eval_skirt_radius(theta, max(0.0, t_down))

        # Sculpted diagonal & waist-gathered 3D cotton drapery folds matching the reference photo
        # (gently calmed inside the lower-left 1.55x whale medallion zone so the 3D whale relief sits smoothly!)
        whale_calm = 1.0 - 0.72 * math.exp(-(((ut + 0.34) / 0.38) ** 2 + ((vt - 0.21) / 0.24) ** 2))
        diag1 = 0.0044 * math.sin((ut * 1.65 + vt * 1.45) * math.pi + 0.35) * math.sin(vt * math.pi)
        diag2 = 0.0030 * math.cos((ut * 2.70 - vt * 1.25) * math.pi - 0.25) * ((1.0 - vt) ** 0.55) * math.sin(vt * math.pi)
        waist_pleats = 0.0024 * (vt ** 1.6) * math.sin(vt * math.pi) * math.cos(ut * 4.5 * math.pi)
        apron_fold = (diag1 + diag2 + waist_pleats) * whale_calm

        hip_clear = 0.0155 + 0.0075 * (abs(ut) ** 1.50) * math.sin(vt * math.pi)
        rad_x = rx + hip_clear + apron_fold
        rad_y = ry + hip_clear + apron_fold
        return Vector((-rad_x * math.sin(theta), 0.005 + rad_y * math.cos(theta), z))

    def _apron_se_uv(ut_raw: float, vt_raw: float) -> tuple[float, float]:
        """Map square (ut_raw in [-1,1], vt_raw in [0,1]) onto a C2-smooth L^6 superellipse U-apron domain."""
        wd = 1.0 - vt_raw
        m_inf = max(abs(ut_raw), wd)
        if m_inf < 1e-6:
            return ut_raw, vt_raw
        m_p = ((abs(ut_raw) ** 6.0) + (wd ** 6.0)) ** (1.0 / 6.0)
        sc = m_inf / m_p
        return ut_raw * sc, 1.0 - wd * sc

    for j in range(nv_a):
        vt_r = j / (nv_a - 1)
        row = []
        for i in range(nu_a):
            ut_r = (i / (nu_a - 1)) * 2.0 - 1.0
            ut, vt = _apron_se_uv(ut_r, vt_r)
            row.append(bm_a.verts.new(eval_apron_pt(ut, vt)))
        a_grid.append(row)

    for j in range(nv_a - 1):
        for i in range(nu_a - 1):
            f = bm_a.faces.new((a_grid[j][i], a_grid[j][i + 1], a_grid[j + 1][i + 1], a_grid[j + 1][i]))
            f.smooth = True
            for loop, (ii, jj) in zip(f.loops, ((i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1))):
                ut_l, vt_l = _apron_se_uv((ii / (nu_a - 1)) * 2.0 - 1.0, jj / (nv_a - 1))
                p_l = eval_apron_pt(ut_l, vt_l)
                u_tex = 0.5 + p_l.x / 0.270
                v_tex = (p_l.z - z_apron_bot) / (0.950 - z_apron_bot)
                loop[uv_a].uv = (max(0.01, min(0.99, u_tex)), max(0.01, min(0.99, v_tex)))

    bmesh.ops.recalc_face_normals(bm_a, faces=bm_a.faces)
    apron_mesh = bpy.data.meshes.new("Outfit_Apron_Bib")
    bm_a.to_mesh(apron_mesh)
    bm_a.free()
    apron_obj = bpy.data.objects.new("Outfit_Apron_Bib", apron_mesh)
    apron_obj.data.materials.append(mats["apron_whale"])
    shade_smooth(apron_obj)
    add_solidify(apron_obj, thickness=0.0032)
    add_subsurf(apron_obj, levels=1, render_levels=2)
    apply_anime_outline(apron_obj, mats["outline_lace"], thickness=0.00115)
    objs.append(link_object(apron_obj, collection))

    # Physical 3D Embossed Cute Spouting Whale Relief hugged flush onto Outfit_Apron_Bib!
    objs.append(_build_apron_whale_3d_relief(
        eval_apron_pt=eval_apron_pt,
        z_top=z_apron_top,
        z_bot_center=z_apron_bot,
        mats=mats,
        collection=collection,
    ))

    # Cloud-Fluffy Wide Scalloped Victorian Box-Pleat U-Ruffle along the exact L^6 Superellipse Apron Perimeter!
    vt_max_ruf = 0.962  # Tucked cleanly beneath Outfit_ApronWaistband with zero side-waist horns!
    perim_params: list[tuple[float, float]] = []
    n_perim = 240
    exp_se = 2.0 / 6.0  # Matches _apron_se_uv L^6 boundary 1:1 while rounding lower corners with C2 continuity!
    for k in range(n_perim + 1):
        alpha = math.pi * (k / n_perim)  # 0 (left waist) -> pi/2 (bottom center) -> pi (right waist)
        ca = math.cos(alpha)
        sa = math.sin(alpha)
        ut_p = (-0.992 * (abs(ca) ** exp_se)) if ca >= 0.0 else (0.992 * (abs(ca) ** exp_se))
        vt_p = vt_max_ruf - (vt_max_ruf - 0.006) * (sa ** exp_se)
        perim_params.append((ut_p, vt_p))

    ap_pts: list[Vector] = []
    ap_nrm: list[Vector] = []
    for ut, vt in perim_params:
        p = eval_apron_pt(ut, vt)
        waist_tuck = max(0.0, (vt - 0.85) / max(1e-4, vt_max_ruf - 0.85))
        # Smooth analytical outward front normal across the apron dome
        nrm = Vector((p.x * 0.85, p.y - 0.025, 0.065)).normalized()
        if nrm.y > 0.0:
            nrm = -nrm
        ap_pts.append(p - nrm * (0.0015 * waist_tuck))
        ap_nrm.append(nrm)

    # Resample U-perimeter to uniform 3D arc-length so pleats have 100% uniform width & zero corner bunching!
    cum_len = [0.0]
    for k in range(1, len(ap_pts)):
        cum_len.append(cum_len[-1] + (ap_pts[k] - ap_pts[k - 1]).length)
    total_len = cum_len[-1]
    u_pts: list[Vector] = []
    u_nrm: list[Vector] = []
    idx_seg = 0
    for k in range(n_perim + 1):
        s_tgt = total_len * (k / n_perim)
        while idx_seg < len(cum_len) - 2 and cum_len[idx_seg + 1] < s_tgt:
            idx_seg += 1
        seg_w = max(1e-8, cum_len[idx_seg + 1] - cum_len[idx_seg])
        t_seg = max(0.0, min(1.0, (s_tgt - cum_len[idx_seg]) / seg_w))
        u_pts.append(ap_pts[idx_seg].lerp(ap_pts[idx_seg + 1], t_seg))
        u_nrm.append(ap_nrm[idx_seg].lerp(ap_nrm[idx_seg + 1], t_seg).normalized())

    ap_out: list[Vector] = []
    n_ap = len(u_pts)
    for idx_a in range(n_ap):
        tang_a = (u_pts[min(n_ap - 1, idx_a + 2)] - u_pts[max(0, idx_a - 2)]).normalized()
        nrm_a = u_nrm[idx_a]
        out_in_plane = tang_a.cross(nrm_a).normalized()
        ap_out.append((out_in_plane * 0.90 + nrm_a * 0.28).normalized())

    objs.append(create_pleated_ruffle_strip(
        name="Outfit_Apron_Ruffle",
        path_pts=u_pts,
        out_dirs=ap_out,
        norm_dirs=u_nrm,
        width=0.050,
        n_pleats=36,
        pleat_amp=0.0148,
        cyclic=False,
        v_steps=8,
        solidify_thickness=0.0034,
        material=mats["white_cloth"],
        outline_mat=mats["outline_lace"],
        collection=collection,
        scallop_amp=0.25,
        width_end_taper=0.48,
    ))

    # Plump, Heart-Arched Giant Crisp White Maid Back Waist Bow (pitched so tails drape proudly over back skirt!)
    objs.append(create_ribbon_bow(
        name="Outfit_BackWaistBow",
        location=Vector((0.0, 0.098, 0.960)),
        rotation_euler=(-0.38, 0.0, math.pi),
        scale=1.0,
        loop_width=0.172,
        loop_height=0.084,
        loop_depth=0.040,
        tail_length=0.225,
        tail_spread=0.38,
        material=mats["white_cloth"],
        outline_mat=mats["outline_lace"],
        collection=collection,
    ))

    return objs


def build_legs_and_mary_jane_shoes(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Build dense deformation-ready white-stockinged anime legs & glossy patent Mary Jane shoes."""
    objs: list[bpy.types.Object] = []

    # Dense 46-ring leg parameter schedule with extra edge-loop concentration right around KNEE_Z (t ~ 0.41)!
    leg_s_samples = _dense_limb_samples(46, joint_center=0.40, joint_width=0.085)

    for side, sfx in ((-1.0, "R"), (1.0, "L")):
        cx = side * HIP_X

        # 1. Leg + Foot in White Stockings (46 rings x 32 radial verts for silky >120 deg knee bends!)
        leg_rings: list[list[Vector]] = []
        n_c = 32
        leg_prof = [
            (0.805, 0.061, 0.065, 0.005),   # Upper thigh / hip crease
            (0.680, 0.055, 0.058, 0.004),   # Mid thigh
            (0.540, 0.044, 0.046, 0.002),   # Above knee
            (0.435, 0.038, 0.040, -0.002),  # Knee joint (KNEE_Z)
            (0.320, 0.042, 0.044, 0.006),   # Graceful anime calf curve
            (0.195, 0.030, 0.032, 0.004),   # Slender lower shin
            (0.105, 0.0235, 0.0255, 0.002), # Dainty ankle
            (0.065, 0.0255, 0.0335, -0.008),
            (0.036, 0.0295, 0.0615, -0.038),
            (0.025, 0.0255, 0.0415, -0.075),
        ]

        for s_u in leg_s_samples:
            t_all = s_u * (len(leg_prof) - 1)
            idx = min(len(leg_prof) - 2, int(t_all))
            ft = t_all - idx
            fts = ft * ft * (3.0 - 2.0 * ft)
            z0, rx0, ry0, yo0 = leg_prof[idx]
            z1, rx1, ry1, yo1 = leg_prof[idx + 1]
            z = z0 + (z1 - z0) * fts
            rx = rx0 + (rx1 - rx0) * fts
            ry = ry0 + (ry1 - ry0) * fts
            yo = yo0 + (yo1 - yo0) * fts

            # Subtle anatomical kneecap contour near KNEE_Z
            knee_mask = math.exp(-(((z - KNEE_Z) / 0.035) ** 2))
            ring = []
            for i in range(n_c):
                th = (i / n_c) * 2.0 * math.pi
                dx = -math.sin(th)
                dy = math.cos(th)
                patella = -0.0022 * knee_mask * (max(0.0, -dy) ** 2)
                ring.append(Vector((cx + rx * dx, yo + ry * dy + patella, z)))
            leg_rings.append(ring)

        leg_obj = create_lofted_mesh(
            name=f"Body_Leg_{sfx}",
            rings=leg_rings,
            cyclic_u=True,
            cap_start=True,
            cap_end=True,
            material=mats["stockings"],
            collection=collection,
        )
        add_subsurf(leg_obj, levels=1, render_levels=2)
        apply_anime_outline(leg_obj, mats["outline_lace"], thickness=0.00105)
        objs.append(leg_obj)

        # 2. Glossy Patent-Leather Mary Jane Shoe (sculpted low heel + sole welt + rounded anime toe box!)
        nu_s = 44
        shoe_rings: list[list[Vector]] = []
        y_center = -0.036

        def shoe_outline_pt(th: float, scale_xy: float, z_val: float) -> Vector:
            dx = -math.sin(th)
            dy = math.cos(th)
            len_f = 0.090 if dy < 0.0 else 0.068
            # Cute rounded oval anime Mary Jane toe box
            wid_f = 0.0375 + 0.0065 * (max(0.0, -dy) ** 0.85)
            return Vector((cx + wid_f * scale_xy * dx, y_center + len_f * scale_xy * dy, z_val))

        # Concentric sole bottom rings + cute 14mm low maid heel step at back (dy > 0.15)!
        for s_sole in (0.15, 0.55, 0.96, 1.05):
            ring = []
            for i in range(nu_s):
                th = (i / nu_s) * 2.0 * math.pi
                dy = math.cos(th)
                arch = 0.014 * math.exp(-(((dy + 0.06) / 0.19) ** 2)) * (s_sole ** 0.5)
                ring.append(shoe_outline_pt(th, s_sole, 0.002 + (arch if s_sole > 0.8 else 0.0)))
            shoe_rings.append(ring)

        # Welt groove + rounded patent-leather upper rising to scooped Mary Jane rim!
        for vt in (0.12, 0.22, 0.48, 0.76, 1.00, 1.08):
            ring = []
            for i in range(nu_s):
                th = (i / nu_s) * 2.0 * math.pi
                dy = math.cos(th)
                arch = 0.014 * math.exp(-(((dy + 0.06) / 0.19) ** 2)) * max(0.0, 1.0 - vt * 2.4)
                scoop = math.exp(-(((dy + 0.16) / 0.37) ** 2))
                z_rim = 0.077 - 0.040 * scoop - 0.022 * max(0.0, -dy - 0.34)

                if vt <= 1.0:
                    welt_lip = 0.03 * math.exp(-(((vt - 0.14) / 0.06) ** 2))
                    welt = 1.04 - 0.125 * (vt ** 1.18) + welt_lip
                    pz = arch + (z_rim - arch) * vt
                    pt = shoe_outline_pt(th, welt, pz)
                    if dy < -0.30 and vt > 0.62:
                        cov = min(1.0, (-dy - 0.30) / 0.60) * ((vt - 0.62) / 0.38)
                        pt.x = cx + (pt.x - cx) * (1.0 - 0.56 * cov)
                        pt.y = -0.068 + (pt.y - (-0.068)) * (1.0 - 0.46 * cov)
                        pt.z += 0.0095 * math.sin(cov * math.pi * 0.65)
                else:
                    pt = shoe_outline_pt(th, 0.72, z_rim - 0.003)
                    if dy < -0.30:
                        cov = min(1.0, (-dy - 0.30) / 0.56)
                        pt.x = cx + (pt.x - cx) * (1.0 - 0.85 * cov)
                        pt.y = -0.066 + (pt.y - (-0.066)) * (1.0 - 0.75 * cov)
                        pt.z = z_rim + 0.0065 * cov
                ring.append(pt)
            shoe_rings.append(ring)

        shoe_obj = create_lofted_mesh(
            name=f"Outfit_Shoe_{sfx}",
            rings=shoe_rings,
            cyclic_u=True,
            cap_start=True,
            cap_end=True,
            material=mats["shoes_leather"],
            collection=collection,
        )
        add_subsurf(shoe_obj, levels=1, render_levels=2)
        apply_anime_outline(shoe_obj, mats["outline_dark"], thickness=0.00115)
        objs.append(shoe_obj)

        # Curved Mary Jane Instep Strap + Gleaming Silver Buckle (>=3.0mm print wall)!
        strap_rings = []
        for k in range(17):
            ut = (k / 16.0) * 2.0 - 1.0
            ang = ut * 1.36
            sx_p = cx + side * 0.0365 * math.sin(ang)
            sy_p = -0.039 - 0.010 * math.cos(ang)
            sz_p = 0.042 + 0.030 * math.cos(ang)
            strap_rings.append([
                Vector((sx_p, sy_p - 0.0062, sz_p)),
                Vector((sx_p, sy_p + 0.0062, sz_p)),
            ])
        st_shoe = create_lofted_mesh(
            f"Outfit_ShoeStrap_{sfx}",
            strap_rings,
            cyclic_u=False,
            material=mats["shoes_leather"],
            collection=collection,
        )
        add_solidify(st_shoe, thickness=0.0030)
        add_subsurf(st_shoe, levels=1, render_levels=2)
        apply_anime_outline(st_shoe, mats["outline_dark"], thickness=0.00085)
        objs.append(st_shoe)

        bpy.ops.mesh.primitive_torus_add(
            major_radius=0.0062,
            minor_radius=0.0018,
            major_segments=18,
            minor_segments=10,
            location=(cx + side * 0.0335, -0.041, 0.054),
            rotation=(0.0, side * 1.15, 0.0),
        )
        buckle = bpy.context.active_object
        buckle.name = f"Outfit_ShoeBuckle_{sfx}"
        buckle.data.name = f"Outfit_ShoeBuckle_{sfx}"
        buckle.data.materials.append(mats["silver_metal"])
        shade_smooth(buckle)
        link_object(buckle, collection)
        objs.append(buckle)

    return objs


def get_whale_tail_spine(n_pts: int = 7) -> list[Vector]:
    """Lower-rooted symmetric Rest-Pose Whale Tail spine (sacrum Z=0.80 -> dipping smoothly to Z=0.52 -> sweeping up!)."""
    ctrl = [
        Vector((0.0, 0.068, 0.800)),   # Lower-rooted tail base inside sacrum (Z=0.80)
        Vector((0.0, 0.165, 0.665)),   # Smooth downward sweep behind upper-mid skirt
        Vector((0.0, 0.285, 0.555)),   # Descending behind mid skirt
        Vector((0.0, 0.420, 0.520)),   # Lowest curve point at Z=0.52 behind lower-mid skirt!
        Vector((0.0, 0.555, 0.565)),   # Sweeping gracefully outward & upward
        Vector((0.0, 0.665, 0.675)),   # Caudal peduncle base of fluke
        Vector((0.0, 0.745, 0.815)),   # Upright-curving fluke tip / median notch
    ]
    if n_pts == len(ctrl):
        return ctrl
    from hair import _catmull_rom_spline
    return _catmull_rom_spline(ctrl, n_pts)


def build_whale_tail(mats: dict, collection: bpy.types.Collection) -> bpy.types.Object:
    """Sculpt a 100% watertight genus-0 bifurcating cetacean tail with heart-crescent flukes & V-pointed ventral stripe!"""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    # 1. Muscular hydrodynamic tail peduncle (from sacrum s=0 to bifurcation saddle s=0.75)
    n_s = 64
    n_c = 48
    spine = get_whale_tail_spine(n_s)
    n_ped = sum(1 for j in range(n_s) if (j / (n_s - 1)) <= 0.75)
    j_v_tip = int(0.88 * (n_ped - 1))

    ped_v_rings: list[list[bmesh.types.BMVert]] = []
    ped_pts: list[list[Vector]] = []

    for j in range(n_ped):
        ts = j / max(1, n_ped - 1)
        p = spine[j]
        tang = (spine[min(n_s - 1, j + 1)] - spine[max(0, j - 1)]).normalized()
        ax_x = Vector((1.0, 0.0, 0.0))
        ax_up = ax_x.cross(tang).normalized()
        if ax_up.z < 0.0:
            ax_up = -ax_up

        # Smooth muscular taper down to a sleek slender cetacean wrist (rx~0.024m, rz~0.025m) before fluke saddle!
        t_wrist = min(1.0, ts / 0.92)
        wrist_taper = (1.0 - t_wrist) ** 1.12
        t_fl = max(0.0, (ts - 0.88) / 0.12)
        s_flare = t_fl * t_fl * (3.0 - 2.0 * t_fl)
        keel = math.sin(min(1.0, max(0.0, (ts - 0.45) / 0.50)) * math.pi)

        rx = 0.0232 + 0.0315 * wrist_taper + 0.0045 * s_flare
        rz = 0.0242 + 0.0325 * wrist_taper + 0.0022 * keel - 0.0020 * s_flare

        # Taper ventral stripe angular span (i in 30..42 around ang=1.5*pi) down to a razor V-point at j_v_tip!
        if j <= j_v_tip:
            tv_prog = j / max(1, j_v_tip)
            v_taper = max(0.004, (1.0 - tv_prog) ** 1.08)
        else:
            v_taper = 0.004 + 0.06 * ((j - j_v_tip) / max(1, n_ped - 1 - j_v_tip))
        half_v_ang = 0.25 * math.pi * v_taper

        pts_row: list[Vector] = []
        for i in range(n_c):
            if 30 <= i <= 42:
                tv_i = (i - 30) / 12.0
                ang = (1.5 * math.pi - half_v_ang) + 2.0 * half_v_ang * tv_i
            else:
                k_d = (i - 42) % n_c
                td_i = k_d / 36.0
                dorsal_span = 2.0 * math.pi - 2.0 * half_v_ang
                ang = (1.5 * math.pi + half_v_ang) + dorsal_span * td_i

            keel_pinch = 1.0 + 0.06 * keel * (abs(math.sin(ang)) ** 2.2)
            pt = p + ax_x * (rx * math.cos(ang)) + ax_up * (rz * math.sin(ang) * keel_pinch)
            pts_row.append(pt)

        ped_pts.append(pts_row)
        ped_v_rings.append([bm.verts.new(pt) for pt in pts_row])

    # Loft peduncle quads + sacrum root cap
    for j in range(n_ped - 1):
        v0 = j / max(1, n_ped - 1)
        v1 = (j + 1) / max(1, n_ped - 1)
        for i in range(n_c):
            inext = (i + 1) % n_c
            f = bm.faces.new((ped_v_rings[j][i], ped_v_rings[j][inext], ped_v_rings[j + 1][inext], ped_v_rings[j + 1][i]))
            f.smooth = True
            f.material_index = 1 if (j < j_v_tip and 30 <= i < 42) else 0
            for loop, uv in zip(f.loops, ((i / n_c, v0), ((i + 1) / n_c, v0), ((i + 1) / n_c, v1), (i / n_c, v1))):
                loop[uv_layer].uv = uv

    c_root = bm.verts.new(sum(ped_pts[0], Vector((0.0, 0.0, 0.0))) / n_c)
    for i in range(n_c):
        inext = (i + 1) % n_c
        f_cap = bm.faces.new((c_root, ped_v_rings[0][inext], ped_v_rings[0][i]))
        f_cap.smooth = True
        f_cap.material_index = 0

    # 2. True Genus-0 Manifold Bifurcation into Broad Heart-Shaped Twin Crescent Whale Flukes (span ±0.175m)!
    v_split = ped_v_rings[-1]
    pts_split = ped_pts[-1]
    p_split = spine[n_ped - 1]
    tang_f = (spine[-1] - p_split).normalized()
    ax_x = Vector((1.0, 0.0, 0.0))
    ax_up = ax_x.cross(tang_f).normalized()
    if ax_up.z < 0.0:
        ax_up = -ax_up

    # Deep, crisp central V-notch at trailing saddle so upturned tips form an unmistakable heart-crescent V!
    p_notch = p_split + tang_f * 0.030
    v_notch = bm.verts.new(p_notch)

    base_verts_L = [v_split[i % n_c] for i in range(36, 61)] + [v_notch]
    base_pts_L = [pts_split[i % n_c] for i in range(36, 61)] + [p_notch]
    base_verts_R = [v_split[i] for i in range(12, 37)] + [v_notch]
    base_pts_R = [pts_split[i] for i in range(12, 37)] + [p_notch]

    m_f = 26  # k=12 is leading edge, k=25 is crisp trailing edge!
    n_lobe = 30

    for side, base_v_loop, base_p_loop in (
        (1.0, base_verts_L, base_pts_L),
        (-1.0, base_verts_R, base_pts_R),
    ):
        lobe_v_rings: list[list[bmesh.types.BMVert]] = [base_v_loop]
        last_pts: list[Vector] = base_p_loop

        for j in range(1, n_lobe):
            u = j / (n_lobe - 1)  # u in (0 -> 1] from peduncle split ring to pointed crescent fluke tip!
            t_b = min(1.0, u / 0.28)
            w_blade = t_b * t_b * (3.0 - 2.0 * t_b)

            # Broad, upturned crescent fluke centerline reaching exact ±0.185m span with high pointed tips!
            span_x = side * (0.022 * u + 0.163 * (u ** 0.84))
            along_t = 0.016 * u + 0.168 * (u ** 1.48) + 0.008 * math.sin(u * math.pi)
            up_lift = 0.007 * (u ** 1.40)
            center_l = p_split + ax_x * span_x + tang_f * along_t + ax_up * up_lift

            sweep_ang = 0.58 * (1.0 - 0.42 * u)
            dir_lead = (ax_x * (side * math.cos(sweep_ang)) - tang_f * math.sin(sweep_ang)).normalized()
            dir_trail = -dir_lead

            # Heart-crescent chord profile (full rounded mid-lobe tapering to crisp pointed crescent tips!)
            chord = 0.132 * (math.sin(min(1.0, 0.16 + 0.84 * u) * math.pi) ** 0.78) * (1.0 - 0.55 * (u ** 2.4))
            chord = max(0.0034, chord)
            thick = 0.022 * ((1.0 - u) ** 0.88) + 0.0034

            ring_pts: list[Vector] = []
            for k in range(m_f):
                if k <= 12:
                    phi = math.pi * ((k + 1) / 13.0)
                    sin_up = (-side) * math.sin(phi)
                    cos_ch = math.cos(phi)
                elif k < 25:
                    phi = math.pi * ((25 - k) / 13.0)
                    sin_up = (+side) * math.sin(phi)
                    cos_ch = math.cos(phi)
                else:
                    sin_up = 0.0
                    cos_ch = 1.0

                foil_env = (0.70 - 0.28 * cos_ch) * 0.94
                # Concave crescent scoop near inner trailing V-notch + gentle cetacean trailing wave
                v_scoop = -0.018 * math.sin(u * math.pi) * ((1.0 - u) ** 0.65) * max(0.0, cos_ch)
                scallop = 0.0022 * math.sin(u * 5.0 * math.pi) * max(0.0, cos_ch) * math.sin(u * math.pi)

                p_blade = (
                    center_l
                    + dir_trail * (0.5 * chord * cos_ch + v_scoop + scallop)
                    + ax_up * (0.5 * thick * sin_up * foil_env)
                )

                p_root_ext = base_p_loop[k] + ax_x * (side * 0.058 * u) + tang_f * (0.056 * u)
                pt_final = p_root_ext.lerp(p_blade, w_blade)
                ring_pts.append(pt_final)

            last_pts = ring_pts
            lobe_v_rings.append([bm.verts.new(pt) for pt in ring_pts])

        for j in range(n_lobe - 1):
            v0 = j / max(1, n_lobe - 1)
            v1 = (j + 1) / max(1, n_lobe - 1)
            for k in range(m_f):
                knext = (k + 1) % m_f
                f = bm.faces.new((lobe_v_rings[j][k], lobe_v_rings[j][knext], lobe_v_rings[j + 1][knext], lobe_v_rings[j + 1][k]))
                f.smooth = True
                f.material_index = 0
                for loop, uv in zip(f.loops, ((k / m_f, v0), ((k + 1) / m_f, v0), ((k + 1) / m_f, v1), (k / m_f, v1))):
                    loop[uv_layer].uv = uv

        c_tip = bm.verts.new(sum(last_pts, Vector((0.0, 0.0, 0.0))) / m_f)
        for k in range(m_f):
            knext = (k + 1) % m_f
            f_tip = bm.faces.new((lobe_v_rings[-1][k], lobe_v_rings[-1][knext], c_tip))
            f_tip.smooth = True
            f_tip.material_index = 0

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Body_WhaleTail")
    bm.to_mesh(mesh)
    bm.free()

    tail_obj = bpy.data.objects.new("Body_WhaleTail", mesh)
    tail_obj.data.materials.append(mats["whale_dorsal"])
    tail_obj.data.materials.append(mats["whale_ventral"])
    shade_smooth(tail_obj)
    add_subsurf(tail_obj, levels=1, render_levels=2)
    apply_anime_outline(tail_obj, mats["outline_dark"], thickness=0.00145)
    return link_object(tail_obj, collection)


def build_all_body_and_outfit(mats: dict, collection: bpy.types.Collection) -> list[bpy.types.Object]:
    """Build the entire Whale-Girl Maid body, couture outfit, shoes, accessories, and two-tone whale tail."""
    objs: list[bpy.types.Object] = []
    objs.extend(build_neck_and_upper_skin(mats, collection))
    objs.extend(build_bodice_collar_and_sleeves(mats, collection))
    objs.extend(build_skirt_petticoat_and_apron(mats, collection))
    objs.extend(build_legs_and_mary_jane_shoes(mats, collection))
    objs.append(build_whale_tail(mats, collection))
    return objs
