// Kitab Clipper window logic. Every book and video action goes through the
// Python engine via the Rust `engine` command; this file only manages screens.

const tauri = window.__TAURI__;
const invoke = tauri.core.invoke;
const assetUrl = (p) => tauri.core.convertFileSrc(p);

const $ = (id) => document.getElementById(id);

const state = {
  books: [],
  selected: null,
  voices: [],
  rendering: false,
  blocked: false,
  settings: null,
  languages: { en: "English", ur: "Urdu", ar: "Arabic", es: "Spanish" },
};

const RTL = new Set(["ur", "ar", "fa"]);

const VOICE_GROUPS = {
  recommended: "Recommended",
  elevenlabs: "ElevenLabs, male (online)",
  "deepgram-flux": "Deepgram Flux, male (online, newest)",
  "deepgram-m": "Deepgram, male (online)",
  "deepgram-f": "Deepgram, female (online)",
  native: "Voices for this language",
  plugin: "Added voices",
  blend: "Blends, male",
  af: "American, female",
  am: "American, male",
  bf: "British, female",
  bm: "British, male",
};
const DEFAULT_VOICE = "am_michael"; // without an online voice's key
// The recommended voices, best first: each is listed once its key is saved,
// and the first one listed is used until another voice is chosen.
const BRIAN = "elevenlabs:brian";
const KARIM = "deepgram:flux:karim";
const RECOMMENDED = [BRIAN, KARIM];
const recommendedVoice = (voices) => RECOMMENDED.find((id) => voices.some((v) => v.id === id));
const startingVoice = (voices) => recommendedVoice(voices) ?? DEFAULT_VOICE;

const SOURCE_LABEL = {
  store: "from the store",
  manual: "entered by hand",
  google: "from Google Books",
  translated: "translated",
};

function engine(args, input) {
  return invoke("engine", { args, input: input ?? null });
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  for (const c of children) node.append(c);
  return node;
}

function selectedLayout() {
  return document.querySelector('input[name="layout"]:checked').value;
}

function selectedLength() {
  return Number(document.querySelector('input[name="length"]:checked').value);
}

// Full blurb is sent as 180: as long as the book needs, up to 3 minutes.
const FULL_LENGTH = 180;

// "30-second" or "full-length", for labels such as "Make a 30-second video".
function lengthLabel(n = selectedLength()) {
  return n === FULL_LENGTH ? "full-length" : `${n}-second`;
}

// "30 seconds" or "3 minutes", for messages about what fits.
function lengthWords(n = selectedLength()) {
  return n === FULL_LENGTH ? "3 minutes" : `${n} seconds`;
}

// ---------- Library ----------

async function loadLibrary(selectId) {
  $("library-status").textContent = "Loading your books…";
  $("library-status").hidden = false;
  $("load-error").hidden = true;
  try {
    state.books = await engine(["list"]);
  } catch (err) {
    $("library-status").textContent = "";
    $("load-error-text").textContent = String(err);
    $("load-error").hidden = false;
    $("empty-state").hidden = true;
    $("book-view").hidden = true;
    return;
  }

  renderLibrary();
  if (!state.books.length) {
    $("library-status").textContent = "Nothing here yet.";
    $("empty-state").hidden = false;
    $("book-view").hidden = true;
    return;
  }
  $("library-status").hidden = true;
  $("empty-state").hidden = true;
  const keep = selectId ?? state.selected?.book_id;
  const next = state.books.find((b) => b.book_id === keep && !b.error) ?? state.books.find((b) => !b.error);
  if (next) selectBook(next.book_id);
}

const POST_SITES = ["tiktok", "instagram", "whatsapp", "youtube", "drive"];
const SITE_NAMES = { tiktok: "TikTok", instagram: "Instagram", whatsapp: "WhatsApp", youtube: "YouTube", drive: "Google Drive" };

// "Posted to TikTok and YouTube" under a book in the library, from any length.
function postedLine(book) {
  const sites = new Set((book.renders ?? []).flatMap((r) => r.posted ?? []));
  const names = POST_SITES.filter((s) => sites.has(s)).map((s) => SITE_NAMES[s]);
  const list = names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names.at(-1)}` : names[0];
  return names.length ? `Posted to ${list}` : "";
}

function renderLibrary() {
  renderListPick();
  const list = $("book-list");
  list.replaceChildren();
  for (const book of state.books) {
    const btn = el("button", { type: "button", className: "book-item" });
    btn.dataset.id = book.book_id;
    if (book.error) {
      btn.classList.add("broken");
      const name = book.title?.value ?? book.book_id;
      btn.append(el("span"), el("span", {}, el("span", { className: "t", textContent: name }), el("span", { className: "a", textContent: book.error })));
      if (book.cover_changed) {
        btn.setAttribute("aria-label", `${name}: cover needs replacing. Open to replace it.`);
        btn.addEventListener("click", () => openBookDialog("repair", book));
      } else {
        btn.disabled = true;
      }
    } else {
      btn.append(
        el("img", { src: assetUrl(book.cover_path), alt: "" }),
        el("span", {},
          el("span", { className: "t", textContent: book.title.value }),
          el("span", { className: "a", textContent: book.author.value }),
          el("span", { className: "posted", textContent: postedLine(book) })),
      );
      btn.addEventListener("click", () => selectBook(book.book_id));
    }
    list.append(el("li", {}, btn));
  }
}

function selectBook(id) {
  const book = state.books.find((b) => b.book_id === id);
  if (!book) return;
  state.selected = book;
  showLengths();
  showLanguageChoice(book);
  if (state.voicesLanguage !== undefined && state.voicesLanguage !== spokenLanguage()) loadVoices();
  updateOutroNote();
  updateOwnVoice();
  stopSample();
  $("voice-play-note").textContent = "";
  for (const item of document.querySelectorAll(".book-item")) {
    item.setAttribute("aria-current", String(item.dataset.id === id));
  }

  $("book-view").hidden = false;
  $("cover-img").src = assetUrl(book.cover_path);
  $("cover-img").alt = `Cover of ${book.title.value}`;
  const own = book.pictures ?? [];
  $("book-own-pics").hidden = !own.length;
  $("book-own-pics-list").replaceChildren(
    ...own.map((p, i) => el("li", {}, el("img", { src: assetUrl(p.thumb ?? p.path), alt: `Picture ${i + 2} of the book`, loading: "lazy" }))),
  );
  $("book-title").textContent = book.title.value;
  $("book-byline").textContent = book.author.value ? `by ${book.author.value}` : "Author unknown";

  const facts = $("book-facts");
  facts.replaceChildren();
  if (book.pages.value) facts.append(el("li", {}, el("strong", { textContent: `${book.pages.value} pages` })));
  if (book.price && book.was_price) facts.append(el("li", {}, el("strong", { textContent: `On sale: ${book.price}, was ${book.was_price}` })));
  else if (book.price) facts.append(el("li", { textContent: book.price }));
  const sources = new Set(["title", "author", "pages", "blurb"].map((f) => book[f].source));
  facts.append(el("li", { textContent: `Details ${[...sources].map((s) => SOURCE_LABEL[s] ?? s).join(", ")}` }));

  fillWarnings($("book-warnings"), book.warnings);
  showTranslation(book);
  showLookup(book);
  showHistory(book);
  $("render-progress").textContent = "";
  $("render-progress").classList.remove("is-error");
  showExistingRender();
  updateRenderLabel();
  refreshPreview();
  showEstimate();
}

function fillWarnings(list, warnings) {
  list.replaceChildren(...warnings.map((w) => el("li", { textContent: w })));
  list.hidden = warnings.length === 0;
}

// ---------- Spoken preview ----------

let previewToken = 0;

async function refreshPreview() {
  const book = state.selected;
  if (!book) return;
  const token = ++previewToken;
  const box = $("spoken-preview");
  box.replaceChildren(el("p", { className: "muted", textContent: "Working out what fits…" }));
  try {
    const data = await engine(["preview", book.book_id, String(selectedLength()), videoLanguage()]);
    if (token !== previewToken) return;
    setBlocked(Boolean(data.blocked));  // only English from a translation can be blocked
    if (data.blocked) {
      box.replaceChildren(el("p", { className: "muted", textContent: "Nothing to read yet. Approve the English translation above and the script appears here." }));
      return;
    }
    const parts = [el("p", { className: "intro", textContent: data.intro.join(" "), dir: "auto" })];
    if (data.kept.length) parts.push(el("p", { textContent: data.kept.join(" "), dir: "auto" }));
    const leftOut = data.all.slice(data.kept.length);
    if (!data.kept.length) {
      parts.push(el("p", { className: "cut", textContent: `The first sentence is too long for ${lengthWords()}. Try a longer video.` }));
    }
    if (leftOut.length) {
      parts.push(el("p", { className: "cut", textContent: `Left out to fit ${lengthWords()}` }));
      parts.push(el("p", { className: "left-out", textContent: leftOut.join(" ") }));
    }
    box.replaceChildren(...parts);
  } catch (err) {
    if (token !== previewToken) return;
    box.replaceChildren(el("p", { className: "progress is-error", textContent: `Could not build the preview: ${err}` }));
  }
}

// ---------- Language of the video (milestone 11) ----------

// "en" (English; translated for a book in another language) or "native"
// (the book's own language, from its own text).
function videoLanguage() {
  const book = state.selected;
  if (!book || book.language === "en") return "en";
  return document.querySelector('input[name="video-language"]:checked')?.value === "native" ? "native" : "en";
}
const nativeFlag = () => videoLanguage() === "native";
const spokenLanguage = () => (nativeFlag() ? state.selected.language : "en");

function showLanguageChoice(book) {
  const other = book.language !== "en";
  $("language-choice").hidden = !other;
  if (!other) {
    $("language-note").hidden = true;
    return;
  }
  $("native-label").textContent = `${book.language_name}, its own words`;
  const saved = localStorage.getItem(`kc-lang-${book.book_id}`) ?? "en";
  for (const r of document.querySelectorAll('input[name="video-language"]')) r.checked = r.value === saved;
  updateVideoLanguageNote();
}

function updateVideoLanguageNote() {
  const book = state.selected;
  const note = $("language-note");
  if (!book || book.language === "en") {
    note.hidden = true;
    return;
  }
  note.hidden = false;
  const hasVoice = (state.voices ?? []).some((v) => v.group === "native");
  note.textContent = nativeFlag()
    ? `Made from the book's own ${book.language_name} text, with ${book.language_name} captions and no translation.` +
      (hasVoice ? "" : ` There is no built-in ${book.language_name} voice, so it is read with your own recording.`)
    : `Read in English from the approved translation, and labelled "Translated from ${book.language_name}".`;
}

for (const radio of document.querySelectorAll('input[name="video-language"]')) {
  radio.addEventListener("change", async () => {
    const book = state.selected;
    if (!book) return;
    localStorage.setItem(`kc-lang-${book.book_id}`, radio.value);
    stopSample();
    await loadVoices();
    refreshPreview();
    showExistingRender();
  });
}

// ---------- Voices ----------

const voiceKey = () => (spokenLanguage() === "en" ? "kc-voice" : `kc-voice-${spokenLanguage()}`);

// Brian and Karim first, in a group of their own, then the rest in their groups.
function groupVoices(voices) {
  const groups = {};
  const best = RECOMMENDED.map((id) => voices.find((v) => v.id === id)).filter(Boolean);
  if (best.length) groups.recommended = best;
  for (const v of voices) if (!best.includes(v)) (groups[v.group] ??= []).push(v);
  return groups;
}

const voiceGroup = (group, voices) => el("optgroup", { label: VOICE_GROUPS[group] ?? group },
  ...voices.map((v) => el("option", { value: v.id, textContent: v.label })));

// The voices on show, each with Play. Every other voice is in the full list
// under "Advanced voice options"; that list holds the choice for both.
const PICKS = [
  { id: BRIAN, name: "Brian", key: "elevenlabs_api_key", needs: "ElevenLabs", note: "Online, about 9 US cents for a 60-second video" },
  { id: KARIM, name: "Karim", key: "deepgram_api_key", needs: "Deepgram", note: "Online, about 2 to 9 US cents a video. Says Islamic names well" },
  { id: DEFAULT_VOICE, name: "Michael", note: "On this computer: free, works offline, less natural" },
];
const PICKERS = {
  main: { select: "voice-select", box: "voice-picks", note: "voice-play-note", more: "voice-more" },
  list: { select: "list-voice", box: "list-voice-picks", note: "list-voice-play-note", more: "list-voice-more" },
};

function pickRows(voices, language, chosen, box) {
  const rows = language === "en"
    ? PICKS.map((p) => ({ ...p, missing: !voices.some((v) => v.id === p.id) }))
    : voices.slice(0, 3).map((v) => ({ id: v.id, name: v.label, note: "" }));
  // A voice chosen from the full list joins the others, and stays when another is picked.
  const shown = (id) => rows.some((p) => p.id === id);
  if (voices.some((v) => v.id === chosen) && !shown(chosen)) box.dataset.extra = chosen;
  const extra = voices.find((v) => v.id === box.dataset.extra);
  if (extra && !shown(extra.id)) {
    rows.push({ id: extra.id, name: extra.label, note: language === "en" ? "May say Islamic names wrong" : "" });
  }
  return rows;
}

function showPicks(which, voices, language = "en") {
  const { select: selectId, box: boxId, note, more } = PICKERS[which];
  const select = $(selectId);
  const box = $(boxId);
  const hadFocus = box.contains(document.activeElement);
  if (box.contains(sample.button)) stopSample();
  const rows = pickRows(voices, language, select.value, box);
  box.replaceChildren(...rows.map((p) => {
    const radio = el("input", { type: "radio", name: boxId, value: p.id, checked: p.id === select.value, disabled: Boolean(p.missing) });
    radio.addEventListener("change", () => {
      select.value = p.id;
      select.dispatchEvent(new Event("change", { bubbles: true }));
    });
    const button = el("button", { type: "button", className: p.missing ? "btn" : "btn play-btn", textContent: p.missing ? "Add key" : "Play" });
    button.setAttribute("aria-label", p.missing ? `Add a key for ${p.name}` : `Play ${p.name}`);
    button.addEventListener("click", () => (p.missing ? openSettings(p.key) : playSample(p.id, button, $(note))));
    return el("div", { className: `voice-pick${radio.checked ? " is-current" : ""}` },
      el("label", {}, radio, el("span", {},
        el("span", { className: "voice-name", textContent: p.name }),
        el("span", { className: "fine-print", textContent: p.missing ? `Needs a key from ${p.needs}` : p.note }))),
      button);
  }));
  if (hadFocus) box.querySelector("input:checked")?.focus();
  $(more).hidden = voices.every((v) => rows.some((p) => p.id === v.id));
}

// After a key is added or removed: both screens read their voices again.
async function reloadVoices() {
  listState.voicesLoaded = false;
  await loadVoices();
  if (onLists()) await loadListVoices();
}

async function loadVoices() {
  const select = $("voice-select");
  const language = spokenLanguage();
  try {
    state.voices = await engine(["voices", language]);
    state.voicesLanguage = language;
  } catch (err) {
    select.replaceChildren(el("option", { textContent: "Voices unavailable" }));
    $("voice-picks").textContent = "Voices unavailable";
    $("render-progress").textContent = `The voice could not be loaded: ${err}`;
    $("render-progress").classList.add("is-error");
    return;
  }
  const groups = groupVoices(state.voices);
  select.replaceChildren(
    ...(groups.recommended ? [voiceGroup("recommended", groups.recommended)] : []),
    el("optgroup", { label: "Your voice" }, el("option", { value: "recording", textContent: "My own recording" })),
  );
  for (const [group, voices] of Object.entries(groups)) {
    if (group !== "recommended") select.append(voiceGroup(group, voices));
  }
  // English starts on the default voice; another language on its first
  // voice, or your own recording when there is no voice for it.
  const fallback = language === "en" ? startingVoice(state.voices) : state.voices[0]?.id ?? "recording";
  select.value = localStorage.getItem(voiceKey()) ?? fallback;
  if (!select.value) select.value = fallback;
  select.disabled = false;
  state.voiceSearch?.main();
  showPicks("main", state.voices, language);
  updateVideoLanguageNote();
  updateOwnVoice();
}

$("voice-select").addEventListener("change", (e) => {
  localStorage.setItem(voiceKey(), e.target.value);
  stopSample();
  $("voice-play-note").textContent = "";
  showPicks("main", state.voices ?? [], spokenLanguage());
});

let voiceBeforeOwn = null;
$("own-voice-pick").addEventListener("click", () => {
  const select = $("voice-select");
  const back = voiceBeforeOwn ?? startingVoice(state.voices ?? []);
  if (!usingOwnVoice()) voiceBeforeOwn = select.value;
  select.value = usingOwnVoice() ? back : "recording";
  if (!select.value) select.value = state.voices?.[0]?.id ?? "recording";
  select.dispatchEvent(new Event("change", { bubbles: true }));
});

