/-
  Morpho Soundness & Formal Verification Suite
  ============================================
  Pure, zero-dependency Lean 4 formalization of Morpho's differentiable
  implicit-field compiler and E-Graph equality saturation engine.

  Machine-checked pillars (zero `sorry`, zero unproven axioms):
    1. Self-contained `CommRing α` algebra hierarchy + `Int` and `Dual α` rings.
    2. Morpho Core AST (`Expr α`) with `const`, `var`, `add`, `sub`, `mul`,
       `neg`, `pow`, and lexical `letIn` DAG bindings.
    3. Pillar 1 (`symbolic_diff_sound`, `second_order_diff_sound`,
       `hessian_symmetric`, `higher_order_diff_sound`):
       Exact equivalence between symbolic differentiation (`diff`) and
       forward-mode Dual-number automatic differentiation (`Dual α`,
       `Dual (Dual α)`, and arbitrary k-th order `DualJet α k`).
    4. Pillar 2 (`rewrite_sound`, `rewrite_step_sound`, `saturate_trace_sound`,
       `saturate_diff_sound`, `saturate_hessian_sound`, `constFold_trace`):
       Soundness of 42 E-Graph algebraic rewrite rules, congruence closure,
       constant folding, and preservation of BOTH primal values AND all-order
       derivatives across multi-step equality saturation traces (`RewriteStar`).
-/

/-! ## Section 1: Abstract `CommRing` Typeclass & Derived Ring Theory -/

/-- Self-contained commutative ring with unity. -/
class CommRing (α : Type u) extends Zero α, One α, Add α, Sub α, Mul α, Neg α where
  add_assoc      : ∀ a b c : α, (a + b) + c = a + (b + c)
  add_comm       : ∀ a b : α, a + b = b + a
  zero_add       : ∀ a : α, 0 + a = a
  add_zero       : ∀ a : α, a + 0 = a
  add_left_neg   : ∀ a : α, (-a) + a = 0
  sub_eq_add_neg : ∀ a b : α, a - b = a + (-b)
  mul_assoc      : ∀ a b c : α, (a * b) * c = a * (b * c)
  mul_comm       : ∀ a b : α, a * b = b * a
  one_mul        : ∀ a : α, 1 * a = a
  mul_one        : ∀ a : α, a * 1 = a
  left_distrib   : ∀ a b c : α, a * (b + c) = a * b + a * c
  right_distrib  : ∀ a b c : α, (a + b) * c = a * c + b * c

namespace CommRing

section DerivedLemmas
variable {α : Type u} [CommRing α]

theorem add_right_neg (a : α) : a + (-a) = 0 := by
  rw [add_comm, add_left_neg]

theorem add_left_cancel (a b c : α) (h : a + b = a + c) : b = c := by
  calc b
    _ = 0 + b           := (zero_add b).symm
    _ = ((-a) + a) + b  := by rw [add_left_neg]
    _ = (-a) + (a + b)  := by rw [add_assoc]
    _ = (-a) + (a + c)  := by rw [h]
    _ = ((-a) + a) + c  := by rw [← add_assoc]
    _ = 0 + c           := by rw [add_left_neg]
    _ = c               := zero_add c

theorem add_right_cancel (a b c : α) (h : a + c = b + c) : a = b := by
  apply add_left_cancel c a b
  rw [add_comm c a, add_comm c b]
  exact h

theorem neg_eq_of_add_eq_zero {a b : α} (h : a + b = 0) : -a = b := by
  apply add_left_cancel a (-a) b
  rw [add_right_neg, h]

theorem neg_zero : -(0 : α) = 0 :=
  neg_eq_of_add_eq_zero (add_zero 0)

theorem neg_neg (a : α) : -(-a) = a :=
  neg_eq_of_add_eq_zero (add_left_neg a)

theorem sub_self (a : α) : a - a = 0 := by
  rw [sub_eq_add_neg, add_right_neg]

theorem sub_zero (a : α) : a - 0 = a := by
  rw [sub_eq_add_neg, neg_zero, add_zero]

theorem zero_sub (a : α) : 0 - a = -a := by
  rw [sub_eq_add_neg, zero_add]

theorem mul_zero (a : α) : a * 0 = 0 := by
  apply add_left_cancel (a * 0) (a * 0) 0
  calc a * 0 + a * 0
    _ = a * (0 + 0) := (left_distrib a 0 0).symm
    _ = a * 0       := by rw [add_zero]
    _ = a * 0 + 0   := (add_zero (a * 0)).symm

theorem zero_mul (a : α) : 0 * a = 0 := by
  rw [mul_comm, mul_zero]

theorem neg_mul (a b : α) : (-a) * b = -(a * b) := by
  symm
  apply neg_eq_of_add_eq_zero
  calc a * b + (-a) * b
    _ = (a + (-a)) * b := (right_distrib a (-a) b).symm
    _ = 0 * b          := by rw [add_right_neg]
    _ = 0              := zero_mul b

theorem mul_neg (a b : α) : a * (-b) = -(a * b) := by
  rw [mul_comm, neg_mul, mul_comm]

theorem neg_mul_neg (a b : α) : (-a) * (-b) = a * b := by
  rw [neg_mul, mul_neg, neg_neg]

theorem neg_add (a b : α) : -(a + b) = (-a) + (-b) := by
  apply neg_eq_of_add_eq_zero
  calc (a + b) + ((-a) + (-b))
    _ = a + (b + ((-a) + (-b))) := add_assoc a b ((-a) + (-b))
    _ = a + (b + ((-b) + (-a))) := by rw [add_comm (-a) (-b)]
    _ = a + ((b + (-b)) + (-a)) := by rw [← add_assoc b (-b) (-a)]
    _ = a + (0 + (-a))          := by rw [add_right_neg]
    _ = a + (-a)                := by rw [zero_add]
    _ = 0                       := add_right_neg a

theorem neg_sub (a b : α) : -(a - b) = b - a := by
  rw [sub_eq_add_neg, neg_add, neg_neg, add_comm, ← sub_eq_add_neg]

theorem mul_sub (a b c : α) : a * (b - c) = a * b - a * c := by
  rw [sub_eq_add_neg, left_distrib, mul_neg, ← sub_eq_add_neg]

theorem sub_mul (a b c : α) : (a - b) * c = a * c - b * c := by
  rw [sub_eq_add_neg, right_distrib, neg_mul, ← sub_eq_add_neg]

theorem add_add_add_comm (p q r s : α) : (p + q) + (r + s) = (p + r) + (q + s) := by
  calc (p + q) + (r + s)
    _ = p + (q + (r + s)) := add_assoc p q (r + s)
    _ = p + ((q + r) + s) := by rw [← add_assoc q r s]
    _ = p + ((r + q) + s) := by rw [add_comm q r]
    _ = p + (r + (q + s)) := by rw [add_assoc r q s]
    _ = (p + r) + (q + s) := (add_assoc p r (q + s)).symm

theorem difference_of_squares (a b : α) : (a - b) * (a + b) = a * a - b * b := by
  calc (a - b) * (a + b)
    _ = (a - b) * a + (a - b) * b               := left_distrib (a - b) a b
    _ = (a * a - b * a) + (a * b - b * b)       := by rw [sub_mul, sub_mul]
    _ = (a * a + -(a * b)) + (a * b + -(b * b)) := by
          rw [mul_comm b a, sub_eq_add_neg, sub_eq_add_neg]
    _ = a * a + (-(a * b) + (a * b + -(b * b))) := add_assoc (a * a) _ _
    _ = a * a + ((-(a * b) + a * b) + -(b * b)) := by rw [← add_assoc (-(a * b))]
    _ = a * a + (0 + -(b * b))                  := by rw [add_left_neg]
    _ = a * a + -(b * b)                        := by rw [zero_add]
    _ = a * a - b * b                           := (sub_eq_add_neg (a * a) (b * b)).symm

theorem binomial_sq (a b : α) :
    (a + b) * (a + b) = a * a + ((1 + 1) * (a * b) + b * b) := by
  calc (a + b) * (a + b)
    _ = (a + b) * a + (a + b) * b                     := left_distrib (a + b) a b
    _ = (a * a + b * a) + (a * b + b * b)             := by rw [right_distrib, right_distrib]
    _ = (a * a + a * b) + (a * b + b * b)             := by rw [mul_comm b a]
    _ = a * a + (a * b + (a * b + b * b))             := add_assoc (a * a) _ _
    _ = a * a + ((a * b + a * b) + b * b)             := by rw [← add_assoc (a * b)]
    _ = a * a + ((1 * (a * b) + 1 * (a * b)) + b * b) := by rw [one_mul]
    _ = a * a + ((1 + 1) * (a * b) + b * b)           := by rw [← right_distrib]

/-- Canonical embedding of `Nat` into any `CommRing`. -/
def natCast (n : Nat) : α :=
  match n with
  | 0     => 0
  | k + 1 => natCast k + 1

/-- Natural-number exponentiation in any `CommRing`. -/
def ringPow (x : α) : Nat → α
  | 0     => 1
  | n + 1 => x * ringPow x n

theorem ringPow_zero (x : α) : ringPow x 0 = 1 := rfl

theorem ringPow_one (x : α) : ringPow x 1 = x := mul_one x

theorem ringPow_two (x : α) : ringPow x 2 = x * x := by
  simp [ringPow, mul_one]

end DerivedLemmas

end CommRing

/-! ## Section 2: Concrete Ring Instances — `Int`, `Dual α`, and `ScalarLift` -/

/-- `Int` forms a commutative ring. -/
instance : CommRing Int where
  add_assoc      := Int.add_assoc
  add_comm       := Int.add_comm
  zero_add       := Int.zero_add
  add_zero       := Int.add_zero
  add_left_neg   := Int.add_left_neg
  sub_eq_add_neg := fun _ _ => Int.sub_eq_add_neg
  mul_assoc      := Int.mul_assoc
  mul_comm       := Int.mul_comm
  one_mul        := Int.one_mul
  mul_one        := Int.mul_one
  left_distrib   := Int.mul_add
  right_distrib  := Int.add_mul

/-- Forward-mode Dual Numbers `a + bε` with `ε² = 0`. -/
structure Dual (α : Type u) where
  val : α
  eps : α
  deriving DecidableEq, Repr

namespace Dual

theorem ext {α : Type u} {x y : Dual α} (hval : x.val = y.val) (heps : x.eps = y.eps) :
    x = y := by
  cases x; cases y; cases hval; cases heps; rfl

/-- Embed a scalar constant `c` as `c + 0ε`. -/
def ofScalar [CommRing α] (c : α) : Dual α := ⟨c, 0⟩

instance [CommRing α] : Zero (Dual α) where
  zero := ⟨0, 0⟩

instance [CommRing α] : One (Dual α) where
  one := ⟨1, 0⟩

instance [CommRing α] : Add (Dual α) where
  add x y := ⟨x.val + y.val, x.eps + y.eps⟩

instance [CommRing α] : Sub (Dual α) where
  sub x y := ⟨x.val - y.val, x.eps - y.eps⟩

instance [CommRing α] : Neg (Dual α) where
  neg x := ⟨-x.val, -x.eps⟩

instance [CommRing α] : Mul (Dual α) where
  mul x y := ⟨x.val * y.val, x.val * y.eps + x.eps * y.val⟩

