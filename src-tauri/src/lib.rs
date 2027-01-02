//! Window shell for Kitab Clipper.
//!
//! All book and video work happens in the Python engine (`engine/kitab`).
//! This side finds the portable app folder, runs `python -m kitab.api`,
//! forwards its progress lines to the window, and returns the final result.

use std::io::{BufRead, BufReader, Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::Mutex;

use serde_json::Value;
use tauri::{AppHandle, Emitter, Manager};

mod post;
mod store;
mod translate;

/// The app folder is the first parent of the executable that holds the
/// engine. In development that is the project folder; in the portable zip
/// it is the folder next to KitabClipper.exe.
pub(crate) fn app_root() -> Result<PathBuf, String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    exe.ancestors()
        .find(|dir| dir.join("engine").join("kitab").join("__init__.py").is_file())
        .map(Path::to_path_buf)
        .ok_or_else(|| "Could not find the engine folder next to the app.".to_string())
}

/// Portable builds ship their own Python in `python\`; development uses the venv.
fn python_exe(root: &Path) -> PathBuf {
    let bundled = root.join("python").join("python.exe");
    if bundled.is_file() {
        bundled
    } else {
        root.join(".venv").join("Scripts").join("python.exe")
    }
}

/// Held while a window is looked for and opened, so two quick presses can't open it twice.
pub(crate) static OPENING: Mutex<()> = Mutex::new(());

/// The engine process making a video now, if any, and whether it was stopped.
#[derive(Default)]
struct Making(Mutex<Option<(u32, bool)>>);

/// Ends the video being made, with the FFmpeg it started. The engine keeps
/// its files in a working folder, so the video made before is untouched.
fn stop_video(app: &AppHandle) -> bool {
    let state = app.state::<Making>();
    let mut making = state.0.lock().unwrap();
    let Some((pid, stopped)) = making.as_mut() else { return false };
    *stopped = true;
    end_tree(*pid);
    true
}

fn end_tree(pid: u32) {
    let mut cmd = Command::new("taskkill");
    cmd.args(["/PID", &pid.to_string(), "/T", "/F"]).stdout(Stdio::null()).stderr(Stdio::null());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(0x0800_0000); // no console window
    }
    let _ = cmd.status();
}

/// False when no video has started yet.
#[tauri::command]
async fn stop_making(app: AppHandle) -> bool {
    tauri::async_runtime::spawn_blocking(move || stop_video(&app)).await.unwrap_or(false)
}

fn run_engine(app: &AppHandle, args: Vec<String>, input: Option<String>) -> Result<Value, String> {
    let root = app_root()?;
    let mut cmd = Command::new(python_exe(&root));
    // -E and -s: ignore any other Python on the machine (its settings and
    // its own installed packages), so only the app's own Python is used.
    cmd.args(["-E", "-s", "-X", "utf8", "-m", "kitab.api"])
        .args(&args)
        .current_dir(root.join("engine"))
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());

    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        cmd.creation_flags(CREATE_NO_WINDOW);
    }

    let makes_video = matches!(args.first().map(String::as_str), Some("render" | "render-again" | "render-list"));
    let mut child = cmd.spawn().map_err(|e| format!("Could not start the engine: {e}"))?;
    if makes_video {
        *app.state::<Making>().0.lock().unwrap() = Some((child.id(), false));
    }

    if let Some(text) = input {
        let mut stdin = child.stdin.take().ok_or("engine stdin unavailable")?;
        stdin.write_all(text.as_bytes()).map_err(|e| e.to_string())?;
    }
    drop(child.stdin.take());

    // Drain stderr on its own thread so a chatty engine can never block on a full pipe.
    let mut stderr = child.stderr.take().ok_or("engine stderr unavailable")?;
    let stderr_thread = std::thread::spawn(move || {
        let mut text = String::new();
        let _ = stderr.read_to_string(&mut text);
        text
    });

    let stdout = child.stdout.take().ok_or("engine stdout unavailable")?;
    let mut last: Option<Value> = None;
    for line in BufReader::new(stdout).lines() {
        let line = line.map_err(|e| e.to_string())?;
        let Ok(value) = serde_json::from_str::<Value>(&line) else { continue };
        match value.get("progress") {
            Some(stage) => {
                let _ = app.emit("engine-progress", stage.clone());
            }
            None => last = Some(value),
        }
    }

    let _ = child.wait();
    let stderr_text = stderr_thread.join().unwrap_or_default();
    if makes_video && let Some((_, true)) = app.state::<Making>().0.lock().unwrap().take() {
        return Err("Stopped.".into());
    }

    match last {
        Some(v) if v["ok"] == Value::Bool(true) => Ok(v["data"].clone()),
        Some(v) => Err(v["error"].as_str().unwrap_or("Unknown engine error").to_string()),
        None => {
            let tail: String = stderr_text.lines().rev().take(3).collect::<Vec<_>>().join(" | ");
            Err(format!("The engine stopped without an answer. {tail}"))
        }
    }
}