// ---------- Voice search ----------
// A dropdown cannot hold a search box, so a box above it narrows the list:
// every word typed must appear in the voice's name, accent or group
// ("karim", "british deepgram"). The chosen voice always stays in the list,
// so filtering never changes which voice is used.

function voiceMatches(option, terms) {
  const words = `${option.textContent} ${option.closest("optgroup")?.label ?? ""}`.toLowerCase();
  return terms.every((t) => words.includes(t));
}

// Narrows the list and returns the first matching voice (or null).
function filterVoices(select, query, note) {
  const terms = query.toLowerCase().split(/\s+/).filter(Boolean);
  let shown = 0;
  let total = 0;
  let first = null;
  for (const group of select.querySelectorAll("optgroup")) {
    let any = false;
    for (const option of group.querySelectorAll("option")) {
      total += 1;
      const match = voiceMatches(option, terms);
      if (match) {
        shown += 1;
        first ??= option;
      }
      option.hidden = !(match || option.selected);
      any ||= !option.hidden;
    }
    group.hidden = !any;
  }
  if (!terms.length) note.textContent = "";
  else if (!shown) note.textContent = "No voice matches. Try a name (Brian, Karim), an accent (British, Indian), ElevenLabs or Deepgram.";
  else note.textContent = `${shown} of ${total} voices match. Enter picks the first.`;
  return terms.length ? first : null;
}

function wireVoiceSearch(searchId, selectId, noteId) {
  const search = $(searchId);
  const select = $(selectId);
  const note = $(noteId);
  const run = () => filterVoices(select, search.value, note);
  search.addEventListener("input", run);
  search.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && search.value) {
      e.preventDefault();
      e.stopPropagation(); // clear the search, not close a dialog
      search.value = "";
      run();
    } else if (e.key === "Enter") {
      e.preventDefault();
      const option = run();
      if (option && option.value !== select.value) {
        select.value = option.value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
        run();
        note.textContent = `Chosen: ${option.textContent}.`;
      }
    }
  });
  select.addEventListener("change", run);
  return run;
}

// Kept on state so the loaders, defined earlier, can call them at any time.
state.voiceSearch = {
  main: wireVoiceSearch("voice-search", "voice-select", "voice-search-note"),
  list: wireVoiceSearch("list-voice-search", "list-voice", "list-voice-search-note"),
};

// ---------- Hear the voices (a sample of any voice before choosing it) ----------

// One player for every sample, so only one voice speaks at a time.
const sample = { player: new Audio(), playing: null, button: null, token: 0, paths: {}, bookKey: null };

function sampleBookKey() {
  return `${state.selected?.book_id ?? ""}:${sampleNative()}`;
}
const onLists = () => !$("lists-panel").hidden;
const sampleNative = () => !onLists() && nativeFlag(); // list videos are always in English
const samplePayload = (extra = {}) => JSON.stringify({ book_id: state.selected?.book_id ?? "", native: sampleNative(), ...extra });

function resetSampleButton() {
  if (sample.button) {
    sample.button.textContent = "Play";
    sample.button.removeAttribute("aria-busy");
    sample.button.classList.remove("is-playing");
  }
  sample.playing = null;
  sample.button = null;
}

function stopSample() {
  sample.token++;
  sample.player.pause();
  resetSampleButton();
}

sample.player.addEventListener("ended", resetSampleButton);

const voiceLabel = (id) => [...(state.voices ?? []), ...(listState.voices ?? [])].find((v) => v.id === id)?.label ?? id;

// Plays the voice's sample, making it first if needed. Pressing the same
// button again stops it.
async function playSample(id, button, note) {
  if (sample.playing === id && sample.button === button) return stopSample();
  stopSample();
  const token = sample.token;
  sample.playing = id;
  sample.button = button;
  if (sample.bookKey !== sampleBookKey()) {
    sample.paths = {}; // samples read the open book, so a new book needs new ones
    sample.making = {};
    sample.bookKey = sampleBookKey();
  }
  note.classList.remove("is-error");
  let path = sample.paths[id];
  if (!path) {
    button.textContent = "Making…";
    button.setAttribute("aria-busy", "true");
    note.textContent = `Making a sample of ${voiceLabel(id)}. This takes a few seconds the first time.`;
    try {
      // One request per voice at a time: pressing Play again while a sample
      // is still being made waits for that one (an online voice is paid per
      // request, so it must never be asked twice for the same sample).
      sample.making ??= {};
      const pending = sample.making[id] ??= engine(["voice-samples"], samplePayload({ voice: id }))
        .finally(() => { delete sample.making[id]; });
      ({ path } = await pending);
      sample.paths[id] = path;
    } catch (err) {
      if (token !== sample.token) return;
      resetSampleButton();
      note.textContent = `The sample could not be made: ${err}`;
      note.classList.add("is-error");
      return;
    }
    if (token !== sample.token) return; // another Play was pressed meanwhile
  }
  button.removeAttribute("aria-busy");
  button.textContent = "Stop";
  button.classList.add("is-playing");
  note.textContent = `Playing ${voiceLabel(id)}.`;
  sample.player.src = assetUrl(path); // each book's samples have their own folder, so no cache-busting needed
  sample.player.play().catch((err) => {
    resetSampleButton();
    note.textContent = `The sample could not play: ${err.message ?? err}`;
    note.classList.add("is-error");
  });
}

async function compareVoices(selectId, all) {
  const dialog = $("voices-dialog");
  const list = $("voices-list");
  const progress = $("voices-progress");
  list.replaceChildren();
  $("voices-text").textContent = "";
  progress.textContent = "Loading the voices…";
  progress.classList.remove("is-error");
  dialog.showModal();
  let data;
  try {
    // Lists which samples already exist; nothing is recorded until Play.
    data = await engine(["voice-samples"], samplePayload());
  } catch (err) {
    progress.textContent = `The voices could not be loaded: ${err}`;
    progress.classList.add("is-error");
    return;
  }
  if (sample.bookKey !== sampleBookKey()) sample.bookKey = sampleBookKey();
  sample.paths = Object.fromEntries(Object.entries(data.samples).filter(([, p]) => p));
  progress.textContent = "";
  $("voices-text").textContent = `Each voice reads: “${data.text}”`;

  const select = $(selectId);
  const current = select.value;
  const groups = {};
  for (const v of all) (groups[v.group] ??= []).push(v);
  for (const [group, voices] of Object.entries(groups)) {
    const ul = el("ul", { className: "voices-group" });
    for (const v of voices) {
      const play = el("button", { type: "button", className: "btn play-btn", textContent: "Play" });
      play.setAttribute("aria-label", `Play ${v.label}`);
      play.addEventListener("click", () => playSample(v.id, play, progress));
      const pick = el("button", { type: "button", className: "btn btn-quiet pick-btn" });
      const mark = (isCurrent) => {
        pick.textContent = isCurrent ? "Your voice" : "Use this voice";
        pick.disabled = isCurrent;
        pick.setAttribute("aria-label", isCurrent ? `${v.label} is your voice` : `Use ${v.label} for videos`);
        pick.closest("li")?.classList.toggle("is-current", isCurrent);
      };
      pick.addEventListener("click", () => {
        select.value = v.id;
        select.dispatchEvent(new Event("change", { bubbles: true }));
        for (const li of list.querySelectorAll("li")) li.dispatchEvent(new CustomEvent("voice-chosen", { detail: v.id }));
        progress.classList.remove("is-error");
        progress.textContent = `${v.label} will read your videos from now on.`;
      });
      const li = el("li", {}, el("span", { className: "voice-name", textContent: v.label }), play, pick);
      li.addEventListener("voice-chosen", (e) => mark(e.detail === v.id));
      ul.append(li);
      mark(v.id === current);
    }
    list.append(el("h3", { className: "voices-heading", textContent: VOICE_GROUPS[group] ?? group }), ul);
  }
  list.querySelector(".is-current .play-btn")?.focus();
}

$("compare-voices").addEventListener("click", () => compareVoices("voice-select", state.voices ?? []));
$("list-compare-voices").addEventListener("click", () => compareVoices("list-voice", listState.voices ?? []));

$("voices-close").addEventListener("click", () => $("voices-dialog").close());
$("voices-dialog").addEventListener("close", stopSample);

// ---------- Your own voice (milestone 9: record with a teleprompter) ----------

// The take for the open book and length, as the engine reports it:
// {state: none|fits|quicken|too_long|outdated, script, room, seconds, over, audio}
let ownVoice = null;
let ownVoiceToken = 0;

const usingOwnVoice = () => $("voice-select").value === "recording";
const outroSetting = () => ($("outro-check").checked ? "on" : "off");

function secs(n) {
  return `${Number(n).toFixed(1)} seconds`;
}

function ownVoiceMessage(s) {
  const len = selectedLength();
  switch (s.state) {
    case "none":
      return `No recording of this book for ${len} seconds yet. The teleprompter shows exactly what to read, with room for ${secs(s.room)}.`;
    case "fits":
      return `Your recording: ${secs(s.seconds)}. It fits.`;
    case "quicken":
      return `Your recording: ${secs(s.seconds)}, ${secs(s.over)} over. It will be played slightly faster to fit, with your pitch kept.`;
    case "too_long":
      return `Your recording is ${secs(s.over)} too long for a ${lengthLabel(len)} video. Record again a little faster, or choose a longer video.`;
    case "outdated":
      return "The words changed since you recorded: the blurb was edited, or the outro was switched. Record again so your voice matches the captions.";
    default:
      return "";
  }
}

const ownVoiceReady = () => !usingOwnVoice() || ["fits", "quicken"].includes(ownVoice?.state);

async function updateOwnVoice() {
  const panel = $("own-voice");
  panel.hidden = !usingOwnVoice() || !state.selected;
  $("own-voice-pick").setAttribute("aria-pressed", String(usingOwnVoice()));
  if (panel.hidden) {
    updateRenderLabel();
    return;
  }
  const token = ++ownVoiceToken;
  $("own-voice-status").textContent = "Checking your recording…";
  try {
    const s = await engine(["recording-status"], JSON.stringify({
      book_id: state.selected.book_id, length: selectedLength(), outro: outroSetting(), native: nativeFlag(),
    }));
    if (token !== ownVoiceToken) return; // the book or length changed meanwhile
    ownVoice = s;
    $("own-voice-status").textContent = ownVoiceMessage(s);
    $("own-voice-status").classList.toggle("is-error", ["too_long", "outdated"].includes(s.state));
    const audio = $("own-voice-audio");
    audio.hidden = !s.audio || s.state === "outdated";
    if (!audio.hidden) audio.src = `${assetUrl(s.audio)}?v=${Date.now()}`;
    $("record-btn").textContent = s.state === "none" ? "Record with teleprompter" : "Record again";
  } catch (err) {
    if (token !== ownVoiceToken) return;
    ownVoice = null;
    $("own-voice-status").textContent = String(err);
    $("own-voice-status").classList.add("is-error");
  }
  updateRenderLabel();
}

$("voice-select").addEventListener("change", updateOwnVoice);
$("outro-check").addEventListener("change", updateOwnVoice);
for (const radio of document.querySelectorAll('input[name="length"]')) radio.addEventListener("change", updateOwnVoice);

async function saveTake(payload, busyTarget) {
  busyTarget.textContent = "Saving your recording…";
  const s = await engine(["save-recording"], JSON.stringify({
    book_id: state.selected.book_id, length: selectedLength(), outro: outroSetting(), native: nativeFlag(), ...payload,
  }));
  await updateOwnVoice();
  return s;
}

$("record-file-btn").addEventListener("click", async () => {
  const path = await tauri.dialog.open({
    multiple: false,
    directory: false,
    filters: [{ name: "Recording", extensions: ["mp3", "m4a", "wav", "webm", "ogg", "opus", "aac", "flac", "mp4"] }],
  });
  if (!path) return;
  const button = $("record-file-btn");
  button.setAttribute("aria-busy", "true");
  try {
    await saveTake({ path }, $("own-voice-status"));
  } catch (err) {
    $("own-voice-status").textContent = String(err);
    $("own-voice-status").classList.add("is-error");
  } finally {
    button.removeAttribute("aria-busy");
  }
});

// ----- The teleprompter -----

const prompter = {
  phase: "idle", // idle | countdown | recording | review | saving
  stream: null,
  recorder: null,
  chunks: [],
  blob: null,
  started: 0,
  raf: 0,
  pace: 1,
  audioCtx: null,
  analyser: null,
  countdown: 0,
};

function prompterSet(phase) {
  prompter.phase = phase;
  const main = $("prompter-main");
  main.disabled = phase === "saving";
  main.textContent = {
    idle: "Start recording",
    countdown: "Cancel",
    recording: "Stop",
    review: "Use this take",
    saving: "Saving…",
  }[phase];
  main.classList.toggle("is-live", phase === "recording");
  $("prompter-retry").hidden = phase !== "review";
  $("prompter-playback").hidden = phase !== "review";
  $("prompter-count").hidden = phase !== "countdown";
}

function prompterClock(elapsed) {
  const room = ownVoice?.room ?? 0;
  const clock = $("prompter-clock");
  clock.textContent = `${elapsed.toFixed(1)} of ${room.toFixed(1)} seconds`;
  clock.classList.toggle("is-over", elapsed > room);
}

function stopMic() {
  cancelAnimationFrame(prompter.raf);
  prompter.stream?.getTracks().forEach((t) => t.stop());
  prompter.stream = null;
  prompter.audioCtx?.close();
  prompter.audioCtx = null;
  prompter.analyser = null;
  $("mic-level").style.width = "0%";
}

function micError(err) {
  const name = err?.name ?? "";
  if (name === "NotAllowedError") return "Microphone access was blocked. Allow it when Windows asks, or use an audio file instead.";
  if (name === "NotFoundError") return "No microphone was found. Plug one in, or use an audio file recorded on your phone.";
  return `The microphone could not start: ${err?.message ?? err}`;
}

async function openPrompter() {
  if (!ownVoice?.script) await updateOwnVoice();
  if (!ownVoice?.script) return;
  const text = $("prompter-text");
  // dir="auto" lays out Urdu and Arabic lines right to left.
  text.replaceChildren(...ownVoice.script.map((line) => el("p", { textContent: line, dir: "auto" })));
  text.scrollTop = 0;
  $("prompter-hint").textContent =
    `Read at a calm, natural pace. The words scroll on their own; use Slower or Faster, or scroll yourself. You have ${secs(ownVoice.room)}.` +
    (ownVoice.dropped ? ` The last ${ownVoice.dropped} sentence(s) of the blurb are left out to fit.` : "");
  $("prompter-error").hidden = true;
  prompter.pace = 1;
  prompterClock(0);
  prompterSet("idle");
  $("prompter-dialog").showModal();
  $("prompter-main").focus();
}

$("record-btn").addEventListener("click", openPrompter);

async function startCountdown() {
  $("prompter-error").hidden = true;
  try {
    prompter.stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: false, noiseSuppression: true, autoGainControl: true },
    });
  } catch (err) {
    $("prompter-error").textContent = micError(err);
    $("prompter-error").hidden = false;
    return;
  }
  // The level meter shows the microphone hears you before you start.
  prompter.audioCtx = new AudioContext();
  prompter.analyser = prompter.audioCtx.createAnalyser();
  prompter.analyser.fftSize = 1024;
  prompter.audioCtx.createMediaStreamSource(prompter.stream).connect(prompter.analyser);
  $("prompter-text").scrollTop = 0;
  prompterSet("countdown");
  prompter.countdown = 3;
  const tick = () => {
    if (prompter.phase !== "countdown") return;
    if (prompter.countdown === 0) return startRecording();
    $("prompter-count").textContent = String(prompter.countdown);
    prompter.countdown -= 1;
    setTimeout(tick, 800);
  };
  tick();
  meterLoop();
}

function meterLoop() {
  const buf = new Float32Array(1024);
  let last = performance.now();
  const frame = (now) => {
    if (!prompter.analyser) return;
    prompter.analyser.getFloatTimeDomainData(buf);
    let sum = 0;
    for (const v of buf) sum += v * v;
    const level = Math.min(1, Math.sqrt(sum / buf.length) * 6);
    $("mic-level").style.width = `${Math.round(level * 100)}%`;
    if (prompter.phase === "recording") {
      const elapsed = (now - prompter.started) / 1000;
      prompterClock(elapsed);
      // Scroll at the pace that reaches the last line as the time runs out;
      // added step by step, so scrolling by hand simply moves it along.
      const text = $("prompter-text");
      const room = Math.max(1, ownVoice.room - 1);
      const travel = text.scrollHeight - text.clientHeight;
      text.scrollTop += (travel / room) * prompter.pace * ((now - last) / 1000);
    }
    last = now;
    prompter.raf = requestAnimationFrame(frame);
  };
  prompter.raf = requestAnimationFrame(frame);
}