/-- If `α` is a commutative ring, then `Dual α` is a commutative ring. -/
instance instCommRing [CommRing α] : CommRing (Dual α) where
  add_assoc x y z :=
    ext (CommRing.add_assoc x.val y.val z.val)
        (CommRing.add_assoc x.eps y.eps z.eps)
  add_comm x y :=
    ext (CommRing.add_comm x.val y.val)
        (CommRing.add_comm x.eps y.eps)
  zero_add x :=
    ext (CommRing.zero_add x.val)
        (CommRing.zero_add x.eps)
  add_zero x :=
    ext (CommRing.add_zero x.val)
        (CommRing.add_zero x.eps)
  add_left_neg x :=
    ext (CommRing.add_left_neg x.val)
        (CommRing.add_left_neg x.eps)
  sub_eq_add_neg x y :=
    ext (CommRing.sub_eq_add_neg x.val y.val)
        (CommRing.sub_eq_add_neg x.eps y.eps)
  mul_assoc x y z :=
    ext (CommRing.mul_assoc x.val y.val z.val) <| by
      show (x.val * y.val) * z.eps + (x.val * y.eps + x.eps * y.val) * z.val =
           x.val * (y.val * z.eps + y.eps * z.val) + x.eps * (y.val * z.val)
      rw [CommRing.right_distrib,
          CommRing.mul_assoc, CommRing.mul_assoc, CommRing.mul_assoc,
          ← CommRing.add_assoc, ← CommRing.left_distrib]
  mul_comm x y :=
    ext (CommRing.mul_comm x.val y.val) <| by
      show x.val * y.eps + x.eps * y.val = y.val * x.eps + y.eps * x.val
      rw [CommRing.mul_comm x.val y.eps, CommRing.mul_comm x.eps y.val, CommRing.add_comm]
  one_mul x :=
    ext (CommRing.one_mul x.val) <| by
      show (1 : α) * x.eps + (0 : α) * x.val = x.eps
      rw [CommRing.one_mul, CommRing.zero_mul, CommRing.add_zero]
  mul_one x :=
    ext (CommRing.mul_one x.val) <| by
      show x.val * (0 : α) + x.eps * (1 : α) = x.eps
      rw [CommRing.mul_zero, CommRing.mul_one, CommRing.zero_add]
  left_distrib x y z :=
    ext (CommRing.left_distrib x.val y.val z.val) <| by
      show x.val * (y.eps + z.eps) + x.eps * (y.val + z.val) =
           (x.val * y.eps + x.eps * y.val) + (x.val * z.eps + x.eps * z.val)
      rw [CommRing.left_distrib, CommRing.left_distrib, CommRing.add_add_add_comm]
  right_distrib x y z :=
    ext (CommRing.right_distrib x.val y.val z.val) <| by
      show (x.val + y.val) * z.eps + (x.eps + y.eps) * z.val =
           (x.val * z.eps + x.eps * z.val) + (y.val * z.eps + y.eps * z.val)
      rw [CommRing.right_distrib, CommRing.right_distrib, CommRing.add_add_add_comm]

/-- Characteristic nilpotency of the infinitesimal unit `ε = ⟨0, 1⟩`: `ε² = 0`. -/
theorem eps_sq_zero [CommRing α] : (⟨0, 1⟩ : Dual α) * ⟨0, 1⟩ = 0 := by
  apply ext
  · exact CommRing.mul_zero 0
  · show (0 : α) * 1 + (1 : α) * 0 = 0
    rw [CommRing.zero_mul, CommRing.mul_zero, CommRing.add_zero]

end Dual

/-- Ring-homomorphic scalar lifting from AST constant ring `κ` into evaluation carrier `α`.
    Enables evaluating `e : Expr κ` seamlessly in `κ`, `Dual κ`, `Dual (Dual κ)`, etc. -/
class ScalarLift (κ : Type u) (α : Type v) [CommRing κ] [CommRing α] where
  lift     : κ → α
  map_zero : lift 0 = 0
  map_one  : lift 1 = 1
  map_add  : ∀ a b : κ, lift (a + b) = lift a + lift b
  map_sub  : ∀ a b : κ, lift (a - b) = lift a - lift b
  map_mul  : ∀ a b : κ, lift (a * b) = lift a * lift b
  map_neg  : ∀ a : κ, lift (-a) = -(lift a)

instance (priority := high) scalarLiftId [CommRing α] : ScalarLift α α where
  lift     := fun c => c
  map_zero := rfl
  map_one  := rfl
  map_add  := fun _ _ => rfl
  map_sub  := fun _ _ => rfl
  map_mul  := fun _ _ => rfl
  map_neg  := fun _ => rfl

instance scalarLiftDual [CommRing κ] [CommRing β] [ScalarLift κ β] :
    ScalarLift κ (Dual β) where
  lift c   := ⟨ScalarLift.lift c, 0⟩
  map_zero := Dual.ext ScalarLift.map_zero rfl
  map_one  := Dual.ext ScalarLift.map_one rfl
  map_add a b := Dual.ext (ScalarLift.map_add a b) (CommRing.add_zero 0).symm
  map_sub a b := Dual.ext (ScalarLift.map_sub a b) (CommRing.sub_self 0).symm
  map_mul a b := Dual.ext (ScalarLift.map_mul a b) <| by
    show (0 : β) = ScalarLift.lift a * 0 + 0 * ScalarLift.lift b
    rw [CommRing.mul_zero, CommRing.zero_mul, CommRing.add_zero]
  map_neg a := Dual.ext (ScalarLift.map_neg a) CommRing.neg_zero.symm

namespace ScalarLift

theorem map_ringPow [CommRing κ] [CommRing α] [ScalarLift κ α] (c : κ) :
    ∀ n : Nat, ScalarLift.lift (α := α) (CommRing.ringPow c n) =
               CommRing.ringPow (ScalarLift.lift (α := α) c) n
  | 0     => ScalarLift.map_one
  | n + 1 => by
      simp only [CommRing.ringPow]
      rw [ScalarLift.map_mul, map_ringPow c n]

end ScalarLift

/-! ## Section 3: Morpho Core Algebraic Expression AST & Semantics -/

/-- Morpho Core Algebraic Expression AST with lexical `letIn` (de Bruijn index `0`
    binds `bound`, shifting outer variables `v ↦ v + 1`). -/
inductive Expr (α : Type u) where
  | const (c : α)
  | var   (id : Nat)
  | add   (lhs rhs : Expr α)
  | sub   (lhs rhs : Expr α)
  | mul   (lhs rhs : Expr α)
  | neg   (arg : Expr α)
  | pow   (base : Expr α) (n : Nat)
  | letIn (bound : Expr α) (body : Expr α)
  deriving DecidableEq, Repr

/-- Push a newly bound value at de Bruijn index `0`, shifting outer indices up by `1`. -/
def envPush (val : α) (env : Nat → α) : Nat → α
  | 0     => val
  | n + 1 => env n

/-- Denotational semantics of `Expr κ` in any `CommRing α` algebra over `κ`. -/
def eval {α : Type u} {κ : Type v} [CommRing κ] [CommRing α] [ScalarLift κ α]
    (env : Nat → α) : Expr κ → α
  | .const c          => ScalarLift.lift c
  | .var id           => env id
  | .add lhs rhs      => eval env lhs + eval env rhs
  | .sub lhs rhs      => eval env lhs - eval env rhs
  | .mul lhs rhs      => eval env lhs * eval env rhs
  | .neg arg          => -(eval env arg)
  | .pow base n       => CommRing.ringPow (eval env base) n
  | .letIn bound body => eval (envPush (eval env bound) env) body

/-- Map a function over constant leaves of an `Expr`. -/
def Expr.map (f : α → β) : Expr α → Expr β
  | .const c          => .const (f c)
  | .var id           => .var id
  | .add lhs rhs      => .add (lhs.map f) (rhs.map f)
  | .sub lhs rhs      => .sub (lhs.map f) (rhs.map f)
  | .mul lhs rhs      => .mul (lhs.map f) (rhs.map f)
  | .neg arg          => .neg (arg.map f)
  | .pow base n       => .pow (base.map f) n
  | .letIn bound body => .letIn (bound.map f) (body.map f)

/-- Lift a primal environment `env` and an arbitrary tangent vector `δ` to `Dual α`. -/
def liftEnv (env δ : Nat → α) : Nat → Dual α :=
  fun v => ⟨env v, δ v⟩

/-- Standard basis perturbation `e_target` (`1` at `target`, `0` elsewhere). -/
def deltaSingle [CommRing α] (target : Nat) : Nat → α :=
  fun v => if v = target then 1 else 0

/-- Lift `env : Nat → α` to `Dual α` seeded for partial differentiation wrt `target`. -/
def dualEnv [CommRing α] (env : Nat → α) (target : Nat) : Nat → Dual α :=
  fun v => if v = target then ⟨env v, 1⟩ else ⟨env v, 0⟩

theorem dualEnv_eq_liftEnv [CommRing α] (env : Nat → α) (target : Nat) :
    dualEnv env target = liftEnv env (deltaSingle target) := by
  funext v
  unfold dualEnv liftEnv deltaSingle
  by_cases h : v = target
  · simp [h]
  · simp [h]

theorem envPush_liftEnv (d : Dual α) (env δ : Nat → α) :
    envPush d (liftEnv env δ) = liftEnv (envPush d.val env) (envPush d.eps δ) := by
  funext i
  cases i <;> rfl

/-! ## Section 4: Pillar Theorem 1 — Exactness of Symbolic Automatic Differentiation -/

/-- Symbolic partial differentiation wrt variable `target`.
    Covers constants, variables, linearity, Leibniz product rule, power + chain rule,
    and multivariate chain rule across `letIn` DAG bindings. -/
def diff [CommRing α] (target : Nat) : Expr α → Expr α
  | .const _          => .const 0
  | .var v            => if v = target then .const 1 else .const 0
  | .add a b          => .add (diff target a) (diff target b)
  | .sub a b          => .sub (diff target a) (diff target b)
  | .mul a b          => .add (.mul a (diff target b)) (.mul (diff target a) b)
  | .neg a            => .neg (diff target a)
  | .pow _ 0          => .const 0
  | .pow a (n + 1)    => .mul (.mul (.const (CommRing.natCast (n + 1))) (.pow a n)) (diff target a)
  | .letIn bound body =>
      .add (.letIn bound (diff (target + 1) body))
           (.mul (diff target bound) (.letIn bound (diff 0 body)))

section DiffProofs

theorem dual_ringPow_val [CommRing α] (v dv : α) :
    ∀ n : Nat, (CommRing.ringPow (⟨v, dv⟩ : Dual α) n).val = CommRing.ringPow v n
  | 0     => rfl
  | n + 1 => by
      simp only [CommRing.ringPow]
      show v * (CommRing.ringPow (⟨v, dv⟩ : Dual α) n).val = v * CommRing.ringPow v n
      rw [dual_ringPow_val v dv n]

theorem dual_ringPow_succ_eps [CommRing α] (v dv : α) :
    ∀ n : Nat,
      (CommRing.ringPow (⟨v, dv⟩ : Dual α) (n + 1)).eps =
      (CommRing.natCast (n + 1) * CommRing.ringPow v n) * dv
  | 0 => by
      simp only [CommRing.ringPow, CommRing.natCast]
      show v * (0 : α) + dv * (1 : α) = (((0 : α) + 1) * 1) * dv
      rw [CommRing.mul_zero, CommRing.mul_one, CommRing.zero_add,
          CommRing.zero_add, CommRing.mul_one, CommRing.one_mul]
  | n + 1 => by
      have ih := dual_ringPow_succ_eps v dv n
      have hval := dual_ringPow_val v dv (n + 1)
      change v * (CommRing.ringPow (⟨v, dv⟩ : Dual α) (n + 1)).eps +
             dv * (CommRing.ringPow (⟨v, dv⟩ : Dual α) (n + 1)).val =
             ((CommRing.natCast (n + 1) + 1) * (v * CommRing.ringPow v n)) * dv
      rw [ih, hval]
      simp only [CommRing.ringPow]
      calc v * ((CommRing.natCast (n + 1) * CommRing.ringPow v n) * dv) +
           dv * (v * CommRing.ringPow v n)
        _ = ((v * CommRing.natCast (n + 1)) * CommRing.ringPow v n) * dv +
            (v * CommRing.ringPow v n) * dv := by
              rw [← CommRing.mul_assoc v (CommRing.natCast (n + 1) * CommRing.ringPow v n) dv,
                  ← CommRing.mul_assoc v (CommRing.natCast (n + 1)) (CommRing.ringPow v n),
                  CommRing.mul_comm dv (v * CommRing.ringPow v n)]
        _ = ((CommRing.natCast (n + 1) * v) * CommRing.ringPow v n) * dv +
            (1 * (v * CommRing.ringPow v n)) * dv := by
              rw [CommRing.mul_comm v (CommRing.natCast (n + 1)),
                  CommRing.one_mul (v * CommRing.ringPow v n)]
        _ = (CommRing.natCast (n + 1) * (v * CommRing.ringPow v n) +
            1 * (v * CommRing.ringPow v n)) * dv := by
              rw [CommRing.mul_assoc (CommRing.natCast (n + 1)),
                  ← CommRing.right_distrib]
        _ = ((CommRing.natCast (n + 1) + 1) * (v * CommRing.ringPow v n)) * dv := by
              rw [← CommRing.right_distrib]

