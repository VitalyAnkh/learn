use crate::ast::{BinaryOp, UnaryOp};
use crate::ssa::{SsaOp, SsaProgram, VReg};

fn push_leb_u32(mut val: u32, out: &mut Vec<u8>) {
    loop {
        let mut byte = (val & 0x7F) as u8;
        val >>= 7;
        if val != 0 {
            byte |= 0x80;
        }
        out.push(byte);
        if val == 0 {
            break;
        }
    }
}

fn push_leb_i32(mut val: i32, out: &mut Vec<u8>) {
    loop {
        let byte = (val & 0x7F) as u8;
        val >>= 7;
        let done = (val == 0 && (byte & 0x40) == 0) || (val == -1 && (byte & 0x40) != 0);
        if done {
            out.push(byte);
            break;
        } else {
            out.push(byte | 0x80);
        }
    }
}

fn push_str(s: &str, out: &mut Vec<u8>) {
    push_leb_u32(s.len() as u32, out);
    out.extend_from_slice(s.as_bytes());
}

fn push_section(id: u8, payload: &[u8], out: &mut Vec<u8>) {
    out.push(id);
    push_leb_u32(payload.len() as u32, out);
    out.extend_from_slice(payload);
}

fn emit_local_get(idx: u32, code: &mut Vec<u8>) {
    code.push(0x20);
    push_leb_u32(idx, code);
}

fn emit_local_set(idx: u32, code: &mut Vec<u8>) {
    code.push(0x21);
    push_leb_u32(idx, code);
}

fn emit_f64_const(val: f64, code: &mut Vec<u8>) {
    code.push(0x44);
    code.extend_from_slice(&val.to_le_bytes());
}

fn emit_call(func_idx: u32, code: &mut Vec<u8>) {
    code.push(0x10);
    push_leb_u32(func_idx, code);
}

fn emit_ssa_inst(v: VReg, op: SsaOp, code: &mut Vec<u8>) {
    let dst = 4 + (v as u32);
    let reg = |r: VReg| -> u32 { 4 + (r as u32) };

    match op {
        SsaOp::Param(vid) => {
            emit_local_get(vid.index() as u32, code);
            emit_local_set(dst, code);
        }
        SsaOp::Const(c) => {
            emit_f64_const(c.val(), code);
            emit_local_set(dst, code);
        }
        SsaOp::Unary(uop, a) => {
            match uop {
                UnaryOp::Neg => {
                    emit_local_get(reg(a), code);
                    code.push(0x9A); // f64.neg
                }
                UnaryOp::Abs => {
                    emit_local_get(reg(a), code);
                    code.push(0x99); // f64.abs
                }
                UnaryOp::Sqrt => {
                    emit_local_get(reg(a), code);
                    emit_f64_const(0.0, code);
                    code.push(0xA5); // f64.max
                    code.push(0x9F); // f64.sqrt
                }
                UnaryOp::Sin => {
                    emit_local_get(reg(a), code);
                    emit_call(0, code);
                }
                UnaryOp::Cos => {
                    emit_local_get(reg(a), code);
                    emit_call(1, code);
                }
                UnaryOp::Exp => {
                    emit_local_get(reg(a), code);
                    emit_call(2, code);
                }
                UnaryOp::Ln => {
                    emit_local_get(reg(a), code);
                    emit_f64_const(1e-18, code);
                    code.push(0xA5); // f64.max
                    emit_call(3, code);
                }
                UnaryOp::Tanh => {
                    emit_local_get(reg(a), code);
                    emit_call(4, code);
                }
            }
            emit_local_set(dst, code);
        }
        SsaOp::Binary(bop, a, b) => {
            emit_local_get(reg(a), code);
            emit_local_get(reg(b), code);
            match bop {
                BinaryOp::Add => code.push(0xA0),
                BinaryOp::Sub => code.push(0xA1),
                BinaryOp::Mul => code.push(0xA2),
                BinaryOp::Div => code.push(0xA3),
                BinaryOp::Min => code.push(0xA4),
                BinaryOp::Max => code.push(0xA5),
                BinaryOp::Pow => emit_call(5, code),
            }
            emit_local_set(dst, code);
        }
        SsaOp::Fmadd { a, b, addend } => {
            emit_local_get(reg(a), code);
            emit_local_get(reg(b), code);
            code.push(0xA2); // f64.mul
            emit_local_get(reg(addend), code);
            code.push(0xA0); // f64.add
            emit_local_set(dst, code);
        }
        SsaOp::Fmsub { a, b, minuend } => {
            emit_local_get(reg(minuend), code);
            emit_local_get(reg(a), code);
            emit_local_get(reg(b), code);
            code.push(0xA2); // f64.mul
            code.push(0xA1); // f64.sub
            emit_local_set(dst, code);
        }
        SsaOp::SelectNeg {
            cond,
            if_neg,
            if_nonneg,
        } => {
            // WASM `select`: [val1, val2, cond_i32] -> val1 if cond_i32 != 0 else val2
            emit_local_get(reg(if_neg), code);
            emit_local_get(reg(if_nonneg), code);
            emit_local_get(reg(cond), code);
            emit_f64_const(0.0, code);
            code.push(0x63); // f64.lt
            code.push(0x1B); // select
            emit_local_set(dst, code);
        }
    }
}