function startRecording() {
  const type = MediaRecorder.isTypeSupported("audio/webm;codecs=opus") ? "audio/webm;codecs=opus" : "";
  prompter.chunks = [];
  prompter.recorder = new MediaRecorder(prompter.stream, type ? { mimeType: type } : {});
  prompter.recorder.ondataavailable = (e) => e.data.size && prompter.chunks.push(e.data);
  prompter.recorder.onstop = () => {
    prompter.blob = new Blob(prompter.chunks, { type: prompter.recorder.mimeType || "audio/webm" });
    stopMic();
    $("prompter-playback").src = URL.createObjectURL(prompter.blob);
    prompterSet("review");
    $("prompter-main").focus();
  };
  prompter.recorder.start(250);
  prompter.started = performance.now();
  prompterSet("recording");
}

function cancelTake() {
  if (prompter.recorder?.state === "recording") {
    prompter.recorder.onstop = null;
    prompter.recorder.stop();
  }
  stopMic();
}

function blobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] ?? "");
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(blob);
  });
}

$("prompter-main").addEventListener("click", async () => {
  switch (prompter.phase) {
    case "idle":
      return startCountdown();
    case "countdown":
      cancelTake();
      return prompterSet("idle");
    case "recording":
      return prompter.recorder.stop();
    case "review": {
      prompterSet("saving");
      try {
        const audio = await blobToBase64(prompter.blob);
        const s = await saveTake({ audio, ext: "webm" }, $("prompter-hint"));
        if (s.state === "too_long") {
          $("prompter-error").textContent = ownVoiceMessage(s);
          $("prompter-error").hidden = false;
          prompterSet("review");
          return;
        }
        $("prompter-dialog").close();
      } catch (err) {
        $("prompter-error").textContent = String(err);
        $("prompter-error").hidden = false;
        prompterSet("review");
      }
    }
  }
});

$("prompter-retry").addEventListener("click", () => {
  $("prompter-playback").pause();
  prompterClock(0);
  prompterSet("idle");
  startCountdown();
});

$("prompter-slower").addEventListener("click", () => (prompter.pace = Math.max(0.5, prompter.pace * 0.85)));
$("prompter-faster").addEventListener("click", () => (prompter.pace = Math.min(2, prompter.pace * 1.15)));

$("prompter-close").addEventListener("click", () => $("prompter-dialog").close());
$("prompter-dialog").addEventListener("close", () => {
  cancelTake();
  $("prompter-playback").pause();
  prompterSet("idle");
});

// ---------- Render ----------

// One thing at a time: two videos at once would share one progress line, and
// an update closes the app. What is being made now, or "".
const making = () => (state.rendering ? "one" : listState.rendering ? "list" : update.installing ? "update" : "");
const WAIT = { one: "Wait for the other video to finish", list: "Wait for the list video to finish", update: "Wait for the update" };

function showMaking() {
  updateRenderLabel();
  updateListButton();
  for (const stop of document.querySelectorAll(".stop-btn")) {
    stop.hidden = !["one", "list"].includes(making());
    stop.disabled = false;
  }
}

// Works for the video being made, whichever tab it was started from.
for (const stop of document.querySelectorAll(".stop-btn")) {
  stop.addEventListener("click", async () => {
    stop.disabled = true;
    if (!(await invoke("stop_making"))) stop.disabled = false; // pressed before the engine had started
  });
}

// Stopping is the person's choice, not an error.
function showFailed(line, err) {
  const stopped = String(err) === "Stopped.";
  line.textContent = stopped ? "Stopped. Nothing was saved." : String(err);
  line.classList.toggle("is-error", !stopped);
}

function updateRenderLabel() {
  const now = making();
  $("resay-btn").disabled = Boolean(now);
  $("render-btn").textContent = now
    ? now === "one" ? "Making the video…" : WAIT[now]
    : state.blocked
      ? "Approve the translation first"
      : !ownVoiceReady()
        ? "Record your voice first"
        : `Make ${lengthLabel()} video`;
  $("render-btn").disabled = state.blocked || Boolean(now) || !ownVoiceReady();
}

function setBlocked(blocked) {
  state.blocked = blocked;
  updateRenderLabel();
}

for (const radio of document.querySelectorAll('input[name="length"]')) {
  radio.addEventListener("change", () => {
    $("length-note").hidden = selectedLength() !== FULL_LENGTH;
    updateRenderLabel();
    refreshPreview();
    showExistingRender();
  });
}

function showExistingRender() {
  const book = state.selected;
  const existing = book?.renders?.find((r) => r.length === selectedLength() && (r.language ?? "en") === videoLanguage());
  if (existing) {
    const warnings = existing.stale ? ["Made before your last edit. Make it again to use the new details."] : [];
    if (existing.old_price) warnings.push(`This video gives an old price (${existing.old_price}). The store now says ${book.price}${book.was_price ? `, was ${book.was_price}` : ""}. Make it again before posting it.`);
    showResult({ video: existing.path, warnings, seconds: null }, "Made earlier.");
    showResay(existing);
  } else {
    $("result").hidden = true;
    $("player").removeAttribute("src");
  }
}

// This video says a word whose sound was changed in Settings since.
function showResay(render) {
  const words = render?.resay ?? [];
  $("resay-note").hidden = !words.length;
  $("resay-text").textContent = words.length
    ? `This video says ${words.map((w) => `“${w}”`).join(", ")}, and “Say it like this” in Settings may have changed since it was made.`
    : "";
}

function showResult(result, note) {
  showResay(null);
  $("result").hidden = false;
  // A cache-busting query makes the player reload a file that was re-rendered.
  $("player").src = `${assetUrl(result.video)}?v=${Date.now()}`;
  $("player").dataset.path = result.video;
  fillWarnings($("result-warnings"), result.warnings);
  const used = result.pictures ?? [];
  $("result-pictures").hidden = used.length === 0;
  $("result-thumbs").replaceChildren(
    ...used.map((p) => el("li", {}, el("img", { src: assetUrl(p.thumb ?? p.path), alt: p.tags.join(", ") || "Stock picture", title: pictureTitle(p), loading: "lazy" }))),
  );
  $("result-meta").textContent = note ?? `${result.seconds} seconds, saved in the library folder.`;
  loadPostTexts();
  showPosted();
}

$("render-btn").addEventListener("click", async () => {
  const book = state.selected;
  if (!book || making()) return;
  state.rendering = true;
  showMaking();
  const language = videoLanguage();
  const length = selectedLength();
  const onScreen = () => state.selected?.book_id === book.book_id && selectedLength() === length && videoLanguage() === language;
  const progress = $("render-progress");
  progress.classList.remove("is-error");
  progress.textContent = "Starting…";

  try {
    const motion = document.querySelector('input[name="motion"]:checked').value;
    const outro = $("outro-check").checked ? "on" : "off";
    const opening = $("opening-check").checked ? "on" : "off";
    const request = ["render", book.book_id, String(length), $("voice-select").value, selectedLayout(), motion, outro, language, opening, JSON.stringify(tableOptions())];
    startTimeLeft("render-left", await estimateFor(renderEstimateRequest()));
    const result = await engine(request);
    // Refresh first so the library knows about the new video, then show it
    // (unless another book or length is open by now); selecting the book
    // again resets the status line, so set "Done" last.
    await loadLibrary(state.selected?.book_id);
    if (onScreen()) showResult(result);
    progress.textContent = onScreen()
      ? `Done. Your ${lengthLabel(length)} video is ready.`
      : `Done. The ${lengthLabel(length)} video of “${book.title.value}” is ready. Open that book and length to see it.`;
  } catch (err) {
    showFailed(progress, err);
  } finally {
    stopTimeLeft("render-left");
    state.rendering = false;
    showEstimate();
    showMaking();
  }
});

tauri.event.listen("engine-progress", (e) => {
  if (resay.busy) $("resay-progress").textContent = `${resay.label}: ${e.payload}…`;
  else if (bookcaseState.busy) $("bookcase-status").textContent = `${e.payload}…`;
  else if (update.busy) $("update-status").textContent = `${e.payload}…`;
  else if (listState.rendering) $("list-progress").textContent = `${e.payload}…`;
  else if (state.rendering) $("render-progress").textContent = `${e.payload}…`;
  else if ($("voices-dialog").open) $("voices-progress").textContent = `${e.payload}…`;
});

$("reveal-btn").addEventListener("click", () => {
  const path = $("player").dataset.path;
  if (path) tauri.opener.revealItemInDir(path);
});

// ---------- Post it (milestone 10: TikTok and YouTube) ----------

const postFields = (site) => document.querySelectorAll(`#post-panel [data-field][data-site="${site}"]`);
const postStatus = (site) => document.querySelector(`.post-status[data-site="${site}"]`);
let postBookId = null;

// WhatsApp takes videos up to 16 MB, so a bigger one goes as a smaller copy.
async function videoFor(site, video, status) {
  if (site === "whatsapp") {
    status.textContent = "Getting the video ready for WhatsApp…";
    ({ video } = await engine(["whatsapp-copy"], JSON.stringify({ video })));
    status.textContent = "Opening WhatsApp…";
    return video;
  }
  status.textContent = "Opening the upload page…";
  return video;
}

// Fills the caption, title and description from the book and the Settings
// template. Kept as typed while the same book stays open.
async function loadPostTexts(force = false) {
  const book = state.selected;
  if (!book) return;
  const key = `${book.book_id}:${videoLanguage()}`;
  if (!force && postBookId === key) return;
  postBookId = key;
  for (const site of POST_SITES) postStatus(site).textContent = "";
  try {
    const texts = await engine(["post-texts"], JSON.stringify({ book_id: book.book_id, native: nativeFlag() }));
    if (state.selected?.book_id !== book.book_id) return;
    for (const site of POST_SITES) for (const f of postFields(site)) f.value = texts[site]?.[f.dataset.field] ?? "";
  } catch (err) {
    postStatus("tiktok").textContent = `The words for posting could not be made: ${err}`;
    postStatus("tiktok").classList.add("is-error");
  }
}

function showPosted() {
  const render = state.selected?.renders?.find((r) => r.length === selectedLength() && (r.language ?? "en") === videoLanguage());
  for (const box of document.querySelectorAll(".posted-check input")) {
    box.checked = Boolean(render?.posted?.includes(box.dataset.site));
  }
}

for (const button of document.querySelectorAll(".post-btn")) {
  button.addEventListener("click", async () => {
    const site = button.dataset.site;
    const video = $("player").dataset.path;
    const status = postStatus(site);
    status.classList.remove("is-error", "is-done");
    if (!video) return;
    const texts = Object.fromEntries([...postFields(site)].map((f) => [f.dataset.field, f.value.trim()]));
    if (Object.values(texts).some((t) => !t)) {
      status.textContent = site === "youtube" ? "Write a title and description first." : "Write a caption first.";
      status.classList.add("is-error");
      return;
    }
    listState.postingSites.delete(site);
    try {
      const file = await videoFor(site, video, status);
      await invoke("open_post", { siteKey: site, video: file, texts });
    } catch (err) {
      status.textContent = String(err);
      status.classList.add("is-error");
    }
  });
}

let askingToClose = false;

// The main window was closed while a posting window is open.
tauri.event.listen("close-asked", async () => {
  if (askingToClose) return;
  askingToClose = true;
  if (await ask("A posting window is still open. If your video hasn't finished uploading there, closing Kitab Clipper stops it.", "Close Kitab Clipper")) await tauri.core.invoke("quit");
  askingToClose = false;
});

tauri.event.listen("post-status", (e) => {
  const { site, step, message } = e.payload;
  const status = listState.postingSites.has(site) ? $("list-post-status") : postStatus(site);
  status.textContent = message;
  status.classList.toggle("is-error", step === "error" || step === "partial");
  status.classList.toggle("is-done", step === "done");
});

for (const button of document.querySelectorAll(".copy-btn")) {
  const label = button.textContent;
  button.addEventListener("click", async () => {
    const field = document.querySelector(`#post-panel [data-field="${button.dataset.copy}"][data-site="${button.dataset.site}"]`);
    try {
      await navigator.clipboard.writeText(field.value);
      button.textContent = "Copied";
    } catch {
      field.select();
      button.textContent = "Selected: press Ctrl+C";
    }
    setTimeout(() => (button.textContent = label), 2000);
  });
}

for (const box of document.querySelectorAll(".posted-check input")) {
  box.addEventListener("change", async () => {
    const book = state.selected;
    if (!book) return;
    try {
      const posted = await engine(["mark-posted"], JSON.stringify({
        book_id: book.book_id, length: selectedLength(), site: box.dataset.site, posted: box.checked, native: nativeFlag(),
      }));
      for (const r of book.renders ?? []) {
        r.posted = posted.filter((e) => e.length === r.length && (e.language ?? "en") === (r.language ?? "en")).map((e) => e.site);
      }
      const badge = document.querySelector(`.book-item[data-id="${CSS.escape(book.book_id)}"] .posted`);
      if (badge) badge.textContent = postedLine(book);
    } catch (err) {
      box.checked = !box.checked;
      postStatus(box.dataset.site).textContent = `Could not save that: ${err}`;
      postStatus(box.dataset.site).classList.add("is-error");
    }
  });
}

// ---------- Translation ----------

function showTranslation(book) {
  const panel = $("translation-panel");
  panel.hidden = book.language === "en";
  if (panel.hidden) return;

  const t = book.translation;
  $("translation-progress").textContent = "";
  $("translation-progress").classList.remove("is-error");
  $("translation-empty").hidden = Boolean(t);
  $("translation-form").hidden = !t;
  $("translation-status").textContent = !t
    ? `Original in ${book.language_name}. Not translated yet.`
    : t.approved
      ? `Approved. Translated from ${book.language_name} (${t.engine}).`
      : `Waiting for your approval. Translated from ${book.language_name} (${t.engine}).`;
  if (!t) return;

  $("original-label").textContent = `Original, ${book.language_name}`;
  for (const id of ["original-title", "original-blurb"]) {
    $(id).lang = book.language;
    $(id).dir = RTL.has(book.language) ? "rtl" : "ltr";
  }
  $("original-title").textContent = book.title.value;
  $("original-blurb").textContent = book.blurb.value;
  const form = $("translation-form");
  form.elements.title.value = t.title;
  form.elements.blurb.value = t.blurb;
  $("approve-btn").textContent = t.approved ? "Approved" : "Approve translation";
  $("approve-btn").disabled = t.approved;
}

// Editing the English text after approval takes the approval away again.
$("translation-form").addEventListener("input", () => {
  const t = state.selected?.translation;
  if (t?.approved) {
    $("approve-btn").disabled = false;
    $("approve-btn").textContent = "Approve changes";
  }
});

async function translationAction(button, busyText, run) {
  const progress = $("translation-progress");
  const buttons = [$("translate-btn"), $("retranslate-btn"), $("web-translate-btn"), $("web-retranslate-btn"), $("save-translation-btn"), $("approve-btn")];
  const label = button.textContent;
  buttons.forEach((b) => (b.disabled = true));
  button.textContent = busyText;
  progress.classList.remove("is-error");
  progress.textContent = "";
  try {
    const book = await run();
    // Ready again before the panel is redrawn, so its own state (Approved) wins.
    buttons.forEach((b) => (b.disabled = false));
    button.textContent = label;
    await loadLibrary(book.book_id);
    return true;
  } catch (err) {
    progress.textContent = String(err);
    progress.classList.add("is-error");
    buttons.forEach((b) => (b.disabled = false));
    button.textContent = label;
    return false;
  }
}

function translateNow(button) {
  return translationAction(button, "Translating…", () => engine(["translate", state.selected.book_id]));
}

$("translate-btn").addEventListener("click", (e) => translateNow(e.currentTarget));

// Google Translate's website in a window: no key. The engine gives the text
// (title, a blank line, blurb); the English comes back as "translate-text".
async function openGoogleTranslate(button) {
  const progress = $("translation-progress");
  progress.classList.remove("is-error");
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Opening…";
  try {
    const t = await engine(["web-translate-text", state.selected.book_id]);
    await tauri.core.invoke("open_translate", { bookId: t.book_id, source: t.source, text: t.text });
    progress.textContent = "Google Translate is open in its own window. When the English shows, check it and press Use this translation in Kitab Clipper.";
  } catch (err) {
    progress.textContent = String(err);
    progress.classList.add("is-error");
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

$("web-translate-btn").addEventListener("click", (e) => openGoogleTranslate(e.currentTarget));
$("web-retranslate-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (await ask("Open Google Translate again? When you use its translation, your corrections to the English text will be replaced.", "Open Google Translate")) openGoogleTranslate(button);
});

tauri.event.listen("translate-text", async (e) => {
  const d = e.payload ?? {};
  if (state.selected?.book_id !== d.book_id) await loadLibrary(d.book_id);
  const progress = $("translation-progress");
  if (d.error) {
    progress.textContent = d.error;
    progress.classList.add("is-error");
    return;
  }
  let warning = "";
  await translationAction($("web-translate-btn"), "Using the translation…", async () => {
    const book = await engine(["use-web-translation"], JSON.stringify({ book_id: d.book_id, text: d.text }));
    warning = book.warning ?? "";
    return book;
  });
  if (warning) {
    progress.textContent = warning;
    progress.classList.add("is-error");
  }
  $("translation-panel").scrollIntoView({ block: "start" });
  $("translation-form").elements.title.focus();
});
$("retranslate-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (await ask("Translate again? Your corrections to the English text will be replaced.", "Translate again")) translateNow(button);
});