/-- Primal component `.val` of Dual evaluation equals standard evaluation for any tangent `δ`. -/
theorem eval_liftEnv_val [CommRing α] (e : Expr α) :
    ∀ (env δ : Nat → α), (eval (α := Dual α) (liftEnv env δ) e).val = eval env e := by
  induction e with
  | const c =>
    intro _ _
    rfl
  | var id =>
    intro _ _
    rfl
  | add a b iha ihb =>
    intro env δ
    show (eval (α := Dual α) (liftEnv env δ) a).val +
         (eval (α := Dual α) (liftEnv env δ) b).val = eval env a + eval env b
    rw [iha, ihb]
  | sub a b iha ihb =>
    intro env δ
    show (eval (α := Dual α) (liftEnv env δ) a).val -
         (eval (α := Dual α) (liftEnv env δ) b).val = eval env a - eval env b
    rw [iha, ihb]
  | mul a b iha ihb =>
    intro env δ
    show (eval (α := Dual α) (liftEnv env δ) a).val *
         (eval (α := Dual α) (liftEnv env δ) b).val = eval env a * eval env b
    rw [iha, ihb]
  | neg a iha =>
    intro env δ
    show -(eval (α := Dual α) (liftEnv env δ) a).val = -(eval env a)
    rw [iha]
  | pow a n iha =>
    intro env δ
    simp only [eval]
    have hd : eval (α := Dual α) (liftEnv env δ) a =
              ⟨eval env a, (eval (α := Dual α) (liftEnv env δ) a).eps⟩ :=
      Dual.ext (iha env δ) rfl
    rw [hd, dual_ringPow_val]
  | letIn bound body ihBound ihBody =>
    intro env δ
    simp only [eval]
    rw [envPush_liftEnv, ihBody, ihBound]

/-- Additivity of directional tangent `.eps` wrt tangent vector `δ₁ + δ₂`. -/
theorem eval_liftEnv_eps_add [CommRing α] (e : Expr α) :
    ∀ (env δ₁ δ₂ : Nat → α),
      (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) e).eps =
      (eval (α := Dual α) (liftEnv env δ₁) e).eps +
      (eval (α := Dual α) (liftEnv env δ₂) e).eps := by
  induction e with
  | const _ =>
    intro _ _ _
    exact (CommRing.add_zero 0).symm
  | var _ =>
    intro _ _ _
    rfl
  | add a b iha ihb =>
    intro env δ₁ δ₂
    show (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).eps +
         (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) b).eps =
         ((eval (α := Dual α) (liftEnv env δ₁) a).eps +
          (eval (α := Dual α) (liftEnv env δ₁) b).eps) +
         ((eval (α := Dual α) (liftEnv env δ₂) a).eps +
          (eval (α := Dual α) (liftEnv env δ₂) b).eps)
    rw [iha, ihb, CommRing.add_add_add_comm]
  | sub a b iha ihb =>
    intro env δ₁ δ₂
    show (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).eps -
         (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) b).eps =
         ((eval (α := Dual α) (liftEnv env δ₁) a).eps -
          (eval (α := Dual α) (liftEnv env δ₁) b).eps) +
         ((eval (α := Dual α) (liftEnv env δ₂) a).eps -
          (eval (α := Dual α) (liftEnv env δ₂) b).eps)
    rw [iha, ihb,
        CommRing.sub_eq_add_neg, CommRing.sub_eq_add_neg, CommRing.sub_eq_add_neg,
        CommRing.neg_add, CommRing.add_add_add_comm]
  | mul a b iha ihb =>
    intro env δ₁ δ₂
    show (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).val *
         (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) b).eps +
         (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).eps *
         (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) b).val =
         ((eval (α := Dual α) (liftEnv env δ₁) a).val *
          (eval (α := Dual α) (liftEnv env δ₁) b).eps +
          (eval (α := Dual α) (liftEnv env δ₁) a).eps *
          (eval (α := Dual α) (liftEnv env δ₁) b).val) +
         ((eval (α := Dual α) (liftEnv env δ₂) a).val *
          (eval (α := Dual α) (liftEnv env δ₂) b).eps +
          (eval (α := Dual α) (liftEnv env δ₂) a).eps *
          (eval (α := Dual α) (liftEnv env δ₂) b).val)
    rw [eval_liftEnv_val a, eval_liftEnv_val b,
        eval_liftEnv_val a, eval_liftEnv_val b,
        eval_liftEnv_val a, eval_liftEnv_val b,
        iha, ihb,
        CommRing.left_distrib, CommRing.right_distrib, CommRing.add_add_add_comm]
  | neg a iha =>
    intro env δ₁ δ₂
    show -(eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).eps =
         -(eval (α := Dual α) (liftEnv env δ₁) a).eps +
         -(eval (α := Dual α) (liftEnv env δ₂) a).eps
    rw [iha, CommRing.neg_add]
  | pow a n iha =>
    intro env δ₁ δ₂
    cases n with
    | zero =>
      simp only [eval, CommRing.ringPow]
      exact (CommRing.add_zero 0).symm
    | succ k =>
      simp only [eval]
      have hd12 : eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a =
                  ⟨eval env a, (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) a).eps⟩ :=
        Dual.ext (eval_liftEnv_val a env _) rfl
      have hd1 : eval (α := Dual α) (liftEnv env δ₁) a =
                 ⟨eval env a, (eval (α := Dual α) (liftEnv env δ₁) a).eps⟩ :=
        Dual.ext (eval_liftEnv_val a env _) rfl
      have hd2 : eval (α := Dual α) (liftEnv env δ₂) a =
                 ⟨eval env a, (eval (α := Dual α) (liftEnv env δ₂) a).eps⟩ :=
        Dual.ext (eval_liftEnv_val a env _) rfl
      rw [hd12, hd1, hd2,
          dual_ringPow_succ_eps, dual_ringPow_succ_eps, dual_ringPow_succ_eps,
          iha, CommRing.left_distrib]
  | letIn bound body ihBound ihBody =>
    intro env δ₁ δ₂
    simp only [eval]
    rw [envPush_liftEnv, envPush_liftEnv, envPush_liftEnv]
    rw [eval_liftEnv_val bound env _, eval_liftEnv_val bound env δ₁, eval_liftEnv_val bound env δ₂]
    have hpush :
        envPush (eval (α := Dual α) (liftEnv env (fun i => δ₁ i + δ₂ i)) bound).eps
                (fun i => δ₁ i + δ₂ i) =
        fun i => envPush (eval (α := Dual α) (liftEnv env δ₁) bound).eps δ₁ i +
                 envPush (eval (α := Dual α) (liftEnv env δ₂) bound).eps δ₂ i := by
      funext i
      cases i with
      | zero => exact ihBound env δ₁ δ₂
      | succ j => rfl
    rw [hpush]
    exact ihBody (envPush (eval env bound) env) _ _

/-- Homogeneity of directional tangent `.eps` wrt scalar multiple `k • δ`. -/
theorem eval_liftEnv_eps_smul [CommRing α] (e : Expr α) :
    ∀ (env δ : Nat → α) (k : α),
      (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) e).eps =
      k * (eval (α := Dual α) (liftEnv env δ) e).eps := by
  induction e with
  | const _ =>
    intro _ _ k
    exact (CommRing.mul_zero k).symm
  | var _ =>
    intro _ _ _
    rfl
  | add a b iha ihb =>
    intro env δ k
    show (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).eps +
         (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) b).eps =
         k * ((eval (α := Dual α) (liftEnv env δ) a).eps +
              (eval (α := Dual α) (liftEnv env δ) b).eps)
    rw [iha, ihb, CommRing.left_distrib]
  | sub a b iha ihb =>
    intro env δ k
    show (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).eps -
         (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) b).eps =
         k * ((eval (α := Dual α) (liftEnv env δ) a).eps -
              (eval (α := Dual α) (liftEnv env δ) b).eps)
    rw [iha, ihb, CommRing.mul_sub]
  | mul a b iha ihb =>
    intro env δ k
    show (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).val *
         (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) b).eps +
         (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).eps *
         (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) b).val =
         k * ((eval (α := Dual α) (liftEnv env δ) a).val *
              (eval (α := Dual α) (liftEnv env δ) b).eps +
              (eval (α := Dual α) (liftEnv env δ) a).eps *
              (eval (α := Dual α) (liftEnv env δ) b).val)
    rw [eval_liftEnv_val a, eval_liftEnv_val b,
        eval_liftEnv_val a, eval_liftEnv_val b,
        iha, ihb]
    calc eval env a * (k * (eval (α := Dual α) (liftEnv env δ) b).eps) +
         (k * (eval (α := Dual α) (liftEnv env δ) a).eps) * eval env b
      _ = (eval env a * k) * (eval (α := Dual α) (liftEnv env δ) b).eps +
          k * ((eval (α := Dual α) (liftEnv env δ) a).eps * eval env b) := by
            rw [← CommRing.mul_assoc (eval env a), CommRing.mul_assoc k]
      _ = (k * eval env a) * (eval (α := Dual α) (liftEnv env δ) b).eps +
          k * ((eval (α := Dual α) (liftEnv env δ) a).eps * eval env b) := by
            rw [CommRing.mul_comm (eval env a) k]
      _ = k * (eval env a * (eval (α := Dual α) (liftEnv env δ) b).eps) +
          k * ((eval (α := Dual α) (liftEnv env δ) a).eps * eval env b) := by
            rw [CommRing.mul_assoc k]
      _ = k * (eval env a * (eval (α := Dual α) (liftEnv env δ) b).eps +
               (eval (α := Dual α) (liftEnv env δ) a).eps * eval env b) := by
            rw [← CommRing.left_distrib]
  | neg a iha =>
    intro env δ k
    show -(eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).eps =
         k * -(eval (α := Dual α) (liftEnv env δ) a).eps
    rw [iha, CommRing.mul_neg]
  | pow a n iha =>
    intro env δ k
    cases n with
    | zero =>
      simp only [eval, CommRing.ringPow]
      exact (CommRing.mul_zero k).symm
    | succ m =>
      simp only [eval]
      have hdk : eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a =
                 ⟨eval env a, (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) a).eps⟩ :=
        Dual.ext (eval_liftEnv_val a env _) rfl
      have hd : eval (α := Dual α) (liftEnv env δ) a =
                ⟨eval env a, (eval (α := Dual α) (liftEnv env δ) a).eps⟩ :=
        Dual.ext (eval_liftEnv_val a env _) rfl
      rw [hdk, hd, dual_ringPow_succ_eps, dual_ringPow_succ_eps, iha]
      calc (CommRing.natCast (m + 1) * CommRing.ringPow (eval env a) m) *
           (k * (eval (α := Dual α) (liftEnv env δ) a).eps)
        _ = ((CommRing.natCast (m + 1) * CommRing.ringPow (eval env a) m) * k) *
            (eval (α := Dual α) (liftEnv env δ) a).eps := by
              rw [← CommRing.mul_assoc]
        _ = (k * (CommRing.natCast (m + 1) * CommRing.ringPow (eval env a) m)) *
            (eval (α := Dual α) (liftEnv env δ) a).eps := by
              rw [CommRing.mul_comm _ k]
        _ = k * ((CommRing.natCast (m + 1) * CommRing.ringPow (eval env a) m) *
            (eval (α := Dual α) (liftEnv env δ) a).eps) := by
              rw [CommRing.mul_assoc]
  | letIn bound body ihBound ihBody =>
    intro env δ k
    simp only [eval]
    rw [envPush_liftEnv, envPush_liftEnv]
    rw [eval_liftEnv_val bound env _, eval_liftEnv_val bound env δ]
    have hpush :
        envPush (eval (α := Dual α) (liftEnv env (fun i => k * δ i)) bound).eps
                (fun i => k * δ i) =
        fun i => k * envPush (eval (α := Dual α) (liftEnv env δ) bound).eps δ i := by
      funext i
      cases i with
      | zero => exact ihBound env δ k
      | succ j => rfl
    rw [hpush]
    exact ihBody (envPush (eval env bound) env) _ k

