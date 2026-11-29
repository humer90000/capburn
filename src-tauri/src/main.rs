#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::io::{BufRead, BufReader, Read};
use tauri::Manager;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{mpsc, Mutex};
use std::time::{Duration, Instant};

struct Worker(Mutex<Option<Child>>);

impl Drop for Worker {
    fn drop(&mut self) {
        if let Ok(mut slot) = self.0.lock() {
            if let Some(child) = slot.as_mut() {
                let _ = child.kill();
            }
        }
    }
}

fn has_backend(dir: &Path) -> bool {
    dir.join("backend").join("desktop_main.py").is_file()
}

fn project_root() -> PathBuf {
    let mut starts = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            starts.push(dir.join("resources"));
            starts.push(dir.to_path_buf());
        }
    }
    if let Ok(cwd) = std::env::current_dir() {
        starts.push(cwd);
    }
    for start in starts {
        let mut dir = start;
        for _ in 0..6 {
            if has_backend(&dir) {
                return dir;
            }
            if !dir.pop() {
                break;
            }
        }
    }
    PathBuf::from(".")
}

fn data_dir() -> PathBuf {
    let base = std::env::var("APPDATA").unwrap_or_else(|_| ".".into());
    let dir = PathBuf::from(base).join("capburn");
    let _ = std::fs::create_dir_all(&dir);
    dir
}

fn first_file(paths: &[PathBuf]) -> Option<PathBuf> {
    paths.iter().find(|p| p.is_file()).cloned()
}

fn python_cmd(root: &Path) -> Command {
    let mut cmd = if let Ok(given) = std::env::var("CAPBURN_PYTHON") {
        Command::new(given)
    } else if let Some(bundled) = first_file(&[
        root.join("python").join("python.exe"),
        root.join("resources").join("python").join("python.exe"),
    ]) {
        Command::new(bundled)
    } else {
        let mut py = Command::new("py");
        py.arg("-3");
        py
    };
    cmd.arg("-m").arg("backend.desktop_main");
    cmd
}

fn start_worker(root: &Path) -> Result<(Child, u16), String> {
    let mut cmd = python_cmd(root);
    cmd.current_dir(root);
    cmd.env("PYTHONPATH", root);
    cmd.env("PYTHONUTF8", "1");
    cmd.env("PYTHONIOENCODING", "utf-8");
    let data = data_dir();
    cmd.env("CAPBURN_DATA", &data);
    if let Some(ff) = first_file(&[
        root.join("ffmpeg").join("ffmpeg.exe"),
        root.join("resources").join("ffmpeg").join("ffmpeg.exe"),
    ]) {
        cmd.env("CAPBURN_FFMPEG", ff);
    }
    if let Some(page) = [
        root.join("page"),
        root.join("frontend").join("dist"),
        root.join("resources").join("page"),
    ]
    .into_iter()
    .find(|p| p.join("index.html").is_file())
    {
        cmd.env("CAPBURN_PAGE", page);
    }
    let log = std::fs::File::create(data.join("window.log")).ok();
    cmd.stdin(Stdio::null());
    cmd.stdout(Stdio::piped());
    cmd.stderr(match log {
        Some(f) => Stdio::from(f),
        None => Stdio::null(),
    });
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x08000000);
    }

    let mut child = cmd.spawn().map_err(|err| format!("could not start python: {err}"))?;
    let stdout = child.stdout.take().ok_or("no pipe from python")?;
    let port = read_port(stdout)?;
    wait_until_up(&mut child, port)?;
    let _ = std::fs::write(data.join("port.txt"), port.to_string());
    Ok((child, port))
}

fn read_port(stdout: impl Read + Send + 'static) -> Result<u16, String> {
    let (tx, rx) = mpsc::channel();
    std::thread::spawn(move || {
        let mut reader = BufReader::new(stdout);
        let mut line = String::new();
        loop {
            line.clear();
            match reader.read_line(&mut line) {
                Ok(0) => {
                    let _ = tx.send(None);
                    break;
                }
                Ok(_) => {
                    if let Some(rest) = line.trim().strip_prefix("PORT=") {
                        if let Ok(port) = rest.parse::<u16>() {
                            let _ = tx.send(Some(port));
                            let mut sink = Vec::new();
                            let _ = reader.read_to_end(&mut sink);
                            break;
                        }
                    }
                }
                Err(_) => {
                    let _ = tx.send(None);
                    break;
                }
            }
        }
    });
    match rx.recv_timeout(Duration::from_secs(25)) {
        Ok(Some(port)) => Ok(port),
        Ok(None) => Err("worker stopped before it said which port".into()),
        Err(_) => Err("worker did not say which port".into()),
    }
}

