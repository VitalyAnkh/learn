use std::collections::HashMap;

use crate::ast::{BinaryOp, ExprPool, MathNode, NodeId, UnaryOp, VarId};

#[derive(Clone, Debug, PartialEq)]
enum Token {
    Num(f64),
    Ident(String),
    Let,
    In,
    Fn,
    Plus,
    Minus,
    Star,
    Slash,
    Caret,
    Eq,
    LParen,
    RParen,
    Comma,
    Semi,
    Eof,
}

#[derive(Clone, Debug)]
struct SpannedToken {
    tok: Token,
    line: usize,
    col: usize,
}

fn tokenize(src: &str) -> Result<Vec<SpannedToken>, String> {
    let bytes = src.as_bytes();
    let mut i = 0usize;
    let mut line = 1usize;
    let mut col = 1usize;
    let mut out = Vec::new();

    while i < bytes.len() {
        let b = bytes[i];
        if b == b'\n' {
            i += 1;
            line += 1;
            col = 1;
            continue;
        }
        if b.is_ascii_whitespace() {
            i += 1;
            col += 1;
            continue;
        }
        // Line comment `// ...` or `# ...`
        if (b == b'/' && i + 1 < bytes.len() && bytes[i + 1] == b'/') || b == b'#' {
            while i < bytes.len() && bytes[i] != b'\n' {
                i += 1;
            }
            continue;
        }
        // Block comment `/* ... */`
        if b == b'/' && i + 1 < bytes.len() && bytes[i + 1] == b'*' {
            let start_line = line;
            i += 2;
            col += 2;
            let mut closed = false;
            while i + 1 < bytes.len() {
                if bytes[i] == b'*' && bytes[i + 1] == b'/' {
                    i += 2;
                    col += 2;
                    closed = true;
                    break;
                }
                if bytes[i] == b'\n' {
                    line += 1;
                    col = 1;
                } else {
                    col += 1;
                }
                i += 1;
            }
            if !closed {
                return Err(format!("Unterminated block comment starting at line {start_line}"));
            }
            continue;
        }

        let start_col = col;
        if b.is_ascii_digit() || (b == b'.' && i + 1 < bytes.len() && bytes[i + 1].is_ascii_digit())
        {
            let start = i;
            while i < bytes.len() && (bytes[i].is_ascii_digit() || bytes[i] == b'.') {
                i += 1;
                col += 1;
            }
            if i < bytes.len() && (bytes[i] == b'e' || bytes[i] == b'E') {
                i += 1;
                col += 1;
                if i < bytes.len() && (bytes[i] == b'+' || bytes[i] == b'-') {
                    i += 1;
                    col += 1;
                }
                let exp_start = i;
                while i < bytes.len() && bytes[i].is_ascii_digit() {
                    i += 1;
                    col += 1;
                }
                if i == exp_start {
                    return Err(format!("Line {line}:{start_col}: malformed float exponent"));
                }
            }
            let s = &src[start..i];
            let val: f64 = s
                .parse()
                .map_err(|_| format!("Line {line}:{start_col}: invalid number '{s}'"))?;
            out.push(SpannedToken {
                tok: Token::Num(val),
                line,
                col: start_col,
            });
            continue;
        }

        if b.is_ascii_alphabetic() || b == b'_' {
            let start = i;
            while i < bytes.len() && (bytes[i].is_ascii_alphanumeric() || bytes[i] == b'_') {
                i += 1;
                col += 1;
            }
            let ident = &src[start..i];
            let tok = match ident {
                "let" => Token::Let,
                "in" => Token::In,
                "fn" => Token::Fn,
                _ => Token::Ident(ident.to_string()),
            };
            out.push(SpannedToken {
                tok,
                line,
                col: start_col,
            });
            continue;
        }

        let tok = match b {
            b'+' => Token::Plus,
            b'-' => Token::Minus,
            b'*' => Token::Star,
            b'/' => Token::Slash,
            b'^' => Token::Caret,
            b'=' => Token::Eq,
            b'(' => Token::LParen,
            b')' => Token::RParen,
            b',' => Token::Comma,
            b';' => Token::Semi,
            _ => {
                return Err(format!(
                    "Line {line}:{start_col}: unexpected character '{}'",
                    src[i..].chars().next().unwrap_or('?')
                ));
            }
        };
        i += 1;
        col += 1;
        out.push(SpannedToken {
            tok,
            line,
            col: start_col,
        });
    }

    out.push(SpannedToken {
        tok: Token::Eof,
        line,
        col,
    });
    Ok(out)
}