function saveTranslation(button, approved) {
  const form = $("translation-form");
  const payload = {
    book_id: state.selected.book_id,
    title: form.elements.title.value,
    blurb: form.elements.blurb.value,
    approved,
  };
  return translationAction(button, approved ? "Approving…" : "Saving…", () => engine(["save-translation"], JSON.stringify(payload)));
}

$("save-translation-btn").addEventListener("click", async (e) => {
  if (await saveTranslation(e.currentTarget, false)) $("translation-progress").textContent = "Saved. Approve it when it reads right.";
});
$("approve-btn").addEventListener("click", async (e) => {
  if (await saveTranslation(e.currentTarget, true)) $("translation-progress").textContent = "Approved. You can make the video now.";
});

// ---------- Google Books lookup ----------

const LOOKUP_FIELDS = { pages: "page count", author: "author" };

function missingFields(book) {
  return Object.keys(LOOKUP_FIELDS).filter((f) => !book[f].value.trim());
}

function showLookup(book) {
  const missing = missingFields(book);
  $("lookup-panel").hidden = missing.length === 0;
  $("lookup-results").replaceChildren();
  $("lookup-progress").textContent = "";
  $("lookup-progress").classList.remove("is-error");
  $("lookup-btn").disabled = false;
  if (!missing.length) return;
  $("lookup-intro").textContent =
    `This book has no ${missing.map((f) => LOOKUP_FIELDS[f]).join(" or ")}. Google Books may know it. ` +
    "Nothing is used unless you pick it, and the book will say it came from Google.";
}

$("lookup-btn").addEventListener("click", async () => {
  const book = state.selected;
  const progress = $("lookup-progress");
  const btn = $("lookup-btn");
  btn.disabled = true;
  progress.classList.remove("is-error");
  progress.textContent = "Asking Google Books…";
  $("lookup-results").replaceChildren();
  try {
    const volumes = await engine(["lookup", book.book_id]);
    const missing = missingFields(book);
    const items = volumes
      .map((v) => {
        const offers = missing.filter((f) => (f === "author" ? v.authors.length : v[f]));
        if (!offers.length) return null;
        const facts = [v.authors.join(", "), v.publisher, v.published, v.pages && `${v.pages} pages`, v.isbn && `ISBN ${v.isbn}`].filter(Boolean);
        const li = el(
          "li",
          {},
          el("p", { className: "cand-title", textContent: [v.title, v.subtitle].filter(Boolean).join(": ") }),
          el("p", { className: "fine-print", textContent: facts.join(" · ") }),
        );
        const actions = el("div", { className: "panel-actions" });
        for (const field of offers) {
          const value = field === "author" ? v.authors.join(", ") : v[field];
          const use = el("button", { type: "button", className: "btn", textContent: field === "pages" ? `Use ${value} pages` : `Use "${value}"` });
          use.addEventListener("click", async () => {
            use.disabled = true;
            try {
              await engine(["use-google"], JSON.stringify({ book_id: book.book_id, field, value, volume_id: v.volume_id }));
              await loadLibrary(book.book_id);
            } catch (err) {
              progress.textContent = String(err);
              progress.classList.add("is-error");
              use.disabled = false;
            }
          });
          actions.append(use);
        }
        li.append(actions);
        return li;
      })
      .filter(Boolean);
    $("lookup-results").replaceChildren(...items);
    progress.textContent = items.length
      ? "Check that the edition matches before using anything."
      : "Google Books has nothing that fills the gap. You can add it by hand with Edit details.";
  } catch (err) {
    progress.textContent = String(err);
    progress.classList.add("is-error");
  } finally {
    btn.disabled = false;
  }
});

// ---------- History ----------

const FIELD_NAME = { title: "Title", author: "Author", pages: "Pages", blurb: "Blurb", language: "Language" };

function describeChange(h, book) {
  const short = (v) => {
    const text = state.languages[v] && h.field === "language" ? state.languages[v] : String(v ?? "");
    if (!text) return "empty";
    return text.length > 60 ? `"${text.slice(0, 60)}…"` : `"${text}"`;
  };
  switch (h.change) {
    case "added":
      return "Added to the library";
    case "edited":
      return `${FIELD_NAME[h.field] ?? h.field} changed from ${short(h.old)} to ${short(h.new)}`;
    case "cover replaced":
      return "Cover replaced";
    case "filled from Google Books":
      return `${FIELD_NAME[h.field] ?? h.field} filled from Google Books: ${short(h.new)}`;
    case "translation cleared":
      return "Translation cleared because the original changed";
    default:
      return h.change.charAt(0).toUpperCase() + h.change.slice(1);
  }
}

