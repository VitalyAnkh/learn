use std::collections::HashMap;
use std::fmt::Write;

use crate::ast::{BinaryOp, Bits64, ExprPool, MathNode, NodeId, UnaryOp, VarId};

pub type VReg = usize;

#[derive(Clone, Copy, Debug, PartialEq, Eq, Hash)]
pub enum SsaOp {
    Param(VarId),
    Const(Bits64),
    Unary(UnaryOp, VReg),
    Binary(BinaryOp, VReg, VReg),
    /// Fused multiply-add: `a * b + addend`
    Fmadd {
        a: VReg,
        b: VReg,
        addend: VReg,
    },
    /// Fused multiply-subtract: `minuend - a * b`
    Fmsub {
        a: VReg,
        b: VReg,
        minuend: VReg,
    },
    /// Branchless conditional select: `if cond < 0.0 { if_neg } else { if_nonneg }`
    SelectNeg {
        cond: VReg,
        if_neg: VReg,
        if_nonneg: VReg,
    },
}

impl SsaOp {
    pub fn is_ext_call(self) -> bool {
        matches!(
            self,
            Self::Unary(
                UnaryOp::Sin | UnaryOp::Cos | UnaryOp::Exp | UnaryOp::Ln | UnaryOp::Tanh,
                _
            ) | Self::Binary(BinaryOp::Pow, _, _)
        )
    }

    pub fn for_each_use<F: FnMut(VReg)>(self, mut f: F) {
        match self {
            Self::Param(_) | Self::Const(_) => {}
            Self::Unary(_, a) => f(a),
            Self::Binary(_, a, b) => {
                f(a);
                f(b);
            }
            Self::Fmadd { a, b, addend } => {
                f(a);
                f(b);
                f(addend);
            }
            Self::Fmsub { a, b, minuend } => {
                f(a);
                f(b);
                f(minuend);
            }
            Self::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => {
                f(cond);
                f(if_neg);
                f(if_nonneg);
            }
        }
    }

    pub fn remap<F: Fn(VReg) -> VReg>(self, f: F) -> Self {
        match self {
            Self::Param(_) | Self::Const(_) => self,
            Self::Unary(op, a) => Self::Unary(op, f(a)),
            Self::Binary(op, a, b) => {
                let (mut na, mut nb) = (f(a), f(b));
                if op.is_commutative() && na > nb {
                    std::mem::swap(&mut na, &mut nb);
                }
                Self::Binary(op, na, nb)
            }
            Self::Fmadd { a, b, addend } => Self::Fmadd {
                a: f(a),
                b: f(b),
                addend: f(addend),
            },
            Self::Fmsub { a, b, minuend } => Self::Fmsub {
                a: f(a),
                b: f(b),
                minuend: f(minuend),
            },
            Self::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => Self::SelectNeg {
                cond: f(cond),
                if_neg: f(if_neg),
                if_nonneg: f(if_nonneg),
            },
        }
    }

    pub fn cost(self) -> u32 {
        match self {
            Self::Param(_) | Self::Const(_) => 0,
            Self::Unary(op, _) => op.cost(),
            Self::Binary(op, _, _) => op.cost(),
            Self::Fmadd { .. } | Self::Fmsub { .. } => 2,
            Self::SelectNeg { .. } => 2,
        }
    }
}

/// Linear 3-Address SSA program computing `[f, df/dx, df/dy, df/dz]`.
#[derive(Clone, Debug)]
pub struct SsaProgram {
    pub insts: Vec<SsaOp>,
    pub outputs: [VReg; 4],
}

