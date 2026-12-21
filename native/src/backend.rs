use std::fs::{self, OpenOptions};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpStream, ToSocketAddrs};
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::str::FromStr;
use std::sync::Mutex;
use std::thread;
use std::time::Duration;

use tauri::path::BaseDirectory;
use tauri::{AppHandle, Emitter, Manager};

pub struct BackendProcess(pub Mutex<Option<Child>>);

const BACKEND_NAME: &str = "comfyops-mcp-backend.exe";
// The installed app's own port (comfyops-mcp-native in WEBAPP_PORTS.md), so it
// runs beside the dev stack on 11087. Baked into the frontend build and the CSP too.
const BACKEND_PORT: u16 = 11272;
const BACKEND_TAG: &str = "comfyops-mcp-backend-x86_64-pc-windows-msvc.exe";
const ENV_PORT: &str = "PORT";
const ENV_HOST: &str = "HOST";
const ENV_TAURI: &str = "COMFYOPS_MCP_TAURI";
const HEALTH_PATH: &str = "/api/health";

#[cfg(windows)]
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

/// A command that never flashes a console window.
fn hidden(program: &str) -> Command {
    let mut command = Command::new(program);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    command
}

fn dev_backend_path() -> Option<PathBuf> {
    if !cfg!(debug_assertions) {
        return None;
    }
    let path = PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("binaries")
        .join(BACKEND_TAG);
    path.exists().then_some(path)
}

fn log_line(app: &AppHandle, message: &str) {
    eprintln!("[backend] {message}");
    if let Ok(dir) = app.path().app_log_dir() {
        let _ = fs::create_dir_all(&dir);
        let log_path = dir.join("backend-spawn.log");
        if let Ok(mut file) = OpenOptions::new().create(true).append(true).open(log_path) {
            let _ = writeln!(file, "{message}");
        }
    }
}

/// `resources/` first. A flat copy next to the exe is never trusted: an orphan
/// from an older install would shadow every later build.
fn resolve_bundled_backend(app: &AppHandle) -> Result<PathBuf, String> {
    let mut tried = Vec::new();

    let resources_path = format!("resources/{BACKEND_NAME}");
    if let Ok(path) = app.path().resolve(&resources_path, BaseDirectory::Resource) {
        tried.push(path.display().to_string());
        if path.exists() {
            return Ok(path);
        }
    }

    if let Ok(dir) = app.path().executable_dir() {
        let path = dir.join("resources").join(BACKEND_NAME);
        tried.push(path.display().to_string());
        if path.exists() {
            return Ok(path);
        }
    }

    Err(format!(
        "bundled backend missing from resources (tried: {})",
        tried.join("; ")
    ))
}

fn install_dir_from_backend(path: &PathBuf) -> PathBuf {
    if let Some(parent) = path.parent() {
        if parent
            .file_name()
            .is_some_and(|name| name.eq_ignore_ascii_case("resources"))
        {
            if let Some(install_dir) = parent.parent() {
                return install_dir.to_path_buf();
            }
        }
        return parent.to_path_buf();
    }
    PathBuf::from(".")
}

