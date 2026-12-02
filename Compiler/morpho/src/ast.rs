use std::collections::HashMap;
use std::fmt;

/// Canonical IEEE-754 wrapper normalizing `-0.0` to `+0.0` and all NaNs to a single bit pattern
/// so mathematical constants implement total `Eq`, `Hash`, and `Ord` cleanly inside hashcons tables.
#[derive(Clone, Copy, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub struct Bits64(pub u64);

impl Bits64 {
    #[inline]
    pub fn from_f64(v: f64) -> Self {
        if v == 0.0 {
            Self(0.0_f64.to_bits())
        } else if v.is_nan() {
            Self(f64::NAN.to_bits())
        } else {
            Self(v.to_bits())
        }
    }

    #[inline]
    pub fn val(self) -> f64 {
        f64::from_bits(self.0)
    }
}

impl fmt::Debug for Bits64 {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.val())
    }
}

/// Spatial and temporal domain variables of a 3D+time scalar field `f(x, y, z, t)`.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
#[repr(u8)]
pub enum VarId {
    X = 0,
    Y = 1,
    Z = 2,
    T = 3,
}

impl VarId {
    pub const ALL: [VarId; 4] = [VarId::X, VarId::Y, VarId::Z, VarId::T];

    pub fn from_name(name: &str) -> Option<Self> {
        match name {
            "x" => Some(Self::X),
            "y" => Some(Self::Y),
            "z" => Some(Self::Z),
            "t" => Some(Self::T),
            _ => None,
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::X => "x",
            Self::Y => "y",
            Self::Z => "z",
            Self::T => "t",
        }
    }

