use std::collections::HashMap;
use std::fmt::Write;

use crate::ast::{BinaryOp, UnaryOp};
use crate::ssa::{SsaOp, SsaProgram, VReg};

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
enum RegLoc {
    Reg(u8),
    Spill(u16),
}

#[derive(Clone, Debug)]
struct RegPlan {
    locs: Vec<RegLoc>,
    used_callee_saved: Vec<u8>,
    spill_count: u16,
}

const CALLER_POOL: [u8; 16] = [
    4, 5, 6, 7, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26, 27,
];
const CALLEE_POOL: [u8; 8] = [8, 9, 10, 11, 12, 13, 14, 15];

// Scratch registers reserved exclusively for spill reload/store and ABI setup: d28, d29, d30, d31.
const SCRATCH_A: u8 = 29;
const SCRATCH_B: u8 = 30;
const SCRATCH_C: u8 = 31;

/// Linear-Scan Register Allocator aware of AAPCS64 call-clobber boundaries (`d8..d15` callee-saved).
fn allocate_registers(prog: &SsaProgram) -> RegPlan {
    let n = prog.insts.len();
    let mut last_use = vec![0usize; n];
    for (i, op) in prog.insts.iter().enumerate() {
        last_use[i] = i;
        op.for_each_use(|u| {
            if i > last_use[u] {
                last_use[u] = i;
            }
        });
    }
    // Outputs live until the epilogue index `n`.
    for &o in &prog.outputs {
        last_use[o] = n;
    }

    let call_sites: Vec<usize> = prog
        .insts
        .iter()
        .enumerate()
        .filter_map(|(i, op)| if op.is_ext_call() { Some(i) } else { None })
        .collect();

    let mut crosses_call = vec![false; n];
    for i in 0..n {
        let end = last_use[i];
        // `Param` values are captured at function entry (before index 0), so their live range starts at 0!
        let is_param = matches!(prog.insts[i], SsaOp::Param(_));
        crosses_call[i] = call_sites
            .iter()
            .any(|&c| (is_param || i < c) && c < end);
    }

    let mut active: Vec<(VReg, u8, usize)> = Vec::new(); // (vreg, preg, end_idx)
    let mut free_caller: Vec<u8> = CALLER_POOL.iter().copied().rev().collect();
    let mut free_callee: Vec<u8> = CALLEE_POOL.iter().copied().rev().collect();
    let mut used_callee_mask = [false; 32];

    let mut locs = vec![RegLoc::Spill(0); n];
    let mut spill_count = 0u16;

    // Pre-allocate all `SsaOp::Param` values at entry time (`t = 0`) so no earlier instruction overwrites them!
    for i in 0..n {
        if !matches!(prog.insts[i], SsaOp::Param(_)) {
            continue;
        }
        let chosen_reg = if crosses_call[i] {
            free_callee.pop()
        } else {
            free_caller.pop().or_else(|| free_callee.pop())
        };
        if let Some(preg) = chosen_reg {
            if (8..=15).contains(&preg) {
                used_callee_mask[preg as usize] = true;
            }
            locs[i] = RegLoc::Reg(preg);
            active.push((i, preg, last_use[i]));
        } else {
            locs[i] = RegLoc::Spill(spill_count);
            spill_count += 1;
        }
    }

    for i in 0..n {
        // Expire intervals whose last use was strictly before `i` (`end < i`).
        // Keeping `end == i` active during `i` ensures `dst` does not clobber a still-read operand if multi-op!
        active.retain(|&(_, preg, end)| {
            if end < i {
                if (8..=15).contains(&preg) {
                    free_callee.push(preg);
                } else {
                    free_caller.push(preg);
                }
                false
            } else {
                true
            }
        });

        if matches!(prog.insts[i], SsaOp::Param(_)) {
            continue;
        }

        let chosen_reg = if crosses_call[i] {
            free_callee.pop()
        } else {
            free_caller.pop().or_else(|| free_callee.pop())
        };

        if let Some(preg) = chosen_reg {
            if (8..=15).contains(&preg) {
                used_callee_mask[preg as usize] = true;
            }
            locs[i] = RegLoc::Reg(preg);
            active.push((i, preg, last_use[i]));
        } else {
            locs[i] = RegLoc::Spill(spill_count);
            spill_count += 1;
        }
    }

    let used_callee_saved = (8u8..=15)
        .filter(|&r| used_callee_mask[r as usize])
        .collect();

    RegPlan {
        locs,
        used_callee_saved,
        spill_count,
    }
}

