//! The Google Translate window: Google's own translation website inside the
//! app, with the book's title and blurb already in it, so a translation needs
//! no Google Cloud key. The person reads the English, then presses "Use this
//! translation in Kitab Clipper", and the app reads it off the page.
//!
//! Works like the store window: the page gets no access to the app, and
//! messages travel by navigation to the reserved `.invalid` domain, which
//! `on_navigation` cancels and reads. The English is only accepted with the
//! one-time code this side handed out for that reading.

use std::sync::Mutex;

use serde_json::Value;
use tauri::webview::{NewWindowResponse, WebviewWindowBuilder};
use tauri::{AppHandle, Emitter, Manager, Url, WebviewUrl};
use tauri_plugin_opener::OpenerExt;

use crate::store::new_code;

const LABEL: &str = "translate";
const BRIDGE_HOST: &str = "kitab-clipper.invalid";

/// The book the window is translating, and the code for the reading asked for.
#[derive(Default)]
pub struct PendingTranslation {
    book: Mutex<Option<String>>,
    code: Mutex<Option<String>>,
}

/// Adds the button. Runs in Google's page, so it only sets up a button; it
/// cannot reach the app.
const BUTTON_SCRIPT: &str = r##"
(() => {
  if (window.top !== window || location.hostname !== "translate.google.com") return;
  const LABEL = "Use this translation in Kitab Clipper";
  const add = () => {
    if (document.getElementById("kitab-use")) return;
    const style = document.createElement("style");
    style.textContent = "#kitab-use:focus-visible{outline:3px solid #1f5fa8;outline-offset:3px}#kitab-use:hover{filter:brightness(1.1)}";
    const b = document.createElement("button");
    b.id = "kitab-use";
    b.type = "button";
    b.textContent = LABEL;
    b.style.cssText = "position:fixed;right:20px;bottom:20px;z-index:2147483647;min-height:48px;padding:0 22px;border:0;border-radius:6px;background:#7a2e2a;color:#fffdf8;font:600 16px 'Segoe UI',system-ui,sans-serif;box-shadow:0 4px 14px rgba(0,0,0,.3);cursor:pointer";
    b.addEventListener("click", () => {
      b.textContent = "Sending to Kitab Clipper…";
      b.disabled = true;
      location.href = "https://kitab-clipper.invalid/use";
      setTimeout(() => { b.textContent = LABEL; b.disabled = false; }, 4000);
    });
    document.head.append(style);
    document.body.append(b);
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", add);
  else add();
})();
"##;

/// Reads the English on the page: the visible text Google marks as English in
/// its results area, or failing that the results area's visible text without
/// its labels.
const READ_SCRIPT: &str = r##"
(() => {
  const send = (d) => {
    location.href = "https://kitab-clipper.invalid/data?n=__NONCE__&d=" + encodeURIComponent(JSON.stringify(d));
  };
  const target = new URL(location.href).searchParams.get("tl");
  if (target && target !== "en") {
    send({ error: "The right side of Google Translate is not set to English. Choose English there, then press the button again." });
    return;
  }
  const shown = (e) => e && e.offsetParent !== null && e.innerText.trim();
  const region = [...document.querySelectorAll('[role="region"]')]
    .find((r) => [...r.querySelectorAll("h1,h2,h3")].some((h) => /translation results/i.test(h.textContent)));
  let text = "";
  const english = [...(region ?? document).querySelectorAll('[lang="en"]')]
    .filter((e) => e.tagName !== "TEXTAREA" && shown(e));
  if (english.length) text = english[0].innerText;
  if (!text && region && shown(region)) {
    const labels = new Set([...region.querySelectorAll("h1,h2,h3,button,a")].map((e) => e.innerText.trim()).filter(Boolean));
    text = region.innerText.split("\n").filter((l) => !labels.has(l.trim())).join("\n");
  }
  text = text.replace(/\r/g, "").replace(/\n{3,}/g, "\n\n").trim();
  if (!text || /^translating/i.test(text)) {
    send({ error: "There is no English on the page yet. Wait until the translation shows on the right, then press the button again." });
    return;
  }
  send({ text });
})();
"##;

fn is_google(url: &Url) -> bool {
    // Translate itself, and Google's cookie consent page that can come first.
    matches!(url.host_str(), Some(h) if h == "google.com" || h.ends_with(".google.com"))
}

fn send_to_main(app: &AppHandle, value: Value) {
    let _ = app.emit_to("main", "translate-text", value);
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.unminimize();
        let _ = main.set_focus();
    }
}

