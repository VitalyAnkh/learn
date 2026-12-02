pub mod ad;
pub mod ast;
pub mod codegen_glsl;
pub mod codegen_wasm;
pub mod egraph;
pub mod jit_arm64;
pub mod parser;
pub mod presets;
pub mod ssa;
pub mod wasm_api;

use ast::{ExprPool, NodeId};
use codegen_glsl::emit_glsl_kernel;
use codegen_wasm::emit_wasm_binary;
use egraph::{EGraph, SaturationStats, standard_rules};
use jit_arm64::{Arm64Artifact, ExtFnTable, assemble_arm64};
use parser::parse_to_dag;
use ssa::SsaProgram;
use wasm_api::json_escape;

#[derive(Clone, Debug)]
pub struct CompileMetrics {
    pub raw_ast_nodes: usize,
    pub raw_cost: u32,
    pub egraph_classes: usize,
    pub egraph_nodes: usize,
    pub egraph_iters: usize,
    pub ssa_insts: usize,
    pub opt_cost: u32,
    pub cost_reduction_pct: f64,
    pub wasm_bytes_len: usize,
}

#[derive(Clone, Debug)]
pub struct CompiledBundle {
    pub raw_pool: ExprPool,
    pub raw_roots: [NodeId; 4],
    pub opt_pool: ExprPool,
    pub opt_roots: [NodeId; 4],
    pub ssa: SsaProgram,
    pub arm64: Arm64Artifact,
    pub wasm_binary: Vec<u8>,
    pub glsl_kernel: String,
    pub expr_pretty: String,
    pub grad_pretty: [String; 3],
    pub metrics: CompileMetrics,
}

impl CompiledBundle {
    pub fn to_json_report(&self) -> String {
        let m = &self.metrics;
        format!(
            concat!(
                "{{",
                "\"ok\":true,",
                "\"error\":null,",
                "\"metrics\":{{",
                "\"raw_ast_nodes\":{},",
                "\"raw_cost\":{},",
                "\"egraph_classes\":{},",
                "\"egraph_nodes\":{},",
                "\"egraph_iters\":{},",
                "\"ssa_insts\":{},",
                "\"opt_cost\":{},",
                "\"cost_reduction_pct\":{:.2},",
                "\"wasm_bytes_len\":{}",
                "}},",
                "\"expr_pretty\":{},",
                "\"grad_pretty\":{{\"df_dx\":{},\"df_dy\":{},\"df_dz\":{}}},",
                "\"ssa_ir\":{},",
                "\"arm64_asm\":{},",
                "\"glsl_kernel\":{}",
                "}}"
            ),
            m.raw_ast_nodes,
            m.raw_cost,
            m.egraph_classes,
            m.egraph_nodes,
            m.egraph_iters,
            m.ssa_insts,
            m.opt_cost,
            m.cost_reduction_pct,
            m.wasm_bytes_len,
            json_escape(&self.expr_pretty),
            json_escape(&self.grad_pretty[0]),
            json_escape(&self.grad_pretty[1]),
            json_escape(&self.grad_pretty[2]),
            json_escape(&self.ssa.dump_ir()),
            json_escape(&self.arm64.disassembly),
            json_escape(&self.glsl_kernel),
        )
    }
}

