use std::collections::{BTreeMap, BTreeSet, HashMap};

use crate::ast::{BinaryOp, Bits64, ExprPool, MathNode, NodeId, UnaryOp, VarId};

pub type EClassId = u32;

#[derive(Clone, Debug, Default)]
struct UnionFind {
    parents: Vec<EClassId>,
}

impl UnionFind {
    fn make_set(&mut self) -> EClassId {
        let id = self.parents.len() as EClassId;
        self.parents.push(id);
        id
    }

    #[inline]
    fn find(&self, mut id: EClassId) -> EClassId {
        while self.parents[id as usize] != id {
            id = self.parents[id as usize];
        }
        id
    }

    #[inline]
    fn find_mut(&mut self, mut id: EClassId) -> EClassId {
        let mut root = id;
        while self.parents[root as usize] != root {
            root = self.parents[root as usize];
        }
        while self.parents[id as usize] != root {
            let next = self.parents[id as usize];
            self.parents[id as usize] = root;
            id = next;
        }
        root
    }

    fn union(&mut self, a: EClassId, b: EClassId) -> (EClassId, Option<EClassId>) {
        let ra = self.find_mut(a);
        let rb = self.find_mut(b);
        if ra == rb {
            (ra, None)
        } else {
            let (keep, merged) = if ra < rb { (ra, rb) } else { (rb, ra) };
            self.parents[merged as usize] = keep;
            (keep, Some(merged))
        }
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq, PartialOrd, Ord, Hash)]
pub enum ENode {
    Const(Bits64),
    Var(VarId),
    Unary(UnaryOp, EClassId),
    Binary(BinaryOp, EClassId, EClassId),
    SelectNeg(EClassId, EClassId, EClassId),
}

impl ENode {
    fn canonicalize(self, uf: &UnionFind) -> Self {
        match self {
            Self::Const(_) | Self::Var(_) => self,
            Self::Unary(op, a) => Self::Unary(op, uf.find(a)),
            Self::Binary(op, a, b) => Self::Binary(op, uf.find(a), uf.find(b)),
            Self::SelectNeg(c, u, v) => Self::SelectNeg(uf.find(c), uf.find(u), uf.find(v)),
        }
    }

    fn op_cost(self) -> u64 {
        match self {
            Self::Const(_) | Self::Var(_) => 1,
            Self::Unary(op, _) => op.cost() as u64,
            Self::Binary(op, _, _) => op.cost() as u64,
            Self::SelectNeg(_, _, _) => 2,
        }
    }
}

#[derive(Clone, Debug, Default)]
struct EClassData {
    nodes: BTreeSet<ENode>,
    constant: Option<Bits64>,
}

#[derive(Clone, Copy, Debug, Default)]
pub struct SaturationStats {
    pub eclasses: usize,
    pub enodes: usize,
    pub iterations: usize,
}

/// Equality Saturation E-Graph with built-in Constant-Propagation E-Class Analysis.
pub struct EGraph {
    uf: UnionFind,
    classes: BTreeMap<EClassId, EClassData>,
    hashcons: BTreeMap<ENode, EClassId>,
    pending: Vec<(EClassId, EClassId)>,
    dirty: bool,
}

impl EGraph {
    pub fn new() -> Self {
        Self {
            uf: UnionFind::default(),
            classes: BTreeMap::new(),
            hashcons: BTreeMap::new(),
            pending: Vec::new(),
            dirty: false,
        }
    }

    pub fn num_classes(&self) -> usize {
        self.classes.len()
    }

    pub fn num_enodes(&self) -> usize {
        self.classes.values().map(|c| c.nodes.len()).sum()
    }

    pub fn find(&self, id: EClassId) -> EClassId {
        self.uf.find(id)
    }

