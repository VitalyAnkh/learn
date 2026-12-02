use std::process::Command;

use morpho::ast::VarId;
use morpho::compile_pipeline;
#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
use morpho::jit_arm64::NativeArm64Jit;
use morpho::parser::parse_to_dag;
use morpho::presets::PRESETS;

fn sample_points() -> Vec<[f64; 4]> {
    (0..32)
        .map(|i| {
            let s = (i as f64 + 1.0) * 0.371;
            [
                (s * 1.3).sin() * 1.4 + 0.123,
                (s * 2.1).cos() * 1.3 - 0.234,
                (s * 0.9).sin() * 1.2 + 0.345,
                0.55 + 0.2 * (s * 0.5).cos(),
            ]
        })
        .collect()
}

#[test]
fn egraph_collapses_trig_and_ring_identities_to_zero_flops() {
    let src = "(sin(3.0 * x + y)^2 + cos(3.0 * x + y)^2) * x + (z - z) * exp(sin(x * y)) + ((y + 2.0) - 2.0) * 0.0";
    let bundle = compile_pipeline(src, true).expect("compile ok");
    assert_eq!(
        bundle.metrics.opt_cost, 0,
        "Expected algebraic/trig identities to collapse completely to `x` (0 flop cost), got IR:\n{}",
        bundle.ssa.dump_ir()
    );
    for pt in sample_points() {
        let out = bundle.ssa.eval(pt);
        assert!((out[0] - pt[0]).abs() < 1e-12);
        assert!((out[1] - 1.0).abs() < 1e-12);
        assert!(out[2].abs() < 1e-12);
        assert!(out[3].abs() < 1e-12);
    }
}

#[test]
fn forward_symbolic_ad_matches_reverse_ad_and_finite_differences() {
    let expressions = [
        "x^3 * y^2 - 2.5 * sin(x * z) + exp(0.3 * y) * cos(z)",
        "smin(length3(x - 0.3, y, z) - 0.5, length3(x + 0.3, y - 0.2, z) - 0.4, 0.35)",
        "fn cube(u) = u^3; let a = cube(x) + tanh(y * z) in diff(a, x) + 0.5 * ln(x^2 + y^2 + 1.0)",
    ];

    let eps = 1e-6;
    for src in expressions {
        let (mut pool, root) = parse_to_dag(src).expect("parse ok");
        let fwd_gx = pool.symbolic_diff(root, VarId::X);
        let fwd_gy = pool.symbolic_diff(root, VarId::Y);
        let fwd_gz = pool.symbolic_diff(root, VarId::Z);
        let [rev_gx, rev_gy, rev_gz] = pool.reverse_grad_xyz(root);

        for pt in sample_points() {
            let vals = pool.eval(&[root, fwd_gx, fwd_gy, fwd_gz, rev_gx, rev_gy, rev_gz], pt);
            // Forward symbolic AD == Reverse-mode DAG AD
            assert!((vals[1] - vals[4]).abs() < 1e-11, "gx mismatch on {src}");
            assert!((vals[2] - vals[5]).abs() < 1e-11, "gy mismatch on {src}");
            assert!((vals[3] - vals[6]).abs() < 1e-11, "gz mismatch on {src}");

            // Compare against central finite differences (away from any sharp kinks, all 3 exprs are C^1 smooth!)
            for axis in 0..3 {
                let mut p_plus = pt;
                let mut p_minus = pt;
                p_plus[axis] += eps;
                p_minus[axis] -= eps;
                let f_plus = pool.eval(&[root], p_plus)[0];
                let f_minus = pool.eval(&[root], p_minus)[0];
                let fd = (f_plus - f_minus) / (2.0 * eps);
                let analytic = vals[1 + axis];
                assert!(
                    (analytic - fd).abs() < 1e-4,
                    "Finite-diff mismatch on axis {axis} for '{src}': analytic={analytic}, fd={fd}"
                );
            }
        }
    }
}

#[test]
fn differential_equivalence_across_all_presets_and_arm64_jit() {
    let pts = sample_points();
    for preset in PRESETS {
        let bundle = compile_pipeline(preset.source, true)
            .unwrap_or_else(|e| panic!("Preset {} failed: {e}", preset.id));

        #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
        let jit = NativeArm64Jit::compile(&bundle.ssa).expect("ARM64 MAP_JIT compile ok");

        for &pt in &pts {
            let raw_v = bundle.raw_pool.eval(&bundle.raw_roots, pt);
            let opt_v = bundle.opt_pool.eval(&bundle.opt_roots, pt);
            let ssa_v = bundle.ssa.eval(pt);

            for k in 0..4 {
                assert!(
                    (raw_v[k] - opt_v[k]).abs() < 1e-9,
                    "E-Graph semantic drift on preset '{}' output {k}: raw={} vs opt={}",
                    preset.id,
                    raw_v[k],
                    opt_v[k]
                );
                assert!(
                    (opt_v[k] - ssa_v[k]).abs() < 1e-9,
                    "SSA lowering/FMA drift on preset '{}' output {k}: opt={} vs ssa={}",
                    preset.id,
                    opt_v[k],
                    ssa_v[k]
                );
            }

            #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
            {
                let jit_v = jit.eval(pt);
                for k in 0..4 {
                    assert!(
                        (ssa_v[k] - jit_v[k]).abs() < 1e-9,
                        "ARM64 JIT mismatch on preset '{}' output {k} at {pt:?}: ssa={} vs jit={}\nASM:\n{}",
                        preset.id,
                        ssa_v[k],
                        jit_v[k],
                        jit.artifact.disassembly
                    );
                }
            }
        }
    }
}