#[derive(Clone, Copy)]
pub struct ExtFnTable {
    pub sin: u64,
    pub cos: u64,
    pub exp: u64,
    pub ln: u64,
    pub tanh: u64,
    pub pow: u64,
}

impl ExtFnTable {
    pub fn symbolic_placeholders() -> Self {
        Self {
            sin: 0x0001_0000_1010,
            cos: 0x0001_0000_1020,
            exp: 0x0001_0000_1030,
            ln: 0x0001_0000_1040,
            tanh: 0x0001_0000_1050,
            pow: 0x0001_0000_1060,
        }
    }

    #[cfg(all(target_arch = "aarch64", target_os = "macos"))]
    pub fn native_thunks() -> Self {
        extern "C" fn rt_sin(x: f64) -> f64 {
            x.sin()
        }
        extern "C" fn rt_cos(x: f64) -> f64 {
            x.cos()
        }
        extern "C" fn rt_exp(x: f64) -> f64 {
            x.exp()
        }
        extern "C" fn rt_ln(x: f64) -> f64 {
            x.max(1e-18).ln()
        }
        extern "C" fn rt_tanh(x: f64) -> f64 {
            x.tanh()
        }
        extern "C" fn rt_pow(a: f64, b: f64) -> f64 {
            a.powf(b)
        }

        Self {
            sin: rt_sin as *const () as usize as u64,
            cos: rt_cos as *const () as usize as u64,
            exp: rt_exp as *const () as usize as u64,
            ln: rt_ln as *const () as usize as u64,
            tanh: rt_tanh as *const () as usize as u64,
            pow: rt_pow as *const () as usize as u64,
        }
    }
}

/// Assembled AArch64 machine code buffer + human-readable annotated disassembly.
#[derive(Clone, Debug)]
pub struct Arm64Artifact {
    pub words: Vec<u32>,
    pub disassembly: String,
    pub code_inst_count: usize,
}

struct Arm64Builder {
    words: Vec<u32>,
    lines: Vec<(usize, String)>,
    const_patches: Vec<(usize, u8, u64)>, // (word_idx, rd, bits64)
}

impl Arm64Builder {
    fn new() -> Self {
        Self {
            words: Vec::new(),
            lines: Vec::new(),
            const_patches: Vec::new(),
        }
    }

    fn emit(&mut self, word: u32, asm: impl Into<String>) -> usize {
        let idx = self.words.len();
        self.words.push(word);
        self.lines.push((idx, asm.into()));
        idx
    }

    // --- GP & Stack Frame Encoders ---
    fn stp_pre_x(&mut self, rt1: u8, rt2: u8, byte_off: i32) {
        let imm7 = ((byte_off / 8) as u32) & 0x7F;
        let w = 0xA980_0000 | (imm7 << 15) | ((rt2 as u32) << 10) | (31 << 5) | (rt1 as u32);
        self.emit(w, format!("stp x{rt1}, x{rt2}, [sp, #{byte_off}]!"));
    }

    fn ldp_post_x(&mut self, rt1: u8, rt2: u8, byte_off: i32) {
        let imm7 = ((byte_off / 8) as u32) & 0x7F;
        let w = 0xA8C0_0000 | (imm7 << 15) | ((rt2 as u32) << 10) | (31 << 5) | (rt1 as u32);
        self.emit(w, format!("ldp x{rt1}, x{rt2}, [sp], #{byte_off}"));
    }

    fn mov_sp_to_fp(&mut self) {
        // ADD x29, sp, #0 => 0x9100_03FD
        self.emit(0x9100_03FD, "mov x29, sp");
    }