/// Emits a complete, valid WebAssembly binary module (`\0asm\x01\0\0\0`) from `SsaProgram`.
/// Exports:
/// - `memory` (1 page = 64 KiB; `eval_grad` stores `[f, gx, gy, gz]` as `f64` at byte offsets `0, 8, 16, 24`)
/// - `eval_val(x: f64, y: f64, z: f64, t: f64) -> f64` (DCE-sliced primal value fast path)
/// - `eval_grad(x: f64, y: f64, z: f64, t: f64) -> f64` (computes `[f, gx, gy, gz]` + returns `f`)
pub fn emit_wasm_binary(prog: &SsaProgram) -> Vec<u8> {
    let mut wasm = Vec::with_capacity(256 + prog.insts.len() * 12);
    // Magic `\0asm` + Version `1`
    wasm.extend_from_slice(&[0x00, 0x61, 0x73, 0x6D, 0x01, 0x00, 0x00, 0x00]);

    // Section 1: Type Section
    // 0: (f64) -> f64
    // 1: (f64, f64) -> f64
    // 2: (f64, f64, f64, f64) -> f64
    let mut types = Vec::new();
    push_leb_u32(3, &mut types);
    types.extend_from_slice(&[0x60, 0x01, 0x7C, 0x01, 0x7C]);
    types.extend_from_slice(&[0x60, 0x02, 0x7C, 0x7C, 0x01, 0x7C]);
    types.extend_from_slice(&[0x60, 0x04, 0x7C, 0x7C, 0x7C, 0x7C, 0x01, 0x7C]);
    push_section(1, &types, &mut wasm);

    // Section 2: Import Section (`math.sin`, `cos`, `exp`, `ln`, `tanh`, `pow` => func indices 0..5)
    let mut imports = Vec::new();
    let import_specs: [(&str, u32); 6] = [
        ("sin", 0),
        ("cos", 0),
        ("exp", 0),
        ("ln", 0),
        ("tanh", 0),
        ("pow", 1),
    ];
    push_leb_u32(import_specs.len() as u32, &mut imports);
    for (name, ty_idx) in import_specs {
        push_str("math", &mut imports);
        push_str(name, &mut imports);
        imports.push(0x00); // func import
        push_leb_u32(ty_idx, &mut imports);
    }
    push_section(2, &imports, &mut wasm);

    // Section 3: Function Section (func 6 = `eval_val`, func 7 = `eval_grad`, both type 2)
    let mut funcs = Vec::new();
    push_leb_u32(2, &mut funcs);
    push_leb_u32(2, &mut funcs);
    push_leb_u32(2, &mut funcs);
    push_section(3, &funcs, &mut wasm);

    // Section 5: Memory Section (1 memory, min 1 page)
    push_section(5, &[0x01, 0x00, 0x01], &mut wasm);

    // Section 7: Export Section
    let mut exports = Vec::new();
    push_leb_u32(3, &mut exports);
    push_str("memory", &mut exports);
    exports.extend_from_slice(&[0x02, 0x00]);
    push_str("eval_val", &mut exports);
    exports.extend_from_slice(&[0x00, 0x06]);
    push_str("eval_grad", &mut exports);
    exports.extend_from_slice(&[0x00, 0x07]);
    push_section(7, &exports, &mut wasm);

    // Section 10: Code Section
    let num_locals = prog.insts.len() as u32;

    // Body 0: `eval_val` (sliced to primal value instructions only!)
    let mut body_val = Vec::new();
    push_leb_u32(1, &mut body_val); // 1 local declaration group
    push_leb_u32(num_locals, &mut body_val);
    body_val.push(0x7C); // f64
    for (v, op) in prog.slice_value_only() {
        emit_ssa_inst(v, op, &mut body_val);
    }
    emit_local_get(4 + (prog.outputs[0] as u32), &mut body_val);
    body_val.push(0x0B); // end

    // Body 1: `eval_grad` (computes all 4 outputs, writes `[f, gx, gy, gz]` to linear memory `0..32`, returns `f`)
    let mut body_grad = Vec::new();
    push_leb_u32(1, &mut body_grad);
    push_leb_u32(num_locals, &mut body_grad);
    body_grad.push(0x7C); // f64
    for (v, &op) in prog.insts.iter().enumerate() {
        emit_ssa_inst(v, op, &mut body_grad);
    }
    for (k, &out_v) in prog.outputs.iter().enumerate() {
        body_grad.push(0x41); // i32.const 0
        push_leb_i32(0, &mut body_grad);
        emit_local_get(4 + (out_v as u32), &mut body_grad);
        body_grad.push(0x39); // f64.store
        push_leb_u32(3, &mut body_grad); // align = 2^3 = 8 bytes
        push_leb_u32((k * 8) as u32, &mut body_grad); // static offset 0, 8, 16, 24
    }
    emit_local_get(4 + (prog.outputs[0] as u32), &mut body_grad);
    body_grad.push(0x0B); // end

    let mut code_sec = Vec::new();
    push_leb_u32(2, &mut code_sec);
    push_leb_u32(body_val.len() as u32, &mut code_sec);
    code_sec.extend_from_slice(&body_val);
    push_leb_u32(body_grad.len() as u32, &mut code_sec);
    code_sec.extend_from_slice(&body_grad);
    push_section(10, &code_sec, &mut wasm);

    wasm
}
