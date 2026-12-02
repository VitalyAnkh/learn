"""Collector-Grade 3D-Printable Watertight Manifold Garage-Kit Figure & 1:4 Bust Builder.

Usage:
    /Applications/Blender.app/Contents/MacOS/Blender --background --factory-startup \
        /Users/quan.zheng/projects/dev/learn/Graphics/whale_maid_blender/output/whale_maid.blend \
        --python /Users/quan.zheng/projects/dev/learn/Graphics/whale_maid_blender/print_figure.py

Optional test override (writes to custom directory without touching output/):
    WHALE_PRINT_OUT_DIR=/tmp/whale_print_test /Applications/Blender.app/Contents/MacOS/Blender ...

Deliverables (in memory without modifying whale_maid.blend on disk):
    1. output/whale_maid_3dprint_240mm.stl       (1:7 Scale Full Figure + Sculpted Ocean-Wave Base, 240.0 mm)
    2. output/whale_maid_bust_3dprint_120mm.stl  (1:4 Scale Portrait Bust on Classical Plinth, 120.0 mm)
    3. output/renders/11_3dprint_clay_figure.png (1600x1400 Hobby-Resin Clay Studio Showcase Render)
"""

from __future__ import annotations
import collections
import math
import os
import struct
import sys
import time
import bpy
import bmesh
from mathutils import Vector, Euler, Matrix
from mathutils.bvhtree import BVHTree


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


# =============================================================================
# 1. TOPOLOGY & MANIFOLD UTILITIES (IEEE-754 FLOAT32 SLICER-EXACT)
# =============================================================================

def _snap_vec_f32(co: Vector) -> tuple[float, float, float]:
    """Round coordinates to exact IEEE-754 float32 values matching Binary STL serialization."""
    return struct.unpack("<fff", struct.pack("<fff", float(co.x), float(co.y), float(co.z)))


def _cap_open_boundary_loops(bm: bmesh.types.BMesh) -> int:
    """Close open boundary loops on tubular/sheet meshes cleanly via triangle fan around loop centroid."""
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    boundary_edges = [e for e in bm.edges if e.is_boundary]
    if not boundary_edges:
        return 0

    visited_edges: set[bmesh.types.BMEdge] = set()
    vert_to_b_edges: dict[bmesh.types.BMVert, list[bmesh.types.BMEdge]] = collections.defaultdict(list)
    for e in boundary_edges:
        vert_to_b_edges[e.verts[0]].append(e)
        vert_to_b_edges[e.verts[1]].append(e)

    loops_capped = 0
    for start_e in boundary_edges:
        if start_e in visited_edges:
            continue
        loop_verts: list[bmesh.types.BMVert] = []
        curr_e = start_e
        curr_v = start_e.verts[0]
        while curr_e is not None and curr_e not in visited_edges:
            visited_edges.add(curr_e)
            loop_verts.append(curr_v)
            next_v = curr_e.other_vert(curr_v)
            next_e = None
            for cand in vert_to_b_edges[next_v]:
                if cand not in visited_edges:
                    next_e = cand
                    break
            curr_v = next_v
            curr_e = next_e

        if len(loop_verts) >= 3:
            center_co = sum((v.co for v in loop_verts), Vector((0.0, 0.0, 0.0))) / len(loop_verts)
            cv = bm.verts.new(center_co)
            n_lv = len(loop_verts)
            for idx in range(n_lv):
                v0 = loop_verts[idx]
                v1 = loop_verts[(idx + 1) % n_lv]
                if v0 != v1:
                    try:
                        bm.faces.new((v0, v1, cv))
                    except ValueError:
                        pass
            loops_capped += 1

    if loops_capped > 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return loops_capped


def _bisect_and_cap_solid(
    bm: bmesh.types.BMesh,
    plane_co: Vector,
    plane_no: Vector,
) -> None:
    """Bisect each disconnected sub-shell of `bm` independently and cap planar cut loops watertightly.

    Splitting multi-shell meshes (such as Phase-2 `Outfit_Bodice`, which embeds 13 3D piping/pintuck tubes
    alongside the main torso shell) before `triangle_fill` prevents intersecting 2D cut loops on Z=1.10!
    """
    if not bm.faces:
        return
    p_no = plane_no.normalized()

    bm.faces.ensure_lookup_table()
    visited_f: set[bmesh.types.BMFace] = set()
    f_comps: list[list[bmesh.types.BMFace]] = []
    for f in bm.faces:
        if f in visited_f:
            continue
        comp: list[bmesh.types.BMFace] = []
        q = collections.deque([f])
        visited_f.add(f)
        while q:
            cf = q.popleft()
            comp.append(cf)
            for e in cf.edges:
                for nf in e.link_faces:
                    if nf not in visited_f:
                        visited_f.add(nf)
                        q.append(nf)
        f_comps.append(comp)

    if len(f_comps) <= 1:
        res = bmesh.ops.bisect_plane(
            bm,
            geom=list(bm.verts) + list(bm.edges) + list(bm.faces),
            plane_co=plane_co,
            plane_no=p_no,
            clear_inner=True,
            clear_outer=False,
        )
        if not bm.faces:
            return
        cut_edges = [el for el in res["geom_cut"] if isinstance(el, bmesh.types.BMEdge) and el.is_valid]
        if cut_edges:
            bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=False, edges=cut_edges)
        if any(e.is_boundary for e in bm.edges):
            _cap_open_boundary_loops(bm)
        if bm.faces:
            bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
            if bm.calc_volume(signed=True) < 0.0:
                for ff in bm.faces:
                    ff.normal_flip()
        return

    tmp_m = bpy.data.meshes.new("_Tmp_SubBisect")
    kept_subs: list[bmesh.types.BMesh] = []
    for comp_faces in f_comps:
        sub = bmesh.new()
        vmap: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
        for f in comp_faces:
            vs = []
            for v in f.verts:
                if v not in vmap:
                    vmap[v] = sub.verts.new(v.co)
                vs.append(vmap[v])
            try:
                sub.faces.new(vs)
            except ValueError:
                pass
        res = bmesh.ops.bisect_plane(
            sub,
            geom=list(sub.verts) + list(sub.edges) + list(sub.faces),
            plane_co=plane_co,
            plane_no=p_no,
            clear_inner=True,
            clear_outer=False,
        )
        if sub.faces:
            cut_edges = [el for el in res["geom_cut"] if isinstance(el, bmesh.types.BMEdge) and el.is_valid]
            if cut_edges:
                bmesh.ops.triangle_fill(sub, use_beauty=True, use_dissolve=False, edges=cut_edges)
            if any(e.is_boundary for e in sub.edges):
                _cap_open_boundary_loops(sub)
            if sub.faces:
                bmesh.ops.recalc_face_normals(sub, faces=sub.faces)
                if sub.calc_volume(signed=True) < 0.0:
                    for ff in sub.faces:
                        ff.normal_flip()
                kept_subs.append(sub)
            else:
                sub.free()
        else:
            sub.free()

    bm.clear()
    for sub in kept_subs:
        sub.to_mesh(tmp_m)
        bm.from_mesh(tmp_m)
        sub.free()
    bpy.data.meshes.remove(tmp_m, do_unlink=True)


def _extrude_sheet_along_vector(
    bm: bmesh.types.BMesh,
    inward_vec: Vector,
    depth: float,
    outward_lift: float = 0.0,
) -> None:
    """Turn a single-sided relief sheet into a watertight solid plug extruded along inward_vec."""
    bm.faces.ensure_lookup_table()
    if not bm.faces:
        return

    avg_n = sum((f.normal for f in bm.faces), Vector((0.0, 0.0, 0.0)))
    if avg_n.length > 1e-6 and avg_n.dot(inward_vec) > 0.0:
        for f in bm.faces:
            f.normal_flip()

    if abs(outward_lift) > 1e-7:
        out_dir = -inward_vec.normalized()
        for v in bm.verts:
            v.co = v.co + out_dir * outward_lift

    orig_faces = list(bm.faces)
    res = bmesh.ops.extrude_face_region(bm, geom=orig_faces)
    ext_verts = [ele for ele in res["geom"] if isinstance(ele, bmesh.types.BMVert)]
    shift = inward_vec.normalized() * depth
    for v in ext_verts:
        v.co = v.co + shift

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def _extrude_sheet_along_normals(
    bm: bmesh.types.BMesh,
    inward_depth: float,
    outward_lift: float = 0.0,
    ref_outward_hint: Vector | None = None,
) -> None:
    """Solidify an open curved sheet along its smooth vertex normals (preserving crisp outer relief)."""
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    if not bm.faces:
        return

    if ref_outward_hint is not None:
        avg_n = sum((f.normal for f in bm.faces), Vector((0.0, 0.0, 0.0)))
        if avg_n.length > 1e-6 and avg_n.dot(ref_outward_hint) < 0.0:
            for f in bm.faces:
                f.normal_flip()

    bm.normal_update()
    v_normals = {v: (v.normal.copy() if v.normal.length > 1e-6 else Vector((0.0, -1.0, 0.0))) for v in bm.verts}

    if abs(outward_lift) > 1e-7:
        for v, nrm in v_normals.items():
            v.co = v.co + nrm * outward_lift

    orig_verts = list(bm.verts)
    orig_nrms = [v_normals[v] for v in orig_verts]

    res = bmesh.ops.extrude_face_region(bm, geom=list(bm.faces))
    ext_verts = [ele for ele in res["geom"] if isinstance(ele, bmesh.types.BMVert)]

    if len(ext_verts) == len(orig_verts):
        for ev, nrm in zip(ext_verts, orig_nrms):
            ev.co = ev.co - nrm * inward_depth
    else:
        for ev in ext_verts:
            nrm = ev.normal if ev.normal.length > 1e-6 else Vector((0.0, 1.0, 0.0))
            ev.co = ev.co - nrm * inward_depth

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)


def _add_tapered_anchor_bridge(
    bm: bmesh.types.BMesh,
    p_start: Vector,
    p_end: Vector,
    rad_start: float,
    rad_end: float,
    n_sides: int = 10,
) -> None:
    """Add a closed watertight tapered cylinder bridging a small accessory into its parent body/garment."""
    axis = p_end - p_start
    length = axis.length
    if length < 1e-5:
        return
    ax_z = axis.normalized()
    ref = Vector((0.0, 0.0, 1.0)) if abs(ax_z.z) < 0.9 else Vector((1.0, 0.0, 0.0))
    ax_x = ax_z.cross(ref).normalized()
    ax_y = ax_x.cross(ax_z).normalized()

    ring0 = []
    ring1 = []
    for i in range(n_sides):
        ang = (i / n_sides) * 2.0 * math.pi
        radial = ax_x * math.cos(ang) + ax_y * math.sin(ang)
        ring0.append(bm.verts.new(p_start + radial * rad_start))
        ring1.append(bm.verts.new(p_end + radial * rad_end))

    c0 = bm.verts.new(p_start)
    c1 = bm.verts.new(p_end)
    for i in range(n_sides):
        inext = (i + 1) % n_sides
        bm.faces.new((ring0[i], ring0[inext], ring1[inext], ring1[i]))
        bm.faces.new((c0, ring0[inext], ring0[i]))
        bm.faces.new((ring1[i], ring1[inext], c1))


def _count_connected_components_verts(bm: bmesh.types.BMesh) -> list[list[bmesh.types.BMVert]]:
    """Return vertex connected components sorted largest-first."""
    bm.verts.ensure_lookup_table()
    visited: set[bmesh.types.BMVert] = set()
    comps: list[list[bmesh.types.BMVert]] = []
    for v in bm.verts:
        if v in visited or not v.link_faces:
            continue
        comp: list[bmesh.types.BMVert] = []
        q = collections.deque([v])
        visited.add(v)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for e in cur.link_edges:
                nb = e.other_vert(cur)
                if nb not in visited:
                    visited.add(nb)
                    q.append(nb)
        comps.append(comp)
    comps.sort(key=len, reverse=True)
    return comps


def _keep_only_largest_face_component(bm: bmesh.types.BMesh, label: str = "") -> tuple[int, int]:
    """Keep ONLY the single largest face-edge-connected solid component."""
    bm.faces.ensure_lookup_table()
    visited_f: set[bmesh.types.BMFace] = set()
    f_comps: list[list[bmesh.types.BMFace]] = []

    for f in bm.faces:
        if f in visited_f:
            continue
        comp: list[bmesh.types.BMFace] = []
        q = collections.deque([f])
        visited_f.add(f)
        while q:
            cur = q.popleft()
            comp.append(cur)
            for e in cur.edges:
                for nf in e.link_faces:
                    if nf not in visited_f:
                        visited_f.add(nf)
                        q.append(nf)
        f_comps.append(comp)

    f_comps.sort(key=len, reverse=True)
    if not f_comps:
        return 0, 0

    removed_comps = len(f_comps) - 1
    removed_faces = sum(len(c) for c in f_comps[1:])
    if removed_comps > 0:
        big_drops = [len(c) for c in f_comps[1:] if len(c) > 60]
        if big_drops:
            print(f"  [{label}] Stripped {removed_comps} minor islands (faces>60: {big_drops})")
        drop_faces = [f for comp in f_comps[1:] for f in comp]
        bmesh.ops.delete(bm, geom=drop_faces, context="FACES")

    loose_edges = [e for e in bm.edges if not e.link_faces]
    if loose_edges:
        bmesh.ops.delete(bm, geom=loose_edges, context="EDGES")
    loose_verts = [v for v in bm.verts if not v.link_faces]
    if loose_verts:
        bmesh.ops.delete(bm, geom=loose_verts, context="VERTS")

    return removed_comps, removed_faces


def _split_non_manifold_pinch_verts(bm: bmesh.types.BMesh) -> int:
    """Detect and split bow-tie/pinch vertices where incident faces form >1 edge-connected fan."""
    bm.verts.ensure_lookup_table()
    splits = 0
    for v in list(bm.verts):
        if not v.is_valid or len(v.link_faces) < 2:
            continue
        inc_faces = set(v.link_faces)
        fans: list[list[bmesh.types.BMFace]] = []
        seen: set[bmesh.types.BMFace] = set()
        for f in inc_faces:
            if f in seen:
                continue
            fan = []
            q = collections.deque([f])
            seen.add(f)
            while q:
                cf = q.popleft()
                fan.append(cf)
                for e in cf.edges:
                    if v in e.verts:
                        for nf in e.link_faces:
                            if nf in inc_faces and nf not in seen:
                                seen.add(nf)
                                q.append(nf)
            fans.append(fan)

        if len(fans) > 1:
            fans.sort(key=len, reverse=True)
            for sec_fan in fans[1:]:
                fan_center = sum((f.calc_center_median() for f in sec_fan), Vector((0.0, 0.0, 0.0))) / len(sec_fan)
                nudge = (fan_center - v.co)
                nudge = nudge.normalized() * 0.004 if nudge.length > 1e-7 else Vector((0.0, 0.0, 0.004))
                v_new = bm.verts.new(_snap_vec_f32(v.co + nudge))
                for f in sec_fan:
                    f_verts = [v_new if fv == v else fv for fv in f.verts]
                    bm.faces.remove(f)
                    try:
                        bm.faces.new(f_verts)
                    except ValueError:
                        pass
                splits += 1

    if splits > 0:
        loose_v = [v for v in bm.verts if not v.link_faces]
        if loose_v:
            bmesh.ops.delete(bm, geom=loose_v, context="VERTS")
    return splits