fn materialize_backend(app: &AppHandle) -> Result<PathBuf, String> {
    if let Some(dev_path) = dev_backend_path() {
        log_line(app, &format!("using dev backend: {}", dev_path.display()));
        return Ok(dev_path);
    }

    let bundled = resolve_bundled_backend(app)?;
    // Command::spawn rejects the \\?\ extended-length form.
    let text = bundled.display().to_string();
    let bundled = PathBuf::from(text.strip_prefix(r"\\?\").unwrap_or(&text));
    log_line(app, &format!("using bundled backend: {}", bundled.display()));
    Ok(bundled)
}

/// True if the backend at 127.0.0.1:port answers HEALTH_PATH with HTTP 200:
/// healthy, not just "something is bound to this port".
fn port_holder_is_responsive(port: u16) -> bool {
    let addr = match ("127.0.0.1", port).to_socket_addrs() {
        Ok(mut addrs) => match addrs.next() {
            Some(addr) => addr,
            None => return false,
        },
        Err(_) => return false,
    };
    let mut stream = match TcpStream::connect_timeout(&addr, Duration::from_millis(500)) {
        Ok(s) => s,
        Err(_) => return false,
    };
    let _ = stream.set_read_timeout(Some(Duration::from_millis(3000)));
    let _ = stream.set_write_timeout(Some(Duration::from_millis(500)));
    let request =
        format!("GET {HEALTH_PATH} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n");
    if stream.write_all(request.as_bytes()).is_err() {
        return false;
    }
    let mut buf = [0u8; 64];
    let n = match stream.read(&mut buf) {
        Ok(n) if n > 0 => n,
        _ => return false,
    };
    String::from_utf8_lossy(&buf[..n]).split_whitespace().nth(1) == Some("200")
}

/// Image-scoped kill, then poll until the port is free.
///
/// Only `comfyops-mcp-backend` and OTHER `comfyops-mcp-native` instances are
/// killed. Never a blind kill of whatever PID owns the port (that once killed
/// Docker Desktop), and never this process itself: this runs inside
/// comfyops-mcp-native, so a plain name kill would end the app at launch.
fn free_port(port: u16) -> bool {
    #[cfg(windows)]
    {
        let self_pid = std::process::id();
        let img_kill = format!(
            "taskkill /F /IM comfyops-mcp-backend.exe /T 2>$null | Out-Null; \
             Get-Process -Name 'comfyops-mcp-native' -ErrorAction SilentlyContinue \
             | Where-Object {{ $_.Id -ne {self_pid} }} \
             | ForEach-Object {{ taskkill /F /PID $_.Id /T 2>$null | Out-Null }}"
        );
        let poll_script = format!(
            "if (Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue) {{ 1 }} else {{ 0 }}"
        );
        let occupied = || {
            hidden("powershell.exe")
                .args(["-NoProfile", "-Command", &poll_script])
                .stdout(Stdio::piped())
                .stderr(Stdio::null())
                .output()
                .ok()
                .and_then(|o| String::from_utf8(o.stdout).ok())
                .and_then(|s| s.trim().parse::<u32>().ok())
                .unwrap_or(1)
                != 0
        };
        if !occupied() {
            return true;
        }
        for i in 0..60 {
            if i % 10 == 0 {
                let _ = hidden("powershell.exe")
                    .args(["-NoProfile", "-Command", &img_kill])
                    .stdout(Stdio::null())
                    .stderr(Stdio::null())
                    .status();
            }
            if !occupied() {
                return true;
            }
            thread::sleep(Duration::from_secs(1));
        }
        false
    }
    #[cfg(not(windows))]
    {
        let _ = port;
        true
    }
}

/// Stops the backend this app started. The backend is a PyInstaller onefile
/// exe: a bootloader plus the real server as its child, so `Child::kill` alone
/// would leave the server running and holding the port.
pub fn stop_managed_child(state: &BackendProcess) {
    let taken = match state.0.lock() {
        Ok(mut guard) => guard.take(),
        Err(_) => None,
    };
    if let Some(mut child) = taken {
        #[cfg(windows)]
        {
            let _ = hidden("taskkill.exe")
                .args(["/F", "/T", "/PID", &child.id().to_string()])
                .stdout(Stdio::null())
                .stderr(Stdio::null())
                .status();
        }
        let _ = child.kill();
        let _ = child.wait();
    }
}

pub fn spawn_backend(app: AppHandle, state: &BackendProcess) -> Result<String, String> {
    stop_managed_child(state);

    // A healthy backend already on the port (this app running twice) is used
    // as it is. state stays None, so exit does not kill what we did not start.
    if port_holder_is_responsive(BACKEND_PORT) {
        log_line(
            &app,
            &format!("port {BACKEND_PORT} already serving and healthy - attaching"),
        );
        let _ = app.emit("backend-status", "ready");
        return Ok(format!("Attached to existing backend on port {BACKEND_PORT}"));
    }

    if !free_port(BACKEND_PORT) {
        let msg = format!(
            "Port {BACKEND_PORT} is held by another program and could not be freed"
        );
        log_line(&app, &msg);
        return Err(msg);
    }

    let backend_path = materialize_backend(&app)?;
    let workdir = install_dir_from_backend(&backend_path);

    log_line(
        &app,
        &format!(
            "spawning {} (cwd {}) on port {BACKEND_PORT}",
            backend_path.display(),
            workdir.display()
        ),
    );

    let mut command = Command::new(&backend_path);
    command
        .current_dir(&workdir)
        .env(ENV_PORT, BACKEND_PORT.to_string())
        .env(ENV_HOST, "127.0.0.1")
        .env(ENV_TAURI, "1")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(CREATE_NO_WINDOW);
    }

    let mut child = command
        .spawn()
        .map_err(|e| format!("Failed to spawn {}: {e}", backend_path.display()))?;

    // Both pipes are drained for the life of the child: an undrained pipe
    // fills after a few KB and the backend then blocks on write.
    let stdout = child.stdout.take();
    let stderr = child.stderr.take();
    if let Ok(mut guard) = state.0.lock() {
        guard.replace(child);
    }

    if let Some(out) = stdout {
        let app_handle = app.clone();
        thread::spawn(move || watch_backend_stream(out, app_handle));
    }
    if let Some(err) = stderr {
        let app_handle = app.clone();
        thread::spawn(move || watch_backend_stream(err, app_handle));
    }

    let addr = SocketAddr::from_str(&format!("127.0.0.1:{BACKEND_PORT}")).unwrap();
    let app_health = app.clone();
    thread::spawn(move || {
        for attempt in 0..60 {
            thread::sleep(Duration::from_secs(2));
            if TcpStream::connect_timeout(&addr, Duration::from_secs(2)).is_ok()
                && port_holder_is_responsive(BACKEND_PORT)
            {
                log_line(
                    &app_health,
                    &format!(
                        "Backend health check PASSED on port {BACKEND_PORT} (attempt {})",
                        attempt + 1
                    ),
                );
                let _ = app_health.emit("backend-status", "ready");
                return;
            }
        }
        log_line(
            &app_health,
            &format!("Backend health check FAILED - no answer on port {BACKEND_PORT} after 120 s"),
        );
        let _ = app_health.emit("backend-status", "error: backend not reachable");
    });

    Ok(format!("Backend starting on port {BACKEND_PORT}"))
}

fn watch_backend_stream<R: Read + Send + 'static>(stream: R, app: AppHandle) {
    let mut reader = BufReader::new(stream);
    let mut buf = Vec::new();
    // Bytes, not lines(): one non-UTF-8 line must not end the draining.
    loop {
        buf.clear();
        match reader.read_until(b'\n', &mut buf) {
            Ok(0) | Err(_) => break,
            Ok(_) => {
                let line = String::from_utf8_lossy(&buf);
                let line = line.trim_end();
                // Startup and errors are worth keeping; per-request access lines are not.
                if !line.is_empty() && !line.contains("\" 200 ") {
                    log_line(&app, line);
                }
            }
        }
    }
}
