"""Procedural 2K ultra-crisp texture & tangent-space normal map generator for Whale-Girl Maid.

Uses numpy (bundled in Blender 5.2 Python) to paint vector-sharp AAA anime textures:
1. eye_iris.png (2048x2048, sRGB): Jewel-like layered sapphire/cobalt/cyan anime iris,
   crystalline radial striations, starburst collarette, starry micro-sparkles, glowing lower
   aqua crescent, soft upper lash ambient gradient, deep velvet-navy pupil, and multi-catchlights.
2. hair_gradient.png (1024x2048, sRGB): Royal twilight-cobalt -> ocean cerulean -> luminous
   sky-aqua ombré with fine longitudinal individual hair-fiber micro-strands and dual staggered
   anime angel-ring highlight bands.
3. hair_normal.png (512x1024, Non-Color): Tangent-space longitudinal micro-fiber normal map
   for anisotropic hair sheen and strand depth.
4. skirt_fabric.png (2048x2048, sRGB): Tailored cornflower-slate pinstripe front panel, deep
   midnight-navy split overskirt, crisp double white-silver piping, and intricate Victorian
   botanical scroll, lily & filigree silver-champagne hem embroidery.
5. fabric_normal.png (512x512, Non-Color): Seamless tileable fine diagonal 2/2 twill weave
   tangent-space normal map for subtle couture cloth micro-relief.
6. apron_whale.png (2048x2048, sRGB): Crisp cotton weave, soft vertical drape fold shading,
   scalloped broderie-anglaise eyelet U-border, and super-crisp right-facing cute dark-navy
   whale + grooved pale belly + 3-droplet water spout at (u=0.36, v=0.145).
7. face_skin.png (1024x1024, sRGB): Porcelain-peach anime complexion, warm rosy apple-cheek
   blush ovals + diagonal anime blush hash ticks, and subtle nose-tip & lip warmth.
"""

from __future__ import annotations
import os
import math
import bpy
import numpy as np


def _save_rgba_png(name: str, rgba: np.ndarray, out_dir: str, colorspace: str = "sRGB") -> bpy.types.Image:
    """Create a Blender Image from an (H, W, 4) float32 [0,1] array (top-to-bottom) and save PNG."""
    os.makedirs(out_dir, exist_ok=True)
    h, w, _ = rgba.shape
    flipped = np.flipud(np.clip(rgba, 0.0, 1.0)).astype(np.float32)
    path = os.path.join(out_dir, f"{name}.png")

    if name in bpy.data.images:
        bpy.data.images.remove(bpy.data.images[name])

    is_data = (colorspace == "Non-Color")
    img = bpy.data.images.new(name=name, width=w, height=h, alpha=True, float_buffer=False, is_data=is_data)
    img.colorspace_settings.name = colorspace
    img.pixels.foreach_set(flipped.ravel())
    img.filepath_raw = path
    img.file_format = "PNG"
    img.save()
    img.colorspace_settings.name = colorspace
    img.pack()
    return img


def _srgb_hex(hex_str: str) -> np.ndarray:
    hex_str = hex_str.lstrip("#")
    return np.array([
        int(hex_str[0:2], 16) / 255.0,
        int(hex_str[2:4], 16) / 255.0,
        int(hex_str[4:6], 16) / 255.0,
    ], dtype=np.float32)


def _smoothstep(edge0: float, edge1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - edge0) / (edge1 - edge0 + 1e-8), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _seg_dist(px: np.ndarray, py: np.ndarray, ax: float, ay: float, bx: float, by: float) -> np.ndarray:
    """Exact 2D Euclidean distance from grid (px, py) to line segment (ax, ay)->(bx, by)."""
    vx = bx - ax
    vy = by - ay
    denom = vx * vx + vy * vy + 1e-12
    t = np.clip(((px - ax) * vx + (py - ay) * vy) / denom, 0.0, 1.0)
    dx = px - (ax + t * vx)
    dy = py - (ay + t * vy)
    return np.sqrt(dx * dx + dy * dy)


WHALE_UV_CENTER = (0.426, 0.168)
WHALE_UV_SCALE = 0.148


