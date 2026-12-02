pub struct Preset {
    pub id: &'static str,
    pub title: &'static str,
    pub summary: &'static str,
    pub source: &'static str,
}

pub const PRESETS: &[Preset] = &[
    Preset {
        id: "twisted_torus",
        title: "Morphing Twisted Torus & Orbiting Sphere",
        summary: "Smooth C^1 union (smin) of a twist-deformed torus and an orbiting satellite sphere.",
        source: r#"// Twist domain around Y axis & blend with an orbiting satellite
let angle = 0.85 * y + 0.4 * sin(t);
let qx = x * cos(angle) - z * sin(angle);
let qz = x * sin(angle) + z * cos(angle);
let torus = length2(length2(qx, qz) - 0.78, y) - 0.24;
let sat = length3(x - 0.95 * cos(t), y - 0.35 * sin(1.5 * t), z - 0.95 * sin(t)) - 0.32;
smin(torus, sat, 0.32)"#,
    },
    Preset {
        id: "gyroid_cathedral",
        title: "Gyroid Minimal Surface Cathedral",
        summary: "Triply-periodic minimal surface smoothly intersected (smax) with a carved outer shell.",
        source: r#"// Schoen Gyroid minimal surface bounded inside a smooth spherical lens
let k = 3.2;
let g = abs(sin(k * x) * cos(k * y) + sin(k * y) * cos(k * z) + sin(k * z) * cos(k * x)) / k - 0.055;
let outer = length3(x, y, z) - 1.28;
let core_void = 0.42 - length3(x, y, z);
smax(smax(g, outer, 0.08), core_void, 0.08)"#,
    },
    Preset {
        id: "algebraic_collapse",
        title: "E-Graph Algebraic Collapse Stress Benchmark",
        summary: "Packed with Pythagorean, cancellation, factoring, and symbolic diff() identities.",
        source: r#"// Watch Equality Saturation collapse >75% of redundant trig & AD operations!
let one_trig = sin(3.0 * x + y)^2 + cos(3.0 * x + y)^2;
let zero_cancel = (z - z) * exp(sin(x * y + t));
let factored = (x * y + x * z) - x * (y + z);
let wave = 0.12 * diff(sin(2.5 * x) * cos(2.5 * z), x) / 2.5;
let base_sphere = length3(x * one_trig + zero_cancel, y + factored, z) - 0.85;
base_sphere + wave"#,
    },
    Preset {
        id: "orbital_harmonics",
        title: "Quantum d-Orbital Harmonic Lobes",
        summary: "3d_{x^2-y^2} & 3d_{z^2} angular harmonics blended smoothly in 3D.",
        source: r#"let r = length3(x, y, z) + 1e-4;
let r2 = r^2;
let d_x2_y2 = abs(x^2 - y^2) / r2;
let d_z2 = abs(2.0 * z^2 - x^2 - y^2) / (2.0 * r2);
let lobe = mix(d_x2_y2, d_z2, 0.5 + 0.5 * sin(t));
r - (0.35 + 1.05 * lobe)"#,
    },
    Preset {
        id: "himmelblau",
        title: "Himmelblau Multi-Well Potential",
        summary: "Classic 4-minima non-convex optimization landscape for analytical gradient descent.",
        source: r#"let u = 2.1 * x;
let v = 2.1 * y;
let well = ((u^2 + v - 11.0)^2 + (u + v^2 - 7.0)^2) * 0.012 - 0.55;
smax(well + abs(z) - 0.35, length3(x, y, z) - 1.55, 0.12)"#,
    },
];

pub fn find_preset(id: &str) -> Option<&'static Preset> {
    PRESETS.iter().find(|p| p.id == id)
}
