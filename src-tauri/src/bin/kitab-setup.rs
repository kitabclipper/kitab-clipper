//! Kitab Clipper Setup: installs the app for this Windows user, and removes it.
//!
//! The setup file is this program with the whole app packed onto its end
//! (written by tools/build_installer.py):
//!
//!     [this program][file 1][file 2]...[index JSON][index length, 8 bytes][b"KCSETUP1"]
//!
//! It installs into the user's own Programs folder, so no administrator
//! rights are needed. The `data` folder (books, videos, recordings,
//! settings) is never touched by installing, so installing a newer version
//! over an older one keeps everything. Removing the app keeps it too,
//! unless the person ticks the box to delete it.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::fs::{self, File};
use std::io::{self, Read, Seek, SeekFrom, Write};
use std::path::{Component, Path, PathBuf};

use serde_json::{json, Value};
use tauri::{AppHandle, Emitter, WebviewUrl, WebviewWindowBuilder};

const MAGIC: &[u8; 8] = b"KCSETUP1";
const APP_EXE: &str = "Kitab Clipper.exe";
const UNINSTALL_EXE: &str = "Uninstall Kitab Clipper.exe";
const SHORTCUT: &str = "Kitab Clipper.lnk";
const REG_KEY: &str = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\KitabClipper";
/// Folders that belong to the app and are replaced whole on every install,
/// so no file from an older version is left behind. `data` is not here.
const MANAGED: [&str; 5] = ["engine", "python", "vendor", "models", "stock"];

fn index_of(exe: &Path) -> Result<Value, String> {
    let mut f = File::open(exe).map_err(|e| e.to_string())?;
    let len = f.seek(SeekFrom::End(0)).map_err(|e| e.to_string())?;
    if len < 16 {
        return Err("This setup file is damaged.".into());
    }
    let mut tail = [0u8; 16];
    f.seek(SeekFrom::End(-16)).map_err(|e| e.to_string())?;
    f.read_exact(&mut tail).map_err(|e| e.to_string())?;
    if &tail[8..] != MAGIC {
        return Err("This setup file has no app inside. Download it again.".into());
    }
    let size = u64::from_le_bytes(tail[..8].try_into().unwrap());
    f.seek(SeekFrom::End(-16 - size as i64)).map_err(|e| e.to_string())?;
    let mut text = vec![0u8; size as usize];
    f.read_exact(&mut text).map_err(|e| e.to_string())?;
    serde_json::from_slice(&text).map_err(|_| "This setup file is damaged. Download it again.".to_string())
}