def generate_eye_iris_texture(out_dir: str, size: int = 2048) -> bpy.types.Image:
    """Paint a 2K reference-exact sapphire/cobalt/aquamarine anime iris (UV radius=0.43) + 10 & 4 o'clock catchlights."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)
    v = 1.0 - y / (size - 1)
    nx = u * 2.0 - 1.0
    ny = v * 2.0 - 1.0

    # Reference-exact large anime iris: horizontal UV radius = 0.43 (nx / 0.86), vertical UV radius = 0.448 (ny / 0.896)
    ix = (u - 0.5) / 0.430
    iy = (v - 0.5) / 0.448
    r = np.sqrt(ix * ix + iy * iy)
    theta = np.arctan2(iy, ix)

    # Sclera base with soft cool-periwinkle upper eyelid ambient gradient
    sclera_lit = _srgb_hex("#FCFCFF")
    sclera_shd = _srgb_hex("#C8D4EE")
    upper_lid_shd = _smoothstep(0.22, 0.88, ny)
    rgb = (
        sclera_lit[None, None, :] * (1.0 - 0.64 * upper_lid_shd[:, :, None])
        + sclera_shd[None, None, :] * (0.64 * upper_lid_shd[:, :, None])
    )

    # Reference eye palette: deep velvety navy-cobalt upper half -> vivid cerulean mid -> luminous sky-aquamarine lower crescent
    col_limbal = _srgb_hex("#111D3D")
    col_upper_navy = _srgb_hex("#162852")
    col_sapphire = _srgb_hex("#21407D")
    col_cobalt = _srgb_hex("#3469BC")
    col_cerulean = _srgb_hex("#5AAAF0")
    col_aqua = _srgb_hex("#95E6FF")
    col_glow = _srgb_hex("#D6FAFF")
    col_pupil = _srgb_hex("#101B3B")
    col_pupil_soft = _srgb_hex("#1E3368")

    # Smooth vertical iris gradient (iy: +0.92 top -> -0.92 bottom)
    t_v = np.clip((0.88 - iy) / 1.76, 0.0, 1.0)
    iris_rgb = np.where(
        (t_v < 0.34)[:, :, None],
        col_upper_navy[None, None, :] * (1.0 - t_v / 0.34)[:, :, None]
        + col_sapphire[None, None, :] * (t_v / 0.34)[:, :, None],
        np.where(
            (t_v < 0.64)[:, :, None],
            col_sapphire[None, None, :] * (1.0 - (t_v - 0.34) / 0.30)[:, :, None]
            + col_cobalt[None, None, :] * ((t_v - 0.34) / 0.30)[:, :, None],
            np.where(
                (t_v < 0.84)[:, :, None],
                col_cobalt[None, None, :] * (1.0 - (t_v - 0.64) / 0.20)[:, :, None]
                + col_cerulean[None, None, :] * ((t_v - 0.64) / 0.20)[:, :, None],
                col_cerulean[None, None, :] * (1.0 - (t_v - 0.84) / 0.16)[:, :, None]
                + col_aqua[None, None, :] * ((t_v - 0.84) / 0.16)[:, :, None],
            ),
        ),
    )

    # Refined radial crystalline iris striations (subtle in upper navy, luminous in lower cerulean)
    f1 = 0.5 + 0.5 * np.sin(theta * 40.0 + 0.9 * np.sin(theta * 6.0))
    f2 = 0.5 + 0.5 * np.cos(theta * 76.0 - 0.6 * np.cos(theta * 9.0))
    mid_ring = np.exp(-((r - 0.60) / 0.20) ** 2) * _smoothstep(0.95, 0.78, r) * _smoothstep(0.26, 0.38, r)
    lower_boost = 0.35 + 0.65 * _smoothstep(0.45, -0.45, iy)
    fibers = (0.58 * f1 + 0.42 * f2) * mid_ring * lower_boost
    iris_rgb = iris_rgb + fibers[:, :, None] * (_srgb_hex("#A4EAFF")[None, None, :] - iris_rgb) * 0.36

    # Delicate soft starburst collarette arc around lower/mid pupil (r ~ 0.44)
    r_zig = 0.445 + 0.028 * np.sin(theta * 20.0 + 0.5 * np.sin(theta * 5.0))
    collarette = np.exp(-((r - r_zig) / 0.028) ** 2) * _smoothstep(0.55, -0.15, iy)
    iris_rgb = iris_rgb * (1.0 - 0.42 * collarette[:, :, None]) + _srgb_hex("#B4F0FF")[None, None, :] * (0.42 * collarette[:, :, None])

    # Luminous sky-aquamarine lower U-crescent matching reference illustration's glowing lower iris arc!
    crescent = np.exp(-((r - 0.67) / 0.145) ** 2) * _smoothstep(0.12, -0.58, iy)
    crescent_core = np.exp(-((r - 0.70) / 0.068) ** 2) * _smoothstep(-0.12, -0.72, iy)
    iris_rgb = iris_rgb * (1.0 - 0.80 * crescent[:, :, None]) + col_aqua[None, None, :] * (0.80 * crescent[:, :, None])
    iris_rgb = iris_rgb * (1.0 - 0.66 * crescent_core[:, :, None]) + col_glow[None, None, :] * (0.66 * crescent_core[:, :, None])

    # Rich upper-eyelash ambient dome shadow across upper iris half (iy > 0.02)
    upper_dome_shd = _smoothstep(-0.02, 0.68, iy) * _smoothstep(1.02, 0.18, r)
    iris_rgb = (
        iris_rgb * (1.0 - 0.64 * upper_dome_shd[:, :, None])
        + col_limbal[None, None, :] * (0.64 * upper_dome_shd[:, :, None])
    )

    # Crisp dark navy-sapphire outer limbal ring with soft inner transition
    limbal = _smoothstep(0.81, 0.94, r) * (1.0 - _smoothstep(0.985, 1.018, r))
    iris_rgb = iris_rgb * (1.0 - 0.90 * limbal[:, :, None]) + col_limbal[None, None, :] * (0.90 * limbal[:, :, None])

    # Soft dark navy-indigo pupil + gentle sky-cyan lower peripupillary glow
    rp = np.sqrt((ix / 0.275) ** 2 + ((iy - 0.020) / 0.315) ** 2)
    pupil_halo = np.exp(-((rp - 1.08) / 0.22) ** 2) * _smoothstep(0.45, -0.45, iy)
    iris_rgb = iris_rgb + pupil_halo[:, :, None] * (_srgb_hex("#88E0FF")[None, None, :] * 0.32)

    pupil_mask = 1.0 - _smoothstep(0.80, 1.04, rp)
    pupil_grad = (
        col_pupil[None, None, :]
        + (col_pupil_soft - col_pupil)[None, None, :] * (0.45 * np.clip(1.0 - rp * 0.8, 0.0, 1.0) * _smoothstep(0.3, -0.5, iy))[:, :, None]
    )
    iris_rgb = iris_rgb * (1.0 - pupil_mask[:, :, None]) + np.clip(pupil_grad, 0.0, 1.0) * pupil_mask[:, :, None]

    # Composite iris cleanly onto sclera (radius = 0.43 in UV space!)
    iris_mask = 1.0 - _smoothstep(0.978, 1.010, r)
    rgb = rgb * (1.0 - iris_mask[:, :, None]) + np.clip(iris_rgb, 0.0, 1.0) * iris_mask[:, :, None]

    # Reference-exact catchlights:
    # 1. ONE large prominent circular white catchlight at upper-left (10 o'clock: ix=-0.43, iy=+0.36)
    d_hl1 = np.sqrt(((u - (0.5 - 0.43 * 0.430)) / 0.094) ** 2 + ((v - (0.5 + 0.36 * 0.448)) / 0.094) ** 2)
    hl1 = 1.0 - _smoothstep(0.92, 1.01, d_hl1)
    hl1_glow = np.exp(-((np.maximum(0.0, d_hl1 - 0.95)) / 0.16) ** 2) * 0.18 * iris_mask

    # 2. ONE tiny secondary circular pinpoint spark at lower-right (4 o'clock: ix=+0.41, iy=-0.37)
    d_hl2 = np.sqrt(((u - (0.5 + 0.41 * 0.430)) / 0.025) ** 2 + ((v - (0.5 - 0.37 * 0.448)) / 0.025) ** 2)
    hl2 = 1.0 - _smoothstep(0.86, 1.03, d_hl2)

    rgb = rgb + hl1_glow[:, :, None] * (_srgb_hex("#C4F2FF")[None, None, :] - rgb)
    hl = np.clip(hl1 + hl2, 0.0, 1.0)
    rgb = rgb * (1.0 - hl[:, :, None]) + np.ones((1, 1, 3), dtype=np.float32) * hl[:, :, None]

    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((size, size, 1), dtype=np.float32)], axis=-1)
    return _save_rgba_png("eye_iris", rgba, out_dir, colorspace="sRGB")


def generate_hair_gradient_texture(out_dir: str, w: int = 1024, h: int = 2048) -> bpy.types.Image:
    """Paint 1K x 2K royal-cobalt -> ocean-cerulean -> luminous sky-aqua hair strand texture."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    u = x / (w - 1)            # [0, 1] across strand width (tileable in U!)
    v = 1.0 - y / (h - 1)      # v=1 at crown/root -> v=0 at flowing tip
    t = 1.0 - v                # t=0 at crown/root -> t=1 at tip

    # Reference-matched oceanic blue ombré palette
    col_crown = _srgb_hex("#29447A")
    col_upper = _srgb_hex("#395FA4")
    col_mid = _srgb_hex("#5285C8")
    col_lower = _srgb_hex("#74B2E6")
    col_tip = _srgb_hex("#A2DEF8")
    col_halo1 = _srgb_hex("#C4ECFF")
    col_halo2 = _srgb_hex("#9ED8FA")

    # Subtle per-strand longitudinal shift so color ombré feathers like individual hair locks
    strand_shift = (
        0.022 * np.sin(u * 2.0 * math.pi * 9.0)
        + 0.012 * np.cos(u * 2.0 * math.pi * 23.0 + 0.7)
        + 0.006 * np.sin(u * 2.0 * math.pi * 51.0 + 1.9)
    )
    ts = np.clip(t + strand_shift * np.sin(t * math.pi), 0.0, 1.0)

    rgb = np.where(
        (ts < 0.30)[:, :, None],
        col_crown[None, None, :] * (1.0 - ts / 0.30)[:, :, None]
        + col_upper[None, None, :] * (ts / 0.30)[:, :, None],
        np.where(
            (ts < 0.62)[:, :, None],
            col_upper[None, None, :] * (1.0 - (ts - 0.30) / 0.32)[:, :, None]
            + col_mid[None, None, :] * ((ts - 0.30) / 0.32)[:, :, None],
            np.where(
                (ts < 0.86)[:, :, None],
                col_mid[None, None, :] * (1.0 - (ts - 0.62) / 0.24)[:, :, None]
                + col_lower[None, None, :] * ((ts - 0.62) / 0.24)[:, :, None],
                col_lower[None, None, :] * (1.0 - (ts - 0.86) / 0.14)[:, :, None]
                + col_tip[None, None, :] * ((ts - 0.86) / 0.14)[:, :, None],
            ),
        ),
    )

    # Multi-scale longitudinal individual hair-fiber micro-strands (strictly periodic in U!)
    f_coarse = np.sin(u * 2.0 * math.pi * 14.0)
    f_med = np.sin(u * 2.0 * math.pi * 38.0 + 0.6)
    f_fine = np.sin(u * 2.0 * math.pi * 96.0 + 1.4)
    f_micro = np.cos(u * 2.0 * math.pi * 192.0 + 0.3)
    cross_arch = np.sin(u * math.pi)  # subtle convex glow along center of each lock
    fiber_mod = (
        0.955
        + 0.030 * cross_arch
        + 0.026 * f_coarse
        + 0.020 * f_med
        + 0.014 * f_fine
        + 0.008 * f_micro
    )
    rgb = np.clip(rgb * fiber_mod[:, :, None], 0.0, 1.0)

    # Dual staggered anime angel-ring highlight bands:
    # 1. Primary crisp zig-zag crown/bangs angel ring around t = 0.205
    zig1 = (
        0.016 * np.sin(u * 2.0 * math.pi * 8.0)
        + 0.009 * np.cos(u * 2.0 * math.pi * 19.0 + 0.5)
        + 0.004 * np.sin(u * 2.0 * math.pi * 43.0)
    )
    strand_mask1 = 0.45 + 0.55 * (0.5 + 0.5 * np.sin(u * 2.0 * math.pi * 16.0 + 0.4))
    halo1 = np.exp(-((t - (0.205 + zig1)) / 0.022) ** 2) * strand_mask1 * (0.35 + 0.65 * cross_arch)
    rgb = rgb * (1.0 - 0.48 * halo1[:, :, None]) + col_halo1[None, None, :] * (0.48 * halo1[:, :, None])

    # 2. Secondary staggered ocean-wave luster band in mid-lower curls around t = 0.58
    zig2 = 0.022 * np.cos(u * 2.0 * math.pi * 7.0 + 1.1) + 0.010 * np.sin(u * 2.0 * math.pi * 17.0)
    strand_mask2 = 0.40 + 0.60 * (0.5 + 0.5 * np.cos(u * 2.0 * math.pi * 13.0 - 0.6))
    halo2 = np.exp(-((t - (0.58 + zig2)) / 0.032) ** 2) * strand_mask2 * (0.30 + 0.70 * cross_arch)
    rgb = rgb * (1.0 - 0.26 * halo2[:, :, None]) + col_halo2[None, None, :] * (0.26 * halo2[:, :, None])

    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((h, w, 1), dtype=np.float32)], axis=-1)
    return _save_rgba_png("hair_gradient", rgba, out_dir, colorspace="sRGB")


