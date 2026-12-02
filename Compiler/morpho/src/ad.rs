use std::collections::HashMap;

use crate::ast::{BinaryOp, ExprPool, MathNode, NodeId, UnaryOp, VarId};

impl ExprPool {
    #[inline]
    fn is_zero(&self, id: NodeId) -> bool {
        matches!(self.node(id), MathNode::Const(c) if c.val() == 0.0)
    }

    #[inline]
    fn is_one(&self, id: NodeId) -> bool {
        matches!(self.node(id), MathNode::Const(c) if c.val() == 1.0)
    }

    #[inline]
    fn ad_add(&mut self, a: NodeId, b: NodeId) -> NodeId {
        if self.is_zero(a) {
            b
        } else if self.is_zero(b) {
            a
        } else {
            self.add(a, b)
        }
    }

    #[inline]
    fn ad_sub(&mut self, a: NodeId, b: NodeId) -> NodeId {
        if self.is_zero(b) {
            a
        } else if self.is_zero(a) {
            self.neg(b)
        } else {
            self.sub(a, b)
        }
    }

    #[inline]
    fn ad_mul(&mut self, a: NodeId, b: NodeId) -> NodeId {
        if self.is_zero(a) || self.is_zero(b) {
            self.zero()
        } else if self.is_one(a) {
            b
        } else if self.is_one(b) {
            a
        } else {
            self.mul(a, b)
        }
    }

    /// Memoized forward symbolic differentiation on the DAG (`diff(expr, var)`).
    /// Supports arbitrary higher-order nested derivatives in O(|DAG|) time.
    pub fn symbolic_diff(&mut self, root: NodeId, target: VarId) -> NodeId {
        let mut memo = HashMap::new();
        self.symbolic_diff_rec(root, target, &mut memo)
    }

