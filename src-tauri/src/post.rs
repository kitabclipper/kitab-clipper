//! Posting windows: TikTok's, Instagram's and YouTube's own upload pages, and
//! WhatsApp Web, inside the app. Google Drive too, where the video is only stored.
//!
//! You sign in on the site itself; Kitab Clipper never sees or stores a
//! password. Once the upload page is ready, the app hands the video to the
//! page's own file picker and fills in the caption (TikTok, Instagram) or the
//! title and description (YouTube). On Instagram the app also presses Create,
//! Post and Next for you, never Share. On WhatsApp you open the chat, and the
//! app puts the video and message in it, never pressing Send. On Google Drive the
//! app does the whole upload, since nobody else can see it there. Posting, scheduling and every other choice stay on
//! the site, and you press Post yourself.
//!
//! The pages get no access to the app: the windows have no permissions. The
//! app only runs small scripts in them and reads what those scripts return.

use std::collections::HashMap;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, mpsc};
use std::time::{Duration, Instant};

use base64::Engine as _;
use serde_json::{json, Value};
use tauri::webview::{NewWindowResponse, WebviewWindowBuilder};
use tauri::{AppHandle, Emitter, Manager, WebviewUrl, WebviewWindow};

/// The latest request for each site. A new one replaces the one before it for
/// that site only, so TikTok keeps filling in while Instagram starts.
#[derive(Default)]
pub struct PostJobs(Mutex<HashMap<&'static str, u64>>);

impl PostJobs {
    fn start(&self, site: &'static str) -> u64 {
        let mut jobs = self.0.lock().unwrap();
        let job = jobs.entry(site).or_insert(0);
        *job += 1;
        *job
    }

    fn is_latest(&self, site: &str, job: u64) -> bool {
        self.0.lock().unwrap().get(site) == Some(&job)
    }
}

const CHUNK: usize = 384 * 1024; // bytes of video per script

struct Site {
    key: &'static str,
    name: &'static str,
    upload: &'static str,
}

const SITES: [Site; 5] = [
    Site { key: "tiktok", name: "TikTok", upload: "https://www.tiktok.com/tiktokstudio/upload?from=upload" },
    Site { key: "youtube", name: "YouTube", upload: "https://www.youtube.com/upload" },
    // Instagram has no upload address: the app opens its Create box (a video
    // posted there becomes a reel).
    Site { key: "instagram", name: "Instagram", upload: "https://www.instagram.com/" },
    // WhatsApp has no upload page: the video goes into the chat you open.
    Site { key: "whatsapp", name: "WhatsApp", upload: "https://web.whatsapp.com/" },
    Site { key: "drive", name: "Google Drive", upload: "https://drive.google.com/drive/my-drive" },
];

/// Finds the upload page's file picker, and the text boxes once the video
/// is in. Returns a JSON string; changes nothing.
const PROBE: &str = r##"
(() => {
  const site = "__SITE__";
  if (site === "whatsapp") {
    const okHost = location.hostname === "web.whatsapp.com";
    return JSON.stringify({ okHost, file: okHost && !!document.querySelector('#main footer [contenteditable="true"]') });
  }
  if (site === "drive") {
    // Signed out, Google shows another address.
    const okHost = location.hostname === "drive.google.com" && location.pathname.startsWith("/drive/");
    return JSON.stringify({ okHost, file: okHost && document.readyState === "complete" });
  }
  const okHost = site === "tiktok"
    ? /(^|\.)tiktok\.com$/.test(location.hostname)
    : site === "instagram"
      ? /(^|\.)instagram\.com$/.test(location.hostname) && !/\/accounts\//.test(location.pathname)
        && !document.querySelector('input[name="password"]')
      : location.hostname === "studio.youtube.com";
  const docs = [document];
  for (const f of document.querySelectorAll("iframe")) { try { if (f.contentDocument) docs.push(f.contentDocument); } catch {} }
  const inputs = docs.flatMap((d) => [...d.querySelectorAll('input[type="file"]')]);
  const file = inputs.find((i) => /video|mp4/i.test(i.accept || "")) ?? (site === "youtube" ? inputs[0] : undefined);
  // Instagram: open the Create box (Create, then Post) when signed in. Only
  // a few tries, so a changed page is left for the person.
  let opening = false;
  if (site === "instagram" && okHost && !file && (window.__kcTries = (window.__kcTries ?? 0) + 1) <= 6) {
    const clickable = (el) => el?.closest('a, button, [role="button"], [role="link"], [role="menuitem"]');
    const create = clickable(document.querySelector('svg[aria-label="New post"], svg[aria-label="Create"]'));
    const post = [...document.querySelectorAll('a, [role="link"], [role="menuitem"], [role="button"]')]
      .find((e) => e.querySelector('svg[aria-label="Post"]') || /^\s*Post\s*$/.test(e.textContent));
    const pick = [...document.querySelectorAll('[role="dialog"] button')].find((b) => /select from computer/i.test(b.textContent));
    if (post) { post.click(); opening = true; }
    else if (create && !pick) { create.click(); opening = true; }
  }
  return JSON.stringify({ okHost, file: !!file, opening, tries: window.__kcTries ?? 0, signIn: /login|signin|accounts\.google/i.test(location.href) });
})()
"##;

/// Hands the assembled video to the page's file picker, as if chosen by hand.
const ATTACH: &str = r##"
(() => {
  try {
    const site = "__SITE__";
    if (site === "whatsapp") {
      // Pasted into the open chat, as Ctrl+V of a video file does. WhatsApp
      // then shows it with a caption box and waits for Send.
      const box = document.querySelector('#main footer [contenteditable="true"]');
      if (!box) return "error: no chat is open";
      const file = new File(window.__kcParts ?? [], "__NAME__", { type: "video/mp4" });
      if (file.size !== __SIZE__) return "error: the video did not arrive whole";
      const dt = new DataTransfer();
      dt.items.add(file);
      box.focus();
      box.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
      delete window.__kcParts;
      return "ok";
    }
    const docs = [document];
    for (const f of document.querySelectorAll("iframe")) { try { if (f.contentDocument) docs.push(f.contentDocument); } catch {} }
    const inputs = docs.flatMap((d) => [...d.querySelectorAll('input[type="file"]')]);
    const input = inputs.find((i) => /video|mp4/i.test(i.accept || "")) ?? (site === "youtube" ? inputs[0] : undefined);
    if (!input) return "error: the upload button was not found";
    const file = new File(window.__kcParts ?? [], "__NAME__", { type: "video/mp4" });
    if (file.size !== __SIZE__) return "error: the video did not arrive whole";
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    input.dispatchEvent(new Event("input", { bubbles: true }));
    input.dispatchEvent(new Event("change", { bubbles: true }));
    delete window.__kcParts;
    return "ok";
  } catch (e) {
    return "error: " + e;
  }
})()
"##;

/// Fills the text boxes. Replaces what the site put there (usually the file
/// name) and checks the words really landed. Returns a JSON string.
const FILL: &str = r##"
(() => {
  const site = "__SITE__";
  const texts = __TEXTS__;
  const put = (box, text) => {
    if (!box) return false;
    const wanted = text.replace(/\s+/g, " ").trim().slice(0, 24);
    const has = () => box.innerText.replace(/\s+/g, " ").includes(wanted);
    if (has()) return true;
    box.focus();
    document.execCommand("selectAll");
    // A paste keeps line breaks in editors that build their own lines
    // (TikTok's); typing the text is the fallback.
    const dt = new DataTransfer();
    dt.setData("text/plain", text);
    box.dispatchEvent(new ClipboardEvent("paste", { clipboardData: dt, bubbles: true, cancelable: true }));
    if (!has()) {
      box.focus();
      document.execCommand("selectAll");
      text.split("\n").forEach((line, i) => {
        if (i) document.execCommand("insertLineBreak");
        if (line) document.execCommand("insertText", false, line);
      });
    }
    box.blur();
    return has();
  };
  try {
    if (site === "tiktok") {
      const box = document.querySelector('.public-DraftEditor-content[contenteditable="true"]')
        ?? document.querySelector('[data-e2e="caption_container"] [contenteditable="true"]')
        ?? document.querySelector('[contenteditable="true"]');
      if (!box) return JSON.stringify({ ready: false });
      return JSON.stringify({ ready: true, caption: put(box, texts.caption) });
    }
    if (site === "whatsapp") {
      // The caption box of the video preview, never the chat's own message box.
      const box = [...document.querySelectorAll('[contenteditable="true"]')]
        .find((b) => !b.closest("footer") && !b.closest("#side") && b.getAttribute("role") !== "searchbox"
          && !/search/i.test(b.getAttribute("aria-label") ?? "") && b.getClientRects().length);
      if (!box) return JSON.stringify({ ready: false });
      return JSON.stringify({ ready: true, caption: put(box, texts.caption) });
    }
    if (site === "instagram") {
      const box = document.querySelector('[role="dialog"] [contenteditable="true"][aria-label*="caption" i]')
        ?? document.querySelector('[role="dialog"] [contenteditable="true"]');
      if (box) return JSON.stringify({ ready: true, caption: put(box, texts.caption) });
      // Before the caption box: "Video posts are now shared as reels" (OK),
      // then the crop and edit steps (Next). Never Share.
      const buttons = [...document.querySelectorAll('[role="dialog"] button, [role="dialog"] [role="button"]')];
      const press = (re) => { const b = buttons.find((x) => re.test(x.textContent.trim())); if (b) b.click(); return !!b; };
      const now = Date.now();
      if (now - (window.__kcLastPress ?? 0) > 2500) {
        if (press(/^OK$/) || press(/^Next$/)) window.__kcLastPress = now;
      }
      return JSON.stringify({ ready: false });
    }
    const title = document.querySelector("#title-textarea #textbox");
    const description = document.querySelector("#description-textarea #textbox");
    if (!title || !description) return JSON.stringify({ ready: false });
    return JSON.stringify({ ready: true, title: put(title, texts.title), description: put(description, texts.description) });
  } catch (e) {
    return JSON.stringify({ ready: true, error: String(e) });
  }
})()
"##;

/// Google Drive has no file picker on the page: it makes one when New, then File
/// upload is pressed, and opens it. This gives that picker the video instead,
/// whoever presses, and presses for the person while it can find the buttons.
/// Run again and again; returns a JSON string.
const DRIVE: &str = r##"
(() => {
  try {
    if (window.__kcGiven) return JSON.stringify({ given: true, done: /\buploads? complete\b/i.test(document.body.innerText) });
    if (!window.__kcFile) {
      const file = new File(window.__kcParts ?? [], "__NAME__", { type: "video/mp4" });
      if (file.size !== __SIZE__) return JSON.stringify({ error: "the page was changed before the video was in" });
      delete window.__kcParts;
      window.__kcFile = file;
      const open = HTMLInputElement.prototype.click;
      const give = (input) => {
        const dt = new DataTransfer();
        dt.items.add(window.__kcFile);
        window.__kcGiven = true;
        window.__kcFile = null;
        input.files = dt.files;
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new Event("change", { bubbles: true }));
      };
      const wanted = (el) => window.__kcFile && el instanceof HTMLInputElement && el.type === "file" && !el.webkitdirectory;
      HTMLInputElement.prototype.click = function () { return wanted(this) ? give(this) : open.call(this); };
      document.addEventListener("click", (e) => { if (wanted(e.target)) { e.preventDefault(); give(e.target); } }, true);
    }
    const tries = (window.__kcTries = (window.__kcTries ?? 0) + 1);
    if (tries <= 8) {
      const seen = (e) => e.getClientRects().length;
      const named = (e, re) => re.test(e.textContent.trim()) || re.test(e.getAttribute("aria-label") ?? "");
      const press = (e) => {
        for (const t of ["pointerdown", "mousedown", "pointerup", "mouseup", "click"]) {
          e.dispatchEvent(new (t.startsWith("pointer") ? PointerEvent : MouseEvent)(t, { bubbles: true, cancelable: true, view: window }));
        }
      };
      const upload = [...document.querySelectorAll('[role="menuitem"]')].find((e) => seen(e) && named(e, /^file upload/i));
      const create = [...document.querySelectorAll('button, [role="button"]')].find((e) => seen(e) && named(e, /^new$/i));
      if (upload) press(upload);
      else if (create && create.getAttribute("aria-expanded") !== "true") press(create);
    }
    return JSON.stringify({ given: !!window.__kcGiven, tries });
  } catch (e) {
    return JSON.stringify({ error: String(e) });
  }
})()
"##;