def generate_hair_normal_texture(out_dir: str, w: int = 512, h: int = 1024) -> bpy.types.Image:
    """Generate tangent-space longitudinal micro-fiber hair normal map (Non-Color)."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    u = x / w  # periodic [0, 1)
    v = 1.0 - y / h

    # Analytical heightfield derivatives for crisp, alias-free parallel hair micro-fibers along V
    # H(u, v) = sum_k A_k * sin(2*pi * k * u + phi_k + B_k * sin(2*pi * m_k * v))
    twopi = 2.0 * math.pi
    p1 = twopi * 18.0 * u + 0.18 * np.sin(twopi * 2.0 * v)
    p2 = twopi * 46.0 * u + 0.7 + 0.14 * np.cos(twopi * 3.0 * v)
    p3 = twopi * 96.0 * u + 1.5 + 0.10 * np.sin(twopi * 5.0 * v)
    p4 = twopi * 176.0 * u + 2.3

    dh_du = (
        0.26 * np.cos(p1)
        + 0.24 * np.cos(p2)
        + 0.20 * np.cos(p3)
        + 0.14 * np.cos(p4)
    )
    dh_dv = (
        0.035 * np.cos(p1) * np.cos(twopi * 2.0 * v)
        - 0.030 * np.cos(p2) * np.sin(twopi * 3.0 * v)
    )

    nx = -dh_du * 0.55
    ny = -dh_dv * 0.35
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    rgba = np.stack([
        0.5 + 0.5 * nx,
        0.5 + 0.5 * ny,
        0.5 + 0.5 * nz,
        np.ones_like(nx),
    ], axis=-1).astype(np.float32)
    return _save_rgba_png("hair_normal", rgba, out_dir, colorspace="Non-Color")


def generate_fabric_normal_texture(out_dir: str, size: int = 512) -> bpy.types.Image:
    """Generate a seamless tileable fine Victorian 2/2 diagonal twill weave normal map (Non-Color)."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / size
    v = 1.0 - y / size
    twopi = 2.0 * math.pi

    # Exact integer frequencies guarantee 100% seamless UV tiling!
    # Diagonal 2/2 twill ribs + orthogonal spun-cotton warp/weft micro-threads
    twill_phase = twopi * (64.0 * u + 64.0 * v)
    warp_phase = twopi * 128.0 * u
    weft_phase = twopi * 128.0 * v

    dh_du = 0.32 * np.cos(twill_phase) + 0.18 * np.cos(warp_phase) * (0.6 + 0.4 * np.sin(weft_phase))
    dh_dv = 0.32 * np.cos(twill_phase) + 0.18 * np.cos(weft_phase) * (0.6 + 0.4 * np.sin(warp_phase))

    nx = -dh_du * 0.38
    ny = -dh_dv * 0.38
    nz = np.ones_like(nx)
    inv_len = 1.0 / np.sqrt(nx * nx + ny * ny + nz * nz)
    nx *= inv_len
    ny *= inv_len
    nz *= inv_len

    rgba = np.stack([
        0.5 + 0.5 * nx,
        0.5 + 0.5 * ny,
        0.5 + 0.5 * nz,
        np.ones_like(nx),
    ], axis=-1).astype(np.float32)
    return _save_rgba_png("fabric_normal", rgba, out_dir, colorspace="Non-Color")


