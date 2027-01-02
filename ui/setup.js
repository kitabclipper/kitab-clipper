// Kitab Clipper Setup: install, or remove when started with --uninstall.

const tauri = window.__TAURI__;
const invoke = tauri.core.invoke;
const $ = (id) => document.getElementById(id);
const sections = ["s-loading", "s-install", "s-working", "s-done", "s-remove", "s-removed", "s-error"];

let info = null;
let dir = "";

function show(id, focus) {
  for (const s of sections) $(s).hidden = s !== id;
  const target = focus ? $(focus) : $(id).querySelector("button.btn-primary");
  target?.focus();
}

function fatal(message) {
  $("fatal-error").textContent = message;
  show("s-error");
}

const quit = () => tauri.window.getCurrentWindow().close();

async function start() {
  try {
    info = await invoke("setup_info");
  } catch (err) {
    return fatal(String(err));
  }
  if (info.mode === "error") return fatal(info.error);
  dir = info.dir;
  if (info.mode === "uninstall") {
    $("remove-dir").textContent = dir;
    $("delete-data-row").hidden = !info.has_data;
    $("remove-note").hidden = !info.has_data;
    if (info.has_data) $("delete-data-label").textContent = `Also delete my books, videos, recordings and saved keys (${info.data_mb >= 1000 ? `${(info.data_mb / 1000).toFixed(1)} GB` : `${info.data_mb} MB`})`;
    return show("s-remove");
  }
  $("install-dir").textContent = dir;
  $("install-size").textContent = `Needs about ${(info.size_mb / 1000).toFixed(1)} GB of space. No administrator rights needed.`;
  if (info.existing) {
    $("install-heading").textContent = `Update Kitab Clipper to version ${info.version}`;
    $("install-lead").textContent = "Kitab Clipper is already installed here. Your books, videos, recordings and settings are kept; only the program is replaced.";
    $("install-go").textContent = "Update";
  }
  show("s-install");
}

$("change-dir").addEventListener("click", async () => {
  const picked = await tauri.dialog.open({ directory: true, multiple: false, defaultPath: dir });
  if (!picked) return;
  // Install into its own folder inside the one picked.
  dir = /[\\/]Kitab Clipper[\\/]?$/i.test(picked) ? picked : `${picked.replace(/[\\/]+$/, "")}\\Kitab Clipper`;
  $("install-dir").textContent = dir;
});

$("install-go").addEventListener("click", async () => {
  $("install-error").hidden = true;
  $("working-heading").textContent = info.existing ? "Updating…" : "Installing…";
  $("bar").value = 0;
  $("working-step").textContent = "Starting…";
  show("s-working", "bar");
  try {
    await invoke("install", { dir, desktop: $("desktop-link").checked });
  } catch (err) {
    $("install-error").textContent = String(err);
    $("install-error").hidden = false;
    return show("s-install", "install-go");
  }
  if (info.existing) $("done-heading").textContent = "Kitab Clipper is updated";
  show("s-done", "done-open");
});

tauri.event.listen("setup-progress", (e) => {
  const { done, total, step } = e.payload;
  const pct = Math.min(100, Math.round((done / total) * 100));
  $("bar").value = pct;
  $("working-step").textContent = `${step} ${pct}%`;
});

$("done-open").addEventListener("click", async () => {
  try {
    await invoke("open_app", { dir });
  } catch (err) {
    $("done-lead").textContent = `Kitab Clipper could not be opened: ${err}. Use the Start menu shortcut instead.`;
  }
});

$("remove-go").addEventListener("click", async () => {
  const deleting = $("delete-data").checked;
  if (deleting && !(await ask("Delete your books, videos, recordings and saved keys for good? This cannot be undone.", "Delete everything"))) return;
  $("remove-error").hidden = true;
  $("remove-go").disabled = true;
  $("remove-go").textContent = "Removing…";
  try {
    await invoke("uninstall", { dir, deleteData: deleting });
  } catch (err) {
    $("remove-error").textContent = String(err);
    $("remove-error").hidden = false;
    $("remove-go").disabled = false;
    $("remove-go").textContent = "Remove";
    return;
  }
  $("removed-lead").textContent = deleting || !info.has_data
    ? "The app and its shortcuts are gone."
    : `The app and its shortcuts are gone. Your books, videos and recordings are still in ${dir}\\data.`;
  show("s-removed", "removed-close");
});

for (const id of ["install-cancel", "done-close", "remove-cancel", "removed-close", "error-close"]) {
  $(id).addEventListener("click", quit);
}

start();
