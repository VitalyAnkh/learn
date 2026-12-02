use std::fmt::Write;
use std::fs;
use std::path::Path;

#[inline]
fn dot3(a: [f64; 3], b: [f64; 3]) -> f64 {
    a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
}

#[inline]
fn add3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] + b[0], a[1] + b[1], a[2] + b[2]]
}

#[inline]
fn sub3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [a[0] - b[0], a[1] - b[1], a[2] - b[2]]
}

#[inline]
fn scale3(a: [f64; 3], s: f64) -> [f64; 3] {
    [a[0] * s, a[1] * s, a[2] * s]
}

#[inline]
fn cross3(a: [f64; 3], b: [f64; 3]) -> [f64; 3] {
    [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]
}

#[inline]
fn norm3(a: [f64; 3]) -> [f64; 3] {
    let len = dot3(a, a).sqrt().max(1e-12);
    scale3(a, 1.0 / len)
}

pub struct Framebuffer {
    pub width: usize,
    pub height: usize,
    /// RGB bytes (`width * height * 3`)
    pub rgb: Vec<u8>,
}

impl Framebuffer {
    pub fn save_ppm(&self, path: &Path) -> Result<(), String> {
        let header = format!("P6\n{} {}\n255\n", self.width, self.height);
        let mut bytes = Vec::with_capacity(header.len() + self.rgb.len());
        bytes.extend_from_slice(header.as_bytes());
        bytes.extend_from_slice(&self.rgb);
        fs::write(path, bytes).map_err(|e| format!("Failed to write {}: {e}", path.display()))
    }

    /// Renders the framebuffer to an ANSI 24-bit TrueColor string using Unicode upper-half blocks (`▀`),
    /// packing 2 vertical pixels per terminal character cell!
    pub fn to_ansi_truecolor(&self) -> String {
        let mut out = String::with_capacity(self.width * self.height * 16);
        let rows = self.height / 2;
        for row in 0..rows {
            let y_top = row * 2;
            let y_bot = y_top + 1;
            for x in 0..self.width {
                let idx_top = (y_top * self.width + x) * 3;
                let idx_bot = (y_bot * self.width + x) * 3;
                let (rt, gt, bt) = (self.rgb[idx_top], self.rgb[idx_top + 1], self.rgb[idx_top + 2]);
                let (rb, gb, bb) = (self.rgb[idx_bot], self.rgb[idx_bot + 1], self.rgb[idx_bot + 2]);
                let _ = write!(
                    out,
                    "\x1b[38;2;{rt};{gt};{bt}m\x1b[48;2;{rb};{gb};{bb}m▀"
                );
            }
            out.push_str("\x1b[0m\n");
        }
        out
    }
}

/// High-precision 3D Raymarcher using Morpho's **exact analytical gradient `∇f`** for surface normals!
pub fn raymarch_scene<F>(width: usize, height: usize, time_t: f64, eval_fg: F) -> Framebuffer
where
    F: Fn([f64; 4]) -> [f64; 4],
{
    let cam_pos = [2.25, 1.55, 2.55];
    let target = [0.0, -0.05, 0.0];
    let fwd = norm3(sub3(target, cam_pos));
    let right = norm3(cross3(fwd, [0.0, 1.0, 0.0]));
    let up = cross3(right, fwd);
    let light_dir = norm3([0.62, 0.78, 0.48]);
    let fill_dir = norm3([-0.7, 0.25, -0.5]);

    let mut rgb = vec![0u8; width * height * 3];
    let aspect = (width as f64) / (height as f64);

    for py in 0..height {
        for px in 0..width {
            // 2x2 rotated-grid supersampling when high-res (>= 320), 1spp for tiny terminal previews
            let samples: &[(f64, f64)] = if width >= 300 {
                &[(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)]
            } else {
                &[(0.5, 0.5)]
            };

            let mut acc_col = [0.0_f64; 3];
            for &(ox, oy) in samples {
                let u = (((px as f64 + ox) / (width as f64)) * 2.0 - 1.0) * aspect;
                let v = 1.0 - ((py as f64 + oy) / (height as f64)) * 2.0;
                let rd = norm3(add3(add3(scale3(right, u * 0.72), scale3(up, v * 0.72)), fwd));

                let col = trace_ray(cam_pos, rd, time_t, light_dir, fill_dir, &eval_fg);
                acc_col = add3(acc_col, col);
            }
            let inv_s = 1.0 / (samples.len() as f64);
            let mut c = scale3(acc_col, inv_s);

            // ACES filmic tone mapping + sRGB gamma (1 / 2.2)
            for ch in &mut c {
                let x = (*ch).max(0.0);
                let mapped = (x * (2.51 * x + 0.03)) / (x * (2.43 * x + 0.59) + 0.14);
                *ch = mapped.clamp(0.0, 1.0).powf(1.0 / 2.2);
            }

            let out_idx = (py * width + px) * 3;
            rgb[out_idx] = (c[0] * 255.0 + 0.5) as u8;
            rgb[out_idx + 1] = (c[1] * 255.0 + 0.5) as u8;
            rgb[out_idx + 2] = (c[2] * 255.0 + 0.5) as u8;
        }
    }

    Framebuffer { width, height, rgb }
}