/// Handles the bridge addresses. Always cancels them.
fn bridge(app: &AppHandle, url: &Url) {
    let pending = app.state::<PendingTranslation>();
    match url.path() {
        "/use" => {
            let code = new_code();
            *pending.code.lock().unwrap() = Some(code.clone());
            let app = app.clone();
            // Run the reader after this navigation callback has returned.
            tauri::async_runtime::spawn(async move {
                if let Some(window) = app.get_webview_window(LABEL) {
                    let _ = window.eval(READ_SCRIPT.replace("__NONCE__", &code));
                }
            });
        }
        "/data" => {
            let query: std::collections::HashMap<_, _> = url.query_pairs().into_owned().collect();
            let expected = pending.code.lock().unwrap().take();
            if expected.is_none() || query.get("n") != expected.as_ref() {
                return; // not the reading we asked for
            }
            let Some(book_id) = pending.book.lock().unwrap().clone() else { return };
            let mut value = query
                .get("d")
                .and_then(|d| serde_json::from_str::<Value>(d).ok())
                .unwrap_or_else(|| serde_json::json!({ "error": "The translation could not be read from the page." }));
            value["book_id"] = Value::String(book_id);
            send_to_main(app, value);
        }
        _ => {}
    }
}

/// Opens Google Translate with the text in it, from `source` into English.
/// If the window is already open, it moves on to this book.
#[tauri::command]
pub async fn open_translate(app: AppHandle, book_id: String, source: String, text: String) -> Result<(), String> {
    let url = Url::parse_with_params(
        "https://translate.google.com/",
        &[("hl", "en"), ("sl", source.as_str()), ("tl", "en"), ("op", "translate"), ("text", text.as_str())],
    )
    .map_err(|e| e.to_string())?;
    {
        let pending = app.state::<PendingTranslation>();
        *pending.book.lock().unwrap() = Some(book_id);
        *pending.code.lock().unwrap() = None;
    }

    let _one = crate::OPENING.lock().unwrap_or_else(|e| e.into_inner());
    if let Some(window) = app.get_webview_window(LABEL) {
        window.navigate(url).map_err(|e| e.to_string())?;
        let _ = window.unminimize();
        return window.set_focus().map_err(|e| e.to_string());
    }

    let nav_app = app.clone();
    let popup_app = app.clone();
    WebviewWindowBuilder::new(&app, LABEL, WebviewUrl::External(url))
        .title("Google Translate in Kitab Clipper")
        .inner_size(1100.0, 760.0)
        .min_inner_size(480.0, 520.0)
        .initialization_script(BUTTON_SCRIPT)
        .on_navigation(move |url| {
            if url.host_str() == Some(BRIDGE_HOST) {
                bridge(&nav_app, url);
                return false;
            }
            if is_google(url) || !matches!(url.scheme(), "http" | "https") {
                return true;
            }
            // Anything outside Google opens in the normal web browser.
            let _ = nav_app.opener().open_url(url.as_str(), None::<&str>);
            false
        })
        .on_new_window(move |url, _features| {
            let _ = popup_app.opener().open_url(url.as_str(), None::<&str>);
            NewWindowResponse::Deny
        })
        .build()
        .map_err(|e| e.to_string())?;
    Ok(())
}