fn default_dir() -> PathBuf {
    let base = std::env::var_os("LOCALAPPDATA").map(PathBuf::from).unwrap_or_else(|| PathBuf::from(r"C:\"));
    base.join("Programs").join("Kitab Clipper")
}

fn installed_dir() -> Option<PathBuf> {
    let key = winreg::RegKey::predef(winreg::enums::HKEY_CURRENT_USER).open_subkey(REG_KEY).ok()?;
    let dir: String = key.get_value("InstallLocation").ok()?;
    Some(PathBuf::from(dir))
}

fn arg_after(flag: &str) -> Option<String> {
    let args: Vec<String> = std::env::args().collect();
    args.iter().position(|a| a == flag).and_then(|i| args.get(i + 1).cloned())
}

fn uninstall_mode() -> bool {
    std::env::args().any(|a| a == "--uninstall")
}

/// Windows lets a running program be renamed, but never opened for writing,
/// so a refused write means the app is open.
fn app_running(dir: &Path) -> bool {
    let exe = dir.join(APP_EXE);
    exe.exists() && fs::OpenOptions::new().write(true).open(&exe).is_err()
}

const ASIDE: &str = ".kitab-old";

/// Moves the named items of `dir` into one folder set aside, all or nothing:
/// if any of them is in use (a helper of the app still running, a window
/// open inside it), the ones already moved go back and nothing has changed.
/// Deleting first instead could stop halfway and leave a broken install.
fn move_aside(dir: &Path, names: &[std::ffi::OsString]) -> Result<PathBuf, String> {
    let aside = dir.join(ASIDE);
    if aside.exists() {
        let _ = fs::remove_dir_all(&aside); // left over from an earlier run
    }
    fs::create_dir_all(&aside).map_err(|e| e.to_string())?;
    let mut moved: Vec<&std::ffi::OsString> = Vec::new();
    for name in names {
        let from = dir.join(name);
        if !from.exists() {
            continue;
        }
        if let Err(e) = fs::rename(&from, aside.join(name)) {
            for back in moved.iter().rev() {
                let _ = fs::rename(aside.join(back), dir.join(back));
            }
            let _ = fs::remove_dir(&aside);
            return Err(format!(
                "{} is in use, so nothing was changed. Close Kitab Clipper and any window or program using its folder (or restart Windows), then try again. ({e})",
                from.display()
            ));
        }
        moved.push(name);
    }
    Ok(aside)
}

/// Deletes what was set aside. A file that still cannot go is left for the
/// next install to clear; the app itself is already complete without it.
fn clear_aside(aside: &Path) {
    let _ = fs::remove_dir_all(aside);
}

/// Only plain relative paths from the index, never "..", a drive or a root.
fn safe_join(dir: &Path, rel: &str) -> Result<PathBuf, String> {
    let rel = Path::new(rel);
    if rel.components().all(|c| matches!(c, Component::Normal(_))) {
        Ok(dir.join(rel))
    } else {
        Err(format!("Refused an unsafe file name in the setup file: {}", rel.display()))
    }
}

fn known_folder(id: &windows::core::GUID) -> Option<PathBuf> {
    use windows::Win32::UI::Shell::{SHGetKnownFolderPath, KF_FLAG_DEFAULT};
    unsafe {
        let p = SHGetKnownFolderPath(id, KF_FLAG_DEFAULT, None).ok()?;
        let path = p.to_string().ok().map(PathBuf::from);
        windows::Win32::System::Com::CoTaskMemFree(Some(p.0 as *const _));
        path
    }
}

fn start_menu() -> Option<PathBuf> {
    known_folder(&windows::Win32::UI::Shell::FOLDERID_Programs)
}

/// The real Desktop, even when OneDrive has moved it.
fn desktop() -> Option<PathBuf> {
    known_folder(&windows::Win32::UI::Shell::FOLDERID_Desktop)
}

fn make_shortcut(link: &Path, target: &Path, workdir: &Path) -> Result<(), String> {
    use windows::core::{Interface, HSTRING};
    use windows::Win32::System::Com::{CoCreateInstance, CoInitializeEx, IPersistFile, CLSCTX_INPROC_SERVER, COINIT_APARTMENTTHREADED};
    use windows::Win32::UI::Shell::{IShellLinkW, ShellLink};
    unsafe {
        let _ = CoInitializeEx(None, COINIT_APARTMENTTHREADED);
        let shell: IShellLinkW = CoCreateInstance(&ShellLink, None, CLSCTX_INPROC_SERVER).map_err(|e| e.to_string())?;
        shell.SetPath(&HSTRING::from(target.as_os_str())).map_err(|e| e.to_string())?;
        shell.SetWorkingDirectory(&HSTRING::from(workdir.as_os_str())).map_err(|e| e.to_string())?;
        shell.SetDescription(&HSTRING::from("Book videos for TikTok and YouTube")).map_err(|e| e.to_string())?;
        shell.SetIconLocation(&HSTRING::from(target.as_os_str()), 0).map_err(|e| e.to_string())?;
        let file: IPersistFile = shell.cast().map_err(|e| e.to_string())?;
        file.Save(&HSTRING::from(link.as_os_str()), true).map_err(|e| e.to_string())?;
    }
    Ok(())
}

fn folder_size(dir: &Path) -> u64 {
    let mut total = 0;
    if let Ok(entries) = fs::read_dir(dir) {
        for e in entries.flatten() {
            let p = e.path();
            total += if p.is_dir() { folder_size(&p) } else { e.metadata().map(|m| m.len()).unwrap_or(0) };
        }
    }
    total
}

/// The shortcuts Setup made, as written down at install time. Remove deletes
/// only these, never another shortcut that happens to share the name.
fn recorded_shortcuts() -> Vec<String> {
    winreg::RegKey::predef(winreg::enums::HKEY_CURRENT_USER)
        .open_subkey(REG_KEY)
        .and_then(|k| k.get_value::<String, _>("KitabShortcuts"))
        .map(|v| v.split('|').filter(|s| !s.is_empty()).map(String::from).collect())
        .unwrap_or_default()
}

fn register(dir: &Path, version: &str, shortcuts: &[String]) -> Result<(), String> {
    use winreg::enums::HKEY_CURRENT_USER;
    let (key, _) = winreg::RegKey::predef(HKEY_CURRENT_USER).create_subkey(REG_KEY).map_err(|e| e.to_string())?;
    let uninstall = dir.join(UNINSTALL_EXE);
    let d = dir.to_string_lossy().to_string();
    let set = |name: &str, value: &str| key.set_value(name, &value.to_string()).map_err(|e| e.to_string());
    set("DisplayName", "Kitab Clipper")?;
    set("DisplayVersion", version)?;
    set("Publisher", "Kitab Clipper")?;
    set("InstallLocation", &d)?;
    set("DisplayIcon", &dir.join(APP_EXE).to_string_lossy())?;
    set("UninstallString", &format!("\"{}\" --uninstall", uninstall.display()))?;
    let kb = (folder_size(dir) / 1024) as u32;
    key.set_value("EstimatedSize", &kb).map_err(|e| e.to_string())?;
    set("KitabShortcuts", &shortcuts.join("|"))?;
    key.set_value("NoModify", &1u32).map_err(|e| e.to_string())?;
    key.set_value("NoRepair", &1u32).map_err(|e| e.to_string())?;
    Ok(())
}

fn install_files(progress: &dyn Fn(u64, u64, &str), dir: &Path, desktop_link: bool) -> Result<(), String> {
    let exe = std::env::current_exe().map_err(|e| e.to_string())?;
    let index = index_of(&exe)?;
    let files = index["files"].as_array().ok_or("This setup file is damaged.")?;
    let total = index["total"].as_u64().unwrap_or(1).max(1);

    if app_running(dir) {
        return Err("Kitab Clipper is open. Close it, then press Install again.".into());
    }
    fs::create_dir_all(dir).map_err(|e| format!("Could not create {}: {e}", dir.display()))?;
    progress(0, total, "Removing the old version's program files (your books and videos stay)…");
    let managed: Vec<std::ffi::OsString> = MANAGED.iter().map(|n| (*n).into()).collect();
    clear_aside(&move_aside(dir, &managed)?);

    let mut source = File::open(&exe).map_err(|e| e.to_string())?;
    let mut done = 0u64;
    let mut last_sent = 0u64;
    for f in files {
        let rel = f["p"].as_str().ok_or("This setup file is damaged.")?;
        let target = safe_join(dir, rel)?;
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).map_err(|e| e.to_string())?;
        }
        let offset = f["o"].as_u64().unwrap_or(0);
        let packed = f["c"].as_u64().unwrap_or(0);
        source.seek(SeekFrom::Start(offset)).map_err(|e| e.to_string())?;
        let part = (&mut source).take(packed);
        let mut out = io::BufWriter::new(File::create(&target).map_err(|e| format!("Could not write {}: {e}", target.display()))?);
        let written = if f["z"].as_bool().unwrap_or(false) {
            io::copy(&mut flate2::read::ZlibDecoder::new(part), &mut out)
        } else {
            io::copy(&mut io::BufReader::new(part), &mut out)
        }
        .map_err(|e| format!("Could not unpack {rel}: {e}"))?;
        out.flush().map_err(|e| e.to_string())?;
        if written != f["r"].as_u64().unwrap_or(written) {
            return Err(format!("{rel} came out the wrong size. The setup file may be damaged; download it again."));
        }
        done += written;
        if done - last_sent > total / 200 {
            progress(done, total, "Copying Kitab Clipper…");
            last_sent = done;
        }
    }

    // The remover: this program without the packed app (index "setup_len").
    progress(total, total, "Adding shortcuts…");
    let setup_len = index["setup_len"].as_u64().ok_or("This setup file is damaged.")?;
    let mut remover = File::create(dir.join(UNINSTALL_EXE)).map_err(|e| e.to_string())?;
    source.seek(SeekFrom::Start(0)).map_err(|e| e.to_string())?;
    io::copy(&mut (&mut source).take(setup_len), &mut remover).map_err(|e| e.to_string())?;

    let target = dir.join(APP_EXE);
    let mut made = Vec::new();
    let places = [start_menu(), if desktop_link { desktop() } else { None }];
    for folder in places.into_iter().flatten() {
        let link = folder.join(SHORTCUT);
        if make_shortcut(&link, &target, dir).is_ok() {
            made.push(link.to_string_lossy().to_string());
        }
    }
    // Keep shortcuts made by an earlier install too, so Remove finds them all.
    for old in recorded_shortcuts() {
        if !made.contains(&old) && Path::new(&old).exists() {
            made.push(old);
        }
    }
    register(dir, index["version"].as_str().unwrap_or("1.0.0"), &made)?;
    Ok(())
}

