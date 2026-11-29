"""Upload and assess one recording in Streamlit."""

import os
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import streamlit as st
from faster_whisper import WhisperModel

from rubric import MAX_POINTS, Assessment, InsufficientEvidence, score_transcript
from transcription import RecordingError, transcribe

FORMATS = ("mp4", "mov", "mkv", "webm")


@st.cache_resource(show_spinner=False)
def load_model(name: str) -> WhisperModel:
    return WhisperModel(name, device="cpu", compute_type="int8")


def timestamp(seconds: float) -> str:
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def show_assessment(result: Assessment) -> None:
    st.subheader(result.rating)
    with st.expander("Rubric points"):
        for criterion, points in result.scores.items():
            st.write(f"{criterion} · {points}/{MAX_POINTS[criterion]}")
    for observation in result.observations:
        st.markdown(f"**{observation.criterion}**")
        st.write(observation.description)
        for excerpt in observation.excerpts:
            times = f"{timestamp(excerpt.start)}–{timestamp(excerpt.end)}"
            st.text(f"{times}  “{excerpt.text}”")
    st.markdown("**Suggested improvement**")
    st.write(result.suggestion)


def main() -> None:
    st.set_page_config(page_title="Class Quality Review")
    st.title("Class Quality Review")
    st.caption(
        "Transcript-based assessment for English lessons. Lighting, camera visibility, "
        "and slide readability are outside its scope."
    )
    limit = st.get_option("server.maxUploadSize")
    video = st.file_uploader(
        "Class recording", type=FORMATS, help=f"Upload limit is {limit} MB."
    )
    analyze = st.button("Analyze", type="primary", disabled=video is None)
    if not analyze or video is None:
        return
    if not 0 < video.size <= limit * 1024**2:
        st.error(f"Choose a recording larger than zero bytes and at most {limit} MB.")
        return

    beam_setting = os.environ.get("CLASS_REVIEW_BEAM_SIZE", "1")
    if beam_setting not in ("1", "2", "3", "4", "5"):
        st.error("Set CLASS_REVIEW_BEAM_SIZE to a whole number from 1 to 5.")
        return

    started = perf_counter()
    progress = st.progress(0, text="Preparing the recording")

    def update(percent: int, message: str) -> None:
        progress.progress(percent, text=message)

    try:
        suffix = Path(video.name).suffix.lower()
        with TemporaryDirectory(prefix="class-review-") as directory:
            path = Path(directory) / f"recording{suffix}"
            video.seek(0)
            with path.open("wb") as output:
                shutil.copyfileobj(video, output)
            model = os.environ.get("CLASS_REVIEW_MODEL", "base")
            segments, duration, language = transcribe(
                path, lambda: load_model(model), update, beam_size=int(beam_setting)
            )
        update(95, "Scoring transcript evidence")
        if language != "en":
            raise InsufficientEvidence(
                "The transcript rubric currently requires English speech."
            )
        result = score_transcript(segments, duration)
    except InsufficientEvidence as exc:
        progress.empty()
        st.error(f"Insufficient evidence. {exc}")
    except RecordingError as exc:
        progress.empty()
        st.error(str(exc))
    except OSError:
        progress.empty()
        st.error("The server could not stage or remove the temporary recording.")
    else:
        update(100, f"Assessment complete in {timestamp(perf_counter() - started)}")
        show_assessment(result)


if __name__ == "__main__":
    main()