#[derive(Clone, Debug)]
enum SurfaceExpr {
    Num(f64),
    Var(String),
    Unary(UnaryOp, Box<SurfaceExpr>),
    Binary(BinaryOp, Box<SurfaceExpr>, Box<SurfaceExpr>),
    Let {
        name: String,
        val: Box<SurfaceExpr>,
        body: Box<SurfaceExpr>,
    },
    FnDef {
        name: String,
        params: Vec<String>,
        fn_body: Box<SurfaceExpr>,
        rest: Box<SurfaceExpr>,
    },
    Call {
        name: String,
        args: Vec<SurfaceExpr>,
        line: usize,
        col: usize,
    },
}

struct Parser {
    tokens: Vec<SpannedToken>,
    pos: usize,
}

impl Parser {
    fn peek(&self) -> &SpannedToken {
        &self.tokens[self.pos]
    }

    fn next(&mut self) -> SpannedToken {
        let t = self.tokens[self.pos].clone();
        if self.pos + 1 < self.tokens.len() {
            self.pos += 1;
        }
        t
    }

    fn expect(&mut self, expected: &Token, msg: &str) -> Result<(), String> {
        let cur = self.peek();
        if &cur.tok == expected {
            self.next();
            Ok(())
        } else {
            Err(format!(
                "Line {}:{}: expected {msg}, found {:?}",
                cur.line, cur.col, cur.tok
            ))
        }
    }

    fn expect_ident(&mut self, msg: &str) -> Result<String, String> {
        let cur = self.next();
        match cur.tok {
            Token::Ident(s) => Ok(s),
            other => Err(format!(
                "Line {}:{}: expected {msg}, found {:?}",
                cur.line, cur.col, other
            )),
        }
    }

    fn parse_program(&mut self) -> Result<SurfaceExpr, String> {
        let expr = self.parse_stmt()?;
        let cur = self.peek();
        if cur.tok != Token::Eof {
            return Err(format!(
                "Line {}:{}: unexpected trailing token {:?}",
                cur.line, cur.col, cur.tok
            ));
        }
        Ok(expr)
    }

    fn parse_stmt(&mut self) -> Result<SurfaceExpr, String> {
        match &self.peek().tok {
            Token::Let => {
                self.next();
                let name = self.expect_ident("variable name after 'let'")?;
                self.expect(&Token::Eq, "'=' after let variable")?;
                let val = self.parse_expr(0)?;
                // Accept either `in` or `;` as separator so both ML-style and Rust/GLSL-style work!
                match &self.peek().tok {
                    Token::In | Token::Semi => {
                        self.next();
                    }
                    other => {
                        let cur = self.peek();
                        return Err(format!(
                            "Line {}:{}: expected 'in' or ';' after let binding '{name}', found {other:?}",
                            cur.line, cur.col
                        ));
                    }
                }
                let body = self.parse_stmt()?;
                Ok(SurfaceExpr::Let {
                    name,
                    val: Box::new(val),
                    body: Box::new(body),
                })
            }
            Token::Fn => {
                self.next();
                let name = self.expect_ident("function name after 'fn'")?;
                self.expect(&Token::LParen, "'(' after function name")?;
                let mut params = Vec::new();
                if self.peek().tok != Token::RParen {
                    loop {
                        params.push(self.expect_ident("parameter name")?);
                        if self.peek().tok == Token::Comma {
                            self.next();
                        } else {
                            break;
                        }
                    }
                }
                self.expect(&Token::RParen, "')' after parameter list")?;
                self.expect(&Token::Eq, "'=' in function definition")?;
                let fn_body = self.parse_expr(0)?;
                match &self.peek().tok {
                    Token::Semi | Token::In => {
                        self.next();
                    }
                    other => {
                        let cur = self.peek();
                        return Err(format!(
                            "Line {}:{}: expected ';' or 'in' after fn '{name}', found {other:?}",
                            cur.line, cur.col
                        ));
                    }
                }
                let rest = self.parse_stmt()?;
                Ok(SurfaceExpr::FnDef {
                    name,
                    params,
                    fn_body: Box::new(fn_body),
                    rest: Box::new(rest),
                })
            }
            _ => self.parse_expr(0),
        }
    }

