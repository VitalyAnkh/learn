"""AAA Anime Cel-PBR Hybrid Material System (Genshin / HSR style) + glTF 2.0 compatibility for Blender 5.2."""

from __future__ import annotations
import bpy


def hex_to_rgba(hex_str: str, alpha: float = 1.0) -> tuple[float, float, float, float]:
    """Convert sRGB hex string (#RRGGBB) to Blender linear RGBA."""
    hex_str = hex_str.lstrip("#")
    sr = int(hex_str[0:2], 16) / 255.0
    sg = int(hex_str[2:4], 16) / 255.0
    sb = int(hex_str[4:6], 16) / 255.0

    def to_lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return (to_lin(sr), to_lin(sg), to_lin(sb), alpha)


def create_outline_material(name: str, hex_color: str) -> bpy.types.Material:
    """Create an unlit backface-culled anime ink outline material for Solidify inverted hulls."""
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)
    mat.use_backface_culling = True
    if hasattr(mat, "use_backface_culling_shadow"):
        mat.use_backface_culling_shadow = True

    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emis = nt.nodes.new("ShaderNodeEmission")
    emis.inputs["Color"].default_value = hex_to_rgba(hex_color)
    emis.inputs["Strength"].default_value = 1.0
    nt.links.new(emis.outputs["Emission"], out.inputs["Surface"])
    return mat


def _build_normal_branch(
    nt: bpy.types.NodeTree,
    tex_coord_uv,
    normal_image: bpy.types.Image,
    normal_strength: float = 0.25,
    normal_uv_scale: tuple[float, float] = (1.0, 1.0),
    loc_x: float = -780.0,
    loc_y: float = -360.0,
):
    """Create a UV-scaled tangent-space NormalMap node branch and return its Normal socket."""
    vec_out = tex_coord_uv
    if abs(normal_uv_scale[0] - 1.0) > 1e-4 or abs(normal_uv_scale[1] - 1.0) > 1e-4:
        mapping = nt.nodes.new("ShaderNodeMapping")
        mapping.location = (loc_x, loc_y)
        mapping.inputs["Scale"].default_value = (normal_uv_scale[0], normal_uv_scale[1], 1.0)
        nt.links.new(tex_coord_uv, mapping.inputs["Vector"])
        vec_out = mapping.outputs["Vector"]

    norm_tex = nt.nodes.new("ShaderNodeTexImage")
    norm_tex.location = (loc_x + 190, loc_y)
    norm_tex.image = normal_image
    norm_tex.extension = "REPEAT"
    nt.links.new(vec_out, norm_tex.inputs["Vector"])

    norm_map = nt.nodes.new("ShaderNodeNormalMap")
    norm_map.location = (loc_x + 460, loc_y)
    norm_map.space = "TANGENT"
    norm_map.inputs["Strength"].default_value = normal_strength
    nt.links.new(norm_tex.outputs["Color"], norm_map.inputs["Color"])
    return norm_map.outputs["Normal"]