/// The engine keeps a second copy of the API keys in Windows Credential
/// Manager (kept_keys.py). Deleting the data deletes that too.
fn forget_keys() {
    use std::os::windows::process::CommandExt;
    const CREATE_NO_WINDOW: u32 = 0x0800_0000;
    let _ = std::process::Command::new("cmdkey").arg("/delete:KitabClipper").creation_flags(CREATE_NO_WINDOW).output();
}

fn remove_app(dir: &Path, delete_data: bool) -> Result<(), String> {
    if !dir.join(APP_EXE).exists() && !dir.join(UNINSTALL_EXE).exists() {
        return Err(format!("Kitab Clipper was not found in {}.", dir.display()));
    }
    if app_running(dir) {
        return Err("Kitab Clipper is open. Close it, then press Remove again.".into());
    }
    let mut names = Vec::new();
    for entry in fs::read_dir(dir).map_err(|e| e.to_string())?.flatten() {
        let name = entry.file_name();
        if (!delete_data && name == "data") || name == ASIDE {
            continue;
        }
        if std::env::current_exe().ok().as_deref() == Some(entry.path().as_path()) {
            continue; // the running remover cannot delete itself; the windowed remover runs from a temp copy so this never happens there
        }
        names.push(name);
    }
    clear_aside(&move_aside(dir, &names)?);
    if delete_data {
        let _ = fs::remove_dir(dir);
        forget_keys();
    }
    for link in recorded_shortcuts() {
        let _ = fs::remove_file(link);
    }
    let _ = winreg::RegKey::predef(winreg::enums::HKEY_CURRENT_USER).delete_subkey_all(REG_KEY);
    Ok(())
}