end DiffProofs

/-- **Pillar Theorem 1 (`symbolic_diff_sound`)**:
    Evaluating `e` over `Dual α` in `dualEnv env target` simultaneously computes
    the exact primal value `eval env e` in `.val` and the exact symbolic partial
    derivative `eval env (diff target e)` in `.eps`. -/
theorem symbolic_diff_sound [CommRing α] (env : Nat → α) (target : Nat) (e : Expr α) :
    (eval (α := Dual α) (dualEnv env target) e).val = eval env e ∧
    (eval (α := Dual α) (dualEnv env target) e).eps = eval env (diff target e) := by
  induction e generalizing env target with
  | const c =>
    exact ⟨rfl, rfl⟩
  | var v =>
    unfold eval dualEnv diff
    by_cases h : v = target
    · simp [h, ScalarLift.lift]
    · simp [h, ScalarLift.lift]
  | add a b iha ihb =>
    obtain ⟨hva, hea⟩ := iha env target
    obtain ⟨hvb, heb⟩ := ihb env target
    refine ⟨?_, ?_⟩
    · show (eval (α := Dual α) (dualEnv env target) a).val +
           (eval (α := Dual α) (dualEnv env target) b).val = eval env a + eval env b
      rw [hva, hvb]
    · show (eval (α := Dual α) (dualEnv env target) a).eps +
           (eval (α := Dual α) (dualEnv env target) b).eps =
           eval env (diff target a) + eval env (diff target b)
      rw [hea, heb]
  | sub a b iha ihb =>
    obtain ⟨hva, hea⟩ := iha env target
    obtain ⟨hvb, heb⟩ := ihb env target
    refine ⟨?_, ?_⟩
    · show (eval (α := Dual α) (dualEnv env target) a).val -
           (eval (α := Dual α) (dualEnv env target) b).val = eval env a - eval env b
      rw [hva, hvb]
    · show (eval (α := Dual α) (dualEnv env target) a).eps -
           (eval (α := Dual α) (dualEnv env target) b).eps =
           eval env (diff target a) - eval env (diff target b)
      rw [hea, heb]
  | mul a b iha ihb =>
    obtain ⟨hva, hea⟩ := iha env target
    obtain ⟨hvb, heb⟩ := ihb env target
    refine ⟨?_, ?_⟩
    · show (eval (α := Dual α) (dualEnv env target) a).val *
           (eval (α := Dual α) (dualEnv env target) b).val = eval env a * eval env b
      rw [hva, hvb]
    · show (eval (α := Dual α) (dualEnv env target) a).val *
           (eval (α := Dual α) (dualEnv env target) b).eps +
           (eval (α := Dual α) (dualEnv env target) a).eps *
           (eval (α := Dual α) (dualEnv env target) b).val =
           eval env a * eval env (diff target b) + eval env (diff target a) * eval env b
      rw [hva, hvb, hea, heb]
  | neg a iha =>
    obtain ⟨hva, hea⟩ := iha env target
    refine ⟨?_, ?_⟩
    · show -(eval (α := Dual α) (dualEnv env target) a).val = -(eval env a)
      rw [hva]
    · show -(eval (α := Dual α) (dualEnv env target) a).eps = -(eval env (diff target a))
      rw [hea]
  | pow a n iha =>
    obtain ⟨hva, hea⟩ := iha env target
    have hd : eval (α := Dual α) (dualEnv env target) a =
              ⟨eval env a, eval env (diff target a)⟩ := Dual.ext hva hea
    cases n with
    | zero =>
      exact ⟨rfl, rfl⟩
    | succ k =>
      refine ⟨?_, ?_⟩
      · simp only [eval]
        rw [hd, dual_ringPow_val]
      · simp only [eval, diff]
        rw [hd, dual_ringPow_succ_eps]
        rfl
  | letIn bound body ihBound ihBody =>
    obtain ⟨hvB, heB⟩ := ihBound env target
    refine ⟨?_, ?_⟩
    · rw [dualEnv_eq_liftEnv]
      exact eval_liftEnv_val (.letIn bound body) env (deltaSingle target)
    · simp only [eval, diff]
      rw [dualEnv_eq_liftEnv] at hvB heB ⊢
      rw [envPush_liftEnv, hvB, heB]
      let env' := envPush (eval env bound) env
      have hdecomp :
          envPush (eval env (diff target bound)) (deltaSingle target) =
          fun i => deltaSingle (target + 1) i +
                   eval env (diff target bound) * deltaSingle 0 i := by
        funext i
        cases i with
        | zero =>
          unfold envPush deltaSingle
          simp only [Nat.zero_ne_add_one, ↓reduceIte]
          rw [CommRing.mul_one, CommRing.zero_add]
        | succ j =>
          unfold envPush deltaSingle
          have h0 : j + 1 ≠ 0 := Nat.succ_ne_zero j
          have h1 : (j + 1 = target + 1) ↔ (j = target) :=
            ⟨Nat.succ.inj, fun h => congrArg Nat.succ h⟩
          simp only [h0, ↓reduceIte, h1]
          rw [CommRing.mul_zero, CommRing.add_zero]
      rw [hdecomp,
          eval_liftEnv_eps_add body env',
          eval_liftEnv_eps_smul body env',
          ← dualEnv_eq_liftEnv env' (target + 1),
          ← dualEnv_eq_liftEnv env' 0,
          (ihBody env' (target + 1)).2,
          (ihBody env' 0).2]

/-! ### Higher-Order Differentiation: `Dual (Dual α)`, Hessian Symmetry & `DualJet α k` -/

section HigherOrderDiff

theorem map_natCast [CommRing κ] [CommRing β] [ScalarLift κ β] :
    ∀ n : Nat, ScalarLift.lift (α := β) (CommRing.natCast n : κ) = CommRing.natCast n
  | 0     => ScalarLift.map_zero
  | n + 1 => by
      simp only [CommRing.natCast]
      rw [ScalarLift.map_add, map_natCast n, ScalarLift.map_one]

/-- Symbolic differentiation commutes with any ring-homomorphic `ScalarLift.lift`. -/
theorem diff_map_lift {κ : Type u} {β : Type v} [CommRing κ] [CommRing β] [ScalarLift κ β]
    (target : Nat) (e : Expr κ) :
    diff target (e.map (ScalarLift.lift (α := β))) =
    (diff target e).map (ScalarLift.lift (α := β)) := by
  induction e generalizing target with
  | const _ =>
    simp only [Expr.map, diff, ScalarLift.map_zero]
  | var v =>
    simp only [Expr.map, diff]
    by_cases h : v = target <;>
      simp [h, Expr.map, ScalarLift.map_one, ScalarLift.map_zero]
  | add a b iha ihb =>
    simp only [Expr.map, diff, iha, ihb]
  | sub a b iha ihb =>
    simp only [Expr.map, diff, iha, ihb]
  | mul a b iha ihb =>
    simp only [Expr.map, diff, iha, ihb]
  | neg a iha =>
    simp only [Expr.map, diff, iha]
  | pow a n iha =>
    cases n with
    | zero =>
      simp only [Expr.map, diff, ScalarLift.map_zero]
    | succ k =>
      simp only [Expr.map, diff, iha, map_natCast]
  | letIn bound body ihBound ihBody =>
    simp only [Expr.map, diff, ihBound, ihBody]

/-- Evaluating `e.map ScalarLift.lift` in a further algebra `γ` agrees with evaluating `e`
    whenever the two `ScalarLift` paths commute on constants. -/
theorem eval_map_lift_agree {κ : Type u} {β : Type v} {γ : Type w}
    [CommRing κ] [CommRing β] [CommRing γ]
    [ScalarLift κ β] [ScalarLift κ γ] [ScalarLift β γ]
    (hComm : ∀ c : κ,
      ScalarLift.lift (α := γ) (ScalarLift.lift (α := β) c) =
      ScalarLift.lift (α := γ) c)
    (e : Expr κ) :
    ∀ env : Nat → γ, eval env (e.map (ScalarLift.lift (α := β))) = eval env e := by
  induction e with
  | const c =>
    intro _; exact hComm c
  | var _ =>
    intro _; rfl
  | add a b iha ihb =>
    intro env; simp only [Expr.map, eval, iha env, ihb env]
  | sub a b iha ihb =>
    intro env; simp only [Expr.map, eval, iha env, ihb env]
  | mul a b iha ihb =>
    intro env; simp only [Expr.map, eval, iha env, ihb env]
  | neg a iha =>
    intro env; simp only [Expr.map, eval, iha env]
  | pow a n iha =>
    intro env; simp only [Expr.map, eval, iha env]
  | letIn bound body ihBound ihBody =>
    intro env; simp only [Expr.map, eval, ihBound env, ihBody]

/-- **Second-Order Differentiation Soundness (`second_order_diff_sound`)**:
    Nested Dual numbers `Dual (Dual α)` simultaneously extract the primal value,
    both first partial derivatives, and the exact second partial derivative
    `diff t₁ (diff t₂ e)` (full Hessian jet). -/
theorem second_order_diff_sound [CommRing α] (env : Nat → α) (t₁ t₂ : Nat) (e : Expr α) :
    let jet := eval (α := Dual (Dual α)) (dualEnv (dualEnv env t₁) t₂) e
    jet.val.val = eval env e ∧
    jet.val.eps = eval env (diff t₁ e) ∧
    jet.eps.val = eval env (diff t₂ e) ∧
    jet.eps.eps = eval env (diff t₁ (diff t₂ e)) := by
  intro jet
  have hMapDD : jet = eval (α := Dual (Dual α)) (dualEnv (dualEnv env t₁) t₂)
                        (e.map (ScalarLift.lift (α := Dual α))) :=
    (eval_map_lift_agree (κ := α) (β := Dual α) (γ := Dual (Dual α)) (fun _ => rfl) e _).symm
  have hStep2 :=
    symbolic_diff_sound (α := Dual α) (dualEnv env t₁) t₂
      (e.map (ScalarLift.lift (α := Dual α)))
  have hMapD_e :
      eval (α := Dual α) (dualEnv env t₁) (e.map (ScalarLift.lift (α := Dual α))) =
      eval (α := Dual α) (dualEnv env t₁) e :=
    eval_map_lift_agree (κ := α) (β := Dual α) (γ := Dual α) (fun _ => rfl) e _
  have hMapD_de :
      eval (α := Dual α) (dualEnv env t₁)
        ((diff t₂ e).map (ScalarLift.lift (α := Dual α))) =
      eval (α := Dual α) (dualEnv env t₁) (diff t₂ e) :=
    eval_map_lift_agree (κ := α) (β := Dual α) (γ := Dual α) (fun _ => rfl) (diff t₂ e) _
  have hVal : jet.val = eval (α := Dual α) (dualEnv env t₁) e := by
    rw [hMapDD, hStep2.1, hMapD_e]
  have hEps : jet.eps = eval (α := Dual α) (dualEnv env t₁) (diff t₂ e) := by
    rw [hMapDD, hStep2.2, diff_map_lift, hMapD_de]
  have hStep1_e  := symbolic_diff_sound env t₁ e
  have hStep1_de := symbolic_diff_sound env t₁ (diff t₂ e)
  exact ⟨by rw [hVal, hStep1_e.1],
         by rw [hVal, hStep1_e.2],
         by rw [hEps, hStep1_de.1],
         by rw [hEps, hStep1_de.2]⟩

/-- Involution swapping the two infinitesimal generators `ε₁ ↔ ε₂` of `Dual (Dual α)`. -/
def swapDual (z : Dual (Dual α)) : Dual (Dual α) :=
  ⟨⟨z.val.val, z.eps.val⟩, ⟨z.val.eps, z.eps.eps⟩⟩

theorem swapDual_mul [CommRing α] (x y : Dual (Dual α)) :
    swapDual (x * y) = swapDual x * swapDual y :=
  Dual.ext (Dual.ext rfl rfl)
           (Dual.ext rfl (CommRing.add_add_add_comm _ _ _ _))

theorem swapDual_ringPow [CommRing α] (x : Dual (Dual α)) :
    ∀ n : Nat, swapDual (CommRing.ringPow x n) = CommRing.ringPow (swapDual x) n
  | 0     => rfl
  | n + 1 => by
      simp only [CommRing.ringPow]
      rw [swapDual_mul, swapDual_ringPow x n]

theorem swapDual_eval [CommRing α] (e : Expr α) :
    ∀ ddEnv : Nat → Dual (Dual α),
      swapDual (eval (α := Dual (Dual α)) ddEnv e) =
      eval (α := Dual (Dual α)) (fun v => swapDual (ddEnv v)) e := by
  induction e with
  | const _ => intro _; rfl
  | var _   => intro _; rfl
  | add a b iha ihb =>
    intro ddEnv
    show swapDual (eval ddEnv a + eval ddEnv b) =
         eval (fun v => swapDual (ddEnv v)) a + eval (fun v => swapDual (ddEnv v)) b
    rw [← iha ddEnv, ← ihb ddEnv]; rfl
  | sub a b iha ihb =>
    intro ddEnv
    show swapDual (eval ddEnv a - eval ddEnv b) =
         eval (fun v => swapDual (ddEnv v)) a - eval (fun v => swapDual (ddEnv v)) b
    rw [← iha ddEnv, ← ihb ddEnv]; rfl
  | mul a b iha ihb =>
    intro ddEnv
    show swapDual (eval ddEnv a * eval ddEnv b) =
         eval (fun v => swapDual (ddEnv v)) a * eval (fun v => swapDual (ddEnv v)) b
    rw [swapDual_mul, iha ddEnv, ihb ddEnv]
  | neg a iha =>
    intro ddEnv
    show swapDual (-(eval ddEnv a)) = -(eval (fun v => swapDual (ddEnv v)) a)
    rw [← iha ddEnv]; rfl
  | pow a n iha =>
    intro ddEnv
    simp only [eval]
    rw [swapDual_ringPow, iha ddEnv]
  | letIn bound body ihBound ihBody =>
    intro ddEnv
    simp only [eval]
    rw [ihBody]
    have hpush :
        (fun v => swapDual (envPush (eval ddEnv bound) ddEnv v)) =
        envPush (swapDual (eval ddEnv bound)) (fun v => swapDual (ddEnv v)) := by
      funext v; cases v <;> rfl
    rw [hpush, ihBound]

private theorem ite_pos {α : Sort u} {p : Prop} [Decidable p] (h : p) (a b : α) :
    (if p then a else b) = a := by
  split
  · rfl
  · contradiction

private theorem ite_neg {α : Sort u} {p : Prop} [Decidable p] (h : ¬p) (a b : α) :
    (if p then a else b) = b := by
  split
  · contradiction
  · rfl

/-- **Clairaut-Schwarz Symmetry of Mixed Partial Derivatives (`hessian_symmetric`)**:
    For every Morpho expression `e` over any commutative ring `α`, mixed partial
    derivatives commute extensionally: `∂²e / (∂x₁ ∂x₂) = ∂²e / (∂x₂ ∂x₁)`. -/
theorem hessian_symmetric [CommRing α] (env : Nat → α) (t₁ t₂ : Nat) (e : Expr α) :
    eval env (diff t₁ (diff t₂ e)) = eval env (diff t₂ (diff t₁ e)) := by
  have h12 := (second_order_diff_sound env t₁ t₂ e).2.2.2
  have h21 := (second_order_diff_sound env t₂ t₁ e).2.2.2
  rw [← h12, ← h21]
  have hEnv :
      (fun v => swapDual (dualEnv (dualEnv env t₁) t₂ v)) =
      dualEnv (dualEnv env t₂) t₁ := by
    funext v
    unfold dualEnv
    by_cases h1 : v = t₁
    · by_cases h2 : v = t₂
      · rw [ite_pos h2, ite_pos h1, ite_pos h1, ite_pos h2]; rfl
      · rw [ite_neg h2, ite_pos h1, ite_pos h1, ite_neg h2]; rfl
    · by_cases h2 : v = t₂
      · rw [ite_pos h2, ite_neg h1, ite_neg h1, ite_pos h2]; rfl
      · rw [ite_neg h2, ite_neg h1, ite_neg h1, ite_neg h2]; rfl
  have hSwap := swapDual_eval e (dualEnv (dualEnv env t₁) t₂)
  rw [hEnv] at hSwap
  have hEps :
      (swapDual (eval (α := Dual (Dual α)) (dualEnv (dualEnv env t₁) t₂) e)).eps.eps =
      (eval (α := Dual (Dual α)) (dualEnv (dualEnv env t₁) t₂) e).eps.eps := rfl
  rw [← hEps, hSwap]

/-- Arbitrary `k`-th order nested Dual tower `DualJet α k`. -/
def DualJet (α : Type u) : Nat → Type u
  | 0     => α
  | k + 1 => Dual (DualJet α k)

instance instCommRingDualJet {α : Type u} [inst : CommRing α] : (k : Nat) → CommRing (DualJet α k)
  | 0     => inst
  | k + 1 => @Dual.instCommRing (DualJet α k) (@instCommRingDualJet α inst k)

instance instScalarLiftDualJet {α : Type u} [inst : CommRing α] :
    (k : Nat) → @ScalarLift α (DualJet α k) inst (@instCommRingDualJet α inst k)
  | 0     => @scalarLiftId α inst
  | k + 1 =>
      @scalarLiftDual α (DualJet α k) inst
        (@instCommRingDualJet α inst k) (@instScalarLiftDualJet α inst k)

/-- Iterated symbolic differentiation along a list of variable indices. -/
def iterDiff [CommRing α] : List Nat → Expr α → Expr α
  | [],      e => e
  | t :: ts, e => iterDiff ts (diff t e)

/-- Iterated Dual-number environment lifting along a list of variable indices. -/
def iterDualEnv {α : Type u} [inst : CommRing α] (env : Nat → α) :
    (ts : List Nat) → Nat → DualJet α ts.length
  | []      => env
  | t :: ts =>
      @dualEnv (DualJet α ts.length) (@instCommRingDualJet α inst ts.length)
        (@iterDualEnv α inst env ts) t

/-- Top-order infinitesimal coefficient `.eps ... .eps` of a `DualJet α k`. -/
def jetTopEps {α : Type u} : {k : Nat} → DualJet α k → α
  | 0,     x => x
  | k + 1, d => @jetTopEps α k d.eps

/-- **Arbitrary-Order Differentiation Soundness (`higher_order_diff_sound`)**:
    Iterated symbolic differentiation along any list of variables `targets`
    matches the top-order infinitesimal coefficient of `DualJet α targets.length`. -/
theorem higher_order_diff_sound {α : Type u} [inst : CommRing α]
    (env : Nat → α) (targets : List Nat) (e : Expr α) :
    jetTopEps (eval (α := DualJet α targets.length) (iterDualEnv env targets) e) =
    eval env (iterDiff targets e) := by
  induction targets generalizing e with
  | nil => rfl
  | cons t ts ih =>
    let R := DualJet α ts.length
    let dEnvR : Nat → R := iterDualEnv env ts
    have hOuter :
        eval (α := Dual R) (dualEnv dEnvR t) e =
        eval (α := Dual R) (dualEnv dEnvR t) (e.map (ScalarLift.lift (α := R))) :=
      (eval_map_lift_agree (κ := α) (β := R) (γ := Dual R) (fun _ => rfl) e _).symm
    have hStep :=
      (symbolic_diff_sound (α := R) dEnvR t (e.map (ScalarLift.lift (α := R)))).2
    have hInner :
        eval (α := R) dEnvR ((diff t e).map (ScalarLift.lift (α := R))) =
        eval (α := R) dEnvR (diff t e) :=
      eval_map_lift_agree (κ := α) (β := R) (γ := R) (fun _ => rfl) (diff t e) _
    change jetTopEps (eval (α := Dual R) (dualEnv dEnvR t) e).eps =
           eval env (iterDiff ts (diff t e))
    rw [hOuter, hStep, diff_map_lift, hInner]
    exact ih (diff t e)

end HigherOrderDiff

/-! ## Section 5: Pillar Theorem 2 — E-Graph Algebraic Rewrite System & Saturation -/

/-- Bank of 42 algebraic, polynomial, power, lexical-let, and constant-folding
    rewrite rules used in Morpho's E-Graph Equality Saturation engine. -/
inductive RewriteRule [CommRing α] : Expr α → Expr α → Prop where
  -- Additive & subtractive identities
  | add_zero_r     (a : Expr α)     : RewriteRule (.add a (.const 0)) a
  | add_zero_l     (a : Expr α)     : RewriteRule (.add (.const 0) a) a
  | sub_zero       (a : Expr α)     : RewriteRule (.sub a (.const 0)) a
  | zero_sub       (a : Expr α)     : RewriteRule (.sub (.const 0) a) (.neg a)
  | sub_self       (a : Expr α)     : RewriteRule (.sub a a) (.const 0)
  | add_neg_self   (a : Expr α)     : RewriteRule (.add a (.neg a)) (.const 0)
  | neg_add_self   (a : Expr α)     : RewriteRule (.add (.neg a) a) (.const 0)
  | sub_eq_add_neg (a b : Expr α)   : RewriteRule (.sub a b) (.add a (.neg b))
  -- Multiplicative identities & annihilators
  | mul_one_r      (a : Expr α)     : RewriteRule (.mul a (.const 1)) a
  | mul_one_l      (a : Expr α)     : RewriteRule (.mul (.const 1) a) a
  | mul_zero_r     (a : Expr α)     : RewriteRule (.mul a (.const 0)) (.const 0)
  | mul_zero_l     (a : Expr α)     : RewriteRule (.mul (.const 0) a) (.const 0)
  -- Sign & negation propagation
  | neg_neg        (a : Expr α)     : RewriteRule (.neg (.neg a)) a
  | neg_mul_l      (a b : Expr α)   : RewriteRule (.mul (.neg a) b) (.neg (.mul a b))
  | neg_mul_r      (a b : Expr α)   : RewriteRule (.mul a (.neg b)) (.neg (.mul a b))
  | neg_add        (a b : Expr α)   : RewriteRule (.neg (.add a b)) (.add (.neg a) (.neg b))
  -- Commutativity & associativity
  | add_comm       (a b : Expr α)   : RewriteRule (.add a b) (.add b a)
  | add_assoc      (a b c : Expr α) : RewriteRule (.add (.add a b) c) (.add a (.add b c))
  | add_assoc_rev  (a b c : Expr α) : RewriteRule (.add a (.add b c)) (.add (.add a b) c)
  | mul_comm       (a b : Expr α)   : RewriteRule (.mul a b) (.mul b a)
  | mul_assoc      (a b c : Expr α) : RewriteRule (.mul (.mul a b) c) (.mul a (.mul b c))
  | mul_assoc_rev  (a b c : Expr α) : RewriteRule (.mul a (.mul b c)) (.mul (.mul a b) c)
  -- Distributivity & factoring
  | distrib_l      (a b c : Expr α) : RewriteRule (.mul a (.add b c)) (.add (.mul a b) (.mul a c))
  | distrib_r      (a b c : Expr α) : RewriteRule (.mul (.add a b) c) (.add (.mul a c) (.mul b c))
  | factor_l       (a b c : Expr α) : RewriteRule (.add (.mul a b) (.mul a c)) (.mul a (.add b c))
  | factor_r       (a b c : Expr α) : RewriteRule (.add (.mul a c) (.mul b c)) (.mul (.add a b) c)
  -- Polynomial identities (difference of squares & binomial expansion)
  | diff_of_squares (a b : Expr α) :
      RewriteRule (.mul (.sub a b) (.add a b)) (.sub (.mul a a) (.mul b b))
  | diff_of_squares_rev (a b : Expr α) :
      RewriteRule (.sub (.mul a a) (.mul b b)) (.mul (.sub a b) (.add a b))
  | binomial_sq (a b : Expr α) :
      RewriteRule (.pow (.add a b) 2)
        (.add (.pow a 2) (.add (.mul (.const (1 + 1)) (.mul a b)) (.pow b 2)))
  -- Power identities
  | pow_zero         (a : Expr α)           : RewriteRule (.pow a 0) (.const 1)
  | pow_one          (a : Expr α)           : RewriteRule (.pow a 1) a
  | pow_two_mul      (a : Expr α)           : RewriteRule (.pow a 2) (.mul a a)
  | mul_self_pow_two (a : Expr α)           : RewriteRule (.mul a a) (.pow a 2)
  | pow_succ         (a : Expr α) (n : Nat) : RewriteRule (.pow a (n + 1)) (.mul a (.pow a n))
  -- Lexical `letIn` reductions
  | let_const_body (bound : Expr α) (c : α)   : RewriteRule (.letIn bound (.const c)) (.const c)
  | let_var_zero   (bound : Expr α)           : RewriteRule (.letIn bound (.var 0)) bound
  | let_var_succ   (bound : Expr α) (k : Nat) : RewriteRule (.letIn bound (.var (k + 1))) (.var k)
  -- Constant folding reductions
  | fold_add (c₁ c₂ : α)       : RewriteRule (.add (.const c₁) (.const c₂)) (.const (c₁ + c₂))
  | fold_sub (c₁ c₂ : α)       : RewriteRule (.sub (.const c₁) (.const c₂)) (.const (c₁ - c₂))
  | fold_mul (c₁ c₂ : α)       : RewriteRule (.mul (.const c₁) (.const c₂)) (.const (c₁ * c₂))
  | fold_neg (c : α)           : RewriteRule (.neg (.const c)) (.const (-c))
  | fold_pow (c : α) (n : Nat) : RewriteRule (.pow (.const c) n) (.const (CommRing.ringPow c n))

/-- Polymorphic algebra soundness of every root `RewriteRule`: holds in ALL
    `CommRing β` algebras over `κ` (including `κ`, `Dual κ`, `Dual (Dual κ)`, `DualJet κ k`). -/
theorem rewrite_poly_sound {κ : Type u} {β : Type v}
    [CommRing κ] [CommRing β] [ScalarLift κ β]
    {e₁ e₂ : Expr κ} (h : RewriteRule e₁ e₂) (env : Nat → β) :
    eval env e₁ = eval env e₂ := by
  cases h with
  | add_zero_r a =>
    simp only [eval, ScalarLift.map_zero, CommRing.add_zero]
  | add_zero_l a =>
    simp only [eval, ScalarLift.map_zero, CommRing.zero_add]
  | sub_zero a =>
    simp only [eval, ScalarLift.map_zero, CommRing.sub_zero]
  | zero_sub a =>
    simp only [eval, ScalarLift.map_zero, CommRing.zero_sub]
  | sub_self a =>
    simp only [eval, ScalarLift.map_zero, CommRing.sub_self]
  | add_neg_self a =>
    simp only [eval, ScalarLift.map_zero, CommRing.add_right_neg]
  | neg_add_self a =>
    simp only [eval, ScalarLift.map_zero, CommRing.add_left_neg]
  | sub_eq_add_neg a b =>
    simp only [eval, CommRing.sub_eq_add_neg]
  | mul_one_r a =>
    simp only [eval, ScalarLift.map_one, CommRing.mul_one]
  | mul_one_l a =>
    simp only [eval, ScalarLift.map_one, CommRing.one_mul]
  | mul_zero_r a =>
    simp only [eval, ScalarLift.map_zero, CommRing.mul_zero]
  | mul_zero_l a =>
    simp only [eval, ScalarLift.map_zero, CommRing.zero_mul]
  | neg_neg a =>
    simp only [eval, CommRing.neg_neg]
  | neg_mul_l a b =>
    simp only [eval, CommRing.neg_mul]
  | neg_mul_r a b =>
    simp only [eval, CommRing.mul_neg]
  | neg_add a b =>
    simp only [eval, CommRing.neg_add]
  | add_comm a b =>
    simp only [eval, CommRing.add_comm]
  | add_assoc a b c =>
    simp only [eval, CommRing.add_assoc]
  | add_assoc_rev a b c =>
    simp only [eval]; exact (CommRing.add_assoc _ _ _).symm
  | mul_comm a b =>
    simp only [eval, CommRing.mul_comm]
  | mul_assoc a b c =>
    simp only [eval, CommRing.mul_assoc]
  | mul_assoc_rev a b c =>
    simp only [eval]; exact (CommRing.mul_assoc _ _ _).symm
  | distrib_l a b c =>
    simp only [eval, CommRing.left_distrib]
  | distrib_r a b c =>
    simp only [eval, CommRing.right_distrib]
  | factor_l a b c =>
    simp only [eval]; exact (CommRing.left_distrib _ _ _).symm
  | factor_r a b c =>
    simp only [eval]; exact (CommRing.right_distrib _ _ _).symm
  | diff_of_squares a b =>
    simp only [eval, CommRing.difference_of_squares]
  | diff_of_squares_rev a b =>
    simp only [eval]; exact (CommRing.difference_of_squares _ _).symm
  | binomial_sq a b =>
    simp only [eval, CommRing.ringPow_two, ScalarLift.map_add, ScalarLift.map_one]
    exact CommRing.binomial_sq (eval env a) (eval env b)
  | pow_zero a =>
    simp only [eval, CommRing.ringPow_zero, ScalarLift.map_one]
  | pow_one a =>
    simp only [eval, CommRing.ringPow_one]
  | pow_two_mul a =>
    simp only [eval, CommRing.ringPow_two]
  | mul_self_pow_two a =>
    simp only [eval, CommRing.ringPow_two]
  | pow_succ a n =>
    rfl
  | let_const_body _ _ =>
    rfl
  | let_var_zero _ =>
    rfl
  | let_var_succ _ _ =>
    rfl
  | fold_add c₁ c₂ =>
    simp only [eval, ScalarLift.map_add]
  | fold_sub c₁ c₂ =>
    simp only [eval, ScalarLift.map_sub]
  | fold_mul c₁ c₂ =>
    simp only [eval, ScalarLift.map_mul]
  | fold_neg c =>
    simp only [eval, ScalarLift.map_neg]
  | fold_pow c n =>
    simp only [eval, ScalarLift.map_ringPow]

/-- Root-level rewrite rule soundness (`rewrite_sound`). -/
theorem rewrite_sound [CommRing α] {e₁ e₂ : Expr α} (h : RewriteRule e₁ e₂) (env : Nat → α) :
    eval env e₁ = eval env e₂ :=
  rewrite_poly_sound h env

/-- Single-step contextual E-Graph rewrite relation (`RewriteStep`), allowing a
    `RewriteRule` at the root or congruently inside any AST subexpression. -/
inductive RewriteStep [CommRing α] : Expr α → Expr α → Prop where
  | root            {e₁ e₂ : Expr α}          : RewriteRule e₁ e₂ → RewriteStep e₁ e₂
  | congr_add_l     {a₁ a₂ : Expr α} (b)      : RewriteStep a₁ a₂ → RewriteStep (.add a₁ b) (.add a₂ b)
  | congr_add_r     (a) {b₁ b₂ : Expr α}      : RewriteStep b₁ b₂ → RewriteStep (.add a b₁) (.add a b₂)
  | congr_sub_l     {a₁ a₂ : Expr α} (b)      : RewriteStep a₁ a₂ → RewriteStep (.sub a₁ b) (.sub a₂ b)
  | congr_sub_r     (a) {b₁ b₂ : Expr α}      : RewriteStep b₁ b₂ → RewriteStep (.sub a b₁) (.sub a b₂)
  | congr_mul_l     {a₁ a₂ : Expr α} (b)      : RewriteStep a₁ a₂ → RewriteStep (.mul a₁ b) (.mul a₂ b)
  | congr_mul_r     (a) {b₁ b₂ : Expr α}      : RewriteStep b₁ b₂ → RewriteStep (.mul a b₁) (.mul a b₂)
  | congr_neg       {a₁ a₂ : Expr α}          : RewriteStep a₁ a₂ → RewriteStep (.neg a₁) (.neg a₂)
  | congr_pow       {a₁ a₂ : Expr α} (n : Nat): RewriteStep a₁ a₂ → RewriteStep (.pow a₁ n) (.pow a₂ n)
  | congr_let_bound {a₁ a₂ : Expr α} (body)   : RewriteStep a₁ a₂ → RewriteStep (.letIn a₁ body) (.letIn a₂ body)
  | congr_let_body  (bound) {b₁ b₂ : Expr α}  : RewriteStep b₁ b₂ → RewriteStep (.letIn bound b₁) (.letIn bound b₂)

theorem rewrite_step_poly_sound {κ : Type u} {β : Type v}
    [CommRing κ] [CommRing β] [ScalarLift κ β]
    {e₁ e₂ : Expr κ} (h : RewriteStep e₁ e₂) :
    ∀ env : Nat → β, eval env e₁ = eval env e₂ := by
  induction h with
  | root hr              => intro env; exact rewrite_poly_sound hr env
  | congr_add_l _ _ ih   => intro env; simp only [eval, ih env]
  | congr_add_r _ _ ih   => intro env; simp only [eval, ih env]
  | congr_sub_l _ _ ih   => intro env; simp only [eval, ih env]
  | congr_sub_r _ _ ih   => intro env; simp only [eval, ih env]
  | congr_mul_l _ _ ih   => intro env; simp only [eval, ih env]
  | congr_mul_r _ _ ih   => intro env; simp only [eval, ih env]
  | congr_neg _ ih       => intro env; simp only [eval, ih env]
  | congr_pow _ _ ih     => intro env; simp only [eval, ih env]
  | congr_let_bound _ _ ih => intro env; simp only [eval, ih env]
  | congr_let_body _ _ ih  => intro env; simp only [eval]; exact ih (envPush (eval env _) env)

/-- Single-step contextual rewrite soundness (`rewrite_step_sound`). -/
theorem rewrite_step_sound [CommRing α] {e₁ e₂ : Expr α}
    (h : RewriteStep e₁ e₂) (env : Nat → α) :
    eval env e₁ = eval env e₂ :=
  rewrite_step_poly_sound h env

/-- Multi-step E-Graph equality saturation trace (`RewriteStar`, reflexive-transitive closure). -/
inductive RewriteStar [CommRing α] : Expr α → Expr α → Prop where
  | refl (e : Expr α) : RewriteStar e e
  | step {e₁ e₂ e₃ : Expr α} : RewriteStep e₁ e₂ → RewriteStar e₂ e₃ → RewriteStar e₁ e₃

namespace RewriteStar

theorem single [CommRing α] {e₁ e₂ : Expr α} (h : RewriteStep e₁ e₂) :
    RewriteStar e₁ e₂ :=
  .step h (.refl e₂)

theorem trans [CommRing α] {e₁ e₂ e₃ : Expr α}
    (h₁ : RewriteStar e₁ e₂) (h₂ : RewriteStar e₂ e₃) : RewriteStar e₁ e₃ := by
  induction h₁ with
  | refl _          => exact h₂
  | step hs _ ih    => exact .step hs (ih h₂)

theorem congr_add_l [CommRing α] {a₁ a₂ : Expr α} (b : Expr α) (h : RewriteStar a₁ a₂) :
    RewriteStar (.add a₁ b) (.add a₂ b) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_add_l b hs) ih

theorem congr_add_r [CommRing α] (a : Expr α) {b₁ b₂ : Expr α} (h : RewriteStar b₁ b₂) :
    RewriteStar (.add a b₁) (.add a b₂) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_add_r a hs) ih

theorem congr_add [CommRing α] {a₁ a₂ b₁ b₂ : Expr α}
    (ha : RewriteStar a₁ a₂) (hb : RewriteStar b₁ b₂) :
    RewriteStar (.add a₁ b₁) (.add a₂ b₂) :=
  trans (congr_add_l b₁ ha) (congr_add_r a₂ hb)

theorem congr_sub_l [CommRing α] {a₁ a₂ : Expr α} (b : Expr α) (h : RewriteStar a₁ a₂) :
    RewriteStar (.sub a₁ b) (.sub a₂ b) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_sub_l b hs) ih