/// Uploads the video already handed to the page, and says when Drive has it.
fn drive_upload(app: &AppHandle, site: &Site, label: &str, script: &str, job: u64) {
    let until = Instant::now() + Duration::from_secs(60 * 60);
    let (mut said_open, mut said_given) = (false, false);
    while Instant::now() < until {
        if superseded(app, site, job) {
            return;
        }
        let Some(window) = app.get_webview_window(label) else { return closed(app, site) };
        if let Some(r) = eval_json(&window, script.to_string()) {
            if let Some(why) = r["error"].as_str() {
                return status(app, site, "error", &format!("The video could not be uploaded ({why}). Press Post again, or drag it into the Google Drive window: press Show in folder."));
            }
            if r["done"] == true {
                return status(app, site, "done", "The video is in your Google Drive, in My Drive.");
            }
            if r["given"] == true && !said_given {
                status(app, site, "filling", "Uploading. Keep the Google Drive window open until it says the upload is complete. If Drive asks about a file with the same name, choose there.");
                said_given = true;
            } else if r["given"] != true && r["tries"].as_u64().unwrap_or(0) > 8 && !said_open {
                status(app, site, "waiting", "In the Google Drive window, press New, then File upload. The video goes in by itself.");
                said_open = true;
            }
        }
        std::thread::sleep(Duration::from_millis(1000));
    }
    status(app, site, "partial", "Drive did not say the upload was complete. Check the Google Drive window.");
}