/// Runs the full Morpho compilation pipeline:
/// 1. Lexer + Pratt Parser + Inline Function & Combinator Lowering -> Hash-consed `ExprPool` DAG
/// 2. Single-pass Reverse-Mode Adjoint Automatic Differentiation -> `[f, df/dx, df/dy, df/dz]`
/// 3. Equality Saturation (`EGraph` + Constant-Propagation Analysis + 39 Rewrite Rules + Bellman-Ford Extractor)
/// 4. 3-Address SSA Lowering + Global Value Numbering (CSE) + Hardware `FMADD`/`FMSUB` Fusion + DCE
/// 5. Multi-Target Codegen: AArch64 Machine Code + Dynamic `.wasm` Binary + WebGL2 GLSL 300 ES Kernel
pub fn compile_pipeline(src: &str, enable_egraph: bool) -> Result<CompiledBundle, String> {
    let (mut raw_pool, primal_root) = parse_to_dag(src)?;
    let [gx, gy, gz] = raw_pool.reverse_grad_xyz(primal_root);
    let raw_roots = [primal_root, gx, gy, gz];

    // Baseline cost before Equality Saturation & FMA (unoptimized SSA with no E-Graph rewrites).
    let raw_ssa = SsaProgram::lower_from_dag(&raw_pool, raw_roots, false);
    let raw_ast_nodes = raw_ssa.insts.len();
    let raw_cost = raw_ssa.weighted_cost();

    let (opt_pool, opt_roots, sat_stats) = if enable_egraph {
        let rules = standard_rules();

        // Phase 1: Equality-saturate primal field `f` BEFORE reverse-mode AD!
        // By extensional soundness (`RewriteStar`), simplifying `f -> f_sim` preserves exact gradients
        // while preventing dead/cancelled branches from exploding under the product & chain rules.
        let mut eg_primal = EGraph::new();
        let primal_ec = eg_primal.import_dag(&raw_pool, &[primal_root]);
        let stats1 = eg_primal.saturate(&rules, 7, 3_500);
        let (mut mid_pool, mid_roots) = eg_primal.extract_dag(&primal_ec);
        let mid_f = mid_roots[0];

        // Synthesize analytical 3D gradient on the algebraically simplified primal DAG,
        // then run Phase 2 joint Equality Saturation across all 4 outputs `[f, gx, gy, gz]`!
        let [mid_gx, mid_gy, mid_gz] = mid_pool.reverse_grad_xyz(mid_f);
        let mut eg_joint = EGraph::new();
        let joint_ec = eg_joint.import_dag(&mid_pool, &[mid_f, mid_gx, mid_gy, mid_gz]);
        let stats2 = eg_joint.saturate(&rules, 7, 4_500);
        let (extracted_pool, extracted_vec) = eg_joint.extract_dag(&joint_ec);

        let combined_stats = SaturationStats {
            eclasses: stats1.eclasses + stats2.eclasses,
            enodes: stats1.enodes + stats2.enodes,
            iterations: stats1.iterations + stats2.iterations,
        };
        let arr = [
            extracted_vec[0],
            extracted_vec[1],
            extracted_vec[2],
            extracted_vec[3],
        ];
        (extracted_pool, arr, combined_stats)
    } else {
        (raw_pool.clone(), raw_roots, SaturationStats::default())
    };

    let ssa = SsaProgram::lower_from_dag(&opt_pool, opt_roots, enable_egraph);
    let opt_cost = ssa.weighted_cost();
    let cost_reduction_pct = if raw_cost > 0 && opt_cost <= raw_cost {
        ((raw_cost - opt_cost) as f64 / (raw_cost as f64)) * 100.0
    } else {
        0.0
    };

    let arm64 = assemble_arm64(&ssa, ExtFnTable::symbolic_placeholders());
    let wasm_binary = emit_wasm_binary(&ssa);
    let glsl_kernel = emit_glsl_kernel(&ssa);

    let expr_pretty = opt_pool.pretty(opt_roots[0]);
    let grad_pretty = [
        opt_pool.pretty(opt_roots[1]),
        opt_pool.pretty(opt_roots[2]),
        opt_pool.pretty(opt_roots[3]),
    ];

    let metrics = CompileMetrics {
        raw_ast_nodes,
        raw_cost,
        egraph_classes: sat_stats.eclasses,
        egraph_nodes: sat_stats.enodes,
        egraph_iters: sat_stats.iterations,
        ssa_insts: ssa.insts.len(),
        opt_cost,
        cost_reduction_pct,
        wasm_bytes_len: wasm_binary.len(),
    };

    Ok(CompiledBundle {
        raw_pool,
        raw_roots,
        opt_pool,
        opt_roots,
        ssa,
        arm64,
        wasm_binary,
        glsl_kernel,
        expr_pretty,
        grad_pretty,
        metrics,
    })
}