fn trace_ray<F>(
    ro: [f64; 3],
    rd: [f64; 3],
    time_t: f64,
    light_dir: [f64; 3],
    fill_dir: [f64; 3],
    eval_fg: &F,
) -> [f64; 3]
where
    F: Fn([f64; 4]) -> [f64; 4],
{
    let mut t = 0.05_f64;
    let t_max = 9.0_f64;
    let mut hit = false;
    let mut last_fg = [0.0_f64; 4];

    for _ in 0..110 {
        let p = add3(ro, scale3(rd, t));
        let fg = eval_fg([p[0], p[1], p[2], time_t]);
        let d = fg[0];
        if d.abs() < 0.0008 {
            hit = true;
            last_fg = fg;
            break;
        }
        // Conservative Lipschitz step relaxation (0.82) handles non-unit gradient deformations cleanly!
        t += d * 0.82;
        if t > t_max {
            break;
        }
    }

    // Sky / studio horizon gradient
    let sky_t = (0.5 * (rd[1] + 1.0)).clamp(0.0, 1.0);
    let bg = [
        0.025 + 0.055 * sky_t,
        0.035 + 0.085 * sky_t,
        0.065 + 0.145 * sky_t,
    ];

    if hit {
        let p = add3(ro, scale3(rd, t));
        // Exact analytical surface normal directly from Morpho's compiled gradient `(gx, gy, gz)`!
        let n = norm3([last_fg[1], last_fg[2], last_fg[3]]);

        // Soft shadow march along `light_dir`
        let mut shadow = 1.0_f64;
        let mut st = 0.025_f64;
        for _ in 0..36 {
            let sp = add3(p, scale3(light_dir, st));
            let sd = eval_fg([sp[0], sp[1], sp[2], time_t])[0];
            if sd < 0.0005 {
                shadow = 0.08;
                break;
            }
            shadow = shadow.min((10.0 * sd / st).clamp(0.08, 1.0));
            st += sd.clamp(0.015, 0.22);
            if st > 3.5 {
                break;
            }
        }

        // 5-tap ambient occlusion along analytical normal `n`
        let mut occ = 0.0_f64;
        let mut weight = 1.0_f64;
        for step in 1..=5 {
            let h = 0.045 * (step as f64);
            let ap = add3(p, scale3(n, h));
            let ad = eval_fg([ap[0], ap[1], ap[2], time_t])[0];
            occ += (h - ad).max(0.0) * weight;
            weight *= 0.65;
        }
        let ao = (1.0 - 2.4 * occ).clamp(0.12, 1.0);

        // Iridescent technical palette modulated smoothly by analytical normal orientation
        let base_albedo = [
            0.26 + 0.28 * (0.5 + 0.5 * n[0]),
            0.48 + 0.24 * (0.5 + 0.5 * n[1]),
            0.78 + 0.18 * (0.5 + 0.5 * n[2]),
        ];

        let diff_key = dot3(n, light_dir).max(0.0) * shadow;
        let diff_fill = dot3(n, fill_dir).max(0.0) * 0.28;
        let sky_amb = (0.5 + 0.5 * n[1]) * 0.22;

        let half_vec = norm3(sub3(light_dir, rd));
        let spec = dot3(n, half_vec).max(0.0).powi(42) * shadow * 0.85;
        let fresnel = (1.0 - dot3(n, scale3(rd, -1.0)).max(0.0)).powi(4) * 0.32;

        let lit_factor = (diff_key * 1.15 + diff_fill + sky_amb) * ao;
        let mut col = add3(
            scale3(base_albedo, lit_factor),
            [spec + fresnel * 0.4, spec + fresnel * 0.65, spec + fresnel * 1.0],
        );

        // Subtle exponential depth fog blending into studio backdrop
        let fog = (-0.045 * t * t).exp();
        col = add3(scale3(col, fog), scale3(bg, 1.0 - fog));
        return col;
    }

    // Check analytical ground plane `y = -1.25` for studio shadow catcher & grid!
    if rd[1] < -1e-4 {
        let tp = (-1.25 - ro[1]) / rd[1];
        if tp > 0.0 && tp < 12.0 {
            let p = add3(ro, scale3(rd, tp));
            let gx = (p[0] * 2.0).fract().abs();
            let gz = (p[2] * 2.0).fract().abs();
            let line = if gx < 0.035 || gx > 0.965 || gz < 0.035 || gz > 0.965 {
                1.0
            } else {
                0.0
            };
            let dist_field = eval_fg([p[0], p[1], p[2], time_t])[0];
            // Distance-field isoline ripples on the studio floor!
            let ripple = (0.5 + 0.5 * (dist_field * 18.0).cos()).powi(12) * 0.35;
            let fade = (-0.09 * tp * tp).exp();
            let floor_col = [
                0.04 + 0.07 * line + 0.08 * ripple,
                0.055 + 0.11 * line + 0.22 * ripple,
                0.09 + 0.16 * line + 0.34 * ripple,
            ];
            return add3(scale3(floor_col, fade), scale3(bg, 1.0 - fade));
        }
    }

    bg
}