fn closed(app: &AppHandle, site: &Site) {
    status(app, site, "error", &format!("The {} window was closed before this was done. Press Post again to start over.", site.name));
}

fn site(key: &str) -> Result<&'static Site, String> {
    SITES.iter().find(|s| s.key == key).ok_or_else(|| format!("unknown site {key}"))
}

fn status(app: &AppHandle, site: &Site, step: &str, message: &str) {
    let _ = app.emit_to("main", "post-status", json!({ "site": site.key, "step": step, "message": message }));
}

/// Runs a script in the window and waits for what it returns (a JSON string
/// from the script, so the value arrives JSON-encoded twice).
fn eval_wait(window: &WebviewWindow, js: String, wait: Duration) -> Option<String> {
    let (tx, rx) = mpsc::channel();
    window
        .eval_with_callback(js, move |result| {
            let _ = tx.send(result);
        })
        .ok()?;
    let raw = rx.recv_timeout(wait).ok()?;
    serde_json::from_str::<String>(&raw).ok()
}

fn eval_json(window: &WebviewWindow, js: String) -> Option<Value> {
    eval_wait(window, js, Duration::from_secs(10)).and_then(|s| serde_json::from_str(&s).ok())
}

/// Only finished videos in the library's renders folder can be posted.
fn checked_video(video: &str) -> Result<PathBuf, String> {
    let root = crate::app_root()?;
    let renders = root.join("data").join("renders").canonicalize().map_err(|e| e.to_string())?;
    let path = Path::new(video).canonicalize().map_err(|_| "The video file was not found.".to_string())?;
    if !path.starts_with(&renders) || path.extension().and_then(|e| e.to_str()) != Some("mp4") {
        return Err("Only videos made by Kitab Clipper can be posted.".into());
    }
    Ok(path)
}