def create_anime_material(
    name: str,
    lit_hex: str = "#FFFFFF",
    shadow_tint_hex: str = "#B8C4E0",
    rim_hex: str = "#FFFFFF",
    rim_strength: float = 0.12,
    roughness: float = 0.78,
    metallic: float = 0.0,
    specular: float = 0.15,
    image: bpy.types.Image | None = None,
    shadow_threshold: float = 0.36,
    shadow_softness: float = 0.06,
    unlit_boost: float = 0.86,
    normal_image: bpy.types.Image | None = None,
    normal_strength: float = 0.20,
    normal_uv_scale: tuple[float, float] = (1.0, 1.0),
    mid_tint_hex: str | None = None,
    sheen_hex: str | None = None,
    sheen_strength: float = 0.0,
    spec_hex: str = "#FFFFFF",
    spec_strength: float = 0.0,
    spec_roughness: float = 0.12,
    cel_exposure: float = 1.0,
    key_cel_mix: float = 0.0,
) -> bpy.types.Material:
    """Create a AAA Genshin/HSR cel-shaded + PBR hybrid material that also exports cleanly to glTF."""
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)

    nt = mat.node_tree
    nt.nodes.clear()

    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (960, 0)

    tex_coord = None
    if image is not None or normal_image is not None:
        tex_coord = nt.nodes.new("ShaderNodeTexCoord")
        tex_coord.location = (-1040, 120)

    # Base color source (either UV texture or solid RGB)
    if image is not None:
        base_node = nt.nodes.new("ShaderNodeTexImage")
        base_node.image = image
        base_node.extension = "EXTEND" if "eye" in name.lower() else "REPEAT"
        base_node.location = (-740, 220)
        nt.links.new(tex_coord.outputs["UV"], base_node.inputs["Vector"])
        base_out = base_node.outputs["Color"]
    else:
        base_node = nt.nodes.new("ShaderNodeRGB")
        base_node.outputs[0].default_value = hex_to_rgba(lit_hex)
        base_node.location = (-740, 220)
        base_out = base_node.outputs[0]

    # Optional Tangent-Space Normal Map (micro-weave fabric / surface relief)
    norm_out = None
    if normal_image is not None and tex_coord is not None:
        norm_out = _build_normal_branch(
            nt,
            tex_coord.outputs["UV"],
            normal_image=normal_image,
            normal_strength=normal_strength,
            normal_uv_scale=normal_uv_scale,
            loc_x=-860.0,
            loc_y=-420.0,
        )

    # Parallel Principled BSDF (keeps glTF 2.0 exporter 100% happy with Base Color + Normal + Roughness + Metallic)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (420, -240)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Specular IOR Level"].default_value = specular
    nt.links.new(base_out, bsdf.inputs["Base Color"])
    if norm_out is not None:
        nt.links.new(norm_out, bsdf.inputs["Normal"])

    # Cel-shading lighting detector via Diffuse -> ShaderToRGB -> ColorRamp
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.location = (-580, -140)
    diff.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)
    if norm_out is not None:
        nt.links.new(norm_out, diff.inputs["Normal"])

    s2rgb = nt.nodes.new("ShaderNodeShaderToRGB")
    s2rgb.location = (-380, -140)
    nt.links.new(diff.outputs["BSDF"], s2rgb.inputs["Shader"])

    cel_fac_out = s2rgb.outputs["Color"]
    if abs(cel_exposure - 1.0) > 1e-4 or key_cel_mix > 1e-4:
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        bw.location = (-320, -240)
        nt.links.new(s2rgb.outputs["Color"], bw.inputs["Color"])

        exp_mul = nt.nodes.new("ShaderNodeMath")
        exp_mul.operation = "MULTIPLY"
        exp_mul.location = (-240, -240)
        nt.links.new(bw.outputs["Val"], exp_mul.inputs[0])
        exp_mul.inputs[1].default_value = cel_exposure
        cel_fac_out = exp_mul.outputs["Value"]

        if key_cel_mix > 1e-4:
            k_geom = nt.nodes.new("ShaderNodeNewGeometry")
            k_geom.location = (-580, -300)
            k_nrm = norm_out if norm_out is not None else k_geom.outputs["Normal"]

            k_dot = nt.nodes.new("ShaderNodeVectorMath")
            k_dot.operation = "DOT_PRODUCT"
            k_dot.location = (-420, -300)
            nt.links.new(k_nrm, k_dot.inputs[0])
            # Normalized studio key-sun vector (-0.36, -0.68, 0.64)
            k_dot.inputs[1].default_value = (-0.36, -0.68, 0.64)

            k_map = nt.nodes.new("ShaderNodeMath")
            k_map.operation = "MULTIPLY_ADD"
            k_map.location = (-300, -320)
            nt.links.new(k_dot.outputs["Value"], k_map.inputs[0])
            k_map.inputs[1].default_value = 0.5
            k_map.inputs[2].default_value = 0.5

            w_diff = nt.nodes.new("ShaderNodeMath")
            w_diff.operation = "MULTIPLY"
            w_diff.location = (-220, -200)
            nt.links.new(exp_mul.outputs["Value"], w_diff.inputs[0])
            w_diff.inputs[1].default_value = 1.0 - key_cel_mix

            w_key = nt.nodes.new("ShaderNodeMath")
            w_key.operation = "MULTIPLY"
            w_key.location = (-220, -320)
            nt.links.new(k_map.outputs["Value"], w_key.inputs[0])
            w_key.inputs[1].default_value = key_cel_mix

            cel_blend = nt.nodes.new("ShaderNodeMath")
            cel_blend.operation = "ADD"
            cel_blend.location = (-190, -260)
            nt.links.new(w_diff.outputs["Value"], cel_blend.inputs[0])
            nt.links.new(w_key.outputs["Value"], cel_blend.inputs[1])
            cel_fac_out = cel_blend.outputs["Value"]

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.location = (-160, -140)
    ramp.color_ramp.interpolation = "EASE"
    p0 = max(0.02, shadow_threshold - shadow_softness * 0.5)
    p1 = min(0.98, shadow_threshold + shadow_softness * 0.5)
    ramp.color_ramp.elements[0].position = p0
    ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    ramp.color_ramp.elements[1].position = p1
    ramp.color_ramp.elements[1].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(cel_fac_out, ramp.inputs["Fac"])

    # Artistic anime shadow tint multiplied onto base color
    shd_mul = nt.nodes.new("ShaderNodeMix")
    shd_mul.data_type = "RGBA"
    shd_mul.blend_type = "MULTIPLY"
    shd_mul.location = (-320, 280)
    shd_mul.inputs["Factor"].default_value = 1.0
    shd_mul.inputs["B"].default_value = hex_to_rgba(shadow_tint_hex)
    nt.links.new(base_out, shd_mul.inputs["A"])

    # Optional warm/cool subsurface terminator band right along shadow boundary (Genshin skin/cloth style!)
    shd_source = shd_mul.outputs["Result"]
    if mid_tint_hex is not None:
        term_ramp = nt.nodes.new("ShaderNodeValToRGB")
        term_ramp.location = (-160, 40)
        term_ramp.color_ramp.interpolation = "B_SPLINE"
        term_ramp.color_ramp.elements[0].position = max(0.01, p0 - 0.04)
        term_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        mid_el = term_ramp.color_ramp.elements.new(0.5 * (p0 + p1))
        mid_el.color = (1.0, 1.0, 1.0, 1.0)
        term_ramp.color_ramp.elements[2].position = min(0.99, p1 + 0.05)
        term_ramp.color_ramp.elements[2].color = (0.0, 0.0, 0.0, 1.0)
        nt.links.new(cel_fac_out, term_ramp.inputs["Fac"])

        mid_mul = nt.nodes.new("ShaderNodeMix")
        mid_mul.data_type = "RGBA"
        mid_mul.blend_type = "MULTIPLY"
        mid_mul.location = (-120, 320)
        mid_mul.inputs["Factor"].default_value = 1.0
        mid_mul.inputs["B"].default_value = hex_to_rgba(mid_tint_hex)
        nt.links.new(base_out, mid_mul.inputs["A"])

        cel_base = nt.nodes.new("ShaderNodeMix")
        cel_base.data_type = "RGBA"
        cel_base.blend_type = "MIX"
        cel_base.location = (80, 180)
        nt.links.new(ramp.outputs["Color"], cel_base.inputs["Factor"])
        nt.links.new(shd_source, cel_base.inputs["A"])
        nt.links.new(base_out, cel_base.inputs["B"])

        cel_mix = nt.nodes.new("ShaderNodeMix")
        cel_mix.data_type = "RGBA"
        cel_mix.blend_type = "MIX"
        cel_mix.location = (240, 180)
        nt.links.new(term_ramp.outputs["Color"], cel_mix.inputs["Factor"])
        nt.links.new(cel_base.outputs["Result"], cel_mix.inputs["A"])
        nt.links.new(mid_mul.outputs["Result"], cel_mix.inputs["B"])
        color_stage = cel_mix.outputs["Result"]
    else:
        cel_mix = nt.nodes.new("ShaderNodeMix")
        cel_mix.data_type = "RGBA"
        cel_mix.blend_type = "MIX"
        cel_mix.location = (120, 180)
        nt.links.new(ramp.outputs["Color"], cel_mix.inputs["Factor"])
        nt.links.new(shd_source, cel_mix.inputs["A"])
        nt.links.new(base_out, cel_mix.inputs["B"])
        color_stage = cel_mix.outputs["Result"]

    # Optional soft velvet Fresnel sheen (crucial on dark-navy cloth so 3D folds read clearly instead of flat black!)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-80, 500)
    lw.inputs["Blend"].default_value = 0.30
    if norm_out is not None:
        nt.links.new(norm_out, lw.inputs["Normal"])

    if sheen_hex is not None and sheen_strength > 1e-4:
        sheen_ramp = nt.nodes.new("ShaderNodeValToRGB")
        sheen_ramp.location = (120, 620)
        sheen_ramp.color_ramp.interpolation = "EASE"
        sheen_ramp.color_ramp.elements[0].position = 0.36
        sheen_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        sheen_ramp.color_ramp.elements[1].position = 0.88
        sheen_ramp.color_ramp.elements[1].color = (sheen_strength, sheen_strength, sheen_strength, 1.0)
        nt.links.new(lw.outputs["Facing"], sheen_ramp.inputs["Fac"])

        sheen_mix = nt.nodes.new("ShaderNodeMix")
        sheen_mix.data_type = "RGBA"
        sheen_mix.blend_type = "SCREEN"
        sheen_mix.location = (360, 320)
        sheen_mix.inputs["B"].default_value = hex_to_rgba(sheen_hex)
        nt.links.new(sheen_ramp.outputs["Color"], sheen_mix.inputs["Factor"])
        nt.links.new(color_stage, sheen_mix.inputs["A"])
        color_stage = sheen_mix.outputs["Result"]

    # Optional crisp anime Blinn-Phong specular catchlight lobe (immune to 360-deg white Studio World!)
    if spec_strength > 1e-4:
        sp_geom = nt.nodes.new("ShaderNodeNewGeometry")
        sp_geom.location = (-620, -340)
        sp_nrm = norm_out if norm_out is not None else sp_geom.outputs["Normal"]

        sp_add = nt.nodes.new("ShaderNodeVectorMath")
        sp_add.operation = "ADD"
        sp_add.location = (-440, -340)
        nt.links.new(sp_geom.outputs["Incoming"], sp_add.inputs[0])
        sp_add.inputs[1].default_value = (-0.34, -0.74, 0.58)

        sp_nh = nt.nodes.new("ShaderNodeVectorMath")
        sp_nh.operation = "NORMALIZE"
        sp_nh.location = (-260, -340)
        nt.links.new(sp_add.outputs["Vector"], sp_nh.inputs[0])

        sp_dot = nt.nodes.new("ShaderNodeVectorMath")
        sp_dot.operation = "DOT_PRODUCT"
        sp_dot.location = (-80, -340)
        nt.links.new(sp_nh.outputs["Vector"], sp_dot.inputs[0])
        nt.links.new(sp_nrm, sp_dot.inputs[1])

        # Tightness controlled by spec_roughness (smaller roughness -> tighter dot threshold near 1.0)
        spread = max(0.008, (spec_roughness ** 1.4) * 0.42)
        g_ramp = nt.nodes.new("ShaderNodeValToRGB")
        g_ramp.location = (100, -340)
        g_ramp.color_ramp.interpolation = "EASE"
        g_ramp.color_ramp.elements[0].position = max(0.75, 0.994 - spread)
        g_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
        g_ramp.color_ramp.elements[1].position = min(0.998, 0.997 - spread * 0.18)
        g_ramp.color_ramp.elements[1].color = (spec_strength, spec_strength, spec_strength, 1.0)
        nt.links.new(sp_dot.outputs["Value"], g_ramp.inputs["Fac"])

        spec_add = nt.nodes.new("ShaderNodeMix")
        spec_add.data_type = "RGBA"
        spec_add.blend_type = "SCREEN"
        spec_add.location = (480, 260)
        spec_add.inputs["B"].default_value = hex_to_rgba(spec_hex)
        nt.links.new(g_ramp.outputs["Color"], spec_add.inputs["Factor"])
        nt.links.new(color_stage, spec_add.inputs["A"])
        color_stage = spec_add.outputs["Result"]

    # Crisp anime Fresnel rim highlight
    rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
    rim_ramp.location = (120, 440)
    rim_ramp.color_ramp.interpolation = "EASE"
    rim_ramp.color_ramp.elements[0].position = 0.62
    rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rim_ramp.color_ramp.elements[1].position = 0.85
    rim_ramp.color_ramp.elements[1].color = (rim_strength, rim_strength, rim_strength, 1.0)
    nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

    rim_add = nt.nodes.new("ShaderNodeMix")
    rim_add.data_type = "RGBA"
    rim_add.blend_type = "SCREEN"
    rim_add.location = (620, 200)
    rim_add.inputs["B"].default_value = hex_to_rgba(rim_hex)
    nt.links.new(rim_ramp.outputs["Color"], rim_add.inputs["Factor"])
    nt.links.new(color_stage, rim_add.inputs["A"])

    cel_emis = nt.nodes.new("ShaderNodeEmission")
    cel_emis.location = (760, 180)
    cel_emis.inputs["Strength"].default_value = 1.0
    nt.links.new(rim_add.outputs["Result"], cel_emis.inputs["Color"])

    mix_shader = nt.nodes.new("ShaderNodeMixShader")
    mix_shader.location = (820, 0)
    mix_shader.inputs["Fac"].default_value = unlit_boost
    nt.links.new(bsdf.outputs["BSDF"], mix_shader.inputs[1])
    nt.links.new(cel_emis.outputs["Emission"], mix_shader.inputs[2])
    nt.links.new(mix_shader.outputs["Shader"], out.inputs["Surface"])

    return mat


