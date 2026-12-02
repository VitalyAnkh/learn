"""Master build, ~211-bone AAA rigging, 7-action animation, 10-view rendering, and glTF/Blend export script."""

from __future__ import annotations
import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Euler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

import textures_gen
import materials
import head_and_face
import hair
import body_and_outfit
import rig_and_pose


def setup_scene_and_lighting() -> tuple[bpy.types.Collection, bpy.types.Collection, bpy.types.Object]:
    """Configure Blender 5.2 EEVEE anime studio lighting, color management, and collections."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.view_settings.view_transform = "Standard"
    scene.view_settings.look = "None"
    scene.render.film_transparent = False
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 32

    # Pure crisp studio white-lavender illustration background matching reference image
    world = bpy.data.worlds.new("AnimeStudioWorld")
    scene.world = world
    nt = world.node_tree
    bg = nt.nodes.get("Background")
    if bg is not None:
        bg.inputs[0].default_value = (0.985, 0.986, 0.992, 1.0)
        bg.inputs[1].default_value = 1.0

    char_col = bpy.data.collections.new("WhaleMaid_Character")
    studio_col = bpy.data.collections.new("Studio_Lights_Cameras")
    scene.collection.children.link(char_col)
    scene.collection.children.link(studio_col)

    # Key Sun Light (upper front-left -> crisp anime cel-shading shadows!)
    key_data = bpy.data.lights.new("Key_Sun", type="SUN")
    key_data.energy = 2.85
    key_data.color = (1.0, 0.985, 0.975)
    key_data.angle = math.radians(4.0)
    key_obj = bpy.data.objects.new("Key_Sun", key_data)
    key_obj.rotation_euler = Euler((math.radians(52.0), math.radians(-10.0), math.radians(-26.0)), "XYZ")
    studio_col.objects.link(key_obj)

    # Soft Fill Sun (gentle cool fill from front-right so dark navy folds stay readable)
    fill_data = bpy.data.lights.new("Fill_Sun", type="SUN")
    fill_data.energy = 0.65
    fill_data.color = (0.90, 0.95, 1.0)
    fill_obj = bpy.data.objects.new("Fill_Sun", fill_data)
    fill_obj.rotation_euler = Euler((math.radians(68.0), math.radians(8.0), math.radians(38.0)), "XYZ")
    studio_col.objects.link(fill_obj)

    # Back Rim Light (enhances silhouette separation on blue hair & whale tail)
    rim_data = bpy.data.lights.new("Rim_Sun", type="SUN")
    rim_data.energy = 1.10
    rim_data.color = (0.88, 0.96, 1.0)
    rim_obj = bpy.data.objects.new("Rim_Sun", rim_data)
    rim_obj.rotation_euler = Euler((math.radians(-48.0), math.radians(12.0), math.radians(155.0)), "XYZ")
    studio_col.objects.link(rim_obj)

    # Main Camera
    cam_data = bpy.data.cameras.new("Render_Camera")
    cam_data.lens = 73.0
    cam_obj = bpy.data.objects.new("Render_Camera", cam_data)
    studio_col.objects.link(cam_obj)
    scene.camera = cam_obj

    return char_col, studio_col, cam_obj


def _aim_camera_at(cam_obj: bpy.types.Object, cam_pos: Vector, target: Vector, lens: float = 73.0) -> None:
    cam_obj.data.lens = lens
    cam_obj.location = cam_pos
    direction = (target - cam_pos).normalized()
    cam_obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _create_temp_rig_xray_overlay(arm_obj: bpy.types.Object, studio_col: bpy.types.Collection) -> bpy.types.Object:
    """Build a crisp color-coded 3D bone-octahedron overlay mesh (emerald=deform, amber=control/twist/pinch)."""
    bpy.context.view_layer.update()
    bm = bmesh.new()

    for pb in arm_obj.pose.bones:
        h = arm_obj.matrix_world @ pb.head
        t = arm_obj.matrix_world @ pb.tail
        vec = t - h
        length = vec.length
        if length < 1e-4:
            continue
        ax_y = vec.normalized()
        ref = Vector((0.0, 1.0, 0.0)) if abs(ax_y.y) < 0.9 else Vector((1.0, 0.0, 0.0))
        ax_x = ax_y.cross(ref).normalized()
        ax_z = ax_x.cross(ax_y).normalized()

        is_ctrl_or_twist = (not pb.bone.use_deform) or ("_twist" in pb.name) or ("pinch" in pb.name)
        mat_idx = 1 if is_ctrl_or_twist else 0

        rad = min(0.0064, max(0.0015, length * 0.078))
        mid = h + ax_y * (length * 0.22)
        vh = bm.verts.new(h)
        vt = bm.verts.new(t)
        v_ring = [
            bm.verts.new(mid + ax_x * rad),
            bm.verts.new(mid + ax_z * rad),
            bm.verts.new(mid - ax_x * rad),
            bm.verts.new(mid - ax_z * rad),
        ]
        for i in range(4):
            inext = (i + 1) % 4
            f1 = bm.faces.new((vh, v_ring[inext], v_ring[i]))
            f2 = bm.faces.new((v_ring[i], v_ring[inext], vt))
            f1.material_index = mat_idx
            f2.material_index = mat_idx

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("_Temp_Rig_Preview_Mesh")
    bm.to_mesh(mesh)
    bm.free()

    def _make_emis_mat(mname: str, rgba: tuple[float, float, float, float]) -> bpy.types.Material:
        mat = bpy.data.materials.new(mname)
        nt = mat.node_tree
        nt.nodes.clear()
        out = nt.nodes.new("ShaderNodeOutputMaterial")
        emis = nt.nodes.new("ShaderNodeEmission")
        emis.inputs["Color"].default_value = rgba
        emis.inputs["Strength"].default_value = 1.15
        nt.links.new(emis.outputs["Emission"], out.inputs["Surface"])
        return mat

    mat_def = _make_emis_mat("_Temp_Bone_Deform_Mat", (0.04, 0.86, 0.56, 1.0))
    mat_ctl = _make_emis_mat("_Temp_Bone_Ctrl_Mat", (1.00, 0.68, 0.12, 1.0))

    obj = bpy.data.objects.new("_Temp_Rig_Preview", mesh)
    obj.data.materials.append(mat_def)
    obj.data.materials.append(mat_ctl)
    studio_col.objects.link(obj)
    return obj


def render_verification_suite(
    arm_obj: bpy.types.Object,
    char_col: bpy.types.Collection,
    studio_col: bpy.types.Collection,
    cam_obj: bpy.types.Object,
    renders_dir: str,
) -> None:
    """Render full 10-sheet multi-angle & 7-action verification suite for visual QA."""
    _ = char_col
    os.makedirs(renders_dir, exist_ok=True)
    scene = bpy.context.scene

    # 1. Photo Pose (Frame 10) — Front Full-Body (100% matching reference illustration!)
    scene.frame_set(10)
    bpy.context.view_layer.update()

    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1600
    front_cam_pos = Vector((0.035, -3.96, 0.84))
    front_target = Vector((0.035, 0.0, 0.835))
    _aim_camera_at(cam_obj, front_cam_pos, front_target, lens=67.5)
    scene.render.filepath = os.path.join(renders_dir, "01_photo_pose_front.png")
    bpy.ops.render.render(write_still=True)

    # 2. Photo Pose (Frame 10) — 3/4 View (viewer's front-left)
    ang = math.radians(32.0)
    _aim_camera_at(
        cam_obj,
        Vector((-3.96 * math.sin(ang), -3.96 * math.cos(ang), 0.92)),
        Vector((0.02, 0.0, 0.83)),
        lens=67.0,
    )
    scene.render.filepath = os.path.join(renders_dir, "02_photo_pose_3quarter.png")
    bpy.ops.render.render(write_still=True)

    # 3. Photo Pose (Frame 10) — Back-3/4 View
    ang_b = math.radians(152.0)
    _aim_camera_at(
        cam_obj,
        Vector((4.08 * math.sin(ang_b), -4.08 * math.cos(ang_b), 0.94)),
        Vector((-0.03, 0.0, 0.83)),
        lens=62.5,
    )
    scene.render.filepath = os.path.join(renders_dir, "03_photo_pose_back.png")
    bpy.ops.render.render(write_still=True)

    # 4. Portrait Close-up (Frame 10 — Face, 3D Eyes, Smile, Headdress, Collar Brooch & Raised Right Hand!)
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1080
    _aim_camera_at(cam_obj, Vector((0.00, -2.12, 1.395)), Vector((0.00, 0.0, 1.370)), lens=75.0)
    scene.render.filepath = os.path.join(renders_dir, "04_portrait_closeup.png")
    bpy.ops.render.render(write_still=True)

    # 5. Rig Armature Bone Verification Render (Frame 10 — Perspective-Matched ~211-Bone X-Ray!)
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1600
    rig_vis = _create_temp_rig_xray_overlay(arm_obj, studio_col)
    _aim_camera_at(cam_obj, front_cam_pos, front_target, lens=67.5)
    t_pull = 0.24
    for v in rig_vis.data.vertices:
        v.co = v.co.lerp(front_cam_pos, t_pull)
    rig_vis.data.update()

    scene.render.filepath = os.path.join(renders_dir, "06_rig_armature_xray.png")
    bpy.ops.render.render(write_still=True)

    # Clean up temporary rig preview mesh & materials completely!
    tmp_mesh = rig_vis.data
    tmp_mats = [m for m in tmp_mesh.materials if m is not None]
    bpy.data.objects.remove(rig_vis, do_unlink=True)
    bpy.data.meshes.remove(tmp_mesh, do_unlink=True)
    for tm in tmp_mats:
        bpy.data.materials.remove(tm, do_unlink=True)

    # 6. Symmetric Rest A-Pose (Frame 1) Verification Render
    scene.frame_set(1)
    bpy.context.view_layer.update()
    _aim_camera_at(cam_obj, Vector((0.0, -3.88, 0.86)), Vector((0.0, 0.0, 0.84)), lens=72.0)
    scene.render.filepath = os.path.join(renders_dir, "05_rest_apose_front.png")
    bpy.ops.render.render(write_still=True)

    # 7. Playful Maid Curtsy Greeting + Wink & Cat-Smile (Frame 20)
    scene.frame_set(20)
    bpy.context.view_layer.update()
    _aim_camera_at(cam_obj, Vector((-0.22, -4.16, 0.83)), Vector((0.0, 0.0, 0.78)), lens=67.0)
    scene.render.filepath = os.path.join(renders_dir, "07_pose_curtsy_wink.png")
    bpy.ops.render.render(write_still=True)

    # 8. Dynamic Airborne Ocean Leap / Twirl Action Pose (Frame 30)
    scene.frame_set(30)
    bpy.context.view_layer.update()
    _aim_camera_at(cam_obj, Vector((-1.62, -4.25, 0.68)), Vector((0.0, 0.0, 1.04)), lens=58.0)
    scene.render.filepath = os.path.join(renders_dir, "08_pose_dynamic_action.png")
    bpy.ops.render.render(write_still=True)

    # 9. Graceful Ocean Mermaid Side-Sit (>115 deg hip & knee flexion + Happy `^ ^` Eyes, Frame 40)
    scene.frame_set(40)
    bpy.context.view_layer.update()
    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1500
    _aim_camera_at(cam_obj, Vector((-0.68, -3.72, 0.88)), Vector((-0.02, 0.0, 0.54)), lens=56.0)
    scene.render.filepath = os.path.join(renders_dir, "09_pose_mermaid_sit.png")
    bpy.ops.render.render(write_still=True)

    # 10. Cheerful Idol Double-Wave / Starry-Eyed Greeting (Frame 50)
    scene.frame_set(50)
    bpy.context.view_layer.update()
    scene.render.resolution_x = 1080
    scene.render.resolution_y = 1600
    _aim_camera_at(cam_obj, Vector((0.16, -4.12, 0.90)), Vector((0.02, 0.0, 0.88)), lens=64.0)
    scene.render.filepath = os.path.join(renders_dir, "10_pose_cheerful_wave.png")
    bpy.ops.render.render(write_still=True)

    # ALWAYS restore Frame 10 (Illustration Photo Pose + Default Happy Open Expression!) before save/export!
    scene.frame_set(10)
    bpy.context.view_layer.update()
    _aim_camera_at(cam_obj, front_cam_pos, front_target, lens=67.5)


def _audit_rig_and_meshes_at_frame10(arm_obj: bpy.types.Object, char_col: bpy.types.Collection) -> None:
    """Verify ~211-bone count, zero unweighted vertices, modifier order, QUATERNION bones, and 0.0 shape keys @ F1/F10."""
    scene = bpy.context.scene
    meshes = [o for o in char_col.objects if o.type == "MESH"]

    scene.frame_set(1)
    bpy.context.view_layer.update()
    nonzero_sk_f1 = [
        (o.name, sk.name, sk.value)
        for o in meshes
        if o.data.shape_keys
        for sk in o.data.shape_keys.key_blocks
        if sk.name != "Basis" and abs(sk.value) > 1e-5
    ]

    scene.frame_set(10)
    bpy.context.view_layer.update()

    n_total = len(arm_obj.data.bones)
    n_deform = sum(1 for b in arm_obj.data.bones if b.use_deform)
    n_ctrl = n_total - n_deform
    non_quat = [pb.name for pb in arm_obj.pose.bones if pb.rotation_mode != "QUATERNION"]

    bad_mod = []
    bad_cs_order = []
    unweighted_total = 0
    nonzero_sk = []

    for o in meshes:
        if not o.modifiers or o.modifiers[0].type != "ARMATURE":
            bad_mod.append(o.name)
        mod_types = [m.type for m in o.modifiers]
        if "CORRECTIVE_SMOOTH" in mod_types:
            cs_i = mod_types.index("CORRECTIVE_SMOOTH")
            for later_t in ("SUBSURF", "SOLIDIFY"):
                if later_t in mod_types and mod_types.index(later_t) < cs_i:
                    bad_cs_order.append(o.name)
                    break
        for v in o.data.vertices:
            if sum(g.weight for g in v.groups) < 1e-4:
                unweighted_total += 1
        if o.data.shape_keys:
            for sk in o.data.shape_keys.key_blocks:
                if sk.name != "Basis" and abs(sk.value) > 1e-5:
                    nonzero_sk.append((o.name, sk.name, sk.value))

    pb_hr = arm_obj.pose.bones["hand.R"]
    hr_mid = arm_obj.matrix_world @ ((pb_hr.head + pb_hr.tail) * 0.5)
    pb_hl = arm_obj.pose.bones["hand.L"]
    hl_mid = arm_obj.matrix_world @ ((pb_hl.head + pb_hl.tail) * 0.5)
    print(
        f"[Rig Audit @ Frame {scene.frame_current}] Bones: {n_total} (deform={n_deform}, control={n_ctrl}) | "
        f"Meshes: {len(meshes)} | Non-Quat: {len(non_quat)} | BadArmMod: {len(bad_mod)} | "
        f"BadCSOrder: {len(bad_cs_order)} | UnweightedVerts: {unweighted_total} | "
        f"NonZeroSK@F1: {len(nonzero_sk_f1)} | NonZeroSK@F10: {len(nonzero_sk)} | "
        f"hand.R=({hr_mid.x:.3f},{hr_mid.y:.3f},{hr_mid.z:.3f}) | hand.L=({hl_mid.x:.3f},{hl_mid.y:.3f},{hl_mid.z:.3f})"
    )
    if not (205 <= n_total <= 220) or non_quat or bad_mod or bad_cs_order or unweighted_total > 0 or nonzero_sk or nonzero_sk_f1:
        raise RuntimeError(
            f"Rig audit failed: n_total={n_total}, non_quat={non_quat}, bad_mod={bad_mod}, "
            f"bad_cs_order={bad_cs_order}, unweighted={unweighted_total}, nonzero_sk={nonzero_sk}, f1={nonzero_sk_f1}"
        )


def main() -> None:
    out_dir = os.path.join(SCRIPT_DIR, "output")
    tex_dir = os.path.join(out_dir, "textures")
    renders_dir = os.path.join(out_dir, "renders")
    os.makedirs(out_dir, exist_ok=True)

    print("[1/6] Setting up Anime Studio Scene...")
    char_col, studio_col, cam_obj = setup_scene_and_lighting()

    print("[2/6] Generating High-Resolution Procedural Textures & Shaders...")
    textures = textures_gen.generate_all_textures(tex_dir)
    mats = materials.build_material_library(textures)

    print("[3/6] Sculpting Head, Face, Eyes, Mouth, Whale Ear-Fins & Maid Headdress...")
    head_obj = head_and_face.build_head_mesh(mats, char_col)
    head_and_face.build_anime_eyes_and_brows(head_obj, mats, char_col)
    head_and_face.build_happy_anime_mouth(head_obj, mats, char_col)
    head_and_face.build_whale_ear_fins(mats, char_col)
    head_and_face.build_maid_headdress_and_side_bow(mats, char_col)

    print("[4/6] Sculpting Multi-Layered Wavy Anime Hair & Ahoge...")
    hair.build_all_hair(mats, char_col)

    print("[5/6] Sculpting Anatomical Body, 5-Finger Hands, Maid Outfit, Shoes & Whale Tail...")
    body_and_outfit.build_all_body_and_outfit(mats, char_col)

    print("[6/6] Building ~211-Bone Hyper-Flexible AAA Armature Rig, Twist/Pinch Skinning & 7 Showcase Actions...")
    arm_obj, _ = rig_and_pose.build_rig_and_skin_all(char_col)
    arm_obj.show_in_front = True
    rig_and_pose.apply_showcase_poses_and_expressions(arm_obj, char_col)

    print(f"Total rigged bones: {len(arm_obj.data.bones)}")
    print(f"Total character mesh objects: {sum(1 for o in char_col.objects if o.type == 'MESH')}")

    # Render all 10 high-res verification views (Frames 1, 10, 20, 30, 40, 50)
    print("Rendering 10 high-res multi-angle & 7-action verification views...")
    render_verification_suite(arm_obj, char_col, studio_col, cam_obj, renders_dir)

    # Audit Frame 10 state strictly before saving .blend & exporting .glb
    _audit_rig_and_meshes_at_frame10(arm_obj, char_col)

    # Pack all external resources and save native Blender 5.2 file
    blend_path = os.path.join(out_dir, "whale_maid.blend")
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=blend_path)
    print("Saved native Blender file:", blend_path)

    # Export glTF 2.0 (.glb) in posed state for instant 3D viewer / game engine use
    glb_path = os.path.join(out_dir, "whale_maid_posed.glb")
    bpy.ops.export_scene.gltf(
        filepath=glb_path,
        export_format="GLB",
        export_apply=False,
        export_yup=True,
        export_skins=True,
        export_morph=True,
    )
    print("Exported rigged GLB:", glb_path)


if __name__ == "__main__":
    main()