fn superseded(app: &AppHandle, site: &Site, job: u64) -> bool {
    !app.state::<PostJobs>().is_latest(site.key, job)
}

fn run_job(app: AppHandle, site: &'static Site, label: String, video: PathBuf, texts: Value, job: u64) {
    let sub = |js: &str| js.replace("__SITE__", site.key);
    let started = Instant::now();
    let mut said_sign_in = false;
    let mut said_open = false;

    // 1. Wait for the upload page (you may need to sign in first).
    loop {
        if superseded(&app, site, job) {
            return;
        }
        let Some(window) = app.get_webview_window(&label) else { return closed(&app, site) };
        if started.elapsed() > Duration::from_secs(20 * 60) {
            status(&app, site, "error", if site.key == "whatsapp" { "No chat was opened within 20 minutes. Press Post again to retry." } else { "The upload page did not open within 20 minutes. Press Post again to retry." });
            return;
        }
        match eval_json(&window, sub(PROBE)) {
            Some(p) if p["okHost"] == true && p["file"] == true => break,
            Some(p) if site.key == "instagram" && p["okHost"] == true && p["tries"].as_u64().unwrap_or(0) > 6 && !said_open => {
                status(&app, site, "waiting", "In the Instagram window, press Create, then Post. The video goes in as soon as Instagram asks for it.");
                said_open = true;
            }
            _ => {
                if !said_sign_in {
                    let ask = if site.key == "whatsapp" {
                        "In the WhatsApp window, link your phone if it asks, then open the chat to send the video to. The video goes in as soon as a chat is open.".to_string()
                    } else {
                        format!("Sign in to {} in the new window if it asks. The video goes in as soon as the upload page opens.", site.name)
                    };
                    status(&app, site, "waiting", &ask);
                    said_sign_in = true;
                }
            }
        }
        std::thread::sleep(Duration::from_millis(1500));
    }

    // 2. Hand over the video, a piece at a time.
    status(&app, site, "attaching", "Putting the video in…");
    let Some(window) = app.get_webview_window(&label) else { return closed(&app, site) };
    let bytes = match std::fs::read(&video) {
        Ok(b) => b,
        Err(e) => return status(&app, site, "error", &format!("The video could not be read: {e}")),
    };
    let _ = eval_wait(&window, "JSON.stringify(String((window.__kcParts = []).length))".into(), Duration::from_secs(10));
    for piece in bytes.chunks(CHUNK) {
        if superseded(&app, site, job) {
            return;
        }
        let b64 = base64::engine::general_purpose::STANDARD.encode(piece);
        let js = format!(
            "JSON.stringify(String(window.__kcParts.push(Uint8Array.from(atob(\"{b64}\"), (c) => c.charCodeAt(0)))))"
        );
        if eval_wait(&window, js, Duration::from_secs(30)).is_none() {
            return status(&app, site, "error", "The page stopped responding while the video was going in. Drag the video in by hand (Show the video file), or press Post again.");
        }
    }
    let name = video.file_name().and_then(|n| n.to_str()).unwrap_or("video.mp4").replace('"', "");
    if site.key == "drive" {
        let script = DRIVE.replace("__NAME__", &name).replace("__SIZE__", &bytes.len().to_string());
        return drive_upload(&app, site, &label, &script, job);
    }
    let attach = sub(ATTACH).replace("__NAME__", &name).replace("__SIZE__", &bytes.len().to_string());
    match eval_wait(&window, attach, Duration::from_secs(30)) {
        Some(r) if r == "ok" => {}
        other => {
            let why = other.unwrap_or_else(|| "no answer from the page".into());
            return status(&app, site, "error", &format!("The video could not be put in ({why}). Drag it in by hand: press Show the video file."));
        }
    }

    // 3. Fill in the words once the site shows its boxes.
    status(&app, site, "filling", "Video in. Filling in the words…");
    let fill = sub(FILL).replace("__TEXTS__", &texts.to_string());
    let until = Instant::now() + Duration::from_secs(180);
    while Instant::now() < until {
        if superseded(&app, site, job) {
            return;
        }
        let Some(window) = app.get_webview_window(&label) else { return closed(&app, site) };
        if let Some(r) = eval_json(&window, fill.clone()) {
            if r["ready"] == true {
                let all = match site.key {
                    "tiktok" | "instagram" | "whatsapp" => r["caption"] == true,
                    _ => r["title"] == true && r["description"] == true,
                };
                if all {
                    if site.key == "whatsapp" {
                        return status(&app, site, "done", "The video and message are in. Check them, and who the chat is with, in the WhatsApp window, then press Send yourself.");
                    }
                    let what = if site.key == "youtube" { "title and description" } else { "caption" };
                    let button = if site.key == "instagram" { "Share" } else { "Post" };
                    return status(&app, site, "done", &format!("The video and {what} are in. Check them in the {} window, choose who can see it or schedule it there, then press {button} yourself.", site.name));
                }
            }
        }
        std::thread::sleep(Duration::from_millis(2000));
    }
    status(&app, site, "partial", &format!("The video is in, but the words could not be filled in. Use Copy to paste them into the {} window.", site.name));
}