def create_anime_hair_material(
    name: str,
    hair_image: bpy.types.Image,
    hair_normal: bpy.types.Image | None = None,
    is_wisp: bool = False,
) -> bpy.types.Material:
    """Create AAA Genshin/HSR hair shader with normal-mapped fibers, Kajiya-Kay angel-ring & 3-stop cel ramp."""
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)

    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (1120, 0)

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    tex_coord.location = (-1140, 160)

    base_tex = nt.nodes.new("ShaderNodeTexImage")
    base_tex.location = (-880, 240)
    base_tex.image = hair_image
    base_tex.extension = "REPEAT"
    nt.links.new(tex_coord.outputs["UV"], base_tex.inputs["Vector"])
    base_col = base_tex.outputs["Color"]

    # For luminous sky-blue flyaway wisps (`hair_wisp`), lift base tint subtly toward airy ice-aqua!
    if is_wisp:
        wisp_lift = nt.nodes.new("ShaderNodeMix")
        wisp_lift.data_type = "RGBA"
        wisp_lift.blend_type = "MIX"
        wisp_lift.location = (-640, 260)
        wisp_lift.inputs["Factor"].default_value = 0.34
        wisp_lift.inputs["B"].default_value = hex_to_rgba("#9EE0FF")
        nt.links.new(base_col, wisp_lift.inputs["A"])
        base_col = wisp_lift.outputs["Result"]

    # Tangent-space longitudinal micro-fiber normal map
    norm_out = None
    if hair_normal is not None:
        norm_out = _build_normal_branch(
            nt,
            tex_coord.outputs["UV"],
            normal_image=hair_normal,
            normal_strength=(0.28 if is_wisp else 0.42),
            normal_uv_scale=(2.0, 1.0),
            loc_x=-940.0,
            loc_y=-380.0,
        )

    # Parallel Principled BSDF for glTF 2.0 export & subtle PBR shading
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (620, -280)
    bsdf.inputs["Roughness"].default_value = 0.38 if is_wisp else 0.44
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Specular IOR Level"].default_value = 0.38
    bsdf.inputs["Anisotropic"].default_value = 0.65
    nt.links.new(base_col, bsdf.inputs["Base Color"])
    if norm_out is not None:
        nt.links.new(norm_out, bsdf.inputs["Normal"])

    # 3-Stop Cel-Shading Ramp (deep twilight indigo-violet shadow -> cerulean terminator -> vibrant lit!)
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    diff.location = (-580, -80)
    if norm_out is not None:
        nt.links.new(norm_out, diff.inputs["Normal"])

    s2r = nt.nodes.new("ShaderNodeShaderToRGB")
    s2r.location = (-380, -80)
    nt.links.new(diff.outputs["BSDF"], s2r.inputs["Shader"])

    # Stop 1: Shadow -> Mid-tone ramp
    ramp_shd = nt.nodes.new("ShaderNodeValToRGB")
    ramp_shd.location = (-160, -80)
    ramp_shd.color_ramp.interpolation = "EASE"
    ramp_shd.color_ramp.elements[0].position = 0.25
    ramp_shd.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    mid_stop = ramp_shd.color_ramp.elements.new(0.35)
    mid_stop.color = (0.52, 0.52, 0.52, 1.0)
    ramp_shd.color_ramp.elements[2].position = 0.44
    ramp_shd.color_ramp.elements[2].color = (1.0, 1.0, 1.0, 1.0)
    nt.links.new(s2r.outputs["Color"], ramp_shd.inputs["Fac"])

    shd_mul = nt.nodes.new("ShaderNodeMix")
    shd_mul.data_type = "RGBA"
    shd_mul.blend_type = "MULTIPLY"
    shd_mul.location = (-320, 260)
    shd_mul.inputs["Factor"].default_value = 1.0
    # Cool indigo-violet anime shadow tint (never muddy grey!)
    shd_mul.inputs["B"].default_value = hex_to_rgba("#7684C4" if is_wisp else "#6C7AB8")
    nt.links.new(base_col, shd_mul.inputs["A"])

    cel_mix = nt.nodes.new("ShaderNodeMix")
    cel_mix.data_type = "RGBA"
    cel_mix.blend_type = "MIX"
    cel_mix.location = (80, 180)
    nt.links.new(ramp_shd.outputs["Color"], cel_mix.inputs["Factor"])
    nt.links.new(shd_mul.outputs["Result"], cel_mix.inputs["A"])
    nt.links.new(base_col, cel_mix.inputs["B"])

    # =========================================================================
    # TRUE EEVEE KAJIYA-KAY ANISOTROPIC TANGENT SPECULAR BAND (Angel Ring!)
    # Fiber direction T_v = normalize(cross(N_fiber, Tangent_U)).
    # Half-vector H = normalize(View_Incoming + Key_Light_Dir).
    # Specular peaks crisply where dot(H, T_v) ~ 0.12 (elevated crown angel-ring!)
    # =========================================================================
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    geom.location = (-880, -680)
    tang_u = nt.nodes.new("ShaderNodeTangent")
    tang_u.direction_type = "UV_MAP"
    tang_u.location = (-880, -860)

    n_src = norm_out if norm_out is not None else geom.outputs["Normal"]

    # T_v = normalize(cross(N_fiber, T_u)) -> runs strictly along the length of every 3D hair lock!
    cross_tv = nt.nodes.new("ShaderNodeVectorMath")
    cross_tv.operation = "CROSS_PRODUCT"
    cross_tv.location = (-640, -800)
    nt.links.new(n_src, cross_tv.inputs[0])
    nt.links.new(tang_u.outputs["Tangent"], cross_tv.inputs[1])

    norm_tv = nt.nodes.new("ShaderNodeVectorMath")
    norm_tv.operation = "NORMALIZE"
    norm_tv.location = (-460, -800)
    nt.links.new(cross_tv.outputs["Vector"], norm_tv.inputs[0])

    # H = normalize(Incoming + KeyLightDir(-0.34, -0.74, 0.58))
    add_h = nt.nodes.new("ShaderNodeVectorMath")
    add_h.operation = "ADD"
    add_h.location = (-640, -620)
    nt.links.new(geom.outputs["Incoming"], add_h.inputs[0])
    add_h.inputs[1].default_value = (-0.34, -0.74, 0.58)

    norm_h = nt.nodes.new("ShaderNodeVectorMath")
    norm_h.operation = "NORMALIZE"
    norm_h.location = (-460, -620)
    nt.links.new(add_h.outputs["Vector"], norm_h.inputs[0])

    dot_ht = nt.nodes.new("ShaderNodeVectorMath")
    dot_ht.operation = "DOT_PRODUCT"
    dot_ht.location = (-260, -700)
    nt.links.new(norm_h.outputs["Vector"], dot_ht.inputs[0])
    nt.links.new(norm_tv.outputs["Vector"], dot_ht.inputs[1])

    # Map dot(H, T_v) in [-1, 1] -> [0, 1] via 0.5 * dot + 0.5 so ColorRamp extracts a crisp band near 0.54!
    map_ht = nt.nodes.new("ShaderNodeMath")
    map_ht.operation = "MULTIPLY_ADD"
    map_ht.location = (-80, -700)
    nt.links.new(dot_ht.outputs["Value"], map_ht.inputs[0])
    map_ht.inputs[1].default_value = 0.5
    map_ht.inputs[2].default_value = 0.5

    aniso_ramp = nt.nodes.new("ShaderNodeValToRGB")
    aniso_ramp.location = (120, -700)
    aniso_ramp.color_ramp.interpolation = "B_SPLINE"
    aniso_ramp.color_ramp.elements[0].position = 0.44
    aniso_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    peak_el = aniso_ramp.color_ramp.elements.new(0.53)
    peak_el.color = (1.0, 1.0, 1.0, 1.0)
    aniso_ramp.color_ramp.elements[2].position = 0.62
    aniso_ramp.color_ramp.elements[2].color = (0.0, 0.0, 0.0, 1.0)
    nt.links.new(map_ht.outputs["Value"], aniso_ramp.inputs["Fac"])

    # Gate anisotropic band by lit-side ramp so angel-ring only gleams on lit surfaces!
    aniso_gate = nt.nodes.new("ShaderNodeMix")
    aniso_gate.data_type = "RGBA"
    aniso_gate.blend_type = "MULTIPLY"
    aniso_gate.location = (380, -520)
    aniso_gate.inputs["Factor"].default_value = 1.0
    nt.links.new(aniso_ramp.outputs["Color"], aniso_gate.inputs["A"])
    nt.links.new(ramp_shd.outputs["Color"], aniso_gate.inputs["B"])

    aniso_scale = nt.nodes.new("ShaderNodeMix")
    aniso_scale.data_type = "RGBA"
    aniso_scale.blend_type = "MULTIPLY"
    aniso_scale.location = (540, -520)
    aniso_scale.inputs["Factor"].default_value = 1.0
    spec_amt = 0.44 if is_wisp else 0.36
    aniso_scale.inputs["B"].default_value = (spec_amt, spec_amt, spec_amt, 1.0)
    nt.links.new(aniso_gate.outputs["Result"], aniso_scale.inputs["A"])

    aniso_screen = nt.nodes.new("ShaderNodeMix")
    aniso_screen.data_type = "RGBA"
    aniso_screen.blend_type = "SCREEN"
    aniso_screen.location = (420, 180)
    aniso_screen.inputs["B"].default_value = hex_to_rgba("#D6F4FF")
    nt.links.new(aniso_scale.outputs["Result"], aniso_screen.inputs["Factor"])
    nt.links.new(cel_mix.outputs["Result"], aniso_screen.inputs["A"])

    # Luminous Ice-Cyan Rim Light
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (160, 460)
    lw.inputs["Blend"].default_value = 0.30
    if norm_out is not None:
        nt.links.new(norm_out, lw.inputs["Normal"])

    rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
    rim_ramp.location = (360, 460)
    rim_ramp.color_ramp.interpolation = "EASE"
    rim_ramp.color_ramp.elements[0].position = 0.58
    rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rim_ramp.color_ramp.elements[1].position = 0.84
    rim_str = 0.40 if is_wisp else 0.26
    rim_ramp.color_ramp.elements[1].color = (rim_str, rim_str, rim_str, 1.0)
    nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

    rim_add = nt.nodes.new("ShaderNodeMix")
    rim_add.data_type = "RGBA"
    rim_add.blend_type = "SCREEN"
    rim_add.location = (680, 200)
    rim_add.inputs["B"].default_value = hex_to_rgba("#CAF2FF")
    nt.links.new(rim_ramp.outputs["Color"], rim_add.inputs["Factor"])
    nt.links.new(aniso_screen.outputs["Result"], rim_add.inputs["A"])

    emis = nt.nodes.new("ShaderNodeEmission")
    emis.location = (860, 180)
    emis.inputs["Strength"].default_value = 1.0
    nt.links.new(rim_add.outputs["Result"], emis.inputs["Color"])

    mix_sh = nt.nodes.new("ShaderNodeMixShader")
    mix_sh.location = (960, 0)
    mix_sh.inputs["Fac"].default_value = 0.88 if is_wisp else 0.86
    nt.links.new(bsdf.outputs["BSDF"], mix_sh.inputs[1])
    nt.links.new(emis.outputs["Emission"], mix_sh.inputs[2])
    nt.links.new(mix_sh.outputs["Shader"], out.inputs["Surface"])

    return mat