    fn mov_x(&mut self, rd: u8, rm: u8) {
        let w = 0xAA00_03E0 | ((rm as u32) << 16) | (rd as u32);
        self.emit(w, format!("mov x{rd}, x{rm}"));
    }

    fn sub_sp(&mut self, bytes: u32) {
        if bytes > 0 {
            let w = 0xD100_03FF | ((bytes & 0xFFF) << 10);
            self.emit(w, format!("sub sp, sp, #{bytes}"));
        }
    }

    fn add_sp(&mut self, bytes: u32) {
        if bytes > 0 {
            let w = 0x9100_03FF | ((bytes & 0xFFF) << 10);
            self.emit(w, format!("add sp, sp, #{bytes}"));
        }
    }

    fn str_d_uoff(&mut self, rt: u8, rn: u8, byte_off: u32) {
        let uimm12 = (byte_off / 8) & 0xFFF;
        let base = if rn == 31 { "sp".to_string() } else { format!("x{rn}") };
        let w = 0xFD00_0000 | (uimm12 << 10) | ((rn as u32) << 5) | (rt as u32);
        if byte_off == 0 {
            self.emit(w, format!("str d{rt}, [{base}]"));
        } else {
            self.emit(w, format!("str d{rt}, [{base}, #{byte_off}]"));
        }
    }

    fn ldr_d_uoff(&mut self, rt: u8, rn: u8, byte_off: u32) {
        let uimm12 = (byte_off / 8) & 0xFFF;
        let base = if rn == 31 { "sp".to_string() } else { format!("x{rn}") };
        let w = 0xFD40_0000 | (uimm12 << 10) | ((rn as u32) << 5) | (rt as u32);
        if byte_off == 0 {
            self.emit(w, format!("ldr d{rt}, [{base}]"));
        } else {
            self.emit(w, format!("ldr d{rt}, [{base}, #{byte_off}]"));
        }
    }

    fn stp_d_off(&mut self, rt1: u8, rt2: u8, rn: u8, byte_off: i32) {
        let imm7 = ((byte_off / 8) as u32) & 0x7F;
        let base = if rn == 31 { "sp".to_string() } else { format!("x{rn}") };
        let w = 0x6D00_0000 | (imm7 << 15) | ((rt2 as u32) << 10) | ((rn as u32) << 5) | (rt1 as u32);
        if byte_off == 0 {
            self.emit(w, format!("stp d{rt1}, d{rt2}, [{base}]"));
        } else {
            self.emit(w, format!("stp d{rt1}, d{rt2}, [{base}, #{byte_off}]"));
        }
    }

    // --- Scalar Double-Precision FP Encoders ---
    fn fmov_d(&mut self, rd: u8, rn: u8) {
        if rd != rn {
            let w = 0x1E60_4000 | ((rn as u32) << 5) | (rd as u32);
            self.emit(w, format!("fmov d{rd}, d{rn}"));
        }
    }

    fn fmov_d_zero(&mut self, rd: u8) {
        let w = 0x9E67_03E0 | (rd as u32);
        self.emit(w, format!("fmov d{rd}, xzr          ; 0.0"));
    }

    fn ldr_d_const(&mut self, rd: u8, val: f64) {
        if val == 0.0 && !val.is_sign_negative() {
            self.fmov_d_zero(rd);
            return;
        }
        let idx = self.emit(0x5C00_0000 | (rd as u32), format!("ldr d{rd}, =const({val:?})"));
        self.const_patches.push((idx, rd, val.to_bits()));
    }

    fn fabs_d(&mut self, rd: u8, rn: u8) {
        let w = 0x1E60_C000 | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fabs d{rd}, d{rn}"));
    }

    fn fneg_d(&mut self, rd: u8, rn: u8) {
        let w = 0x1E61_4000 | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fneg d{rd}, d{rn}"));
    }

    fn fsqrt_d(&mut self, rd: u8, rn: u8) {
        let w = 0x1E61_C000 | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fsqrt d{rd}, d{rn}"));
    }

