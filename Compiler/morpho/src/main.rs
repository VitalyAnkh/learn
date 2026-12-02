mod render;
mod server;

use std::env;
use std::path::{Path, PathBuf};
use std::time::Instant;

use morpho::compile_pipeline;
#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
use morpho::jit_arm64::NativeArm64Jit;
use morpho::presets::{PRESETS, find_preset};

fn print_usage() {
    println!(
        r#"MORPHO — Differentiable Implicit-Field Compiler, E-Graph Optimizer & Multi-Target JIT

USAGE:
  morpho presets                         List built-in differentiable SDF / potential scenes
  morpho compile [preset_or_expr]        Compile & inspect AD gradients, E-Graph stats, SSA IR & ARM64 ASM
  morpho bench [iters]                   Benchmark AST vs Unopt-SSA vs E-Graph-SSA vs Native ARM64 MAP_JIT
  morpho render [preset] [out.ppm]       Raymarch 3D scene via Native ARM64 JIT + print TrueColor preview
  morpho serve [port]                    Launch the interactive WebGL2 + Dynamic-WASM Studio (default: 8420)
"#
    );
}

fn resolve_source(arg: Option<&str>) -> (&'static str, String) {
    match arg {
        None => (PRESETS[0].title, PRESETS[0].source.to_string()),
        Some(s) => {
            if let Some(p) = find_preset(s) {
                (p.title, p.source.to_string())
            } else {
                ("Custom Expression", s.to_string())
            }
        }
    }
}

fn cmd_presets() {
    println!("Available Morpho Presets:");
    println!("--------------------------------------------------------------------------------");
    for p in PRESETS {
        println!("  {:<20}  {}", p.id, p.title);
        println!("  {:<20}  {}", "", p.summary);
    }
}

fn cmd_compile(arg: Option<&str>) -> Result<(), String> {
    let (title, src) = resolve_source(arg);
    let t0 = Instant::now();
    let bundle = compile_pipeline(&src, true)?;
    let elapsed = t0.elapsed();
    let m = &bundle.metrics;

    println!("================================================================================");
    println!("  MORPHO COMPILATION REPORT — {title}");
    println!("================================================================================");
    println!("  Compile Time        : {:.2} ms", elapsed.as_secs_f64() * 1e3);
    println!(
        "  AD SSA Instructions : {} -> {} ({:.1}% weighted flop cost reduction: {} -> {})",
        m.raw_ast_nodes, m.ssa_insts, m.cost_reduction_pct, m.raw_cost, m.opt_cost
    );
    println!(
        "  E-Graph Saturation  : {} e-classes, {} e-nodes across {} iterations",
        m.egraph_classes, m.egraph_nodes, m.egraph_iters
    );
    println!(
        "  Emitted Targets     : {} AArch64 words | {} B WASM binary | {} B GLSL kernel",
        bundle.arm64.words.len(),
        m.wasm_bytes_len,
        bundle.glsl_kernel.len()
    );
    println!("--------------------------------------------------------------------------------");
    println!("  Optimized f(x,y,z,t) = {}", bundle.expr_pretty);
    println!("  Analytical ∂f/∂x     = {}", bundle.grad_pretty[0]);
    println!("  Analytical ∂f/∂y     = {}", bundle.grad_pretty[1]);
    println!("  Analytical ∂f/∂z     = {}", bundle.grad_pretty[2]);
    println!("--------------------------------------------------------------------------------");
    print!("{}", bundle.ssa.dump_ir());
    println!("--------------------------------------------------------------------------------");
    print!("{}", bundle.arm64.disassembly);
    Ok(())
}

