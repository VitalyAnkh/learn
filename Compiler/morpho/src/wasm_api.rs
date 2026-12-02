use std::sync::Mutex;

use crate::compile_pipeline;

pub fn json_escape(s: &str) -> String {
    let mut out = String::with_capacity(s.len() + 16);
    out.push('"');
    for ch in s.chars() {
        match ch {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if (c as u32) < 0x20 => {
                out.push_str(&format!("\\u{:04x}", c as u32));
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

struct WasmState {
    json_buf: Vec<u8>,
    kernel_buf: Vec<u8>,
}

static STATE: Mutex<WasmState> = Mutex::new(WasmState {
    json_buf: Vec::new(),
    kernel_buf: Vec::new(),
});

#[unsafe(no_mangle)]
pub extern "C" fn wasm_alloc(len: usize) -> *mut u8 {
    if len == 0 {
        return core::ptr::NonNull::<u8>::dangling().as_ptr();
    }
    let mut buf = Vec::<u8>::with_capacity(len);
    let ptr = buf.as_mut_ptr();
    core::mem::forget(buf);
    ptr
}

/// # Safety
/// `ptr` and `len` must match a prior `wasm_alloc(len)` call.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn wasm_dealloc(ptr: *mut u8, len: usize) {
    if len > 0 && !ptr.is_null() {
        unsafe {
            drop(Vec::from_raw_parts(ptr, 0, len));
        }
    }
}

/// # Safety
/// `[src_ptr .. src_ptr + src_len)` must be valid readable UTF-8 bytes in WASM linear memory.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn wasm_compile(
    src_ptr: *const u8,
    src_len: usize,
    enable_egraph: u32,
) -> u32 {
    let bytes = if src_len == 0 {
        &[][..]
    } else {
        unsafe { core::slice::from_raw_parts(src_ptr, src_len) }
    };
    let src = match core::str::from_utf8(bytes) {
        Ok(s) => s,
        Err(e) => {
            let err_json = format!(
                "{{\"ok\":false,\"error\":{}}}",
                json_escape(&format!("Invalid UTF-8 source: {e}"))
            );
            let mut guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
            guard.json_buf = err_json.into_bytes();
            guard.kernel_buf.clear();
            return 1;
        }
    };

    match compile_pipeline(src, enable_egraph != 0) {
        Ok(bundle) => {
            let json = bundle.to_json_report();
            let mut guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
            guard.json_buf = json.into_bytes();
            guard.kernel_buf = bundle.wasm_binary;
            0
        }
        Err(err) => {
            let err_json = format!("{{\"ok\":false,\"error\":{}}}", json_escape(&err));
            let mut guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
            guard.json_buf = err_json.into_bytes();
            guard.kernel_buf.clear();
            1
        }
    }
}

#[unsafe(no_mangle)]
pub extern "C" fn wasm_result_json_ptr() -> *const u8 {
    let guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
    guard.json_buf.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn wasm_result_json_len() -> usize {
    let guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
    guard.json_buf.len()
}

#[unsafe(no_mangle)]
pub extern "C" fn wasm_kernel_bytes_ptr() -> *const u8 {
    let guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
    guard.kernel_buf.as_ptr()
}

#[unsafe(no_mangle)]
pub extern "C" fn wasm_kernel_bytes_len() -> usize {
    let guard = STATE.lock().unwrap_or_else(|p| p.into_inner());
    guard.kernel_buf.len()
}