theorem congr_sub_r [CommRing α] (a : Expr α) {b₁ b₂ : Expr α} (h : RewriteStar b₁ b₂) :
    RewriteStar (.sub a b₁) (.sub a b₂) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_sub_r a hs) ih

theorem congr_sub [CommRing α] {a₁ a₂ b₁ b₂ : Expr α}
    (ha : RewriteStar a₁ a₂) (hb : RewriteStar b₁ b₂) :
    RewriteStar (.sub a₁ b₁) (.sub a₂ b₂) :=
  trans (congr_sub_l b₁ ha) (congr_sub_r a₂ hb)

theorem congr_mul_l [CommRing α] {a₁ a₂ : Expr α} (b : Expr α) (h : RewriteStar a₁ a₂) :
    RewriteStar (.mul a₁ b) (.mul a₂ b) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_mul_l b hs) ih

theorem congr_mul_r [CommRing α] (a : Expr α) {b₁ b₂ : Expr α} (h : RewriteStar b₁ b₂) :
    RewriteStar (.mul a b₁) (.mul a b₂) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_mul_r a hs) ih

theorem congr_mul [CommRing α] {a₁ a₂ b₁ b₂ : Expr α}
    (ha : RewriteStar a₁ a₂) (hb : RewriteStar b₁ b₂) :
    RewriteStar (.mul a₁ b₁) (.mul a₂ b₂) :=
  trans (congr_mul_l b₁ ha) (congr_mul_r a₂ hb)