#[tauri::command]
fn setup_info() -> Value {
    if uninstall_mode() {
        let dir = arg_after("--dir").map(PathBuf::from).or_else(installed_dir).unwrap_or_else(default_dir);
        let data = dir.join("data");
        return json!({ "mode": "uninstall", "dir": dir, "has_data": data.is_dir(), "data_mb": folder_size(&data) / 1_000_000 });
    }
    let exe = std::env::current_exe().unwrap_or_default();
    match index_of(&exe) {
        Ok(index) => {
            let dir = installed_dir().unwrap_or_else(default_dir);
            json!({
                "mode": "install",
                "dir": dir,
                "version": index["version"],
                "size_mb": index["total"].as_u64().unwrap_or(0) / 1_000_000,
                "existing": dir.join(APP_EXE).exists(),
            })
        }
        Err(e) => json!({ "mode": "error", "error": e }),
    }
}

#[tauri::command]
async fn install(app: AppHandle, dir: String, desktop: bool) -> Result<(), String> {
    let dir = PathBuf::from(dir);
    tauri::async_runtime::spawn_blocking(move || {
        let send = |done: u64, total: u64, step: &str| {
            let _ = app.emit("setup-progress", json!({ "done": done, "total": total, "step": step }));
        };
        install_files(&send, &dir, desktop)
    })
        .await
        .map_err(|e| e.to_string())?
}