def sanitize_and_scale_stl_bmesh(
    mesh_obj: bpy.types.Object,
    target_height_mm: float,
    label: str,
) -> dict[str, float | int]:
    """Scale remeshed solid to exact mm height at Z_min=0.0 and enforce 100% float32 STL manifoldness."""
    bm = bmesh.new()
    bm.from_mesh(mesh_obj.data)

    # 1. Keep ONLY main connected solid component (eliminating any floating voxel dust!)
    _keep_only_largest_face_component(bm, label=f"{label}:pre")

    # 2. Compute bounding box & scale uniformly to target_height_mm with flat base at Z=0.0
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]
    z_min0, z_max0 = min(zs), max(zs)
    x_mid = 0.5 * (min(xs) + max(xs))
    y_mid = 0.5 * (min(ys) + max(ys))
    raw_h = max(1e-6, z_max0 - z_min0)
    scale_mm = target_height_mm / raw_h

    for v in bm.verts:
        nx = (v.co.x - x_mid) * scale_mm
        ny = (v.co.y - y_mid) * scale_mm
        nz = (v.co.z - z_min0) * scale_mm
        if nz < 0.12:
            nz = 0.0
        v.co = Vector(_snap_vec_f32(Vector((nx, ny, nz))))

    z_top_cur = max(v.co.z for v in bm.verts)
    if abs(z_top_cur - target_height_mm) > 1e-4:
        corr = target_height_mm / z_top_cur
        for v in bm.verts:
            v.co = Vector(_snap_vec_f32(Vector((v.co.x * corr, v.co.y * corr, v.co.z * corr))))
            if v.co.z < 1e-5:
                v.co.z = 0.0

    # 3. Triangulate & merge microscopic sub-3-micron edges so float32 STL never creates zero-area tris!
    bmesh.ops.triangulate(bm, faces=bm.faces, quad_method="BEAUTY", ngon_method="BEAUTY")
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.003)

    for _pass in range(6):
        for v in bm.verts:
            v.co = Vector(_snap_vec_f32(v.co))

        bm.faces.ensure_lookup_table()
        tiny_edges: set[bmesh.types.BMEdge] = set()
        for e in bm.edges:
            if e.calc_length() < 0.0018:
                tiny_edges.add(e)
        for f in bm.faces:
            if f.calc_area() <= 1e-6:
                shortest_e = min(f.edges, key=lambda ed: ed.calc_length())
                tiny_edges.add(shortest_e)

        if tiny_edges:
            bmesh.ops.collapse(bm, edges=list(tiny_edges))
            bmesh.ops.triangulate(bm, faces=bm.faces)

        bm.edges.ensure_lookup_table()
        bad_faces: set[bmesh.types.BMFace] = set()
        for e in bm.edges:
            if len(e.link_faces) > 2:
                sorted_lf = sorted(e.link_faces, key=lambda fc: fc.calc_area())
                for extra_f in sorted_lf[:-2]:
                    bad_faces.add(extra_f)
        if bad_faces:
            bmesh.ops.delete(bm, geom=list(bad_faces), context="FACES")

        bm.edges.ensure_lookup_table()
        b_edges = [e for e in bm.edges if e.is_boundary]
        if b_edges:
            bmesh.ops.holes_fill(bm, edges=b_edges, sides=16)
            bmesh.ops.triangulate(bm, faces=bm.faces)

        n_splits = _split_non_manifold_pinch_verts(bm)
        n_rem_c, _ = _keep_only_largest_face_component(bm, label=f"{label}:pass{_pass}")

        for v in bm.verts:
            if v.co.z < 1e-5:
                v.co.z = 0.0
            v.co = Vector(_snap_vec_f32(v.co))

        bm.edges.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        nm_e = sum(1 for e in bm.edges if not e.is_manifold)
        bd_e = sum(1 for e in bm.edges if e.is_boundary)
        deg_f = sum(1 for f in bm.faces if f.calc_area() <= 1e-7)
        if nm_e == 0 and bd_e == 0 and deg_f == 0 and n_splits == 0 and n_rem_c == 0:
            break

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    vol = bm.calc_volume(signed=True)
    if vol < 0.0:
        for f in bm.faces:
            f.normal_flip()
        vol = bm.calc_volume(signed=True)

    v_comps = _count_connected_components_verts(bm)
    nm_edges = sum(1 for e in bm.edges if not e.is_manifold)
    bd_edges = sum(1 for e in bm.edges if e.is_boundary)
    deg_faces = sum(1 for f in bm.faces if f.calc_area() <= 1e-7)

    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]
    zs = [v.co.z for v in bm.verts]

    stats = {
        "verts": len(bm.verts),
        "tris": len(bm.faces),
        "non_manifold_edges": nm_edges,
        "boundary_edges": bd_edges,
        "connected_components": len(v_comps),
        "degenerate_faces": deg_faces,
        "volume_mm3": round(vol, 2),
        "x_span_mm": round(max(xs) - min(xs), 3),
        "y_span_mm": round(max(ys) - min(ys), 3),
        "z_min_mm": round(min(zs), 6),
        "z_max_mm": round(max(zs), 3),
    }

    bm.to_mesh(mesh_obj.data)
    bm.free()
    mesh_obj.data.update()
    mesh_obj.location = (0.0, 0.0, 0.0)
    mesh_obj.rotation_euler = (0.0, 0.0, 0.0)
    mesh_obj.scale = (1.0, 1.0, 1.0)
    return stats


