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
      document.querySelector("main")?.innerText ?? "",
    ].join("\n");
    const field = (name) => {
      // The store lists details as name/value pairs (SKU, Language, ...).
      for (const dt of document.querySelectorAll("main dt")) {
        if (dt.textContent.trim().toLowerCase() === name.toLowerCase()) {
          const v = dt.nextElementSibling?.textContent.trim();
          if (v) return v;
        }
      }
      for (const m of text.matchAll(new RegExp("^[ \\t]*" + name + ":[ \\t]*(.*)$", "gmi"))) if (m[1].trim()) return m[1].trim();
      return "";
    };
    // Every picture on the page, in the store's order (front cover first,
    // then back cover and inside pages). Shopify lists them all at <page>.js;
    // the page's own product data is the fallback.
    let images = [], shop = null;
    try {
      const r = await fetch(location.pathname.replace(/\/$/, "") + ".js", { credentials: "same-origin" });
      if (r.ok) { shop = await r.json(); images = (shop.images ?? []).map(String); }
    } catch {}
    // Shopify gives prices in cents; "compare at" is the price before a sale.
    const variant = (shop?.variants ?? [])[0];
    const cents = (v) => (typeof v === "number" && v > 0 ? (v / 100).toFixed(2) : "");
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
      // The store's new pages give the ISBN as the barcode number (gtin).
      isbn: String(product.isbn ?? "") || field("ISBN") || String(product.gtin13 ?? product.gtin ?? ""),
      // The price the page shows (Shopify's og:price tag, else the product's offer).
      price: cents(variant?.price) || (document.querySelector('meta[property="og:price:amount"]')?.content
        ?? String([].concat(product.offers ?? [])[0]?.price ?? "")),
      was_price: cents(variant?.compare_at_price),
      // Where the author is often found when the store leaves its field empty.
      author_field: field("Author"),
      description_html: shop?.description ?? "",
      tags: (shop?.tags ?? []).map(String),
    });
  } catch (e) {
    send({ error: "Could not read this page: " + e });
  }
})();
"##;

/// Reads the price of every book in the library from the store's product
/// list (a few requests for the whole store, not one per book). `__HANDLES__`
/// is the list of the library's book pages.
const PRICES_SCRIPT: &str = r##"
(async () => {
  const send = (obj) => {
    location.href = "https://kitab-clipper.invalid/prices?n=__NONCE__&d=" + encodeURIComponent(JSON.stringify(obj));
  };
  try {
    const wanted = new Set(__HANDLES__);
    const products = [];
    for (let page = 1; page <= 40 && wanted.size; page++) {
      const r = await fetch("/products.json?limit=250&page=" + page, { credentials: "same-origin" });
      if (!r.ok) throw new Error("the store answered " + r.status);
      const list = (await r.json()).products ?? [];
      if (!list.length) break;
      for (const p of list) {
        if (!wanted.has(p.handle)) continue;
        wanted.delete(p.handle);
        const v = (p.variants ?? [])[0] ?? {};
        products.push({ handle: p.handle, price: String(v.price ?? ""), was: String(v.compare_at_price ?? "") });
      }
      await new Promise((ok) => setTimeout(ok, 400));
    }
    send({ products });
  } catch (e) {
    send({ error: "The store's prices could not be read (" + e.message + "). Try again later." });
  }
})();
"##;

/// Each check has a window of its own (this, then its one-time code): the one
/// before can take a moment to close, and two can't share a name.
const PRICES_LABEL: &str = "prices-";

/// The check under way: its one-time code and the books to look for.
#[derive(Default)]
pub struct PendingPrices(Mutex<Option<(String, Vec<String>)>>);

impl PendingPrices {
    /// Ends the check with this code. False when it is over already, or a newer one has started.
    fn finish(&self, code: &str) -> bool {
        self.0.lock().unwrap().take_if(|(current, _)| current == code).is_some()
    }
}

fn close_price_windows(app: &AppHandle) {
    for (label, window) in app.webview_windows() {
        if label.starts_with(PRICES_LABEL) {
            let _ = window.close();
        }
    }
}

/// Checks the store's prices for the library's books in a hidden window, and
/// sends what it read to the main window as "store-prices".
#[tauri::command]
pub async fn check_prices(app: AppHandle, handles: Vec<String>) -> Result<(), String> {
    let handles: Vec<String> = handles
        .into_iter()
        .filter(|h| !h.is_empty() && h.chars().all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_' || c == '%'))
        .collect();
    if handles.is_empty() {
        return Err("No books from the store to check.".into());
    }
    close_price_windows(&app);
    let code = new_code();
    let label = format!("{PRICES_LABEL}{code}");
    *app.state::<PendingPrices>().0.lock().unwrap() = Some((code.clone(), handles));
    let nav_app = app.clone();
    WebviewWindowBuilder::new(&app, &label, WebviewUrl::External(HOME.parse().unwrap()))
        .title("Checking prices")
        .visible(false)
        .on_navigation(move |url| {
            if url.host_str() == Some(BRIDGE_HOST) {
                prices_bridge(&nav_app, url);
                return false;
            }
            is_store(url)
        })
        .on_page_load(|window, payload| {
            if payload.event() != tauri::webview::PageLoadEvent::Finished || !is_store(payload.url()) {
                return;
            }
            let app = window.app_handle().clone();
            let pending = app.state::<PendingPrices>().0.lock().unwrap().clone();
            if let Some((code, handles)) = pending {
                let list = serde_json::to_string(&handles).unwrap_or_else(|_| "[]".into());
                let _ = window.eval(PRICES_SCRIPT.replace("__NONCE__", &code).replace("__HANDLES__", &list));
            }
        })
        .on_new_window(|_url, _features| NewWindowResponse::Deny)
        .build()
        .map_err(|e| e.to_string())?;
    // Give up after two minutes if the store never answers.
    let app2 = app.clone();
    tauri::async_runtime::spawn(async move {
        std::thread::sleep(std::time::Duration::from_secs(120));
        if app2.state::<PendingPrices>().finish(&code) {
            let _ = app2.emit_to("main", "store-prices", serde_json::json!({ "error": "The store did not answer. Try again later." }));
            close_price_windows(&app2);
        }
    });
    Ok(())
}

fn prices_bridge(app: &AppHandle, url: &Url) {
    if url.path() != "/prices" {
        return;
    }
    let query: std::collections::HashMap<_, _> = url.query_pairs().into_owned().collect();
    // Only the answer to the check this side started counts.
    if !query.get("n").is_some_and(|code| app.state::<PendingPrices>().finish(code)) {
        return;
    }
    let value = query
        .get("d")
        .and_then(|d| serde_json::from_str::<Value>(d).ok())
        .unwrap_or_else(|| serde_json::json!({ "error": "The prices could not be read." }));
    let _ = app.emit_to("main", "store-prices", value);
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        close_price_windows(&app);
    });
}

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
    let _one = crate::OPENING.lock().unwrap_or_else(|e| e.into_inner());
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

#[cfg(test)]
mod tests {
    use super::PendingPrices;

    #[test]
    fn an_old_price_check_never_ends_a_newer_one() {
        let pending = PendingPrices::default();
        *pending.0.lock().unwrap() = Some(("new".into(), vec![]));
        assert!(!pending.finish("old")); // the old check's two minutes are up, or its answer came late
        assert!(pending.finish("new"));
        assert!(!pending.finish("new"));
    }
}