def generate_apron_whale_texture(out_dir: str, size: int = 2048) -> bpy.types.Image:
    """Paint 2K white cotton maid apron texture with soft drape AO, eyelet border & crisp cute whale + 3-drop spout."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)
    v = 1.0 - y / (size - 1)

    # 1. Porcelain-milk Victorian cotton weave + sculptural cool-lavender anime diagonal drapery folds
    # (#ECF1FA base + #C8D6F0/#DAE4F7 anime folds prevent #FFFFFF blowout under 360-deg Studio World!)
    base_white = _srgb_hex("#ECF1FA")
    fold_deep = _srgb_hex("#C6D5EF")
    fold_soft = _srgb_hex("#DAE4F7")
    border_ao_col = _srgb_hex("#C0D0EC")
    weave = 0.0040 * (np.sin(u * 680.0) * np.sin(v * 680.0)) + 0.0022 * np.sin((u + v) * 960.0)

    # Reference-exact diagonal anime cloth drapery wedges sweeping from gathered waist down across bib!
    t_top_d = np.clip(1.0 - v, 0.0, 1.0)
    # Left-sweeping anime cel fold wedge (from u=0.45 at waist -> u=0.29 at mid-lower bib, crisp inner edge)
    u_f1 = 0.455 - 0.235 * t_top_d
    d_f1 = u - u_f1
    wedge1 = (
        _smoothstep(-0.012, 0.006, d_f1)
        * (1.0 - _smoothstep(0.022, 0.095 + 0.045 * t_top_d, d_f1))
        * _smoothstep(0.99, 0.88, v)
        * _smoothstep(0.28, 0.52, v)
    )
    # Center-sweeping anime cel fold wedge (from u=0.525 at waist -> u=0.445 at mid bib, crisp right edge)
    u_f2 = 0.528 - 0.115 * t_top_d
    d_f2 = u_f2 - u
    wedge2 = (
        _smoothstep(-0.010, 0.007, d_f2)
        * (1.0 - _smoothstep(0.018, 0.082 + 0.035 * t_top_d, d_f2))
        * _smoothstep(0.99, 0.86, v)
        * _smoothstep(0.34, 0.56, v)
    )
    # Right-sweeping diagonal fold accent (from u=0.585 at waist -> u=0.705 at lower-right bib)
    u_f3 = 0.585 + 0.175 * t_top_d
    d_f3 = u_f3 - u
    wedge3 = (
        _smoothstep(-0.014, 0.008, d_f3)
        * (1.0 - _smoothstep(0.016, 0.072 + 0.030 * t_top_d, d_f3))
        * _smoothstep(0.97, 0.82, v)
        * _smoothstep(0.30, 0.54, v)
    )
    # Soft secondary vertical cotton billows across mid/upper bib
    drape_soft = (
        (0.5 + 0.5 * np.cos((u - 0.5) * math.pi * 6.5 - 0.30))
        * _smoothstep(0.96, 0.35, v)
        * _smoothstep(0.14, 0.34, v)
        * np.exp(-(((u - 0.5) / 0.38) ** 2))
    )
    # Keep whale emblem background clean & luminous
    whale_clear = 1.0 - 0.75 * np.exp(-(((u - WHALE_UV_CENTER[0]) / 0.16) ** 2 + ((v - WHALE_UV_CENTER[1]) / 0.13) ** 2))

    cel_w = np.clip((0.88 * wedge1 + 0.82 * wedge2 + 0.68 * wedge3) * whale_clear, 0.0, 1.0)
    soft_w = np.clip(0.42 * drape_soft * whale_clear, 0.0, 1.0)

    rgb = base_white[None, None, :] * (1.0 - soft_w[:, :, None]) + fold_soft[None, None, :] * soft_w[:, :, None]
    rgb = rgb * (1.0 - 0.78 * cel_w[:, :, None]) + fold_deep[None, None, :] * (0.78 * cel_w[:, :, None]) + weave[:, :, None]

    # Crisp anime gather pleats right beneath the waistband (v in [0.85, 1.0])
    waist_ao = _smoothstep(0.84, 0.99, v) * (0.52 + 0.48 * np.abs(np.sin((u - 0.5) * math.pi * 13.0)))
    rgb = rgb * (1.0 - 0.56 * waist_ao[:, :, None]) + border_ao_col[None, None, :] * (0.56 * waist_ao[:, :, None])

    # 2. Delicate twin-needle hem stitch, crisp U-border shade cushion & scalloped broderie-anglaise eyelet trim!
    # Matched 1:1 to Outfit_Apron_Bib UV perimeter (|u - 0.5| <= 0.355) so border hugs right inside U-ruffle!
    u_rel = np.abs(u - 0.5) / 0.355
    v_border = 0.385 * (np.clip(u_rel, 0.0, 1.25) ** 2.12)
    d_hem = v - v_border

    stitch_col = _srgb_hex("#8D9FC8")
    eyelet_col = _srgb_hex("#7F93BF")
    in_apron_u = 1.0 - _smoothstep(0.345, 0.385, np.abs(u - 0.5))

    # Crisp cool-lavender inner-hem border shade along the U-hem so the white scalloped ruffle & stitches pop!
    hem_ao = (1.0 - _smoothstep(0.008, 0.052, np.maximum(0.0, d_hem))) * _smoothstep(-0.015, 0.002, d_hem) * in_apron_u
    inner_band = np.exp(-((d_hem - 0.036) / 0.011) ** 2) * in_apron_u
    side_ao = _smoothstep(0.27, 0.36, np.abs(u - 0.5)) * in_apron_u
    edge_ao = np.clip(0.58 * hem_ao + 0.28 * inner_band + 0.42 * side_ao, 0.0, 0.68)
    rgb = rgb * (1.0 - edge_ao[:, :, None]) + border_ao_col[None, None, :] * edge_ao[:, :, None]
    rgb = np.clip(rgb, 0.0, 1.0)

    # Crisp twin-needle hem line + scalloped inner lace arch + tiny broderie eyelet dots
    arc_s = (u - 0.5) * 52.0 + 0.15 * v
    scallop_wave = 0.0055 * np.abs(np.sin(arc_s * math.pi))
    stitch1 = np.exp(-((d_hem - 0.030) / 0.0015) ** 2) * in_apron_u
    stitch2 = np.exp(-((d_hem - (0.016 + scallop_wave)) / 0.0014) ** 2) * in_apron_u

    cell_x = (arc_s % 1.0) - 0.5
    cell_y = (d_hem - 0.023) / 0.0042
    eyelet_r = np.sqrt((cell_x / 0.16) ** 2 + cell_y ** 2)
    eyelet_ring = np.exp(-((eyelet_r - 0.85) / 0.25) ** 2) * (1.0 - _smoothstep(0.335, 0.375, np.abs(u - 0.5)))
    eyelet_hole = (1.0 - _smoothstep(0.55, 0.80, eyelet_r)) * (1.0 - _smoothstep(0.335, 0.375, np.abs(u - 0.5)))

    trim_mask = np.clip(0.80 * stitch1 + 0.86 * stitch2 + 0.74 * eyelet_ring, 0.0, 1.0)
    rgb = rgb * (1.0 - trim_mask[:, :, None]) + stitch_col[None, None, :] * trim_mask[:, :, None]
    rgb = rgb * (1.0 - 0.68 * eyelet_hole[:, :, None]) + eyelet_col[None, None, :] * (0.68 * eyelet_hole[:, :, None])

    # 3. Super-crisp 1.55x larger right-facing cute dark-navy whale + grooved pale belly + 3-droplet water spout!
    # Shared exact UV coordinates with Outfit_Apron_WhaleRelief 3D embossed submesh!
    x0, x1 = int(0.14 * size), int(0.62 * size)
    y0, y1 = int((1.0 - 0.42) * size), int((1.0 - 0.02) * size)

    u_roi = u[y0:y1, x0:x1]
    v_roi = v[y0:y1, x0:x1]
    rgb_roi = rgb[y0:y1, x0:x1].copy()

    # wx < 0 is viewer's RIGHT (+u, round whale head); wx > 0 is viewer's LEFT (-u, upturned tail flukes)
    wx = -(u_roi - WHALE_UV_CENTER[0]) / WHALE_UV_SCALE
    wy = (v_roi - WHALE_UV_CENTER[1]) / WHALE_UV_SCALE

    whale_col = _srgb_hex("#253052")
    whale_hi = _srgb_hex("#354675")
    belly_col = _srgb_hex("#DCE8FA")
    groove_col = _srgb_hex("#6D86B5")
    spout_col = _srgb_hex("#4567A2")
    drop_hi = _srgb_hex("#7AA4DE")

    # Chubby rounded whale head & body (right side wx in [-0.88, 0.35])
    bx = wx + 0.25
    by = wy + 0.05 - 0.075 * (np.clip(bx, -1.0, 1.0) ** 2)
    body_r = np.sqrt((bx / 0.63) ** 2 + (by / 0.41) ** 2)
    body_r = np.where(wy < -0.265, body_r + (-0.265 - wy) * 2.15, body_r)
    body_mask = 1.0 - _smoothstep(0.982, 1.006, body_r)

    # Sweeping upturned tail peduncle curving gracefully up to viewer's left (wx in [0.08, 0.78])
    tail_dist = np.full_like(wx, 10.0)
    n_t = 64
    for k in range(n_t):
        tk = k / (n_t - 1)
        cx = 0.09 + 0.65 * tk
        cy = -0.115 + 0.60 * (tk ** 1.62)
        rad = 0.255 * (1.0 - 0.70 * tk) + 0.012
        d = np.sqrt((wx - cx) ** 2 + (wy - cy) ** 2) / rad
        tail_dist = np.minimum(tail_dist, d)
    tail_mask = 1.0 - _smoothstep(0.96, 1.015, tail_dist)

    # Twin cute crescent tail flukes at top of peduncle (cx ~ 0.74, cy ~ 0.49)
    fx1 = (wx - 0.60) * math.cos(0.58) + (wy - 0.58) * math.sin(0.58)
    fy1 = -(wx - 0.60) * math.sin(0.58) + (wy - 0.58) * math.cos(0.58)
    fluke1 = 1.0 - _smoothstep(0.93, 1.01, np.sqrt((fx1 / 0.25) ** 2 + ((fy1 - 0.02 * fx1 * fx1) / 0.098) ** 2))

    fx2 = (wx - 0.88) * math.cos(-0.48) + (wy - 0.53) * math.sin(-0.48)
    fy2 = -(wx - 0.88) * math.sin(-0.48) + (wy - 0.53) * math.cos(-0.48)
    fluke2 = 1.0 - _smoothstep(0.93, 1.01, np.sqrt((fx2 / 0.25) ** 2 + ((fy2 - 0.02 * fx2 * fx2) / 0.098) ** 2))

    # Cute side pectoral flipper
    px_f = (wx + 0.16) * math.cos(0.52) + (wy + 0.26) * math.sin(0.52)
    py_f = -(wx + 0.16) * math.sin(0.52) + (wy + 0.26) * math.cos(0.52)
    pec_mask = 1.0 - _smoothstep(0.92, 1.02, np.sqrt((px_f / 0.20) ** 2 + (py_f / 0.082) ** 2))

    whale_total = np.clip(np.maximum.reduce([body_mask, tail_mask, fluke1, fluke2, pec_mask]), 0.0, 1.0)

    # Subtle top-edge embroidery thread sheen on whale forehead/back
    top_sheen = np.exp(-((body_r - 0.86) / 0.10) ** 2) * _smoothstep(0.0, 0.35, wy) * body_mask
    w_fill = whale_col[None, None, :] * (1.0 - 0.38 * top_sheen[:, :, None]) + whale_hi[None, None, :] * (0.38 * top_sheen[:, :, None])

    # Pale ice-blue rorqual belly patch + 3 delicate curved ventral belly grooves
    belly_r = np.sqrt(((wx + 0.38) / 0.46) ** 2 + ((wy + 0.225) / 0.195) ** 2)
    belly_mask = (1.0 - _smoothstep(0.92, 1.00, belly_r)) * body_mask
    groove_wave = np.sin((wy + 0.23 - 0.08 * ((wx + 0.38) ** 2)) * 68.0)
    grooves = (1.0 - _smoothstep(0.0, 0.32, np.abs(groove_wave))) * belly_mask * _smoothstep(0.92, 0.70, belly_r)

    rgb_roi = rgb_roi * (1.0 - whale_total[:, :, None]) + w_fill * whale_total[:, :, None]
    rgb_roi = rgb_roi * (1.0 - 0.90 * belly_mask[:, :, None]) + belly_col[None, None, :] * (0.90 * belly_mask[:, :, None])
    rgb_roi = rgb_roi * (1.0 - 0.55 * grooves[:, :, None]) + groove_col[None, None, :] * (0.55 * grooves[:, :, None])
    # Re-stamp pectoral fin cleanly on top of belly so flipper stands out crisply!
    pec_rim = np.exp(-((np.sqrt((px_f / 0.20) ** 2 + (py_f / 0.082) ** 2) - 0.96) / 0.08) ** 2) * belly_mask
    rgb_roi = rgb_roi * (1.0 - pec_mask[:, :, None]) + whale_col[None, None, :] * pec_mask[:, :, None]
    rgb_roi = rgb_roi * (1.0 - 0.55 * pec_rim[:, :, None]) + belly_col[None, None, :] * (0.55 * pec_rim[:, :, None])

    # Cute crisp white eye dot + tiny happy shine on whale's head
    eye_d = np.sqrt(((wx + 0.57) / 0.056) ** 2 + ((wy + 0.025) / 0.056) ** 2)
    eye_m = (1.0 - _smoothstep(0.80, 1.02, eye_d)) * body_mask
    rgb_roi = rgb_roi * (1.0 - eye_m[:, :, None]) + np.ones((1, 1, 3), dtype=np.float32) * eye_m[:, :, None]

    # Joyful fountain water spout + 3 crisp teardrop water droplets above blowhole!
    spout_mask = np.zeros_like(wx)
    for side in (-1.0, 1.0):
        for k in range(40):
            tk = k / 39.0
            sx = -0.30 + side * (0.025 + 0.25 * (tk ** 1.48))
            sy = 0.39 + 0.35 * math.sin(tk * 2.38)
            rad_s = 0.026 * (1.0 - 0.25 * tk)
            d = np.sqrt((wx - sx) ** 2 + (wy - sy) ** 2) / rad_s
            spout_mask = np.maximum(spout_mask, 1.0 - _smoothstep(0.82, 1.06, d))

    # 3 cute teardrop water droplets (center-high, left-side, right-side with crisp air gap!)
    droplet_specs = [
        (-0.30, 0.84, 0.038, 0.058, 0.0),     # Center high droplet
        (-0.67, 0.58, 0.034, 0.050, -0.65),   # Right droplet (viewer's right)
        (0.07, 0.58, 0.034, 0.050, 0.65),     # Left droplet (viewer's left)
    ]
    drop_mask = np.zeros_like(wx)
    for dx0, dy0, rw_d, rh_d, ang_d in droplet_specs:
        qx = (wx - dx0) * math.cos(ang_d) + (wy - dy0) * math.sin(ang_d)
        qy = -(wx - dx0) * math.sin(ang_d) + (wy - dy0) * math.cos(ang_d)
        # Taper top of droplet into a cute teardrop point
        taper_x = rw_d * (1.0 - 0.35 * np.clip(qy / rh_d, -0.8, 1.0))
        dd = np.sqrt((qx / (taper_x + 1e-5)) ** 2 + (qy / rh_d) ** 2)
        drop_mask = np.maximum(drop_mask, 1.0 - _smoothstep(0.85, 1.04, dd))

    total_spout = np.clip(np.maximum(spout_mask, drop_mask), 0.0, 1.0)
    spout_rgb = spout_col[None, None, :] * (1.0 - 0.35 * drop_mask[:, :, None]) + drop_hi[None, None, :] * (0.35 * drop_mask[:, :, None])
    rgb_roi = rgb_roi * (1.0 - total_spout[:, :, None]) + spout_rgb * total_spout[:, :, None]

    rgb[y0:y1, x0:x1] = rgb_roi
    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((size, size, 1), dtype=np.float32)], axis=-1)
    return _save_rgba_png("apron_whale", rgba, out_dir, colorspace="sRGB")


def generate_skirt_fabric_texture(out_dir: str, size: int = 2048) -> bpy.types.Image:
    """Paint 2K couture split maid skirt texture with pinstripes, double piping & botanical filigree."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)
    v = 1.0 - y / (size - 1)

    col_navy = _srgb_hex("#222943")
    col_navy_fold = _srgb_hex("#2B3454")
    col_blue = _srgb_hex("#4568A3")
    col_blue_shd = _srgb_hex("#38568B")
    col_stripe = _srgb_hex("#80A5DC")
    col_trim = _srgb_hex("#E6ECF8")
    col_trim_sub = _srgb_hex("#A7B6D6")
    col_emb_champagne = _srgb_hex("#DDD7CE")
    col_emb_silver = _srgb_hex("#AEBBD8")

    # Center front panel mask: u in [0.415, 0.585]
    dist_from_front = np.abs(u - 0.5)
    in_center = 1.0 - _smoothstep(0.0846, 0.0854, dist_from_front)

    # Crisp tailored pale-blue vertical pinstripes inside front center panel (17 crisp fine lines!)
    stripe_phase = (u - 0.5) / 0.170 * 16.0  # 16 intervals across width 0.170
    stripe_dist = np.abs((stripe_phase + 0.5) % 1.0 - 0.5)
    pinstripe = (1.0 - _smoothstep(0.025, 0.055, stripe_dist)) * 0.56
    # Secondary ultra-fine companion hairline next to each pinstripe
    sub_dist = np.abs((stripe_phase - 0.09 + 0.5) % 1.0 - 0.5)
    pinstripe += (1.0 - _smoothstep(0.015, 0.038, sub_dist)) * 0.18

    # Soft vertical box-pleat shading across front blue panel
    pleat_wave = 0.5 + 0.5 * np.cos((u - 0.5) * math.pi * 47.0)
    center_base = (
        col_blue_shd[None, None, :] * (1.0 - 0.72 * pleat_wave[:, :, None])
        + col_blue[None, None, :] * (0.72 * pleat_wave[:, :, None])
    )
    center_rgb = center_base * (1.0 - np.clip(pinstripe, 0.0, 0.65)[:, :, None]) + col_stripe[None, None, :] * np.clip(pinstripe, 0.0, 0.65)[:, :, None]

    # Midnight indigo-navy split overskirt with subtle vertical drape luster & seam shadow on blue panel
    drape_sheen = 0.5 + 0.5 * np.cos(u * 2.0 * math.pi * 12.0)
    navy_rgb = (
        col_navy[None, None, :] * (1.0 - 0.35 * drape_sheen[:, :, None])
        + col_navy_fold[None, None, :] * (0.35 * drape_sheen[:, :, None])
    )

    rgb = navy_rgb * (1.0 - in_center[:, :, None]) + center_rgb * in_center[:, :, None]

    # Subtle ambient-occlusion drop shadow cast by the navy overskirt onto the edge of the blue front panel
    over_ao = np.exp(-((0.0850 - dist_from_front) / 0.0055) ** 2) * in_center
    rgb = rgb * (1.0 - 0.28 * over_ao[:, :, None])

    # Razor-crisp double white-silver piping along the vertical split overskirt seams (dist_from_front >= 0.085)
    seam_line1 = np.exp(-((dist_from_front - 0.0864) / 0.00105) ** 2)
    seam_line2 = np.exp(-((dist_from_front - 0.0906) / 0.00080) ** 2) * 0.78
    rgb = rgb * (1.0 - 0.92 * seam_line1[:, :, None]) + col_trim[None, None, :] * (0.92 * seam_line1[:, :, None])
    rgb = rgb * (1.0 - 0.78 * seam_line2[:, :, None]) + col_trim_sub[None, None, :] * (0.78 * seam_line2[:, :, None])

    # Crisp double hem border lines near bottom (v = 0.016 and v = 0.026)
    hem_line1 = np.exp(-((v - 0.0165) / 0.0016) ** 2)
    hem_line2 = np.exp(-((v - 0.0265) / 0.0010) ** 2) * 0.78
    hem_trim = np.clip(hem_line1 + hem_line2, 0.0, 1.0)
    rgb = rgb * (1.0 - 0.86 * hem_trim[:, :, None]) + col_trim[None, None, :] * (0.86 * hem_trim[:, :, None])

    # =========================================================================
    # HIGH-RESOLUTION VICTORIAN BOTANICAL SCROLL, FLEUR-DE-LIS & FILIGREE HEM
    # Evaluated in aspect-corrected metric cell space on bottom band v in [0.02, 0.18]
    # =========================================================================
    y_band0 = int((1.0 - 0.185) * size)
    u_b = u[y_band0:, :]
    v_b = v[y_band0:, :]
    rgb_b = rgb[y_band0:, :].copy()

    # 16 repeating botanical medallions around the 2.20m skirt circumference:
    # Each cell has width ~0.137m; skirt height is ~0.715m -> metric Y in cell units: cy = (v - 0.030) * 5.2!
    n_rep = 16.0
    cx = ((u_b * n_rep) % 1.0) - 0.5   # [-0.5, +0.5] symmetric metric cell X
    ax = np.abs(cx)                    # [0.0, 0.5] mirror-symmetric half-cell X for baroque botanical medallions!
    cy = (v_b - 0.030) * 5.20          # [0.0, ~0.80] aspect-true metric cell Y!

    # 1. Flowing Baroque S-scroll vine arches (primary + counter-scroll) using polyline SDF
    sdf_vine = np.full_like(ax, 10.0)
    # Primary S-vine sweeping from bottom-outer (0.50, 0.08) -> mid-arch (0.24, 0.27) -> center base (0.00, 0.13)
    n_vseg = 24
    prev_vx, prev_vy = 0.0, 0.13
    for k in range(1, n_vseg + 1):
        tk = k / n_vseg
        vx_k = 0.50 * tk
        vy_k = 0.195 + 0.085 * math.sin(tk * math.pi - 0.45) - 0.045 * math.cos(tk * 2.0 * math.pi)
        if k > 1:
            sdf_vine = np.minimum(sdf_vine, _seg_dist(ax, cy, prev_vx, prev_vy, vx_k, vy_k))
        prev_vx, prev_vy = vx_k, vy_k

    # Spiraling involute tendril curl #1 (curling inward around (0.17, 0.34))
    sdf_curl = np.full_like(ax, 10.0)
    for k in range(28):
        t0 = k / 27.0
        t1 = (k + 1) / 27.0
        ang0 = -0.6 + 4.4 * t0
        ang1 = -0.6 + 4.4 * t1
        r0 = 0.115 * (1.0 - 0.78 * t0)
        r1 = 0.115 * (1.0 - 0.78 * t1)
        sdf_curl = np.minimum(
            sdf_curl,
            _seg_dist(ax, cy, 0.165 + r0 * math.cos(ang0), 0.335 + r0 * math.sin(ang0),
                      0.165 + r1 * math.cos(ang1), 0.335 + r1 * math.sin(ang1)),
        )

    # Spiraling involute tendril curl #2 (lower outer scroll around (0.37, 0.18))
    for k in range(24):
        t0 = k / 23.0
        t1 = (k + 1) / 23.0
        ang0 = 2.4 - 4.2 * t0
        ang1 = 2.4 - 4.2 * t1
        r0 = 0.092 * (1.0 - 0.76 * t0)
        r1 = 0.092 * (1.0 - 0.76 * t1)
        sdf_curl = np.minimum(
            sdf_curl,
            _seg_dist(ax, cy, 0.375 + r0 * math.cos(ang0), 0.185 + r0 * math.sin(ang0),
                      0.375 + r1 * math.cos(ang1), 0.185 + r1 * math.sin(ang1)),
        )

    vine_stroke = 1.0 - _smoothstep(0.0075, 0.0145, sdf_vine)
    curl_stroke = (1.0 - _smoothstep(0.0055, 0.0120, sdf_curl)) * 0.90

    # 2. Central Victorian Fleur-de-Lis / Botanical Lily Blossom at (ax=0.0, cy=0.36)
    # Upright pointed center petal
    py_c = (cy - 0.385) / 0.115
    px_c = ax / (0.042 * np.clip(1.0 - 0.65 * py_c, 0.15, 1.3) * np.clip(1.0 + 0.8 * py_c, 0.15, 1.3))
    r_cpetal = np.sqrt(px_c ** 2 + py_c ** 2)
    lily_center = np.exp(-((r_cpetal - 0.82) / 0.22) ** 2) + 0.55 * (1.0 - _smoothstep(0.55, 0.92, r_cpetal))

    # Curved side lily petals + pointed acanthus leaflets along the scroll
    leaf_motifs = [
        # (x0, y0, len_l, wid_l, angle_rad)
        (0.068, 0.345, 0.095, 0.032, 0.72),     # Fleur-de-lis upper side petal
        (0.055, 0.255, 0.072, 0.024, 1.18),     # Fleur-de-lis lower calyx leaf
        (0.255, 0.295, 0.078, 0.026, 0.45),     # Mid-vine upper acanthus leaf
        (0.285, 0.175, 0.072, 0.024, -0.58),    # Mid-vine lower acanthus leaf
        (0.455, 0.285, 0.082, 0.028, -0.35),    # Outer crest blossom petal
        (0.500, 0.325, 0.088, 0.028, 0.00),     # Secondary medallion upright bud at cell boundary!
    ]
    leaves_mask = lily_center.copy()
    for lx0, ly0, llen, lwid, lang in leaf_motifs:
        dx_l = ax - lx0
        dy_l = cy - ly0
        rx_l = dx_l * math.cos(lang) + dy_l * math.sin(lang)
        ry_l = -dx_l * math.sin(lang) + dy_l * math.cos(lang)
        # Pointed botanical leaf profile
        t_tip = np.clip(rx_l / llen, -1.0, 1.0)
        w_env = lwid * np.clip(1.0 - 0.72 * (t_tip ** 2), 0.12, 1.0)
        lr = np.sqrt((rx_l / llen) ** 2 + (ry_l / w_env) ** 2)
        leaf_filigree = np.exp(-((lr - 0.80) / 0.22) ** 2) * 0.88 + 0.42 * (1.0 - _smoothstep(0.50, 0.88, lr))
        leaves_mask = np.maximum(leaves_mask, leaf_filigree)

    # 3. Delicate 4-point star sparkles & tiny pearl dots floating above the botanical scroll
    pearl_specs = [
        (0.000, 0.545, 0.028, True),    # Star sparkle above center lily!
        (0.165, 0.485, 0.016, False),   # Pearl dot above spiral
        (0.325, 0.415, 0.022, True),    # Secondary star twinkle
        (0.500, 0.455, 0.018, False),   # Pearl dot above boundary bud
        (0.095, 0.135, 0.014, False),   # Lower filigree pearl
        (0.255, 0.085, 0.015, False),   # Lower arch pearl
    ]
    pearls = np.zeros_like(ax)
    for px0, py0, prad, is_star in pearl_specs:
        dpx = np.abs(ax - px0) / prad
        dpy = np.abs(cy - py0) / prad
        if is_star:
            sd = (dpx ** 0.58 + dpy ** 0.58)
            pearls = np.maximum(pearls, 1.0 - _smoothstep(0.55, 1.08, sd))
        else:
            pd = np.sqrt(dpx ** 2 + dpy ** 2)
            pearls = np.maximum(pearls, 1.0 - _smoothstep(0.68, 1.05, pd))

    band_fade = _smoothstep(0.028, 0.036, v_b) * (1.0 - _smoothstep(0.145, 0.175, v_b))
    embroidery = np.clip((vine_stroke + curl_stroke + 0.88 * leaves_mask + 0.95 * pearls) * band_fade, 0.0, 1.0)

    # Subtle satin-stitch vertical gradient so champagne-silver threads gleam!
    in_c_b = in_center[y_band0:, :]
    emb_col = (
        col_emb_champagne[None, None, :] * (1.0 - 0.42 * in_c_b[:, :, None])
        + col_emb_silver[None, None, :] * (0.42 * in_c_b[:, :, None])
    )
    rgb_b = rgb_b * (1.0 - 0.84 * embroidery[:, :, None]) + emb_col * (0.84 * embroidery[:, :, None])
    rgb[y_band0:, :] = rgb_b

    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((size, size, 1), dtype=np.float32)], axis=-1)
    return _save_rgba_png("skirt_fabric", rgba, out_dir, colorspace="sRGB")