    #[inline]
    pub fn index(self) -> usize {
        self as usize
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum UnaryOp {
    Neg,
    Abs,
    Sqrt,
    Sin,
    Cos,
    Exp,
    Ln,
    Tanh,
}

impl UnaryOp {
    pub fn name(self) -> &'static str {
        match self {
            Self::Neg => "-",
            Self::Abs => "abs",
            Self::Sqrt => "sqrt",
            Self::Sin => "sin",
            Self::Cos => "cos",
            Self::Exp => "exp",
            Self::Ln => "ln",
            Self::Tanh => "tanh",
        }
    }

    #[inline]
    pub fn eval(self, a: f64) -> f64 {
        match self {
            Self::Neg => -a,
            Self::Abs => a.abs(),
            Self::Sqrt => a.max(0.0).sqrt(),
            Self::Sin => a.sin(),
            Self::Cos => a.cos(),
            Self::Exp => a.exp(),
            Self::Ln => a.max(1e-18).ln(),
            Self::Tanh => a.tanh(),
        }
    }

    pub fn cost(self) -> u32 {
        match self {
            Self::Neg | Self::Abs => 1,
            Self::Sqrt => 6,
            Self::Sin | Self::Cos | Self::Exp | Self::Ln | Self::Tanh => 18,
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum BinaryOp {
    Add,
    Sub,
    Mul,
    Div,
    Min,
    Max,
    Pow,
}

impl BinaryOp {
    pub fn is_commutative(self) -> bool {
        matches!(self, Self::Add | Self::Mul | Self::Min | Self::Max)
    }

    #[inline]
    pub fn eval(self, a: f64, b: f64) -> f64 {
        match self {
            Self::Add => a + b,
            Self::Sub => a - b,
            Self::Mul => a * b,
            Self::Div => a / b,
            Self::Min => a.min(b),
            Self::Max => a.max(b),
            Self::Pow => a.powf(b),
        }
    }

    pub fn cost(self) -> u32 {
        match self {
            Self::Add | Self::Sub | Self::Min | Self::Max => 1,
            Self::Mul => 2,
            Self::Div => 6,
            Self::Pow => 22,
        }
    }
}

pub type NodeId = usize;

/// Hash-consed DAG node representing pure differentiable field expressions.
#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum MathNode {
    Const(Bits64),
    Var(VarId),
    Unary(UnaryOp, NodeId),
    Binary(BinaryOp, NodeId, NodeId),
    /// Branchless conditional select: `if cond < 0.0 { if_neg } else { if_nonneg }`.
    SelectNeg {
        cond: NodeId,
        if_neg: NodeId,
        if_nonneg: NodeId,
    },
}

/// Deduplicated arena DAG (`ExprPool`) for O(1) subexpression sharing.
/// Children are always allocated prior to parents (`child_id < parent_id`),
/// guaranteeing that `0..nodes.len()` is a valid topological ordering.
#[derive(Clone, Debug, Default)]
pub struct ExprPool {
    nodes: Vec<MathNode>,
    memo: HashMap<MathNode, NodeId>,
}

impl ExprPool {
    pub fn new() -> Self {
        Self::default()
    }

    #[inline]
    pub fn len(&self) -> usize {
        self.nodes.len()
    }

    #[inline]
    pub fn is_empty(&self) -> bool {
        self.nodes.is_empty()
    }

    #[inline]
    pub fn node(&self, id: NodeId) -> MathNode {
        self.nodes[id]
    }

    pub fn nodes(&self) -> &[MathNode] {
        &self.nodes
    }

    pub fn intern(&mut self, node: MathNode) -> NodeId {
        if let Some(&id) = self.memo.get(&node) {
            return id;
        }
        let id = self.nodes.len();
        self.nodes.push(node);
        self.memo.insert(node, id);
        id
    }

    #[inline]
    pub fn num(&mut self, v: f64) -> NodeId {
        self.intern(MathNode::Const(Bits64::from_f64(v)))
    }

    #[inline]
    pub fn zero(&mut self) -> NodeId {
        self.num(0.0)
    }

    #[inline]
    pub fn one(&mut self) -> NodeId {
        self.num(1.0)
    }

    #[inline]
    pub fn var(&mut self, v: VarId) -> NodeId {
        self.intern(MathNode::Var(v))
    }

    #[inline]
    pub fn unary(&mut self, op: UnaryOp, a: NodeId) -> NodeId {
        self.intern(MathNode::Unary(op, a))
    }

    #[inline]
    pub fn binary(&mut self, op: BinaryOp, a: NodeId, b: NodeId) -> NodeId {
        self.intern(MathNode::Binary(op, a, b))
    }

    #[inline]
    pub fn select_neg(&mut self, cond: NodeId, if_neg: NodeId, if_nonneg: NodeId) -> NodeId {
        if if_neg == if_nonneg {
            return if_neg;
        }
        self.intern(MathNode::SelectNeg {
            cond,
            if_neg,
            if_nonneg,
        })
    }

    pub fn add(&mut self, a: NodeId, b: NodeId) -> NodeId {
        self.binary(BinaryOp::Add, a, b)
    }

    pub fn sub(&mut self, a: NodeId, b: NodeId) -> NodeId {
        self.binary(BinaryOp::Sub, a, b)
    }

    pub fn mul(&mut self, a: NodeId, b: NodeId) -> NodeId {
        self.binary(BinaryOp::Mul, a, b)
    }

    pub fn div(&mut self, a: NodeId, b: NodeId) -> NodeId {
        self.binary(BinaryOp::Div, a, b)
    }

    pub fn neg(&mut self, a: NodeId) -> NodeId {
        self.unary(UnaryOp::Neg, a)
    }

    /// Reference DAG evaluator (ground-truth mathematical semantics).
    pub fn eval(&self, roots: &[NodeId], vars: [f64; 4]) -> Vec<f64> {
        let mut vals = vec![0.0_f64; self.nodes.len()];
        for (i, &node) in self.nodes.iter().enumerate() {
            vals[i] = match node {
                MathNode::Const(c) => c.val(),
                MathNode::Var(v) => vars[v.index()],
                MathNode::Unary(op, a) => op.eval(vals[a]),
                MathNode::Binary(op, a, b) => op.eval(vals[a], vals[b]),
                MathNode::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    if vals[cond] < 0.0 {
                        vals[if_neg]
                    } else {
                        vals[if_nonneg]
                    }
                }
            };
        }
        roots.iter().map(|&r| vals[r]).collect()
    }

    /// Computes reachable DAG node count and weighted operation cost for a multi-root set.
    pub fn reachable_metrics(&self, roots: &[NodeId]) -> (usize, u32) {
        let mut vis = vec![false; self.nodes.len()];
        let mut stack = roots.to_vec();
        while let Some(id) = stack.pop() {
            if vis[id] {
                continue;
            }
            vis[id] = true;
            match self.nodes[id] {
                MathNode::Const(_) | MathNode::Var(_) => {}
                MathNode::Unary(_, a) => stack.push(a),
                MathNode::Binary(_, a, b) => {
                    stack.push(a);
                    stack.push(b);
                }
                MathNode::SelectNeg {
                    cond,
                    if_neg,
                    if_nonneg,
                } => {
                    stack.push(cond);
                    stack.push(if_neg);
                    stack.push(if_nonneg);
                }
            }
        }
        let mut count = 0usize;
        let mut cost = 0u32;
        for (i, &seen) in vis.iter().enumerate() {
            if seen {
                count += 1;
                cost += match self.nodes[i] {
                    MathNode::Const(_) | MathNode::Var(_) => 0,
                    MathNode::Unary(op, _) => op.cost(),
                    MathNode::Binary(op, _, _) => op.cost(),
                    MathNode::SelectNeg { .. } => 2,
                };
            }
        }
        (count, cost)
    }

    /// Pretty-prints an expression from the DAG (introducing compact inline parentheses by precedence).
    pub fn pretty(&self, root: NodeId) -> String {
        // Bound depth/size so deeply shared fractals stay readable in UI inspectors.
        self.pretty_bounded(root, 0, 0)
    }

    fn pretty_bounded(&self, id: NodeId, parent_prec: u8, depth: usize) -> String {
        if depth > 18 {
            return format!("v{id}");
        }
        match self.nodes[id] {
            MathNode::Const(c) => {
                let v = c.val();
                if (v - v.round()).abs() < 1e-12 && v.abs() < 1e9 {
                    if v < 0.0 && parent_prec > 0 {
                        format!("({v:.0})")
                    } else {
                        format!("{v:.0}")
                    }
                } else {
                    let s = format!("{v:.4}");
                    let trimmed = s.trim_end_matches('0').trim_end_matches('.');
                    if v < 0.0 && parent_prec > 0 {
                        format!("({trimmed})")
                    } else {
                        trimmed.to_string()
                    }
                }
            }
            MathNode::Var(v) => v.name().to_string(),
            MathNode::Unary(UnaryOp::Neg, a) => {
                let inner = self.pretty_bounded(a, 4, depth + 1);
                let s = format!("-{inner}");
                if parent_prec > 4 {
                    format!("({s})")
                } else {
                    s
                }
            }
            MathNode::Unary(op, a) => {
                format!("{}({})", op.name(), self.pretty_bounded(a, 0, depth + 1))
            }
            MathNode::Binary(op, a, b) => match op {
                BinaryOp::Min => format!(
                    "min({}, {})",
                    self.pretty_bounded(a, 0, depth + 1),
                    self.pretty_bounded(b, 0, depth + 1)
                ),
                BinaryOp::Max => format!(
                    "max({}, {})",
                    self.pretty_bounded(a, 0, depth + 1),
                    self.pretty_bounded(b, 0, depth + 1)
                ),
                BinaryOp::Pow => {
                    let lhs = self.pretty_bounded(a, 5, depth + 1);
                    let rhs = self.pretty_bounded(b, 5, depth + 1);
                    let s = format!("{lhs}^{rhs}");
                    if parent_prec > 5 { format!("({s})") } else { s }
                }
                BinaryOp::Add => {
                    let s = format!(
                        "{} + {}",
                        self.pretty_bounded(a, 1, depth + 1),
                        self.pretty_bounded(b, 1, depth + 1)
                    );
                    if parent_prec > 1 { format!("({s})") } else { s }
                }
                BinaryOp::Sub => {
                    let s = format!(
                        "{} - {}",
                        self.pretty_bounded(a, 1, depth + 1),
                        self.pretty_bounded(b, 2, depth + 1)
                    );
                    if parent_prec > 1 { format!("({s})") } else { s }
                }
                BinaryOp::Mul => {
                    if a == b {
                        let base = self.pretty_bounded(a, 5, depth + 1);
                        let s = format!("{base}^2");
                        return if parent_prec > 5 { format!("({s})") } else { s };
                    }
                    let s = format!(
                        "{} * {}",
                        self.pretty_bounded(a, 2, depth + 1),
                        self.pretty_bounded(b, 2, depth + 1)
                    );
                    if parent_prec > 2 { format!("({s})") } else { s }
                }
                BinaryOp::Div => {
                    let s = format!(
                        "{} / {}",
                        self.pretty_bounded(a, 2, depth + 1),
                        self.pretty_bounded(b, 3, depth + 1)
                    );
                    if parent_prec > 2 { format!("({s})") } else { s }
                }
            },
            MathNode::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => format!(
                "select({} < 0, {}, {})",
                self.pretty_bounded(cond, 0, depth + 1),
                self.pretty_bounded(if_neg, 0, depth + 1),
                self.pretty_bounded(if_nonneg, 0, depth + 1)
            ),
        }
    }
}
