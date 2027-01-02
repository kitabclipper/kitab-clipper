# Kitab Clipper: Build Plan

Public on GitHub at `kitabclipper/kitab-clipper`. Each version is delivered as a Setup installer on its Releases page.

## 1. What it does
Takes a book from amibookstore.us (or entered by hand), and makes a vertical TikTok video of **30, 45 or 60 seconds**. The voice reads the **title, author, page count and the store's own blurb** (trimmed, never rewritten) over the **untouched cover** and matching stock images, with word-by-word captions. Built for one person working from a laptop while traveling, so it is offline-first.

## 2. Target machines
| Build | Devices |
|---|---|
| Windows ARM64 | Snapdragon Surfaces (Pro 11, Laptop 7, 2025 Pro/Laptop) |
| Windows x64 | Intel Surfaces (Pro 9/10, Laptop 5/6) and the AMD RX 7600 XT desktop |

Everything runs on the processor. No graphics card required.

## 3. Stack
- **UI:** Tauri desktop window (milestone 3)
- **Engine:** Python, bundled inside the app folder
- **Video:** FFmpeg, 1080x1920, 30 fps, H.264 + AAC
- **Storage:** `data\` folder next to the app (library, settings, keys, renders)

## 4. Getting book info
- **Store window (built):** amibookstore.us blocks programs that fetch its pages (HTTP 429), but a real browser visit works. "Get from the store" opens the store in a window inside the app (Edge WebView2). On a book page a "Use this book in Kitab Clipper" button reads the page's own product data (schema.org Product/Book: title, description with paragraph breaks, author and language on newer pages, cover link; Language and ISBN lines as a fallback). One page, when clicked; never crawls.
  - The store page gets no app permissions. It talks to the app only by navigating to `https://kitab-clipper.invalid/...`, which the app intercepts and cancels; book data is accepted only with a one-time code. Links outside the store open in the normal browser.
  - The cover is downloaded from the store's image server with resize options removed, so it is the file as uploaded (checked: byte-identical), and verified as a real image.
  - Everything lands in the Add form for review. Unchanged fields are labelled "from the store"; the history keeps the store link and ISBN. Picking a book already in the library warns first (same store link or ISBN).
  - The store does not list page counts, and authors only on newer pages (sometimes in Urdu script: the form asks for English letters).
  - A Shopify Storefront API token would still be the tidier route if store admin access is ever available.
  - Only merchant-written text is used, never Shopify's AI-"inferred" catalog descriptions.
- **By hand:** title, author, pages, blurb, cover file.
- **Google Books fallback** for missing fields, with a visible warning naming each field that came from Google.

## 5. Never-change-the-book rules
- Cover is copied byte for byte and fingerprinted (SHA-256). The engine refuses to render if it changed.
- Cover is only scaled whole. Blur and darkening apply to a separate background copy only.
- Title, author, pages, blurb are locked records. Every value carries its source (`store`, `manual`, `google`, `translated`).
- Blurb is trimmed by dropping whole sentences from the end. The splitter verifies it never alters a character.
- AI voice never reads scripture. Only title, author, description.

## 6. Script and lengths
`<Title>, by <Author>. <N> pages.` then the trimmed blurb.

| Length | Total words (about 2.5/s) |
|---|---|
| 30 s | ~70 |
| 45 s | ~108 |
| 60 s | ~146 |

The real audio is measured. If it runs long, another trailing sentence is dropped. If even the first sentence does not fit, the app suggests a longer length.

## 7. Languages and translation
| Book | Output |
|---|---|
| English | English video |
| Spanish | Spanish, English (translated), or both |
| Urdu / Arabic | English video (translated) + optional native video with a recorded voice |

- Use the store's own English text first.
- Otherwise **Google Cloud Translation** (official API) when the book is added, cached locally, with a glossary for religious terms and names.
- Offline fallback: **Opus-MT**, marked as a draft.
- Side-by-side review must be approved before rendering.
- Video shows a small "Translated from Urdu" tag.

## 8. Voices
| Voice | Where | Languages | Role |
|---|---|---|---|
| Kokoro (int8, ~90 MB) | Offline | English, Spanish | Default |
| Deepgram Aura-2 | Online | English, Spanish, more | Premium, saves battery |
| Record your own | Offline | Any, incl. Urdu/Arabic | Main path for native-language videos |
| Plug-in slot | | | Qwen3-TTS / Chatterbox / future Urdu models |

Measured on the Ryzen 5 5600X: about 5 s of speech generated in 4 s (first call, includes warm-up).

## 9. Captions
Word-by-word, inside TikTok's safe area (x 90 to 910, y 220 to 1480). Caption text is always the script's own words.

**Timing (built):** each sentence is voiced separately, so sentence start/end times are exact; times inside a sentence are spread by word length plus Kokoro's comma and full-stop pauses. No extra download. Optional upgrade later: faster-whisper or Deepgram alignment for tighter word timing.

