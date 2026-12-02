# Morpho — Formally Verified Differentiable Implicit-Field Compiler, E-Graph Optimizer & Multi-Target JIT

**Morpho** is a zero-dependency, end-to-end differentiable domain-specific compiler and interactive 3D studio for scalar fields & Signed Distance Functions $f(x, y, z, t) \to \mathbb{R}$, built from first principles in **Rust**, **Lean 4**, **AArch64 Machine Code**, **WebAssembly**, and **WebGL2**.

```text
  Morpho DSL Source (f, let, fn, smin/smax, diff)
         │
         ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 1. Pratt Parser + Inline Lowering -> Hash-Consed DAG     │
  └──────────────────────────┬───────────────────────────────┘
                             │
                             ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 2. Forward Symbolic AD + Reverse-Mode Adjoint DAG AD     │
  │    Simultaneously synthesizes [f, ∂f/∂x, ∂f/∂y, ∂f/∂z]   │
  └──────────────────────────┬───────────────────────────────┘
                             │
                             ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 3. Equality Saturation Engine (E-Graph + Constant Anal.) │
  │    Congruence closure + 39 algebraic/trig/ring rules     │  ◄── Soundness & Dual-Number AD
  │    + Bellman-Ford minimum-cost multi-root DAG extractor  │      mechanically proven in Lean 4!
  └──────────────────────────┬───────────────────────────────┘
                             │
                             ▼
  ┌──────────────────────────────────────────────────────────┐
  │ 4. 3-Address SSA IR + GVN (CSE) + FMA Fusion + DCE       │
  │    Fuses a*b+c -> fmadd, c-a*b -> fmsub, branchless sel  │
  └───────┬──────────────────┴───────────────┬───────────────┘
          │                                  │
          ▼                                  ▼
  ┌──────────────────────────┐     ┌─────────────────────────┐     ┌──────────────────────────┐
  │ Native AArch64 MAP_JIT   │     │ Dynamic .wasm Bytecode  │     │ WebGL2 GLSL 300 ES       │
  │ Call-aware linear-scan   │     │ Emits \0asm binary at   │     │ Real-time 60 FPS GPU     │
  │ regalloc (d4..d27 +      │     │ runtime for V8/JSC JIT  │     │ raymarching with exact   │
  │ callee d8..d15 + spills) │     │ 2D contour & SGD/Adam   │     │ analytical E-Graph ∇f    │
  └──────────────────────────┘     └─────────────────────────┘     └──────────────────────────┘
```

---

## Key Engineering Highlights

1. **Dual-Mode Exact Automatic Differentiation (`src/ad.rs`)**
   - Supports **first-class higher-order symbolic derivatives** (`diff(expr, x)`) directly inside the surface language alongside a **single-pass Reverse-Mode Adjoint DAG Differentiator** that synthesizes `[f, ∂f/∂x, ∂f/∂y, ∂f/∂z]` with shared intermediate nodes.
   - Branchless subgradients via hardware conditional select (`SelectNeg` $\to$ ARM64 `FCMP` + `FCSEL MI`, WASM `f64.lt` + `select`), keeping $C^1$ polynomial smooth unions (`smin`/`smax`) smooth and `NaN`-free across branch boundaries.

2. **From-Scratch Equality Saturation Optimizer (`src/egraph.rs`)**
   - Union-Find with path compression, canonical e-node hashconsing, upward congruence closure (`rebuild()`), integrated **Constant-Propagation E-Class Analysis** (including constant-branch pruning on `SelectNeg`), declarative pattern e-matching, and Bellman-Ford optimal multi-root DAG extraction across all 4 outputs `[f, ∇f]` simultaneously.

3. **Three Hardware/JIT Code Generators (`src/jit_arm64.rs`, `src/codegen_wasm.rs`, `src/codegen_glsl.rs`)**
   - **Apple Silicon `AArch64` Native `MAP_JIT`**: Hand-encoded 32-bit A64 instructions (`FMADD`, `FMSUB`, `FMINNM`, `FMAXNM`, `FSQRT`, `FCMP`, `FCSEL`, PC-relative literal pool `LDR Dt, #imm19`, `STP`/`LDP`), AAPCS64 call-boundary-aware Linear-Scan Register Allocator (`d8..d15` callee-saved + `d4..d27` caller-saved + stack spill slots), W^X `pthread_jit_write_protect_np`, and `sys_icache_invalidate`.
   - **Dynamic WebAssembly Binary Emitter**: The compiler itself compiles to a zero-dependency `wasm32-unknown-unknown` module (`web/morpho_wasm.wasm`), and *at runtime inside the browser* emits fresh standalone `.wasm` binaries (`\0asm\x01\0\0\0`) instantiated on the fly by V8/JavaScriptCore's native WASM JIT!
   - **WebGL2 GLSL 300 ES Shader Kernel**: Compiles the E-Graph-optimized SSA IR into a GPU raymarching shader comparing 1-eval Analytical E-Graph Normals against 6-tap Finite-Difference Normals live.

4. **Machine-Checked Formal Verification in Pure Lean 4 (`proofs/MorphoSoundness.lean`)**
   - Zero external dependencies (no Mathlib download required; runs in `< 1s` on Lean 4.35).
   - Constructively proves `CommRing (Dual α)`, exactness of symbolic differentiation against forward-mode Dual-Number semantics (`symbolic_diff_sound`), and extensional value + derivative soundness across multi-step E-Graph algebraic rewrite traces (`RewriteStar`).

---

## Quickstart

```bash
cd Compiler/morpho

# 1. Run Lean 4 formal soundness proofs
lean --run proofs/MorphoSoundness.lean

# 2. Run full differential verification suite (AD + E-Graph + SSA + ARM64 JIT + Node V8 WASM)
cargo test --release

# 3. Run multi-backend throughput benchmark on Apple Silicon
cargo run --release -- bench 300000

# 4. Inspect full compilation report, SSA IR, and AArch64 disassembly
cargo run --release -- compile algebraic_collapse

# 5. Raymarch a 3D scene using Native ARM64 MAP_JIT (TrueColor terminal preview + 960x600 SSAA PPM)
cargo run --release -- render twisted_torus morpho_render.ppm

# 6. Launch the Interactive WebGL2 + Dynamic-WASM Compiler Studio
just serve 8420
```