impl SsaProgram {
    /// Lowers a 4-output `[f, gx, gy, gz]` DAG into SSA with Global Value Numbering (CSE),
    /// optional Fused Multiply-Add (`fmadd`/`fmsub`) fusion, and Dead Code Elimination.
    pub fn lower_from_dag(pool: &ExprPool, roots: [NodeId; 4], fuse_fma: bool) -> Self {
        let mut insts = Vec::new();
        let mut gvn: HashMap<SsaOp, VReg> = HashMap::new();
        let mut node_to_vreg: HashMap<NodeId, VReg> = HashMap::new();

        fn emit(op: SsaOp, insts: &mut Vec<SsaOp>, gvn: &mut HashMap<SsaOp, VReg>) -> VReg {
            let canon = match op {
                SsaOp::Binary(bop, a, b) if bop.is_commutative() && a > b => {
                    SsaOp::Binary(bop, b, a)
                }
                other => other,
            };
            if let Some(&v) = gvn.get(&canon) {
                return v;
            }
            let v = insts.len();
            insts.push(canon);
            gvn.insert(canon, v);
            v
        }

        fn lower_rec(
            pool: &ExprPool,
            id: NodeId,
            insts: &mut Vec<SsaOp>,
            gvn: &mut HashMap<SsaOp, VReg>,
            memo: &mut HashMap<NodeId, VReg>,
        ) -> VReg {
            if let Some(&v) = memo.get(&id) {
                return v;
            }
            let op = match pool.node(id) {
                MathNode::Const(c) => SsaOp::Const(c),
                MathNode::Var(vid) => SsaOp::Param(vid),
                MathNode::Unary(uop, a) => {
                    let va = lower_rec(pool, a, insts, gvn, memo);
                    SsaOp::Unary(uop, va)
                }
                MathNode::Binary(bop, a, b) => {
                    let va = lower_rec(pool, a, insts, gvn, memo);
                    let vb = lower_rec(pool, b, insts, gvn, memo);
                    SsaOp::Binary(bop, va, vb)
                }
                MathNode::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    let vc = lower_rec(pool, cond, insts, gvn, memo);
                    let vu = lower_rec(pool, if_neg, insts, gvn, memo);
                    let vv = lower_rec(pool, if_nonneg, insts, gvn, memo);
                    if vu == vv {
                        memo.insert(id, vu);
                        return vu;
                    }
                    SsaOp::SelectNeg {
                        cond: vc,
                        if_neg: vu,
                        if_nonneg: vv,
                    }
                }
            };
            let v = emit(op, insts, gvn);
            memo.insert(id, v);
            v
        }