    /// Pratt parser with right-associative `^` and proper unary `-` precedence (`-x^2` == `-(x^2)`).
    fn parse_expr(&mut self, min_bp: u8) -> Result<SurfaceExpr, String> {
        let tok = self.next();
        let mut lhs = match tok.tok {
            Token::Num(v) => SurfaceExpr::Num(v),
            Token::Plus => self.parse_expr(5)?,
            Token::Minus => {
                let inner = self.parse_expr(5)?;
                SurfaceExpr::Unary(UnaryOp::Neg, Box::new(inner))
            }
            Token::LParen => {
                let inner = self.parse_stmt()?;
                self.expect(&Token::RParen, "')'")?;
                inner
            }
            Token::Let => {
                // Rewind one token so `(let a = 1 in a + x)` works inside parens or subexpressions!
                self.pos -= 1;
                self.parse_stmt()?
            }
            Token::Ident(name) => {
                if self.peek().tok == Token::LParen {
                    self.next();
                    let mut args = Vec::new();
                    if self.peek().tok != Token::RParen {
                        loop {
                            args.push(self.parse_stmt()?);
                            if self.peek().tok == Token::Comma {
                                self.next();
                            } else {
                                break;
                            }
                        }
                    }
                    self.expect(&Token::RParen, "')' after call arguments")?;
                    SurfaceExpr::Call {
                        name,
                        args,
                        line: tok.line,
                        col: tok.col,
                    }
                } else {
                    SurfaceExpr::Var(name)
                }
            }
            other => {
                return Err(format!(
                    "Line {}:{}: unexpected token {:?} in expression",
                    tok.line, tok.col, other
                ));
            }
        };

        loop {
            let (op, l_bp, r_bp) = match self.peek().tok {
                Token::Plus => (BinaryOp::Add, 1, 2),
                Token::Minus => (BinaryOp::Sub, 1, 2),
                Token::Star => (BinaryOp::Mul, 3, 4),
                Token::Slash => (BinaryOp::Div, 3, 4),
                Token::Caret => (BinaryOp::Pow, 8, 7), // right-associative, binds tighter than unary `-`
                _ => break,
            };
            if l_bp < min_bp {
                break;
            }
            self.next();
            let rhs = self.parse_expr(r_bp)?;
            lhs = SurfaceExpr::Binary(op, Box::new(lhs), Box::new(rhs));
        }

        Ok(lhs)
    }
}

#[derive(Clone)]
struct UserFn {
    params: Vec<String>,
    body: SurfaceExpr,
}

struct LowerCtx<'a> {
    pool: &'a mut ExprPool,
    fns: HashMap<String, UserFn>,
    depth: usize,
}

impl<'a> LowerCtx<'a> {
    fn lower(
        &mut self,
        expr: &SurfaceExpr,
        env: &HashMap<String, NodeId>,
    ) -> Result<NodeId, String> {
        if self.depth > 64 {
            return Err("Maximum inline function recursion/nesting depth (64) exceeded".to_string());
        }
        match expr {
            SurfaceExpr::Num(v) => Ok(self.pool.num(*v)),
            SurfaceExpr::Var(name) => {
                if let Some(&id) = env.get(name) {
                    return Ok(id);
                }
                match name.as_str() {
                    "pi" | "PI" => Ok(self.pool.num(std::f64::consts::PI)),
                    "tau" | "TAU" => Ok(self.pool.num(std::f64::consts::TAU)),
                    "e" | "E" => Ok(self.pool.num(std::f64::consts::E)),
                    _ => {
                        if let Some(vid) = VarId::from_name(name) {
                            Ok(self.pool.var(vid))
                        } else {
                            Err(format!(
                                "Unknown identifier '{name}' (built-in coords: x, y, z, t; constants: pi, tau, e)"
                            ))
                        }
                    }
                }
            }
            SurfaceExpr::Unary(op, a) => {
                let na = self.lower(a, env)?;
                if *op == UnaryOp::Neg
                    && let MathNode::Const(c) = self.pool.node(na)
                {
                    return Ok(self.pool.num(-c.val()));
                }
                Ok(self.pool.unary(*op, na))
            }
            SurfaceExpr::Binary(op, a, b) => {
                let na = self.lower(a, env)?;
                let nb = self.lower(b, env)?;
                if *op == BinaryOp::Pow
                    && let MathNode::Const(c) = self.pool.node(nb)
                {
                    let exp = c.val();
                    // Unroll small integer exponents into exact multiplications so E-Graph ring/trig identities match!
                    if (exp - exp.round()).abs() < 1e-12 && (-6.0..=8.0).contains(&exp) {
                        let k = exp.round() as i32;
                        let pos = self.pow_int(na, k.unsigned_abs());
                        return if k < 0 {
                            let one = self.pool.one();
                            Ok(self.pool.div(one, pos))
                        } else {
                            Ok(pos)
                        };
                    }
                }
                Ok(self.pool.binary(*op, na, nb))
            }
            SurfaceExpr::Let { name, val, body } => {
                let nval = self.lower(val, env)?;
                let mut next_env = env.clone();
                next_env.insert(name.clone(), nval);
                self.lower(body, &next_env)
            }
            SurfaceExpr::FnDef {
                name,
                params,
                fn_body,
                rest,
            } => {
                self.fns.insert(
                    name.clone(),
                    UserFn {
                        params: params.clone(),
                        body: (**fn_body).clone(),
                    },
                );
                self.lower(rest, env)
            }
            SurfaceExpr::Call {
                name,
                args,
                line,
                col,
            } => self.lower_call(name, args, env, *line, *col),
        }
    }