theorem congr_neg [CommRing α] {a₁ a₂ : Expr α} (h : RewriteStar a₁ a₂) :
    RewriteStar (.neg a₁) (.neg a₂) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_neg hs) ih

theorem congr_pow [CommRing α] {a₁ a₂ : Expr α} (n : Nat) (h : RewriteStar a₁ a₂) :
    RewriteStar (.pow a₁ n) (.pow a₂ n) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_pow n hs) ih

theorem congr_let_bound [CommRing α] {a₁ a₂ : Expr α} (body : Expr α) (h : RewriteStar a₁ a₂) :
    RewriteStar (.letIn a₁ body) (.letIn a₂ body) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_let_bound body hs) ih

theorem congr_let_body [CommRing α] (bound : Expr α) {b₁ b₂ : Expr α} (h : RewriteStar b₁ b₂) :
    RewriteStar (.letIn bound b₁) (.letIn bound b₂) := by
  induction h with
  | refl _       => exact .refl _
  | step hs _ ih => exact .step (.congr_let_body bound hs) ih

theorem congr_letIn [CommRing α] {a₁ a₂ b₁ b₂ : Expr α}
    (ha : RewriteStar a₁ a₂) (hb : RewriteStar b₁ b₂) :
    RewriteStar (.letIn a₁ b₁) (.letIn a₂ b₂) :=
  trans (congr_let_bound b₁ ha) (congr_let_body a₂ hb)