    pub fn add(&mut self, raw_node: ENode) -> EClassId {
        let node = raw_node.canonicalize(&self.uf);
        if let Some(&existing) = self.hashcons.get(&node) {
            return self.uf.find_mut(existing);
        }

        let id = self.uf.make_set();
        let mut data = EClassData::default();
        if let ENode::Const(c) = node {
            data.constant = Some(c);
        }
        data.nodes.insert(node);
        self.classes.insert(id, data);
        self.hashcons.insert(node, id);

        self.try_fold_node(id, node);
        self.uf.find_mut(id)
    }

    pub fn union(&mut self, a: EClassId, b: EClassId) -> bool {
        let ra = self.uf.find_mut(a);
        let rb = self.uf.find_mut(b);
        if ra == rb {
            return false;
        }
        self.pending.push((ra, rb));
        self.dirty = true;
        true
    }

    fn const_of(&self, id: EClassId) -> Option<f64> {
        let cid = self.uf.find(id);
        self.classes.get(&cid).and_then(|d| d.constant).map(Bits64::val)
    }

    fn try_fold_node(&mut self, class_id: EClassId, node: ENode) {
        match node {
            ENode::Const(_) | ENode::Var(_) => {}
            ENode::Unary(op, a) => {
                if let Some(va) = self.const_of(a) {
                    let v = op.eval(va);
                    if v.is_finite() {
                        let cid = self.add_const_leaf(v);
                        self.union(class_id, cid);
                    }
                }
            }
            ENode::Binary(op, a, b) => {
                if let (Some(va), Some(vb)) = (self.const_of(a), self.const_of(b)) {
                    if op == BinaryOp::Div && vb == 0.0 {
                        return;
                    }
                    let v = op.eval(va, vb);
                    if v.is_finite() {
                        let cid = self.add_const_leaf(v);
                        self.union(class_id, cid);
                    }
                }
            }
            ENode::SelectNeg(cond, if_neg, if_nonneg) => {
                if if_neg == if_nonneg {
                    self.union(class_id, if_neg);
                } else if let Some(vc) = self.const_of(cond) {
                    let branch = if vc < 0.0 { if_neg } else { if_nonneg };
                    self.union(class_id, branch);
                }
            }
        }
    }

    fn add_const_leaf(&mut self, v: f64) -> EClassId {
        let node = ENode::Const(Bits64::from_f64(v));
        if let Some(&existing) = self.hashcons.get(&node) {
            return self.uf.find_mut(existing);
        }
        let id = self.uf.make_set();
        let mut data = EClassData::default();
        data.constant = Some(Bits64::from_f64(v));
        data.nodes.insert(node);
        self.classes.insert(id, data);
        self.hashcons.insert(node, id);
        id
    }

    /// Restores the congruence invariant and propagates constant-folding e-class analysis to fixpoint.
    pub fn rebuild(&mut self) {
        while !self.pending.is_empty() || self.dirty {
            self.dirty = false;
            while let Some((a, b)) = self.pending.pop() {
                let (keep, maybe_merged) = self.uf.union(a, b);
                if let Some(merged) = maybe_merged
                    && let Some(merged_data) = self.classes.remove(&merged)
                {
                    let keep_data = self.classes.entry(keep).or_default();
                    if keep_data.constant.is_none() {
                        keep_data.constant = merged_data.constant;
                    }
                    keep_data.nodes.extend(merged_data.nodes);
                }
            }

            // Canonicalize all hashcons & e-class node sets, discovering upward congruences.
            let mut new_hashcons: BTreeMap<ENode, EClassId> = BTreeMap::new();
            let class_ids: Vec<EClassId> = self.classes.keys().copied().collect();
            let mut fold_jobs: Vec<(EClassId, ENode)> = Vec::new();

            for cid in class_ids {
                let canon_cid = self.uf.find_mut(cid);
                let Some(mut data) = self.classes.remove(&cid) else {
                    continue;
                };
                let mut canon_nodes = BTreeSet::new();
                for n in data.nodes {
                    let cn = n.canonicalize(&self.uf);
                    if let ENode::Const(c) = cn
                        && data.constant.is_none()
                    {
                        data.constant = Some(c);
                    }
                    if let Some(&other_cid) = new_hashcons.get(&cn) {
                        if other_cid != canon_cid {
                            self.pending.push((other_cid, canon_cid));
                        }
                    } else {
                        new_hashcons.insert(cn, canon_cid);
                    }
                    fold_jobs.push((canon_cid, cn));
                    canon_nodes.insert(cn);
                }
                data.nodes = canon_nodes;
                let entry = self.classes.entry(canon_cid).or_default();
                if entry.constant.is_none() {
                    entry.constant = data.constant;
                }
                entry.nodes.extend(data.nodes);
            }

            self.hashcons = new_hashcons;

            for (cid, cn) in fold_jobs {
                self.try_fold_node(cid, cn);
            }
        }
    }