    fn symbolic_diff_rec(
        &mut self,
        id: NodeId,
        target: VarId,
        memo: &mut HashMap<NodeId, NodeId>,
    ) -> NodeId {
        if let Some(&cached) = memo.get(&id) {
            return cached;
        }
        let res = match self.node(id) {
            MathNode::Const(_) => self.zero(),
            MathNode::Var(v) => {
                if v == target {
                    self.one()
                } else {
                    self.zero()
                }
            }
            MathNode::Unary(op, a) => {
                let da = self.symbolic_diff_rec(a, target, memo);
                if self.is_zero(da) {
                    self.zero()
                } else {
                    match op {
                        UnaryOp::Neg => self.neg(da),
                        UnaryOp::Abs => {
                            let neg_da = self.neg(da);
                            self.select_neg(a, neg_da, da)
                        }
                        UnaryOp::Sqrt => {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            let sq = self.unary(UnaryOp::Sqrt, safe_a);
                            let two = self.num(2.0);
                            let denom = self.mul(two, sq);
                            self.div(da, denom)
                        }
                        UnaryOp::Sin => {
                            let c = self.unary(UnaryOp::Cos, a);
                            self.ad_mul(c, da)
                        }
                        UnaryOp::Cos => {
                            let s = self.unary(UnaryOp::Sin, a);
                            let ns = self.neg(s);
                            self.ad_mul(ns, da)
                        }
                        UnaryOp::Exp => {
                            let e = self.unary(UnaryOp::Exp, a);
                            self.ad_mul(e, da)
                        }
                        UnaryOp::Ln => {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            self.div(da, safe_a)
                        }
                        UnaryOp::Tanh => {
                            let th = self.unary(UnaryOp::Tanh, a);
                            let th2 = self.mul(th, th);
                            let one = self.one();
                            let sech2 = self.sub(one, th2);
                            self.ad_mul(sech2, da)
                        }
                    }
                }
            }
            MathNode::Binary(op, a, b) => {
                let da = self.symbolic_diff_rec(a, target, memo);
                let db = self.symbolic_diff_rec(b, target, memo);
                match op {
                    BinaryOp::Add => self.ad_add(da, db),
                    BinaryOp::Sub => self.ad_sub(da, db),
                    BinaryOp::Mul => {
                        let t1 = self.ad_mul(da, b);
                        let t2 = self.ad_mul(a, db);
                        self.ad_add(t1, t2)
                    }
                    BinaryOp::Div => {
                        let t1 = self.ad_mul(da, b);
                        let t2 = self.ad_mul(a, db);
                        let num = self.ad_sub(t1, t2);
                        if self.is_zero(num) {
                            self.zero()
                        } else {
                            let b2 = self.mul(b, b);
                            self.div(num, b2)
                        }
                    }
                    BinaryOp::Min => {
                        let diff_ab = self.sub(a, b);
                        self.select_neg(diff_ab, da, db)
                    }
                    BinaryOp::Max => {
                        let diff_ba = self.sub(b, a);
                        self.select_neg(diff_ba, da, db)
                    }
                    BinaryOp::Pow => {
                        if let MathNode::Const(c) = self.node(b) {
                            let exp_val = c.val();
                            if exp_val == 0.0 || self.is_zero(da) {
                                self.zero()
                            } else {
                                let c_node = self.num(exp_val);
                                let c_minus_1 = self.num(exp_val - 1.0);
                                let p = if exp_val == 2.0 {
                                    a
                                } else if exp_val == 1.0 {
                                    self.one()
                                } else {
                                    self.binary(BinaryOp::Pow, a, c_minus_1)
                                };
                                let cp = self.ad_mul(c_node, p);
                                self.ad_mul(cp, da)
                            }
                        } else {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            let term1 = if self.is_zero(da) {
                                self.zero()
                            } else {
                                let b_da = self.ad_mul(b, da);
                                self.div(b_da, safe_a)
                            };
                            let term2 = if self.is_zero(db) {
                                self.zero()
                            } else {
                                let lna = self.unary(UnaryOp::Ln, safe_a);
                                self.ad_mul(lna, db)
                            };
                            let sum = self.ad_add(term1, term2);
                            self.ad_mul(id, sum)
                        }
                    }
                }
            }
            MathNode::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => {
                let d_neg = self.symbolic_diff_rec(if_neg, target, memo);
                let d_nonneg = self.symbolic_diff_rec(if_nonneg, target, memo);
                self.select_neg(cond, d_neg, d_nonneg)
            }
        };
        memo.insert(id, res);
        res
    }

