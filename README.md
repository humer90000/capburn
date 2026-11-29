# capburn

### Captions on a video you already shot. The work stays on your computer.

Free to run. No account, no minute cap, and the video is not uploaded. English needs no language model. Connect Ollama, LM Studio, or a cloud model only when you want one.

![Before and after](docs/demo/before-after.gif)

The whole clip, about 10 seconds. Left is the shot. Right is the file capburn wrote. [Watch it full size](docs/demo/before-after.mp4), or the two files on their own: [before](docs/demo/before.mp4), [after](docs/demo/after.mp4).

On the right, four things are easy to see:

- the green line is the top line, and it only stays up for the seconds you set
- the other words sit in white
- the word being read turns yellow, then goes back to white
- a few words were given their own colour, so emergency, federal, and citizen stay red

![Before and after, one frame](docs/images/before-after.jpg)

![The shot before captions](docs/images/before.jpg)
![The same frame with the top line, a red word, and the word being read in yellow](docs/images/after.jpg)

A moment later the top line is gone. federal stays red, and the word being read is yellow.

![Words after the top line has left](docs/images/after-words.jpg)

## The window

Drop a video in, read the speech, fix a word if it is wrong, then burn. **Read speech** fills the page and does not touch the file. **Add captions** writes a new video next to the one you opened.

<img src="docs/images/window.png" width="460" alt="capburn with the words read and ready to edit">

The three swatches are the whole colour story. **Words** is the colour they sit in. **While read** is the colour of the word being spoken. **Top line** is only the line at the top. Click one word in the list if that word should keep a colour of its own. Double-click it to fix the spelling.

<img src="docs/images/window-start.png" width="460" alt="The colour row before a video is opened">

## What you can do

| | |
| --- | --- |
| Speech on this machine | Whisper runs locally. The first run of a size downloads that model once. After that, a file of any length is just your CPU and your disk. |
| English with no model | Leave the top-line model on **No model**. Words are still captioned. The top line is a sentence from the recording, and you can rewrite it. |
| Another language, if you want | Connect Ollama, LM Studio, or a cloud chat model. Speech is then read in whatever language was spoken. The model is only asked for the opening line. |
| See it before it is burned | Fix words, the top line, and how long that line stays. Nothing is written until you ask. |
| Styles that move | Bounce, Slam, Rise, Fade, Shake, Glow, Beat, Pop, Line, Karaoke, or one word at a time. |
| A frame, or the original | TikTok, Reels, and Shorts crop to a vertical frame. YouTube fits a wide frame. **Original frame** leaves the picture alone. |
| Cuts you approve | um and uh can be ticked. like and you know are listed and stay until you tick them. Long pauses have a slider. A line you said twice is marked, and it is not deleted unless that box stays ticked. |
| Names and files | A dictionary rewrites what was heard (`NBC=N.B.C.`). You can also write `.srt`, `.vtt`, and `.ass` next to the video, even out the loudness, and run a folder as a queue. |
| A progress bar | Every file shows where it is. The first time a speech size is missing, the bar stays up and asks you to wait until that download finishes. |

## What it will not do

This is a caption pass, not a clipping studio.

- It does not download a link, find highlights, or cut one long video into a batch of posts.
- It does not track a face, add b-roll, lay a music bed, or fix eye contact.
- The window is English. The recording does not have to be.
- Without a model, speech is read as English. Russian and other languages need Ollama, LM Studio, or a cloud model connected. Otherwise the words come out wrong.
- A platform preset changes the frame. Original does not.
- A repeated take is never thrown away on its own.

## Where the bytes go

With **No model**, the video, the audio, and the words stay on this computer. Nothing is sent out to do the captions.

Ollama and LM Studio are the same idea: the model is one you already run locally. capburn sends it the transcript text and asks for a short opening line. If that line was not actually spoken, it is dropped.

A cloud model is optional, and it is the one case that leaves the machine. You paste the address and the key. capburn sends the transcript text, not the video, and only so that service can pick the opening line. Don't connect one if that text should not leave.

There is no account and no pool of minutes. A long file takes longer because your machine is doing the work.

## Two ways to use it

Open the window and burn a video. That is the whole product.

The source is in this repository if you want the same pass inside your own project. It is released under the [MIT license](LICENSE). You can use the program, and you can take the code into your own projects. The speech reader, the caption writer, and the ffmpeg step are plain Python under `backend/`. The page is `frontend/`. The Windows shell is `src-tauri/`. `python -m backend.cli` does one file with no window.

## Run

You need ffmpeg on PATH for the source checkout. The Windows installer built by `scripts/pack_windows.ps1` carries Python and ffmpeg with it.

The window stores its settings in `%APPDATA%\capburn`. A source checkout uses `data/settings.json`, which is not committed. A cloud key stays in that file.

From a checkout, API and page:

```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m backend.main
```

```
cd frontend
npm install
npm run dev
```

The page is at `http://127.0.0.1:5173`.

One file, no page:

```
python -m backend.cli C:\video\talk.mp4
```

That writes `talk-caps.mp4` next to the video you named.

```
python -m pytest
```

Those tests do not call the network, ffmpeg, or Whisper.

## Build the Windows program yourself

Change the page or the Python, then rebuild the installer on Windows. You need Node, Rust (`cargo` on PATH), and a network the first time. The script fetches a portable Python and ffmpeg if they are not already next to the project.

```
powershell -ExecutionPolicy Bypass -File scripts\pack_windows.ps1
```

The installer is written here:

```
src-tauri\target\release\bundle\nsis\capburn_0.1.0_x64-setup.exe
```

That `target` folder is build output. Upload the exe as a release file. The source you publish is the rest of the repository, without `src-tauri/target`, `src-tauri/resources`, `node_modules`, `frontend/dist`, `data`, `build`, or `manual-check`.
