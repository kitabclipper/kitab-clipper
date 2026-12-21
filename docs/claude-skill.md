# Using Kitab Clipper from Claude

You can ask Claude for a video instead of opening the app: "Make a 60 second video of Barahin-e-Ahmadiyya with the moving library." Claude works Kitab Clipper for you and tells you where the video is.

## What a skill is

A skill is a small folder of instructions that Claude reads when your request fits. This one teaches Claude what Kitab Clipper can do, which commands to use, and what it must never do. It has two files:

| File | What it does |
| --- | --- |
| `SKILL.md` | The instructions Claude reads. |
| `kc.ps1` | A short script that finds Kitab Clipper on your computer and passes Claude's request to it. |

## What you need

- Kitab Clipper installed on this computer, version 1.4.0 or newer.
- A Deepgram key saved in Kitab Clipper's Settings, so Karim can read. The app is made for his voice; without a key, Claude offers a built-in one.
- Claude on the **same computer**: the Claude desktop app's **Code** tab, or Claude Code in a terminal. The Claude website and phone app can't reach programs on your computer, so the skill does not work there.

## Add it

1. Open Kitab Clipper, then **Settings**.
2. Under **Use it from Claude**, press **Add to Claude**.
3. Start a new session in Claude.

That copies the two files to `.claude\skills\kitab-clipper` in your user folder. **Remove**, in the same place, takes them out again. After updating Kitab Clipper, press **Update in Claude** if the button shows.

## Use it

Ask in your own words. You can also type `/kitab-clipper` first, to be sure Claude uses it.

| Say | What happens |
| --- | --- |
| "What books are in Kitab Clipper?" | Lists your library and the videos already made. |
| "Make a 60 second video of Signs of the Living God." | Tells you about how long it takes, makes it, and gives you the file. |
| "Make it again on a table, with Karim's voice and the poem." | Uses those choices. It asks first if a voice costs money. |
| "One video about these three books: ..." | Makes a book list video. |
| "The blurb says 'Founder(sa).Hadrat'. Put a space in." | Shows you the correction, then saves it. |
| "It says Khalifatul wrong. It should sound like Kha-lee-fa-tul." | Saves it for every voice, and offers to remake videos that say it. |
| "Write me the WhatsApp message for this one." | Gives you the words, ready to copy. |

## How it works

1. Claude sees your request is about a book video and reads `SKILL.md`.
2. It runs `kc.ps1` with a command, such as `list` or `render`. Claude may ask your permission the first time.
3. The script starts the same engine the app uses, so the result is the same, and the book and video show up in the app too.
4. The engine answers, and Claude tells you in plain words.

Videos are still made on your computer. Your books, videos and keys stay in Kitab Clipper's folder. What Claude reads to answer you, such as a book's title and blurb, goes to Claude like anything else in your conversation.

## What it won't do

- **Post for you.** Claude gives you the video and the words. Press Post in the app, or share the file yourself.
- **Change a book by itself.** It shows you a correction before saving it, and never alters a cover.
- **Approve a translation for you.**
- **Handle your keys.** Type those in the app's Settings.

## If something goes wrong

| What you see | What to do |
| --- | --- |
| Claude doesn't seem to know about Kitab Clipper | Start a new session, or type `/kitab-clipper`. |
| "Kitab Clipper is not installed on this computer" | Install it from the [latest release](https://github.com/kitabclipper/kitab-clipper/releases/latest). |
| It can't read a book page on the store | The store blocks automatic visits. Press **Get from the store** in the app, then carry on in Claude. |