    /// Inserts all nodes reachable from `roots` in `pool` into the E-Graph.
    pub fn import_dag(&mut self, pool: &ExprPool, roots: &[NodeId]) -> Vec<EClassId> {
        let mut map: HashMap<NodeId, EClassId> = HashMap::new();
        roots
            .iter()
            .map(|&r| self.import_rec(pool, r, &mut map))
            .collect()
    }

    fn import_rec(
        &mut self,
        pool: &ExprPool,
        id: NodeId,
        map: &mut HashMap<NodeId, EClassId>,
    ) -> EClassId {
        if let Some(&ec) = map.get(&id) {
            return ec;
        }
        let enode = match pool.node(id) {
            MathNode::Const(c) => ENode::Const(c),
            MathNode::Var(v) => ENode::Var(v),
            MathNode::Unary(op, a) => {
                let ea = self.import_rec(pool, a, map);
                ENode::Unary(op, ea)
            }
            MathNode::Binary(op, a, b) => {
                let ea = self.import_rec(pool, a, map);
                let eb = self.import_rec(pool, b, map);
                ENode::Binary(op, ea, eb)
            }
            MathNode::SelectNeg {
                cond,
                if_neg,
                if_nonneg,
            } => {
                let ec = self.import_rec(pool, cond, map);
                let eu = self.import_rec(pool, if_neg, map);
                let ev = self.import_rec(pool, if_nonneg, map);
                ENode::SelectNeg(ec, eu, ev)
            }
        };
        let ec = self.add(enode);
        map.insert(id, ec);
        ec
    }

    /// Runs Equality Saturation with `rules` up to `max_iters` and `max_enodes`.
    pub fn saturate(
        &mut self,
        rules: &[RewriteRule],
        max_iters: usize,
        max_enodes: usize,
    ) -> SaturationStats {
        self.rebuild();
        let mut iters = 0usize;

        for _ in 0..max_iters {
            if self.num_enodes() >= max_enodes {
                break;
            }
            let classes_before = self.num_classes();
            let nodes_before = self.num_enodes();

            // Gather all matches across current snapshot before mutating the e-graph (standard `egg` phase separation).
            let mut matches: Vec<(usize, EClassId, Subst)> = Vec::new();
            let class_ids: Vec<EClassId> = self.classes.keys().copied().collect();
            for (r_idx, rule) in rules.iter().enumerate() {
                for &cid in &class_ids {
                    let mut substs = Vec::new();
                    self.ematch(&rule.lhs, cid, Subst::default(), &mut substs);
                    for s in substs {
                        matches.push((r_idx, cid, s));
                    }
                }
            }

            if matches.is_empty() {
                break;
            }

            let mut changed = false;
            for (r_idx, cid, subst) in matches {
                if self.num_enodes() >= max_enodes + 512 {
                    break;
                }
                let rhs_id = self.instantiate(&rules[r_idx].rhs, &subst);
                if self.union(cid, rhs_id) {
                    changed = true;
                }
            }

            self.rebuild();
            iters += 1;

            if !changed
                && self.num_classes() == classes_before
                && self.num_enodes() == nodes_before
            {
                break;
            }
        }

        SaturationStats {
            eclasses: self.num_classes(),
            enodes: self.num_enodes(),
            iterations: iters,
        }
    }