    fn pow_int(&mut self, base: NodeId, exp: u32) -> NodeId {
        match exp {
            0 => self.pool.one(),
            1 => base,
            2 => self.pool.mul(base, base),
            3 => {
                let b2 = self.pool.mul(base, base);
                self.pool.mul(b2, base)
            }
            4 => {
                let b2 = self.pool.mul(base, base);
                self.pool.mul(b2, b2)
            }
            n => {
                let half = self.pow_int(base, n / 2);
                let sq = self.pool.mul(half, half);
                if n % 2 == 1 {
                    self.pool.mul(sq, base)
                } else {
                    sq
                }
            }
        }
    }

    fn check_arity(
        name: &str,
        args: &[SurfaceExpr],
        expected: usize,
        line: usize,
        col: usize,
    ) -> Result<(), String> {
        if args.len() != expected {
            Err(format!(
                "Line {line}:{col}: '{name}' expects {expected} argument(s), got {}",
                args.len()
            ))
        } else {
            Ok(())
        }
    }

    fn lower_call(
        &mut self,
        name: &str,
        args: &[SurfaceExpr],
        env: &HashMap<String, NodeId>,
        line: usize,
        col: usize,
    ) -> Result<NodeId, String> {
        // Special form: `diff(expr, x | y | z | t)` — first-class symbolic differentiation!
        if name == "diff" {
            Self::check_arity(name, args, 2, line, col)?;
            let target_var = match &args[1] {
                SurfaceExpr::Var(vname) => VarId::from_name(vname).ok_or_else(|| {
                    format!(
                        "Line {line}:{col}: second argument of diff(expr, var) must be x, y, z, or t (got '{vname}')"
                    )
                })?,
                _ => {
                    return Err(format!(
                        "Line {line}:{col}: second argument of diff(expr, var) must be variable x, y, z, or t"
                    ));
                }
            };
            let target_expr = self.lower(&args[0], env)?;
            return Ok(self.pool.symbolic_diff(target_expr, target_var));
        }

        // User-defined inline function
        if let Some(ufn) = self.fns.get(name).cloned() {
            Self::check_arity(name, args, ufn.params.len(), line, col)?;
            let mut fn_env = HashMap::new();
            for (param, arg_expr) in ufn.params.iter().zip(args.iter()) {
                let val = self.lower(arg_expr, env)?;
                fn_env.insert(param.clone(), val);
            }
            self.depth += 1;
            let res = self.lower(&ufn.body, &fn_env);
            self.depth -= 1;
            return res;
        }

        let mut largs = Vec::with_capacity(args.len());
        for a in args {
            largs.push(self.lower(a, env)?);
        }

        match name {
            "sin" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Sin, largs[0]))
            }
            "cos" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Cos, largs[0]))
            }
            "sqrt" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Sqrt, largs[0]))
            }
            "abs" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Abs, largs[0]))
            }
            "exp" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Exp, largs[0]))
            }
            "ln" | "log" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Ln, largs[0]))
            }
            "tanh" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.unary(UnaryOp::Tanh, largs[0]))
            }
            "sq" => {
                Self::check_arity(name, args, 1, line, col)?;
                Ok(self.pool.mul(largs[0], largs[0]))
            }
            "min" => {
                Self::check_arity(name, args, 2, line, col)?;
                Ok(self.pool.binary(BinaryOp::Min, largs[0], largs[1]))
            }
            "max" => {
                Self::check_arity(name, args, 2, line, col)?;
                Ok(self.pool.binary(BinaryOp::Max, largs[0], largs[1]))
            }
            "pow" => {
                Self::check_arity(name, args, 2, line, col)?;
                Ok(self.pool.binary(BinaryOp::Pow, largs[0], largs[1]))
            }
            "length2" => {
                Self::check_arity(name, args, 2, line, col)?;
                let a2 = self.pool.mul(largs[0], largs[0]);
                let b2 = self.pool.mul(largs[1], largs[1]);
                let s = self.pool.add(a2, b2);
                Ok(self.pool.unary(UnaryOp::Sqrt, s))
            }
            "length3" => {
                Self::check_arity(name, args, 3, line, col)?;
                let a2 = self.pool.mul(largs[0], largs[0]);
                let b2 = self.pool.mul(largs[1], largs[1]);
                let c2 = self.pool.mul(largs[2], largs[2]);
                let s1 = self.pool.add(a2, b2);
                let s2 = self.pool.add(s1, c2);
                Ok(self.pool.unary(UnaryOp::Sqrt, s2))
            }
            "mix" | "lerp" => {
                Self::check_arity(name, args, 3, line, col)?;
                let diff = self.pool.sub(largs[1], largs[0]);
                let scaled = self.pool.mul(diff, largs[2]);
                Ok(self.pool.add(largs[0], scaled))
            }
            "clamp" => {
                Self::check_arity(name, args, 3, line, col)?;
                let hi = self.pool.binary(BinaryOp::Max, largs[0], largs[1]);
                Ok(self.pool.binary(BinaryOp::Min, hi, largs[2]))
            }
            "smin" => {
                // Quilez C^1 polynomial smooth minimum:
                // h = max(k - abs(a - b), 0.0) / k
                // min(a, b) - h * h * k * 0.25
                Self::check_arity(name, args, 3, line, col)?;
                let (a, b, k) = (largs[0], largs[1], largs[2]);
                let eps = self.pool.num(1e-9);
                let safe_k = self.pool.binary(BinaryOp::Max, k, eps);
                let diff = self.pool.sub(a, b);
                let adiff = self.pool.unary(UnaryOp::Abs, diff);
                let k_sub = self.pool.sub(safe_k, adiff);
                let zero = self.pool.zero();
                let num = self.pool.binary(BinaryOp::Max, k_sub, zero);
                let h = self.pool.div(num, safe_k);
                let h2 = self.pool.mul(h, h);
                let q = self.pool.num(0.25);
                let kq = self.pool.mul(safe_k, q);
                let blend = self.pool.mul(h2, kq);
                let base = self.pool.binary(BinaryOp::Min, a, b);
                Ok(self.pool.sub(base, blend))
            }
            "smax" => {
                // Smooth maximum: max(a, b) + h * h * k * 0.25
                Self::check_arity(name, args, 3, line, col)?;
                let (a, b, k) = (largs[0], largs[1], largs[2]);
                let eps = self.pool.num(1e-9);
                let safe_k = self.pool.binary(BinaryOp::Max, k, eps);
                let diff = self.pool.sub(a, b);
                let adiff = self.pool.unary(UnaryOp::Abs, diff);
                let k_sub = self.pool.sub(safe_k, adiff);
                let zero = self.pool.zero();
                let num = self.pool.binary(BinaryOp::Max, k_sub, zero);
                let h = self.pool.div(num, safe_k);
                let h2 = self.pool.mul(h, h);
                let q = self.pool.num(0.25);
                let kq = self.pool.mul(safe_k, q);
                let blend = self.pool.mul(h2, kq);
                let base = self.pool.binary(BinaryOp::Max, a, b);
                Ok(self.pool.add(base, blend))
            }
            "select_neg" => {
                Self::check_arity(name, args, 3, line, col)?;
                Ok(self.pool.select_neg(largs[0], largs[1], largs[2]))
            }
            _ => Err(format!("Line {line}:{col}: unknown function '{name}'")),
        }
    }
}

/// Parses Morpho DSL source code into a hash-consed `ExprPool` DAG and returns `(pool, root_id)`.
pub fn parse_to_dag(src: &str) -> Result<(ExprPool, NodeId), String> {
    let tokens = tokenize(src)?;
    let mut parser = Parser { tokens, pos: 0 };
    let surface = parser.parse_program()?;
    let mut pool = ExprPool::new();
    let mut ctx = LowerCtx {
        pool: &mut pool,
        fns: HashMap::new(),
        depth: 0,
    };
    let root = ctx.lower(&surface, &HashMap::new())?;
    Ok((pool, root))
}
