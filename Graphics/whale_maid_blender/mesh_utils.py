"""Precision quad-mesh lofting, scalloped Victorian pleated maid ruffles, and 3D couture ribbon bows."""

from __future__ import annotations
import math
import bpy
import bmesh
from mathutils import Vector, Matrix


def link_object(obj: bpy.types.Object, collection: bpy.types.Collection | None = None) -> bpy.types.Object:
    if collection is None:
        collection = bpy.context.scene.collection
    if obj.name not in collection.objects:
        collection.objects.link(obj)
    return obj


def shade_smooth(obj: bpy.types.Object) -> None:
    if obj.type == "MESH":
        for poly in obj.data.polygons:
            poly.use_smooth = True


def add_subsurf(obj: bpy.types.Object, levels: int = 2, render_levels: int | None = None) -> bpy.types.Modifier:
    mod = obj.modifiers.new(name="Subsurf", type="SUBSURF")
    mod.levels = levels
    mod.render_levels = render_levels if render_levels is not None else levels
    return mod


def add_solidify(obj: bpy.types.Object, thickness: float = 0.002, offset: float = 0.0) -> bpy.types.Modifier:
    mod = obj.modifiers.new(name="Solidify", type="SOLIDIFY")
    mod.thickness = thickness
    mod.offset = offset
    mod.use_even_offset = True
    mod.use_rim = True
    return mod