    fn ematch(&self, pat: &Pat, cid: EClassId, subst: Subst, out: &mut Vec<Subst>) {
        if out.len() >= 24 {
            return;
        }
        let cid = self.uf.find(cid);
        match pat {
            Pat::PVar(idx) => {
                let mut next = subst;
                if let Some(prev) = next.get(*idx) {
                    if self.uf.find(prev) == cid {
                        out.push(next);
                    }
                } else {
                    next.set(*idx, cid);
                    out.push(next);
                }
            }
            Pat::Const(target_c) => {
                if let Some(d) = self.classes.get(&cid)
                    && d.constant == Some(*target_c)
                {
                    out.push(subst);
                }
            }
            Pat::Unary(op, pa) => {
                let Some(d) = self.classes.get(&cid) else {
                    return;
                };
                for &node in &d.nodes {
                    if let ENode::Unary(nop, ca) = node
                        && nop == *op
                    {
                        self.ematch(pa, ca, subst, out);
                    }
                }
            }
            Pat::Binary(op, pa, pb) => {
                let Some(d) = self.classes.get(&cid) else {
                    return;
                };
                for &node in &d.nodes {
                    if let ENode::Binary(nop, ca, cb) = node
                        && nop == *op
                    {
                        let mut left_matches = Vec::new();
                        self.ematch(pa, ca, subst, &mut left_matches);
                        for s1 in left_matches {
                            self.ematch(pb, cb, s1, out);
                        }
                    }
                }
            }
            Pat::SelectNeg(pc, pu, pv) => {
                let Some(d) = self.classes.get(&cid) else {
                    return;
                };
                for &node in &d.nodes {
                    if let ENode::SelectNeg(cc, cu, cv) = node {
                        let mut m1 = Vec::new();
                        self.ematch(pc, cc, subst, &mut m1);
                        for s1 in m1 {
                            let mut m2 = Vec::new();
                            self.ematch(pu, cu, s1, &mut m2);
                            for s2 in m2 {
                                self.ematch(pv, cv, s2, out);
                            }
                        }
                    }
                }
            }
        }
    }

    fn instantiate(&mut self, pat: &Pat, subst: &Subst) -> EClassId {
        match pat {
            Pat::PVar(idx) => subst.get(*idx).expect("unbound pattern variable in RHS"),
            Pat::Const(c) => self.add(ENode::Const(*c)),
            Pat::Unary(op, a) => {
                let ea = self.instantiate(a, subst);
                self.add(ENode::Unary(*op, ea))
            }
            Pat::Binary(op, a, b) => {
                let ea = self.instantiate(a, subst);
                let eb = self.instantiate(b, subst);
                self.add(ENode::Binary(*op, ea, eb))
            }
            Pat::SelectNeg(c, u, v) => {
                let ec = self.instantiate(c, subst);
                let eu = self.instantiate(u, subst);
                let ev = self.instantiate(v, subst);
                self.add(ENode::SelectNeg(ec, eu, ev))
            }
        }
    }

