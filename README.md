<p align="center">
  <img src="assets/logo.png" alt="Kitab Clipper logo: a crimson book with KC in gold" width="120">
</p>

<h1 align="center">Kitab Clipper</h1>

<p align="center">
  Short vertical videos of books from <a href="https://amibookstore.us">amibookstore.us</a>, ready for TikTok, Instagram Reels, YouTube Shorts and WhatsApp.<br>
  The cover, the blurb read aloud with word-by-word captions, the back cover, and an outro with the price and store link.
</p>

<p align="center">
  <b>Made to be used with an online voice: Brian from <a href="https://elevenlabs.io">ElevenLabs</a>, or Karim from <a href="https://deepgram.com">Deepgram</a>.</b>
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

4. **Add a voice key**, so Brian or Karim can read your videos. It takes a couple of minutes: see [Set up a voice](#set-up-a-voice).

The picture pack, the video tools and a set of backup voices are all inside, so it also works with no key and no internet, but the videos sound best with Brian or Karim.

**Needs:** Windows 10 or 11 on a 64-bit Intel or AMD processor. Any recent laptop is enough: everything runs on the processor, no graphics card needed. There is no version for ARM laptops (Snapdragon) yet.

**Updating:** download the newest Setup from [Releases](https://github.com/kitabclipper/kitab-clipper/releases) and run it over the old one. Your books, videos, recordings and settings are kept. Close Kitab Clipper first.

**Uninstalling:** in the app, Settings, then **Uninstall Kitab Clipper**. Or Windows Settings, Apps, Installed apps. You choose whether to keep your books and videos.

## Making a video

![The book screen: the library on the left, and the video panel with a picture of each look, the background and the voice](docs/app-book.jpg)

1. **Add a book.** Press **Get from the store**, open the book's page in the store window and press **Use this book in Kitab Clipper**. The title, blurb, price, front cover and back cover come straight from the page. You can also **Add by hand** with a photo of the cover.
2. **Length:** **Full blurb** reads the whole blurb and is as long as the book needs (up to 3 minutes). For 30, 45 or 60 seconds, turn on **Advanced settings** in Settings. Shorter videos leave out whole sentences from the end of the blurb, never parts of one.
3. **Pick a look** (below), the movement and the background.
4. **Keep the voice on Brian or Karim** (or pick another) and press **Make video** (it names the length, such as Make full-length video). The app says about how long it will take on your computer, and counts down while it works.
5. **Post it.** **Post to TikTok**, **Instagram Reels** and **YouTube** open the site's own upload page in a window inside the app and put the video and words in for you. **Post to WhatsApp** opens WhatsApp Web: open a chat, and the video and message go into it. **Post to Google Drive** uploads the video to My Drive, where only you can see it until you share it. You sign in once, check it, and press Post or Send yourself. If a site changes its page, the video file and the words are ready to drag in and paste.

**Fix the text:** the store's blurb sometimes has mistakes. Press **Fix the text** under What will be read, correct it and save. Every change is kept in the book's history.

Books in Urdu, Arabic and other languages are read in English from a translation you check and approve first.

Every video shows the front and the back cover, and ends with an outro: "Get it for $7.00 at amibookstore.us" with the book's own link. Titles are read without the part in brackets, so "Islam and Human Rights (Hardcover)" is read "Islam and Human Rights".

## Looks

Cover only, Full scenes and On a table are always on show. Behind the cover and Table and scenes appear when **Advanced settings** is on in Settings, along with book thickness and reading Urdu words in an Urdu voice.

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

![More look options with Advanced settings on: movement, book thickness, low camera, light over the cover and the bookcase opening](docs/app-options.jpg)

- **Movement:** Still, Gentle, Strong or Fast. Pictures zoom and drift (Ken Burns). The cover is always shown whole.
- **Background:** the blurred cover or still shelves, or a **Moving library**: slow shots inside a library that change every few seconds.
- **Scenes show:** pictures that fit the words, or **library videos** only. You can add your own library clips under Pictures.
- **On a table:** book thickness (from the page count, or Thin, Medium, Thick), a low close camera, and a soft light passing over the cover.
- **Open with the book coming off a bookcase:** about 2 seconds while the title is read.
- **End with an outro:** on by default. Settings can add a line of your own to every outro.

## Pictures

![The Pictures screen: your own pictures and the 246 built-in pictures](docs/app-pictures.jpg)

The app comes with 246 free pictures (public domain or CC0), each checked by hand: no people, no faces and no writing in them. They are matched to what each sentence talks about, offline. You can add your own photos and library videos too.

## Set up a voice

Two online voices are recommended. Add either key, or both.

### Brian (ElevenLabs)

A deep American narrator, chosen from samples of thirteen voices reading the same script. About 9 US cents for a 60-second video.

1. Sign in at [elevenlabs.io](https://elevenlabs.io). ElevenLabs' free plan is for non-commercial use, and adding pay as you go credit does not appear to change that. For videos that promote books, use a paid plan (Starter or higher, see [ElevenLabs' prices](https://elevenlabs.io/pricing)).
2. Open the **API Keys** page and create a key with **Text to Speech** access. Copy it.
3. In Kitab Clipper, open **Settings**, paste it under **ElevenLabs API key** and press **Save and close**.

### Karim (Deepgram)

**Karim** reads English with an Arabic accent and costs less. He says Islamic names well, and the app corrects the names he is known to slip on, such as Ghulam and Qadian.

1. Sign up at [console.deepgram.com](https://console.deepgram.com). New accounts get $200 of free credit with no card needed (December 2026, see [Deepgram's prices](https://deepgram.com/pricing)). At about 2 to 9 US cents a video, that is a lot of videos.
2. There, open **Settings**, then **API Keys**, and press **Create a New API Key**. Copy it: it is shown only once.
3. In Kitab Clipper, open **Settings**, paste it under **Deepgram API key** and press **Save and close**.

The new voice is chosen for you, Brian first if you add both, unless you had already picked another one. Brian, Karim and Michael, a free voice on your computer, are always on show; every other voice is under **Advanced voice options**.

## Other voices

- **Built-in voices**, the backup: free and offline, but less natural, and they may say names wrong.
- **Other ElevenLabs voices:** George and Daniel, both British.
- **Other Deepgram voices:** more accents, and Usman, who reads Urdu.
- **Your own voice:** read from a teleprompter in the app, or use an audio file.
- **Say it like this:** in Settings, write how a name should sound. It works for every voice, and the app offers to remake videos that say a word you changed.
- **A poem behind the voice** (optional): choose a recording, and it plays quietly under the voice. Each video starts at a different line.

![The Sound options with Advanced settings on: Brian, Karim and Michael with Play, the other voices under Advanced voice options, Urdu words in an Urdu voice, and the poem with its volume](docs/app-sound.jpg)


## What a video costs

With Brian or Karim, a few cents. With the built-in voices, nothing. These are the costs per video, measured on real blurbs at December 2026 prices:

| | 30 seconds | 60 seconds | Full blurb |
| --- | --- | --- | --- |
| **Brian** (recommended) and the other ElevenLabs voices | about 5¢ | about 9¢ | about 22¢ |
| **Karim** (recommended) and the other Deepgram Flux voices | about 2¢ | 4¢ to 5¢ | 5¢ to 9¢ |
| Built-in voice, or your own | Free | Free | Free |
| Deepgram's older Aura voices | about 1¢ | about 3¢ | 3¢ to 6¢ |
| OpenAI bookcase pictures | Free after they're made | Free after they're made | Free after they're made |

- **OpenAI is not charged per video.** It is only used when you press **Make bookcase pictures**: about 4¢ to 6¢ a picture, up to 12 pictures, then reused in every video.
- **Making a video again** with ElevenLabs or Deepgram is free when the words haven't changed. Only changed sentences are paid for.
- All three have a monthly limit in Settings, and the app stops before going over it. Prices are US cents and can change: check [ElevenLabs](https://elevenlabs.io/pricing/api), [Deepgram](https://deepgram.com/pricing) and [OpenAI](https://openai.com/api/pricing/).

## Use it from Claude

Kitab Clipper comes with a skill, so you can ask Claude for a video without opening the app: "Make a 60 second video of Signs of the Living God."

1. In Kitab Clipper, open **Settings** and press **Add to Claude**.
2. Start a new session in the Claude desktop app's **Code** tab, or in Claude Code, on the same computer.
3. Ask for what you want.

**[How the skill works, what to say, and what it won't do](docs/claude-skill.md)**

## Keys

**Add ElevenLabs or Deepgram.** The app opens and makes videos without any keys, but it is made to be used with Brian or Karim. Keys are stored only on your computer, in the app's `data` folder and in Windows Credential Manager, so they are still there after an update or a new install:

| Key | What it adds |
| --- | --- |
| **ElevenLabs** (recommended) | Brian, George and Daniel. |
| **Deepgram** | Karim, more accents, and Usman, who reads Urdu. |
| Google Cloud (optional) | Looking up page counts on Google Books, and translating with your glossary followed exactly. Without it, books that aren't in English can still be translated: **Open in Google Translate** opens Google's own translation page in a window, with the title and blurb already in it. |
| OpenAI (optional) | AI-made bookcase pictures for the opening and the table (about 4 to 6 US cents a picture, only when you ask). |

## What it never does

The cover, the back cover and the book's pictures are shown exactly as the store has them: never cropped, recoloured or redrawn. The one exception is a photo of the book, on a windowsill or against white for example: what is around the book is trimmed off and the book is straightened, so only its cover shows in the video. The saved picture stays as it was. The title, author and blurb are read word for word, and captions match what is said.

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