fn cmd_bench(iters: usize) -> Result<(), String> {
    println!("==========================================================================================");
    println!(
        "  MORPHO MULTI-BACKEND THROUGHPUT BENCHMARK ({} evaluations per kernel × 4 outputs [f, ∇f])",
        iters
    );
    println!("==========================================================================================");
    println!(
        "  {:<20} {:>10} {:>12} {:>12} {:>12} {:>11}",
        "Preset", "Cost Drop", "AST DAG", "Unopt VM", "EGraph VM", "ARM64 JIT"
    );
    println!("------------------------------------------------------------------------------------------");

    // Pre-generate deterministic sample points so coordinate generation isn't bottlenecking JIT measurements.
    let n_pts = 1024usize;
    let pts: Vec<[f64; 4]> = (0..n_pts)
        .map(|i| {
            let u = (i as f64) * 0.00613;
            [
                (u * 1.7).sin() * 1.1 + 0.21,
                (u * 2.3).cos() * 0.9 - 0.17,
                (u * 3.1).sin() * 1.05 + 0.13,
                0.42,
            ]
        })
        .collect();

    for p in PRESETS {
        let unopt = compile_pipeline(p.source, false)?;
        let opt = compile_pipeline(p.source, true)?;

        // 1. Reference AST/DAG Evaluator (run 1/8th iterations if large to keep bench crisp)
        let ast_iters = (iters / 8).max(4_096);
        let mut sink = 0.0_f64;
        let t_ast = Instant::now();
        for i in 0..ast_iters {
            let v = unopt.raw_pool.eval(&unopt.raw_roots, pts[i & (n_pts - 1)]);
            sink += v[0] + v[1];
        }
        let ns_ast = t_ast.elapsed().as_nanos() as f64 / (ast_iters as f64);

        // 2. Unoptimized SSA VM
        let mut reg_unopt = vec![0.0_f64; unopt.ssa.insts.len()];
        let t_uvm = Instant::now();
        for i in 0..iters {
            let v = unopt
                .ssa
                .eval_with_buf(pts[i & (n_pts - 1)], &mut reg_unopt);
            sink += v[0] + v[2];
        }
        let ns_uvm = t_uvm.elapsed().as_nanos() as f64 / (iters as f64);

        // 3. E-Graph + FMA Optimized SSA VM
        let mut reg_opt = vec![0.0_f64; opt.ssa.insts.len()];
        let t_ovm = Instant::now();
        for i in 0..iters {
            let v = opt.ssa.eval_with_buf(pts[i & (n_pts - 1)], &mut reg_opt);
            sink += v[0] + v[3];
        }
        let ns_ovm = t_ovm.elapsed().as_nanos() as f64 / (iters as f64);

        // 4. Native Apple Silicon AArch64 MAP_JIT
        #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
        let jit_str = {
            let jit = NativeArm64Jit::compile(&opt.ssa)?;
            // Verify numerical agreement before timing!
            let ref_v = opt.ssa.eval(pts[0]);
            let jit_v = jit.eval(pts[0]);
            for k in 0..4 {
                let err = (ref_v[k] - jit_v[k]).abs();
                if err > 1e-9 {
                    return Err(format!(
                        "JIT mismatch on {} output {k}: ssa={} vs jit={}",
                        p.id, ref_v[k], jit_v[k]
                    ));
                }
            }
            let t_jit = Instant::now();
            for i in 0..iters {
                let v = jit.eval(pts[i & (n_pts - 1)]);
                sink += v[0] + v[1];
            }
            let ns_jit = t_jit.elapsed().as_nanos() as f64 / (iters as f64);
            let speedup = ns_ast / ns_jit.max(0.01);
            format!("{ns_jit:>5.1}ns ({speedup:>3.0}x)")
        };

        #[cfg(not(all(target_arch = "aarch64", target_os = "macos")))]
        let jit_str = "N/A (non-arm64)".to_string();

        // Prevent dead-code elision of benchmark loops
        if sink.is_nan() {
            println!("sink: {sink}");
        }

        println!(
            "  {:<20} {:>8.1}%   {:>9.1} ns {:>9.1} ns {:>9.1} ns   {}",
            p.id, opt.metrics.cost_reduction_pct, ns_ast, ns_uvm, ns_ovm, jit_str
        );
    }
    println!("==========================================================================================");
    Ok(())
}

fn cmd_render(preset_arg: Option<&str>, out_path: Option<&str>) -> Result<(), String> {
    let (title, src) = resolve_source(preset_arg);
    let bundle = compile_pipeline(&src, true)?;

    #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
    let jit = NativeArm64Jit::compile(&bundle.ssa)?;

    let eval_fn = |vars: [f64; 4]| -> [f64; 4] {
        #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
        {
            jit.eval(vars)
        }
        #[cfg(not(all(target_arch = "aarch64", target_os = "macos")))]
        {
            bundle.ssa.eval(vars)
        }
    };

    // 1. Terminal TrueColor preview (76x40 pixels => 76x20 character cells)
    let preview = render::raymarch_scene(76, 40, 0.65, eval_fn);
    println!("  Raymarched TrueColor Preview — {title} (Analytical E-Graph ∇f + Native ARM64 JIT):");
    print!("{}", preview.to_ansi_truecolor());

    // 2. High-resolution supersampled studio render if output path requested (default `morpho_render.ppm`)
    let target_file = out_path.unwrap_or("morpho_render.ppm");
    let t0 = Instant::now();
    let hires = render::raymarch_scene(960, 600, 0.65, eval_fn);
    let render_ms = t0.elapsed().as_secs_f64() * 1e3;
    hires.save_ppm(Path::new(target_file))?;
    println!(
        "  Saved 960×600 (2×2 SSAA = 2.3M primary rays) analytical-gradient render to '{}' in {:.1} ms!",
        target_file, render_ms
    );
    Ok(())
}

fn default_web_dir() -> PathBuf {
    let manifest_dir = PathBuf::from(env!("CARGO_MANIFEST_DIR"));
    manifest_dir.join("web")
}

fn main() {
    let args: Vec<String> = env::args().collect();
    let sub = args.get(1).map(String::as_str).unwrap_or("help");

    let res = match sub {
        "presets" => {
            cmd_presets();
            Ok(())
        }
        "compile" => cmd_compile(args.get(2).map(String::as_str)),
        "bench" => {
            let iters = args
                .get(2)
                .and_then(|s| s.parse::<usize>().ok())
                .unwrap_or(200_000);
            cmd_bench(iters)
        }
        "render" => cmd_render(
            args.get(2).map(String::as_str),
            args.get(3).map(String::as_str),
        ),
        "serve" => {
            let port = args
                .get(2)
                .and_then(|s| s.parse::<u16>().ok())
                .unwrap_or(8420);
            server::serve_studio(&default_web_dir(), port)
        }
        _ => {
            print_usage();
            Ok(())
        }
    };

    if let Err(e) = res {
        eprintln!("Error: {e}");
        std::process::exit(1);
    }
}