function showHistory(book) {
  const items = [...(book.history ?? [])].reverse().map((h) => {
    const when = h.at ? new Date(h.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
    return el("li", {}, el("span", { className: "when", textContent: when }), el("span", { textContent: describeChange(h, book) }));
  });
  $("history-list").replaceChildren(...items);
  $("history").hidden = items.length === 0;
}

// ---------- Book dialog: add, edit, or repair a damaged cover ----------

const dialogState = { mode: "add", book: null, cover: null, store: null, pics: [], coverIdx: -1, ocr: null };

const DIALOG_TEXT = {
  add: {
    heading: "Add a book",
    intro: "Copy the details exactly as the store shows them. Nothing is changed without you.",
    submit: "Add to library",
    busy: "Adding…",
  },
  edit: {
    heading: "Edit details",
    intro: "Correct anything that does not match the store.",
    submit: "Save changes",
    busy: "Saving…",
  },
  store: {
    heading: "Add from the store",
    intro: "Read from amibookstore.us just now, with the store's own cover file. Check it, fill anything missing, then add it.",
    submit: "Add to library",
    busy: "Adding…",
  },
  repair: {
    heading: "Replace the cover",
    intro: "The stored cover no longer matches the one that was added. Choose the right cover image to use this book again.",
    submit: "Save cover",
    busy: "Saving…",
  },
};

function updateLanguageNote() {
  const lang = $("language-select").value;
  $("add-language-note").hidden = lang === "en";
  const form = $("add-form");
  for (const name of ["title", "blurb"]) {
    form.elements[name].dir = RTL.has(lang) ? "rtl" : "auto";
    form.elements[name].lang = lang;
  }
}

$("language-select").addEventListener("change", updateLanguageNote);

function setCoverPreview(path, label) {
  $("cover-pick-name").textContent = label;
  $("cover-pick-preview").hidden = !path;
  if (path) $("cover-pick-preview").src = assetUrl(path);
}

function openBookDialog(mode, book = null) {
  const text = DIALOG_TEXT[mode];
  const form = $("add-form");
  form.reset();
  Object.assign(dialogState, { mode, book, cover: null, store: mode === "store" ? book : null });

  $("add-heading").textContent = text.heading;
  $("add-intro").textContent = text.intro;
  $("add-submit").textContent = text.submit;
  $("add-error").hidden = true;
  $("edit-note").hidden = mode !== "edit";
  // Store books come with their link; a hand-added book gets one here.
  $("link-field").hidden = mode !== "edit";
  $("price-field").hidden = mode === "repair";
  $("was-price-note").hidden = mode === "repair";
  $("author-read-btn").hidden = mode === "repair";
  $("author-read-status").textContent = "";
  $("cover-keep-btn").hidden = true;
  $("cover-pick-btn").textContent = mode === "add" ? "Choose cover image" : "Replace cover";

  // In repair mode only the cover can change; the other fields are shown for context.
  for (const name of ["title", "author", "pages", "language", "blurb"]) {
    form.elements[name].disabled = mode === "repair";
  }

  fillWarnings($("add-notes"), mode === "store" ? book.notes : []);
  // The book's own pictures: all the store's (the first is the cover until
  // another is picked), or the ones a library book already has.
  const pics = mode === "store" || mode === "edit" ? book.pictures ?? [] : [];
  dialogState.pics = pics.map((p) => ({ path: p.path, thumb: p.thumb, url: p.url ?? "", use: true }));
  dialogState.coverIdx = mode === "store" && pics.length ? 0 : -1;
  dialogState.ocr = null;
  $("ocr-note").hidden = true;
  $("book-pics-field").hidden = mode === "repair";
  $("ocr-file-btn").hidden = mode === "repair";
  $("delete-book-btn").hidden = mode !== "edit";
  renderBookPics();
  dialogState.guideFrom = null;
  dialogState.guideSuggestion = null;
  guideToken++; // a check still running for the last form must not land here
  showGuideTitle(mode === "store" ? book.approved_title : null);

  if (book && mode !== "add") {
    // Library books hold {value, source}; a store draft holds plain text.
    const text = (f) => (typeof f === "string" ? f : f?.value ?? "");
    for (const name of ["title", "author", "pages", "blurb"]) form.elements[name].value = text(book[name]);
    form.elements.store_url.value = book.link ?? book.url ?? "";
    form.elements.price.value = book.price ?? "";
    form.elements.was_price.value = book.was_price ?? "";
    form.elements.language.value = book.language ?? "en";
  }
  if (mode === "edit") {
    setCoverPreview(book.cover_path, "Current cover. Leave it, or replace it with a better copy.");
  } else if (mode === "store") {
    dialogState.cover = book.cover;
    setCoverPreview(book.cover, "The store's cover file, exactly as uploaded.");
  } else {
    setCoverPreview(null, mode === "repair" ? "No cover chosen yet." : "PNG, JPG or WebP. Copied as is.");
  }
  updateLanguageNote();
  if (mode === "edit") checkGuideTitle();
  $("add-dialog").showModal();
  // Jump to the first empty field; from the store that is usually the author.
  if (mode !== "repair") {
    // An author in another script needs rewriting in English letters for the voice.
    const needsWork = (f) => !f.value.trim() || (f.name === "author" && /(?=\p{L})\P{Script=Latin}/u.test(f.value));
    const first = ["title", "author", "blurb"].map((n) => form.elements[n]).find((f) => f.name === "author" ? f.value.trim() && needsWork(f) : needsWork(f));
    (first ?? form.elements.title).focus();
  }
}

// ---------- Approved titles (TASNIF style guide) ----------
// The guide lists the approved English title of each of the Promised
// Messiah's (as) books. The form offers it; only the person's click changes
// the title, and Undo puts their own text back.

let guideToken = 0;

function showGuideTitle(suggestion) {
  const box = $("guide-title");
  const from = dialogState.guideFrom;
  if (from) {
    $("guide-text").textContent = `Using the approved English title. You had “${from}”.`;
    $("guide-btn").textContent = "Undo";
    box.hidden = false;
  } else if (suggestion) {
    dialogState.guideSuggestion = suggestion;
    $("guide-text").textContent = `The style guide's approved English title for ${suggestion.title} is “${suggestion.english}”.`;
    $("guide-btn").textContent = "Use this title";
    box.hidden = false;
  } else {
    box.hidden = true;
  }
}

async function checkGuideTitle() {
  if (dialogState.mode === "repair" || dialogState.guideFrom) return;
  const token = ++guideToken;
  const title = $("add-form").elements.title.value.trim();
  if (!title) return showGuideTitle(null);
  try {
    const { suggestion } = await engine(["title-check"], JSON.stringify({ title }));
    if (token === guideToken) showGuideTitle(suggestion);
  } catch {
    // The suggestion is a help, not a step; without it the form still works.
    if (token === guideToken) showGuideTitle(null);
  }
}

$("add-form").elements.title.addEventListener("change", () => {
  // Typing over a title taken from the guide makes it the person's own again.
  dialogState.guideFrom = null;
  checkGuideTitle();
});

$("guide-btn").addEventListener("click", () => {
  const field = $("add-form").elements.title;
  if (dialogState.guideFrom) {
    field.value = dialogState.guideFrom;
    dialogState.guideFrom = null;
    showGuideTitle(dialogState.guideSuggestion);
  } else {
    dialogState.guideFrom = field.value.trim();
    field.value = dialogState.guideSuggestion.english;
    showGuideTitle(null);
  }
  $("guide-btn").focus();
});

$("open-add").addEventListener("click", () => openBookDialog("add"));
$("empty-add").addEventListener("click", () => openBookDialog("add"));
$("edit-btn").addEventListener("click", () => openBookDialog("edit", state.selected));
$("add-cancel").addEventListener("click", () => $("add-dialog").close());
$("retry-load").addEventListener("click", () => loadLibrary());

$("cover-pick-btn").addEventListener("click", async () => {
  const path = await tauri.dialog.open({
    multiple: false,
    directory: false,
    filters: [{ name: "Cover image", extensions: ["png", "jpg", "jpeg", "webp"] }],
  });
  if (!path) return;
  dialogState.cover = path;
  setCoverPreview(path, path.split(/[\\/]/).pop());
  $("cover-keep-btn").hidden = dialogState.mode !== "edit";
});

$("cover-keep-btn").addEventListener("click", () => {
  dialogState.cover = null;
  setCoverPreview(dialogState.book.cover_path, "Current cover. Leave it, or replace it with a better copy.");
  $("cover-keep-btn").hidden = true;
  $("cover-pick-btn").focus();
});

// ---------- Pictures of the book (milestone 7) ----------

function renderBookPics() {
  const { pics, coverIdx, mode } = dialogState;
  const list = $("book-pics");
  list.replaceChildren();
  pics.forEach((p, i) => {
    const isCover = i === coverIdx;
    const n = i + 1;
    const img = el("img", { src: assetUrl(p.thumb ?? p.path), alt: isCover ? `Picture ${n}, the cover` : `Picture ${n}`, loading: "lazy" });
    const li = el("li", { className: [isCover && "is-cover", !p.use && !isCover && "is-off"].filter(Boolean).join(" ") }, img);
    if (mode === "store") {
      const radio = el("input", { type: "radio", name: "cover-choice", checked: isCover });
      radio.addEventListener("change", () => {
        dialogState.coverIdx = i;
        dialogState.cover = p.path;
        setCoverPreview(p.path, "Picked from the store's pictures, exactly as uploaded.");
        renderBookPics();
        $("book-pics").querySelectorAll('input[name="cover-choice"]')[i]?.focus();
      });
      li.append(el("label", {}, radio, "Cover"));
    }
    if (!isCover) {
      const box = el("input", { type: "checkbox", checked: p.use });
      box.addEventListener("change", () => {
        p.use = box.checked;
        li.classList.toggle("is-off", !p.use);
      });
      li.append(el("label", {}, box, "Use in videos"));
    }
    const read = el("button", { type: "button", className: "btn btn-quiet", textContent: "Read blurb" });
    read.setAttribute("aria-label", `Read the blurb from picture ${n}`);
    read.addEventListener("click", () => readBlurbFrom(p.path, read));
    li.append(read);
    list.append(li);
  });
  const others = pics.length - (coverIdx >= 0 ? 1 : 0);
  $("book-pics-note").textContent = others > 0 || mode !== "store"
    ? "Back cover and inside pages. Ticked pictures are kept with the book and shown whole in Behind the cover and Full scenes, before any stock picture."
    : "The store has only the cover for this book. You can add photos of the back cover or inside pages.";
}

$("book-pics-add").addEventListener("click", async () => {
  const picked = await tauri.dialog.open({
    multiple: true,
    directory: false,
    filters: [{ name: "Pictures", extensions: ["jpg", "jpeg", "png", "webp"] }],
  });
  for (const path of [].concat(picked ?? [])) {
    if (!dialogState.pics.some((p) => p.path === path)) dialogState.pics.push({ path, thumb: null, url: "", use: true });
  }
  renderBookPics();
  $("book-pics-add").focus();
});

// ---------- Blurb from a photo ----------
// The text goes into the form to be checked, never straight into a book, and
// the book records that the blurb was read from a photo.

async function readBlurbFrom(path, button) {
  const field = $("add-form").elements.blurb;
  const label = button.textContent;
  button.disabled = true;
  button.textContent = "Reading…";
  try {
    const { text } = await engine(["read-blurb"], JSON.stringify({ path, language: $("language-select").value }));
    if (!text.trim()) {
      showOcrNote("No text was found in that picture.", false);
      return;
    }
    dialogState.ocr = { before: field.value, text };
    field.value = text;
    showOcrNote("Read from a photo. Check every word against the picture before saving.", true);
    field.focus();
  } catch (err) {
    showOcrNote(`The text could not be read: ${err}`, false);
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

function showOcrNote(text, canUndo) {
  $("ocr-note-text").textContent = text;
  $("ocr-undo").hidden = !canUndo;
  $("ocr-note").hidden = false;
}

$("ocr-undo").addEventListener("click", () => {
  if (!dialogState.ocr) return;
  const field = $("add-form").elements.blurb;
  field.value = dialogState.ocr.before;
  dialogState.ocr = null;
  $("ocr-note").hidden = true;
  field.focus();
});

$("ocr-file-btn").addEventListener("click", async () => {
  const path = await tauri.dialog.open({
    multiple: false,
    directory: false,
    filters: [{ name: "Photo or screenshot", extensions: ["jpg", "jpeg", "png", "webp", "bmp"] }],
  });
  if (path) readBlurbFrom(path, $("ocr-file-btn"));
});

// ---------- Author from the cover ----------

$("author-read-btn").addEventListener("click", async () => {
  const btn = $("author-read-btn");
  const status = $("author-read-status");
  const { mode, book } = dialogState;
  const cover = dialogState.cover ?? (mode === "edit" ? book?.cover_path : null);
  const others = dialogState.pics.filter((p, i) => p.use && i !== dialogState.coverIdx).map((p) => p.path);
  const paths = [cover, ...others].filter(Boolean).slice(0, 2);
  if (!paths.length) {
    status.textContent = "Choose the cover image first.";
    return;
  }
  btn.disabled = true;
  status.textContent = "Reading the cover…";
  try {
    const found = await engine(["author-from-pictures"], JSON.stringify({ paths }));
    if (found.author) {
      $("add-form").elements.author.value = found.author;
      status.textContent = `Found “${found.author}” on the cover. Check the spelling.`;
    } else {
      status.textContent = "No author name could be read on the cover. Type it in.";
    }
  } catch (err) {
    status.textContent = `The cover could not be read: ${err}`;
  } finally {
    btn.disabled = false;
  }
});

// ---------- Prices and sales from the store ----------

let checkingPrices = false;

async function checkPrices(quiet = false) {
  if (checkingPrices) return;
  const status = $("prices-status");
  let due;
  try {
    due = await engine(["price-check-due"]);
  } catch (err) {
    if (!quiet) status.textContent = `Prices could not be checked: ${err}`;
    return;
  }
  if (quiet && !due.due) return;
  if (!due.handles.length) {
    status.textContent = "No books from the store to check yet.";
    return;
  }
  checkingPrices = true;
  $("check-prices").disabled = true;
  status.textContent = `Checking the store's prices for ${due.handles.length} book${due.handles.length === 1 ? "" : "s"}…`;
  try {
    await tauri.core.invoke("check_prices", { handles: due.handles });
  } catch (err) {
    checkingPrices = false;
    $("check-prices").disabled = false;
    status.textContent = `Prices could not be checked: ${err}`;
  }
}

tauri.event.listen("store-prices", async (e) => {
  const status = $("prices-status");
  try {
    const result = await engine(["store-prices"], JSON.stringify(e.payload));
    const parts = [];
    if (result.on_sale.length) {
      parts.push(`On sale now: ${result.on_sale.map((b) => `${b.title} (${b.price}, was ${b.was})`).join("; ")}.`);
    }
    const changed = result.changed.filter((c) => !result.on_sale.some((b) => b.book_id === c.book_id));
    if (changed.length) parts.push(`New price: ${changed.map((c) => `${c.title} ${c.old || "none"} to ${c.price}`).join("; ")}.`);
    if (result.missing.length) parts.push(`${result.missing.length} no longer in the store.`);
    if (result.changed.length) await loadLibrary(state.selected?.book_id);
    const old = state.books.filter((b) => b.renders?.some((r) => r.old_price)).map((b) => b.title.value);
    if (old.length) parts.push(`Videos that still give an old price: ${old.join("; ")}. Make them again before posting.`);
    status.textContent = parts.length ? parts.join(" ") : "Prices checked: no changes and no sales.";
  } catch (err) {
    status.textContent = `Prices could not be checked: ${err}`;
  } finally {
    checkingPrices = false;
    $("check-prices").disabled = false;
  }
});

$("check-prices").addEventListener("click", () => checkPrices(false));

// ---------- Delete, with undo ----------

let undoName = null;

$("delete-book-btn").addEventListener("click", async () => {
  const book = dialogState.book;
  const title = book.title.value;
  if (!(await ask(`Delete “${title}” and its videos? You can undo this straight after.`, "Delete book"))) return;
  try {
    const { restore } = await engine(["delete-book", book.book_id]);
    $("add-dialog").close();
    state.selected = null;
    await loadLibrary();
    undoName = restore;
    $("undo-text").textContent = `Deleted “${title}”.`;
    $("undo-bar").hidden = false;
    $("undo-btn").focus();
  } catch (err) {
    $("add-error").textContent = `The book could not be deleted: ${err}`;
    $("add-error").hidden = false;
  }
});

$("undo-btn").addEventListener("click", async () => {
  if (!undoName) return;
  try {
    const book = await engine(["restore-book", undoName]);
    undoName = null;
    $("undo-bar").hidden = true;
    await loadLibrary(book.book_id);
  } catch (err) {
    $("undo-text").textContent = `It could not be brought back: ${err}`;
  }
});

function validateBook(payload, mode) {
  if (mode === "repair") return dialogState.cover ? null : "Choose the cover image first.";
  const missing = ["title", "blurb"].filter((k) => !payload[k]);
  if (mode === "add" && !dialogState.cover) missing.push("cover image");
  if (payload.pages && !/^\d+$/.test(payload.pages)) return "Pages must be a whole number, or left empty.";
  if (payload.price && !/^\$?\s*\d{1,5}(\.\d{1,2})?$/.test(payload.price.replace(/,/g, ""))) return "The price must be a number of dollars, like 7 or 12.50, or left empty.";
  if (payload.was_price) {
    const num = (t) => Number(t.replace(/[$,\s]/g, ""));
    if (!/^\$?\s*\d{1,5}(\.\d{1,2})?$/.test(payload.was_price.replace(/,/g, ""))) return "The price before the sale must be a number of dollars, like 10, or left empty.";
    if (!payload.price) return "Type the price now as well as the price before the sale.";
    if (num(payload.was_price) <= num(payload.price)) return "The price before the sale must be higher than the price now. Leave it empty when the book isn't on sale.";
  }
  return missing.length ? `Still needed: ${missing.join(", ")}.` : null;
}

$("add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const { mode, book } = dialogState;
  const form = new FormData(e.target);
  const payload = Object.fromEntries(["title", "author", "pages", "blurb"].map((k) => [k, String(form.get(k) ?? "").trim()]));
  if (mode === "edit") payload.store_url = String(form.get("store_url") ?? "").trim();
  if (mode !== "repair") {
    payload.price = String(form.get("price") ?? "").trim();
    payload.was_price = String(form.get("was_price") ?? "").trim();
  }
  payload.language = $("language-select").value;
  if (dialogState.guideFrom) payload.guide_from = dialogState.guideFrom;
  if (dialogState.ocr) {
    payload.blurb_note = payload.blurb === dialogState.ocr.text.trim()
      ? "read from a photo"
      : "read from a photo, then corrected by hand";
  }
  const keptPics = dialogState.pics
    .filter((p, i) => p.use && i !== dialogState.coverIdx)
    .map((p) => ({ path: p.path, url: p.url }));
  const errorBox = $("add-error");

  const problem = validateBook(payload, mode);
  if (problem) {
    errorBox.textContent = problem;
    errorBox.hidden = false;
    return;
  }

  const submit = $("add-submit");
  submit.disabled = true;
  submit.textContent = DIALOG_TEXT[mode].busy;
  try {
    let saved;
    if (mode === "add" || mode === "store") {
      const s = dialogState.store;
      const store = s ? { url: s.url, isbn: s.isbn, title: s.title, author: s.author, pages: s.pages, blurb: s.blurb } : undefined;
      saved = await engine(["add"], JSON.stringify({ ...payload, cover: dialogState.cover, store, pictures: keptPics }));
    } else {
      const changes = mode === "repair" ? {} : { ...payload, pictures: keptPics };
      if (dialogState.cover) changes.cover = dialogState.cover;
      saved = await engine(["update", book.book_id], JSON.stringify(changes));
    }
    $("add-dialog").close();
    await loadLibrary(saved.book_id);
  } catch (err) {
    errorBox.textContent = String(err);
    errorBox.hidden = false;
  } finally {
    submit.disabled = false;
    submit.textContent = DIALOG_TEXT[mode].submit;
  }
});

function fillLanguageSelect() {
  const select = $("language-select");
  const current = select.value;
  select.replaceChildren(...Object.entries(state.languages).map(([code, name]) => el("option", { value: code, textContent: name })));
  select.value = state.languages[current] ? current : "en";
}

// ---------- Store ----------

function storeStatus(text, isError = false) {
  const box = $("store-status");
  box.textContent = text;
  box.classList.toggle("is-error", isError);
  box.hidden = !text;
}

async function openStore() {
  try {
    await invoke("open_store");
    storeStatus("The store is open in its own window. On a book's page, press Use this book in Kitab Clipper.");
  } catch (err) {
    storeStatus(`The store window could not open: ${err}`, true);
  }
}

$("open-store").addEventListener("click", openStore);
$("empty-store").addEventListener("click", openStore);

tauri.event.listen("store-book", async (e) => {
  if ($("add-dialog").open && dialogState.mode !== "store") {
    storeStatus("Finish or cancel the open form first, then press Use this book again.", true);
    return;
  }
  storeStatus("Getting the book and its cover from the store…");
  try {
    const draft = await engine(["store-prepare"], JSON.stringify(e.payload));
    storeStatus("");
    if ($("add-dialog").open) $("add-dialog").close();
    openBookDialog("store", draft);
  } catch (err) {
    storeStatus(String(err), true);
  }
});

// ---------- Pictures ----------

const LAYOUT_NOTES = {
  cover: "The cover over a blurred copy of itself.",
  behind: "The cover stays big. Slowly moving pictures that fit the words play behind it.",
  scenes: "Title on the full cover, then full-screen pictures with a small cover in the corner, then the cover again.",
  tablescenes: "In between: the book on the table while the title is read, then full-screen pictures that fit the words with a small cover in the corner, then the book on the table again.",
  table: "The book standing on a wooden table in front of library shelves out of focus, filmed by a camera that slowly moves round and in towards it (Movement sets how far). The shelves are a library photo from the picture pack, or an AI bookcase picture when those are chosen in Settings.",
};

// Looks that need stock pictures; Cover only and On a table do not.
const NEEDS_PICTURES = new Set(["behind", "scenes", "tablescenes"]);
// ---------- Advanced settings (a switch in Settings, off by default) ----------
// Anything marked data-adv in index.html shows only while the switch is on.
// While it is off those choices go back to the usual ones, so nothing hidden
// changes a video; what was chosen before is kept and returns with the switch.

const advanced = () => document.body.classList.contains("advanced");
const pick = (name, value) => {
  const radio = document.querySelector(`input[name="${name}"][value="${value}"]`);
  if (radio) radio.checked = true;
};

// A shorter length also shows for a book that already has that video, so it can still be opened.
function showLengths() {
  for (const radio of document.querySelectorAll('input[name="length"]')) {
    const length = Number(radio.value);
    radio.closest("label").hidden = !advanced() && length !== FULL_LENGTH && !state.selected?.renders?.some((r) => r.length === length);
    if (radio.checked && radio.closest("label").hidden) pick("length", FULL_LENGTH);
  }
  $("length-note").hidden = selectedLength() !== FULL_LENGTH;
}

function applyAdvanced() {
  document.body.classList.toggle("advanced", Boolean(state.settings?.advanced));
  pick("layout", localStorage.getItem("kc-layout"));
  restoreTableOptions();
  if (!advanced()) {
    if (document.querySelector('input[name="layout"]:checked').closest("[data-adv]")) pick("layout", "cover");
    pick("thickness", "auto");
    $("urdu-words").checked = false;
  }
  showLengths();
  updateLayoutNote();
  updateOwnVoice();
  if (!state.selected) return;
  refreshPreview();
  showExistingRender();
  showEstimate();
}

// Looks with the book on the table, which show the table options.
const ON_TABLE = new Set(["table", "tablescenes"]);

function updateLayoutNote() {
  // Held-back pictures never appear in a video, so they do not count here.
  const total = state.pictures ? state.pictures.pictures.filter((p) => !p.held_back).length : null;
  for (const radio of document.querySelectorAll('input[name="layout"]')) {
    if (NEEDS_PICTURES.has(radio.value)) radio.disabled = total === 0;
  }
  if (total === 0 && NEEDS_PICTURES.has(selectedLayout())) document.querySelector('input[name="layout"][value="cover"]').checked = true;
  $("table-options").hidden = !ON_TABLE.has(selectedLayout());
  // Only the picture looks use the book's other pictures; the rest show the back cover alone.
  $("book-pictures-options").hidden = $("book-pictures-note").hidden = !NEEDS_PICTURES.has(selectedLayout());
  // The background: behind the flat cover, or the room behind the table.
  const onTable = ON_TABLE.has(selectedLayout());
  $("stock-options").hidden = $("stock-note").hidden = !NEEDS_PICTURES.has(selectedLayout());
  // Behind the cover has its scenes as the background, so there is no other to choose.
  $("background-options").hidden = $("background-note").hidden = selectedLayout() === "behind";
  $("background-still").textContent = onTable ? "Still shelves" : "Blurred cover";
  $("background-note").textContent = onTable
    ? "Moving library: a warm library slides slowly behind the table, as if the room turns round the book."
    : "Moving library: slow shots inside a library, changing every few seconds, behind the cover.";
  $("layout-note").textContent = LAYOUT_NOTES[selectedLayout()] +
    (total === 0 ? " No stock pictures yet: add some under Pictures to use the looks with scenes." : "");
}

for (const radio of document.querySelectorAll('input[name="layout"]')) {
  radio.addEventListener("change", () => {
    localStorage.setItem("kc-layout", radio.value);
    updateLayoutNote();
    showEstimate();
  });
}

// On a table's own choices, sent to the engine as JSON and remembered here.
function tableOptions() {
  return {
    thickness: document.querySelector('input[name="thickness"]:checked').value,
    low: $("table-low").checked,
    light: $("table-light").checked,
    background: document.querySelector('input[name="cover-background"]:checked').value,
    book_pictures: document.querySelector('input[name="book-pictures"]:checked').value,
    urdu_words: $("urdu-words").checked,
    stock: document.querySelector('input[name="stock"]:checked').value,
    poem: $("poem-check").checked && Boolean(state.poem?.name),
    poem_level: document.querySelector('input[name="poem-level"]:checked').value,
  };
}

for (const input of document.querySelectorAll('#table-options input, #background-options input, #book-pictures-options input, #urdu-words, #stock-options input, #poem-levels input')) {
  input.addEventListener("change", saveTableOptions);
}

function savedTableOptions() {
  try {
    return JSON.parse(localStorage.getItem("kc-table") || "{}") || {};
  } catch {
    return {};
  }
}

function saveTableOptions() {
  const now = tableOptions();
  if (!advanced()) {
    const { thickness, urdu_words } = savedTableOptions(); // hidden now: keep what was chosen
    Object.assign(now, { thickness, urdu_words });
  }
  localStorage.setItem("kc-table", JSON.stringify(now));
}

function restoreTableOptions() {
  const saved = savedTableOptions();
  const radio = document.querySelector(`input[name="thickness"][value="${saved.thickness}"]`);
  if (radio) radio.checked = true;
  $("table-low").checked = saved.low === true;
  $("table-light").checked = saved.light === true;
  const background = document.querySelector(`input[name="cover-background"][value="${saved.background}"]`);
  if (background) background.checked = true;
  const own = document.querySelector(`input[name="book-pictures"][value="${saved.book_pictures}"]`);
  if (own) own.checked = true;
  $("urdu-words").checked = saved.urdu_words === true;
  const stock = document.querySelector(`input[name="stock"][value="${saved.stock}"]`);
  if (stock) stock.checked = true;
  const level = document.querySelector(`input[name="poem-level"][value="${saved.poem_level}"]`);
  if (level) level.checked = true;
}

async function loadPictures() {
  try {
    state.pictures = await engine(["pictures"]);
  } catch (err) {
    state.pictures = null;
    $("pictures-summary").textContent = `Pictures could not be loaded: ${err}`;
  }
  updateLayoutNote();
  return state.pictures;
}

function pictureCard(p) {
  const img = el("img", { src: assetUrl(p.thumb ?? p.path), alt: "", loading: "lazy", decoding: "async" });
  if (p.origin === "pack") {
    // The whole card is one button that opens the large viewer.
    const open = el("button", { type: "button", className: "picture-open" }, img);
    open.setAttribute("aria-label", `${pictureTitle(p)}${p.held_back ? ", held back" : ""}. Open to review.`);
    open.addEventListener("click", () => openViewer(p.id));
    const li = el("li", { className: p.held_back ? "is-held" : "" }, open);
    if (p.held_back) li.append(el("span", { className: "held-badge", textContent: "Held back" }));
    return li;
  }
  img.alt = p.tags.join(", ") || "Your picture";
  const li = el("li", {}, img);
  const tags = el("input", { value: p.tags.join(", "), type: "text", spellcheck: false });
  tags.setAttribute("aria-label", `Tags for ${p.title || "your picture"}, separated by commas`);
  tags.addEventListener("change", async () => {
    try {
      state.pictures = await engine(["retag-picture"], JSON.stringify({ id: p.id, tags: tags.value.split(",") }));
      $("pictures-progress").textContent = "Tags saved.";
    } catch (err) {
      $("pictures-progress").textContent = String(err);
    }
  });
  const remove = el("button", { type: "button", className: "btn remove", textContent: "Remove" });
  remove.setAttribute("aria-label", `Remove ${p.title || "this picture"}`);
  remove.addEventListener("click", async () => {
    if (!(await ask("Remove this picture from Kitab Clipper? The original file on your computer is not touched.", "Remove picture"))) return;
    remove.disabled = true;
    try {
      state.pictures = await engine(["remove-picture", p.id]);
      showPictures();
    } catch (err) {
      $("pictures-progress").textContent = String(err);
      remove.disabled = false;
    }
  });
  li.append(el("label", { className: "tags" }, tags), remove);
  return li;
}

function showPictures() {
  const data = state.pictures;
  if (!data) return;
  const own = data.pictures.filter((p) => p.origin === "own");
  const pack = data.pictures.filter((p) => p.origin === "pack");
  const held = data.held_back ?? 0;
  $("pictures-summary").textContent =
    `${own.length} of yours, ${pack.length} built in` +
    (held ? `, ${held} held back from videos. ` : ". ") +
    (data.matching === "meaning"
      ? "Pictures are matched to what each sentence means, offline."
      : "Pictures are matched by their tags.");
  $("own-empty").hidden = own.length > 0;
  $("own-grid").replaceChildren(...own.map(pictureCard));
  $("pack-empty").hidden = pack.length > 0;
  $("pack-grid").replaceChildren(...pack.map(pictureCard));
  updateLayoutNote();
}

$("open-pictures").addEventListener("click", async () => {
  $("pictures-progress").textContent = "";
  $("pictures-problems").hidden = true;
  $("pictures-dialog").showModal();
  if (!state.pictures) await loadPictures();
  showPictures();
});
$("pictures-close").addEventListener("click", () => $("pictures-dialog").close());

// ---------- Picture viewer (review the built-in pack one by one) ----------

let viewerId = null;

// Titles come from Wikimedia and Openverse as recorded: drop "File:", file
// endings and leftover HTML so they read as plain names.
function pictureTitle(p) {
  // DOMParser makes an inert document: nothing in the title can run or load.
  const text = new DOMParser().parseFromString(p.title || "", "text/html").body.textContent || "";
  const plain = text.replace(/^File:/i, "").replace(/\.(jpe?g|png|webp|tiff?)$/i, "").replace(/_/g, " ").trim();
  return plain || p.file;
}

function packPictures() {
  return (state.pictures?.pictures ?? []).filter((p) => p.origin === "pack");
}

function showViewer() {
  const list = packPictures();
  const i = list.findIndex((p) => p.id === viewerId);
  if (i < 0) return $("viewer-dialog").close();
  const p = list[i];
  const url = assetUrl(p.path);
  $("viewer-count").textContent = `Built-in picture ${i + 1} of ${list.length}`;
  $("viewer-full").src = url;
  $("viewer-full").alt = pictureTitle(p);
  $("viewer-crop").src = url;
  $("viewer-crop").alt = `${pictureTitle(p)}, as a video crops it`;
  $("viewer-title").textContent = pictureTitle(p);
  $("viewer-creator").textContent = p.creator || "Unknown";
  $("viewer-license").textContent = p.license ? p.license.toUpperCase() : "Unknown";
  $("viewer-source").textContent = p.source || "Unknown";
  $("viewer-tags").textContent = p.tags.join(", ") || "None";
  $("viewer-status").textContent = p.held_back ? "Held back: no video will use this picture." : "In use: videos may pick this picture.";
  $("viewer-status").classList.toggle("is-held", p.held_back);
  $("viewer-hold").textContent = p.held_back ? "Use in videos again" : "Hold back from videos";
  $("viewer-hold").disabled = false;
  $("viewer-prev").disabled = i === 0;
  $("viewer-next").disabled = i === list.length - 1;
}

function openViewer(id) {
  viewerId = id;
  showViewer();
  if (!$("viewer-dialog").open) $("viewer-dialog").showModal();
  $("viewer-hold").focus();
}

function stepViewer(delta) {
  const list = packPictures();
  const next = list[list.findIndex((p) => p.id === viewerId) + delta];
  if (next) {
    viewerId = next.id;
    showViewer();
  }
}

$("viewer-prev").addEventListener("click", () => stepViewer(-1));
$("viewer-next").addEventListener("click", () => stepViewer(1));
$("viewer-close").addEventListener("click", () => $("viewer-dialog").close());
// On the document, not the dialog, so the arrows work wherever focus sits.
document.addEventListener("keydown", (e) => {
  if (!$("viewer-dialog").open) return;
  // Escape closes only the viewer, never the Pictures screen under it.
  if (e.key === "Escape") { e.preventDefault(); $("viewer-dialog").close(); return; }
  if (e.key === "ArrowLeft") { e.preventDefault(); stepViewer(-1); }
  if (e.key === "ArrowRight") { e.preventDefault(); stepViewer(1); }
});
$("viewer-dialog").addEventListener("close", () => {
  // Back to the same picture in the grid, so a long review keeps its place.
  showPictures();
  const at = packPictures().findIndex((p) => p.id === viewerId);
  document.querySelectorAll("#pack-grid .picture-open")[at]?.focus();
});

$("viewer-hold").addEventListener("click", async () => {
  const p = packPictures().find((x) => x.id === viewerId);
  const btn = $("viewer-hold");
  // Busy, not disabled: a disabled button drops keyboard focus out of the viewer.
  if (!p || btn.getAttribute("aria-busy") === "true") return;
  btn.setAttribute("aria-busy", "true");
  $("viewer-status").textContent = "Saving…";
  try {
    state.pictures = await engine(["hold-back-picture"], JSON.stringify({ id: p.id, held_back: !p.held_back }));
    showViewer();
    updateLayoutNote();
  } catch (err) {
    $("viewer-status").textContent = `Could not save that: ${err}`;
  } finally {
    btn.removeAttribute("aria-busy");
  }
});

$("add-pictures-btn").addEventListener("click", async () => {
  const picked = await tauri.dialog.open({
    multiple: true,
    directory: false,
    filters: [{ name: "Pictures", extensions: ["jpg", "jpeg", "png", "webp"] }],
  });
  const files = [].concat(picked ?? []);
  if (!files.length) return;
  const btn = $("add-pictures-btn");
  btn.disabled = true;
  $("pictures-progress").textContent = `Adding ${files.length} picture${files.length === 1 ? "" : "s"} and tagging them…`;
  try {
    const data = await engine(["add-pictures"], JSON.stringify({ files }));
    state.pictures = data;
    showPictures();
    $("pictures-progress").textContent = data.added ? `Added ${data.added}. Check the tags; they help matching.` : "Nothing new was added.";
    fillWarnings($("pictures-problems"), data.problems);
  } catch (err) {
    $("pictures-progress").textContent = String(err);
  } finally {
    btn.disabled = false;
  }
});

// ---------- Settings ----------

async function loadSettings() {
  try {
    const s = await engine(["settings"]);
    state.settings = s;
    if (s.languages) {
      state.languages = s.languages;
      fillLanguageSelect();
    }
  } catch {
    state.settings = null;
  }
}

// The key itself is never sent back to the window, so a saved key's box is
// empty. Its placeholder says a key is there.
function showKeySaved(name, saved, hint) {
  $("settings-form").elements[name].placeholder = saved ? `Saved, ending ${hint}` : "";
}

function showKeyStatus() {
  const s = state.settings;
  showKeySaved("google_api_key", s?.google_key_set, s?.google_key_hint);
  showKeySaved("deepgram_api_key", s?.deepgram_key_set, s?.deepgram_key_hint);
  showKeySaved("elevenlabs_api_key", s?.elevenlabs_key_set, s?.elevenlabs_key_hint);
  $("key-status").textContent = s?.google_key_set
    ? `A key ending ${s.google_key_hint} is saved. Type a new one to replace it, or leave the box empty to keep it.`
    : "Needed for Google Books lookups and translation. Without it, everything else still works offline.";
  $("remove-key-btn").hidden = !s?.google_key_set;
  $("deepgram-status").textContent = s?.deepgram_key_set
    ? `A key ending ${s.deepgram_key_hint} is saved, and the Deepgram voices are in the voice list. Type a new one to replace it, or leave the box empty to keep it.`
    : "Adds Karim, who says Islamic names well and costs less than Brian. To get a key: sign up at console.deepgram.com, open Settings, then API Keys, press Create a New API Key, and paste it here. It also adds Usman, who reads Urdu. They need the internet. The newest (Flux) voices cost about 4.5 US cents per 1,000 characters, roughly 5 cents for a 60-second video; the older Aura-2 voices about 3 cents. Every sentence is kept once read, so making a video again costs nothing.";
  $("elevenlabs-status").textContent = s?.elevenlabs_key_set
    ? `A key ending ${s.elevenlabs_key_hint} is saved, and the ElevenLabs voices are in the voice list. Type a new one to replace it, or leave the box empty to keep it.`
    : "Adds Brian, a deep, natural narrator. To get a key: sign in at elevenlabs.io, open the API Keys page, create a key with Text to Speech access, and paste it here. It needs the internet and costs about 8 US cents per 1,000 characters, roughly 9 cents for a 60-second video. Every sentence is kept once read, so making a video again costs nothing. ElevenLabs' free plan is for non-commercial use, and adding pay as you go credit does not appear to change that. For videos that promote books, use a paid plan (Starter or higher).";
  $("remove-elevenlabs-btn").hidden = !s?.elevenlabs_key_set;
  $("elevenlabs-limit-field").hidden = $("elevenlabs-spent").hidden = !s?.elevenlabs_key_set;
  if (s?.elevenlabs_key_set) {
    $("settings-form").elements.elevenlabs_monthly_limit.value = s.elevenlabs_monthly_limit;
    $("elevenlabs-spent").textContent = `Used this month: about $${s.elevenlabs_spent.toFixed(2)} of $${Number(s.elevenlabs_monthly_limit).toFixed(2)}, counting anything your plan already includes. `
      + "A video that would go over the limit stops before the next sentence is sent. One video can never send more than 6,000 characters (about 48 cents). Set 0 to stop all ElevenLabs use.";
  }
  $("remove-deepgram-btn").hidden = !s?.deepgram_key_set;
  $("deepgram-limit-field").hidden = $("deepgram-spent").hidden = $("deepgram-pace-field").hidden = !s?.deepgram_key_set;
  const pace = document.querySelector(`input[name="deepgram_pace"][value="${s?.deepgram_pace ?? "faster"}"]`);
  if (pace) pace.checked = true;
  if (s?.deepgram_key_set) {
    $("settings-form").elements.deepgram_monthly_limit.value = s.deepgram_monthly_limit;
    $("deepgram-spent").textContent = `Spent this month: about $${s.deepgram_spent.toFixed(2)} of $${Number(s.deepgram_monthly_limit).toFixed(2)}. `
      + "A video that would go over the limit stops before anything is sent. One video can never send more than 6,000 characters (about 27 cents). Set 0 to stop all Deepgram use.";
  }
}

// ---------- Bookcase pictures (AI) ----------
// Made only when "Make bookcase pictures" is pressed, then reused for every
// video. The engine checks the monthly limit before each picture.

const bookcaseState = { busy: false };

function showBookcase() {
  const s = state.settings ?? {};
  const pics = s.bookcase_pictures ?? [];
  const keySet = Boolean(s.openai_key_set);
  const grid = $("bookcase-grid");
  grid.replaceChildren(...pics.map((path, i) => {
    const name = path.split(/[\\/]/).pop();
    const remove = el("button", { type: "button", className: "btn btn-quiet btn-small", textContent: "Remove" });
    remove.setAttribute("aria-label", `Remove bookcase picture ${i + 1}`);
    remove.addEventListener("click", () => removeBookcase(name, remove));
    return el("li", {}, el("img", { src: tauri.core.convertFileSrc(path), alt: `AI bookcase picture ${i + 1}` }), remove);
  }));
  const room = (s.imagegen_max ?? 12) - pics.length;
  const count = Math.max(0, Math.min(s.imagegen_per_press ?? 4, room));
  const most = (count * (s.imagegen_cost ?? 0.06)).toFixed(2);
  const btn = $("bookcase-make-btn");
  btn.textContent = count ? `Make ${count} bookcase picture${count === 1 ? "" : "s"} (at most $${most})` : "Make bookcase pictures";
  btn.disabled = bookcaseState.busy || !keySet || count === 0;
  let note;
  if (!keySet) note = "AI pictures need an OpenAI API key (below). Without one, the app draws the bookcase itself.";
  else if (!pics.length) note = "No AI bookcase pictures yet. Until some are made, the drawn bookcase is used.";
  else if (count === 0) note = `${pics.length} pictures, the most kept at once. Remove some to make new ones.`;
  else note = `${pics.length} picture${pics.length === 1 ? "" : "s"}. They are made once and reused, so videos never cost anything.`;
  $("bookcase-note").textContent = note;

  showKeySaved("openai_api_key", keySet, s.openai_key_hint);
  $("openai-status").textContent = keySet
    ? `A key ending ${s.openai_key_hint} is saved. It is only used when you press "Make bookcase pictures". Type a new one to replace it, or leave the box empty to keep it.`
    : "Only for making AI bookcase pictures, and only when you press the button. About 4 to 6 US cents a picture.";
  $("remove-openai-btn").hidden = !keySet;
  $("imagegen-limit-field").hidden = $("imagegen-spent").hidden = !keySet;
  if (keySet) {
    $("settings-form").elements.imagegen_monthly_limit.value = s.imagegen_monthly_limit;
    $("imagegen-spent").textContent = `Used this month: about $${Number(s.imagegen_spent).toFixed(2)} of $${Number(s.imagegen_monthly_limit).toFixed(2)}. `
      + `Each picture is counted at $${Number(s.imagegen_cost).toFixed(2)} (OpenAI charges a little less), at most ${s.imagegen_per_press} per press and ${s.imagegen_max} kept. `
      + "A picture that would go over the limit is not made. Set 0 to stop all AI pictures.";
  }
}

async function removeBookcase(name, button) {
  if (!(await ask("Remove this bookcase picture? Books that used it get another one.", "Remove picture"))) return;
  button.disabled = true;
  try {
    const { pictures } = await engine(["bookcase-remove"], JSON.stringify({ name }));
    state.settings.bookcase_pictures = pictures;
    showBookcase();
    $("bookcase-status").textContent = "Removed.";
    $("bookcase-make-btn").focus();
  } catch (err) {
    button.disabled = false;
    $("bookcase-status").textContent = `It could not be removed: ${err}`;
  }
}

$("bookcase-make-btn").addEventListener("click", async () => {
  const s = state.settings ?? {};
  const pics = s.bookcase_pictures ?? [];
  const count = Math.max(0, Math.min(s.imagegen_per_press ?? 4, (s.imagegen_max ?? 12) - pics.length));
  if (!count || bookcaseState.busy) return;
  const most = (count * (s.imagegen_cost ?? 0.06)).toFixed(2);
  if (!(await ask(`Make ${count} bookcase picture${count === 1 ? "" : "s"} with OpenAI? This costs at most $${most}, and stops early if this month's limit is reached.`, `Pay and make ${count === 1 ? "it" : "them"}`))) return;
  bookcaseState.busy = true;
  showBookcase();
  $("bookcase-status").textContent = "Starting…";
  try {
    const got = await engine(["bookcase-make"], JSON.stringify({ count }));
    state.settings.bookcase_pictures = got.pictures;
    state.settings.imagegen_spent = got.spent;
    $("bookcase-status").textContent = `Made ${got.made.length}.` + (got.stopped ? ` ${got.stopped}` : "");
  } catch (err) {
    $("bookcase-status").textContent = String(err);
  } finally {
    bookcaseState.busy = false;
    showBookcase();
  }
});

$("remove-openai-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (!(await ask("Remove the saved OpenAI key? The bookcase pictures already made stay.", "Remove key"))) return;
  if (await saveSettings({ openai_api_key: "" }, button, "Removing…")) {
    showBookcase();
    $("settings-form").elements.openai_api_key.focus();
  }
});

$("remove-elevenlabs-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (!(await ask("Remove the saved ElevenLabs key? The ElevenLabs voices leave the voice list until you add one again.", "Remove key"))) return;
  if (await saveSettings({ elevenlabs_api_key: "" }, button, "Removing…")) {
    showKeyStatus();
    await reloadVoices();
    $("settings-form").elements.elevenlabs_api_key.focus();
  }
});