    fn fadd_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_2800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fadd d{rd}, d{rn}, d{rm}"));
    }

    fn fsub_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_3800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fsub d{rd}, d{rn}, d{rm}"));
    }

    fn fmul_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_0800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fmul d{rd}, d{rn}, d{rm}"));
    }

    fn fdiv_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_1800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fdiv d{rd}, d{rn}, d{rm}"));
    }

    fn fmaxnm_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_6800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fmaxnm d{rd}, d{rn}, d{rm}"));
    }

    fn fminnm_d(&mut self, rd: u8, rn: u8, rm: u8) {
        let w = 0x1E60_7800 | ((rm as u32) << 16) | ((rn as u32) << 5) | (rd as u32);
        self.emit(w, format!("fminnm d{rd}, d{rn}, d{rm}"));
    }

    fn fmadd_d(&mut self, rd: u8, rn: u8, rm: u8, ra: u8) {
        // Dd = Da + Dn * Dm
        let w = 0x1F40_0000
            | ((rm as u32) << 16)
            | ((ra as u32) << 10)
            | ((rn as u32) << 5)
            | (rd as u32);
        self.emit(w, format!("fmadd d{rd}, d{rn}, d{rm}, d{ra}"));
    }

    fn fmsub_d(&mut self, rd: u8, rn: u8, rm: u8, ra: u8) {
        // Dd = Da - Dn * Dm
        let w = 0x1F40_8000
            | ((rm as u32) << 16)
            | ((ra as u32) << 10)
            | ((rn as u32) << 5)
            | (rd as u32);
        self.emit(w, format!("fmsub d{rd}, d{rn}, d{rm}, d{ra}"));
    }

    fn fcmp_zero_d(&mut self, rn: u8) {
        let w = 0x1E60_2008 | ((rn as u32) << 5);
        self.emit(w, format!("fcmp d{rn}, #0.0"));
    }

    fn fcsel_mi_d(&mut self, rd: u8, rn_neg: u8, rm_nonneg: u8) {
        // cond = 0b0100 (MI: N == 1, strictly negative)
        let w =
            0x1E60_0C00 | ((rm_nonneg as u32) << 16) | (0b0100 << 12) | ((rn_neg as u32) << 5) | (rd as u32);
        self.emit(w, format!("fcsel d{rd}, d{rn_neg}, d{rm_nonneg}, mi"));
    }

    fn load_addr_x9(&mut self, addr: u64, sym: &str) {
        let p0 = (addr & 0xFFFF) as u32;
        let p1 = ((addr >> 16) & 0xFFFF) as u32;
        let p2 = ((addr >> 32) & 0xFFFF) as u32;
        let p3 = ((addr >> 48) & 0xFFFF) as u32;
        self.emit(0xD280_0009 | (p0 << 5), format!("movz x9, #0x{p0:04x}          ; &{sym}"));
        if p1 != 0 {
            self.emit(0xF2A0_0009 | (p1 << 5), format!("movk x9, #0x{p1:04x}, lsl #16"));
        }
        if p2 != 0 {
            self.emit(0xF2C0_0009 | (p2 << 5), format!("movk x9, #0x{p2:04x}, lsl #32"));
        }
        if p3 != 0 {
            self.emit(0xF2E0_0009 | (p3 << 5), format!("movk x9, #0x{p3:04x}, lsl #48"));
        }
    }

    fn blr_x9(&mut self, sym: &str) {
        self.emit(0xD63F_0120, format!("blr x9                   ; call {sym}"));
    }

    fn ret(&mut self) {
        self.emit(0xD65F_03C0, "ret");
    }
}