    /// Bellman-Ford optimal multi-root DAG extraction into a fresh `ExprPool`.
    pub fn extract_dag(&self, roots: &[EClassId]) -> (ExprPool, Vec<NodeId>) {
        let mut best: BTreeMap<EClassId, (u64, ENode)> = BTreeMap::new();

        // Fixed-point relaxation across canonical e-classes.
        // Because every ENode has strictly positive `op_cost >= 1`, optimal choices are guaranteed acyclic!
        loop {
            let mut updated = false;
            for (&cid, data) in &self.classes {
                for &node in &data.nodes {
                    let child_cost: Option<u64> = match node {
                        ENode::Const(_) | ENode::Var(_) => Some(0),
                        ENode::Unary(_, a) => best.get(&self.uf.find(a)).map(|x| x.0),
                        ENode::Binary(_, a, b) => {
                            let ca = best.get(&self.uf.find(a)).map(|x| x.0);
                            let cb = best.get(&self.uf.find(b)).map(|x| x.0);
                            ca.zip(cb).map(|(x, y)| x.saturating_add(y))
                        }
                        ENode::SelectNeg(c, u, v) => {
                            let cc = best.get(&self.uf.find(c)).map(|x| x.0);
                            let cu = best.get(&self.uf.find(u)).map(|x| x.0);
                            let cv = best.get(&self.uf.find(v)).map(|x| x.0);
                            cc.zip(cu)
                                .zip(cv)
                                .map(|((x, y), z)| x.saturating_add(y).saturating_add(z))
                        }
                    };
                    if let Some(cc) = child_cost {
                        let total = node.op_cost().saturating_add(cc);
                        let replace = match best.get(&cid) {
                            None => true,
                            Some((cur_cost, _)) => total < *cur_cost,
                        };
                        if replace {
                            best.insert(cid, (total, node));
                            updated = true;
                        }
                    }
                }
            }
            if !updated {
                break;
            }
        }

        let mut out_pool = ExprPool::new();
        let mut memo: HashMap<EClassId, NodeId> = HashMap::new();
        let out_roots = roots
            .iter()
            .map(|&r| self.build_extracted(self.uf.find(r), &best, &mut out_pool, &mut memo))
            .collect();
        (out_pool, out_roots)
    }

    fn build_extracted(
        &self,
        cid: EClassId,
        best: &BTreeMap<EClassId, (u64, ENode)>,
        out: &mut ExprPool,
        memo: &mut HashMap<EClassId, NodeId>,
    ) -> NodeId {
        let cid = self.uf.find(cid);
        if let Some(&nid) = memo.get(&cid) {
            return nid;
        }
        let node = best[&cid].1;
        let nid = match node {
            ENode::Const(c) => out.intern(MathNode::Const(c)),
            ENode::Var(v) => out.intern(MathNode::Var(v)),
            ENode::Unary(op, a) => {
                let na = self.build_extracted(a, best, out, memo);
                out.intern(MathNode::Unary(op, na))
            }
            ENode::Binary(op, a, b) => {
                let na = self.build_extracted(a, best, out, memo);
                let nb = self.build_extracted(b, best, out, memo);
                out.intern(MathNode::Binary(op, na, nb))
            }
            ENode::SelectNeg(c, u, v) => {
                let nc = self.build_extracted(c, best, out, memo);
                let nu = self.build_extracted(u, best, out, memo);
                let nv = self.build_extracted(v, best, out, memo);
                out.select_neg(nc, nu, nv)
            }
        };
        memo.insert(cid, nid);
        nid
    }
}

/// Compact inline substitution map for up to 4 pattern variables (`?a = 0`, `?b = 1`, `?c = 2`, `?d = 3`).
#[derive(Clone, Copy, Debug, Default)]
struct Subst {
    slots: [Option<EClassId>; 4],
}

impl Subst {
    #[inline]
    fn get(&self, idx: u8) -> Option<EClassId> {
        self.slots[idx as usize]
    }

    #[inline]
    fn set(&mut self, idx: u8, val: EClassId) {
        self.slots[idx as usize] = Some(val);
    }
}

#[derive(Clone, Debug)]
pub enum Pat {
    PVar(u8),
    Const(Bits64),
    Unary(UnaryOp, Box<Pat>),
    Binary(BinaryOp, Box<Pat>, Box<Pat>),
    SelectNeg(Box<Pat>, Box<Pat>, Box<Pat>),
}

#[derive(Clone, Debug)]
pub struct RewriteRule {
    pub name: &'static str,
    pub lhs: Pat,
    pub rhs: Pat,
}