#[tauri::command]
pub async fn open_post(app: AppHandle, site_key: String, video: String, texts: Value) -> Result<(), String> {
    let site = site(&site_key)?;
    let video = checked_video(&video)?;
    let label = format!("post-{}", site.key);
    let job = app.state::<PostJobs>().start(site.key);

    let _one = crate::OPENING.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(window) = app.get_webview_window(&label) {
        // Start again on a fresh upload page for the new video.
        let _ = window.navigate(site.upload.parse().unwrap());
        let _ = window.unminimize();
        let _ = window.set_focus();
    } else {
        WebviewWindowBuilder::new(&app, &label, WebviewUrl::External(site.upload.parse().unwrap()))
            .title(format!("{} in Kitab Clipper", site.name))
            .inner_size(1200.0, 860.0)
            .min_inner_size(520.0, 600.0)
            // Sign-in pages (Google, TikTok) may open their own small window.
            .on_new_window(|_url, _features| NewWindowResponse::Allow)
            .build()
            .map_err(|e| e.to_string())?;
    }

    std::thread::spawn(move || {
        // Let the page start loading before the first look.
        std::thread::sleep(Duration::from_millis(2500));
        run_job(app, site, label, video, texts, job);
    });
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::PostJobs;

    #[test]
    fn a_new_post_replaces_only_its_own_site() {
        let jobs = PostJobs::default();
        let tiktok = jobs.start("tiktok");
        let instagram = jobs.start("instagram");
        assert!(jobs.is_latest("tiktok", tiktok) && jobs.is_latest("instagram", instagram));
        let again = jobs.start("tiktok");
        assert!(!jobs.is_latest("tiktok", tiktok) && jobs.is_latest("tiktok", again));
        assert!(jobs.is_latest("instagram", instagram));
    }
}