$("remove-deepgram-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (!(await ask("Remove the saved Deepgram key? The Deepgram voices leave the voice list until you add one again.", "Remove key"))) return;
  if (await saveSettings({ deepgram_api_key: "" }, button, "Removing…")) {
    showKeyStatus();
    await reloadVoices();
    $("settings-form").elements.deepgram_api_key.focus();
  }
});

// `field`: the setting to put the cursor in, such as the Deepgram key.
async function openSettings(field) {
  $("settings-form").reset();
  $("settings-error").hidden = true;
  await loadSettings();
  if (!state.settings) {
    $("settings-error").textContent = "Settings could not be read. Saving will create them again.";
    $("settings-error").hidden = false;
  }
  $("settings-form").elements.glossary.value = state.settings?.glossary ?? "";
  $("settings-form").elements.say_as.value = state.settings?.say_as ?? "";
  $("settings-form").elements.outro_text.value = state.settings?.outro_text ?? "";
  $("settings-form").elements.outro_spoken.checked = Boolean(state.settings?.outro_spoken);
  $("settings-form").elements.post_template.value = state.settings?.post_template ?? "";
  $("settings-form").elements.post_tags.value = state.settings?.post_tags ?? "";
  $("settings-form").elements.advanced.checked = Boolean(state.settings?.advanced);
  $("settings-form").elements.check_updates.checked = state.settings?.check_updates ?? true;
  $("settings-form").elements.bookcase_style.value = state.settings?.bookcase_style ?? "drawn";
  showBookcase();
  await showUpdateVersion();
  showKeyStatus();
  claudeSkill();
  resetUninstall();
  $("settings-dialog").showModal();
  if (field) $("settings-form").elements[field].focus();
}