fn pv(i: u8) -> Pat {
    Pat::PVar(i)
}
fn pc(v: f64) -> Pat {
    Pat::Const(Bits64::from_f64(v))
}
fn pun(op: UnaryOp, a: Pat) -> Pat {
    Pat::Unary(op, Box::new(a))
}
fn pbin(op: BinaryOp, a: Pat, b: Pat) -> Pat {
    Pat::Binary(op, Box::new(a), Box::new(b))
}
fn padd(a: Pat, b: Pat) -> Pat {
    pbin(BinaryOp::Add, a, b)
}
fn psub(a: Pat, b: Pat) -> Pat {
    pbin(BinaryOp::Sub, a, b)
}
fn pmul(a: Pat, b: Pat) -> Pat {
    pbin(BinaryOp::Mul, a, b)
}
fn pdiv(a: Pat, b: Pat) -> Pat {
    pbin(BinaryOp::Div, a, b)
}
fn pneg(a: Pat) -> Pat {
    pun(UnaryOp::Neg, a)
}
fn rule(name: &'static str, lhs: Pat, rhs: Pat) -> RewriteRule {
    RewriteRule { name, lhs, rhs }
}

/// Returns Morpho's formally verified algebraic, trigonometric, exponential, and lattice rewrite bank.
pub fn standard_rules() -> Vec<RewriteRule> {
    let (a, b, c) = (0u8, 1u8, 2u8);
    vec![
        // Commutativity & Associativity
        rule("add-comm", padd(pv(a), pv(b)), padd(pv(b), pv(a))),
        rule("mul-comm", pmul(pv(a), pv(b)), pmul(pv(b), pv(a))),
        rule(
            "add-assoc-r",
            padd(padd(pv(a), pv(b)), pv(c)),
            padd(pv(a), padd(pv(b), pv(c))),
        ),
        rule(
            "add-assoc-l",
            padd(pv(a), padd(pv(b), pv(c))),
            padd(padd(pv(a), pv(b)), pv(c)),
        ),
        rule(
            "mul-assoc-r",
            pmul(pmul(pv(a), pv(b)), pv(c)),
            pmul(pv(a), pmul(pv(b), pv(c))),
        ),
        rule(
            "mul-assoc-l",
            pmul(pv(a), pmul(pv(b), pv(c))),
            pmul(pmul(pv(a), pv(b)), pv(c)),
        ),
        // Additive & Subtractive Ring Identities
        rule("add-zero", padd(pv(a), pc(0.0)), pv(a)),
        rule("sub-zero", psub(pv(a), pc(0.0)), pv(a)),
        rule("zero-sub", psub(pc(0.0), pv(a)), pneg(pv(a))),
        rule("sub-self", psub(pv(a), pv(a)), pc(0.0)),
        rule("add-neg-self", padd(pv(a), pneg(pv(a))), pc(0.0)),
        rule("neg-add-self", padd(pneg(pv(a)), pv(a)), pc(0.0)),
        rule("sub-to-add-neg", psub(pv(a), pv(b)), padd(pv(a), pneg(pv(b)))),
        rule("add-neg-to-sub", padd(pv(a), pneg(pv(b))), psub(pv(a), pv(b))),
        rule("neg-neg", pneg(pneg(pv(a))), pv(a)),
        rule("sub-neg", psub(pv(a), pneg(pv(b))), padd(pv(a), pv(b))),
        rule("add-sub-cancel", psub(padd(pv(a), pv(b)), pv(b)), pv(a)),
        rule("sub-add-cancel", padd(psub(pv(a), pv(b)), pv(b)), pv(a)),
        // Multiplicative & Factoring Ring Identities
        rule("mul-one", pmul(pv(a), pc(1.0)), pv(a)),
        rule("mul-zero", pmul(pv(a), pc(0.0)), pc(0.0)),
        rule("mul-neg-one", pmul(pv(a), pc(-1.0)), pneg(pv(a))),
        rule("neg-mul-neg", pmul(pneg(pv(a)), pneg(pv(b))), pmul(pv(a), pv(b))),
        rule("neg-mul", pmul(pneg(pv(a)), pv(b)), pneg(pmul(pv(a), pv(b)))),
        rule("add-self", padd(pv(a), pv(a)), pmul(pc(2.0), pv(a))),
        rule(
            "factor-add",
            padd(pmul(pv(a), pv(b)), pmul(pv(a), pv(c))),
            pmul(pv(a), padd(pv(b), pv(c))),
        ),
        rule(
            "factor-sub",
            psub(pmul(pv(a), pv(b)), pmul(pv(a), pv(c))),
            pmul(pv(a), psub(pv(b), pv(c))),
        ),
        rule(
            "diff-of-squares-expand",
            pmul(psub(pv(a), pv(b)), padd(pv(a), pv(b))),
            psub(pmul(pv(a), pv(a)), pmul(pv(b), pv(b))),
        ),
        // Division Identities (strictly avoiding 0/0)
        rule("div-one", pdiv(pv(a), pc(1.0)), pv(a)),
        rule("div-neg-one", pdiv(pv(a), pc(-1.0)), pneg(pv(a))),
        rule("neg-div-neg", pdiv(pneg(pv(a)), pneg(pv(b))), pdiv(pv(a), pv(b))),
        // Trigonometric, Hyperbolic & Exponential Identities
        rule(
            "pythagorean-sin-cos",
            padd(
                pmul(pun(UnaryOp::Sin, pv(a)), pun(UnaryOp::Sin, pv(a))),
                pmul(pun(UnaryOp::Cos, pv(a)), pun(UnaryOp::Cos, pv(a))),
            ),
            pc(1.0),
        ),
        rule("sin-neg", pun(UnaryOp::Sin, pneg(pv(a))), pneg(pun(UnaryOp::Sin, pv(a)))),
        rule("cos-neg", pun(UnaryOp::Cos, pneg(pv(a))), pun(UnaryOp::Cos, pv(a))),
        rule("tanh-neg", pun(UnaryOp::Tanh, pneg(pv(a))), pneg(pun(UnaryOp::Tanh, pv(a)))),
        rule(
            "exp-mul",
            pmul(pun(UnaryOp::Exp, pv(a)), pun(UnaryOp::Exp, pv(b))),
            pun(UnaryOp::Exp, padd(pv(a), pv(b))),
        ),
        rule("ln-exp", pun(UnaryOp::Ln, pun(UnaryOp::Exp, pv(a))), pv(a)),
        // Lattice, Abs & Select Identities
        rule("abs-neg", pun(UnaryOp::Abs, pneg(pv(a))), pun(UnaryOp::Abs, pv(a))),
        rule("abs-abs", pun(UnaryOp::Abs, pun(UnaryOp::Abs, pv(a))), pun(UnaryOp::Abs, pv(a))),
        rule(
            "abs-sq",
            pmul(pun(UnaryOp::Abs, pv(a)), pun(UnaryOp::Abs, pv(a))),
            pmul(pv(a), pv(a)),
        ),
        rule("min-idem", pbin(BinaryOp::Min, pv(a), pv(a)), pv(a)),
        rule("max-idem", pbin(BinaryOp::Max, pv(a), pv(a)), pv(a)),
        rule(
            "min-comm",
            pbin(BinaryOp::Min, pv(a), pv(b)),
            pbin(BinaryOp::Min, pv(b), pv(a)),
        ),
        rule(
            "max-comm",
            pbin(BinaryOp::Max, pv(a), pv(b)),
            pbin(BinaryOp::Max, pv(b), pv(a)),
        ),
        rule(
            "select-same",
            Pat::SelectNeg(Box::new(pv(a)), Box::new(pv(b)), Box::new(pv(b))),
            pv(b),
        ),
    ]
}