def export_and_audit_stl(mesh_obj: bpy.types.Object, stl_path: str, expected_h_mm: float) -> dict:
    """Export Binary STL and immediately re-import & mathematically audit the on-disk .stl file!"""
    os.makedirs(os.path.dirname(stl_path), exist_ok=True)
    bpy.ops.object.select_all(action="DESELECT")
    mesh_obj.select_set(True)
    bpy.context.view_layer.objects.active = mesh_obj

    bpy.ops.wm.stl_export(
        filepath=stl_path,
        ascii_format=False,
        export_selected_objects=True,
        global_scale=1.0,
        use_scene_unit=False,
        forward_axis="Y",
        up_axis="Z",
        apply_modifiers=False,
    )

    bpy.ops.object.select_all(action="DESELECT")
    bpy.ops.wm.stl_import(filepath=stl_path, global_scale=1.0, use_scene_unit=False, forward_axis="Y", up_axis="Z")
    imp_obj = bpy.context.selected_objects[0]

    bm = bmesh.new()
    bm.from_mesh(imp_obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()

    nm_edges = sum(1 for e in bm.edges if not e.is_manifold)
    bd_edges = sum(1 for e in bm.edges if e.is_boundary)
    deg_faces = sum(1 for f in bm.faces if f.calc_area() <= 1e-8)
    v_comps = _count_connected_components_verts(bm)
    vol = bm.calc_volume(signed=True)
    zs = [v.co.z for v in bm.verts]
    xs = [v.co.x for v in bm.verts]
    ys = [v.co.y for v in bm.verts]

    audit = {
        "file": os.path.basename(stl_path),
        "bytes": os.path.getsize(stl_path),
        "verts": len(bm.verts),
        "tris": len(bm.faces),
        "non_manifold_edges": nm_edges,
        "boundary_edges": bd_edges,
        "connected_components": len(v_comps),
        "degenerate_zero_area_faces": deg_faces,
        "signed_volume_mm3": round(vol, 2),
        "dims_mm": (
            round(max(xs) - min(xs), 2),
            round(max(ys) - min(ys), 2),
            round(max(zs) - min(zs), 2),
        ),
        "z_min": round(min(zs), 6),
        "z_max": round(max(zs), 3),
    }
    bm.free()

    imp_mesh = imp_obj.data
    bpy.data.objects.remove(imp_obj, do_unlink=True)
    bpy.data.meshes.remove(imp_mesh, do_unlink=True)

    print(f"[STL Round-Trip Audit] {audit}")
    assert audit["non_manifold_edges"] == 0, f"Non-manifold edges in {stl_path}: {audit}"
    assert audit["boundary_edges"] == 0, f"Boundary edges in {stl_path}: {audit}"
    assert audit["connected_components"] == 1, f"Multiple components in {stl_path}: {audit}"
    assert audit["degenerate_zero_area_faces"] == 0, f"Zero-area faces in {stl_path}: {audit}"
    assert audit["signed_volume_mm3"] > 0.0, f"Non-positive signed volume in {stl_path}: {audit}"
    assert abs(audit["z_min"]) < 1e-4, f"Base not sitting on Z=0 in {stl_path}: {audit}"
    assert abs(audit["z_max"] - expected_h_mm) < 0.15, f"Height mismatch in {stl_path}: {audit}"
    return audit


# =============================================================================
# 2. POSED CHARACTER EVALUATION, RELIEF SCULPTING & GARAGE-KIT INTERNAL CORES
# =============================================================================

def _prepare_modifiers_at_frame10(
    char_col: bpy.types.Collection,
    min_solidify_std: float,
    min_solidify_fine: float,
    bust_only: bool = False,
) -> tuple[dict[tuple[str, str], tuple[float, float, bool, float]], dict[tuple[str, str], int]]:
    """Set Frame 10, strip AnimeOutline cel hulls, boost thin Solidify walls & evaluate render-grade facial Subsurf."""
    scene = bpy.context.scene
    scene.frame_set(10)

    saved_solidify: dict[tuple[str, str], tuple[float, float, bool, float]] = {}
    saved_subsurf: dict[tuple[str, str], int] = {}
    hi_res_facial = {"Head_Mesh", "Eye_R", "Eye_L", "Eyelash_R", "Eyelash_L", "Eyebrow_R", "Eyebrow_L", "Mouth_NoseTick"}

    for obj in char_col.objects:
        if obj.type != "MESH":
            continue
        if obj.data.shape_keys:
            for sk in obj.data.shape_keys.key_blocks:
                if sk.name != "Basis" and abs(sk.value) > 1e-5:
                    sk.value = 0.0

        for mod in list(obj.modifiers):
            if mod.name == "AnimeOutline" or (mod.type == "SOLIDIFY" and mod.use_flip_normals):
                obj.modifiers.remove(mod)
            elif mod.type == "SUBSURF" and obj.name in hi_res_facial:
                saved_subsurf[(obj.name, mod.name)] = mod.levels
                if mod.levels < max(2, mod.render_levels):
                    mod.levels = max(2, mod.render_levels)
            elif mod.type == "SOLIDIFY":
                saved_solidify[(obj.name, mod.name)] = (mod.thickness, mod.offset, mod.use_rim, mod.thickness_clamp)
                # CRITICAL: disable thickness_clamp so dense Subsurf/pleat edges never crush print wall thickness!
                mod.thickness_clamp = 0.0
                t0 = abs(mod.thickness)
                d_out0 = (mod.offset + 1.0) * 0.5 * t0

                def _set_inward_solidify(m: bpy.types.Modifier, t_new: float, d_out_target: float) -> None:
                    m.thickness = t_new
                    m.offset = max(-1.0, min(1.0, (2.0 * d_out_target / max(1e-6, t_new)) - 1.0))

                if not bust_only and obj.name == "Outfit_Skirt_Main":
                    # Preserve 100% exact outer skirt surface & double hem cords with crisp ~0.9mm (1:7) cloth hem!
                    _set_inward_solidify(mod, 0.0064, d_out0)
                elif not bust_only and obj.name == "Outfit_Petticoat":
                    # Recess outer surface 0.9mm inward (zero poke-through!) & extend 16mm inward into Skirt_PrintCore!
                    _set_inward_solidify(mod, 0.0160, d_out0 - 0.0009)
                elif not bust_only and obj.name.startswith("Outfit_PetticoatRuffle_"):
                    _set_inward_solidify(mod, max(t0, 0.0056), d_out0)
                elif not bust_only and obj.name == "Outfit_Apron_Bib":
                    # Solid 6.4mm inward wall keeping outer perimeter flush inside Outfit_Apron_Ruffle!
                    _set_inward_solidify(mod, 0.0064, d_out0)
                elif obj.name in ("Outfit_Sleeve_R", "Outfit_Sleeve_L"):
                    # Preserve 100% of Victorian balloon puff flutes while welding solidly into Body_Arm_R/L!
                    _set_inward_solidify(mod, 0.0165, d_out0)
                else:
                    is_fine = any(k in obj.name for k in ("StandCollar_Ruffle", "Headband_Ruffle", "CyanBow", "CollarBow"))
                    target_t = min_solidify_fine if is_fine else min_solidify_std
                    if mod.thickness < target_t:
                        mod.thickness = target_t
                mod.use_even_offset = True
                mod.use_rim = True

    bpy.context.view_layer.update()
    return saved_solidify, saved_subsurf


def _restore_solidify(
    char_col: bpy.types.Collection,
    saved_state: tuple[dict[tuple[str, str], tuple[float, float, bool, float]], dict[tuple[str, str], int]],
) -> None:
    saved_sol, saved_sub = saved_state
    for obj in char_col.objects:
        if obj.type != "MESH":
            continue
        for mod in obj.modifiers:
            key = (obj.name, mod.name)
            if key in saved_sol:
                mod.thickness, mod.offset, mod.use_rim, mod.thickness_clamp = saved_sol[key]
            if key in saved_sub:
                mod.levels = saved_sub[key]


def _eval_world_bmesh(obj: bpy.types.Object, depsgraph: bpy.types.Depsgraph) -> bmesh.types.BMesh:
    """Evaluate a posed character object into a standalone world-space BMesh."""
    eo = obj.evaluated_get(depsgraph)
    em = eo.to_mesh()
    bm = bmesh.new()
    bm.from_mesh(em)
    bm.transform(eo.matrix_world)
    eo.to_mesh_clear()
    bm.verts.ensure_lookup_table()
    bm.edges.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    bm.normal_update()
    return bm


def _detect_iris_uv_bounds_from_blend() -> tuple[float, float, float, float]:
    """Detect exact iris UV ellipse bounds (u_lo, u_hi, v_lo, v_hi) from `eye_iris` texture."""
    img = bpy.data.images.get("eye_iris") or bpy.data.images.get("eye_iris.png")
    if img is not None and img.size[0] >= 64 and img.size[1] >= 64:
        try:
            w, h = img.size[0], img.size[1]
            px = img.pixels[:]
            row_base = (h // 2) * w * 4
            u_hits = [x for x in range(w) if px[row_base + x * 4] < 0.72]
            col_x = w // 2
            v_hits = [y for y in range(h) if px[(y * w + col_x) * 4] < 0.72]
            if len(u_hits) > 16 and len(v_hits) > 16:
                return (
                    float(u_hits[0]) / (w - 1),
                    float(u_hits[-1]) / (w - 1),
                    float(v_hits[0]) / (h - 1),
                    float(v_hits[-1]) / (h - 1),
                )
        except Exception:
            pass
    return 0.190, 0.810, 0.140, 0.860


def _build_subset_bvh(
    faces: list[bmesh.types.BMFace],
) -> tuple[BVHTree | None, list[bmesh.types.BMFace]]:
    """Build a standalone BVHTree from a subset of BMesh faces while keeping 1:1 face-index lookup."""
    if not faces:
        return None, []
    sub = bmesh.new()
    vmap: dict[bmesh.types.BMVert, bmesh.types.BMVert] = {}
    kept_src: list[bmesh.types.BMFace] = []
    for f in faces:
        vs = []
        for v in f.verts:
            if v not in vmap:
                vmap[v] = sub.verts.new(v.co)
            vs.append(vmap[v])
        try:
            sub.faces.new(vs)
            kept_src.append(f)
        except ValueError:
            pass
    sub.verts.ensure_lookup_table()
    sub.faces.ensure_lookup_table()
    tree = BVHTree.FromBMesh(sub) if sub.faces else None
    sub.free()
    return tree, kept_src


def _sculpt_head_mouth_and_eye_relief(
    bm_head: bmesh.types.BMesh,
    bm_mouth: bmesh.types.BMesh | None,
    bm_eyes: dict[str, bmesh.types.BMesh],
    bm_corneas: dict[str, bmesh.types.BMesh],
) -> list[bmesh.types.BMesh]:
    """Fuse Head_Mesh, zero-fang 3D smile + tongue, and recessed-socket Eye_R/L with crisp iris/catchlight relief."""
    extra_bms: list[bmesh.types.BMesh] = []
    bm_head.verts.ensure_lookup_table()
    bm_head.faces.ensure_lookup_table()
    bm_head.normal_update()
    head_orig_bvh = BVHTree.FromBMesh(bm_head)

    # 1. Zero-Fang 3D Mouth_Smile + Recessed Oral Cavity + Plump Tongue Fusion
    if bm_mouth is not None and len(bm_mouth.verts) >= 12:
        bm_mouth.normal_update()
        c_m = sum((v.co for v in bm_mouth.verts), Vector((0.0, 0.0, 0.0))) / len(bm_mouth.verts)
        n_fwd = sum((f.normal for f in bm_mouth.faces if f.normal.y < -0.15), Vector((0.0, 0.0, 0.0)))
        n_fwd = n_fwd.normalized() if n_fwd.length > 1e-6 else Vector((0.0, -1.0, 0.0))

        ax_u = Vector((1.0, 0.0, 0.0))
        ax_u = (ax_u - n_fwd * ax_u.dot(n_fwd)).normalized()
        ax_v = n_fwd.cross(ax_u).normalized()
        if ax_v.z < 0.0:
            ax_v = -ax_v

        is_open_sheet = any(e.is_boundary for e in bm_mouth.edges)
        uv_lay_m = bm_mouth.loops.layers.uv.active

        if is_open_sheet:
            uv_all = [((v.co - c_m).dot(ax_u), (v.co - c_m).dot(ax_v)) for v in bm_mouth.verts]
            u_max = max(max(abs(u) for u, _ in uv_all), 0.006)
            v_min = min(v for _, v in uv_all)
            v_max = max(v for _, v in uv_all)
            v_span = max(0.005, v_max - v_min)
            b_verts = [v for v in bm_mouth.verts if v.is_boundary]
            b_uv = [((v.co - c_m).dot(ax_u), (v.co - c_m).dot(ax_v)) for v in b_verts]
            depths = [(v.co - c_m).dot(n_fwd) for v in bm_mouth.verts]
            if max(depths) - min(depths) < 0.0024:
                for v in bm_mouth.verts:
                    rel = v.co - c_m
                    pu, pv = rel.dot(ax_u), rel.dot(ax_v)
                    vt01 = max(0.0, min(1.0, (pv - v_min) / v_span))
                    ut_n = max(-1.0, min(1.0, pu / u_max))
                    d_rim = min((math.hypot(pu - bu, pv - bv) for bu, bv in b_uv), default=0.0)
                    in_mask = min(1.0, d_rim / 0.0020)
                    in_mask = in_mask * in_mask * (3.0 - 2.0 * in_mask)
                    tongue_top = 0.58 * (1.0 - 0.42 * ut_n * ut_n)
                    if vt01 < tongue_top:
                        t_rel = vt01 / max(0.08, tongue_top)
                        dome_t = math.sin(min(1.0, t_rel) * math.pi * 0.88) * (1.0 - 0.35 * ut_n * ut_n)
                        recess = -0.00225 + 0.00135 * dome_t
                    else:
                        recess = -0.00255
                    v.co = v.co + n_fwd * (recess * in_mask)
            _extrude_sheet_along_vector(bm_mouth, inward_vec=-n_fwd, depth=0.0085, outward_lift=0.0)
        else:
            # Closed Phase-2 Mouth_Smile: map UV coordinates (u in [0,1], v in [0,1]) to flush side/bottom
            # perimeter smoothly into Head_Mesh (eliminating any protruding mouth-corner "vampire fangs"!)
            m_vert_uv: dict[bmesh.types.BMVert, tuple[float, float]] = {}
            if uv_lay_m is not None:
                for f in bm_mouth.faces:
                    if f.normal.dot(n_fwd) > 0.12:
                        for lp in f.loops:
                            m_vert_uv[lp.vert] = (lp[uv_lay_m].uv.x, lp[uv_lay_m].uv.y)

            for v, (uu, vv) in m_vert_uv.items():
                ut_m = 2.0 * uu - 1.0
                # Flush lower lip & side mouth corners (`|ut| -> 1` below upper smile line, or `vv -> 0`) into Head_Mesh!
                u_edge = max(0.0, (abs(ut_m) - 0.85) / 0.15)
                v_edge = max(0.0, (0.09 - vv) / 0.09)
                upper_keep = 1.0 - max(0.0, (vv - 0.84) / 0.12)
                w_flush = min(1.0, max(u_edge * max(0.0, upper_keep), v_edge))
                if w_flush > 0.01:
                    w_flush = w_flush * w_flush * (3.0 - 2.0 * w_flush)
                    loc_h, _nh, _ih, _dh = head_orig_bvh.ray_cast(v.co + n_fwd * 0.014, -n_fwd, 0.030)
                    if loc_h is not None:
                        protrude = (v.co - loc_h).dot(n_fwd)
                        if protrude > -0.00005:
                            v.co = v.co - n_fwd * ((protrude + 0.00005) * w_flush)

            # Anchor ONLY back-sheet vertices deep into Head_Mesh (zero forward push on front/perimeter!)
            for v in bm_mouth.verts:
                if v.link_faces and all(f.normal.dot(n_fwd) < -0.12 for f in v.link_faces):
                    v.co = v.co - n_fwd * 0.0064

        bm_mouth.normal_update()
        front_m_faces = [f for f in bm_mouth.faces if f.normal.dot(n_fwd) > 0.12]
        m_front_bvh, m_src_faces = _build_subset_bvh(front_m_faces)
        if m_front_bvh is not None:
            face_uv_margin: list[float] = []
            for f in m_src_faces:
                if uv_lay_m is not None:
                    u_avg = sum(lp[uv_lay_m].uv.x for lp in f.loops) / len(f.loops)
                    v_avg = sum(lp[uv_lay_m].uv.y for lp in f.loops) / len(f.loops)
                    face_uv_margin.append(min(u_avg, 1.0 - u_avg, v_avg, 1.0 - v_avg))
                else:
                    face_uv_margin.append(0.25)

            # Recess Head_Mesh strictly behind the interior oral cavity & tongue (zero lip-rim sawtooth!)
            for vh in bm_head.verts:
                rel_h = vh.co - c_m
                if rel_h.length > 0.036 or abs(rel_h.dot(n_fwd)) > 0.016:
                    continue
                loc_m, _nm, f_idx, _dm = m_front_bvh.ray_cast(vh.co + n_fwd * 0.015, -n_fwd, 0.032)
                if loc_m is not None and f_idx is not None and 0 <= f_idx < len(face_uv_margin):
                    m_in = face_uv_margin[f_idx]
                    if m_in > 0.055:
                        s_m = min(1.0, (m_in - 0.055) / 0.105)
                        carve = s_m * s_m * (3.0 - 2.0 * s_m)
                        target_co = loc_m - n_fwd * (0.0024 * carve)
                        ahead = (vh.co - target_co).dot(n_fwd)
                        if ahead > 0.0:
                            vh.co = vh.co - n_fwd * ahead

        extra_bms.append(bm_mouth)

    # 2. Preserve/Enhance Recessed Orbital Socket Eye_R/L (Concave Iris Bowl + Limbal Ring + Pupil + 10-o'clock Catchlight!)
    u_i_lo, u_i_hi, v_i_lo, v_i_hi = _detect_iris_uv_bounds_from_blend()
    u_i_mid = 0.5 * (u_i_lo + u_i_hi)
    v_i_mid = 0.5 * (v_i_lo + v_i_hi)
    ru_i = max(0.15, 0.5 * (u_i_hi - u_i_lo))
    rv_i = max(0.15, 0.5 * (v_i_hi - v_i_lo))

    for sfx, bm_eye in bm_eyes.items():
        if not bm_eye.verts:
            continue
        bm_eye.normal_update()
        c_eye = sum((v.co for v in bm_eye.verts), Vector((0.0, 0.0, 0.0))) / len(bm_eye.verts)
        n_eye_fwd = sum((f.normal for f in bm_eye.faces if f.normal.y < -0.12), Vector((0.0, 0.0, 0.0)))
        n_eye_fwd = n_eye_fwd.normalized() if n_eye_fwd.length > 1e-6 else Vector((0.0, -1.0, 0.0))

        ax_eu = Vector((1.0, 0.0, 0.0))
        ax_eu = (ax_eu - n_eye_fwd * ax_eu.dot(n_eye_fwd)).normalized()
        ax_ev = n_eye_fwd.cross(ax_eu).normalized()
        if ax_ev.z < 0.0:
            ax_ev = -ax_ev

        is_eye_open = any(e.is_boundary for e in bm_eye.edges)
        front_e_faces = list(bm_eye.faces) if is_eye_open else [f for f in bm_eye.faces if f.normal.dot(n_eye_fwd) > 0.16]
        front_e_set = set(front_e_faces)

        # Exact 2D eye-aperture rim edges (so eyelids stay 100% proud & sclera perimeter never bulges!)
        rim_verts_e: list[bmesh.types.BMVert] = []
        for e in bm_eye.edges:
            n_in_front = sum(1 for lf in e.link_faces if lf in front_e_set)
            if n_in_front == 1:
                rim_verts_e.extend(e.verts)
        rim_uv_2d = [((rv.co - c_eye).dot(ax_eu), (rv.co - c_eye).dot(ax_ev)) for rv in set(rim_verts_e)]

        def _dist_to_eye_rim(pu_e: float, pv_e: float) -> float:
            if not rim_uv_2d:
                return 0.005
            return min(math.hypot(pu_e - ru0, pv_e - rv0) for ru0, rv0 in rim_uv_2d)

        uv_lay = bm_eye.loops.layers.uv.active
        if uv_lay is not None and front_e_faces:
            vert_uv: dict[bmesh.types.BMVert, Vector] = {}
            for f in front_e_faces:
                for lp in f.loops:
                    vert_uv[lp.vert] = Vector((lp[uv_lay].uv.x, lp[uv_lay].uv.y))

            # Measure whether Eye_R/L already has @face-sculpt's recessed concave iris bowl vs clamped dome
            pupil_d = [
                (v.co - c_eye).dot(n_eye_fwd)
                for v, uv in vert_uv.items()
                if math.hypot((uv.x - u_i_mid) / ru_i, (uv.y - v_i_mid) / rv_i) < 0.25
            ]
            limbal_d = [
                (v.co - c_eye).dot(n_eye_fwd)
                for v, uv in vert_uv.items()
                if 0.90 <= math.hypot((uv.x - u_i_mid) / ru_i, (uv.y - v_i_mid) / rv_i) <= 1.04
            ]
            bowl_concavity = (
                (sum(limbal_d) / len(limbal_d)) - (sum(pupil_d) / len(pupil_d))
                if (pupil_d and limbal_d)
                else 0.0
            )
            already_recessed_bowl = (not is_eye_open) and (bowl_concavity >= 0.00075)

            for v, uv in vert_uv.items():
                rel_v = v.co - c_eye
                d_rim = _dist_to_eye_rim(rel_v.dot(ax_eu), rel_v.dot(ax_ev))
                rim_fade = min(1.0, d_rim / 0.0022)
                rim_fade = rim_fade * rim_fade * (3.0 - 2.0 * rim_fade)

                r_iris = math.hypot((uv.x - u_i_mid) / ru_i, (uv.y - v_i_mid) / rv_i)
                # 10-o'clock primary catchlight (u=0.3151, v=0.6613) & 4-o'clock sparkle (u=0.6763, v=0.3342)
                d_hl1 = math.hypot((uv.x - 0.3151) / 0.088, (uv.y - 0.6613) / 0.088)
                d_hl2 = math.hypot((uv.x - 0.6763) / 0.028, (uv.y - 0.3342) / 0.028)

                if already_recessed_bowl:
                    # Preserve @face-sculpt's recessed socket & concave iris bowl; add concentric
                    # optical crispness pre-compensation against voxel smoothing (zero bulging dome!)
                    limbal = 0.00030 * math.exp(-(((r_iris - 0.96) / 0.056) ** 2))
                    pupil_dip = -0.00036 * math.exp(-((r_iris / 0.21) ** 2))
                    catch_10 = 0.00032 / (1.0 + (d_hl1 ** 5.4))
                    catch_4 = 0.00020 / (1.0 + (d_hl2 ** 4.8))
                    v.co = v.co + n_eye_fwd * ((limbal + pupil_dip + catch_10 + catch_4) * rim_fade)
                else:
                    # Fallback if upstream Eye_R/L was clamped flat/convex: recess eyeball into orbital socket
                    # behind Head_Mesh eyelids and sculpt true -1.45mm concave iris bowl + limbal + pupil + catchlight!
                    socket_setback = -0.00095 * rim_fade
                    concave_bowl = -0.00145 * math.exp(-((r_iris / 0.84) ** 2) * 1.35)
                    limbal = 0.00068 * math.exp(-(((r_iris - 0.96) / 0.058) ** 2))
                    pupil_dip = -0.00072 * math.exp(-((r_iris / 0.21) ** 2))
                    catch_10 = 0.00074 / (1.0 + (d_hl1 ** 5.4))
                    catch_4 = 0.00044 / (1.0 + (d_hl2 ** 4.8))
                    v.co = v.co + n_eye_fwd * ((socket_setback + concave_bowl + limbal + pupil_dip + catch_10 + catch_4) * rim_fade)

                    # Also tuck outer sclera perimeter flush with Head_Mesh eyelid rim so zero goggle-step protrudes!
                    if d_rim < 0.0020:
                        w_lid = 1.0 - (d_rim / 0.0020)
                        loc_h, _nh, _ih, _dh = head_orig_bvh.ray_cast(v.co + n_eye_fwd * 0.012, -n_eye_fwd, 0.026)
                        if loc_h is not None:
                            prot_e = (v.co - loc_h).dot(n_eye_fwd)
                            if prot_e > -0.00015:
                                v.co = v.co - n_eye_fwd * ((prot_e + 0.00015) * w_lid)

        if is_eye_open:
            _extrude_sheet_along_vector(bm_eye, inward_vec=-n_eye_fwd, depth=0.0085, outward_lift=0.0)
        else:
            for v in bm_eye.verts:
                if v.link_faces and all(f.normal.dot(n_eye_fwd) < -0.12 for f in v.link_faces):
                    v.co = v.co - n_eye_fwd * 0.0062

        # Recess Head_Mesh socket floor strictly INSIDE the eye aperture (>1.3mm inside rim) so upper/lower
        # eyelids stay 100% proud while Head_Mesh never pokes through the concave iris bowl or pupil!
        bm_eye.normal_update()
        front_e_after = [f for f in bm_eye.faces if f.normal.dot(n_eye_fwd) > 0.15]
        e_front_bvh, _ = _build_subset_bvh(front_e_after)
        if e_front_bvh is not None:
            for vh in bm_head.verts:
                rel_e = vh.co - c_eye
                if rel_e.length > 0.032 or abs(rel_e.dot(n_eye_fwd)) > 0.016:
                    continue
                d_rim_h = _dist_to_eye_rim(rel_e.dot(ax_eu), rel_e.dot(ax_ev))
                if d_rim_h > 0.0012:
                    loc_e, _ne, _ie, _de = e_front_bvh.ray_cast(vh.co + n_eye_fwd * 0.015, -n_eye_fwd, 0.032)
                    if loc_e is not None:
                        s_e = min(1.0, (d_rim_h - 0.0012) / 0.0018)
                        carve_e = s_e * s_e * (3.0 - 2.0 * s_e)
                        target_e = loc_e - n_eye_fwd * (0.0022 * carve_e)
                        ahead_e = (vh.co - target_e).dot(n_eye_fwd)
                        if ahead_e > 0.0:
                            vh.co = vh.co - n_eye_fwd * ahead_e

        extra_bms.append(bm_eye)

        bm_cor = bm_corneas.get(sfx)
        if bm_cor is not None:
            bm_cor.free()

    return extra_bms


def _emboss_apron_whale_fallback(bm_apron: bmesh.types.BMesh) -> None:
    """If Outfit_Apron_WhaleRelief is absent (e.g. Phase-1 blend), emboss the whale + 3 drops from apron_whale.png!"""
    img = bpy.data.images.get("apron_whale") or bpy.data.images.get("apron_whale.png")
    uv_lay = bm_apron.loops.layers.uv.active
    if img is None or uv_lay is None or img.size[0] < 64:
        return

    w_img, h_img = img.size[0], img.size[1]
    px = img.pixels[:]  # RGBA flat array

    # Subdivide lower-left whale emblem patch of Outfit_Apron_Bib once/twice locally so relief is razor-crisp!
    whale_faces = []
    for f in bm_apron.faces:
        if f.normal.y > -0.15:
            continue
        u_avg = sum(lp[uv_lay].uv.x for lp in f.loops) / len(f.loops)
        v_avg = sum(lp[uv_lay].uv.y for lp in f.loops) / len(f.loops)
        if 0.24 <= u_avg <= 0.56 and 0.05 <= v_avg <= 0.34:
            whale_faces.append(f)

    if whale_faces:
        edges_sub = list({e for f in whale_faces for e in f.edges})
        bmesh.ops.subdivide_edges(bm_apron, edges=edges_sub, cuts=3, use_grid_fill=True)
        bm_apron.verts.ensure_lookup_table()
        bm_apron.faces.ensure_lookup_table()
        bm_apron.normal_update()
        uv_lay = bm_apron.loops.layers.uv.active

    vert_uv: dict[bmesh.types.BMVert, tuple[float, float]] = {}
    for f in bm_apron.faces:
        if f.normal.y < -0.15:
            for lp in f.loops:
                vert_uv[lp.vert] = (lp[uv_lay].uv.x, lp[uv_lay].uv.y)

    for v, (uu, vv) in vert_uv.items():
        if not (0.26 <= uu <= 0.54 and 0.07 <= vv <= 0.32):
            continue
        ix = min(w_img - 1, max(0, int(uu * (w_img - 1))))
        iy = min(h_img - 1, max(0, int(vv * (h_img - 1))))
        base = (iy * w_img + ix) * 4
        r_c, g_c, b_c = px[base], px[base + 1], px[base + 2]
        lum = 0.299 * r_c + 0.587 * g_c + 0.114 * b_c
        # Dark navy whale body & blue water-spout droplets have lum < 0.62 against #EEF2FA white cotton!
        if lum < 0.68 and v.normal.length > 1e-6:
            strength = min(1.0, (0.68 - lum) / 0.36)
            v.co = v.co + v.normal * (0.0028 * strength)


def _build_skirt_and_pelvis_print_core(
    char_col: bpy.types.Collection,
    depsgraph: bpy.types.Depsgraph,
) -> bmesh.types.BMesh:
    """Build PRO GARAGE-KIT solid under-skirt & pelvis core adapting dynamically to Frame-10 skirt lift!"""
    bm = bmesh.new()
    petti = char_col.objects.get("Outfit_Petticoat") or char_col.objects.get("Outfit_Skirt_Main")
    bodice = char_col.objects.get("Outfit_Bodice")
    if petti is None:
        return bm

    bm_p = _eval_world_bmesh(petti, depsgraph)
    p_verts = [v.co.copy() for v in bm_p.verts]
    bm_p.free()

    p_verts_z = sorted(p_verts, key=lambda p: p.z, reverse=True)
    top_n = max(24, len(p_verts_z) // 12)
    waist_ctr = sum(p_verts_z[:top_n], Vector((0.0, 0.0, 0.0))) / top_n
    z_waist = waist_ctr.z

    n_az = 72
    hem_z_by_az = [z_waist - 0.55] * n_az
    rad_profile_by_az: list[list[tuple[float, float]]] = [[] for _ in range(n_az)]

    for p in p_verts:
        dx = p.x - waist_ctr.x
        dy = p.y - waist_ctr.y
        ang = math.atan2(dy, dx) % (2.0 * math.pi)
        b_idx = int((ang / (2.0 * math.pi)) * n_az) % n_az
        rad_profile_by_az[b_idx].append((p.z, math.hypot(dx, dy)))

    for b_idx in range(n_az):
        pts = rad_profile_by_az[b_idx]
        if pts:
            hem_z_by_az[b_idx] = min(z for z, _ in pts)

    for _ in range(4):
        hem_z_by_az = [
            0.25 * hem_z_by_az[(i - 1) % n_az] + 0.50 * hem_z_by_az[i] + 0.25 * hem_z_by_az[(i + 1) % n_az]
            for i in range(n_az)
        ]

    def interp_petti_rad(b_idx: int, z_q: float) -> float:
        pts = rad_profile_by_az[b_idx]
        if not pts:
            return 0.085
        near = [r for z, r in pts if abs(z - z_q) < 0.045]
        if near:
            return min(near)
        _, closest_r = min(pts, key=lambda zr: abs(zr[0] - z_q))
        return closest_r

    bodice_top_ctr = waist_ctr + Vector((0.0, 0.0, 0.085))
    if bodice is not None:
        bm_bd = _eval_world_bmesh(bodice, depsgraph)
        bd_mid = [v.co.copy() for v in bm_bd.verts if z_waist + 0.04 <= v.co.z <= z_waist + 0.11]
        if bd_mid:
            bodice_top_ctr = sum(bd_mid, Vector((0.0, 0.0, 0.0))) / len(bd_mid)
        bm_bd.free()

    bm_s = None
    s_verts: list[Vector] = []
    skirt = char_col.objects.get("Outfit_Skirt_Main")
    if skirt is not None:
        bm_s = _eval_world_bmesh(skirt, depsgraph)
        s_verts = [v.co.copy() for v in bm_s.verts]
        bm_s.free()

    skirt_hem_z_by_az = [z_waist - 0.50] * n_az
    skirt_in_by_az: list[list[tuple[float, float]]] = [[] for _ in range(n_az)]
    for p in s_verts:
        dx = p.x - waist_ctr.x
        dy = p.y - waist_ctr.y
        ang = math.atan2(dy, dx) % (2.0 * math.pi)
        b_idx = int((ang / (2.0 * math.pi)) * n_az) % n_az
        skirt_in_by_az[b_idx].append((p.z, math.hypot(dx, dy)))
    for b_idx in range(n_az):
        if skirt_in_by_az[b_idx]:
            skirt_hem_z_by_az[b_idx] = min(z for z, _ in skirt_in_by_az[b_idx])

    def interp_skirt_in_rad(b_idx: int, z_q: float) -> float:
        pts = skirt_in_by_az[b_idx]
        if not pts:
            return 0.0
        near = [r for z, r in pts if abs(z - z_q) < 0.040]
        return min(near) if near else 0.0

    n_rings = 24
    v_rings: list[list[bmesh.types.BMVert]] = []
    hem_recess_char = 0.105  # Exact 15.0mm recessed above petticoat hem at 1:7 240mm figure scale!

    for j in range(n_rings):
        t = j / (n_rings - 1)
        ring: list[bmesh.types.BMVert] = []
        for i in range(n_az):
            ang = (i / n_az) * 2.0 * math.pi
            z_bot_i = min(z_waist - 0.14, hem_z_by_az[i] + hem_recess_char)

            if t < 0.18:
                tu = t / 0.18
                c_xy = Vector((bodice_top_ctr.x, bodice_top_ctr.y)).lerp(Vector((waist_ctr.x, waist_ctr.y)), tu)
                z_cur = bodice_top_ctr.z + (z_waist - bodice_top_ctr.z) * tu
                r_in = max(0.036, (interp_petti_rad(i, z_waist) + 0.0050) * (0.76 + 0.24 * tu))
            else:
                td = (t - 0.18) / 0.82
                c_xy = Vector((waist_ctr.x, waist_ctr.y))
                z_cur = z_waist + (z_bot_i - z_waist) * td
                # Overlap +5.5mm INTO Petticoat's 16mm inward wall (and bridge to Skirt_Main above hem+38mm)
                # so ZERO internal hollow air pocket or resin suction cup exists inside the skirt bell!
                r_petti_weld = interp_petti_rad(i, z_cur) + 0.0055
                if z_cur > skirt_hem_z_by_az[i] + 0.038:
                    r_sk_in = interp_skirt_in_rad(i, z_cur)
                    if r_sk_in > 0.02:
                        r_petti_weld = max(r_petti_weld, r_sk_in + 0.0022)
                dome_taper = math.cos(((td - 0.76) / 0.24) * math.pi * 0.38) ** 0.45 if td > 0.76 else 1.0
                r_in = max(0.038, r_petti_weld * dome_taper)

            ring.append(bm.verts.new(Vector((
                c_xy.x + r_in * math.cos(ang),
                c_xy.y + r_in * math.sin(ang),
                z_cur,
            ))))
        v_rings.append(ring)

    for j in range(n_rings - 1):
        for i in range(n_az):
            inext = (i + 1) % n_az
            bm.faces.new((v_rings[j][i], v_rings[j][inext], v_rings[j + 1][inext], v_rings[j + 1][i]))

    c_top = bm.verts.new(bodice_top_ctr + Vector((0.0, 0.0, 0.010)))
    bot_center_co = sum((v.co for v in v_rings[-1]), Vector((0.0, 0.0, 0.0))) / n_az + Vector((0.0, 0.0, 0.018))
    c_bot = bm.verts.new(bot_center_co)
    for i in range(n_az):
        inext = (i + 1) % n_az
        bm.faces.new((c_top, v_rings[0][inext], v_rings[0][i]))
        bm.faces.new((v_rings[-1][i], v_rings[-1][inext], c_bot))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# =============================================================================
# 3. SCULPTED OCEAN-WAVE & WHALE-CREST COLLECTOR DISPLAY BASE (Figure_OceanBase)
# =============================================================================

def _add_sculpted_crescent_ocean_wave_wall(
    bm: bmesh.types.BMesh,
    center_xy: Vector,
    radius_arc: float,
    ang_start: float,
    ang_end: float,
    z_floor: float,
    peak_height: float,
    base_width: float,
    curl_inward: float,
    n_scallops: int = 5,
    n_u: int = 46,
) -> list[Vector]:
    """Sculpt a wide-rooted Japanese garage-kit crescent ocean wave with curling concave face & spray lip!"""
    n_prof = 18
    rings: list[list[bmesh.types.BMVert]] = []
    lip_pts: list[Vector] = []

    for ku in range(n_u):
        su = ku / (n_u - 1)
        ang = ang_start + (ang_end - ang_start) * su
        env = math.sin(su * math.pi) ** 0.52
        # Scalloped Hokusai sea-spray crest peaks along the top lip!
        scallop = 1.0 + 0.22 * (abs(math.sin(su * math.pi * n_scallops)) ** 0.7) * math.sin(su * math.pi)
        h_cur = max(0.006, peak_height * env * scallop)
        w_cur = max(0.008, base_width * (0.30 + 0.70 * env))

        rad_dir = Vector((math.cos(ang), math.sin(ang), 0.0))
        in_dir = -rad_dir
        c_root = Vector((center_xy.x + radius_arc * rad_dir.x, center_xy.y + radius_arc * rad_dir.y, z_floor - 0.008))

        ring = []
        for kp in range(n_prof):
            th = (kp / n_prof) * 2.0 * math.pi
            # th=0 outer submerged toe -> th=pi/2 curling wave crest peak -> th=pi inner submerged concave toe!
            s_up = max(0.0, math.sin(th))
            s_dn = max(0.0, -math.sin(th))
            c_th = math.cos(th)

            # Broad flared base on water deck tapering sharply to a curling overhanging ocean crest lip!
            taper_w = w_cur * (1.0 - 0.72 * (s_up ** 0.85))
            overhang = curl_inward * (s_up ** 1.75) * env * scallop
            # Concave hollow under the curling wave lip (authentic breaking ocean wave profile!)
            hollow = -0.28 * w_cur * math.exp(-(((th - 2.15) / 0.48) ** 2)) * env
            radial_off = -taper_w * c_th + overhang + hollow
            z_off = h_cur * (s_up ** 0.82) - 0.010 * s_dn

            p = c_root + in_dir * radial_off + Vector((0.0, 0.0, z_off))
            ring.append(bm.verts.new(p))
            if kp == n_prof // 4:
                lip_pts.append(p)
        rings.append(ring)

    for ku in range(n_u - 1):
        for kp in range(n_prof):
            kpn = (kp + 1) % n_prof
            bm.faces.new((rings[ku][kp], rings[ku][kpn], rings[ku + 1][kpn], rings[ku + 1][kp]))

    c0 = bm.verts.new(sum((v.co for v in rings[0]), Vector((0.0, 0.0, 0.0))) / n_prof)
    c1 = bm.verts.new(sum((v.co for v in rings[-1]), Vector((0.0, 0.0, 0.0))) / n_prof)
    for kp in range(n_prof):
        kpn = (kp + 1) % n_prof
        bm.faces.new((c0, rings[0][kpn], rings[0][kp]))
        bm.faces.new((rings[-1][kp], rings[-1][kpn], c1))

    return lip_pts


def build_ocean_wave_pedestal_bmesh(
    char_col: bpy.types.Collection,
    depsgraph: bpy.types.Depsgraph,
) -> bmesh.types.BMesh:
    """Build `Figure_OceanBase`: circular stepped museum pedestal + swirling 3D ocean waves + shoe cradles."""
    bm = bmesh.new()

    shoe_r = char_col.objects.get("Outfit_Shoe_R")
    shoe_l = char_col.objects.get("Outfit_Shoe_L")

    def get_verts_world(obj: bpy.types.Object | None) -> list[Vector]:
        if obj is None:
            return []
        b = _eval_world_bmesh(obj, depsgraph)
        pts = [v.co.copy() for v in b.verts]
        b.free()
        return pts

    sr_pts = get_verts_world(shoe_r)
    sl_pts = get_verts_world(shoe_l)

    all_shoe_pts = sr_pts + sl_pts
    z_shoe_min = min((p.z for p in all_shoe_pts), default=0.0)
    sr_min_z = min((p.z for p in sr_pts), default=0.0)
    sl_min_z = min((p.z for p in sl_pts), default=0.0)

    sr_ctr = sum(sr_pts, Vector((0.0, 0.0, 0.0))) / max(1, len(sr_pts))
    sl_ctr = sum(sl_pts, Vector((0.0, 0.0, 0.0))) / max(1, len(sl_pts))
    shoes_mid = 0.5 * (sr_ctr + sl_ctr)

    cx_b = shoes_mid.x * 0.55
    cy_b = shoes_mid.y * 0.55 - 0.015
    center_xy = Vector((cx_b, cy_b))
    z_bot = min(-0.045, z_shoe_min - 0.022)
    z_deck_base = max(-0.003, min(sr_min_z, sl_min_z) - 0.001)

    # Lower sole & heel clouds for organic water-splash shoe cradles (anchoring BOTH shoes rock-solidly
    # while keeping planted Shoe_R's cute Mary Jane toe box, strap & buckle crisp and un-buried above water!)
    sr_sole = [p for p in sr_pts if p.z <= sr_min_z + 0.012]
    sl_sole = [p for p in sl_pts if p.z <= sl_min_z + 0.048]
    sole_samples = sr_sole[::2] + sl_sole[::3]

    # Back heel points of BOTH shoes for sculpted heel-supporting splash mounds (no thin sticks!)
    sr_heel_pts = sorted(sr_pts, key=lambda p: p.y, reverse=True)[:max(8, len(sr_pts) // 8)] if sr_pts else []
    sl_heel_pts = sorted(sl_pts, key=lambda p: p.y, reverse=True)[:max(8, len(sl_pts) // 8)] if sl_pts else []
    heel_r = sum(sr_heel_pts, Vector((0.0, 0.0, 0.0))) / len(sr_heel_pts) if sr_heel_pts else Vector((-0.07, 0.01, 0.03))
    heel_l = sum(sl_heel_pts, Vector((0.0, 0.0, 0.0))) / len(sl_heel_pts) if sl_heel_pts else Vector((0.03, 0.16, 0.05))

    def eval_sole_and_heel_splash(px: float, py: float) -> tuple[float, float]:
        if not sole_samples:
            return 0.0, z_deck_base
        min_d2 = 1e9
        num_z = 0.0
        den_w = 0.0
        for sp in sole_samples:
            d2 = (px - sp.x) ** 2 + (py - sp.y) ** 2
            if d2 < min_d2:
                min_d2 = d2
            if d2 < 0.052 ** 2:
                w = 1.0 / (d2 + 0.00014)
                num_z += w * sp.z
                den_w += w
        dist = math.sqrt(min_d2)
        if dist >= 0.050 or den_w <= 0.0:
            return 0.0, z_deck_base

        u = max(0.0, min(1.0, 1.0 - dist / 0.050))
        w_cradle = u * u * (3.0 - 2.0 * u)
        # Rising water-crown behind both heels for thick, invisible structural ankle/heel reinforcement!
        d_hl = math.hypot(px - heel_l.x, py - (heel_l.y + 0.006))
        d_hr = math.hypot(px - heel_r.x, py - (heel_r.y + 0.008))
        heel_boost = (
            0.025 * math.exp(-((d_hl / 0.032) ** 2))
            + 0.012 * math.exp(-((d_hr / 0.026) ** 2))
        )
        # Concentric splash ripple around shoe contact!
        splash_ring = 0.0042 * math.sin((dist / 0.050) * math.pi * 2.5) * (1.0 - u)
        z_target = (num_z / den_w) + 0.0052 + heel_boost + splash_ring
        return w_cradle, z_target

    n_az = 240
    radial_stops = [i / 56.0 * 0.330 for i in range(1, 57)]
    rim_profile = [
        (0.334, z_deck_base + 0.0040),
        (0.345, z_deck_base + 0.0075),  # Classic raised museum bezel rim
        (0.356, z_deck_base + 0.0015),
        (0.356, z_bot + 0.0255),
        (0.368, z_bot + 0.0210),        # Classical ogee step moulding
        (0.376, z_bot + 0.0148),
        (0.380, z_bot + 0.0110),
        (0.380, z_bot),                 # Flat build-plate perimeter at radius = 0.380m (~106mm @ 1:7!)
        (0.240, z_bot),
        (0.110, z_bot),
    ]

    def eval_ocean_deck_z(px: float, py: float, r_local: float, ang: float) -> float:
        rn = r_local / 0.330
        edge_taper = math.sin(min(1.0, (1.0 - rn) / 0.14) * math.pi * 0.5) if rn > 0.86 else 1.0
        center_calm = min(1.0, rn / 0.07)
        # Lush 3-arm swirling ocean whirlpool with crisp trochoidal wave crests!
        phase1 = 3.0 * ang - 11.2 * rn + 0.55 * math.sin(2.0 * ang)
        s1 = math.sin(phase1)
        crest1 = 0.55 * s1 + 0.45 * (max(0.0, s1) ** 2.8)
        chop2 = 0.30 * math.sin(8.0 * ang + 16.0 * rn) + 0.18 * math.cos(12.0 * ang - 9.0 * rn)
        z_wave = z_deck_base + (0.0136 * crest1 + 0.0038 * chop2) * edge_taper * (0.35 + 0.65 * center_calm)

        w_cr, z_cr = eval_sole_and_heel_splash(px, py)
        if w_cr > 0.0:
            z_wave = max(z_wave, z_wave * (1.0 - w_cr) + z_cr * w_cr)
        return max(z_bot + 0.015, z_wave)

    v_top_ctr = bm.verts.new(Vector((cx_b, cy_b, eval_ocean_deck_z(cx_b, cy_b, 0.0, 0.0))))
    all_rings: list[list[bmesh.types.BMVert]] = []

    for r_val in radial_stops:
        ring = []
        for i in range(n_az):
            ang = (i / n_az) * 2.0 * math.pi
            px = cx_b + r_val * math.cos(ang)
            py = cy_b + r_val * math.sin(ang)
            ring.append(bm.verts.new(Vector((px, py, eval_ocean_deck_z(px, py, r_val, ang)))))
        all_rings.append(ring)

    for r_val, z_fixed in rim_profile:
        ring = []
        for i in range(n_az):
            ang = (i / n_az) * 2.0 * math.pi
            ring.append(bm.verts.new(Vector((cx_b + r_val * math.cos(ang), cy_b + r_val * math.sin(ang), z_fixed))))
        all_rings.append(ring)

    v_bot_ctr = bm.verts.new(Vector((cx_b, cy_b, z_bot)))

    for i in range(n_az):
        inext = (i + 1) % n_az
        bm.faces.new((v_top_ctr, all_rings[0][i], all_rings[0][inext]))
    for j in range(len(all_rings) - 1):
        for i in range(n_az):
            inext = (i + 1) % n_az
            bm.faces.new((all_rings[j][i], all_rings[j + 1][i], all_rings[j + 1][inext], all_rings[j][inext]))
    for i in range(n_az):
        inext = (i + 1) % n_az
        bm.faces.new((all_rings[-1][i], v_bot_ctr, all_rings[-1][inext]))

    # 2. Three Wide-Rooted Curling Crescent Ocean Waves Framing Her Stance & Supporting Lifted Heel!
    # Wave 1: Inner-back curling wave cradling Shoe_L lifted heel!
    r_heel_l = max(0.11, math.hypot(heel_l.x - cx_b, heel_l.y - cy_b) + 0.030)
    ang_hl = math.atan2(heel_l.y - cy_b, heel_l.x - cx_b)
    lip_1 = _add_sculpted_crescent_ocean_wave_wall(
        bm,
        center_xy=center_xy,
        radius_arc=r_heel_l,
        ang_start=ang_hl - 0.90,
        ang_end=ang_hl + 0.90,
        z_floor=z_deck_base + 0.004,
        peak_height=max(0.082, (heel_l.z - z_deck_base) + 0.052),
        base_width=0.048,
        curl_inward=0.042,
        n_scallops=4,
        n_u=46,
    )

    # Wave 2: Sweeping Front-Left (-X) Outer Amphitheater Breaking Wave!
    lip_2 = _add_sculpted_crescent_ocean_wave_wall(
        bm,
        center_xy=center_xy,
        radius_arc=0.282,
        ang_start=math.radians(146.0),
        ang_end=math.radians(250.0),
        z_floor=z_deck_base + 0.002,
        peak_height=0.080,
        base_width=0.050,
        curl_inward=0.040,
        n_scallops=5,
        n_u=50,
    )

    # Wave 3: Sweeping Front-Right (+X) Dynamic Counter-Wave Under Her Lifted Skirt!
    lip_3 = _add_sculpted_crescent_ocean_wave_wall(
        bm,
        center_xy=center_xy,
        radius_arc=0.286,
        ang_start=math.radians(-68.0),
        ang_end=math.radians(36.0),
        z_floor=z_deck_base + 0.002,
        peak_height=0.074,
        base_width=0.048,
        curl_inward=0.038,
        n_scallops=5,
        n_u=50,
    )

    # 3. Sea-Foam Pearls nestled into curling wave lips & swirling ocean basin!
    for lip_arr in (lip_1, lip_2, lip_3):
        for lp in lip_arr[5:-5:7]:
            pr = 0.0052
            mat_lp = Matrix.Translation(lp + Vector((0.0, 0.0, -pr * 0.35)))
            bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=10, radius=pr, matrix=mat_lp)

    for k_p in range(16):
        ang_p = (k_p / 16.0) * 2.0 * math.pi + 0.22
        rad_p = 0.165 + 0.075 * ((k_p * 7) % 5) / 4.0
        px = cx_b + rad_p * math.cos(ang_p)
        py = cy_b + rad_p * math.sin(ang_p)
        prad = 0.0050 + 0.0032 * ((k_p * 3) % 4) / 3.0
        z_surf = eval_ocean_deck_z(px, py, rad_p, ang_p)
        mat_p = Matrix.Translation(Vector((px, py, z_surf + prad * 0.26)))
        bmesh.ops.create_uvsphere(bm, u_segments=14, v_segments=10, radius=prad, matrix=mat_p)

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# =============================================================================
# 4. CLASSICAL MUSEUM PORTRAIT BUST PLINTH (Z_cut = 1.10 -> Z_bottom = 0.985)
# =============================================================================

def build_classical_bust_plinth_bmesh(torso_center_xy: Vector, back_hair_y: float) -> bmesh.types.BMesh:
    """Build a classical fluted museum bust pedestal with oval chest collar fusing into Z=1.10 torso & back hair."""
    bm = bmesh.new()
    cx = torso_center_xy.x
    cy = torso_center_xy.y
    z_bot = 0.985

    n_az = 160
    # (z_val, rad_base, rx_aspect, ry_aspect, flute_amp, back_hair_ext)
    profile = [
        (z_bot, 0.030, 1.00, 1.00, 0.0, 0.0),
        (z_bot, 0.112, 1.00, 1.00, 0.0, 0.0),
        (0.996, 0.112, 1.00, 1.00, 0.0, 0.0),
        (1.003, 0.102, 1.00, 0.98, 0.0, 0.0),
        (1.012, 0.095, 1.00, 0.96, 0.0, 0.0),
        (1.022, 0.078, 1.01, 0.94, 0.0, 0.0),
        (1.036, 0.056, 1.02, 0.92, 0.0016, 0.0),
        (1.056, 0.050, 1.04, 0.90, 0.0020, 0.006),
        (1.076, 0.055, 1.06, 0.88, 0.0015, 0.016),
        (1.092, 0.070, 1.08, 0.84, 0.0006, 0.028),
        (1.101, 0.078, 1.10, 0.80, 0.0, 0.038),  # Tucks ~6mm neatly inside Outfit_Bodice oval ribcage!
        (1.142, 0.068, 1.06, 0.78, 0.0, 0.028),  # Penetrates 42mm deep inside solid Outfit_Bodice & back hair!
    ]

    rings: list[list[bmesh.types.BMVert]] = []
    for z_val, rad, ax_x, ax_y, f_amp, y_ext in profile:
        ring = []
        for i in range(n_az):
            ang = (i / n_az) * 2.0 * math.pi
            ca, sa = math.cos(ang), math.sin(ang)
            flute = -f_amp * (abs(math.sin(ang * 12.0)) ** 1.4) if f_amp > 0.0 else 0.0
            r_eff = rad + flute
            back_stretch = (max(0.0, sa) ** 1.5) * min(y_ext, max(0.0, back_hair_y - cy - r_eff * ax_y * 0.55))
            ring.append(bm.verts.new(Vector((
                cx + r_eff * ax_x * ca,
                cy + r_eff * ax_y * sa + back_stretch,
                z_val,
            ))))
        rings.append(ring)

    v_bot = bm.verts.new(Vector((cx, cy, z_bot)))
    v_top = bm.verts.new(Vector((cx, cy + 0.008, 1.148)))

    for i in range(n_az):
        inext = (i + 1) % n_az
        bm.faces.new((rings[0][i], v_bot, rings[0][inext]))
    for j in range(len(rings) - 1):
        for i in range(n_az):
            inext = (i + 1) % n_az
            bm.faces.new((rings[j][i], rings[j + 1][i], rings[j + 1][inext], rings[j][inext]))
    for i in range(n_az):
        inext = (i + 1) % n_az
        bm.faces.new((rings[-1][i], rings[-1][inext], v_top))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


# =============================================================================
# 5. ASSEMBLE, BRIDGE, VOXEL-FUSE & SMOOTH DELIVERABLES
# =============================================================================

def _subdivide_closed_bmesh(bm_in: bmesh.types.BMesh, levels: int = 2) -> bmesh.types.BMesh:
    """Apply Catmull-Clark SUBSURF to a closed world-space BMesh and return the subdivided BMesh."""
    bmesh.ops.recalc_face_normals(bm_in, faces=bm_in.faces)
    tm = bpy.data.meshes.new("_Tmp_SculptSubMesh")
    bm_in.to_mesh(tm)
    bm_in.free()
    tobj = bpy.data.objects.new("_Tmp_SculptSubObj", tm)
    bpy.context.scene.collection.objects.link(tobj)
    smod = tobj.modifiers.new("SculptSub", "SUBSURF")
    smod.levels = levels
    smod.render_levels = levels
    bpy.context.view_layer.update()
    dg_sub = bpy.context.evaluated_depsgraph_get()
    bm_out = _eval_world_bmesh(tobj, dg_sub)
    bpy.data.objects.remove(tobj, do_unlink=True)
    bpy.data.meshes.remove(tm, do_unlink=True)
    return bm_out


def _catmull_rom_vec(p0: Vector, p1: Vector, p2: Vector, p3: Vector, t: float) -> Vector:
    """Smooth C^1 Catmull-Rom spline evaluation on [0, 1] between p1 and p2."""
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def _sample_tube_spline(
    arc_s: list[float],
    centers: list[Vector],
    rad_offs: list[list[Vector]],
    s_query: float,
) -> tuple[Vector, Vector, list[Vector]]:
    """Interpolate smooth C^1 centerline position, unit tangent, and radial cross-section at arc-length s_query."""
    n_r = len(arc_s)
    s_clamped = max(0.0, min(arc_s[-1], s_query))
    idx = 0
    while idx < n_r - 2 and arc_s[idx + 1] < s_clamped:
        idx += 1
    ds = max(1e-6, arc_s[idx + 1] - arc_s[idx])
    t = max(0.0, min(1.0, (s_clamped - arc_s[idx]) / ds))

    c0 = centers[max(0, idx - 1)]
    c1 = centers[idx]
    c2 = centers[idx + 1]
    c3 = centers[min(n_r - 1, idx + 2)]
    pos = _catmull_rom_vec(c0, c1, c2, c3, t)

    dt = 0.02
    pos_a = _catmull_rom_vec(c0, c1, c2, c3, max(0.0, t - dt))
    pos_b = _catmull_rom_vec(c0, c1, c2, c3, min(1.0, t + dt))
    tang = pos_b - pos_a
    if tang.length < 1e-6:
        tang = c2 - c1
    tang = tang.normalized() if tang.length > 1e-6 else Vector((0.0, 0.0, -1.0))

    r_interp = [rad_offs[idx][j].lerp(rad_offs[idx + 1][j], t) for j in range(len(rad_offs[idx]))]
    return pos, tang, r_interp


def _sculpt_bust_deltoid_cap_bmesh(
    bm_base: bmesh.types.BMesh,
    ruffle_outer_abs_x: float,
) -> bmesh.types.BMesh:
    """Trim & cap Body_Arm_{R,L} into a smooth rounded classical museum-bust deltoid dome at |X| <= ~0.155m."""
    bm_base.verts.ensure_lookup_table()
    nv = len(bm_base.verts)
    ring_sz = 28
    if (nv - 2) % ring_sz != 0:
        _cap_open_boundary_loops(bm_base)
        return _subdivide_closed_bmesh(bm_base, levels=2)

    n_rings = (nv - 2) // ring_sz
    centers: list[Vector] = []
    rad_offs: list[list[Vector]] = []
    for i in range(n_rings):
        pts = [bm_base.verts[i * ring_sz + j].co.copy() for j in range(ring_sz)]
        c_i = sum(pts, Vector((0.0, 0.0, 0.0))) / ring_sz
        centers.append(c_i)
        rad_offs.append([p - c_i for p in pts])

    arc_s = [0.0]
    for i in range(1, n_rings):
        arc_s.append(arc_s[-1] + (centers[i] - centers[i - 1]).length)

    # Start the classical half-ellipsoid deltoid dome right inside Outfit_ShoulderRuffle_{R,L}
    # so the smooth rounded shoulder cap sits cleanly at the outer frill edge (|X| <= 0.1545m)!
    target_dome_start_x = min(0.1355, max(0.124, ruffle_outer_abs_x - 0.0125))
    s_dome_start = 0.036
    for i in range(1, n_rings):
        ax0, ax1 = abs(centers[i - 1].x), abs(centers[i].x)
        if ax1 >= target_dome_start_x:
            frac = (target_dome_start_x - ax0) / max(1e-5, ax1 - ax0)
            s_dome_start = arc_s[i - 1] + max(0.0, min(1.0, frac)) * (arc_s[i] - arc_s[i - 1])
            break

    dome_len = 0.0155
    s_end = min(arc_s[-1], s_dome_start + dome_len)
    side_sign = -1.0 if centers[0].x < 0.0 else 1.0

    # Deepen root socket 5mm inward into Outfit_Bodice for 100% solid weld
    _, tang0, _ = _sample_tube_spline(arc_s, centers, rad_offs, 0.0)
    inward_push = -tang0 * 0.0050

    for k in range(n_rings):
        u_k = k / max(1, n_rings - 1)
        s_lin = u_k * s_end
        root_w = max(0.0, 1.0 - u_k * 5.0)
        if s_lin <= s_dome_start:
            pos_k, _, r_k = _sample_tube_spline(arc_s, centers, rad_offs, s_lin)
            scale_k = 1.0
        else:
            t_d = (s_lin - s_dome_start) / max(1e-6, s_end - s_dome_start)
            theta = t_d * (math.pi * 0.488)
            s_eff = s_dome_start + (s_end - s_dome_start) * math.sin(theta)
            pos_k, _, r_k = _sample_tube_spline(arc_s, centers, rad_offs, s_eff)
            scale_k = math.cos(theta)

        for j in range(ring_sz):
            p_new = pos_k + inward_push * root_w + r_k[j] * scale_k
            if abs(p_new.x) > 0.1545:
                p_new.x = side_sign * 0.1545
            bm_base.verts[k * ring_sz + j].co = p_new

    bm_base.verts[n_rings * ring_sz].co = centers[0] + inward_push - tang0 * 0.0015
    pos_end, tang_end, _ = _sample_tube_spline(arc_s, centers, rad_offs, s_end)
    p_apex = pos_end + tang_end * 0.0006
    if abs(p_apex.x) > 0.1545:
        p_apex.x = side_sign * 0.1545
    bm_base.verts[n_rings * ring_sz + 1].co = p_apex

    return _subdivide_closed_bmesh(bm_base, levels=2)


def _build_bust_armhole_deltoid_boss_bmesh(
    rf_pts: list[Vector],
    side_sign: float,
    ruffle_outer_abs_x: float,
) -> bmesh.types.BMesh:
    """Build a smooth closed classical museum-bust deltoid/armhole boss filling Outfit_ShoulderRuffle_{R,L}."""
    bm_boss = bmesh.new()
    if not rf_pts:
        return bm_boss

    min_ax = min(abs(p.x) for p in rf_pts)
    seam_pts = [p for p in rf_pts if abs(p.x) <= min_ax + 0.036]
    if not seam_pts:
        seam_pts = rf_pts

    y_c = (min(p.y for p in seam_pts) + max(p.y for p in seam_pts)) * 0.5 - 0.006
    z_c = (min(p.z for p in seam_pts) + max(p.z for p in seam_pts)) * 0.5 + 0.002

    x_outer = min(0.1545, ruffle_outer_abs_x + 0.0105)
    x_inner = max(0.056, min_ax - 0.018)
    x_mid = 0.5 * (x_inner + x_outer)
    rx = 0.5 * (x_outer - x_inner)
    ry = 0.0435
    rz = 0.0445

    bmesh.ops.create_uvsphere(bm_boss, u_segments=32, v_segments=20, radius=1.0)
    for v in bm_boss.verts:
        nx, ny, nz = v.co.x, v.co.y, v.co.z
        # Slightly fuller upper-deltoid curve and gently tapered lower armpit transition into Outfit_Bodice
        out_t = max(0.0, side_sign * nx)
        z_lift = 0.005 * out_t
        yz_taper = 1.0 - 0.14 * (out_t * out_t)
        px = side_sign * x_mid + nx * rx
        if abs(px) > 0.1545:
            px = side_sign * 0.1545
        py = y_c + ny * ry * yz_taper
        pz = z_c + nz * rz * yz_taper + z_lift
        v.co = Vector((px, py, pz))

    bmesh.ops.recalc_face_normals(bm_boss, faces=bm_boss.faces)
    return bm_boss


def _sculpt_bust_tapered_hair_bmesh(bm_base: bmesh.types.BMesh, nm: str = "") -> bmesh.types.BMesh:
    """Pinch-taper bust hair strands approaching the lower/outer bust envelope over ~32mm into natural pointed anime tips."""
    bm_base.verts.ensure_lookup_table()
    nv = len(bm_base.verts)
    ring_sz = 18
    if (nv - 2) % ring_sz != 0:
        _cap_open_boundary_loops(bm_base)
        return _subdivide_closed_bmesh(bm_base, levels=2)

    n_rings = (nv - 2) // ring_sz
    centers: list[Vector] = []
    rad_offs: list[list[Vector]] = []
    for i in range(n_rings):
        pts = [bm_base.verts[i * ring_sz + j].co.copy() for j in range(ring_sz)]
        c_i = sum(pts, Vector((0.0, 0.0, 0.0))) / ring_sz
        centers.append(c_i)
        rad_offs.append([p - c_i for p in pts])

    arc_s = [0.0]
    for i in range(1, n_rings):
        arc_s.append(arc_s[-1] + (centers[i] - centers[i - 1]).length)
    l_total = arc_s[-1]

    c_mid = centers[n_rings // 2]
    dz_stagger = (
        0.010 * math.sin(c_mid.x * 37.0 + c_mid.y * 23.0)
        + 0.006 * math.cos(c_mid.x * 71.0 - c_mid.z * 19.0)
    )
    # Tuck wide backing layer Hair_BackMid_* neatly behind & above outer Hair_BackMain_* tips
    # so only crisp individual 4-fluted pointed hair tips silhouette against the backdrop!
    is_under_sheet = nm.startswith("Hair_BackMid_")
    dz_layer = 0.044 if is_under_sheet else 0.0
    dx_layer = -0.065 if is_under_sheet else 0.0

    def _env_margin(p: Vector) -> float:
        if p.x >= 0.0:
            z_f = 1.126 + dz_layer + 0.15 * max(0.0, p.x - 0.08) + 0.24 * (max(0.0, p.x - 0.26) ** 1.35) + dz_stagger
        else:
            z_f = 1.126 + dz_layer + 0.24 * max(0.0, -p.x - 0.08) + dz_stagger
        z_f = max(1.114 + dz_layer, z_f)
        x_hi = 0.485 + dx_layer + 0.7 * dz_stagger
        x_lo = -0.235 + 0.5 * dz_stagger
        return min(p.z - z_f, x_hi - p.x, p.x - x_lo)

    s_exit: float | None = None
    m_prev = _env_margin(centers[0])
    for i in range(1, n_rings):
        m_curr = _env_margin(centers[i])
        if m_curr <= 0.0 and i >= 2:
            frac = max(0.0, min(1.0, m_prev / max(1e-6, m_prev - m_curr)))
            s_exit = arc_s[i - 1] + frac * (arc_s[i] - arc_s[i - 1])
            break
        m_prev = m_curr

    # Strands already wholly inside the bust envelope keep 100% of their original sculpted anime tips!
    if s_exit is None:
        return _subdivide_closed_bmesh(bm_base, levels=2)

    s_exit = max(min(0.060, l_total * 0.55), min(l_total, s_exit))
    taper_len = min(0.032, s_exit * 0.42)  # 32mm smooth pointed-tip pinch-taper!

    for k in range(n_rings):
        u_k = k / max(1, n_rings - 1)
        s_k = u_k * s_exit
        pos_k, _, r_k = _sample_tube_spline(arc_s, centers, rad_offs, s_k)
        if s_k <= s_exit - taper_len:
            scale_k = 1.0
        else:
            u_tip = max(0.0, min(1.0, (s_k - (s_exit - taper_len)) / max(1e-6, taper_len)))
            scale_k = ((1.0 - u_tip) ** 0.85) * (1.0 - 0.25 * u_tip * u_tip)
            avg_r = sum(ro.length for ro in r_k) / ring_sz
            min_sc = min(0.25, 0.00058 / max(1e-4, avg_r))
            scale_k = max(min_sc, scale_k)

        for j in range(ring_sz):
            bm_base.verts[k * ring_sz + j].co = pos_k + r_k[j] * scale_k

    pos_end, tang_end, _ = _sample_tube_spline(arc_s, centers, rad_offs, s_exit)
    bm_base.verts[n_rings * ring_sz + 1].co = pos_end + tang_end * 0.0022

    return _subdivide_closed_bmesh(bm_base, levels=2)


def _assemble_prepared_character_bmesh(
    char_col: bpy.types.Collection,
    bust_only: bool = False,
) -> bmesh.types.BMesh:
    """Collect, solidify, relief-sculpt, and structurally bridge character meshes at Frame 10."""
    min_std = 0.0026 if bust_only else 0.0040
    min_fine = 0.0022 if bust_only else 0.0034
    saved_sol = _prepare_modifiers_at_frame10(char_col, min_std, min_fine, bust_only=bust_only)
    depsgraph = bpy.context.evaluated_depsgraph_get()

    has_whale_relief_obj = any("WhaleRelief" in o.name for o in char_col.objects if o.type == "MESH")

    skip_exact: set[str] = set()
    skip_prefixes = ("EyeShadow_",)
    if bust_only:
        bust_exclude_prefixes = (
            "Body_Hand_",
            "Body_Leg_",
            "Body_WhaleTail",
            "Corset_Button_",
            "Outfit_Sleeve_",
            "Outfit_SleeveCuff_",
            "Outfit_WristRuffle_",
            "Outfit_Apron",
            "Outfit_BackWaistBow",
            "Outfit_Skirt",
            "Outfit_Petticoat",
            "Outfit_Shoe",
        )
    else:
        bust_exclude_prefixes = ()

    head_obj = char_col.objects.get("Head_Mesh")
    mouth_obj = char_col.objects.get("Mouth_Smile")
    assert head_obj is not None, "Head_Mesh missing from WhaleMaid_Character!"

    bm_head = _eval_world_bmesh(head_obj, depsgraph)
    bm_mouth = _eval_world_bmesh(mouth_obj, depsgraph) if mouth_obj is not None else None
    bm_eyes: dict[str, bmesh.types.BMesh] = {}
    bm_corneas: dict[str, bmesh.types.BMesh] = {}
    for sfx in ("R", "L"):
        if f"Eye_{sfx}" in char_col.objects:
            bm_eyes[sfx] = _eval_world_bmesh(char_col.objects[f"Eye_{sfx}"], depsgraph)
        if f"EyeCornea_{sfx}" in char_col.objects:
            bm_corneas[sfx] = _eval_world_bmesh(char_col.objects[f"EyeCornea_{sfx}"], depsgraph)

    facial_bms = _sculpt_head_mouth_and_eye_relief(bm_head, bm_mouth, bm_eyes, bm_corneas)

    core_bms: list[bmesh.types.BMesh] = [bm_head] + facial_bms
    detail_bms: list[tuple[str, bmesh.types.BMesh]] = []

    head_ctr = sum((v.co for v in bm_head.verts), Vector((0.0, 0.0, 0.0))) / len(bm_head.verts)
    bust_torso_xy = Vector((0.0, -0.014))
    bust_back_hair_y = 0.088

    # For 1:4 Portrait Bust: batch-capture pre-Subsurf Armature-posed tube meshes for Body_Arm_{R,L}
    # and Hair_* in ONE single depsgraph pass so we can sculpt rounded deltoid domes & pointed anime hair tips!
    bust_base_tubes: dict[str, bmesh.types.BMesh] = {}
    bust_ruffle_outer_x: dict[str, float] = {"R": 0.142, "L": 0.153}
    bust_ruffle_pts: dict[str, list[Vector]] = {"R": [], "L": []}
    if bust_only:
        for sfx, s_sign in (("R", -1.0), ("L", 1.0)):
            rf_o = char_col.objects.get(f"Outfit_ShoulderRuffle_{sfx}")
            if rf_o is not None:
                bm_rf = _eval_world_bmesh(rf_o, depsgraph)
                if bm_rf.verts:
                    bust_ruffle_pts[sfx] = [v.co.copy() for v in bm_rf.verts]
                    bust_ruffle_outer_x[sfx] = max(abs(p.x) for p in bust_ruffle_pts[sfx])
                bm_rf.free()
            bm_boss = _build_bust_armhole_deltoid_boss_bmesh(
                bust_ruffle_pts[sfx],
                side_sign=s_sign,
                ruffle_outer_abs_x=bust_ruffle_outer_x[sfx],
            )
            if bm_boss.faces:
                core_bms.append(bm_boss)
            else:
                bm_boss.free()

        saved_sub_vis: list[tuple[bpy.types.Modifier, bool]] = []
        tube_targets: list[bpy.types.Object] = []
        for o in char_col.objects:
            if o.type == "MESH" and (o.name in ("Body_Arm_R", "Body_Arm_L") or o.name.startswith("Hair_")):
                tube_targets.append(o)
                for m in o.modifiers:
                    if m.type == "SUBSURF":
                        saved_sub_vis.append((m, m.show_viewport))
                        m.show_viewport = False
        bpy.context.view_layer.update()
        dg_tubes = bpy.context.evaluated_depsgraph_get()
        for o in tube_targets:
            bust_base_tubes[o.name] = _eval_world_bmesh(o, dg_tubes)
        for m, st in saved_sub_vis:
            m.show_viewport = st
        bpy.context.view_layer.update()
        depsgraph = bpy.context.evaluated_depsgraph_get()

    for obj in sorted(char_col.objects, key=lambda o: o.name):
        if obj.type != "MESH":
            continue
        nm = obj.name
        if nm in ("Head_Mesh", "Mouth_Smile", "Eye_R", "Eye_L", "EyeCornea_R", "EyeCornea_L"):
            continue
        if nm in skip_exact or nm.startswith(skip_prefixes):
            continue
        if bust_only and nm.startswith(bust_exclude_prefixes):
            continue

        # C) For 1:4 Bust: smooth rounded classical museum-bust deltoid shoulder cap right at Outfit_ShoulderRuffle_{R,L}!
        if bust_only and nm in ("Body_Arm_R", "Body_Arm_L"):
            sfx_arm = "R" if nm.endswith("_R") else "L"
            bm_arm_base = bust_base_tubes.pop(nm)
            bm_arm_cap = _sculpt_bust_deltoid_cap_bmesh(bm_arm_base, bust_ruffle_outer_x[sfx_arm])
            if bm_arm_cap.faces:
                core_bms.append(bm_arm_cap)
            else:
                bm_arm_cap.free()
            continue

        # D-bust) For 1:4 Bust: pinch-tapered natural pointed anime hair tips (ZERO planar guillotine cuts!)
        if bust_only and nm.startswith("Hair_"):
            bm_h_base = bust_base_tubes.pop(nm)
            bm_h_taper = _sculpt_bust_tapered_hair_bmesh(bm_h_base, nm=nm)
            if any(k in nm for k in ("Flyaway", "Wisp")):
                bm_h_taper.normal_update()
                for v in bm_h_taper.verts:
                    if v.normal.length > 1e-6:
                        v.co = v.co + v.normal * 0.00030
            if nm.startswith("Hair_Back"):
                hb_y = [v.co.y for v in bm_h_taper.verts if 1.12 <= v.co.z <= 1.18 and abs(v.co.x) < 0.08]
                if hb_y:
                    bust_back_hair_y = min(0.105, max(bust_back_hair_y, max(hb_y)))
            if nm in ("Hair_Crown_Cap", "Hair_BackBase_Curtain"):
                core_bms.append(bm_h_taper)
            else:
                detail_bms.append((nm, bm_h_taper))
            continue

        bm_part = _eval_world_bmesh(obj, depsgraph)
        if not bm_part.verts or not bm_part.faces:
            bm_part.free()
            continue

        # A) Eyelashes, Eyebrows & Mouth_NoseTick: crisp proud anime facial relief + solid back-bridge into Head_Mesh!
        if nm.startswith(("Eyelash_", "Eyebrow_")) or nm == "Mouth_NoseTick":
            p_ctr = sum((v.co for v in bm_part.verts), Vector((0.0, 0.0, 0.0))) / len(bm_part.verts)
            out_dir = Vector((p_ctr.x - head_ctr.x, p_ctr.y - head_ctr.y, 0.0))
            out_dir = out_dir.normalized() if out_dir.length > 1e-5 else Vector((0.0, -1.0, 0.0))
            if out_dir.y > -0.25:
                out_dir = Vector((out_dir.x * 0.4, -0.92, 0.0)).normalized()

            has_b = any(e.is_boundary for e in bm_part.edges)
            if has_b:
                lift = 0.00018 if (nm.startswith("Eyelash_") or nm == "Mouth_NoseTick") else 0.00032
                _extrude_sheet_along_vector(bm_part, inward_vec=-out_dir, depth=0.0072, outward_lift=lift)
            else:
                bm_part.normal_update()
                for v in bm_part.verts:
                    if v.link_faces and all(f.normal.dot(out_dir) < -0.10 for f in v.link_faces):
                        v.co = v.co - out_dir * 0.0055
                    elif nm == "Mouth_NoseTick" and v.normal.dot(out_dir) > 0.25:
                        v.co = v.co + out_dir * 0.00018
            core_bms.append(bm_part)
            continue

        # B) Body_Neck & Outfit_Bodice: cap open boundary rings so torso & neck are 100% solid volumes!
        if nm in ("Body_Neck", "Outfit_Bodice"):
            _cap_open_boundary_loops(bm_part)
            if bust_only and nm == "Outfit_Bodice":
                rib_pts = [v.co for v in bm_part.verts if 1.10 <= v.co.z <= 1.14]
                if rib_pts:
                    bust_torso_xy = Vector((
                        sum(p.x for p in rib_pts) / len(rib_pts),
                        sum(p.y for p in rib_pts) / len(rib_pts),
                    ))
            core_bms.append(bm_part)
            continue

        # D) Full-Figure Hair locks: preserve 100% of 18-vert 4-sub-strand V-grooves; gently thicken ONLY ultra-thin flyaways!
        if nm.startswith("Hair_"):
            _cap_open_boundary_loops(bm_part)
            is_thin_wisp = any(k in nm for k in ("Flyaway", "Wisp"))
            inflate = 0.00034 if is_thin_wisp else 0.0
            if inflate > 0.0:
                bm_part.normal_update()
                for v in bm_part.verts:
                    if v.normal.length > 1e-6:
                        v.co = v.co + v.normal * inflate
            if nm in ("Hair_Crown_Cap", "Hair_BackBase_Curtain"):
                core_bms.append(bm_part)
            else:
                detail_bms.append((nm, bm_part))
            continue

        # E) Apron 3D Whale Relief (whale body + ventral grooves + flipper + spouts + 3 droplets!): crisp cameo boost!
        if "WhaleRelief" in nm:
            if any(e.is_boundary for e in bm_part.edges):
                _extrude_sheet_along_normals(
                    bm_part,
                    inward_depth=0.0055,
                    outward_lift=0.0018,
                    ref_outward_hint=Vector((0.0, -1.0, 0.0)),
                )
            else:
                bm_part.normal_update()
                for v in bm_part.verts:
                    if v.normal.y < -0.18:
                        v.co = v.co + Vector((0.0, -0.00035, 0.0))
                    elif v.normal.y > 0.18:
                        v.co = v.co + Vector((0.0, 0.0042, 0.0))
            detail_bms.append((nm, bm_part))
            continue

        # F) Apron Bib: bridge deep interior back sheet across @rigger-v2's clearance gap into Skirt_Main
        #    while keeping the outer ~4cm U-ruffle overhang & front surface 100.0% crisp and untouched!
        if nm == "Outfit_Apron_Bib":
            _cap_open_boundary_loops(bm_part)
            if not has_whale_relief_obj:
                _emboss_apron_whale_fallback(bm_part)
            bm_part.normal_update()
            uv_ap = bm_part.loops.layers.uv.active
            sk_obj_ap = char_col.objects.get("Outfit_Skirt_Main")
            sk_bvh_ap = None
            if sk_obj_ap is not None:
                bm_sk_ap = _eval_world_bmesh(sk_obj_ap, depsgraph)
                if bm_sk_ap.faces:
                    sk_bvh_ap = BVHTree.FromBMesh(bm_sk_ap)
                bm_sk_ap.free()

            if uv_ap is not None:
                v_uv_ap: dict[bmesh.types.BMVert, tuple[float, float]] = {}
                for f in bm_part.faces:
                    for lp in f.loops:
                        v_uv_ap[lp.vert] = (lp[uv_ap].uv.x, lp[uv_ap].uv.y)
                for v, (ua, va) in v_uv_ap.items():
                    # Strictly back-sheet interior vertices (>22% inside side edges, >18% above bottom hem)
                    is_back_ap = v.link_faces and all(f.normal.y > 0.08 for f in v.link_faces)
                    edge_clear = min(ua - 0.22, 0.78 - ua, va - 0.18, 0.98 - va)
                    if is_back_ap and edge_clear > 0.0:
                        w_in = min(1.0, edge_clear / 0.11)
                        w_in = w_in * w_in * (3.0 - 2.0 * w_in)
                        if sk_bvh_ap is not None:
                            ray_d = Vector((-v.co.x * 0.28, 1.0, -0.04)).normalized()
                            loc_s, _ns, _is, _ds = sk_bvh_ap.ray_cast(v.co, ray_d, 0.22)
                            if loc_s is None:
                                loc_s, _ns, _is, _ds = sk_bvh_ap.find_nearest(v.co)
                            if loc_s is not None:
                                in_vec = (loc_s - v.co)
                                in_dir_s = in_vec.normalized() if in_vec.length > 1e-5 else ray_d
                                p_weld = loc_s + in_dir_s * 0.0080
                                v.co = v.co.lerp(p_weld, w_in)
                        else:
                            v.co = v.co + v.normal * (0.025 * w_in)
            core_bms.append(bm_part)
            continue

        # G) Core garments & limbs vs small attached accessories
        if any(k in nm for k in ("Button", "Brooch", "Bow", "Buckle", "Strap", "Dots")):
            _cap_open_boundary_loops(bm_part)
            detail_bms.append((nm, bm_part))
        else:
            _cap_open_boundary_loops(bm_part)
            core_bms.append(bm_part)

    if not bust_only:
        bm_skirt_core = _build_skirt_and_pelvis_print_core(char_col, depsgraph)
        if bm_skirt_core.faces:
            core_bms.append(bm_skirt_core)
        else:
            bm_skirt_core.free()

    # Build temporary BVH of uncut core solids so accessory back-mounting pins weld cleanly!
    bm_core_ref = bmesh.new()
    tmp_mesh = bpy.data.meshes.new("_Tmp_MergePart")
    for bm_c in core_bms:
        bm_c.to_mesh(tmp_mesh)
        bm_core_ref.from_mesh(tmp_mesh)
    bm_core_ref.verts.ensure_lookup_table()
    bm_core_ref.faces.ensure_lookup_table()
    core_bvh = BVHTree.FromBMesh(bm_core_ref)
    bm_core_ref.free()

    for nm, bm_d in detail_bms:
        is_accessory = any(k in nm for k in ("Button", "Brooch", "Bow", "Buckle", "WhaleRelief", "Strap", "Dots"))
        if is_accessory and bm_d.verts:
            sub_comps = _count_connected_components_verts(bm_d)
            for comp_vs in sub_comps:
                c_sub = sum((v.co for v in comp_vs), Vector((0.0, 0.0, 0.0))) / len(comp_vs)
                loc_c, nrm_c, _idx_c, dist_c = core_bvh.find_nearest(c_sub)
                if loc_c is not None and dist_c < 0.032:
                    in_dir = (loc_c - c_sub)
                    if in_dir.length < 1e-5 and nrm_c is not None:
                        in_dir = -nrm_c
                    in_dir = in_dir.normalized() if in_dir.length > 1e-6 else Vector((0.0, 1.0, 0.0))

                    # Measure compact transverse half-width around c_sub so pin stays 100% hidden behind knot/center!
                    ax_ref = Vector((0.0, 0.0, 1.0)) if abs(in_dir.z) < 0.9 else Vector((1.0, 0.0, 0.0))
                    t1 = in_dir.cross(ax_ref).normalized()
                    t2 = t1.cross(in_dir).normalized()
                    r_t1 = max((abs((v.co - c_sub).dot(t1)) for v in comp_vs), default=0.002)
                    r_t2 = max((abs((v.co - c_sub).dot(t2)) for v in comp_vs), default=0.002)
                    min_half_w = max(0.0014, min(r_t1, r_t2))
                    pin_r = max(0.0012 if bust_only else 0.0018, min(0.0040, min_half_w * 0.45))

                    # Start strictly at/behind c_sub (never poking out the front!) and weld 5mm into core!
                    p_a = c_sub
                    p_b = loc_c + in_dir * 0.0050
                    if (p_b - p_a).dot(in_dir) > 0.0015:
                        _add_tapered_anchor_bridge(bm_d, p_a, p_b, pin_r, pin_r * 1.10, n_sides=10)

    _restore_solidify(char_col, saved_sol)

    # For 1:4 Portrait Bust: bisect & cap Outfit_Bodice cleanly at Z = 1.10 onto the classical plinth,
    # while leaving ALL Hair_* locks 100% un-sliced so every lock ends in a natural pointed anime tip!
    bust_cut_planes = (
        (Vector((0.0, 0.0, 1.10)), Vector((0.0, 0.0, 1.0))),
    )

    bm_merged = bmesh.new()
    tagged_part_bms: list[tuple[str, bmesh.types.BMesh]] = [("_core", bm_c) for bm_c in core_bms] + detail_bms
    for part_nm, bm_each in tagged_part_bms:
        if bust_only and not part_nm.startswith("Hair_"):
            for p_co, p_no in bust_cut_planes:
                _bisect_and_cap_solid(bm_each, plane_co=p_co, plane_no=p_no)
        if bm_each.faces:
            bm_each.to_mesh(tmp_mesh)
            bm_merged.from_mesh(tmp_mesh)
        bm_each.free()

    bpy.data.meshes.remove(tmp_mesh, do_unlink=True)

    if bust_only:
        bm_plinth = build_classical_bust_plinth_bmesh(bust_torso_xy, bust_back_hair_y)
        pl_mesh = bpy.data.meshes.new("_Tmp_BustPlinth")
        bm_plinth.to_mesh(pl_mesh)
        bm_merged.from_mesh(pl_mesh)
        bm_plinth.free()
        bpy.data.meshes.remove(pl_mesh, do_unlink=True)
    else:
        bm_base = build_ocean_wave_pedestal_bmesh(char_col, depsgraph)
        bs_mesh = bpy.data.meshes.new("_Tmp_OceanBase")
        bm_base.to_mesh(bs_mesh)
        bm_merged.from_mesh(bs_mesh)
        bm_base.free()
        bpy.data.meshes.remove(bs_mesh, do_unlink=True)

    return bm_merged


def build_voxel_fused_printable_object(
    name: str,
    bm_source: bmesh.types.BMesh,
    voxel_size: float,
    target_height_mm: float,
    target_max_tris: int = 1_850_000,
    smooth_factor: float = 0.22,
    smooth_iters: int = 1,
) -> tuple[bpy.types.Object, dict]:
    """Run OpenVDB Voxel Fusion + detail-preserving polish + QEM adaptive budget + float32 STL sanitizer."""
    t0 = time.time()
    mesh = bpy.data.meshes.new(name)
    bm_source.to_mesh(mesh)
    bm_source.free()

    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj

    remesh = obj.modifiers.new(name="PrintVoxelFusion", type="REMESH")
    remesh.mode = "VOXEL"
    remesh.voxel_size = voxel_size
    remesh.adaptivity = voxel_size * 0.18
    remesh.use_smooth_shade = True

    smooth = obj.modifiers.new(name="PrintSurfacePolish", type="SMOOTH")
    smooth.factor = smooth_factor
    smooth.iterations = smooth_iters

    depsgraph = bpy.context.evaluated_depsgraph_get()
    eo = obj.evaluated_get(depsgraph)
    fused_mesh = bpy.data.meshes.new_from_object(eo, preserve_all_data_layers=False, depsgraph=depsgraph)

    obj.modifiers.clear()
    old_mesh = obj.data
    obj.data = fused_mesh
    bpy.data.meshes.remove(old_mesh, do_unlink=True)

    # Estimate triangle count (each quad = 2 tris); use C++ Garland-Heckbert QEM Decimate
    # to collapse flat base/skirt coplanar quads while keeping 100% density on facial & hair ridges!
    est_tris = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
    if est_tris > target_max_tris:
        dec = obj.modifiers.new(name="PrintQEMOptimize", type="DECIMATE")
        dec.decimate_type = "COLLAPSE"
        dec.ratio = max(0.12, min(0.95, target_max_tris / float(est_tris)))
        dec.use_collapse_triangulate = True
        depsgraph = bpy.context.evaluated_depsgraph_get()
        eo2 = obj.evaluated_get(depsgraph)
        opt_mesh = bpy.data.meshes.new_from_object(eo2, preserve_all_data_layers=False, depsgraph=depsgraph)
        obj.modifiers.clear()
        prev_m = obj.data
        obj.data = opt_mesh
        bpy.data.meshes.remove(prev_m, do_unlink=True)

    stats = sanitize_and_scale_stl_bmesh(obj, target_height_mm=target_height_mm, label=name)
    dt = time.time() - t0
    print(f"[{name}] Voxel={voxel_size}m -> {stats['tris']:,} tris in {dt:.1f}s | {stats}")
    return obj, stats


# =============================================================================
# 6. COLLECTOR GARAGE-KIT CLAY STUDIO SHOWCASE RENDER (1600x1400)
# =============================================================================

def _auto_frame_camera_on_object(
    cam_obj: bpy.types.Object,
    target_obj: bpy.types.Object,
    res_x: int,
    res_y: int,
    lens_mm: float = 85.0,
    azim_deg: float = 0.0,
    elev_deg: float = 5.5,
    margin: float = 1.13,
) -> None:
    """Mathematically frame 100% of target_obj's world vertices inside (res_x, res_y) with zero clipping!"""
    cam_obj.data.lens = lens_mm
    # Keep HORIZONTAL sensor fit always so sensor_width (36mm) governs horizontal FOV at ALL aspect ratios!
    cam_obj.data.sensor_fit = "HORIZONTAL"
    sensor_w = cam_obj.data.sensor_width
    tan_half_h = (sensor_w * 0.5) / lens_mm
    tan_half_v = tan_half_h * (res_y / float(res_x))

    mat_w = target_obj.matrix_world
    verts_col = target_obj.data.vertices
    step = max(1, len(verts_col) // 50000)
    pts = [mat_w @ verts_col[i].co for i in range(0, len(verts_col), step)]
    xs = [p.x for p in pts]
    ys = [p.y for p in pts]
    zs = [p.z for p in pts]
    center = Vector((0.5 * (min(xs) + max(xs)), 0.5 * (min(ys) + max(ys)), 0.5 * (min(zs) + max(zs))))

    az = math.radians(azim_deg)
    el = math.radians(elev_deg)
    view_from_dir = Vector((math.sin(az) * math.cos(el), -math.cos(az) * math.cos(el), math.sin(el))).normalized()
    fwd = -view_from_dir
    right = fwd.cross(Vector((0.0, 0.0, 1.0))).normalized()
    up = right.cross(fwd).normalized()

    # Two-pass perspective framing: center projected 2D NDC bounds so top/bottom & left/right margins match!
    req_dist = 1.0
    for _pass in range(3):
        req_dist = 0.5
        for p in pts:
            rel = p - center
            u_r = abs(rel.dot(right))
            v_u = abs(rel.dot(up))
            w_f = rel.dot(view_from_dir)
            d_h = w_f + (u_r * margin) / max(1e-5, tan_half_h)
            d_v = w_f + (v_u * margin) / max(1e-5, tan_half_v)
            if d_h > req_dist:
                req_dist = d_h
            if d_v > req_dist:
                req_dist = d_v

        ndc_x = []
        ndc_y = []
        for p in pts:
            rel = p - center
            depth = max(0.2, req_dist - rel.dot(view_from_dir))
            ndc_x.append(rel.dot(right) / (depth * tan_half_h))
            ndc_y.append(rel.dot(up) / (depth * tan_half_v))
        cx_ndc = 0.5 * (min(ndc_x) + max(ndc_x))
        cy_ndc = 0.5 * (min(ndc_y) + max(ndc_y))
        center = center + right * (cx_ndc * req_dist * tan_half_h) + up * (cy_ndc * req_dist * tan_half_v)

    cam_pos = center + view_from_dir * req_dist
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = fwd.to_track_quat("-Z", "Y").to_euler()
    cam_obj.data.clip_start = 0.05
    cam_obj.data.clip_end = max(80.0, req_dist * 5.0)


def render_clay_garage_kit_showcase(
    stl_full_path: str,
    stl_bust_path: str,
    out_png_path: str,
) -> None:
    """Render a crisp 1600x1400 composite studio hobby-resin clay showcase directly from the exported STLs!"""
    os.makedirs(os.path.dirname(out_png_path), exist_ok=True)
    t0 = time.time()

    clay_scene = bpy.data.scenes.new("GarageKit_Clay_Studio")
    bpy.context.window.scene = clay_scene

    clay_scene.render.engine = "CYCLES"
    clay_scene.cycles.samples = 56
    clay_scene.cycles.use_denoising = True
    if hasattr(clay_scene.cycles, "denoiser"):
        try:
            clay_scene.cycles.denoiser = "OPENIMAGEDENOISE"
        except Exception:
            pass
    try:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.get_devices()
        for dev_type in ("METAL", "CUDA", "OPTIX"):
            try:
                prefs.compute_device_type = dev_type
                for d in prefs.devices:
                    d.use = True
                clay_scene.cycles.device = "GPU"
                break
            except Exception:
                continue
    except Exception:
        pass

    try:
        clay_scene.view_settings.view_transform = "AgX"
        clay_scene.view_settings.look = "AgX - Medium High Contrast"
    except Exception:
        clay_scene.view_settings.view_transform = "Standard"
        clay_scene.view_settings.look = "None"

    world = bpy.data.worlds.new("_ClayStudioWorld")
    clay_scene.world = world
    w_nt = world.node_tree
    w_bg = w_nt.nodes.get("Background")
    if w_bg is not None:
        w_bg.inputs[0].default_value = (0.16, 0.17, 0.195, 1.0)
        w_bg.inputs[1].default_value = 0.62

    # Warm Japanese Hobby-Resin / Prototype Primer Grey Matte PBR Material (ZERO color textures!)
    mat_clay = bpy.data.materials.new("_GarageKit_ResinGrey")
    nt = mat_clay.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    ao_n = nt.nodes.new("ShaderNodeAmbientOcclusion")
    ao_n.samples = 16
    ao_n.inputs["Distance"].default_value = 0.048
    geom_n = nt.nodes.new("ShaderNodeNewGeometry")
    ramp_pt = nt.nodes.new("ShaderNodeValToRGB")
    ramp_pt.color_ramp.elements[0].position = 0.43
    ramp_pt.color_ramp.elements[0].color = (0.48, 0.465, 0.448, 1.0)
    ramp_pt.color_ramp.elements[1].position = 0.57
    ramp_pt.color_ramp.elements[1].color = (0.79, 0.775, 0.755, 1.0)
    mix_ao = nt.nodes.new("ShaderNodeMix")
    mix_ao.data_type = "RGBA"
    mix_ao.blend_type = "MULTIPLY"
    mix_ao.inputs["Factor"].default_value = 0.46

    nt.links.new(geom_n.outputs["Pointiness"], ramp_pt.inputs["Fac"])
    nt.links.new(ramp_pt.outputs["Color"], mix_ao.inputs[6])
    nt.links.new(ao_n.outputs["Color"], mix_ao.inputs[7])
    nt.links.new(mix_ao.outputs[2], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = 0.44
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.44
    if "Subsurface Weight" in bsdf.inputs:
        bsdf.inputs["Subsurface Weight"].default_value = 0.05
    if "Subsurface Radius" in bsdf.inputs:
        bsdf.inputs["Subsurface Radius"].default_value = (0.010, 0.009, 0.008)
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])

    mat_bg = bpy.data.materials.new("_Studio_Backdrop")
    b_nt = mat_bg.node_tree
    b_nt.nodes.clear()
    b_out = b_nt.nodes.new("ShaderNodeOutputMaterial")
    b_bsdf = b_nt.nodes.new("ShaderNodeBsdfPrincipled")
    b_bsdf.inputs["Base Color"].default_value = (0.115, 0.125, 0.148, 1.0)
    b_bsdf.inputs["Roughness"].default_value = 0.80
    b_nt.links.new(b_bsdf.outputs["BSDF"], b_out.inputs["Surface"])

    bm_cyc = bmesh.new()
    n_cx = 32
    prof_yz = []
    for k in range(32):
        tk = k / 31.0
        if tk < 0.45:
            u = tk / 0.45
            prof_yz.append((-10.0 + 11.8 * u, 0.0))
        elif tk < 0.70:
            ang = ((tk - 0.45) / 0.25) * (math.pi * 0.5)
            prof_yz.append((1.8 + 2.6 * math.sin(ang), 2.6 * (1.0 - math.cos(ang))))
        else:
            u = (tk - 0.70) / 0.30
            prof_yz.append((4.4, 2.6 + 15.0 * u))
    cyc_rings = []
    for py_c, pz_c in prof_yz:
        cyc_rings.append([bm_cyc.verts.new(Vector((-18.0 + 36.0 * (i / (n_cx - 1)), py_c, pz_c))) for i in range(n_cx)])
    for j in range(len(cyc_rings) - 1):
        for i in range(n_cx - 1):
            f = bm_cyc.faces.new((cyc_rings[j][i], cyc_rings[j][i + 1], cyc_rings[j + 1][i + 1], cyc_rings[j + 1][i]))
            f.smooth = True
    bmesh.ops.recalc_face_normals(bm_cyc, faces=bm_cyc.faces)
    cyc_mesh = bpy.data.meshes.new("_CycloramaMesh")
    bm_cyc.to_mesh(cyc_mesh)
    bm_cyc.free()
    cyc_obj = bpy.data.objects.new("_Cyclorama", cyc_mesh)
    cyc_obj.data.materials.append(mat_bg)
    clay_scene.collection.objects.link(cyc_obj)

    def add_area_light(lname: str, pos: Vector, target: Vector, energy: float, size: float, color: tuple) -> bpy.types.Object:
        ld = bpy.data.lights.new(lname, type="AREA")
        ld.energy = energy
        ld.size = size
        ld.color = color
        lo = bpy.data.objects.new(lname, ld)
        lo.location = pos
        lo.rotation_euler = (target - pos).normalized().to_track_quat("-Z", "Y").to_euler()
        clay_scene.collection.objects.link(lo)
        return lo

    # Balanced 4-point prototype sculptor lighting (raking 3/4 key + eye-level beauty bounce + dual rim!)
    lights = [
        add_area_light("_Clay_Key", Vector((-2.65, -3.45, 2.55)), Vector((0.0, 0.0, 1.20)), 142.0, 2.10, (1.0, 0.98, 0.955)),
        add_area_light("_Clay_BeautyBounce", Vector((0.25, -4.10, 1.15)), Vector((0.0, 0.0, 1.35)), 34.0, 2.40, (0.97, 0.98, 1.0)),
        add_area_light("_Clay_Fill", Vector((3.05, -2.75, 1.85)), Vector((0.0, 0.0, 1.10)), 44.0, 2.60, (0.87, 0.93, 1.0)),
        add_area_light("_Clay_RimL", Vector((-2.25, 2.55, 2.75)), Vector((0.0, 0.0, 1.30)), 96.0, 1.55, (0.92, 0.96, 1.0)),
        add_area_light("_Clay_RimR", Vector((2.15, 2.35, 2.55)), Vector((0.0, 0.0, 1.30)), 80.0, 1.55, (0.95, 0.97, 1.0)),
    ]

    cam_d = bpy.data.cameras.new("_ClayCam")
    cam_o = bpy.data.objects.new("_ClayCam", cam_d)
    clay_scene.collection.objects.link(cam_o)
    clay_scene.camera = cam_o

    def import_stl_for_clay(stl_p: str, scale_u: float) -> bpy.types.Object:
        bpy.ops.object.select_all(action="DESELECT")
        bpy.ops.wm.stl_import(filepath=stl_p, global_scale=scale_u, use_scene_unit=False, forward_axis="Y", up_axis="Z")
        sobj = bpy.context.selected_objects[0]
        sobj.data.materials.clear()
        sobj.data.materials.append(mat_clay)
        for poly in sobj.data.polygons:
            poly.use_smooth = True
        return sobj

    tmp_left = os.path.join(os.path.dirname(out_png_path), "_tmp_clay_left.png")
    tmp_right = os.path.join(os.path.dirname(out_png_path), "_tmp_clay_right.png")

    # Left Panel (760 x 1400): Full 240mm 1:7 Figure + Sculpted Ocean-Wave Base (100% unclipped!)
    # Right Panel (840 x 1400): Large Museum Close-Up of 120mm 1:4 Portrait Bust on Classical Plinth!
    w_l, w_r, h_all = 760, 840, 1400
    fig_obj = import_stl_for_clay(stl_full_path, scale_u=0.01)
    bpy.context.view_layer.update()

    clay_scene.render.resolution_x = w_l
    clay_scene.render.resolution_y = h_all
    clay_scene.render.image_settings.file_format = "PNG"
    clay_scene.render.image_settings.color_mode = "RGBA"
    _auto_frame_camera_on_object(cam_o, fig_obj, w_l, h_all, lens_mm=84.0, azim_deg=-6.0, elev_deg=5.0, margin=1.09)
    clay_scene.render.filepath = tmp_left
    bpy.ops.render.render(write_still=True)

    fig_obj.hide_render = True

    bust_obj = import_stl_for_clay(stl_bust_path, scale_u=0.018)
    bpy.context.view_layer.update()

    clay_scene.render.resolution_x = w_r
    clay_scene.render.resolution_y = h_all
    _auto_frame_camera_on_object(cam_o, bust_obj, w_r, h_all, lens_mm=90.0, azim_deg=5.0, elev_deg=3.5, margin=1.08)
    clay_scene.render.filepath = tmp_right
    bpy.ops.render.render(write_still=True)

    # Composite Left (840x1400) + Right (760x1400) -> 1600x1400 Collector Showcase Sheet!
    img_l = bpy.data.images.load(tmp_left)
    img_r = bpy.data.images.load(tmp_right)
    w_tot = w_l + w_r

    px_l = list(img_l.pixels[:])
    px_r = list(img_r.pixels[:])
    comp_px = [0.0] * (w_tot * h_all * 4)

    for row in range(h_all):
        src_l = row * w_l * 4
        dst_l = row * w_tot * 4
        comp_px[dst_l : dst_l + w_l * 4] = px_l[src_l : src_l + w_l * 4]

        src_r = row * w_r * 4
        dst_r = (row * w_tot + w_l) * 4
        comp_px[dst_r : dst_r + w_r * 4] = px_r[src_r : src_r + w_r * 4]

        for dx_div in (-1, 0):
            d_idx = (row * w_tot + (w_l + dx_div)) * 4
            comp_px[d_idx : d_idx + 4] = [0.25, 0.27, 0.31, 1.0]

    comp_img = bpy.data.images.new("_ClayShowcaseComposite", width=w_tot, height=h_all, alpha=True)
    comp_img.pixels[:] = comp_px
    comp_img.filepath_raw = out_png_path
    comp_img.file_format = "PNG"
    comp_img.save()

    for tp in (tmp_left, tmp_right):
        if os.path.exists(tp):
            os.remove(tp)

    for im in (img_l, img_r, comp_img):
        bpy.data.images.remove(im, do_unlink=True)
    for o in [fig_obj, bust_obj, cyc_obj, cam_o] + lights:
        d = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if isinstance(d, bpy.types.Mesh):
            bpy.data.meshes.remove(d, do_unlink=True)
    bpy.data.scenes.remove(clay_scene, do_unlink=True)
    bpy.data.worlds.remove(world, do_unlink=True)
    bpy.data.materials.remove(mat_clay, do_unlink=True)
    bpy.data.materials.remove(mat_bg, do_unlink=True)

    print(f"[Clay Studio Showcase] Saved 1600x1400 render -> {out_png_path} ({time.time() - t0:.1f}s)")


# =============================================================================
# 7. MAIN CLI ENTRYPOINT
# =============================================================================

def _resolve_output_dir() -> str:
    env_dir = os.environ.get("WHALE_PRINT_OUT_DIR", "").strip()
    if env_dir:
        return os.path.abspath(env_dir)
    if "--" in sys.argv:
        extra = sys.argv[sys.argv.index("--") + 1 :]
        if "--out-dir" in extra:
            idx = extra.index("--out-dir")
            if idx + 1 < len(extra):
                return os.path.abspath(extra[idx + 1])
    return os.path.join(SCRIPT_DIR, "output")


def main() -> None:
    t_start = time.time()
    out_dir = _resolve_output_dir()
    renders_dir = os.path.join(out_dir, "renders")
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(renders_dir, exist_ok=True)

    stl_full_path = os.path.join(out_dir, "whale_maid_3dprint_240mm.stl")
    stl_bust_path = os.path.join(out_dir, "whale_maid_bust_3dprint_120mm.stl")
    clay_render_path = os.path.join(renders_dir, "11_3dprint_clay_figure.png")

    char_col = bpy.data.collections.get("WhaleMaid_Character")
    if char_col is None:
        raise RuntimeError("Collection 'WhaleMaid_Character' not found in blend file!")

    print("=" * 78)
    print("[1/3] Building 1:7 Collector Full Figure (240.0 mm) + Ocean-Wave Pedestal...")
    print("=" * 78)
    bm_full = _assemble_prepared_character_bmesh(char_col, bust_only=False)
    full_obj, _ = build_voxel_fused_printable_object(
        name="WhaleMaid_PrintFigure_240mm",
        bm_source=bm_full,
        voxel_size=0.00160,
        target_height_mm=240.0,
        target_max_tris=1_850_000,
        smooth_factor=0.22,
        smooth_iters=1,
    )
    export_and_audit_stl(full_obj, stl_full_path, expected_h_mm=240.0)
    full_mesh = full_obj.data
    bpy.data.objects.remove(full_obj, do_unlink=True)
    bpy.data.meshes.remove(full_mesh, do_unlink=True)

    print("=" * 78)
    print("[2/3] Building 1:4 Collector Portrait Bust (120.0 mm) + Classical Plinth...")
    print("=" * 78)
    bm_bust = _assemble_prepared_character_bmesh(char_col, bust_only=True)
    bust_obj, _ = build_voxel_fused_printable_object(
        name="WhaleMaid_PrintBust_120mm",
        bm_source=bm_bust,
        voxel_size=0.00090,
        target_height_mm=120.0,
        target_max_tris=1_450_000,
        smooth_factor=0.20,
        smooth_iters=1,
    )
    export_and_audit_stl(bust_obj, stl_bust_path, expected_h_mm=120.0)
    bust_mesh = bust_obj.data
    bpy.data.objects.remove(bust_obj, do_unlink=True)
    bpy.data.meshes.remove(bust_mesh, do_unlink=True)

    print("=" * 78)
    print("[3/3] Rendering 1600x1400 Hobby-Resin Clay Showcase (11_3dprint_clay_figure.png)...")
    print("=" * 78)
    render_clay_garage_kit_showcase(stl_full_path, stl_bust_path, clay_render_path)

    print("=" * 78)
    print(f"ALL 3D-PRINT DELIVERABLES VERIFIED & EXPORTED CLEANLY in {time.time() - t_start:.1f}s!")
    print(f"  Full Figure STL : {stl_full_path}")
    print(f"  1:4 Bust STL    : {stl_bust_path}")
    print(f"  Clay Showcase   : {clay_render_path}")
    print("=" * 78)


if __name__ == "__main__":
    main()