    /// Single-pass Reverse-Mode Adjoint Automatic Differentiation over the topological DAG.
    /// Computes exact `[df/dx, df/dy, df/dz]` simultaneously while sharing intermediate nodes
    /// with the primal evaluation graph `f`.
    pub fn reverse_grad_xyz(&mut self, root: NodeId) -> [NodeId; 3] {
        let zero = self.zero();
        let one = self.one();
        let mut adj = vec![zero; root + 1];
        adj[root] = one;

        for i in (0..=root).rev() {
            let bar = adj[i];
            if bar == zero {
                continue;
            }
            match self.node(i) {
                MathNode::Const(_) | MathNode::Var(_) => {}
                MathNode::Unary(op, a) => {
                    let contrib = match op {
                        UnaryOp::Neg => self.neg(bar),
                        UnaryOp::Abs => {
                            let neg_bar = self.neg(bar);
                            self.select_neg(a, neg_bar, bar)
                        }
                        UnaryOp::Sqrt => {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            let sq = self.unary(UnaryOp::Sqrt, safe_a);
                            let two = self.num(2.0);
                            let denom = self.mul(two, sq);
                            self.div(bar, denom)
                        }
                        UnaryOp::Sin => {
                            let c = self.unary(UnaryOp::Cos, a);
                            self.ad_mul(bar, c)
                        }
                        UnaryOp::Cos => {
                            let s = self.unary(UnaryOp::Sin, a);
                            let ns = self.neg(s);
                            self.ad_mul(bar, ns)
                        }
                        UnaryOp::Exp => self.ad_mul(bar, i),
                        UnaryOp::Ln => {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            self.div(bar, safe_a)
                        }
                        UnaryOp::Tanh => {
                            let th2 = self.mul(i, i);
                            let sech2 = self.sub(one, th2);
                            self.ad_mul(bar, sech2)
                        }
                    };
                    adj[a] = self.ad_add(adj[a], contrib);
                }
                MathNode::Binary(op, a, b) => match op {
                    BinaryOp::Add => {
                        adj[a] = self.ad_add(adj[a], bar);
                        adj[b] = self.ad_add(adj[b], bar);
                    }
                    BinaryOp::Sub => {
                        adj[a] = self.ad_add(adj[a], bar);
                        let nbar = self.neg(bar);
                        adj[b] = self.ad_add(adj[b], nbar);
                    }
                    BinaryOp::Mul => {
                        let ca = self.ad_mul(bar, b);
                        let cb = self.ad_mul(bar, a);
                        adj[a] = self.ad_add(adj[a], ca);
                        adj[b] = self.ad_add(adj[b], cb);
                    }
                    BinaryOp::Div => {
                        let ca = self.div(bar, b);
                        let bar_a = self.ad_mul(bar, a);
                        let b2 = self.mul(b, b);
                        let frac = self.div(bar_a, b2);
                        let cb = self.neg(frac);
                        adj[a] = self.ad_add(adj[a], ca);
                        adj[b] = self.ad_add(adj[b], cb);
                    }
                    BinaryOp::Min => {
                        let diff_ab = self.sub(a, b);
                        let ca = self.select_neg(diff_ab, bar, zero);
                        let cb = self.select_neg(diff_ab, zero, bar);
                        adj[a] = self.ad_add(adj[a], ca);
                        adj[b] = self.ad_add(adj[b], cb);
                    }
                    BinaryOp::Max => {
                        let diff_ba = self.sub(b, a);
                        let ca = self.select_neg(diff_ba, bar, zero);
                        let cb = self.select_neg(diff_ba, zero, bar);
                        adj[a] = self.ad_add(adj[a], ca);
                        adj[b] = self.ad_add(adj[b], cb);
                    }
                    BinaryOp::Pow => {
                        if let MathNode::Const(c) = self.node(b) {
                            let exp_val = c.val();
                            if exp_val != 0.0 {
                                let c_node = self.num(exp_val);
                                let c_minus_1 = self.num(exp_val - 1.0);
                                let p = if exp_val == 2.0 {
                                    a
                                } else if exp_val == 1.0 {
                                    one
                                } else {
                                    self.binary(BinaryOp::Pow, a, c_minus_1)
                                };
                                let cp = self.ad_mul(c_node, p);
                                let ca = self.ad_mul(bar, cp);
                                adj[a] = self.ad_add(adj[a], ca);
                            }
                        } else {
                            let eps = self.num(1e-18);
                            let safe_a = self.binary(BinaryOp::Max, a, eps);
                            let bar_pow = self.ad_mul(bar, i);
                            let num_a = self.ad_mul(bar_pow, b);
                            let ca = self.div(num_a, safe_a);
                            let lna = self.unary(UnaryOp::Ln, safe_a);
                            let cb = self.ad_mul(bar_pow, lna);
                            adj[a] = self.ad_add(adj[a], ca);
                            adj[b] = self.ad_add(adj[b], cb);
                        }
                    }
                },
                MathNode::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    let c_neg = self.select_neg(cond, bar, zero);
                    let c_nonneg = self.select_neg(cond, zero, bar);
                    adj[if_neg] = self.ad_add(adj[if_neg], c_neg);
                    adj[if_nonneg] = self.ad_add(adj[if_nonneg], c_nonneg);
                }
            }
        }

        [VarId::X, VarId::Y, VarId::Z].map(|v| {
            let vid = self.var(v);
            if vid <= root { adj[vid] } else { zero }
        })
    }
}