def create_eye_cornea_material(name: str = "Mat_EyeCornea") -> bpy.types.Material:
    """Create a 100% crystal-clear glossy anime cornea lens shader with 3D parallax catchlight."""
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)
    mat.use_backface_culling = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = True
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = False

    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (760, 0)

    # Pure 100% transmissive clear base (zero milkiness & zero shadow onto Eye_R/L underneath!)
    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    trans.location = (180, 140)
    trans.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    # Parallel low-alpha Principled glass node blended at 1% for glTF 2.0 material export fidelity
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (180, -160)
    bsdf.inputs["Base Color"].default_value = hex_to_rgba("#E8FAFF")
    bsdf.inputs["Roughness"].default_value = 0.03
    bsdf.inputs["IOR"].default_value = 1.45
    bsdf.inputs["Specular IOR Level"].default_value = 0.95
    bsdf.inputs["Alpha"].default_value = 0.02

    clear_mix = nt.nodes.new("ShaderNodeMixShader")
    clear_mix.location = (380, 40)
    clear_mix.inputs["Fac"].default_value = 0.01
    nt.links.new(trans.outputs["BSDF"], clear_mix.inputs[1])
    nt.links.new(bsdf.outputs["BSDF"], clear_mix.inputs[2])

    # Pinpoint Blinn-Phong lens catchlight (max <= 0.04 so tilted head poses stay 100% crystal-clear!)
    c_geom = nt.nodes.new("ShaderNodeNewGeometry")
    c_geom.location = (-560, 260)

    c_add = nt.nodes.new("ShaderNodeVectorMath")
    c_add.operation = "ADD"
    c_add.location = (-380, 260)
    nt.links.new(c_geom.outputs["Incoming"], c_add.inputs[0])
    c_add.inputs[1].default_value = (-0.56, -0.72, 0.56)

    c_nh = nt.nodes.new("ShaderNodeVectorMath")
    c_nh.operation = "NORMALIZE"
    c_nh.location = (-200, 260)
    nt.links.new(c_add.outputs["Vector"], c_nh.inputs[0])

    c_dot = nt.nodes.new("ShaderNodeVectorMath")
    c_dot.operation = "DOT_PRODUCT"
    c_dot.location = (-20, 260)
    nt.links.new(c_nh.outputs["Vector"], c_dot.inputs[0])
    nt.links.new(c_geom.outputs["Normal"], c_dot.inputs[1])

    spec_ramp = nt.nodes.new("ShaderNodeValToRGB")
    spec_ramp.location = (140, 260)
    spec_ramp.color_ramp.interpolation = "EASE"
    spec_ramp.color_ramp.elements[0].position = 0.9988
    spec_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    spec_ramp.color_ramp.elements[1].position = 0.9999
    spec_ramp.color_ramp.elements[1].color = (0.04, 0.04, 0.04, 1.0)
    nt.links.new(c_dot.outputs["Value"], spec_ramp.inputs["Fac"])

    # Ultra-subtle grazing ice-cyan prism rim only at extreme cornea silhouette (0.94 -> 0.995)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.location = (-160, 480)
    lw.inputs["Blend"].default_value = 0.22

    rim_ramp = nt.nodes.new("ShaderNodeValToRGB")
    rim_ramp.location = (60, 480)
    rim_ramp.color_ramp.interpolation = "EASE"
    rim_ramp.color_ramp.elements[0].position = 0.94
    rim_ramp.color_ramp.elements[0].color = (0.0, 0.0, 0.0, 1.0)
    rim_ramp.color_ramp.elements[1].position = 0.995
    rim_ramp.color_ramp.elements[1].color = (0.02, 0.02, 0.02, 1.0)
    nt.links.new(lw.outputs["Facing"], rim_ramp.inputs["Fac"])

    comb_fac = nt.nodes.new("ShaderNodeMix")
    comb_fac.data_type = "RGBA"
    comb_fac.blend_type = "SCREEN"
    comb_fac.location = (320, 340)
    comb_fac.inputs["Factor"].default_value = 1.0
    nt.links.new(spec_ramp.outputs["Color"], comb_fac.inputs["A"])
    nt.links.new(rim_ramp.outputs["Color"], comb_fac.inputs["B"])

    hi_emis = nt.nodes.new("ShaderNodeEmission")
    hi_emis.location = (380, -140)
    hi_emis.inputs["Color"].default_value = hex_to_rgba("#F8FDFF")
    hi_emis.inputs["Strength"].default_value = 1.05

    final_mix = nt.nodes.new("ShaderNodeMixShader")
    final_mix.location = (580, 0)
    nt.links.new(comb_fac.outputs["Result"], final_mix.inputs["Fac"])
    nt.links.new(clear_mix.outputs["Shader"], final_mix.inputs[1])
    nt.links.new(hi_emis.outputs["Emission"], final_mix.inputs[2])
    nt.links.new(final_mix.outputs["Shader"], out.inputs["Surface"])

    return mat


