# Class Quality Review

A local Streamlit app for the Humaniti AI build challenge. Upload an MP4, MOV, MKV, or WebM recording, then click **Analyze**. The app returns a transcript-based rating, two to four timestamped observations, and one suggestion.

## Run locally

The app has been run on Windows with 64-bit Python 3.10.11. Python 3.11 and 3.12 are also setup options.

### Windows PowerShell

Run these from the project folder. If you already created `.venv` and installed the dependencies, use the last command to start the app.

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py --server.address 127.0.0.1
```

Use `py -3.11` or `py -3.12` in the first command if you installed that version.

### macOS, Linux, or WSL

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py --server.address 127.0.0.1
```

Open [http://127.0.0.1:8501](http://127.0.0.1:8501) while the terminal is running.

The first analysis downloads the multilingual faster-whisper `base` model to the server's model cache. The download requires internet access. Audio decoding and transcription run on the server without external inference APIs. CPU inference uses INT8 and can take several minutes for an hour-long recording. PyAV ships the decoding libraries in its wheels, so the application does not require a separate FFmpeg executable.

Set `CLASS_REVIEW_MODEL` to another faster-whisper model name or a local CTranslate2 model directory before launching. The default upload limit is 400 MB and covers the largest recording in the supplied archive (about 325 MiB). Change `server.maxUploadSize` in [.streamlit/config.toml](.streamlit/config.toml) or set `STREAMLIT_SERVER_MAX_UPLOAD_SIZE` before startup.

The app decodes the full recording and defaults to a beam size of 1 for faster CPU transcription. This can change the wording Whisper recognizes. Set `CLASS_REVIEW_BEAM_SIZE=5` to compare with faster-whisper's default search. The completed analysis displays elapsed time from clicking Analyze, including any time spent loading or downloading the model. Compare repeated runs after the model is loaded. Use the VTT command below to iterate on the rubric without waiting for transcription.

## Rubric

[Rubric implementation](rubric.py) gives most of the ten points to explanation and participation.

| Criterion | Maximum | Evidence |
| --- | ---: | --- |
| Opening and rapport | 1 | Greeting or lesson preview in the first third |
| Explanation | 3 | Examples and reasons or restatements across the central 80% |
| Participation | 5 | Prompts spread across the lesson, with extra credit for reasoning prompts or a likely exchange |
| Closing | 1 | Recap, practice task, or next step in the final third |

The total starts with **Poor** 0–2, **Average** 3–4, **Good** 5–6, and **Excellent** 7–10. Fewer than two combined points in explanation and participation yields Poor. Excellent also requires at least four participation points.

The rubric measures repeated evidence across five equal time windows. It checks how often cues occur relative to recording duration. Overlapping duplicate captions and common non-speech captions are excluded. A possible question–response–follow-up exchange can earn more participation credit, especially if the follow-up adds an explanation or asks for reasoning. A filler-only reply earns no exchange credit. Split or garbled sentences can hide valid cues.

Scoring requires at least four usable segments, 30 words, and speech starting in all three thirds of a recording lasting at least 20 seconds. The transcript must also span at least 12 seconds. Each observation cites the excerpt used. When fewer than two criteria have positive evidence, the app cites an excerpt from a phase with no matching cue. The improvement targets a lowest-scoring criterion.

## Compare organizer transcripts locally

```bash
python review_vtt.py /private/path/excellent.vtt --duration 3420
python review_vtt.py /private/path/weak.vtt --duration 3540
```

Replace the example durations with the actual recording lengths in seconds. If omitted, the last usable cue determines the duration. The command prints assessment JSON with transcript excerpts. Run it in a private terminal and keep its output out of shared logs. The upload workflow always transcribes the video from scratch.

## Tests

```bash
python -m unittest discover -s tests -v
```

For the browser smoke test, record a roughly 35–45 second English lesson you can share. Greet students and state a goal in the first third, work through an example in the middle, and recap and assign practice in the last third. Leave short pauses between parts so speech is segmented. Upload a copy as MP4 and a copy as WebM, MOV, or MKV. If you have FFmpeg installed, this command creates a WebM version of your synthetic MP4.

```bash
ffmpeg -i synthetic-lesson.mp4 -c:v libvpx-vp9 -c:a libopus synthetic-lesson.webm
```

For each file, verify that progress reaches completion, a single rating appears, two to four excerpts match the recording times, and the app offers one suggestion. Check a corrupt file with a supported extension, a video without an audio stream, and a silent or very short clip. Confirm the server's temporary directory contains no residual `class-review-*` folder after each attempt.

## Organizer-approved hosting

Install the same dependencies on an organizer-approved machine. Pre-download the model or configure an approved local model directory, then run `python -m streamlit run app.py --server.address 0.0.0.0` behind authenticated HTTPS with reviewer access. Set the proxy request limit and timeout to accommodate the upload and configure adequate RAM and temporary disk space for concurrent uploads and decoded audio. App-created copies live in a unique temporary directory and are removed when processing exits. Streamlit manages the in-memory upload for the active widget session. Keep recordings, transcripts, and credentials outside source control and avoid retaining request bodies in host logs.

## Limitations and verification

The rubric uses English phrase cues. It can miss equivalent wording, mistake a rhetorical question for participation, or misread a scripted exchange. Uploads do not identify speakers. Existing captions can have different segment boundaries or include speaker labels, so VTT and upload ratings may differ. Late-starting or discontinuous audio tracks can shift decoded timestamps. The app assesses spoken cues and cannot judge lighting, camera visibility, or slide readability.

The revised rubric matched seven of eight organizer labels on the supplied VTTs, treating Weak as Poor. These same samples informed the revisions. Evaluation on unseen recordings and browser smoke tests for MP4 and a non-MP4 format are pending.