#[tauri::command]
async fn uninstall(dir: String, delete_data: bool) -> Result<(), String> {
    let dir = PathBuf::from(dir);
    tauri::async_runtime::spawn_blocking(move || remove_app(&dir, delete_data)).await.map_err(|e| e.to_string())?
}

#[tauri::command]
fn open_app(app: AppHandle, dir: String) -> Result<(), String> {
    let dir = PathBuf::from(dir);
    std::process::Command::new(dir.join(APP_EXE)).current_dir(&dir).spawn().map_err(|e| e.to_string())?;
    app.exit(0);
    Ok(())
}

/// The remover cannot delete itself while it runs from the app folder, so
/// it first copies itself to the temporary folder and runs from there.
fn relaunch_from_temp() -> bool {
    let Ok(exe) = std::env::current_exe() else { return false };
    let Some(dir) = exe.parent().map(Path::to_path_buf) else { return false };
    if !uninstall_mode() || arg_after("--dir").is_some() || !dir.join(APP_EXE).exists() {
        return false;
    }
    let copy = std::env::temp_dir().join("Kitab Clipper Remover.exe");
    if fs::copy(&exe, &copy).is_err() {
        return false;
    }
    std::process::Command::new(&copy)
        .args(["--uninstall", "--dir"])
        .arg(&dir)
        .spawn()
        .is_ok()
}

/// Quiet mode, for installing on several laptops without clicking through:
///   "Kitab Clipper Setup.exe" --quiet [--dir <folder>] [--no-desktop] [--log <file>]
///   "Uninstall Kitab Clipper.exe" --uninstall --quiet [--dir <folder>] [--delete-data] [--log <file>]
/// Exit code 0 on success, 1 on failure; the reason is written to the log.
fn quiet() -> Option<i32> {
    let args: Vec<String> = std::env::args().collect();
    if !args.iter().any(|a| a == "--quiet") {
        return None;
    }
    let dir = arg_after("--dir").map(PathBuf::from);
    let result = if uninstall_mode() {
        let dir = dir.or_else(installed_dir).unwrap_or_else(default_dir);
        remove_app(&dir, args.iter().any(|a| a == "--delete-data"))
    } else {
        let dir = dir.or_else(installed_dir).unwrap_or_else(default_dir);
        install_files(&|_, _, _| {}, &dir, !args.iter().any(|a| a == "--no-desktop"))
    };
    let (code, message) = match result {
        Ok(()) => (0, "done".to_string()),
        Err(e) => (1, e),
    };
    if let Some(log) = arg_after("--log") {
        let _ = fs::write(log, &message);
    }
    Some(code)
}

fn main() {
    if let Some(code) = quiet() {
        std::process::exit(code);
    }
    if relaunch_from_temp() {
        return;
    }
    let mut context = tauri::generate_context!();
    // The app's own window is not wanted here; Setup opens its own.
    context.config_mut().app.windows.clear();
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .setup(|app| {
            let title = if uninstall_mode() { "Remove Kitab Clipper" } else { "Kitab Clipper Setup" };
            WebviewWindowBuilder::new(app, "setup", WebviewUrl::App("setup.html".into()))
                .title(title)
                .theme(Some(tauri::Theme::Dark))
                .background_color(tauri::window::Color(0x1c, 0x18, 0x15, 255))
                .inner_size(620.0, 520.0)
                .min_inner_size(480.0, 440.0)
                .resizable(true)
                .build()?;
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![setup_info, install, uninstall, open_app])
        .run(context)
        .expect("error while running Kitab Clipper Setup");
}