def create_eye_shadow_material(name: str = "Mat_EyeShadow") -> bpy.types.Material:
    """Create a soft translucent sapphire-indigo upper eyelid shadow overlay shader."""
    if name in bpy.data.materials:
        bpy.data.materials.remove(bpy.data.materials[name])
    mat = bpy.data.materials.new(name=name)
    mat.use_backface_culling = True
    if hasattr(mat, "surface_render_method"):
        mat.surface_render_method = "BLENDED"
    if hasattr(mat, "use_transparent_shadow"):
        mat.use_transparent_shadow = True
    if hasattr(mat, "show_transparent_back"):
        mat.show_transparent_back = False

    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (640, 0)

    # Soft UV V-gradient feathering: transparent near bottom edge (v=0) -> soft 42% tint at top lash (v=1),
    # while gracefully evaluating to ~0.34 translucent shadow even if constant UV (0.5, 0.5) is used!
    tc = nt.nodes.new("ShaderNodeTexCoord")
    tc.location = (-520, 220)
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    sep.location = (-320, 220)
    nt.links.new(tc.outputs["UV"], sep.inputs["Vector"])

    v_ramp = nt.nodes.new("ShaderNodeValToRGB")
    v_ramp.location = (-100, 220)
    v_ramp.color_ramp.interpolation = "EASE"
    v_ramp.color_ramp.elements[0].position = 0.04
    v_ramp.color_ramp.elements[0].color = (0.04, 0.04, 0.04, 1.0)
    v_ramp.color_ramp.elements[1].position = 0.72
    v_ramp.color_ramp.elements[1].color = (0.44, 0.44, 0.44, 1.0)
    nt.links.new(sep.outputs["Y"], v_ramp.inputs["Fac"])

    trans = nt.nodes.new("ShaderNodeBsdfTransparent")
    trans.location = (180, 120)
    trans.inputs["Color"].default_value = (1.0, 1.0, 1.0, 1.0)

    shd_col = hex_to_rgba("#1A2B54")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (140, -180)
    bsdf.inputs["Base Color"].default_value = shd_col
    bsdf.inputs["Roughness"].default_value = 0.90
    bsdf.inputs["Alpha"].default_value = 0.36

    shd_emis = nt.nodes.new("ShaderNodeEmission")
    shd_emis.location = (180, -20)
    shd_emis.inputs["Color"].default_value = shd_col
    shd_emis.inputs["Strength"].default_value = 0.85

    tint_sh = nt.nodes.new("ShaderNodeMixShader")
    tint_sh.location = (340, -80)
    tint_sh.inputs["Fac"].default_value = 0.82
    nt.links.new(bsdf.outputs["BSDF"], tint_sh.inputs[1])
    nt.links.new(shd_emis.outputs["Emission"], tint_sh.inputs[2])

    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.location = (480, 40)
    nt.links.new(v_ramp.outputs["Color"], mix.inputs["Fac"])
    nt.links.new(trans.outputs["BSDF"], mix.inputs[1])
    nt.links.new(tint_sh.outputs["Shader"], mix.inputs[2])
    nt.links.new(mix.outputs["Shader"], out.inputs["Surface"])

    return mat


