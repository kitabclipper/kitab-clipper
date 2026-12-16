<p align="center">
  <img src="assets/logo.png" alt="Kitab Clipper logo: a crimson book with KC in gold" width="120">
</p>

<h1 align="center">Kitab Clipper</h1>

<p align="center">
  Short vertical videos of books from <a href="https://amibookstore.us">amibookstore.us</a>, ready for TikTok and YouTube Shorts.<br>
  The cover, the blurb read aloud with word-by-word captions, the back cover, and an outro with the price and store link.
</p>

<p align="center">
  <a href="https://github.com/kitabclipper/kitab-clipper/releases/latest"><b>Download the installer</b></a>
</p>

![Three videos made by Kitab Clipper: the book on a table, turning to show its back cover, then the outro with the price](docs/video-on-a-table.jpg)

## Install it (no building needed)

You don't need to build anything or install any tools. Everything comes in one Setup file.

1. Open the [latest release](https://github.com/kitabclipper/kitab-clipper/releases/latest) and download **Kitab Clipper Setup** (about 450 MB).
2. Run it. It installs for your Windows user only, with no administrator rights, and adds a Start menu shortcut.
3. Windows may say **"Windows protected your PC"** because the installer isn't signed yet. Click **More info**, then **Run anyway**.

It works offline once installed. The voices, the picture pack and the video tools are all inside.

**Needs:** Windows 10 or 11 on a 64-bit Intel or AMD processor. Any recent laptop is enough: everything runs on the processor, no graphics card needed. There is no version for ARM laptops (Snapdragon) yet.

**Updating:** download the newest Setup from [Releases](https://github.com/kitabclipper/kitab-clipper/releases) and run it over the old one. Your books, videos, recordings and settings are kept. Close Kitab Clipper first.

**Uninstalling:** in the app, Settings, then **Uninstall Kitab Clipper**. Or Windows Settings, Apps, Installed apps. You choose whether to keep your books and videos.

## Making a video

![The book screen: the cover on the left, the book's details, and the Make a video panel with length, look, movement and background](docs/app-book.jpg)

1. **Add a book.** Press **Get from the store**, open the book's page in the store window and press **Use this book in Kitab Clipper**. The title, blurb, price, front cover and back cover come straight from the page. You can also **Add by hand** with a photo of the cover.
2. **Pick a length**: 30, 45 or 60 seconds, or **Full blurb**, which reads the whole blurb and is as long as the book needs (up to 3 minutes). Shorter videos leave out whole sentences from the end of the blurb, never parts of one.
3. **Pick a look** (below), the movement and the background.
4. **Pick a voice** and press **Make video** (it names the length, such as Make 30-second video). A 30-second video takes about half a minute to a minute on a laptop.
5. **Post it.** **Post to TikTok** and **Post to YouTube** open the site's own upload page in a window inside the app and put the video, title, description and hashtags in for you. You sign in there once, check it, and press Post yourself. If a site changes its page, the video file and the words are ready to drag in and paste.

Books in Urdu, Arabic and other languages are read in English from a translation you check and approve first.

Every video shows the front and the back cover, and ends with an outro: "Get it for $7.00 at amibookstore.us" with the book's own link. Titles are read without the part in brackets, so "Islam and Human Rights (Hardcover)" is read "Islam and Human Rights".

## Looks

| Look | What it shows |
| --- | --- |
| **Cover only** | The cover over a blurred copy of itself, with the back cover partway through. |
| **Behind the cover** | Pictures that fit the words, softly behind the cover. |
| **Full scenes** | Full-screen pictures that fit the words, with a small cover in the corner. |
| **Table and scenes** | The book on a table while the title is read, then full-screen pictures, then the table again. |
| **On a table** | The book standing on a wooden table in a library, filmed by a camera that moves round and in. |

![Full scenes: the book coming off a bookcase, the cover over a moving library, the back cover, then a picture of old books with the captions](docs/video-full-scenes.jpg)

![Cover only: the cover, the back cover in the middle, the cover again, and the outro with the price](docs/video-cover-only.jpg)

### Options

![The options for On a table: book thickness, low camera, light over the cover, movement and background](docs/app-options.jpg)

- **Movement:** Still, Gentle, Strong or Fast. Pictures zoom and drift (Ken Burns). The cover is always shown whole.
- **Background:** the blurred cover or still shelves, or a **Moving library** that slowly pans behind the cover or the table.
- **On a table:** book thickness (from the page count, or Thin, Medium, Thick), a low close camera, and a soft light passing over the cover.
- **Open with the book coming off a bookcase:** about 2 seconds while the title is read.
- **End with an outro:** on by default. Settings can add a line of your own to every outro.

## Pictures

![The Pictures screen: your own pictures and the 246 built-in pictures](docs/app-pictures.jpg)

The app comes with 246 free pictures (public domain or CC0), each checked by hand: no people, no faces and no writing in them. They are matched to what each sentence talks about, offline. You can add your own photos too.

## Voices

- **Built-in voices** that work offline and cost nothing.
- **Your own voice:** read from a teleprompter in the app, or use an audio file.
- **Deepgram voices** (optional): more natural, need the internet and a Deepgram key, about 2 US cents for a 60-second video.

## Keys (all optional)

Kitab Clipper works without any keys. Each one adds something, and is stored only on your computer:

| Key | What it adds |
| --- | --- |
| Google Cloud | Looking up page counts on Google Books, and translating with your glossary followed exactly. Without it, books that aren't in English can still be translated: **Open in Google Translate** opens Google's own translation page in a window, with the title and blurb already in it. |
| Deepgram | The online voices. |
| OpenAI | AI-made bookcase pictures for the opening and the table (about 4 to 6 US cents a picture, only when you ask). |

## What it never does

The cover, the back cover and the book's pictures are shown exactly as the store has them: never cropped, recoloured or redrawn. The title, author and blurb are read word for word, and captions match what is said.

<details>
<summary><b>For developers: building from source</b></summary>

You only need this to change the app itself. To use it, take the installer above.

Built with Tauri 2 (Rust, `src-tauri/`), a plain HTML and JavaScript interface (`ui/`) and a Python engine (`engine/kitab/`). The plan and every milestone are in [PLAN.md](PLAN.md).

These are too large for GitHub or private to the person using the app. Put them in the project folder before running:

| Folder | What goes there |
| --- | --- |
| `vendor/ffmpeg/` | `ffmpeg.exe` and `ffprobe.exe` (gyan.dev essentials build) |
| `vendor/clip/` | `text_model_quantized.onnx`, `vision_model_quantized.onnx` and the tokenizer files |
| `models/kokoro/` | `kokoro-v1.0.int8.onnx` and `voices-v1.0.bin` |
| `stock/pack/` | The stock picture pack, built with `tools/build_stock_pack.py fetch` then `filter` |
| `.venv/` | Python 3.12 virtual environment for the engine |
| `data/` | Created by the app: the library, renders and settings |

Build the app, then the installer:

```
cd src-tauri
cargo build --release --target-dir target-next
cd ..
.venv\Scripts\python.exe -X utf8 tools\build_installer.py
```

Engine tests:

```
cd engine
..\.venv\Scripts\python.exe -X utf8 -m unittest discover -s tests
```

</details>