$("open-settings").addEventListener("click", () => openSettings());

$("settings-cancel").addEventListener("click", () => $("settings-dialog").close());

async function saveSettings(payload, button, busy) {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = busy;
  $("settings-error").hidden = true;
  try {
    state.settings = await engine(["save-settings"], JSON.stringify(payload));
    return true;
  } catch (err) {
    $("settings-error").textContent = String(err);
    $("settings-error").hidden = false;
    return false;
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

$("remove-key-btn").addEventListener("click", async (e) => {
  const button = e.currentTarget;
  if (!(await ask("Remove the saved Google key? Lookups and translation stop working until you add one again.", "Remove key"))) return;
  if (await saveSettings({ google_api_key: "" }, button, "Removing…")) {
    showKeyStatus();
    $("settings-form").elements.google_api_key.focus();
  }
});

$("settings-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const form = e.target.elements;
  const payload = {
    glossary: form.glossary.value,
    say_as: form.say_as.value,
    outro_text: form.outro_text.value,
    outro_spoken: form.outro_spoken.checked,
    advanced: form.advanced.checked,
    check_updates: form.check_updates.checked,
    post_template: form.post_template.value,
    post_tags: form.post_tags.value,
  };
  const key = form.google_api_key.value.trim();
  if (key) payload.google_api_key = key;
  const deepgram = form.deepgram_api_key.value.trim();
  if (deepgram) payload.deepgram_api_key = deepgram;
  const elevenlabs = form.elevenlabs_api_key.value.trim();
  if (elevenlabs) payload.elevenlabs_api_key = elevenlabs;
  if (!$("elevenlabs-limit-field").hidden && form.elevenlabs_monthly_limit.value !== "") {
    payload.elevenlabs_monthly_limit = Number(form.elevenlabs_monthly_limit.value);
  }
  payload.bookcase_style = form.bookcase_style.value || "drawn";
  const openai = form.openai_api_key.value.trim();
  if (openai) payload.openai_api_key = openai;
  if (!$("imagegen-limit-field").hidden && form.imagegen_monthly_limit.value !== "") {
    payload.imagegen_monthly_limit = Number(form.imagegen_monthly_limit.value);
  }
  if (!$("deepgram-pace-field").hidden && form.deepgram_pace.value) payload.deepgram_pace = form.deepgram_pace.value;
  if (!$("deepgram-limit-field").hidden && form.deepgram_monthly_limit.value !== "") {
    payload.deepgram_monthly_limit = Number(form.deepgram_monthly_limit.value);
  }
  const soundsBefore = state.settings?.say_as ?? "";
  if (await saveSettings(payload, $("settings-save"), "Saving…")) {
    $("settings-dialog").close();
    if (advanced() !== Boolean(state.settings?.advanced)) applyAdvanced();
    if ((state.settings?.say_as ?? "") !== soundsBefore) offerResay();
    updateOutroNote();
    if (deepgram || elevenlabs) await reloadVoices();
    if (!$("result").hidden) loadPostTexts(true);
  }
});

// ---------- Movement and outro (milestone 8) ----------

// What the outro will show for the open book, so nobody is surprised at the end.
function updateOutroNote() {
  const book = state.selected;
  const text = (state.settings?.outro_text ?? "").trim();
  const box = $("outro-check");
  let note;
  const price = book?.price ?? "";
  const sale = price && book?.was_price ? ` (on sale: ${book.was_price} crossed out beside ${price}, and read out as on sale)` : "";
  const label = price ? `“Get it for ${price} at”${sale}` : "“Get it at”";
  const noPrice = price ? "" : " No price for this book yet: add one in Edit details and the outro says it.";
  if (!book) note = "";
  else if (book.link && text) note = `About 4 seconds: the cover, ${label} with the store link, and your line “${text}”.${noPrice}`;
  else if (book.link) note = `The cover and ${label} with the store link, read out as the site's name. About 3 seconds.${noPrice}`;
  else if (price) note = `This book has no store link, so the outro shows “Get it for ${price}”${text ? ` and your line “${text}”` : ""}. Add a link in Edit details.`;
  else if (text) note = `This book has no store link or price, so the outro shows only your line. Add them in Edit details.`;
  else note = "No store link or price for this book and no outro text in Settings, so there is nothing to show. Add them in Edit details.";
  $("outro-note").textContent = box.checked ? note : "No outro on this video.";
}

for (const radio of document.querySelectorAll('input[name="motion"]')) {
  radio.addEventListener("change", () => localStorage.setItem("kc-motion", radio.value));
}
$("opening-check").addEventListener("change", () => {
  localStorage.setItem("kc-opening", $("opening-check").checked ? "on" : "off");
});

$("outro-check").addEventListener("change", () => {
  localStorage.setItem("kc-outro", $("outro-check").checked ? "on" : "off");
  updateOutroNote();
});

// ---------- How long it will take ----------
// The engine remembers how long videos took on this computer.

function inWords(seconds) {
  if (seconds < 55) return `${Math.max(5, Math.round(seconds / 5) * 5)} seconds`;
  const minutes = Math.round(seconds / 30) / 2;
  if (minutes === 1) return "1 minute";
  return Number.isInteger(minutes) ? `${minutes} minutes` : `${Math.floor(minutes)}½ minutes`;
}

function renderEstimateRequest() {
  const voice = $("voice-select").value;
  return { book_id: state.selected?.book_id, length: selectedLength(), layout: selectedLayout(), voice, language: videoLanguage(),
    background: tableOptions().background };
}

function listEstimateRequest() {
  return { books: listState.chosen.length, per_book: listPer(), voice: $("list-voice").value, background: tableOptions().background,
    layout: document.querySelector('input[name="list-layout"]:checked').value };
}

async function estimateFor(request) {
  try {
    return await engine(["estimate"], JSON.stringify(request));
  } catch {
    return null; // only an estimate: the video can still be made
  }
}

const estimates = { timer: 0, token: 0, listToken: 0, listKey: "" };

function showEstimate() {
  clearTimeout(estimates.timer);
  const token = ++estimates.token;
  if (!state.selected || state.blocked || state.rendering) return;
  estimates.timer = setTimeout(async () => {
    const got = await estimateFor(renderEstimateRequest());
    if (token !== estimates.token) return;
    $("render-estimate").textContent = got
      ? `About ${inWords(got.seconds)} to make on this computer.${got.learned ? "" : " A first guess: it gets closer after your first video."}`
      : "";
  }, 350);
}

async function showListEstimate() {
  const request = listEstimateRequest();
  const key = JSON.stringify(request);
  if (key === estimates.listKey) return;
  estimates.listKey = key;
  const token = ++estimates.listToken;
  if (!request.books) return void ($("list-left").textContent = "");
  const got = await estimateFor(request);
  if (token === estimates.listToken && !listState.rendering) $("list-left").textContent = got ? `About ${inWords(got.seconds)} to make on this computer.` : "";
}

// Counts down while a video is made. Not announced to screen readers: the stages are.
const countdowns = {};
function startTimeLeft(id, estimate) {
  stopTimeLeft(id);
  if (!estimate) return;
  const end = Date.now() + estimate.seconds * 1000;
  const tick = () => {
    const left = (end - Date.now()) / 1000;
    $(id).textContent = left > 4 ? `About ${inWords(left)} left. You can keep using the computer.` : "Taking a little longer than expected. Still working.";
  };
  tick();
  countdowns[id] = setInterval(tick, 5000);
}
function stopTimeLeft(id) {
  clearInterval(countdowns[id]);
  $(id).textContent = "";
}

for (const input of document.querySelectorAll('.setup input[type="radio"], .setup input[type="checkbox"]')) input.addEventListener("change", showEstimate);
$("voice-select").addEventListener("change", showEstimate);

// ---------- The poem behind the voice ----------

function showPoem(wanted = $("poem-check").checked) {
  const p = state.poem ?? {};
  $("poem-check").checked = wanted;
  $("poem-options").hidden = !wanted;
  $("poem-levels").hidden = $("poem-audio").hidden = $("poem-remove-btn").hidden = !p.name;
  $("poem-file-btn").textContent = p.name ? "Choose another…" : "Choose the recording…";
  $("poem-status").classList.remove("is-error");
  $("poem-status").textContent = p.name
    ? `${p.name}, ${Math.floor(p.seconds / 60)}:${String(Math.floor(p.seconds % 60)).padStart(2, "0")} long. ${p.lines} places it can start.`
    : "Choose the recording of the poem: an audio file, or a video (only its sound is used). It stays on this computer.";
  if (p.name) $("poem-audio").src = `${assetUrl(p.path)}?v=${encodeURIComponent(p.name + p.seconds)}`;
  else $("poem-audio").removeAttribute("src");
}

function savePoemChoice() {
  localStorage.setItem("kc-poem", $("poem-check").checked ? "on" : "off");
  saveTableOptions();
}

async function loadPoem() {
  try {
    state.poem = await engine(["poem"], "{}");
  } catch {
    state.poem = {};
  }
  showPoem(localStorage.getItem("kc-poem") === "on");
}

$("poem-check").addEventListener("change", () => { showPoem(); savePoemChoice(); });

$("poem-file-btn").addEventListener("click", async () => {
  const path = await tauri.dialog.open({ multiple: false, directory: false,
    filters: [{ name: "Recording", extensions: ["mp3", "m4a", "wav", "ogg", "opus", "aac", "flac", "webm", "mp4", "mov"] }] });
  if (!path) return;
  const button = $("poem-file-btn");
  button.disabled = true;
  $("poem-status").textContent = "Reading the recording…";
  try {
    state.poem = await engine(["poem"], JSON.stringify({ path }));
    showPoem(true);
    savePoemChoice();
  } catch (err) {
    $("poem-status").textContent = String(err);
    $("poem-status").classList.add("is-error");
  } finally {
    button.disabled = false;
  }
});

$("poem-remove-btn").addEventListener("click", async () => {
  if (!(await ask("Remove the poem's recording from Kitab Clipper? Your own file and the videos already made stay.", "Remove recording"))) return;
  $("poem-audio").pause();
  $("poem-audio").removeAttribute("src");
  try {
    state.poem = await engine(["poem"], JSON.stringify({ remove: true }));
    showPoem(false);
    savePoemChoice();
  } catch (err) {
    $("poem-status").textContent = String(err);
    $("poem-status").classList.add("is-error");
  }
});

// ---------- Library videos ----------

function showLibraryVideos(videos) {
  $("library-videos-empty").hidden = videos.length > 0;
  $("library-videos-list").replaceChildren(...videos.map((v) => {
    const remove = el("button", { type: "button", className: "btn btn-quiet btn-small", textContent: "Remove" });
    remove.setAttribute("aria-label", `Remove ${v.name}`);
    remove.addEventListener("click", async () => {
      if (!(await ask(`Remove ${v.name} from Kitab Clipper? Your own file stays.`, "Remove video"))) return;
      try {
        showLibraryVideos((await engine(["library-videos"], JSON.stringify({ remove: v.name }))).videos);
        $("add-library-videos").focus();
      } catch (err) {
        $("library-videos-status").textContent = String(err);
      }
    });
    return el("li", {}, el("span", { textContent: v.name }), remove);
  }));
}

async function loadLibraryVideos() {
  try {
    showLibraryVideos((await engine(["library-videos"], "{}")).videos);
  } catch (err) {
    $("library-videos-status").textContent = `The library videos could not be read: ${err}`;
  }
}

$("add-library-videos").addEventListener("click", async () => {
  const files = await tauri.dialog.open({ multiple: true, directory: false, filters: [{ name: "Videos", extensions: ["mp4", "mov", "webm", "mkv", "m4v"] }] });
  if (!files?.length) return;
  $("add-library-videos").disabled = true;
  $("library-videos-status").textContent = "Adding…";
  try {
    const got = await engine(["library-videos"], JSON.stringify({ files }));
    showLibraryVideos(got.videos);
    $("library-videos-status").textContent = [`Added ${got.added}.`, ...got.problems].join(" ");
  } catch (err) {
    $("library-videos-status").textContent = String(err);
  } finally {
    $("add-library-videos").disabled = false;
  }
});

// ---------- The skill for Claude ----------

async function claudeSkill(payload = {}) {
  try {
    const got = await engine(["claude-skill"], JSON.stringify(payload));
    $("claude-btn").textContent = got.added ? "Update in Claude" : "Add to Claude";
    $("claude-btn").hidden = got.added && got.current;
    $("claude-remove").hidden = !got.added;
    $("claude-status").textContent = payload.remove ? "Removed." : payload.add ? "Added. Start a new Claude session and ask for a video." : got.current ? "Added to Claude on this computer." : "";
  } catch (err) {
    $("claude-status").textContent = String(err);
  }
}
$("claude-btn").addEventListener("click", () => claudeSkill({ add: true }));
$("claude-remove").addEventListener("click", () => claudeSkill({ remove: true }));

// ---------- Fix the text, and videos to make again ----------

$("fix-text-btn").addEventListener("click", async () => {
  await openBookDialog("edit", state.selected);
  $("blurb-input").focus();
});

const resay = { busy: false, label: "", stop: false };

// Each with the choices it was made with; the page's choices stand in for a
// video from before those were kept.
async function makeAgain(book, render) {
  resay.label = book.title.value;
  await engine(["render-again"], JSON.stringify({ book_id: book.book_id, length: render.length, language: render.language ?? "en",
    fallback: { voice: $("voice-select").value, layout: selectedLayout(), motion: document.querySelector('input[name="motion"]:checked').value,
      outro: $("outro-check").checked ? "on" : "off", opening: $("opening-check").checked ? "on" : "off", table: tableOptions() } }));
}

async function offerResay() {
  await loadLibrary(state.selected?.book_id);
  const found = state.books.flatMap((book) => (book.renders ?? []).filter((r) => r.resay?.length).map((render) => ({ book, render })));
  if (!found.length || making()) return;
  $("resay-list").replaceChildren(...found.map(({ book, render }, k) => {
    const box = el("input", { type: "checkbox", checked: true, value: String(k) });
    const length = render.length === FULL_LENGTH ? "full length" : `${render.length} seconds`;
    return el("li", {}, el("label", { className: "check-field" }, box,
      el("span", { textContent: `${book.title.value}, ${length}: ${render.resay.join(", ")}` })));
  }));
  resay.found = found;
  $("resay-cost").textContent = "Videos read by ElevenLabs or Deepgram pay again only for the sentences that changed.";
  $("resay-progress").textContent = "";
  $("resay-close").textContent = "Not now";
  $("resay-go").hidden = false;
  $("resay-dialog").showModal();
}

$("resay-go").addEventListener("click", async () => {
  const chosen = [...$("resay-list").querySelectorAll("input:checked")].map((b) => resay.found[Number(b.value)]);
  if (!chosen.length) return void ($("resay-progress").textContent = "Tick at least one video.");
  resay.busy = state.rendering = true;
  resay.stop = false;
  showMaking();
  $("resay-go").hidden = true;
  $("resay-close").textContent = "Stop after this one";
  let done = 0;
  const problems = [];
  for (const { book, render } of chosen) {
    if (resay.stop) break;
    try {
      await makeAgain(book, render);
      done += 1;
    } catch (err) {
      problems.push(`${book.title.value}: ${err}`);
    }
  }
  resay.busy = state.rendering = false;
  showMaking();
  await loadLibrary(state.selected?.book_id);
  $("resay-progress").textContent = [`Made ${done} of ${chosen.length} again.`, ...problems].join(" ");
  $("resay-close").textContent = "Done";
  $("resay-close").disabled = false;
});

$("resay-close").addEventListener("click", () => {
  if (!resay.busy) return $("resay-dialog").close();
  resay.stop = true;
  $("resay-close").disabled = true;
});
$("resay-dialog").addEventListener("cancel", (e) => { if (resay.busy) e.preventDefault(); });

$("resay-btn").addEventListener("click", async () => {
  const book = state.selected;
  const render = book?.renders?.find((r) => r.length === selectedLength() && (r.language ?? "en") === videoLanguage());
  if (!render || making()) return;
  state.rendering = true;
  showMaking();
  $("render-progress").classList.remove("is-error");
  let failed = null;
  try {
    await makeAgain(book, render);
  } catch (err) {
    failed = err;
  }
  state.rendering = false;
  showMaking();
  await loadLibrary(book.book_id);
  if (failed) showFailed($("render-progress"), failed);
  else $("render-progress").textContent = "Done. Your video has the new sounds.";
});

// ---------- Start ----------

{
  const motion = localStorage.getItem("kc-motion");
  const radio = motion && document.querySelector(`input[name="motion"][value="${motion}"]`);
  if (radio) radio.checked = true;
  $("outro-check").checked = localStorage.getItem("kc-outro") !== "off";
  $("opening-check").checked = localStorage.getItem("kc-opening") !== "off";
  restoreTableOptions();
}
loadPictures();
loadPoem();
loadLibraryVideos();
loadSettings().then(() => {
  applyAdvanced();
  updateOutroNote();
  if (state.settings?.check_updates ?? true) checkForUpdates(true);
  // Sales come and go: the store's prices are checked when the app opens,
  // at most every 12 hours.
  checkPrices(true);
});

// ---------- Updates ----------
// The engine checks GitHub's latest release and downloads its Setup, which
// must match GitHub's checksum. Installing closes the app and opens Setup,
// which keeps books, videos and settings.

const update = { info: null, busy: false, installing: false, version: null };

async function currentVersion() {
  if (!update.version) {
    try { update.version = await tauri.app.getVersion(); } catch { update.version = "0.0.0"; }
  }
  return update.version;
}

async function showUpdateVersion() {
  $("update-version").textContent = `This is Kitab Clipper ${await currentVersion()}.`;
  if (!update.busy) showUpdateStatus();
}

function showUpdateStatus(error) {
  const status = $("update-status");
  const info = update.info;
  status.classList.toggle("is-error", Boolean(error));
  // Stays offered after a failed download, so "Try again" has a button.
  $("update-install-btn").hidden = !(info?.newer && info.installed && info.checkable);
  if (error) {
    status.textContent = String(error);
  } else if (!info) {
    status.textContent = "";
  } else if (!info.newer) {
    status.textContent = `You have the newest version (${info.latest}).`;
  } else if (!info.installed) {
    status.textContent = `Version ${info.latest} is out. This copy runs from the project folder, so it is updated by rebuilding it; Setup updates installed copies.`;
  } else if (!info.checkable) {
    status.textContent = `Version ${info.latest} is out, but GitHub gave no checksum for it, so it is not downloaded here. Get it from the GitHub releases page.`;
  } else {
    status.textContent = `Version ${info.latest} is out (${info.size_mb} MB${info.published ? `, published ${info.published}` : ""}).`;
  }
}

async function checkForUpdates(quiet) {
  if (update.busy) return;
  update.busy = true;
  $("update-check-btn").disabled = true;
  if (!quiet) $("update-status").textContent = "Checking GitHub…";
  try {
    update.info = await engine(["update-check", await currentVersion()]);
    update.busy = false;
    showUpdateStatus();
    if (quiet && update.info.newer && update.info.installed) {
      $("update-bar-text").textContent = `Kitab Clipper ${update.info.latest} is available.`;
      $("update-bar").hidden = false;
    }
  } catch (err) {
    update.busy = false;
    if (!quiet) showUpdateStatus(err); // on opening, a failed check stays silent
  } finally {
    $("update-check-btn").disabled = false;
  }
}

$("update-check-btn").addEventListener("click", () => checkForUpdates(false));

$("update-bar-btn").addEventListener("click", () => {
  $("update-bar").hidden = true;
  $("open-settings").click();
  setTimeout(() => $("update-install-btn").hidden ? $("update-check-btn").focus() : $("update-install-btn").focus(), 400);
});
$("update-bar-close").addEventListener("click", () => { $("update-bar").hidden = true; });

$("update-install-btn").addEventListener("click", async () => {
  const info = update.info;
  if (!info?.newer || update.busy) return;
  if (making()) {
    showUpdateStatus("A video is being made. Wait for it to finish, then update.");
    return;
  }
  if (!(await ask(`Download Kitab Clipper ${info.latest} (${info.size_mb} MB) and install it?\n\nWhen the download is done, Kitab Clipper closes and Setup opens: press Update there. Your books, videos, recordings and settings are kept.`, "Download and install"))) return;
  update.busy = update.installing = true;
  showMaking();
  $("update-install-btn").disabled = $("update-check-btn").disabled = true;
  $("update-status").classList.remove("is-error");
  $("update-status").textContent = "Starting the download…";
  try {
    const got = await engine(["update-download", await currentVersion()]);
    $("update-status").textContent = "Downloaded and checked. Closing Kitab Clipper and opening Setup…";
    await invoke("run_update", { path: got.path });
  } catch (err) {
    update.busy = update.installing = false;
    showMaking();
    showUpdateStatus(err);
  } finally {
    $("update-install-btn").disabled = $("update-check-btn").disabled = false;
  }
});
loadLibrary();
loadVoices();

// ---------- Uninstall (Settings) ----------

// Two steps, so one stray click never starts it: the button asks, the second confirms.
async function resetUninstall() {
  $("uninstall-confirm").hidden = true;
  $("uninstall-confirm").disabled = false;
  $("uninstall-cancel").hidden = true;
  $("uninstall-btn").hidden = false;
  $("uninstall-status").textContent = "";
  let installed = false;
  try {
    installed = await invoke("can_uninstall");
  } catch {
    installed = false;
  }
  $("uninstall-btn").disabled = !installed;
  if (!installed) $("uninstall-status").textContent = "This copy was not installed with Setup, so there is nothing to uninstall here.";
}

$("uninstall-btn").addEventListener("click", () => {
  $("uninstall-btn").hidden = true;
  $("uninstall-confirm").hidden = false;
  $("uninstall-cancel").hidden = false;
  $("uninstall-status").textContent = "Kitab Clipper will close now. Anything still being made is stopped.";
  $("uninstall-cancel").focus();
});

$("uninstall-cancel").addEventListener("click", () => {
  resetUninstall();
  $("uninstall-btn").focus();
});

$("uninstall-confirm").addEventListener("click", async () => {
  $("uninstall-confirm").disabled = true;
  $("uninstall-status").textContent = "Opening the uninstaller…";
  try {
    await invoke("run_uninstall");
  } catch (err) {
    $("uninstall-status").textContent = String(err);
    $("uninstall-confirm").disabled = false;
  }
});


// ---------- Tabs: One book / Book lists ----------

const TABS = [["tab-books", "books-panel"], ["tab-lists", "lists-panel"]];

function showTab(id, focus = false) {
  for (const [tab, panel] of TABS) {
    const on = tab === id;
    $(tab).setAttribute("aria-selected", String(on));
    $(tab).tabIndex = on ? 0 : -1;
    $(panel).hidden = !on;
  }
  if (focus) $(id).focus();
  stopSample();
  if (id === "tab-lists") loadListVoices();
}

for (const [tab] of TABS) {
  $(tab).addEventListener("click", () => showTab(tab));
  $(tab).addEventListener("keydown", (e) => {
    const i = TABS.findIndex(([t]) => t === tab);
    const next = { ArrowRight: i + 1, ArrowLeft: i - 1, Home: 0, End: TABS.length - 1 }[e.key];
    if (next === undefined) return;
    e.preventDefault();
    showTab(TABS[(next + TABS.length) % TABS.length][0], true);
  });
}

// ---------- Book lists ----------

const LIST_MIN = 2;
const LIST_MAX = 5;
const listState = { chosen: [], rendering: false, voicesLoaded: false, postingSites: new Set() };

function listBooks() {
  return state.books.filter((b) => !b.error);
}

function renderListPick() {
  const books = listBooks();
  listState.chosen = listState.chosen.filter((id) => books.some((b) => b.book_id === id));
  $("list-pick-empty").hidden = books.length > 0;
  $("list-pick").replaceChildren(...books.map((book) => {
    const box = el("input", { type: "checkbox", checked: listState.chosen.includes(book.book_id) });
    box.disabled = !box.checked && listState.chosen.length >= LIST_MAX;
    box.addEventListener("change", () => {
      if (box.checked) listState.chosen.push(book.book_id);
      else listState.chosen = listState.chosen.filter((id) => id !== book.book_id);
      renderListPick();
    });
    return el("li", {}, el("label", {}, box, el("img", { src: assetUrl(book.cover_path), alt: "" }),
      el("span", {}, el("span", { className: "t", textContent: book.title.value }), el("span", { className: "a", textContent: book.author.value }))));
  }));
  renderListOrder();
}

function moveInList(i, by) {
  const j = i + by;
  if (j < 0 || j >= listState.chosen.length) return;
  [listState.chosen[i], listState.chosen[j]] = [listState.chosen[j], listState.chosen[i]];
  renderListOrder();
  // Keep the keyboard on the same button after the row moves.
  $("list-order").children[j]?.querySelector(by < 0 ? ".up" : ".down")?.focus();
}

function renderListOrder() {
  const byId = Object.fromEntries(listBooks().map((b) => [b.book_id, b]));
  const n = listState.chosen.length;
  $("list-order-empty").hidden = n > 0;
  $("list-order").replaceChildren(...listState.chosen.map((id, i) => {
    const title = byId[id]?.title.value ?? id;
    const up = el("button", { type: "button", className: "btn btn-quiet btn-small up", textContent: "↑", disabled: i === 0 });
    up.setAttribute("aria-label", `Move ${title} up`);
    up.addEventListener("click", () => moveInList(i, -1));
    const down = el("button", { type: "button", className: "btn btn-quiet btn-small down", textContent: "↓", disabled: i === n - 1 });
    down.setAttribute("aria-label", `Move ${title} down`);
    down.addEventListener("click", () => moveInList(i, 1));
    const remove = el("button", { type: "button", className: "btn btn-quiet btn-small", textContent: "Remove" });
    remove.setAttribute("aria-label", `Remove ${title} from the list`);
    remove.addEventListener("click", () => {
      listState.chosen.splice(i, 1);
      renderListPick();
    });
    return el("li", {}, el("span", { textContent: title }), up, down, remove);
  }));
  $("list-title").placeholder = `${Math.max(n, LIST_MIN)} books worth reading`;
  updateListButton();
}

function listPer() {
  return Number(document.querySelector('input[name="list-per"]:checked').value);
}

function updateListButton() {
  const n = listState.chosen.length;
  const btn = $("list-render");
  const tooLong = n * listPer() + 12 > 180;
  const now = making();
  btn.disabled = Boolean(now) || n < LIST_MIN || tooLong || !listState.voicesLoaded;
  btn.textContent = now === "list" ? "Making the video…" : now ? WAIT[now] : n < LIST_MIN ? `Choose at least ${LIST_MIN} books` : `Make a video of ${n} books`;
  const progress = $("list-progress");
  if (!listState.rendering && tooLong) {
    progress.textContent = `${n} books at ${listPer()} seconds each runs past 3 minutes, the longest a Short can be. Choose fewer seconds per book.`;
    progress.classList.add("is-error");
  } else if (!listState.rendering && progress.classList.contains("is-error") && progress.dataset.kind !== "render") {
    progress.textContent = "";
    progress.classList.remove("is-error");
  }
  if (!listState.rendering) showListEstimate();
}

for (const radio of document.querySelectorAll('input[name="list-layout"]')) radio.addEventListener("change", updateListButton);
for (const radio of document.querySelectorAll('input[name="list-per"]')) radio.addEventListener("change", updateListButton);

async function loadListVoices() {
  if (listState.voicesLoaded) return;
  const select = $("list-voice");
  try {
    const voices = await engine(["voices", "en"]);
    listState.voices = voices;
    select.replaceChildren(...Object.entries(groupVoices(voices)).map(([group, list]) => voiceGroup(group, list)));
    select.value = localStorage.getItem("kc-list-voice") ?? startingVoice(voices);
    if (!select.value) select.value = voices[0]?.id ?? "";
    select.disabled = false;
    listState.voicesLoaded = true;
    state.voiceSearch?.list();
    showPicks("list", voices);
  } catch (err) {
    $("list-voice-picks").textContent = "Voices unavailable";
    select.replaceChildren(el("option", { textContent: "Voices unavailable" }));
    $("list-progress").textContent = `The voices could not be loaded: ${err}`;
    $("list-progress").classList.add("is-error");
  }
  updateListButton();
}

$("list-voice").addEventListener("change", () => {
  localStorage.setItem("kc-list-voice", $("list-voice").value);
  stopSample();
  $("list-voice-play-note").textContent = "";
  showPicks("list", listState.voices ?? []);
});

$("list-render").addEventListener("click", async () => {
  if (making()) return;
  listState.rendering = true;
  const progress = $("list-progress");
  progress.classList.remove("is-error");
  progress.dataset.kind = "";
  progress.textContent = "Starting…";
  showMaking();
  try {
    startTimeLeft("list-left", await estimateFor(listEstimateRequest()));
    const result = await engine(["render-list"], JSON.stringify({
      books: listState.chosen,
      title: $("list-title").value.trim(),
      voice: $("list-voice").value,
      per_book: listPer(),
      layout: document.querySelector('input[name="list-layout"]:checked').value,
      motion: document.querySelector('input[name="list-motion"]:checked').value,
      table: tableOptions(),
    }));
    const player = $("list-player");
    player.src = `${assetUrl(result.video)}?v=${Date.now()}`;
    player.dataset.path = result.video;
    $("list-meta").textContent = `${Math.round(result.seconds)} seconds. Saved as ${result.video}`;
    fillWarnings($("list-warnings"), result.warnings);
    $("list-caption").value = result.texts.tiktok.caption;
    $("list-yt-title").value = result.texts.youtube.title;
    $("list-yt-description").value = result.texts.youtube.description;
    $("list-post-status").textContent = "";
    $("list-result").hidden = false;
    progress.textContent = "Done. Your list video is ready.";
  } catch (err) {
    showFailed(progress, err);
    progress.dataset.kind = "render";
  } finally {
    stopTimeLeft("list-left");
    listState.rendering = false;
    showMaking();
  }
});

$("list-reveal").addEventListener("click", () => {
  const path = $("list-player").dataset.path;
  if (path) tauri.opener.revealItemInDir(path).catch(() => {});
});

for (const button of document.querySelectorAll(".list-post-btn")) {
  button.addEventListener("click", async () => {
    const site = button.dataset.site;
    const video = $("list-player").dataset.path;
    const status = $("list-post-status");
    status.classList.remove("is-error", "is-done");
    if (!video) return;
    const texts = site === "youtube"
      ? { title: $("list-yt-title").value.trim(), description: $("list-yt-description").value.trim() }
      : site === "drive" ? {} : { caption: $("list-caption").value.trim() };
    if (Object.values(texts).some((t) => !t)) {
      status.textContent = site === "youtube" ? "Write a YouTube title and description first." : "Write a caption first.";
      status.classList.add("is-error");
      return;
    }
    listState.postingSites.add(site);
    try {
      const file = await videoFor(site, video, status);
      await invoke("open_post", { siteKey: site, video: file, texts });
    } catch (err) {
      status.textContent = String(err);
      status.classList.add("is-error");
    }
  });
}