fn wait_until_up(child: &mut Child, port: u16) -> Result<(), String> {
    let start = Instant::now();
    let addr = std::net::SocketAddr::from(([127, 0, 0, 1], port));
    while start.elapsed() < Duration::from_secs(15) {
        if child.try_wait().ok().flatten().is_some() {
            return Err("worker exited before the page was up".into());
        }
        if std::net::TcpStream::connect_timeout(&addr, Duration::from_millis(200)).is_ok() {
            return Ok(());
        }
        std::thread::sleep(Duration::from_millis(40));
    }
    Err("worker did not open the port".into())
}

fn js_quote(value: &str) -> String {
    let mut out = String::from("\"");
    for c in value.chars() {
        match c {
            '\\' | '"' => {
                out.push('\\');
                out.push(c);
            }
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn place_in_work_area(window: &tauri::WebviewWindow) {
    let monitor = match window.current_monitor() {
        Ok(Some(monitor)) => monitor,
        _ => match window.primary_monitor() {
            Ok(Some(monitor)) => monitor,
            _ => return,
        },
    };
    let area = monitor.work_area();
    let scale = match window.scale_factor() {
        Ok(scale) if scale > 0.0 => scale,
        _ => 1.0,
    };
    // keep a margin so the frame stays inside the work area, not under the taskbar
    let max_w = (area.size.width as f64 / scale) - 24.0;
    let max_h = (area.size.height as f64 / scale) - 40.0;
    let width = 560.0_f64.min(max_w).max(420.0);
    let height = 700.0_f64.min(max_h).max(520.0);
    let _ = window.set_size(tauri::LogicalSize::new(width, height));
    let size = match window.outer_size() {
        Ok(size) => size,
        Err(_) => return,
    };
    let mut x = area.position.x + (area.size.width as i32 - size.width as i32) / 2;
    let mut y = area.position.y + (area.size.height as i32 - size.height as i32) / 2;
    let min_x = area.position.x;
    let min_y = area.position.y;
    let max_x = area.position.x + area.size.width as i32 - size.width as i32;
    let max_y = area.position.y + area.size.height as i32 - size.height as i32;
    if x < min_x {
        x = min_x;
    }
    if y < min_y {
        y = min_y;
    }
    if max_x >= min_x && x > max_x {
        x = max_x;
    }
    if max_y >= min_y && y > max_y {
        y = max_y;
    }
    let _ = window.set_position(tauri::PhysicalPosition::new(x, y));
}

fn main() {
    let root = project_root();
    let (child, port) = match start_worker(&root) {
        Ok(pair) => pair,
        Err(err) => {
            eprintln!("{err}");
            let _ = std::fs::write(data_dir().join("window.log"), err.as_bytes());
            std::process::exit(1);
        }
    };

    let app = tauri::Builder::default()
        .manage(Worker(Mutex::new(Some(child))))
        .setup(move |app| {
            let raw = format!("http://127.0.0.1:{port}/");
            let url: url::Url = raw.parse()?;
            let window = tauri::WebviewWindowBuilder::new(app, "main", tauri::WebviewUrl::External(url))
                .title("capburn")
                .inner_size(560.0, 700.0)
                .resizable(true)
                .build()?;
            place_in_work_area(&window);
            let later = window.clone();
            std::thread::spawn(move || {
                std::thread::sleep(Duration::from_millis(400));
                place_in_work_area(&later);
            });
            let dropped = window.clone();
            window.on_window_event(move |event| {
                let tauri::WindowEvent::DragDrop(drag) = event else {
                    return;
                };
                match drag {
                    tauri::DragDropEvent::Enter { .. } | tauri::DragDropEvent::Over { .. } => {
                        let _ = dropped.eval("document.querySelector('.drop')?.classList.add('over')");
                    }
                    tauri::DragDropEvent::Leave => {
                        let _ = dropped.eval("document.querySelector('.drop')?.classList.remove('over')");
                    }
                    tauri::DragDropEvent::Drop { paths, .. } => {
                        let _ = dropped.eval("document.querySelector('.drop')?.classList.remove('over')");
                        let Some(path) = paths.iter().find(|p| p.is_file()) else {
                            return;
                        };
                        let detail = js_quote(&path.to_string_lossy());
                        let _ = dropped.eval(format!(
                            "window.dispatchEvent(new CustomEvent('capburn-file', {{ detail: {detail} }}))"
                        ));
                    }
                    _ => {}
                }
            });
            Ok(())
        })
        .build(tauri::generate_context!())
        .unwrap_or_else(|err| {
            eprintln!("window: {err}");
            std::process::exit(1);
        });

    app.run(|app_handle, event| {
        if let tauri::RunEvent::Exit = event {
            if let Some(worker) = app_handle.try_state::<Worker>() {
                if let Ok(mut slot) = worker.0.lock() {
                    if let Some(child) = slot.as_mut() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