end RewriteStar

theorem saturate_poly_sound {κ : Type u} {β : Type v}
    [CommRing κ] [CommRing β] [ScalarLift κ β]
    {e₁ e₂ : Expr κ} (h : RewriteStar e₁ e₂) :
    ∀ env : Nat → β, eval env e₁ = eval env e₂ := by
  induction h with
  | refl _          => intro _; rfl
  | step hs _ ih    => intro env; rw [rewrite_step_poly_sound hs env, ih env]

/-- **Pillar Theorem 2A (`saturate_trace_sound`)**:
    Multi-step E-Graph equality saturation preserves exact primal denotational semantics. -/
theorem saturate_trace_sound [CommRing α] {e₁ e₂ : Expr α}
    (h : RewriteStar e₁ e₂) (env : Nat → α) :
    eval env e₁ = eval env e₂ :=
  saturate_poly_sound h env

/-- **Pillar Theorem 2B (`saturate_diff_sound`)**:
    Uniting Pillar 1 (`symbolic_diff_sound`) and Pillar 2 (`saturate_poly_sound` at `Dual α`):
    If two expressions are equated by E-Graph equality saturation (`RewriteStar e₁ e₂`),
    then their symbolic partial derivatives wrt EVERY variable `target` are also
    extensionally equal across all environments! -/
theorem saturate_diff_sound [CommRing α] {e₁ e₂ : Expr α}
    (h : RewriteStar e₁ e₂) (env : Nat → α) (target : Nat) :
    eval env (diff target e₁) = eval env (diff target e₂) := by
  have hDual := saturate_poly_sound (β := Dual α) h (dualEnv env target)
  have h1 := (symbolic_diff_sound env target e₁).2
  have h2 := (symbolic_diff_sound env target e₂).2
  rw [← h1, ← h2, hDual]

/-- **Pillar Theorem 2C (`saturate_hessian_sound`)**:
    E-Graph equality saturation preserves all second-order Hessian entries! -/
theorem saturate_hessian_sound [CommRing α] {e₁ e₂ : Expr α}
    (h : RewriteStar e₁ e₂) (env : Nat → α) (t₁ t₂ : Nat) :
    eval env (diff t₁ (diff t₂ e₁)) = eval env (diff t₁ (diff t₂ e₂)) := by
  have hDD := saturate_poly_sound (β := Dual (Dual α)) h (dualEnv (dualEnv env t₁) t₂)
  have h1 := (second_order_diff_sound env t₁ t₂ e₁).2.2.2
  have h2 := (second_order_diff_sound env t₁ t₂ e₂).2.2.2
  rw [← h1, ← h2, hDD]

/-- **Pillar Theorem 2D (`saturate_higher_order_diff_sound`)**:
    E-Graph equality saturation preserves arbitrary `k`-th order partial derivatives! -/
theorem saturate_higher_order_diff_sound [CommRing α]
    {e₁ e₂ : Expr α} (h : RewriteStar e₁ e₂) (env : Nat → α) (targets : List Nat) :
    eval env (iterDiff targets e₁) = eval env (iterDiff targets e₂) := by
  have hJet := saturate_poly_sound (β := DualJet α targets.length) h (iterDualEnv env targets)
  have h1 := higher_order_diff_sound env targets e₁
  have h2 := higher_order_diff_sound env targets e₂
  rw [← h1, ← h2, hJet]

/-! ### Verified Constant Folding & Algebraic Simplifier (`constFold`) -/

section ConstFold

def foldAdd [CommRing α] [DecidableEq α] (a b : Expr α) : Expr α :=
  match a, b with
  | .const x, .const y => .const (x + y)
  | .const x, b        => if x = 0 then b else .add (.const x) b
  | a,        .const y => if y = 0 then a else .add a (.const y)
  | a,        b        => .add a b

def foldSub [CommRing α] [DecidableEq α] (a b : Expr α) : Expr α :=
  match a, b with
  | .const x, .const y => .const (x - y)
  | .const x, b        => if x = 0 then .neg b else .sub (.const x) b
  | a,        .const y => if y = 0 then a else .sub a (.const y)
  | a,        b        => .sub a b

def foldMul [CommRing α] [DecidableEq α] (a b : Expr α) : Expr α :=
  match a, b with
  | .const x, .const y => .const (x * y)
  | .const x, b        =>
      if x = 0 then .const 0 else if x = 1 then b else .mul (.const x) b
  | a,        .const y =>
      if y = 0 then .const 0 else if y = 1 then a else .mul a (.const y)
  | a,        b        => .mul a b

def foldNeg [CommRing α] : Expr α → Expr α
  | .const x => .const (-x)
  | .neg x   => x
  | a        => .neg a

def foldPow [CommRing α] (a : Expr α) (n : Nat) : Expr α :=
  match n with
  | 0 => .const 1
  | 1 => a
  | _ =>
    match a with
    | .const x => .const (CommRing.ringPow x n)
    | _        => .pow a n

def foldLet [CommRing α] (bound body : Expr α) : Expr α :=
  match body with
  | .const c     => .const c
  | .var 0       => bound
  | .var (k + 1) => .var k
  | _            => .letIn bound body

/-- Polymorphic bottom-up constant folder & algebraic unit/zero simplifier. -/
def polyConstFold [CommRing α] [DecidableEq α] : Expr α → Expr α
  | .const c          => .const c
  | .var v            => .var v
  | .add a b          => foldAdd (polyConstFold a) (polyConstFold b)
  | .sub a b          => foldSub (polyConstFold a) (polyConstFold b)
  | .mul a b          => foldMul (polyConstFold a) (polyConstFold b)
  | .neg a            => foldNeg (polyConstFold a)
  | .pow a n          => foldPow (polyConstFold a) n
  | .letIn bound body => foldLet (polyConstFold bound) (polyConstFold body)

/-- Morpho constant folding pass over `Expr Int`. -/
abbrev constFold : Expr Int → Expr Int := polyConstFold

theorem foldAdd_trace [CommRing α] [DecidableEq α] (a b : Expr α) :
    RewriteStar (.add a b) (foldAdd a b) := by
  unfold foldAdd
  split
  · exact RewriteStar.single (.root (.fold_add _ _))
  · split
    · rename_i h; subst h; exact RewriteStar.single (.root (.add_zero_l _))
    · exact .refl _
  · split
    · rename_i h; subst h; exact RewriteStar.single (.root (.add_zero_r _))
    · exact .refl _
  · exact .refl _

theorem foldSub_trace [CommRing α] [DecidableEq α] (a b : Expr α) :
    RewriteStar (.sub a b) (foldSub a b) := by
  unfold foldSub
  split
  · exact RewriteStar.single (.root (.fold_sub _ _))
  · split
    · rename_i h; subst h; exact RewriteStar.single (.root (.zero_sub _))
    · exact .refl _
  · split
    · rename_i h; subst h; exact RewriteStar.single (.root (.sub_zero _))
    · exact .refl _
  · exact .refl _

theorem foldMul_trace [CommRing α] [DecidableEq α] (a b : Expr α) :
    RewriteStar (.mul a b) (foldMul a b) := by
  unfold foldMul
  split
  · exact RewriteStar.single (.root (.fold_mul _ _))
  · split
    · rename_i h0; subst h0; exact RewriteStar.single (.root (.mul_zero_l _))
    · split
      · rename_i h1; subst h1; exact RewriteStar.single (.root (.mul_one_l _))
      · exact .refl _
  · split
    · rename_i h0; subst h0; exact RewriteStar.single (.root (.mul_zero_r _))
    · split
      · rename_i h1; subst h1; exact RewriteStar.single (.root (.mul_one_r _))
      · exact .refl _
  · exact .refl _

theorem foldNeg_trace [CommRing α] (a : Expr α) :
    RewriteStar (.neg a) (foldNeg a) := by
  unfold foldNeg
  split
  · exact RewriteStar.single (.root (.fold_neg _))
  · exact RewriteStar.single (.root (.neg_neg _))
  · exact .refl _

theorem foldPow_trace [CommRing α] (a : Expr α) (n : Nat) :
    RewriteStar (.pow a n) (foldPow a n) := by
  unfold foldPow
  split
  · exact RewriteStar.single (.root (.pow_zero _))
  · exact RewriteStar.single (.root (.pow_one _))
  · split
    · exact RewriteStar.single (.root (.fold_pow _ _))
    · exact .refl _

theorem foldLet_trace [CommRing α] (bound body : Expr α) :
    RewriteStar (.letIn bound body) (foldLet bound body) := by
  unfold foldLet
  split
  · exact RewriteStar.single (.root (.let_const_body _ _))
  · exact RewriteStar.single (.root (.let_var_zero _))
  · exact RewriteStar.single (.root (.let_var_succ _ _))
  · exact .refl _

/-- Every `polyConstFold` pass is constructively witnessed by a valid `RewriteStar` trace! -/
theorem polyConstFold_trace [CommRing α] [DecidableEq α] (e : Expr α) :
    RewriteStar e (polyConstFold e) := by
  induction e with
  | const _          => exact .refl _
  | var _            => exact .refl _
  | add a b iha ihb  => exact RewriteStar.trans (RewriteStar.congr_add iha ihb) (foldAdd_trace _ _)
  | sub a b iha ihb  => exact RewriteStar.trans (RewriteStar.congr_sub iha ihb) (foldSub_trace _ _)
  | mul a b iha ihb  => exact RewriteStar.trans (RewriteStar.congr_mul iha ihb) (foldMul_trace _ _)
  | neg a iha        => exact RewriteStar.trans (RewriteStar.congr_neg iha) (foldNeg_trace _)
  | pow a n iha      => exact RewriteStar.trans (RewriteStar.congr_pow n iha) (foldPow_trace _ n)
  | letIn bd bdBody ihA ihB =>
      exact RewriteStar.trans (RewriteStar.congr_letIn ihA ihB) (foldLet_trace _ _)