def generate_face_skin_texture(out_dir: str, size: int = 1024) -> bpy.types.Image:
    """Paint warm porcelain-peach anime face skin with high apple-cheek blush, hash ticks & nose/lip warmth."""
    y, x = np.mgrid[0:size, 0:size].astype(np.float32)
    u = x / (size - 1)        # u=0.5 is front face center; upper apple cheeks under outer lashes at u=0.408 & u=0.592
    v = 1.0 - y / (size - 1)  # Head_Mesh exact v: EYE_Z(1.402)~0.358, apple cheeks(1.383..1.395)~0.323, NOSE_Z(1.378)~0.292, MOUTH_Z(1.363)~0.250

    skin_base = _srgb_hex("#FFE9E0")
    skin_forehead = _srgb_hex("#FFF0E8")
    blush_col = _srgb_hex("#FF9098")
    warm_glow_col = _srgb_hex("#FFA4A0")
    slash_col = _srgb_hex("#EC6474")

    # Subtle translucent forehead-to-cheek complexion luminosity
    t_top = _smoothstep(0.35, 0.68, v)
    rgb = (
        skin_base[None, None, :] * (1.0 - 0.45 * t_top[:, :, None])
        + skin_forehead[None, None, :] * (0.45 * t_top[:, :, None])
    )

    # Soft airbrushed rosy cheek blush ovals high on the upper apple cheeks right under the outer lower lashes!
    def cheek_oval(cx: float, cy: float, tilt: float) -> np.ndarray:
        du = u - cx
        dv = v - cy
        ru = du * math.cos(tilt) + dv * math.sin(tilt)
        rv = -du * math.sin(tilt) + dv * math.cos(tilt)
        return np.exp(-((ru / 0.048) ** 2 + (rv / 0.025) ** 2))

    b_right_cheek = cheek_oval(0.408, 0.323, -0.12)
    b_left_cheek = cheek_oval(0.592, 0.323, 0.12)

    # Delicate warm nose-tip glow aligned with NOSE_Z=1.378 (v ~ 0.292) & subtle lip warmth at MOUTH_Z=1.363 (v ~ 0.250)
    b_nose = 0.34 * np.exp(-(((u - 0.50) / 0.020) ** 2 + ((v - 0.292) / 0.013) ** 2))
    b_lip = 0.14 * np.exp(-(((u - 0.50) / 0.034) ** 2 + ((v - 0.250) / 0.016) ** 2))

    cheek_blush = np.clip(0.58 * (b_right_cheek + b_left_cheek), 0.0, 0.64)
    center_warmth = np.clip(b_nose + b_lip, 0.0, 0.38)

    rgb = rgb * (1.0 - cheek_blush[:, :, None]) + blush_col[None, None, :] * cheek_blush[:, :, None]
    rgb = rgb * (1.0 - center_warmth[:, :, None]) + warm_glow_col[None, None, :] * center_warmth[:, :, None]

    # Cute anime diagonal blush hash ticks nestled high on the upper apple cheeks right beneath the outer lower lashes!
    slashes = np.zeros_like(u)
    for cx, side_s in ((0.406, -1.0), (0.594, 1.0)):
        for idx_s, dx in enumerate((-0.012, 0.0, 0.012)):
            len_s = 0.0082 if idx_s == 1 else 0.0066
            du = u - (cx + dx)
            dv = v - 0.326
            ang = 0.40
            rx = du * math.cos(ang) + dv * math.sin(ang)
            ry = -du * math.sin(ang) + dv * math.cos(ang)
            s = 1.0 - _smoothstep(0.62, 1.06, np.sqrt((rx / 0.0021) ** 2 + (ry / len_s) ** 2))
            slashes = np.maximum(slashes, s)

    rgb = rgb * (1.0 - 0.42 * slashes[:, :, None]) + slash_col[None, None, :] * (0.42 * slashes[:, :, None])

    rgba = np.concatenate([np.clip(rgb, 0.0, 1.0), np.ones((size, size, 1), dtype=np.float32)], axis=-1)
    return _save_rgba_png("face_skin", rgba, out_dir, colorspace="sRGB")


def generate_all_textures(out_dir: str) -> dict[str, bpy.types.Image]:
    """Generate and pack all 7 high-resolution color & Non-Color normal textures."""
    return {
        "eye_iris": generate_eye_iris_texture(out_dir),
        "apron_whale": generate_apron_whale_texture(out_dir),
        "skirt_fabric": generate_skirt_fabric_texture(out_dir),
        "hair_gradient": generate_hair_gradient_texture(out_dir),
        "hair_normal": generate_hair_normal_texture(out_dir),
        "fabric_normal": generate_fabric_normal_texture(out_dir),
        "face_skin": generate_face_skin_texture(out_dir),
    }


if __name__ == "__main__":
    tex_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "output", "textures")
    generate_all_textures(tex_dir)
    print("Generated textures in:", tex_dir)
