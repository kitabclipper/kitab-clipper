---
name: kitab-clipper
description: Make and manage short vertical book videos with the Kitab Clipper app installed on this Windows computer, without opening the app. Use when the person asks for a video, reel, TikTok or Short about a book, a list video of several books, a caption or WhatsApp message for one, or wants to add, fix or look up a book in their Kitab Clipper library, change its voice, poem, pronunciation or settings, or ask how long or how much a video will take.
---

# Kitab Clipper

Kitab Clipper turns a book's cover and blurb into a narrated vertical video. Its engine runs on this computer, and you drive it with `kc.ps1`, beside this file. The person sees the same books and videos in the app.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "<this folder>\kc.ps1" list
```

- Output is JSON lines: `{"progress": ...}` while working, then one `{"ok": true, "data": ...}` or `{"ok": false, "error": "..."}`. Errors are written for the person: pass them on.
- Commands marked **JSON** read one JSON object. Write it to a UTF-8 file and add `-InputFile <path>`.
- A video can take minutes. Get an estimate first, tell the person, and run `render` in the background. Make one video at a time.

## Rules

1. Never change a book's title, author, blurb, price or pictures unless the person asks for that change. Never invent any of them. Show a correction before saving it.
2. Never crop, recolour, redraw or replace a cover.
3. A book in another language needs its English translation read and approved by the person before an English video. Do not approve it for them.
4. Voices whose id starts with `elevenlabs:` or `deepgram:` cost money (`elevenlabs:` about 5 to 22 US cents a video, `deepgram:` about 2 to 12). Say so and get a yes the first time. Never raise a spending limit unless asked.
5. Never ask for, read out or type an API key. Keys go in the app's Settings, entered by the person.
6. You cannot post. Give the person the video's path and the words, or have them press Post in the app.
7. Ask before `delete-book`. `restore-book` brings it back.

## Make a video of one book

1. `list` gives every book with its `book_id`, `warnings` and finished `renders`.
2. `preview <book_id> <length>` shows which sentences fit. Lengths: `30`, `45`, `60`, or `180` for the full blurb.
3. `estimate` **JSON** `{"book_id": "...", "length": 60, "layout": "cover", "voice": "am_michael", "background": "blur"}` gives about how many `seconds` it takes here.
4. `render <book_id> <length> <voice> <layout> <motion> <outro> <language> <opening> <options-json>`

```powershell
kc.ps1 render signs-of-the-living-god 60 deepgram:flux:karim scenes gentle on en on -OptionsFile options.json
```

| Setting | Values |
| --- | --- |
| layout | `cover`, `behind` (pictures behind the cover), `scenes` (full-screen pictures), `tablescenes`, `table` |
| motion | `off`, `gentle`, `strong`, `fast` |
| outro | `on`, `off` (price and store link at the end) |
| language | `en`, or `native` for the book's own language |
| opening | `on`, `off` (the book comes off a bookcase) |

The options file (all optional):

```json
{"background": "library", "stock": "library", "book_pictures": "all", "poem": true, "poem_level": "low",
 "urdu_words": false, "thickness": "auto", "low": false, "light": false}
```

- `background`: `blur`, or `library` for moving shots inside a library.
- `stock`: `pictures` that fit the words, or `library` videos.
- `book_pictures`: `all`, or `covers` for front and back only.
- `poem`: the saved recitation behind the voice; `poem_level` is `quiet`, `low` or `medium`.

Kitab Clipper is made to be used with an online voice. Unless told otherwise, use `180 elevenlabs:brian cover gentle on en on` when `voices` lists him, else the same with `deepgram:flux:karim` (rule 4 applies the first time). If neither is listed, say that the app is made for Brian or Karim and that an ElevenLabs or Deepgram key goes in its Settings, then offer `am_michael` as the free backup. The answer's `video` is the finished file. Tell the person its `warnings`.

`voices` lists every voice.

## Several books in one video

`render-list` **JSON** `{"books": ["id1", "id2"], "title": "2 books on prayer", "voice": "deepgram:flux:karim", "per_book": 30, "layout": "cover", "motion": "gentle", "table": {}}`. Two to five books, 20, 30 or 45 seconds each, 3 minutes at most. `table` takes the options above.

## Add or fix a book

- From the store (amibookstore.us): the store refuses scripts, so read the product page with a browser tool, or ask the person to press **Get from the store** in the app. With the page's details, `store-prepare` **JSON** `{"url", "title", "author", "description", "images": [...], "language", "price", "was_price", "tags": [...]}` checks them and fetches the pictures. Show the person the draft and its `notes`, then `add` **JSON** `{"title", "author", "pages", "blurb", "language", "price", "was_price", "cover", "pictures", "store": {"url", "title", "author", "pages", "blurb", "isbn"}}`, using the draft's values. `pictures` leaves out the first one, which is the cover.
- By hand: `add` **JSON** with `title`, `author`, `blurb`, `cover` (a picture's path), and optionally `price` and `language` (`en`, `ur`, `ar`, ...).
- Fix the text: `update <book_id>` **JSON** with only the fields to change. Every change is kept in the book's history. Earlier videos do not change: offer to make them again.

## Words, sounds and the poem

- `post-texts` **JSON** `{"book_id": "..."}` gives the TikTok, Instagram, WhatsApp and YouTube words.
- `whatsapp-copy` **JSON** `{"video": "<path>"}` gives a copy small enough for WhatsApp.
- A word said wrong: `settings` shows `say_as`, one `word = how to say it` a line. `save-settings` **JSON** `{"say_as": "<the whole list, old lines included>"}`. It works for every voice, and captions keep the real spelling. Then look for `resay` in `list`: those videos say a changed word. Offer to make them again with `render-again` **JSON** `{"book_id", "length", "language"}`.
- `poem` **JSON** `{"path": "<audio or video>"}` saves the recitation, `{}` shows it, `{"remove": true}` removes it.
- `library-videos` **JSON** `{"files": ["..."]}` adds clips of the inside of a library, `{}` lists them.
