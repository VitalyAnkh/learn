use std::fs;
use std::io::{Read, Write};
use std::net::TcpListener;
use std::path::Path;

pub fn serve_studio(web_dir: &Path, port: u16) -> Result<(), String> {
    let addr = format!("127.0.0.1:{port}");
    let listener = TcpListener::bind(&addr)
        .map_err(|e| format!("Failed to bind HTTP server on {addr}: {e}"))?;

    println!("================================================================");
    println!("  MORPHO Interactive Compiler & 3D Raymarching Studio");
    println!("  Serving directory : {}", web_dir.display());
    println!("  Studio URL        : http://{addr}/");
    println!("  Press Ctrl+C to stop.");
    println!("================================================================");

    for stream_res in listener.incoming() {
        let Ok(mut stream) = stream_res else {
            continue;
        };
        let mut req_buf = [0u8; 4096];
        let Ok(n) = stream.read(&mut req_buf) else {
            continue;
        };
        if n == 0 {
            continue;
        }
        let req_line = String::from_utf8_lossy(&req_buf[..n]);
        let path_part = req_line
            .lines()
            .next()
            .and_then(|l| l.split_whitespace().nth(1))
            .unwrap_or("/");
        let clean_path = path_part.split('?').next().unwrap_or("/");

        if clean_path == "/api/health" {
            let body = b"{\"status\":\"ok\",\"engine\":\"morpho\"}";
            let _ = write_http(&mut stream, "200 OK", "application/json", body);
            continue;
        }

        let rel = match clean_path {
            "/" | "/index.html" => "index.html",
            "/morpho_wasm.wasm" => "morpho_wasm.wasm",
            other => other.trim_start_matches('/'),
        };

        if rel.contains("..") {
            let _ = write_http(&mut stream, "403 Forbidden", "text/plain", b"Forbidden");
            continue;
        }

        let full_path = web_dir.join(rel);
        match fs::read(&full_path) {
            Ok(bytes) => {
                let mime = if rel.ends_with(".html") {
                    "text/html; charset=utf-8"
                } else if rel.ends_with(".wasm") {
                    "application/wasm"
                } else if rel.ends_with(".js") {
                    "application/javascript; charset=utf-8"
                } else if rel.ends_with(".css") {
                    "text/css; charset=utf-8"
                } else {
                    "application/octet-stream"
                };
                let _ = write_http(&mut stream, "200 OK", mime, &bytes);
            }
            Err(_) => {
                let msg = format!("Not found: {rel}");
                let _ = write_http(&mut stream, "404 Not Found", "text/plain", msg.as_bytes());
            }
        }
    }

    Ok(())
}

fn write_http(
    stream: &mut impl Write,
    status: &str,
    content_type: &str,
    body: &[u8],
) -> std::io::Result<()> {
    write!(
        stream,
        "HTTP/1.1 {status}\r\nContent-Type: {content_type}\r\nContent-Length: {}\r\nCache-Control: no-cache\r\nConnection: close\r\n\r\n",
        body.len()
    )?;
    stream.write_all(body)?;
    stream.flush()
}