#[tauri::command]
async fn engine(app: AppHandle, args: Vec<String>, input: Option<String>) -> Result<Value, String> {
    tauri::async_runtime::spawn_blocking(move || run_engine(&app, args, input))
        .await
        .map_err(|e| e.to_string())?
}

/// Starts a downloaded Setup (made and checked by the engine's updater) and
/// closes the app, so Setup can replace it. Only a Setup file inside
/// data\updates is ever run.
#[tauri::command]
fn run_update(app: AppHandle, path: String) -> Result<(), String> {
    let root = app_root()?;
    let folder = root.join("data").join("updates").canonicalize().map_err(|_| "No update has been downloaded.".to_string())?;
    let file = std::path::PathBuf::from(&path)
        .canonicalize()
        .map_err(|_| "The downloaded update is missing. Download it again.".to_string())?;
    let name = file.file_name().and_then(|n| n.to_str()).unwrap_or("");
    if file.parent() != Some(folder.as_path()) || !name.starts_with("Kitab Clipper Setup ") || !name.ends_with(".exe") {
        return Err("Refused to run a file that is not a downloaded Kitab Clipper update.".into());
    }
    Command::new(&file).spawn().map_err(|e| format!("Setup could not be started: {e}"))?;
    app.exit(0);
    Ok(())
}

/// The uninstaller Setup leaves in the app folder; none in a copy that was
/// not installed with Setup (such as the development copy).
fn uninstaller() -> Option<PathBuf> {
    let file = app_root().ok()?.join("Uninstall Kitab Clipper.exe");
    file.is_file().then_some(file)
}

/// Whether this copy can be uninstalled from inside the app.
#[tauri::command]
fn can_uninstall() -> bool {
    uninstaller().is_some()
}

/// Opens the uninstaller (its own window asks whether to keep the books and
/// videos, and can still be cancelled) and closes the app so its files can go.
#[tauri::command]
fn run_uninstall(app: AppHandle) -> Result<(), String> {
    let file = uninstaller().ok_or_else(|| "This copy was not installed with Setup, so there is no uninstaller.".to_string())?;
    Command::new(&file)
        .arg("--uninstall")
        .spawn()
        .map_err(|e| format!("The uninstaller could not be started: {e}"))?;
    app.exit(0);
    Ok(())
}

/// Closes the app, once the person has said yes to "close-asked".
#[tauri::command]
fn quit(app: AppHandle) {
    app.exit(0);
}

/// Closing the main window closes the app, whatever else is open. A site's
/// own upload can't be seen from here, so while a posting window is open the
/// main window asks first ("close-asked").
fn main_window_closing(app: &AppHandle, api: &tauri::CloseRequestApi) {
    if !app.webview_windows().keys().any(|label| label.starts_with("post-")) {
        return app.exit(0);
    }
    api.prevent_close();
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.unminimize();
        let _ = main.set_focus();
    }
    let _ = app.emit_to("main", "close-asked", ());
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(store::PendingCapture::default())
        .manage(store::PendingPrices::default())
        .manage(translate::PendingTranslation::default())
        .manage(post::PostJobs::default())
        .manage(Making::default())
        .setup(|app| {
            // Covers and rendered videos live in data\. Only that folder is
            // readable by the window, and only for this run of the app.
            let root = app_root()?;
            app.asset_protocol_scope().allow_directory(root.join("data"), true)?;
            // The built-in stock picture pack, shown in the Pictures screen.
            app.asset_protocol_scope().allow_directory(root.join("stock"), true)?;
            Ok(())
        })
        .on_window_event(|window, event| {
            if let tauri::WindowEvent::CloseRequested { api, .. } = event && window.label() == "main" {
                main_window_closing(window.app_handle(), api);
            }
        })
        .invoke_handler(tauri::generate_handler![engine, quit, stop_making, run_update, can_uninstall, run_uninstall, store::open_store, store::check_prices, post::open_post, translate::open_translate])
        .build(tauri::generate_context!())
        .expect("error while running Kitab Clipper")
        .run(|app, event| {
            // Closing the app (also to update or uninstall it) ends the video being made.
            if let tauri::RunEvent::Exit = event {
                stop_video(app);
            }
        });
}

#[cfg(all(test, windows))]
mod tests {
    use super::*;

    #[test]
    fn ending_a_video_ends_what_it_started_too() {
        // cmd starts ping, as the engine starts FFmpeg; ping holds the pipe open while it lives.
        let mut child = Command::new("cmd").args(["/c", "ping -n 30 127.0.0.1"]).stdout(Stdio::piped()).spawn().unwrap();
        let mut out = child.stdout.take().unwrap();
        let mut first = [0u8; 8];
        out.read_exact(&mut first).unwrap(); // ping is running
        let started = std::time::Instant::now();
        end_tree(child.id());
        let mut rest = Vec::new();
        out.read_to_end(&mut rest).unwrap();
        child.wait().unwrap();
        assert!(started.elapsed().as_secs() < 10);
    }
}