/// Compiles `SsaProgram` into raw AArch64 (`A64`) 32-bit machine words + annotated disassembly.
pub fn assemble_arm64(prog: &SsaProgram, ext_fns: ExtFnTable) -> Arm64Artifact {
    let plan = allocate_registers(prog);
    let mut b = Arm64Builder::new();

    // Stack layout: [0 .. saved_fp_bytes) = saved callee d8..d15;
    //               [saved_fp_bytes .. frame_bytes) = spill slots (8 bytes each), 16-byte aligned!
    let saved_fp_count = plan.used_callee_saved.len() as u32;
    let total_slots = saved_fp_count + (plan.spill_count as u32);
    let frame_bytes = (total_slots * 8).div_ceil(16) * 16;
    let spill_base_off = saved_fp_count * 8;

    // Prologue
    b.stp_pre_x(29, 30, -16);
    b.mov_sp_to_fp();
    b.stp_pre_x(19, 20, -16);
    b.mov_x(19, 0); // x19 = out_ptr (`*mut [f64; 4]`)
    b.sub_sp(frame_bytes);

    for (idx, &dreg) in plan.used_callee_saved.iter().enumerate() {
        b.str_d_uoff(dreg, 31, (idx as u32) * 8);
    }

    // Move incoming ABI arguments `d0..d3` (`x, y, z, t`) immediately to their allocated homes!
    // Because `d0..d3` are strictly disjoint from `CALLER_POOL` (`d4..d27`) and `CALLEE_POOL` (`d8..d15`),
    // no parallel-move conflict can ever occur!
    for (v, op) in prog.insts.iter().enumerate() {
        if let SsaOp::Param(vid) = *op {
            let src_d = vid.index() as u8;
            match plan.locs[v] {
                RegLoc::Reg(dst_d) => b.fmov_d(dst_d, src_d),
                RegLoc::Spill(slot) => {
                    b.str_d_uoff(src_d, 31, spill_base_off + (slot as u32) * 8);
                }
            }
        }
    }

    let get_op = |b: &mut Arm64Builder, v: VReg, scratch: u8| -> u8 {
        match plan.locs[v] {
            RegLoc::Reg(r) => r,
            RegLoc::Spill(slot) => {
                b.ldr_d_uoff(scratch, 31, spill_base_off + (slot as u32) * 8);
                scratch
            }
        }
    };

    let finish_dst = |b: &mut Arm64Builder, v: VReg, computed_reg: u8| {
        match plan.locs[v] {
            RegLoc::Reg(r) => b.fmov_d(r, computed_reg),
            RegLoc::Spill(slot) => {
                b.str_d_uoff(computed_reg, 31, spill_base_off + (slot as u32) * 8);
            }
        }
    };

    let dst_target = |v: VReg| -> u8 {
        match plan.locs[v] {
            RegLoc::Reg(r) => r,
            RegLoc::Spill(_) => SCRATCH_A,
        }
    };

    for (v, &op) in prog.insts.iter().enumerate() {
        match op {
            SsaOp::Param(_) => {
                // Already captured at entry prologue!
            }
            SsaOp::Const(c) => {
                let rd = dst_target(v);
                b.ldr_d_const(rd, c.val());
                finish_dst(&mut b, v, rd);
            }
            SsaOp::Unary(uop, a) => match uop {
                UnaryOp::Neg => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rd = dst_target(v);
                    b.fneg_d(rd, ra);
                    finish_dst(&mut b, v, rd);
                }
                UnaryOp::Abs => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rd = dst_target(v);
                    b.fabs_d(rd, ra);
                    finish_dst(&mut b, v, rd);
                }
                UnaryOp::Sqrt => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rd = dst_target(v);
                    b.fmov_d_zero(SCRATCH_B);
                    b.fmaxnm_d(rd, ra, SCRATCH_B);
                    b.fsqrt_d(rd, rd);
                    finish_dst(&mut b, v, rd);
                }
                UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Exp | UnaryOp::Ln | UnaryOp::Tanh => {
                    let ra = get_op(&mut b, a, 0);
                    b.fmov_d(0, ra);
                    let (addr, sym) = match uop {
                        UnaryOp::Sin => (ext_fns.sin, "sin"),
                        UnaryOp::Cos => (ext_fns.cos, "cos"),
                        UnaryOp::Exp => (ext_fns.exp, "exp"),
                        UnaryOp::Ln => (ext_fns.ln, "ln"),
                        UnaryOp::Tanh => (ext_fns.tanh, "tanh"),
                        _ => unreachable!(),
                    };
                    b.load_addr_x9(addr, sym);
                    b.blr_x9(sym);
                    finish_dst(&mut b, v, 0);
                }
            },
            SsaOp::Binary(bop, a, rhs) => match bop {
                BinaryOp::Add => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fadd_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Sub => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fsub_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Mul => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fmul_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Div => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fdiv_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Min => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fminnm_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Max => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    let rd = dst_target(v);
                    b.fmaxnm_d(rd, ra, rb);
                    finish_dst(&mut b, v, rd);
                }
                BinaryOp::Pow => {
                    let ra = get_op(&mut b, a, SCRATCH_A);
                    let rb = get_op(&mut b, rhs, SCRATCH_B);
                    b.fmov_d(0, ra);
                    b.fmov_d(1, rb);
                    b.load_addr_x9(ext_fns.pow, "pow");
                    b.blr_x9("pow");
                    finish_dst(&mut b, v, 0);
                }
            },
            SsaOp::Fmadd { a, b: m, addend } => {
                let ra = get_op(&mut b, a, SCRATCH_A);
                let rm = get_op(&mut b, m, SCRATCH_B);
                let rc = get_op(&mut b, addend, SCRATCH_C);
                let rd = dst_target(v);
                b.fmadd_d(rd, ra, rm, rc);
                finish_dst(&mut b, v, rd);
            }
            SsaOp::Fmsub { a, b: m, minuend } => {
                let ra = get_op(&mut b, a, SCRATCH_A);
                let rm = get_op(&mut b, m, SCRATCH_B);
                let rc = get_op(&mut b, minuend, SCRATCH_C);
                let rd = dst_target(v);
                b.fmsub_d(rd, ra, rm, rc);
                finish_dst(&mut b, v, rd);
            }
            SsaOp::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => {
                let rc = get_op(&mut b, cond, SCRATCH_A);
                let rneg = get_op(&mut b, if_neg, SCRATCH_B);
                let rpos = get_op(&mut b, if_nonneg, SCRATCH_C);
                let rd = dst_target(v);
                b.fcmp_zero_d(rc);
                b.fcsel_mi_d(rd, rneg, rpos);
                finish_dst(&mut b, v, rd);
            }
        }
    }

    // Store `[out_f, out_gx, out_gy, out_gz]` via paired 128-bit `STP` writes to `[x19]` and `[x19, #16]`!
    let rf = get_op(&mut b, prog.outputs[0], SCRATCH_A);
    let rgx = get_op(&mut b, prog.outputs[1], SCRATCH_B);
    b.stp_d_off(rf, rgx, 19, 0);

    let rgy = get_op(&mut b, prog.outputs[2], SCRATCH_A);
    let rgz = get_op(&mut b, prog.outputs[3], SCRATCH_B);
    b.stp_d_off(rgy, rgz, 19, 16);

    // Also place `out_f` in `d0` for direct scalar convenience.
    let rf_ret = get_op(&mut b, prog.outputs[0], 0);
    b.fmov_d(0, rf_ret);

    // Epilogue
    for (idx, &dreg) in plan.used_callee_saved.iter().enumerate() {
        b.ldr_d_uoff(dreg, 31, (idx as u32) * 8);
    }
    b.add_sp(frame_bytes);
    b.ldp_post_x(19, 20, 16);
    b.ldp_post_x(29, 30, 16);
    b.ret();

    let code_inst_count = b.words.len();

    // Emit 8-byte-aligned PC-relative IEEE-754 constant pool & patch `LDR Dt, #imm19`.
    if !b.const_patches.is_empty() {
        if !b.words.len().is_multiple_of(2) {
            b.emit(0xD503_201F, "nop                      ; align literal pool");
        }
        let mut pool_index: HashMap<u64, usize> = HashMap::new();
        let patches = std::mem::take(&mut b.const_patches);
        for (ldr_idx, rd, bits) in patches {
            let const_word_idx = *pool_index.entry(bits).or_insert_with(|| {
                let idx = b.words.len();
                b.words.push((bits & 0xFFFF_FFFF) as u32);
                b.words.push((bits >> 32) as u32);
                idx
            });
            let imm19 = (const_word_idx as i32) - (ldr_idx as i32);
            b.words[ldr_idx] =
                0x5C00_0000 | (((imm19 as u32) & 0x7FFFF) << 5) | (rd as u32);
        }
    }

    let mut disasm = String::new();
    let _ = writeln!(
        disasm,
        "; Morpho AArch64 Native JIT ({code_inst_count} A64 instructions, {} callee-saved FP, {} spills)",
        plan.used_callee_saved.len(),
        plan.spill_count
    );
    for &(idx, ref text) in &b.lines {
        let byte_off = idx * 4;
        let w = b.words[idx];
        let _ = writeln!(disasm, "  {byte_off:04x}:  {w:08x}    {text}");
    }

    Arm64Artifact {
        words: b.words,
        disassembly: disasm,
        code_inst_count,
    }
}

