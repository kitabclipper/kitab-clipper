//! The store window: amibookstore.us inside the app, with a "Use this book"
//! button on book pages.
//!
//! The store page gets no access to the app. It cannot call app commands
//! (the window has no permissions). Messages travel by navigation instead:
//! the page "navigates" to an address on the reserved `.invalid` domain,
//! which can never exist on the internet. `on_navigation` sees it first,
//! cancels it, and reads the request from the address. Book data is only
//! accepted when it carries the one-time code this side handed out for that
//! reading.

use std::sync::Mutex;

use serde_json::Value;
use tauri::webview::{NewWindowResponse, WebviewWindowBuilder};
use tauri::{AppHandle, Emitter, Manager, Url, WebviewUrl};
use tauri_plugin_opener::OpenerExt;

const LABEL: &str = "store";
const HOME: &str = "https://amibookstore.us/";
const BRIDGE_HOST: &str = "kitab-clipper.invalid";

#[derive(Default)]
pub struct PendingCapture(Mutex<Option<String>>);

/// Adds the "Use this book" button on product pages. Runs in the store page
/// itself, so it only sets up a button; it cannot reach the app.
const BUTTON_SCRIPT: &str = r##"
(() => {
  if (window.top !== window || !/(^|\.)amibookstore\.us$/.test(location.hostname)) return;
  const LABEL = "Use this book in Kitab Clipper";
  const add = () => {
    if (!location.pathname.includes("/products/") || document.getElementById("kitab-use")) return;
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

/// Reads the open product page: Shopify's own product data (the same data
/// search engines get), plus the Language and ISBN lines it shows.
const READ_SCRIPT: &str = r##"
(async () => {
  const send = (obj) => {
    location.href = "https://kitab-clipper.invalid/data?n=__NONCE__&d=" + encodeURIComponent(JSON.stringify(obj));
  };
  try {
    let product = null;
    for (const s of document.querySelectorAll('script[type="application/ld+json"]')) {
      try {
        const j = JSON.parse(s.textContent);
        // "@type" is "Product" on older pages and ["Product", "Book"] on newer ones.
        for (const x of Array.isArray(j) ? j : [j]) if (x && [].concat(x["@type"]).includes("Product")) product = x;
      } catch {}
    }
    if (!product) { send({ error: "This is not a book page. Open a book in the store first." }); return; }
    const text = [
      document.querySelector(".product__info-container")?.innerText ?? "",
      ...[...document.querySelectorAll(".product__accordion")].map((e) => e.innerText),
    ].join("\n");
    const field = (name) => {
      for (const m of text.matchAll(new RegExp("^[ \\t]*" + name + ":[ \\t]*(.*)$", "gmi"))) if (m[1].trim()) return m[1].trim();
      return "";
    };
    // Every picture on the page, in the store's order (front cover first,
    // then back cover and inside pages). Shopify lists them all at <page>.js;
    // the page's own product data is the fallback.
    let images = [];
    try {
      const r = await fetch(location.pathname.replace(/\/$/, "") + ".js", { credentials: "same-origin" });
      if (r.ok) images = ((await r.json()).images ?? []).map(String);
    } catch {}
    if (!images.length) images = [].concat(product.image ?? []).map((x) => (typeof x === "string" ? x : x?.url ?? "")).filter(Boolean);
    if (!images.length) images = [document.querySelector('meta[property="og:image"]')?.content ?? ""].filter(Boolean);
    images = [...new Set(images.map((x) => new URL(x, location.href).href))].slice(0, 12);
    const image = images[0] ?? "";
    const names = (v) => [].concat(v ?? []).map((a) => (typeof a === "string" ? a : a?.name ?? "")).filter(Boolean).join(", ");
    send({
      url: location.href,
      title: product.name ?? "",
      author: names(product.author),
      pages: String(product.numberOfPages ?? ""),
      description: product.description ?? "",
      image,
      images,
      language: names(product.inLanguage) || field("Language"),
      isbn: String(product.isbn ?? "") || field("ISBN"),
      // The price the page shows (Shopify's og:price tag, else the product's offer).
      price: document.querySelector('meta[property="og:price:amount"]')?.content
        ?? String([].concat(product.offers ?? [])[0]?.price ?? ""),
    });
  } catch (e) {
    send({ error: "Could not read this page: " + e });
  }
})();
"##;

pub(crate) fn new_code() -> String {
    use std::hash::{BuildHasher, Hasher};
    let mut h = std::collections::hash_map::RandomState::new().build_hasher();
    h.write_u128(std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|d| d.as_nanos()).unwrap_or(0));
    format!("{:016x}", h.finish())
}

fn is_store(url: &Url) -> bool {
    matches!(url.host_str(), Some("amibookstore.us") | Some("www.amibookstore.us"))
}

fn send_to_main(app: &AppHandle, value: Value) {
    let _ = app.emit_to("main", "store-book", value);
    if let Some(main) = app.get_webview_window("main") {
        let _ = main.unminimize();
        let _ = main.set_focus();
    }
}

/// Handles the bridge addresses. Always cancels them.
fn bridge(app: &AppHandle, url: &Url) {
    match url.path() {
        "/use" => {
            let code = new_code();
            *app.state::<PendingCapture>().0.lock().unwrap() = Some(code.clone());
            let app = app.clone();
            // Run the reader after this navigation callback has returned.
            tauri::async_runtime::spawn(async move {
                if let Some(store) = app.get_webview_window(LABEL) {
                    let _ = store.eval(READ_SCRIPT.replace("__NONCE__", &code));
                }
            });
        }
        "/data" => {
            let query: std::collections::HashMap<_, _> = url.query_pairs().into_owned().collect();
            let expected = app.state::<PendingCapture>().0.lock().unwrap().take();
            if expected.is_none() || query.get("n") != expected.as_ref() {
                return; // not the reading we asked for
            }
            let value = query
                .get("d")
                .and_then(|d| serde_json::from_str::<Value>(d).ok())
                .unwrap_or_else(|| serde_json::json!({ "error": "The page could not be read." }));
            send_to_main(app, value);
        }
        _ => {}
    }
}

#[tauri::command]
pub async fn open_store(app: AppHandle) -> Result<(), String> {
    if let Some(window) = app.get_webview_window(LABEL) {
        let _ = window.unminimize();
        return window.set_focus().map_err(|e| e.to_string());
    }

    let nav_app = app.clone();
    let popup_app = app.clone();
    WebviewWindowBuilder::new(&app, LABEL, WebviewUrl::External(HOME.parse().unwrap()))
        .title("AMI Bookstore in Kitab Clipper")
        .inner_size(1100.0, 820.0)
        .min_inner_size(480.0, 560.0)
        .initialization_script(BUTTON_SCRIPT)
        .on_navigation(move |url| {
            if url.host_str() == Some(BRIDGE_HOST) {
                bridge(&nav_app, url);
                return false;
            }
            if is_store(url) || !matches!(url.scheme(), "http" | "https") {
                return true;
            }
            // Anything outside the store opens in the normal web browser.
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