/-- Constructive `RewriteStar` witness for `constFold : Expr Int → Expr Int`. -/
theorem constFold_trace (e : Expr Int) : RewriteStar e (constFold e) :=
  polyConstFold_trace e

/-- Constant folding preserves exact primal evaluation semantics. -/
theorem constFold_sound (e : Expr Int) (env : Nat → Int) :
    eval env (constFold e) = eval env e :=
  (saturate_trace_sound (constFold_trace e) env).symm

/-- Constant folding before symbolic differentiation preserves exact partial derivatives. -/
theorem constFold_diff_sound (e : Expr Int) (env : Nat → Int) (target : Nat) :
    eval env (diff target (constFold e)) = eval env (diff target e) :=
  (saturate_diff_sound (constFold_trace e) env target).symm

/-- Constant folding after symbolic differentiation preserves exact partial derivatives. -/
theorem diff_constFold_sound (e : Expr Int) (env : Nat → Int) (target : Nat) :
    eval env (constFold (diff target e)) = eval env (diff target e) :=
  constFold_sound (diff target e) env

end ConstFold

/-! ## Section 6: Executable Verification Report (`main : IO Unit`) -/

section VerificationReport

/-- Human-readable pretty printer for `Expr Int` with lexical variable names. -/
def prettyExpr (depth : Nat := 0) : Expr Int → String
  | .const c     => if c < 0 then s!"({c})" else s!"{c}"
  | .var id      =>
      if id < depth then
        s!"t{depth - 1 - id}"
      else
        match id - depth with
        | 0 => "x"
        | 1 => "y"
        | 2 => "z"
        | k => s!"v{k}"
  | .add a b     => s!"({prettyExpr depth a} + {prettyExpr depth b})"
  | .sub a b     => s!"({prettyExpr depth a} - {prettyExpr depth b})"
  | .mul a b     => s!"({prettyExpr depth a} * {prettyExpr depth b})"
  | .neg a       => s!"(-{prettyExpr depth a})"
  | .pow a n     => s!"({prettyExpr depth a}^{n})"
  | .letIn bd bo =>
      s!"(let t{depth} = {prettyExpr depth bd} in {prettyExpr (depth + 1) bo})"

/-- Count AST nodes to measure expression simplification from `constFold`. -/
def astSize : Expr α → Nat
  | .const _     => 1
  | .var _       => 1
  | .add a b     => 1 + astSize a + astSize b
  | .sub a b     => 1 + astSize a + astSize b
  | .mul a b     => 1 + astSize a + astSize b
  | .neg a       => 1 + astSize a
  | .pow a _     => 1 + astSize a
  | .letIn a b   => 1 + astSize a + astSize b

/-- Sample 1: 3D Sphere Polynomial SDF `f(x, y, z) = x² + y² + z² - 25`. -/
def sphereSDF : Expr Int :=
  .sub (.add (.add (.pow (.var 0) 2) (.pow (.var 1) 2)) (.pow (.var 2) 2)) (.const 25)

/-- Sample 2: Quartic Implicit Field with `letIn` DAG Sharing:
    `g(x, y) = let t0 = x² + y² - 10 in t0³ - 4 * x * y²`. -/
def quarticLetSDF : Expr Int :=
  .letIn
    (.sub (.add (.pow (.var 0) 2) (.pow (.var 1) 2)) (.const 10))
    (.sub (.pow (.var 0) 3) (.mul (.mul (.const 4) (.var 1)) (.pow (.var 2) 2)))

/-- Sample 3: E-Graph Difference-of-Squares Rewrite Witness:
    `(x - y) * (x + y) ↝* x² - y²`. -/
def lhsDiffSq : Expr Int := .mul (.sub (.var 0) (.var 1)) (.add (.var 0) (.var 1))
def rhsDiffSq : Expr Int := .sub (.pow (.var 0) 2) (.pow (.var 1) 2)

theorem sample_diffSq_saturate : RewriteStar lhsDiffSq rhsDiffSq :=
  RewriteStar.step (.root (.diff_of_squares (.var 0) (.var 1))) <|
  RewriteStar.step (.congr_sub_l _ (.root (.mul_self_pow_two (.var 0)))) <|
  RewriteStar.single (.congr_sub_r _ (.root (.mul_self_pow_two (.var 1))))

def mkEnv3 (x y z : Int) : Nat → Int
  | 0 => x
  | 1 => y
  | 2 => z
  | _ => 0

def assertEq (label : String) (lhs rhs : Int) : IO Bool := do
  if lhs == rhs then
    IO.println s!"  [PASS] {label}: {lhs} == {rhs}"
    return true
  else
    IO.println s!"  [FAIL] {label}: {lhs} != {rhs}"
    return false

end VerificationReport

def main : IO Unit := do
  IO.println "=============================================================================="
  IO.println "  MORPHO FORMAL VERIFICATION SUITE — PURE LEAN 4 KERNEL-CHECKED REPORT"
  IO.println "=============================================================================="
  IO.println ""
  IO.println "Machine-Checked Theorems (0 sorry, 0 external dependencies):"
  IO.println "------------------------------------------------------------------------------"
  IO.println "  # | Theorem / Instance                | Verified Property"
  IO.println "----+-----------------------------------+-------------------------------------"
  IO.println "  1 | CommRing α (+ 20 derived lemmas)  | Self-contained ring algebra & laws"
  IO.println "  2 | CommRing Int                      | Concrete integer ring instance"
  IO.println "  3 | CommRing (Dual α) & eps_sq_zero   | Dual ring (a+bε)(c+dε)=ac+(ad+bc)ε"
  IO.println "  4 | symbolic_diff_sound     [PILLAR 1]| Dual AD (.val, .eps) == (e, diff e)"
  IO.println "  5 | second_order_diff_sound [PILLAR 1]| Nested Dual (Dual α) == Hessian jet"
  IO.println "  6 | hessian_symmetric       [PILLAR 1]| Clairaut-Schwarz ∂ᵢ∂ⱼe == ∂ⱼ∂ᵢe"
  IO.println "  7 | higher_order_diff_sound [PILLAR 1]| k-th order DualJet α k == iterDiff"
  IO.println "  8 | rewrite_sound (42 rules)[PILLAR 2]| Algebraic/let/pow/fold rule soundness"
  IO.println "  9 | rewrite_step_sound      [PILLAR 2]| Contextual congruence AST rewriting"
  IO.println " 10 | saturate_trace_sound    [PILLAR 2]| Multi-step RewriteStar preserves eval"
  IO.println " 11 | saturate_diff_sound     [PILLAR 2]| RewriteStar preserves ALL gradients!"
  IO.println " 12 | saturate_hessian_sound  [PILLAR 2]| RewriteStar preserves ALL Hessians!"
  IO.println " 13 | constFold_trace & sound [PILLAR 2]| constFold emits RewriteStar witness"
  IO.println "------------------------------------------------------------------------------"
  IO.println ""

  let env := mkEnv3 3 4 12
  IO.println "Concrete Sanity Checks over Int at (x=3, y=4, z=12):"
  IO.println "------------------------------------------------------------------------------"

  -- Check 1: Sphere SDF value & gradient
  let rawDxSphere := diff 0 sphereSDF
  let optDxSphere := constFold rawDxSphere
  IO.println s!"  Sphere SDF f(x,y,z) = {prettyExpr 0 sphereSDF}"
  IO.println s!"    raw ∂f/∂x  (AST size {astSize rawDxSphere}) = {prettyExpr 0 rawDxSphere}"
  IO.println s!"    fold ∂f/∂x (AST size {astSize optDxSphere}) = {prettyExpr 0 optDxSphere}"

  let d0Sphere := eval (α := Dual Int) (dualEnv env 0) sphereSDF
  let d1Sphere := eval (α := Dual Int) (dualEnv env 1) sphereSDF
  let d2Sphere := eval (α := Dual Int) (dualEnv env 2) sphereSDF

  let mut ok := true
  ok := (← assertEq "Sphere primal f(3,4,12) [Dual.val vs eval]"
          d0Sphere.val (eval env sphereSDF)) && ok
  ok := (← assertEq "Sphere ∂f/∂x(3,4,12)    [Dual.eps vs constFold(diff 0)]"
          d0Sphere.eps (eval env optDxSphere)) && ok
  ok := (← assertEq "Sphere ∂f/∂y(3,4,12)    [Dual.eps vs constFold(diff 1)]"
          d1Sphere.eps (eval env (constFold (diff 1 sphereSDF)))) && ok
  ok := (← assertEq "Sphere ∂f/∂z(3,4,12)    [Dual.eps vs constFold(diff 2)]"
          d2Sphere.eps (eval env (constFold (diff 2 sphereSDF)))) && ok

  -- Check 2: Quartic Implicit Field with letIn DAG sharing + Hessian
  let rawDxQuartic := diff 0 quarticLetSDF
  let optDxQuartic := constFold rawDxQuartic
  IO.println ""
  IO.println s!"  DAG Let-Bound Implicit Field g(x,y) = {prettyExpr 0 quarticLetSDF}"
  IO.println s!"    raw ∂g/∂x AST size = {astSize rawDxQuartic} -> folded AST size = {astSize optDxQuartic}"
  IO.println s!"    folded ∂g/∂x = {prettyExpr 0 optDxQuartic}"

  let d0Quartic := eval (α := Dual Int) (dualEnv env 0) quarticLetSDF
  let d1Quartic := eval (α := Dual Int) (dualEnv env 1) quarticLetSDF
  let jet01 := eval (α := Dual (Dual Int)) (dualEnv (dualEnv env 0) 1) quarticLetSDF

  ok := (← assertEq "DAG Field ∂g/∂x(3,4)    [Dual.eps vs constFold(diff 0)]"
          d0Quartic.eps (eval env optDxQuartic)) && ok
  ok := (← assertEq "DAG Field ∂g/∂y(3,4)    [Dual.eps vs constFold(diff 1)]"
          d1Quartic.eps (eval env (constFold (diff 1 quarticLetSDF)))) && ok
  ok := (← assertEq "Hessian ∂²g/∂x∂y(3,4)   [Dual(Dual).eps.eps vs diff 0 (diff 1)]"
          jet01.eps.eps (eval env (constFold (diff 0 (diff 1 quarticLetSDF))))) && ok
  ok := (← assertEq "Schwarz ∂²g/∂x∂y == ∂²g/∂y∂x"
          (eval env (diff 0 (diff 1 quarticLetSDF)))
          (eval env (diff 1 (diff 0 quarticLetSDF)))) && ok

  -- Check 3: E-Graph Saturation Trace (x - y)(x + y) ~>* x^2 - y^2
  IO.println ""
  IO.println s!"  E-Graph Saturation Trace: {prettyExpr 0 lhsDiffSq} ~>* {prettyExpr 0 rhsDiffSq}"
  ok := (← assertEq "E-Graph Value Preservation      [eval lhs == eval rhs]"
          (eval env lhsDiffSq) (eval env rhsDiffSq)) && ok
  ok := (← assertEq "E-Graph ∂/∂x Preservation       [diff 0 lhs == diff 0 rhs]"
          (eval env (diff 0 lhsDiffSq)) (eval env (diff 0 rhsDiffSq))) && ok
  ok := (← assertEq "E-Graph ∂/∂y Preservation       [diff 1 lhs == diff 1 rhs]"
          (eval env (diff 1 lhsDiffSq)) (eval env (diff 1 rhsDiffSq))) && ok

  IO.println "------------------------------------------------------------------------------"
  if ok then
    IO.println "  ALL KERNEL PROOFS & EXECUTABLE SANITY CHECKS PASSED (EXIT 0)."
  else
    throw (IO.userError "Sanity check failed!")