/// Executable Apple Silicon `MAP_JIT` native machine-code kernel!
#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
pub struct NativeArm64Jit {
    ptr: *mut core::ffi::c_void,
    map_len: usize,
    func: unsafe extern "C" fn(f64, f64, f64, f64, *mut f64) -> f64,
    pub artifact: Arm64Artifact,
}

#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
unsafe impl Send for NativeArm64Jit {}
#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
unsafe impl Sync for NativeArm64Jit {}

#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
unsafe extern "C" {
    fn mmap(
        addr: *mut core::ffi::c_void,
        len: usize,
        prot: i32,
        flags: i32,
        fd: i32,
        offset: i64,
    ) -> *mut core::ffi::c_void;
    fn munmap(addr: *mut core::ffi::c_void, len: usize) -> i32;
    fn pthread_jit_write_protect_np(enabled: i32);
    fn sys_icache_invalidate(start: *mut core::ffi::c_void, len: usize);
}

#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
impl NativeArm64Jit {
    pub fn compile(prog: &SsaProgram) -> Result<Self, String> {
        let artifact = assemble_arm64(prog, ExtFnTable::native_thunks());
        let byte_len = (artifact.words.len() * 4).max(4096);
        let page_aligned = byte_len.div_ceil(16384) * 16384;

        // PROT_READ(1) | PROT_WRITE(2) | PROT_EXEC(4), MAP_PRIVATE(2) | MAP_JIT(0x800) | MAP_ANON(0x1000)
        let ptr = unsafe {
            mmap(
                core::ptr::null_mut(),
                page_aligned,
                1 | 2 | 4,
                0x0002 | 0x0800 | 0x1000,
                -1,
                0,
            )
        };
        if ptr as isize == -1 || ptr.is_null() {
            return Err("mmap(MAP_JIT) failed on Apple Silicon".to_string());
        }

        unsafe {
            pthread_jit_write_protect_np(0);
            core::ptr::copy_nonoverlapping(
                artifact.words.as_ptr(),
                ptr as *mut u32,
                artifact.words.len(),
            );
            pthread_jit_write_protect_np(1);
            sys_icache_invalidate(ptr, artifact.words.len() * 4);
        }

        let func: unsafe extern "C" fn(f64, f64, f64, f64, *mut f64) -> f64 =
            unsafe { core::mem::transmute(ptr) };

        Ok(Self {
            ptr,
            map_len: page_aligned,
            func,
            artifact,
        })
    }

    #[inline]
    pub fn eval(&self, vars: [f64; 4]) -> [f64; 4] {
        let mut out = [0.0_f64; 4];
        unsafe {
            (self.func)(vars[0], vars[1], vars[2], vars[3], out.as_mut_ptr());
        }
        out
    }
}

#[cfg(all(target_arch = "aarch64", target_os = "macos"))]
impl Drop for NativeArm64Jit {
    fn drop(&mut self) {
        if !self.ptr.is_null() {
            unsafe {
                munmap(self.ptr, self.map_len);
            }
        }
    }
}