def apply_anime_outline(
    obj: bpy.types.Object,
    outline_mat: bpy.types.Material,
    thickness: float = 0.0016,
    vertex_group: str = "",
    offset: float = 1.0,
) -> None:
    """Append an inverted-hull Solidify outline modifier to a mesh object."""
    if obj.type != "MESH":
        return
    slot_idx = None
    for i, m in enumerate(obj.data.materials):
        if m == outline_mat:
            slot_idx = i
            break
    if slot_idx is None:
        obj.data.materials.append(outline_mat)
        slot_idx = len(obj.data.materials) - 1

    mod = obj.modifiers.new(name="AnimeOutline", type="SOLIDIFY")
    mod.thickness = -abs(thickness)
    mod.offset = offset
    mod.use_flip_normals = True
    mod.use_rim = False
    mod.material_offset = slot_idx
    if vertex_group and vertex_group in obj.vertex_groups:
        mod.vertex_group = vertex_group


def build_material_library(textures: dict[str, bpy.types.Image]) -> dict[str, bpy.types.Material]:
    """Create the complete AAA palette of Whale-Girl Maid materials (28 keys)."""
    mats: dict[str, bpy.types.Material] = {}

    hair_norm = textures.get("hair_normal")
    fab_norm = textures.get("fabric_normal")

    # 1. Anime Outline Inks
    mats["outline_dark"] = create_outline_material("Mat_Outline_Dark", "#181E34")
    mats["outline_skin"] = create_outline_material("Mat_Outline_Skin", "#4A2B29")
    mats["outline_lace"] = create_outline_material("Mat_Outline_Lace", "#5B6A8C")

    # 2. Porcelain-Peach Anime Skin, Face & Multi-Layer Parallax Eyes
    mats["skin"] = create_anime_material(
        "Mat_Skin",
        lit_hex="#FCE5DA",
        shadow_tint_hex="#EA9D8D",
        mid_tint_hex="#F7C2B4",
        rim_hex="#FFF3EC",
        rim_strength=0.02,
        roughness=0.84,
        shadow_threshold=0.62,
        shadow_softness=0.13,
        unlit_boost=0.96,
        cel_exposure=0.58,
        key_cel_mix=0.52,
    )
    mats["neck_shadow"] = create_anime_material(
        "Mat_NeckShadow",
        lit_hex="#EFB8AB",
        shadow_tint_hex="#DC9B8D",
        rim_strength=0.0,
        roughness=0.88,
        unlit_boost=0.94,
    )
    mats["face_skin"] = create_anime_material(
        "Mat_FaceSkin",
        image=textures["face_skin"],
        shadow_tint_hex="#ECA697",
        mid_tint_hex="#F9C8BC",
        rim_hex="#FFF5EE",
        rim_strength=0.03,
        roughness=0.86,
        shadow_threshold=0.25,
        shadow_softness=0.10,
        unlit_boost=0.95,
    )
    mats["eye_iris"] = create_anime_material(
        "Mat_EyeIris",
        image=textures["eye_iris"],
        shadow_tint_hex="#E2ECFC",
        rim_strength=0.0,
        roughness=0.12,
        specular=0.55,
        shadow_threshold=0.10,
        unlit_boost=0.96,
    )
    mats["eye_cornea"] = create_eye_cornea_material("Mat_EyeCornea")
    mats["eye_shadow"] = create_eye_shadow_material("Mat_EyeShadow")

    mats["eyelash"] = create_anime_material(
        "Mat_Eyelash",
        lit_hex="#18213A",
        shadow_tint_hex="#101628",
        rim_hex="#4A68A8",
        rim_strength=0.06,
        roughness=0.65,
        unlit_boost=0.92,
    )
    mats["eyebrow"] = create_anime_material(
        "Mat_Eyebrow",
        lit_hex="#273D70",
        shadow_tint_hex="#1B2B52",
        rim_strength=0.0,
        roughness=0.78,
        unlit_boost=0.92,
    )
    mats["mouth_inside"] = create_anime_material(
        "Mat_MouthInside",
        lit_hex="#D95B6E",
        shadow_tint_hex="#B84355",
        rim_strength=0.0,
        unlit_boost=0.88,
    )
    mats["mouth_tongue"] = create_anime_material(
        "Mat_MouthTongue",
        lit_hex="#FF94A1",
        shadow_tint_hex="#E26D7D",
        spec_hex="#FFE8EC",
        spec_strength=0.14,
        spec_roughness=0.28,
        rim_strength=0.0,
        unlit_boost=0.90,
    )
    mats["mouth_line"] = create_anime_material(
        "Mat_MouthLine",
        lit_hex="#592A2F",
        shadow_tint_hex="#3F1C20",
        rim_strength=0.0,
        unlit_boost=0.78,
    )
    mats["teeth"] = create_anime_material(
        "Mat_Teeth",
        lit_hex="#FFFDFD",
        shadow_tint_hex="#E4E0EC",
        rim_strength=0.0,
        unlit_boost=0.95,
    )

    # 3. AAA Anisotropic Normal-Mapped Hair & Luminous Flyaway Wisps
    mats["hair"] = create_anime_hair_material(
        "Mat_Hair",
        hair_image=textures["hair_gradient"],
        hair_normal=hair_norm,
        is_wisp=False,
    )
    mats["hair_wisp"] = create_anime_hair_material(
        "Mat_HairWisp",
        hair_image=textures["hair_gradient"],
        hair_normal=hair_norm,
        is_wisp=True,
    )

    # 4. Sleek Hydrodynamic Whale Ear-Fins & Whale Tail
    mats["whale_dorsal"] = create_anime_material(
        "Mat_WhaleDorsal",
        lit_hex="#39456E",
        shadow_tint_hex="#6D76A2",
        sheen_hex="#5E74AE",
        sheen_strength=0.12,
        spec_hex="#B8D4FF",
        spec_strength=0.04,
        spec_roughness=0.28,
        rim_hex="#9CC0F5",
        rim_strength=0.16,
        roughness=0.58,
        specular=0.25,
        shadow_threshold=0.38,
        unlit_boost=0.88,
    )
    mats["whale_ventral"] = create_anime_material(
        "Mat_WhaleVentral",
        lit_hex="#E2EAF8",
        shadow_tint_hex="#AAB8DA",
        rim_hex="#FAFBFD",
        rim_strength=0.06,
        roughness=0.58,
        shadow_threshold=0.64,
        shadow_softness=0.14,
        unlit_boost=0.94,
        cel_exposure=0.58,
        key_cel_mix=0.50,
    )

    # 5. Couture Maid Outfit Fabrics (Twill Normal Map + Velvet Fresnel Sheen on Dark Navy!)
    mats["navy_cloth"] = create_anime_material(
        "Mat_NavyCloth",
        lit_hex="#28304D",
        shadow_tint_hex="#6C759E",
        sheen_hex="#5A72AC",
        sheen_strength=0.26,
        rim_hex="#7A94CC",
        rim_strength=0.18,
        roughness=0.72,
        normal_image=fab_norm,
        normal_strength=0.22,
        normal_uv_scale=(14.0, 14.0),
        shadow_threshold=0.38,
        shadow_softness=0.055,
        unlit_boost=0.85,
    )
    mats["white_cloth"] = create_anime_material(
        "Mat_WhiteCloth",
        lit_hex="#EFF3FA",
        shadow_tint_hex="#B0C1E8",
        mid_tint_hex="#D2DEF4",
        rim_hex="#FAFBFD",
        rim_strength=0.03,
        roughness=0.78,
        normal_image=fab_norm,
        normal_strength=0.22,
        normal_uv_scale=(16.0, 16.0),
        shadow_threshold=0.68,
        shadow_softness=0.15,
        unlit_boost=0.95,
        cel_exposure=0.58,
        key_cel_mix=0.58,
    )
    mats["white_crease"] = create_anime_material(
        "Mat_WhiteCrease",
        lit_hex="#93A5CC",
        shadow_tint_hex="#7487B5",
        rim_strength=0.0,
        roughness=0.82,
        shadow_threshold=0.52,
        shadow_softness=0.10,
        unlit_boost=0.94,
    )
    mats["apron_whale"] = create_anime_material(
        "Mat_ApronWhale",
        image=textures["apron_whale"],
        shadow_tint_hex="#B2C3E8",
        mid_tint_hex="#D4E0F5",
        rim_hex="#FAFBFD",
        rim_strength=0.02,
        roughness=0.78,
        normal_image=fab_norm,
        normal_strength=0.20,
        normal_uv_scale=(18.0, 18.0),
        shadow_threshold=0.66,
        shadow_softness=0.16,
        unlit_boost=0.96,
        cel_exposure=0.58,
        key_cel_mix=0.56,
    )
    mats["skirt_fabric"] = create_anime_material(
        "Mat_SkirtFabric",
        image=textures["skirt_fabric"],
        shadow_tint_hex="#7480AC",
        sheen_hex="#627BB5",
        sheen_strength=0.22,
        rim_hex="#8EAADF",
        rim_strength=0.16,
        roughness=0.74,
        normal_image=fab_norm,
        normal_strength=0.20,
        normal_uv_scale=(20.0, 20.0),
        shadow_threshold=0.37,
        shadow_softness=0.055,
        unlit_boost=0.86,
    )
    mats["cyan_ribbon"] = create_anime_material(
        "Mat_CyanRibbon",
        lit_hex="#5EB0DE",
        shadow_tint_hex="#7698C8",
        spec_hex="#D8F4FF",
        spec_strength=0.20,
        spec_roughness=0.32,
        rim_hex="#C2ECFF",
        rim_strength=0.18,
        roughness=0.58,
    )
    mats["stockings"] = create_anime_material(
        "Mat_Stockings",
        lit_hex="#EEF1FA",
        shadow_tint_hex="#B4C0E4",
        mid_tint_hex="#D4DCF2",
        rim_hex="#FAFBFD",
        rim_strength=0.03,
        roughness=0.76,
        shadow_threshold=0.65,
        shadow_softness=0.14,
        unlit_boost=0.95,
        cel_exposure=0.58,
        key_cel_mix=0.52,
    )

    # 6. Gleaming Patent Mary Jane Shoes, Silver Buckles/Bezel & Faceted Crystal Brooch Gem
    shoe_mat = create_anime_material(
        "Mat_ShoesLeather",
        lit_hex="#202742",
        shadow_tint_hex="#5F6892",
        sheen_hex="#50669E",
        sheen_strength=0.20,
        spec_hex="#EAF2FF",
        spec_strength=0.72,
        spec_roughness=0.11,
        rim_hex="#9EB8EE",
        rim_strength=0.30,
        roughness=0.18,
        specular=0.75,
        unlit_boost=0.78,
    )
    mats["shoes_leather"] = shoe_mat
    mats["shoe_leather"] = shoe_mat

    mats["silver_metal"] = create_anime_material(
        "Mat_SilverMetal",
        lit_hex="#E2ECFC",
        shadow_tint_hex="#7584A8",
        spec_hex="#FFFFFF",
        spec_strength=0.82,
        spec_roughness=0.10,
        rim_hex="#FFFFFF",
        rim_strength=0.38,
        roughness=0.18,
        metallic=0.88,
        unlit_boost=0.68,
    )
    mats["brooch_gem"] = create_anime_material(
        "Mat_BroochGem",
        lit_hex="#68C0FA",
        shadow_tint_hex="#2B599C",
        sheen_hex="#B8F0FF",
        sheen_strength=0.35,
        spec_hex="#FFFFFF",
        spec_strength=0.95,
        spec_roughness=0.06,
        rim_hex="#E8FAFF",
        rim_strength=0.48,
        roughness=0.08,
        specular=0.90,
        unlit_boost=0.85,
    )

    return mats
