<img src="assets/lecturescribe.svg" width="56" alt="">

# LectureScribe

Record a lecture on Windows, follow the live transcript, and export a Word document with timestamped screenshots. Speech recognition runs locally with Whisper.

## Install on Windows

**You need** 64-bit Windows, [Python with pip](https://www.python.org/downloads/windows/), and several GB of free space. Make sure the `python` command works in a terminal.

1. [Download the ZIP](https://github.com/Stalkisiek/LectureScribe/archive/refs/heads/main.zip) and choose **Extract All**.
2. Open the extracted folder and double-click **`Install.cmd`**.
3. Wait for **LectureScribe is ready**. The first download is several GB.
4. Double-click **LectureScribe** on your desktop.

Keep the extracted folder. The shortcut runs the app from there. You can also start it by double-clicking **`LectureScribe.cmd`**.

<details>
<summary>PowerShell setup and upgrades</summary>

Open PowerShell in the extracted folder and run `.\Install.ps1`. The installer sets up Python 3.12, installs dependencies, downloads [Whisper large-v3-turbo](https://huggingface.co/dropbox-dash/faster-whisper-large-v3-turbo), and checks the model files against their SHA-256 hashes.

To update an existing installation, finish saving your recording, close the app, update the files in the same folder, and run `Install.cmd` again. The installer updates the desktop shortcut. The app picks up settings from the previous Studia installation on first launch.

</details>

## Record your first lecture

1. Enter a **Course** and a **Lecture subfolder**, such as `Physics` and `Lecture 04`.
2. Under **System audio**, select the speakers or headphones playing the lecture.
3. Set **Spoken language**. The defaults are English for the interface and Polish for speech. **PL** and **EN** switch the interface.
4. Choose an **App window** and check the preview, or select **Audio only**.
5. Click **Start recording**. Check the audio meter. Use **Bookmark** to mark a moment and add a short note.
6. Click **Stop recording**. Wait for **Lecture saved**, then open **Lecture folder** or **Open Word**.

> Get permission to record. LectureScribe captures all sound on the selected output, including notifications. The microphone stays off. A synced folder may upload your files to your cloud provider.

### Choose what to capture

| Mode | Best for | Saved alongside audio and text |
| --- | --- | --- |
| Audio only | Spoken lectures | No images |
| Slides and audio only | Presentations | Snapshots after a stable change |
| Video with audio and snapshots | Live coding, calculations, silent demos | MP4 video and selected snapshots |

Keep the selected window open and the computer unlocked. Other windows can cover it. Minimizing it can interrupt capture. If Teams opens shared content in a separate window, select that window before recording. For a browser lecture, use a dedicated window because switching tabs changes what gets recorded.

A closed window stops image capture. Audio and transcription continue. Video is recorded at up to 1920 × 1080 and about 8 frames per second.

### Follow the transcript

Text usually updates every 6–10 seconds plus processing time. The last sentence is a draft until the app detects a sentence boundary. Check names, numbers, and formulas before relying on them.

**Processed** shows how much recorded audio Whisper has handled, including silence. The percentage can fall as new audio arrives. **Lag** shows the time still waiting for transcription. Whisper uses a compatible GPU when available and can fall back to the CPU.

## Find your files

By default, lectures go under `Lectures/<course>/<lecture>`. To save elsewhere, use **Browse…** or paste a local path, then click **Save folder**. Each course remembers its own location. Local OneDrive and Google Drive folders work too. Clear the path and click **Save folder** to restore the default.

Leave the lecture name blank to use the date and time. A new recording with an existing name gets a suffix such as `(1)`.

```text
Lecture 04/
├── Transcript.txt         Timestamped sentences
├── Slides/                Screenshots, when captured
├── Video/
│   └── Lecture.mp4        Window recording with audio, when enabled
└── Working/
    ├── Recording.wav      Original audio
    ├── Lecture.docx       Transcript with screenshots
    ├── Lecture.json       Lecture details and resume times
    ├── Markers.txt        Bookmarks and snapshot times, when present
    └── Notes.md           Prompt for generating study notes
```

Keep **Working** to resume a lecture. **Copy notes prompt** copies instructions and the local folder path for T3 Code. Review the prompt before sharing it. **Import recording** transcribes an existing file into a new folder and uses only the audio track of a video.

## Resume a lecture

- **Just stopped?** Click **Resume lecture** next to **New recording**. If saving is still in progress, recording resumes once saving finishes. Click **Cancel resume** to cancel the request.
- **Returning later?** Click **Continue lecture**, choose the folder containing `Transcript.txt`, check the audio and preview, and click **Resume recording**. Older folders containing `Transkrypcja.txt` also work.
- **Starting a different lecture?** Click **New recording**. The **Resume** button next to the preview restarts only the preview.

LectureScribe skips the break and marks each restart with `-after reset #1-`, `-after reset #2-`, and so on. It combines audio and video, updates the transcript and Word document, and continues numbering screenshots. Audio-only intervals appear black in the combined video.

Close the previous Word document and video player before saving. Leave space for temporary files. If a file cannot be merged, look for a numbered copy such as `Video/Lecture #2.mp4`. When upgrading an older lecture, earlier documents and snapshots of previous saves are archived in `Working`.

## Teams auto-leave

1. Select the meeting window in the Teams desktop app for Windows.
2. Enable **Teams • Auto-leave** for this recording.
3. Choose **20 seconds** or **1, 2, 3, 5, or 10 minutes** of silence. The default is two minutes.

The countdown requires a clear sign-off followed by silence. New speech can cancel it. Other sounds can delay it. The app cannot identify the speaker, so a participant’s farewell may trigger the countdown. Uncheck the option to cancel.

LectureScribe tries to leave only the selected meeting. If it cannot confirm the exit, recording continues and a warning appears.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| Installer cannot find Python | Run `python -m pip --version` in a new terminal. Install Python with pip if it fails. |
| No audio | Click **Refresh**, select the output playing the lecture, and check the meter. |
| Blank preview | Restore the window and select it again. Protected content may be unavailable. |
| Transcription stopped | Finish recording, then use **Import recording** on `Working/Recording.wav`. |
| App error | Check the message in the app and `LectureScribe.log` in the installation folder. |

<details>
<summary>Run the tests</summary>

From PowerShell in the installation folder, run

```powershell
.\.venv\Scripts\python.exe -m unittest -v
```

For the optional speech and window tests, provide a local Polish test recording in `.tools\demo.wav` (mono, 16-bit PCM, 16 kHz, about 15 seconds, including “Proszę zapamiętać”). Use an interactive Windows desktop for the window test.

```powershell
$env:LECTURESCRIBE_SAMPLE = "$PWD\.tools\demo.wav"
$env:LECTURESCRIBE_WINDOW_TEST = "1"
.\.venv\Scripts\python.exe -m unittest -v
```

</details>