def create_lofted_mesh(
    name: str,
    rings: list[list[Vector]],
    cyclic_u: bool = True,
    cap_start: bool = False,
    cap_end: bool = False,
    material: bpy.types.Material | None = None,
    u_offset: float = 0.0,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Loft a clean quad mesh with UVs from an ordered list of vertex rings.

    All rings must have the same vertex count M.
    UV convention:
      u in [0, 1] wraps around each ring
      v in [0, 1] runs from rings[0] (v=0) to rings[-1] (v=1)
    """
    n_rings = len(rings)
    assert n_rings >= 2, "Need at least 2 rings to loft"
    m = len(rings[0])
    for r in rings:
        assert len(r) == m, "All rings must have equal vertex count"

    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    bm_rings: list[list[bmesh.types.BMVert]] = []
    for ring in rings:
        bm_rings.append([bm.verts.new(co) for co in ring])

    u_cols = m if cyclic_u else (m - 1)
    for j in range(n_rings - 1):
        v0 = j / (n_rings - 1)
        v1 = (j + 1) / (n_rings - 1)
        for i in range(u_cols):
            i_next = (i + 1) % m
            u0 = (i / u_cols) + u_offset
            u1 = ((i + 1) / u_cols) + u_offset
            f = bm.faces.new((
                bm_rings[j][i],
                bm_rings[j][i_next],
                bm_rings[j + 1][i_next],
                bm_rings[j + 1][i],
            ))
            f.smooth = True
            uvs = ((u0, v0), (u1, v0), (u1, v1), (u0, v1))
            for loop, uv in zip(f.loops, uvs):
                loop[uv_layer].uv = uv

    if cap_start and cyclic_u:
        center = sum(rings[0], Vector((0.0, 0.0, 0.0))) / m
        cv = bm.verts.new(center)
        for i in range(m):
            i_next = (i + 1) % m
            f = bm.faces.new((cv, bm_rings[0][i_next], bm_rings[0][i]))
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, 0.0)

    if cap_end and cyclic_u:
        center = sum(rings[-1], Vector((0.0, 0.0, 0.0))) / m
        cv = bm.verts.new(center)
        for i in range(m):
            i_next = (i + 1) % m
            f = bm.faces.new((bm_rings[-1][i], bm_rings[-1][i_next], cv))
            f.smooth = True
            for loop in f.loops:
                loop[uv_layer].uv = (0.5, 1.0)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    if material is not None:
        obj.data.materials.append(material)
    shade_smooth(obj)
    return link_object(obj, collection)


def create_pleated_ruffle_strip(
    name: str,
    path_pts: list[Vector],
    out_dirs: list[Vector],
    norm_dirs: list[Vector],
    width: float = 0.032,
    n_pleats: int = 24,
    pleat_amp: float = 0.0085,
    cyclic: bool = False,
    v_steps: int = 6,
    solidify_thickness: float = 0.0015,
    material: bpy.types.Material | None = None,
    outline_mat: bpy.types.Material | None = None,
    collection: bpy.types.Collection | None = None,
    scallop_amp: float = 0.16,
    width_end_taper: float = 0.0,
) -> bpy.types.Object:
    """Generate a couture sinusoidal-pleated Victorian maid lace ruffle with scalloped lace hem.

    path_pts: stitched inner seam points (N points; ensure N >= 4 * n_pleats for crisp waves)
    out_dirs: direction from stitched seam toward free outer ruffle edge at each point
    norm_dirs: surface normal along which pleats wave up and down
    scallop_amp: amplitude of rounded broderie-anglaise scalloped arches along outer lace hem
    width_end_taper: optional fractional width taper [0..0.8] near open strip ends (when cyclic=False)
    """
    n_pts = len(path_pts)
    assert len(out_dirs) == n_pts and len(norm_dirs) == n_pts

    tangents: list[Vector] = []
    for i in range(n_pts):
        if cyclic:
            prev_p = path_pts[(i - 1) % n_pts]
            next_p = path_pts[(i + 1) % n_pts]
        else:
            prev_p = path_pts[max(0, i - 1)]
            next_p = path_pts[min(n_pts - 1, i + 1)]
        t = next_p - prev_p
        tangents.append(t.normalized() if t.length > 1e-6 else Vector((1.0, 0.0, 0.0)))

    steps_v = max(5, v_steps)
    rings: list[list[Vector]] = []
    denom = n_pts if cyclic else max(1, n_pts - 1)

    for kv in range(steps_v):
        vt = kv / (steps_v - 1)  # 0 at stitched seam -> 1 at scalloped lace edge
        ring: list[Vector] = []
        for i in range(n_pts):
            s = i / denom
            end_taper = 1.0 if cyclic else (math.sin(math.pi * min(1.0, max(0.0, s))) ** 0.32)
            w_scale = 1.0
            if (not cyclic) and width_end_taper > 0.0:
                edge_u = max(0.0, (abs(2.0 * s - 1.0) - 0.68) / 0.32)
                w_scale = 1.0 - width_end_taper * (edge_u * edge_u * (3.0 - 2.0 * edge_u))
            phase = 2.0 * math.pi * n_pleats * s

            # Cloud-fluffy Victorian box/petal pleat profile + gentle tangential S-fold bunching
            wave = (0.80 * math.sin(phase) + 0.16 * math.sin(3.0 * phase) - 0.04 * math.cos(2.0 * phase)) * end_taper
            bunch = 0.068 * math.cos(phase) * pleat_amp * (vt ** 1.05) * end_taper

            # Delicate rounded scalloped lace hem wave (2 rounded arches per full pleat period!)
            arch = abs(math.sin(phase)) ** 0.65
            scallop = 1.0 + scallop_amp * ((arch - 0.32) * (vt ** 1.28)) * end_taper

            od = out_dirs[i].normalized()
            nd = norm_dirs[i].normalized()
            td = tangents[i]

            # Lush outward petal-bell loft across mid-to-outer ruffle for cloud-like volume
            curl_lift = (0.24 * (vt ** 1.6) + 0.12 * math.sin(vt * math.pi)) * pleat_amp * end_taper

            p = (
                path_pts[i]
                + od * (width * w_scale * vt * scallop)
                + nd * (pleat_amp * (0.08 + 0.92 * (vt ** 1.12)) * wave + curl_lift)
                + td * bunch
            )
            ring.append(p)
        rings.append(ring)

    obj = create_lofted_mesh(
        name=name,
        rings=rings,
        cyclic_u=cyclic,
        cap_start=False,
        cap_end=False,
        material=material,
        collection=collection,
    )
    add_solidify(obj, thickness=solidify_thickness, offset=0.0)
    add_subsurf(obj, levels=1, render_levels=1)
    if outline_mat is not None:
        from materials import apply_anime_outline
        apply_anime_outline(obj, outline_mat, thickness=0.00085)
    return obj


def create_ribbon_bow(
    name: str,
    location: Vector,
    rotation_euler: tuple[float, float, float] = (0.0, 0.0, 0.0),
    scale: float = 1.0,
    loop_width: float = 0.055,
    loop_height: float = 0.034,
    loop_depth: float = 0.018,
    tail_length: float = 0.065,
    tail_spread: float = 0.42,
    material: bpy.types.Material | None = None,
    trim_material: bpy.types.Material | None = None,
    outline_mat: bpy.types.Material | None = None,
    collection: bpy.types.Collection | None = None,
) -> bpy.types.Object:
    """Build a sculpted AAA anime couture ribbon bow (rounded dimpled loops + plump knot + S-tails)."""
    bm = bmesh.new()
    uv_layer = bm.loops.layers.uv.new("UVMap")

    def add_grid(grid: list[list[Vector]], cyclic_v: bool = False, mat_idx: int = 0) -> None:
        nu = len(grid)
        nv = len(grid[0])
        v_grid = [[bm.verts.new(p) for p in row] for row in grid]
        v_cols = nv if cyclic_v else (nv - 1)
        for i in range(nu - 1):
            for j in range(v_cols):
                jn = (j + 1) % nv
                f = bm.faces.new((v_grid[i][j], v_grid[i + 1][j], v_grid[i + 1][jn], v_grid[i][jn]))
                f.smooth = True
                if mat_idx == -1:
                    f.material_index = 1 if (j == 0 or j == v_cols - 1) else 0
                else:
                    f.material_index = mat_idx
                for loop, uv in zip(
                    f.loops,
                    (
                        (i / (nu - 1), j / v_cols),
                        ((i + 1) / (nu - 1), j / v_cols),
                        ((i + 1) / (nu - 1), (j + 1) / v_cols),
                        (i / (nu - 1), (j + 1) / v_cols),
                    ),
                ):
                    loop[uv_layer].uv = uv

    # 1. Left & Right plump heart-arched folded ribbon loops (bow faces -Y in local coords)
    for side in (-1.0, 1.0):
        nu, nv = 24, 14
        grid: list[list[Vector]] = []
        for i in range(nu):
            th = (i / (nu - 1)) * 2.0 * math.pi  # 0 at knot front -> pi outer fold -> 2*pi knot back
            reach = math.sin(th * 0.5)            # 0 at knot, 1 at outer loop apex
            # Rounded teardrop loop profile: swells gracefully to 82% span, rounds softly at outer fold!
            x = side * (0.004 + loop_width * (reach ** 0.84))
            y = -loop_depth * 0.58 * math.sin(th) - 0.005 * (reach ** 0.9)

            # Cute anime upward wing-arch + softly rounded outer loop corners (zero boxy rectangle look!)
            z_center = 0.007 * (reach ** 1.1)
            outer_round = 1.0 - 0.14 * (reach ** 3.5)
            pinch = (0.20 + 0.86 * math.sin(reach * math.pi * 0.62)) * outer_round

            row: list[Vector] = []
            for j in range(nv):
                vt = (j / (nv - 1)) * 2.0 - 1.0  # -1 bottom border .. +1 top border
                # Twin couture gather-pleat creases radiating from knot across front face of ribbon!
                pleat_indent = (
                    -0.0034 * math.exp(-((vt * 2.6) ** 2))
                    + 0.0016 * math.cos(vt * math.pi * 1.5)
                ) * math.sin(th * 0.5) * max(0.0, -math.sin(th))
                # Softly arched top/bottom edges
                z = z_center + vt * (loop_height * 0.5) * pinch
                y_edge = y + pleat_indent + 0.0022 * (vt * vt) * reach
                # Subtle corner tuck at |vt| -> 1 near outer fold
                x_edge = x - side * 0.0035 * (vt * vt) * (reach ** 2.5)
                row.append(Vector((x_edge, y_edge, z)))
            grid.append(row)
        add_grid(grid, cyclic_v=False, mat_idx=(-1 if trim_material is not None else 0))

    # 2. Plump gathered center ribbon knot wrapping around the middle
    knot_rings: list[list[Vector]] = []
    kw, kh, kd = loop_width * 0.19 + 0.0045, loop_height * 0.34, loop_depth * 0.72
    for i in range(12):
        u_t = (i / 11) * 2.0 - 1.0
        row = []
        for j in range(16):
            ang = (j / 16) * 2.0 * math.pi
            # Subtle center silk fold ridge on knot
            knot_fold = 1.0 + 0.06 * math.cos(u_t * math.pi * 2.0) * max(0.0, math.sin(ang))
            px = u_t * kw * (1.0 - 0.16 * u_t * u_t)
            py = -kd * math.sin(ang) * (1.0 - 0.18 * u_t * u_t) * knot_fold - 0.0035
            pz = kh * math.cos(ang) * (1.0 - 0.14 * u_t * u_t)
            row.append(Vector((px, py, pz)))
        knot_rings.append(row)
    add_grid(knot_rings, cyclic_v=True, mat_idx=0)

    # 3. Left & Right gracefully S-draped ribbon tails with crisp swallowtail tips
    if tail_length > 1e-4:
        for side in (-1.0, 1.0):
            nu, nv = 16, 11
            t_grid: list[list[Vector]] = []
            for i in range(nu):
                t = i / (nu - 1)  # 0 at knot -> 1 at swallowtail tip
                w_tail = loop_height * (0.22 + 0.36 * (t ** 0.88))
                # Graceful S-flutter curve outward & forward
                cx = side * (0.004 + math.sin(tail_spread) * tail_length * (t ** 0.90) + 0.004 * math.sin(t * math.pi * 1.4))
                cz = -0.004 - math.cos(tail_spread) * tail_length * t
                cy = 0.002 - 0.0085 * math.sin(t * math.pi * 0.85) - 0.003 * t
                row = []
                for j in range(nv):
                    vt = (j / (nv - 1)) * 2.0 - 1.0
                    # Crisp couture swallowtail V-notch at tip
                    v_notch = 0.15 * tail_length * (1.0 - abs(vt)) * (t ** 4.5)
                    px = cx + side * math.cos(tail_spread) * (vt * w_tail * 0.5)
                    pz = cz + math.sin(tail_spread) * (vt * w_tail * 0.5) + v_notch
                    py = cy - 0.0022 * math.cos(vt * math.pi * 0.8) * math.sin(t * math.pi)
                    row.append(Vector((px, py, pz)))
                t_grid.append(row)
            add_grid(t_grid, cyclic_v=False, mat_idx=(-1 if trim_material is not None else 0))

            if trim_material is not None:
                trim_grid: list[list[Vector]] = []
                for i in range(nu):
                    t = i / (nu - 1)
                    if t >= 0.74:
                        row = [p + Vector((0.0, -0.0008, 0.0)) for p in t_grid[i]]
                        trim_grid.append(row)
                if len(trim_grid) >= 2:
                    add_grid(trim_grid, cyclic_v=False, mat_idx=1)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    if material is not None:
        obj.data.materials.append(material)
    if trim_material is not None:
        obj.data.materials.append(trim_material)

    shade_smooth(obj)
    obj.location = location
    obj.rotation_euler = rotation_euler
    obj.scale = (scale, scale, scale)

    add_solidify(obj, thickness=0.0026 / max(0.55, scale), offset=0.0)
    add_subsurf(obj, levels=1, render_levels=2)
    if outline_mat is not None:
        from materials import apply_anime_outline
        apply_anime_outline(obj, outline_mat, thickness=0.00095)
    return link_object(obj, collection)