**Look:** Georgia bold (book serif, present on every Windows install), white with black outline, one gold accent (#F2C14E) for the spoken word and the title card. Title card shows the stored title and author while the title line is spoken.

RTL Urdu/Arabic captions with bundled Noto Naskh / Nastaliq fonts come in milestone 7.

## 10. Stock images
- Built-in pack: 150 to 300 CC0 / public-domain portrait images, tagged at build time.
- Add-your-own folders, tagged locally with CLIP while plugged in.
- Stock images can zoom, pan and crop. The cover only ever gets a whole-picture zoom that never crops (milestone 8).

## 11. Screens
Library, Add book, Book review, Video setup, Preview and render, Settings.

## 12. Travel workflow
Online: add books (info, covers, translations cached). Offline: review, voice, render. Online again: optional Deepgram re-voice, export.

## 13. Accounts and keys
- Google Cloud (one key): Books + Translate
- Deepgram: optional

## 14. Delivery (see milestone 12: one Setup file)
```
KitabClipper-<ver>-arm64.zip / KitabClipper-<ver>-x64.zip
KitabClipper\
  KitabClipper.exe
  engine\   models\   stock\   vendor\ffmpeg\
  data\     (user library, settings, keys, renders)
```
Updates: Settings, Update from file (keeps `data\`), or unzip and copy `data\` across. Unsigned, so Windows shows "unknown publisher" the first time.

## 15. Milestones
1. **Core engine** (done): locked book record, manual add, sentence trimming, Kokoro voice, FFmpeg cover video
2. **Rules and lengths** (done): word-by-word captions, title card, safe areas, 30/45/60 s, post-render checks (cover fingerprint, captions match script, video length), unit tests in `engine/tests`
3. **Desktop app** (done, first version): Tauri window running the Python engine via `python -m kitab.api` (JSON lines, live progress). Screens: library list, book view with locked details and source labels, "what will be read" preview, length + voice, render with progress, video player, Show in folder, Add a book dialog with validation. Calm library look (paper, ink, oxblood, one gilt accent; Georgia headings, Segoe UI controls), light default with dark toggle, all text pairs pass WCAG AA, keyboard and narrow-window layouts checked. Placeholder "KC" icon until a real logo exists.
4. **Google, translation, editing, honorifics** (done, needs a real Google key to try live):
   - Settings: Google Cloud API key (stored in `data\settings.json`, never shown back, only its last 4 characters) and a translation glossary ("original = English" lines).
   - Google Books lookup fills only empty fields, only when picked, and labels them "from Google Books".
   - Books have a language (English, Urdu, Arabic, Persian, Bengali, Hindi, Spanish, French, German, Portuguese, Russian, Turkish, Indonesian, Swahili). Non-English books need an English translation (Google, HTML mode, glossary terms and honorifics wrapped in `notranslate`), reviewed side by side, corrected and approved before a video can be made. Videos carry a "Translated from Urdu" label.
   - Edit details: every field, language and cover can be changed by hand. Each change is saved in the book's history with the old value; changing title, blurb or language clears the translation; videos made before an edit are marked as out of date. A cover damaged on disk can be repaired with Replace cover.
   - Honorifics (`engine/kitab/honorifics.py`): ﷺ and the other signs, (sa) (as) (ra) (rh) (aba) and dotted R.A. style forms, bare PBUH / SAW / SWT. Captions show them as written; the voice says the English meaning set in `SPOKEN`, set off with commas mid-sentence. (as), (ra) and (rh) pick him, her or them from the words just before (women's names and titles, "Companions", "X and Y"), defaulting to him. Dotted forms never end a sentence.
   - Blank lines in a blurb always end a sentence, so heading lines without a full stop stay short.
5. **Stock pictures** (done):
   - Three looks per video: Cover only (as before), Behind the cover (cover big and still, slowly moving stock pictures behind it) and Full scenes (title on the full cover, full-screen pictures with a small cover inset, full cover at the end). One picture per blurb sentence, long sentences split, short ones merged, 0.35 s crossfades.
   - Only stock pictures move or get cropped. The cover is always placed whole.
   - CLIP (Xenova/clip-vit-base-patch32, quantised ONNX, 154 MB in `vendor\clip`) runs offline: matches each scene's sentence to a picture (blended with the whole blurb so the mood holds), tags your own pictures, and screens the pack.
   - Built-in pack (`stock\pack`): CC0 / public domain only, from Openverse, built by `tools\build_stock_pack.py`, which records title, creator, licence and source for every picture. Pictures with people, other faiths' religious images, statues, text-heavy images and near duplicates are dropped automatically (checking the visible 9:16 crop in three pieces so small figures are caught) and by hand review (list in the script).
   - **Rule: nothing relating to prophets or people**, to avoid any controversy. No people (even small figures), no portraits, no name roundels of any person, no shrines or tombs of prophets, imams or saints, no documents tied to a named person. Enforced three ways: CLIP labels, a title check (prophet, shrine, tomb, imam, hazrat, imambara and similar), and hand review. Shrines are left to the title check and hand review because to CLIP a domed tomb and an ordinary mosque look the same.
   - **Rule: no Arabic writing** (calligraphy, manuscripts, inscription bands, signs). The calligraphy and manuscript topics are gone, CLIP labels and the title check catch most of it, and hand review the rest.
   - **Pictures follow what the book talks about**: topics for war (jets, warships, tanks, ruins), peace, science, space, disasters, money, justice, time, travel, industry, farming, birds and prayer, so a sentence about the World War can show a jet. Jets and tanks pass; only hand weapons count as unsuitable.
   - The builder makes the new pack in `stock\pack.new` and swaps it in only when complete, so a failed run never leaves a half-empty pack.
   - Your review in the app: Pictures, Built in, open any picture for a large view (whole picture and the tall part a video shows), its title, creator, licence and source, and **Hold back from videos** / **Use in videos again**. Previous and Next, arrow keys, Escape back to the same spot in the grid. Held-back pictures stay listed, faded and labelled, and are never used; the list is `data\stock\held-back.json`, the pack files are never changed.
   - Your own pictures (Pictures screen): copied in byte for byte, tagged automatically, tags editable, removable, preferred when they fit equally well.
   - Every video with stock pictures gets a credits.txt with each picture's licence and source.
6. **Approved titles** (done): the TASNIF style guide's Appendix B (80 of the Promised Messiah's (as) books; rows 3 to 13 and row 2's English title are missing from the copy supplied) is in `engine\kitab\data\tasnif_titles.json`, read from the PDF by text position so the marked letters (ā, ḥ, ṣ) survive.
   - Add and Edit forms: when the title is one of these books, in any spelling or hyphenation, the approved English title is offered with "Use this title" and Undo. Never applied by itself. A title taken this way is noted in its source ("approved English title for …").
   - Translation: the transliterated titles are glossary terms (your own glossary lines win), and a translated title that names one of these books becomes its approved English title, still reviewed before approval.
   - Voice: marked letters are read as plain letters (Ḥaqīqatul-Waḥī as Haqiqatul-Wahi, Qur’ān as Quran); before this the voice spelled out character codes. Captions keep the marks. English apostrophes (Noah’s, don’t) stay.
7. **Every picture from the store, and blurb from a photo** (done 2026-12-09):
   - The store window reads every picture of the book in the store's order (Shopify's own list at the page address plus ".js"), up to 12, and Kitab Clipper downloads them all, untouched, four at a time (8 pictures in under a second).
   - The Add form shows them all under "Pictures of the book": pick which is the cover (the first, unless you choose another), tick which to keep for videos. Edit details shows the book's pictures too: untick to remove, or "Add pictures of the book" for your own photos of the back cover or inside pages. Each is copied byte for byte with a fingerprint, like the cover, and listed under the cover on the book's page.
   - In videos they come before any stock picture and are only ever scaled as a whole: in Full scenes in the cover's place over a blurred copy of themselves; in Behind the cover the front cover steps aside for that scene (never during the title). A picture changed outside the app is skipped.
   - Blurb from a photo: "Read blurb" on any picture of the book, or "Read from a photo" for any photo or screenshot. Windows' built-in text recognition, offline, no download, about 1 second. Small pictures are read from a doubled grey copy; the title and web addresses are left out; raised honorifics that Windows joins to the name ("Messiahas") get their brackets back. The text goes into the form with a "check every word" note and Undo, and the book records the blurb as "read from a photo" (or "then corrected by hand").
   - Results: a flat printed back cover (Signs of the Living God) reads word for word; a photo of a shiny book (Barahin-e-Ahmadiyya V) reads with errors to correct.
   - Not done: Tesseract fallback (needs a download). Arabic needs the Arabic language pack in Windows Settings, Time and language; Windows has no Urdu text recognition, so Urdu would need Tesseract.
   - Also: **Delete book** (in Edit details). The book and its videos move to `data\deleted`, and Undo appears straight away.
   - Running well on a laptop: the voice list no longer loads the 92 MB voice model (1.35 s down to about 0.3 s at every start); Compare voices loads the model once, not 12 times; picture grids show small previews (the pack ships them, your own get one on first view) instead of decoding 160 full-size photos; the library list checks the book's pictures by size and leaves the full fingerprint check to video time.
8. **Ken Burns and outros** (done 2026-12-09):
   - Ken Burns on every look, including Cover only: a slow zoom and drift. On the cover it stays a whole-picture zoom that never crops (the cover starts smaller than the frame and grows, always fully visible), so the never-change-the-book rule holds. Stock and the book's own pictures can zoom and pan freely. Strength choosable: Off, Gentle, Strong.
   - Outro at the end of every video (can be switched off per video): the cover, "Get it at" and the book's store link exactly as given to Kitab Clipper, read out as "available at amibookstore dot u s" so the full link is not spelled aloud.
   - Settings gets "Text for every outro" (for example a call to follow, or a line about the Jamaat), shown under the link on all outros and optionally spoken. Empty means no extra line.
   - Books added by hand can have a store link added in Edit; without one the outro shows only the custom text.
   - The outro adds about 3 to 4 seconds, taken out of the 30/45/60 s budget so videos stay the chosen length.
    - Built: Movement (Still, Gentle, Strong) and "End with an outro" on the book screen, remembered between runs, with a note saying what the outro will show for the open book. The cover and the book's own pictures grow from 93% (Gentle) or 85% (Strong) of their box and are never cropped; stock pictures zoom to 108% or 118% while they drift. Every look now renders through one path. The outro is recorded first and its seconds are kept out of the blurb's budget; long links wrap after a "/" and never mid-word unless one part is too long.
    - Faster on a laptop: the narration is recorded once. A small overshoot is fixed by playing it up to 9% faster with the pitch kept (FFmpeg atempo), with caption timings rescaled to match, instead of recording everything again at a higher speed. When a sentence has to go, the voice reuses the sentences it already recorded. A 30 s render went from about 50 s to 30 to 34 s on the desktop.
    - Smooth movement (after "too jittery"): FFmpeg's scale/zoompan/crop can only move whole pixels, and x264 skipped the tiny per-frame changes, so slow zooms came out as hops (the cover was frozen on 108 of 118 frames, then jumped). All movement now uses the perspective filter, which places pictures at fractions of a pixel, and x264 runs with no-fast-pskip and deadzone-inter=0. Measured: no frozen frames in any look. Movement toned down a little (Gentle: cover from 95%, stock to 106%; Strong: 90% and 112%). Still pictures are decoded, blurred and fitted once per scene and repeated, and x264 uses veryfast, so a 30 s video now takes 23 to 32 s on the desktop.
    - If the blurb's first sentence cannot fit beside the outro, the outro is shown without being read out, and as a last resort left off, with a note saying so.
    - Outro look (after "make the outros look more appealing"): a larger cover with a soft shadow drawn behind it (the cover itself untouched) over a darker, vignetted background; a short gold rule that draws outwards; "GET IT AT" in spaced gold capitals; the site large in white Georgia and the rest of the link smaller underneath, which together are still the exact link; then the line from Settings in italics. Each line fades in and rises into place one after another. Long links drop to a smaller size so they take at most two lines and everything stays above TikTok's caption area.
    - Topic pictures (milestone 5 follow-up, done 2026-12-09): 1,415 candidates for about 40 new topics (war, science, sky, weather, farming, travel and more) went through the CLIP filter, then every picture that passed was checked by eye: 61 removed by hand for Arabic calligraphy, printed captions or watermarks, people, coins with faces, and clipart on fake transparent backgrounds. The pack tool now also drops copies of a removed picture that were downloaded under another search. Pack: 246 pictures.
    - Topic words steer the match: when a scene's words name a subject (war, atomic bomb, kings and empires, science, stars, earthquake, flood, disease, peace, books, harvest, trains, ships) pictures from those topics get a clear lead, and a topic is not repeated within one video while others fit. The mushroom cloud is only used when the text names an atomic or nuclear bomb, never for war in general.
9. **Most human male voice** (done 2026-12-09, except the two options that need your go-ahead):
   - Done 2026-12-09: **Compare voices** screen beside the voice list. It reads the first lines of the open book's blurb with 12 male candidates (10 Kokoro voices and 2 blends: Michael and Fenrir, George and Lewis), plays them one at a time, and "Use this voice" makes one the default. Samples are kept in `data\voice-samples`, so only the first opening takes about a minute.
   - Blends mix two Kokoro voices' style vectors by weight (`am_michael:6+am_fenrir:4`); they work anywhere a voice name does, including in the voice list.
   - Done 2026-12-09: **My own recording** at the top of the voice list. "Record with teleprompter" shows the exact words for the chosen length in large light text on dark, starting on a gold reading line; after a 3-2-1 count they scroll at the pace that reaches the end as the time runs out (Slower and Faster buttons, or scroll by hand), with a microphone level bar and a clock. Then play it back, try again, or "Use this take". "Use an audio file" takes a recording from a phone instead (MP3, M4A, WAV, WebM and more).
   - The captions are always the script's own words, never speech recognition. Their timing comes from the recording: the app finds where the voice is speaking, matches each full stop to a real pause, and spreads each sentence's words over its own stretch of speech. The take is cleaned up (rumble filter, even loudness, silence trimmed). Up to 9% over is played slightly faster with the pitch kept; more than that asks for a faster read or a longer video. With your own voice the outro is shown, not read out.
   - A recording belongs to one book, length and exact script: if the blurb is edited afterwards the app says the words changed and asks for a new take, so voice and captions never disagree. Takes are kept in `data\recordings`.
   - Done 2026-12-09: **plug-in slot**. Any text-to-speech program that writes a WAV can be added as `data\voices\plugins\<name>\voice.json` (a label and the command, with {text}, {text_file} and {out} placeholders). It appears under "Added voices" in the voice list and in Compare voices, and is fitted and captioned like the built-in voices. The program runs without a shell, so a book's text can never run as a command.
   - Deepgram Aura-2 added (2026-12-09): paste a Deepgram API key in Settings and its English voices (Orion, Arcas, Apollo, Zeus and more, men's and women's) join the voice list, with "Hear the voices" samples. Each sentence read is kept on this PC, so re-rendering or changing the music never pays twice; after a render the warnings say how many characters were sent and roughly what it cost (about $0.03 per 1,000). Plain messages for a wrong key, no credit, rate limits and no internet. Tested against a stand-in server and once against Deepgram itself with a fake key.
   - Spending guards (1.0.1): one video can never send Deepgram more than 3,000 characters (about 9 cents; a 60-second video needs about 1,100), and a monthly limit ($5 by default, changeable in Settings, 0 turns Deepgram off) is checked before every request, so a video that would go over stops before anything is charged. Settings shows this month's spending. Requests Deepgram refuses, or that never reach it, are not counted. A voice sample still being made is never requested a second time by pressing Play again.
   - Still waiting on your go-ahead: Chatterbox (a download of about 3 GB with PyTorch; it would arrive through the plug-in slot). Word timings straight from the voice need a Kokoro model exported with durations; until then captions use estimated timings.
   - Shoot-out by ear: the same blurb read by each candidate, played side by side in the app, and you pick the default. Candidates: Kokoro's male voices (am_michael, am_fenrir, am_puck, bm_george, bm_fable), Chatterbox (offline, bigger, more expressive), and Deepgram Aura-2 (online, paid per character). Others can join through the plug-in slot (Qwen3-TTS, future models).
   - The winner becomes the default; the others stay choosable. If the winner is online-only, Kokoro stays as the offline fallback while traveling.
10. **Posting to TikTok and YouTube** (built 2026-12-09; needs its first real post to confirm the filling-in on the live sites):
    - Built: a "Post it" panel under every finished video. "Post to TikTok" and "Post to YouTube" open TikTok Studio's and YouTube Studio's own upload pages in a window inside the app. You sign in there (it stays signed in; no password ever passes through Kitab Clipper). As soon as the upload page is ready, the app hands the video to the page's own file picker, then fills in the caption (TikTok) or title and description (YouTube), replacing the file name the site puts there and checking the words landed. You choose who sees it, schedule it on the site if you like, and press Post yourself.
    - The words come from the book's own details through a template in Settings ({title}, {author}, {hook} = the blurb's first real sentence, {link}, {tags}), shown in the panel to edit before posting. A line is left out when its details are missing. YouTube gets #Shorts and never a < or >; both sites' length limits are kept.
    - Copy buttons and Show in folder are always there, so a change to a site's page never blocks posting. Each step is reported in the panel, with a plain message if the video or words could not go in.
    - "Posted" ticks per site and length; the library shows "Posted to TikTok and YouTube" under a book.
    - Tested on stand-in upload pages (the video arrives byte for byte; file names replaced; line breaks kept). The live sites need your sign-in, so the first real post is the final check.
    - Changed from the first plan: scheduling uses each site's own scheduler in the posting window instead of a separate date picker in the app, so there is one place to set and change it.
    - "Post to TikTok" and "Post to YouTube" buttons on a finished video. Each opens the site's own upload page in a window inside the app (like the store window), where you sign in yourself. Kitab Clipper attaches the video and fills in the title, description and hashtags from the book (template editable in Settings). You check it and press Post yourself.
    - No passwords are stored by Kitab Clipper; the sign-in stays in that window's own browser storage.
    - Fallback if a site changes its upload page and the filling breaks: the video file is shown ready to drag in, and the title and description are copied for pasting. YouTube's official upload API (with scheduling) is a later option; TikTok's posting API needs an app review, so it is not planned.
11. **Native languages** (closed 2026-12-09: videos are English only, by decision. What was built stays in the app, unused):
    - Done: for a book not in English, "Language of the video" on the book screen: English (from the approved translation, labelled "Translated from ...") or the book's own language, made from its own text with no translation at all, so nothing is lost or changed in translating.
    - The intro is said the way that language says it ("دعوۃ الامیر، از ...", "432 صفحات۔"; Spanish "de ...", "páginas"), and the title card uses the same word. Urdu, Hindi and Arabic full stops end sentences.
    - Voices: Kokoro reads Spanish, French, Hindi and Portuguese offline (Alex, Dora, Siwis, Omega and others). Urdu, Arabic, Persian, Bengali and German have no Kokoro voice, so those videos are read with your own recording (teleprompter or a file) or a voice plug-in. The English clean-up (honorifics read out in English, accent marks dropped) is only applied to English.
    - Captions: Arabic-script captions use a font that has the letters (bundled Noto when present in `vendor\fonts`, else Segoe UI), stay upright, and lay out right to left, including the gold word being spoken (every caption style detects its own direction; with a fixed left-to-right setting the highlight split an Urdu line into backwards pieces). Hindi and Bengali use Nirmala UI. English captions are unchanged.
    - Each language keeps its own video (`30s-ur`), recording, voice choice, posting words and Posted ticks.
    - Not doing (English only): the Noto Urdu and Arabic fonts, and Opus-MT offline translation. No downloads made.
12. **Installer** (replaces portable packaging; built 2026-12-09, version 1.7.1):
    - One file, "Kitab Clipper Setup 1.7.1.exe" (448 MB), with everything inside: the app, the engine, its own Python 3.12 with only the packages it needs, FFmpeg, the CLIP and Kokoro models and the stock picture pack. Nothing is downloaded while installing, so it works offline.
    - Installs for the current Windows user in `%LOCALAPPDATA%\Programs\Kitab Clipper` (folder can be changed), with no administrator rights. Start menu shortcut, optional desktop shortcut, and an entry in Windows Settings, Installed apps, for removing it.
    - Updating: run a newer Setup over it. The program folders are replaced whole (no old files left behind); `data\` (books, videos, recordings, settings, keys) is never touched. Setup refuses, and changes nothing, while Kitab Clipper is open or anything is using its folders (it moves the old folders aside all at once before deleting, so it can never stop halfway).
    - Removing keeps `data\` unless "Also delete my books, videos and recordings" is ticked. Only the shortcuts Setup itself made are removed, never another shortcut with the same name.
    - The app's Python ignores any other Python on the PC (its settings and packages), so another install can't break it.
    - For several laptops: `"Kitab Clipper Setup 1.7.1.exe" --quiet [--dir <folder>] [--no-desktop] [--log <file>]`, and `"Uninstall Kitab Clipper.exe" --uninstall --quiet [--delete-data]`.
    - Built with `tools\build_installer.py` after the release build. Uploaded to the public GitHub repo's Releases.
    - Tested: install, render a video with the installed copy, update over it, refuse while open, remove keeping data, remove deleting data.
    - Not yet: an ARM64 version (needs ARM64 Python and FFmpeg builds), and code signing (Windows SmartScreen shows "unknown publisher" the first time).
    - Updater (1.0.2): the app looks for a newer release on GitHub when it opens (can be turned off in Settings) and shows a bar; Settings has "Check for updates". "Download and install" fetches the new Setup into `data\updates`, and keeps it only if it came from this repository's own release address, matches GitHub's SHA-256 checksum exactly, and is a Kitab Clipper Setup file; otherwise it is deleted and nothing runs. Then the app closes and Setup opens to finish, keeping `data\`. A copy run from the project folder only reports new versions. Needs the repository to be public (made public 2026-12-09).
    - Third-party notices (FFmpeg GPL source, Python, Kokoro, CLIP, CC0 pictures) ship as THIRD-PARTY-NOTICES.txt.
    - To publish an update: raise the version in src-tauri\Cargo.toml and tauri.conf.json, build, run tools\build_installer.py, and upload the Setup file to a new GitHub release (from the kitabclipper account).
13. **Bookcase opening** (built 2026-12-10, version 1.0.3; the client asked for it):
    - "Open with the book coming off a bookcase" in Make a video (on by default, remembered). For about 2.4 seconds while the title is read, a bookcase fills the screen with the book standing face-out on the middle shelf; it comes off the shelf, turns to face the camera and lands exactly where the cover sits in the first shot (worked out for every look and movement setting), then the bookcase fades into the video. The video's length does not change.
    - The cover is the real one, only moved, scaled and tilted as a whole picture; its page edges and shadow are separate layers. Checked byte for byte before and after.
    - The bookcase is drawn by the app (free, offline; plain spines, no writing, no people, no symbols), different for each book and the same every time for a book. Or, in Settings, "AI bookcase pictures": made with OpenAI's image model (gpt-image-2, one 1024x1536 picture at medium quality per request) only when "Make bookcase pictures" is pressed, then reused, so a video never costs anything. Each book always gets the same picture.
    - AI spending guards: fixed request (one picture, fixed size and quality, so a known price, counted at $0.06 against OpenAI's ~$0.041), at most 4 per press and 12 kept, a monthly limit ($1 to start, 0 turns it off) checked before every picture, a confirm box naming the most it can cost, no automatic retries, refused requests not counted, a lost answer counted. The AI never sees or draws the book.
    - Adds about 10 seconds to making a video.
14. **On a table** (built 2026-12-10, 3D camera 2026-12-10; the client asked for it, after a Google Flow (Veo) video of Barahin-e-Ahmadiyya: "just the background and the zoom effect", no hand opening the book):
    - A fourth look under Pictures. The book stands on a wooden table in front of library shelves out of focus (a real library photo from the picture pack, three hand-picked with no people, each placed at its true size from its shelf spacing and blurred by its distance as a lens would; or the AI bookcase pictures when chosen in Settings; the drawn bookcase if neither is there).
    - A real 3D camera: the book, table and shelves have places in space and every frame is drawn from where the camera is, so it moves round and in towards the book (Gentle: 22 to 14 degrees round, 10% closer; Strong: 28 to 12 degrees, 20% closer; Still: one held frame). The shelves, far behind, shift less than the book, and the page edges widen and narrow as the camera passes.
    - Options under On a table: Book thickness (Auto from the page count, else thicker for hardcovers; Thin, Medium, Thick), Low, close camera (nearly at table height, the book larger), and Light passing over the cover (off by default: a soft band of light every 9 seconds, the one option that changes how the cover looks while it passes).
    - The real cover, only scaled and tilted as a whole picture; page edges, board edges (in the cover's own edge colour, read, never changed), shadows painted onto the table and a faint reflection are drawn around it. A test checks every pixel inside the cover in a frame is the cover's own, and that the cover stays in TikTok's safe area and above the captions for the whole move, for every movement, both camera heights and several cover shapes. AI video tools redraw the cover and garble its lettering, so they are not used.
    - Made to look like a photo: lens blur with round highlights, wooden boards in perspective with grain, a warm pool of light, contact and cast shadows, film grain and a vignette (none on the cover).
    - The room is drawn at half size (it is out of focus) and the book at full size; frames are shared between up to 4 threads. A 30-second video takes about 75 seconds to make on this PC (Still: about 30).
    - Needs no stock pictures. Works with the bookcase opening, which lands on the cover on the table, and with the outro.
    - Made in `engine\kitab\tabletop.py`.

    - Ken Burns camera (2026-12-10, "add the ken burns effect"): the cover and the book's own pictures now also get a camera move over the whole shot, a slow zoom with a sideways drift that changes direction every shot, on top of the cover growing. Each shot is made with the cover box smaller by the zoom, so the move ends with the cover at its usual size. The zoom and drift are the strongest (up to 6% Gentle, 12% Strong) that keep the whole cover inside TikTok's safe area and above the captions for the whole shot; tall covers get a smaller move. Still turns it off. Checked in tests/test_ken_burns.py.

15. **Table and scenes** (built 2026-12-10; the client asked for something in between Full scenes and On a table):
    - A look between the two: the title is read with the book on the table (the 3D camera, its options and shelves), then full-screen pictures that fit the words with a small cover in the corner (the book's own pictures first), then the book on the table again when there is time before the outro (as in Full scenes).
    - The same plan as Full scenes, with table shots in place of the flat cover. Each table shot is its own short camera move. Needs stock pictures. About 40 seconds to make a 30-second video.

16. **Fast movement and the moving library** (built 2026-12-11; the client asked for a sped-up Ken Burns and a background like a second Flow video: a warm classical library the camera pans round, in a seamless loop):
    - Movement gets a fourth choice, Fast: the cover grows from 85% and the camera zooms up to 22% (Strong: 90% and 12%), with stock pictures moving as much. The fitting keeps the zoom and gives up drift first, so the whole cover stays inside the safe area. On a table gets a matching wider, closer camera move.
    - "Behind the cover": Blurred cover (default) or Moving library, for Cover only, Behind the cover and Full scenes (the table looks have their own room). The library is one picture filling the screen height, joined to its mirror image so it wraps without a seam, panning 2 pixels a frame (whole pixels, so perfectly smooth) for the whole video. Each shot cuts in at its own time, so the pan carries on from shot to shot. Softly out of focus, darker and warmer so the cover and captions stand out. It uses an AI bookcase picture when Settings chooses those, else the warm glass-fronted bookcase photo (the closest to a classical candle-lit library). The outro keeps its dark blurred cover.
    - Checked in tests/test_ken_burns.py (Fast is a bigger move on screen; the library pans by exactly its speed and fills the screen) and the On a table safe-area test, which now covers Fast.

17. **Moving library on the table** (built 2026-12-11; "he meant the table top background"): the client wanted the second Flow video's library behind the book on the table, not behind the flat cover.
    - The Background choice now also shows for On a table and Table and scenes, as Still shelves (default) or Moving library.
    - Moving library on the table: the warm library photo (or an AI bookcase picture when Settings chooses those) on the wall behind the table, as a long strip of the photo and its mirror image in turn, sliding steadily left (46 pixels a second at the wall) on top of the 3D camera move, so the room seems to turn round the book. Kept half as blurred as the still shelves, so the spines read, like the room in the client's clip. With Still movement the room still slides, so the shot is made as a clip, not a held frame.
    - Checked in tests/test_tabletop.py: the shelves move even with the camera still, and the cover's pixels do not change.

18. **Back cover, price and the spoken title** (built 2026-12-11; "make sure the app shows the back and front cover in each vid, in the outro it should mention the price of the book and it should ignore anything in parentheses when reading the title"):
    - Every video shows the back cover as well as the front. The back is the book's first own picture (the store lists the front, then the back). Full scenes, Table and scenes and Behind the cover give it a picture slot already; otherwise (Cover only, On a table, or too few slots) the longest shot of the book is split: the front, about 5 seconds of the back from a little before the middle, then the front again. On a table the book shows its back on the table, pages on the left: the scene is drawn mirror-image with the picture mirrored too and each frame flipped back, so the picture's pixels are exact and the cover stays in the safe area (tested). A book with no own pictures gets a note saying only the front was shown.
    - Price: books keep a price ("$7.00"). The store window reads it from the page (its og:price tag, else the product's offer) when a book is added; books already in the library, and books added by hand, get it typed in Edit details (Price, said in the outro). The store refuses automated requests for product data, so the app does not fetch prices on its own. The outro shows "GET IT FOR $7.00 AT" over the link and says "Available for 7 dollars at amibookstore dot u s." Without a price it is as before.
    - The voice reads the title without anything in parentheses ("Islam and Human Rights (Hardcover)" is read "Islam and Human Rights"). The stored title and the title card on screen are unchanged.
    - Checked in tests/test_back_price_title.py.

19. **Uninstall from the app** (built 2026-12-11; "add an uninstall button in the app also"): Settings ends with an Uninstall section. "Uninstall Kitab Clipper…" asks first ("Close and uninstall" or "Keep it"), then opens the uninstaller Setup left in the app folder and closes the app. The uninstaller's own window asks whether to keep the books and videos, and can still be cancelled. A copy not installed with Setup (the development copy) shows the button greyed out with a note. Checked in an installed test copy: the button closed the app and the uninstaller opened.

20. **Full blurb length and the GitHub page** (built 2026-12-16): "Full blurb" is a fourth length: the whole blurb with nothing left out, the video as long as the book needs, up to 3 minutes (the longest YouTube Short). Sent to the engine as 180; its folders and files are named "full" (book-full.mp4). Tested: a 72-second video reading all six sentences. The README was rewritten for the people using the app: install from the Setup file (no building), what each look and option does, with screenshots of the app and frames from real videos in docs/. Building from source is folded away at the end.

21. **Google Translate without a key** (built 2026-12-16): "Open in Google Translate" in the translation panel opens translate.google.com in a window inside the app (like the store window), with the title, a blank line and the blurb already in it. You check the English there and press "Use this translation in Kitab Clipper"; the app reads the English off the page and puts it in the side-by-side check, waiting for your approval as before. No key and no cost. The page gets no access to the app: the English comes back by the same one-time-code bridge as the store window. Glossary terms go in already in English (the website can't be told to leave words alone; it nearly always passes English through, though it may respell it: "Holy Qur'an" came back "Holy Quran"). Honorifics the website changes (ﷺ came back "(PBUH)") are put back exactly as written when the counts match; if not, a warning asks you to check them. Blurbs over 5,000 characters (the website's limit) are refused with a message to use the key. "Translate with the Google Cloud key" stays for exact glossary terms. Depends on Google's page: if it changes, reading may stop, and copying the English by hand still works.

22. **Sales, authors, Reels and book lists** (done, 2026-12-16)
   - Sale prices: a book can have a price before the sale; the outro shows it crossed out beside the price now and says "On sale for 7 dollars, down from 10 dollars". Check prices (and the app opening, every 12 hours at most) reads the store's whole product list in a hidden store window and updates only prices, with history.
   - Author found for you: the store's author field, its Author detail, a "By ..." or "Author: ..." line in the description, a "Books by ..." shelf tag, then the front and back covers read with Windows' built-in text reading (matched to known authors). When nothing is found the author is left blank and the video reads the title alone.
   - The book's pictures: "Front and back only" leaves the store's other pictures out of the picture looks.
   - Full blurb is the default length.
   - Post to Instagram Reels, beside TikTok and YouTube: the app presses Create, Post and Next, puts the video and caption in, and never presses Share.
   - Book lists tab: 2 to 5 books in one video (title card, a short clip per book, closing card with every cover and price), with its own posting.

## 23. Deepgram Flux voices, Urdu narration and Urdu words (2026-12-16)

- Deepgram's newer Flux voices (`/v2/speak`, about 4.5 US cents per 1,000 characters): 34 men's English voices, Karim (Arabic accent) first and recommended. Women's Flux voices left out at the client's request.
- Usman (`flux-usman-ur`) reads Urdu books in their own language. Flux does not yet read Urdu digits as years, so years are written out in Urdu words first (1896ء: "اٹھارہ سو چھیانوے عیسوی"). Urdu videos name the Promised Messiah (as) by his Urdu title.
- "Read Urdu words in an Urdu voice": in an English video, runs of Urdu script go to Usman (or, with no Deepgram key, the built-in Hindi voice reading Urdu sounds, offline). Urdu in English letters stays with the chosen voice.
- "Say it like this" in Settings: word = how to say it, for every voice; captions keep the real spelling.
- Spending: each voice is charged at its own price; the monthly count is kept in dollars. One video may send up to 6,000 characters (full-length videos need about 2,700).
- Checked with Deepgram's own speech-to-text: Usman's Urdu matched the text almost word for word; Karim alone garbles Urdu script, which the Urdu-words switch fixes. Tried IPA pronunciation hints for Islamic terms: mostly worse than the voices' own reading, so none are built in.
- No Arabic voice exists at Deepgram (Karim speaks English).
- With a Deepgram voice, English videos of the Promised Messiah's (as) books name him in full, "Hazrat Mirza Ghulam Ahmad (as)" (client's choice, 2026-12-17); built-in voices keep "The Promised Messiah (as)". The stored book is unchanged.
- A blurb's opening heading that only repeats the title (ISLAM & HUMAN RIGHTS) is skipped, so the title is not read twice.
- Pace (Settings): Deepgram's English voices are played 10% faster by default (Natural, 10% or 20%), pitch kept, with Deepgram's trailing silence trimmed. Karim slows right down around names and commas (about 107 words a minute on a name-heavy sentence); Deepgram's own speed setting barely changed Flux voices when tried. The recording is cached, so changing the pace is free.

## 24. Poem, library videos, WhatsApp, estimates and the Claude skill (2026-12-21, version 1.4.0)

- Poem behind the voice (client's request): the person chooses a recording once; each video starts at a different line, picked at random, and it plays 26, 20 or 15 dB under the voice. The recording stays in data/, never in git or the installer.
- Library videos: a moving library behind the cover, or as the scenes. Interiors of libraries only. Made from the stock photos until real clips are added; the person can add clips under Pictures.
- Post to WhatsApp: opens WhatsApp Web, puts the video and message into the chat the person opens, never presses Send. Videos over about 15.5 MB go as a smaller copy.
- Time estimates: before making (learned from this computer's own videos) and a countdown while making, for books and lists.
- Small laptops (under 9 GB of memory): fewer things at once and models let go before rendering. With 4 threads imitated, peak was about 1.3 GB. Not tried on the client's laptop itself.
- Camera moves no longer repeat about 5 frames a second (stills were timed at 25 frames a second in a 30 frame video).
- "Say it like this" is checked against made videos: the app offers to make again those that say a changed word.
- "Fix the text" under What will be read. Settings keeps Cancel and Save at the top.
- Claude skill (skill/kitab-clipper), added from Settings; the guide is docs/claude-skill.md.
- Costs per video are in the README.

## 25. New bookcase opening, and made for Karim (2026-12-21)

- The drawn bookcase (shelves.py) is now shaded leather and cloth books on lit wood, worked out with numpy: no download, no key, no writing on the spines. The book slides out from between its neighbours with its pages and shadow showing, turns, and comes forward while the camera glides in. As quick to make as the old one.
- The app is made to be used with Deepgram's Karim voice (client's choice): first in the voice list, chosen from the start once a key is saved, and said so under the voice list, in Settings, in the README and in the Claude skill. Built-in voices are the free backup.
- Names Karim slipped on (Barahin-e-Ahmadiyya, Ghulam, Qadian, Tauhid, amibookstore) are respelled for him, each checked by listening back with speech-to-text. "Say it like this" comes first.
- For every voice: "Parts I and II" is read "Parts one and two", and a missing space after a full stop is put back. Captions keep the text as written.

## 26. Brian, an ElevenLabs voice (2026-12-22, version 1.5.0)

- The client's reviewer picked Brian from thirteen voices reading the same script (ElevenLabs v4, stability 50, similarity 75). He is first in the voice list and the starting voice once an ElevenLabs key is saved. A voice already chosen stays chosen. Karim is still recommended, and George and Daniel are there too.
- `engine/kitab/elevenlabs_voice.py` works like the Deepgram one: each sentence is kept once read, a monthly limit in dollars ($5 to start) and 6,000 characters a video are checked before sending, and the key goes only in a header. Each sentence is linked to the ones just before it, so the reading flows.
- 8 US cents per 1,000 characters. Characters a plan includes count towards the limit too.
- ElevenLabs' free plan has no commercial licence, and its pages do not say that pay as you go credit adds one, so Settings and the README say to use a paid plan.

- Keys survive updates and new installs: the API keys and their monthly limits are also kept in Windows Credential Manager (`kept_keys.py`, entry "KitabClipper"), and come back when the app's own settings have never had them. A key removed in Settings is removed from both. The uninstaller's "Also delete my books, videos, recordings and saved keys" deletes them too.
- Settings are written to a new file and swapped in, so a save cut short cannot damage them. A damaged file is set aside as `settings.damaged.json`. A saved key's box in Settings now says "Saved, ending ...".

## 27. Photos of a book are trimmed to the book (2026-12-23, version 1.5.1)

- Some store pictures are photos of the book on a windowsill or against white, not flat scans, and the 3D book was drawn with the windowsill on it. `cover_photo.py` finds the book's four edges in such a photo and straightens the cover. Used for the front, the back and the book's other pictures in a video; the saved pictures are never changed.
- When in doubt the picture is used whole, so a printed border is never cut off. Checked by eye on the store's 2,113 front and second pictures: 468 trimmed, all to the book. Some room photos are still used whole.

## 28. Fixes from a full check, and a Stop button (2027-01-01, version 1.6.0)

- Saving: every record (books, settings, posts, pictures, spending counts) is written to a new file and swapped in (`safe_file.py`), so a save cut short never damages it.
- Videos are made in `data\renders\.working-*` (`working.py`), removed when done. Only the finished video leaves it, so a failed or stopped one never harms the one before.
- Stop, for book and list videos, ends the engine and the FFmpeg it started. Closing the app does the same. One video at a time: the other Make button and the updater wait.
- A refused edit changes nothing, Undo works for long titles, and a deleted book takes its Posted ticks with it. A video that says an old store price says so. Posting to a second site no longer stops the first.

## 29. Post to Google Drive (2027-01-01, version 1.7.0)

- Opens drive.google.com in an app window; the person signs in to Google there and the app never sees the password. The same Google sign-in serves the YouTube window.
- The video is given to the file picker Drive opens from New, File upload. The app presses those itself (English Drive); otherwise it asks the person to, and the video still goes in. It then waits for "upload complete".
- A posting window closed partway now says so, on every site.
- Tested in the built app on a stand-in Drive page (the video arrives byte for byte). Needs its first real upload to confirm it on the live site.

## 30. Three voices on show (2027-01-02, version 1.7.0)

- Brian, Karim and Michael each have a row with Play, for one book and for lists. Without its key, a voice says so and offers Add key. Every other voice, the search and Hear all the voices are under Advanced voice options. My own recording has its own button.
- A voice chosen from the full list joins the rows. A book's own language shows that language's voices instead.
- Choosing a voice in Hear all the voices for an Urdu video no longer replaces the English choice. Removing the Deepgram key updates Book lists too.

## 31. Advanced settings switch (2027-01-02, version 1.7.0)

- One switch in Settings, off by default. Behind it: 30, 45 and 60 seconds, the looks Behind the cover and Table and scenes, book thickness, and Urdu words in an Urdu voice. To put something else behind it, mark it `data-adv` in index.html, and give it its usual value in `applyAdvanced`.
- While it is off those choices use the usual values (full blurb, Cover only, Auto, off). What was chosen before is kept and comes back with the switch.
- A shorter length still shows for a book that already has that video, so the video can be opened and posted.

## 32. Questions that wait, and dark only (2027-01-02, version 1.7.0)

- "Are you sure?" never stopped anything: Tauri's dialog plugin replaces `confirm()` with one that answers later, so the code carried on. Every question now uses `await ask(...)` from `ui/ask.js`, in the app and in Setup's remove window. Cancel has the focus. A test fails if `confirm(` comes back.
- The app and Setup are always dark; the theme button is gone.

## 33. Closing, Check prices and a second scrollbar (2027-01-02, version 1.7.1)

- Closing the main window closes the whole app. While a posting window is open it asks first, because the app can't see whether the site is still uploading.
- Each price check has its own hidden window, so a new check never trips over one still closing. A check's two-minute limit only ends that check, never a newer one.
- Two quick presses open one store, Translate or posting window, not two.
- The update and Undo bars no longer give the window a second scrollbar.

## 16. Open items
- Store: page counts are not on the store; Open Library (no key) could fill them from the ISBN where one exists
- Real app logo: done in 1.0.4 (crimson cover with gold-foil "KC", drawn by tools\make_logo.py)
- ARM64 FFmpeg and Python builds to source for an ARM64 installer