        let outputs = roots.map(|r| lower_rec(pool, r, &mut insts, &mut gvn, &mut node_to_vreg));
        let mut prog = Self { insts, outputs };
        if fuse_fma {
            prog.pass_fuse_fma();
        }
        prog.pass_dce_and_gvn();
        prog
    }

    fn pass_fuse_fma(&mut self) {
        let mut uses = vec![0u32; self.insts.len()];
        for &op in &self.insts {
            op.for_each_use(|u| uses[u] += 1);
        }
        for &o in &self.outputs {
            uses[o] += 1;
        }

        for i in 0..self.insts.len() {
            match self.insts[i] {
                SsaOp::Binary(BinaryOp::Add, lhs, rhs) => {
                    if uses[lhs] == 1
                        && let SsaOp::Binary(BinaryOp::Mul, a, b) = self.insts[lhs]
                    {
                        self.insts[i] = SsaOp::Fmadd { a, b, addend: rhs };
                    } else if uses[rhs] == 1
                        && let SsaOp::Binary(BinaryOp::Mul, a, b) = self.insts[rhs]
                    {
                        self.insts[i] = SsaOp::Fmadd { a, b, addend: lhs };
                    }
                }
                SsaOp::Binary(BinaryOp::Sub, lhs, rhs) => {
                    if uses[rhs] == 1
                        && let SsaOp::Binary(BinaryOp::Mul, a, b) = self.insts[rhs]
                    {
                        self.insts[i] = SsaOp::Fmsub {
                            a,
                            b,
                            minuend: lhs,
                        };
                    }
                }
                _ => {}
            }
        }
    }

    /// Eliminates dead instructions, deduplicates via GVN, and compacts `v0..v_{n-1}`.
    pub fn pass_dce_and_gvn(&mut self) {
        let mut live = vec![false; self.insts.len()];
        for &o in &self.outputs {
            live[o] = true;
        }
        for i in (0..self.insts.len()).rev() {
            if live[i] {
                self.insts[i].for_each_use(|u| live[u] = true);
            }
        }

        let mut new_insts = Vec::with_capacity(self.insts.len());
        let mut gvn: HashMap<SsaOp, VReg> = HashMap::new();
        let mut old_to_new = vec![0usize; self.insts.len()];

        for (old_idx, &op) in self.insts.iter().enumerate() {
            if !live[old_idx] {
                continue;
            }
            let mapped = op.remap(|v| old_to_new[v]);
            if let Some(&existing) = gvn.get(&mapped) {
                old_to_new[old_idx] = existing;
            } else {
                let new_idx = new_insts.len();
                new_insts.push(mapped);
                gvn.insert(mapped, new_idx);
                old_to_new[old_idx] = new_idx;
            }
        }

        self.insts = new_insts;
        self.outputs = self.outputs.map(|o| old_to_new[o]);
    }

    /// Produces a specialized single-output `SsaProgram` computing only `out_f` (for value-only fast paths).
    pub fn slice_value_only(&self) -> Vec<(VReg, SsaOp)> {
        let mut live = vec![false; self.insts.len()];
        live[self.outputs[0]] = true;
        for i in (0..self.insts.len()).rev() {
            if live[i] {
                self.insts[i].for_each_use(|u| live[u] = true);
            }
        }
        self.insts
            .iter()
            .copied()
            .enumerate()
            .filter(|&(i, _)| live[i])
            .collect()
    }

    pub fn weighted_cost(&self) -> u32 {
        self.insts.iter().map(|op| op.cost()).sum()
    }

    /// Fast register-file Virtual Machine evaluator for `[f, df/dx, df/dy, df/dz]`.
    pub fn eval(&self, vars: [f64; 4]) -> [f64; 4] {
        let mut regs = vec![0.0_f64; self.insts.len()];
        self.eval_with_buf(vars, &mut regs)
    }

    #[inline]
    pub fn eval_with_buf(&self, vars: [f64; 4], regs: &mut [f64]) -> [f64; 4] {
        for (i, &op) in self.insts.iter().enumerate() {
            regs[i] = match op {
                SsaOp::Param(v) => vars[v.index()],
                SsaOp::Const(c) => c.val(),
                SsaOp::Unary(uop, a) => uop.eval(regs[a]),
                SsaOp::Binary(bop, a, b) => bop.eval(regs[a], regs[b]),
                SsaOp::Fmadd { a, b, addend } => regs[a].mul_add(regs[b], regs[addend]),
                SsaOp::Fmsub { a, b, minuend } => (-regs[a]).mul_add(regs[b], regs[minuend]),
                SsaOp::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    if regs[cond] < 0.0 {
                        regs[if_neg]
                    } else {
                        regs[if_nonneg]
                    }
                }
            };
        }
        self.outputs.map(|o| regs[o])
    }

    /// Formats the 3-address SSA IR for human inspection in the CLI and Studio.
    pub fn dump_ir(&self) -> String {
        let mut out = String::new();
        let _ = writeln!(
            out,
            "; Morpho SSA 3-Address IR ({} insts, weighted cost = {})",
            self.insts.len(),
            self.weighted_cost()
        );
        for (i, &op) in self.insts.iter().enumerate() {
            let _ = write!(out, "  v{i:<3} = ");
            match op {
                SsaOp::Param(v) => {
                    let _ = writeln!(out, "param.f64 {}", v.name());
                }
                SsaOp::Const(c) => {
                    let _ = writeln!(out, "const.f64 {:?}", c.val());
                }
                SsaOp::Unary(uop, a) => {
                    let mnemonic = match uop {
                        UnaryOp::Neg => "fneg",
                        UnaryOp::Abs => "fabs",
                        UnaryOp::Sqrt => "fsqrt",
                        UnaryOp::Sin => "call.sin",
                        UnaryOp::Cos => "call.cos",
                        UnaryOp::Exp => "call.exp",
                        UnaryOp::Ln => "call.ln",
                        UnaryOp::Tanh => "call.tanh",
                    };
                    let _ = writeln!(out, "{mnemonic} v{a}");
                }
                SsaOp::Binary(bop, a, b) => {
                    let mnemonic = match bop {
                        BinaryOp::Add => "fadd",
                        BinaryOp::Sub => "fsub",
                        BinaryOp::Mul => "fmul",
                        BinaryOp::Div => "fdiv",
                        BinaryOp::Min => "fmin",
                        BinaryOp::Max => "fmax",
                        BinaryOp::Pow => "call.pow",
                    };
                    let _ = writeln!(out, "{mnemonic} v{a}, v{b}");
                }
                SsaOp::Fmadd { a, b, addend } => {
                    let _ = writeln!(out, "fmadd v{a}, v{b}, v{addend}   ; v{a}*v{b} + v{addend}");
                }
                SsaOp::Fmsub { a, b, minuend } => {
                    let _ = writeln!(out, "fmsub v{a}, v{b}, v{minuend}   ; v{minuend} - v{a}*v{b}");
                }
                SsaOp::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    let _ = writeln!(out, "fcsel.lt0 v{cond}, v{if_neg}, v{if_nonneg}");
                }
            }
        }
        let [vf, vgx, vgy, vgz] = self.outputs;
        let _ = writeln!(
            out,
            "  ret {{ f: v{vf}, gx: v{vgx}, gy: v{vgy}, gz: v{vgz} }}"
        );
        out
    }
}