#[test]
fn arm64_jit_handles_high_register_pressure_and_stack_spills_across_calls() {
    // Force >30 simultaneously live distinct values across multiple `sin`/`cos`/`exp`/`pow` calls
    // so both callee-saved `d8..d15` AND stack spill slots `[sp, #off]` are thoroughly exercised!
    let src = r#"
        let a0 = x + 0.11; let a1 = y + 0.13; let a2 = z + 0.17; let a3 = t + 0.19;
        let a4 = x * 1.23 + y; let a5 = y * 1.31 + z; let a6 = z * 1.37 + t; let a7 = t * 1.41 + x;
        let a8 = a0 * a4 + 0.2; let a9 = a1 * a5 + 0.3; let a10 = a2 * a6 + 0.4; let a11 = a3 * a7 + 0.5;
        let a12 = a8 - a1; let a13 = a9 - a2; let a14 = a10 - a3; let a15 = a11 - a0;
        let c1 = sin(a0) + cos(a1) + exp(0.2 * a2) + tanh(a3) + ln(a4^2 + 1.5) + pow(a5^2 + 1.2, 1.35);
        c1 + a0*0.1 + a1*0.2 + a2*0.3 + a3*0.4 + a4*0.5 + a5*0.6 + a6*0.7 + a7*0.8
           + a8*0.9 + a9*1.1 + a10*1.2 + a11*1.3 + a12*1.4 + a13*1.5 + a14*1.6 + a15*1.7
    "#;
    let bundle = compile_pipeline(src, true).expect("compile spill stress ok");

    #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
    {
        let jit = NativeArm64Jit::compile(&bundle.ssa).expect("JIT spill stress ok");
        assert!(
            jit.artifact.disassembly.contains("spills)"),
            "Disassembly header present"
        );
        for pt in sample_points() {
            let expected = bundle.ssa.eval(pt);
            let actual = jit.eval(pt);
            for k in 0..4 {
                assert!(
                    (expected[k] - actual[k]).abs() < 1e-9,
                    "Spill stress mismatch on output {k}: expected={} vs actual={}",
                    expected[k],
                    actual[k]
                );
            }
        }
    }
}

#[test]
fn dynamic_wasm_binary_validates_and_matches_native_in_v8() {
    let bundle = compile_pipeline(PRESETS[0].source, true).expect("compile preset 0");
    let hex_bytes: String = bundle
        .wasm_binary
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect();

    let pt = [0.42_f64, -0.31_f64, 0.58_f64, 0.75_f64];
    let expected = bundle.ssa.eval(pt);

    let js = format!(
        r#"
        const bytes = Buffer.from("{hex_bytes}", "hex");
        if (!WebAssembly.validate(bytes)) {{
            console.error("WASM validation failed");
            process.exit(2);
        }}
        const mod = new WebAssembly.Module(bytes);
        const inst = new WebAssembly.Instance(mod, {{
            math: {{
                sin: Math.sin,
                cos: Math.cos,
                exp: Math.exp,
                ln: Math.log,
                tanh: Math.tanh,
                pow: Math.pow,
            }}
        }});
        const vOnly = inst.exports.eval_val({x}, {y}, {z}, {t});
        const vGradRet = inst.exports.eval_grad({x}, {y}, {z}, {t});
        const f64 = new Float64Array(inst.exports.memory.buffer, 0, 4);
        console.log(JSON.stringify([vOnly, vGradRet, f64[0], f64[1], f64[2], f64[3]]));
        "#,
        x = pt[0],
        y = pt[1],
        z = pt[2],
        t = pt[3]
    );

    let output = Command::new("node")
        .arg("-e")
        .arg(&js)
        .output()
        .expect("node should execute dynamic wasm test");
    assert!(
        output.status.success(),
        "Node dynamic WASM execution failed: {}",
        String::from_utf8_lossy(&output.stderr)
    );
    let stdout = String::from_utf8_lossy(&output.stdout);
    let trimmed = stdout.trim().trim_start_matches('[').trim_end_matches(']');
    let nums: Vec<f64> = trimmed
        .split(',')
        .map(|s| s.trim().parse::<f64>().expect("float"))
        .collect();

    assert!((nums[0] - expected[0]).abs() < 1e-11, "eval_val mismatch");
    assert!((nums[1] - expected[0]).abs() < 1e-11, "eval_grad ret mismatch");
    for k in 0..4 {
        assert!(
            (nums[2 + k] - expected[k]).abs() < 1e-11,
            "WASM memory grad[{k}]={} != expected {}",
            nums[2 + k],
            expected[k]
        );
    }
}
