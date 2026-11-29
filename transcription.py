"""Inspect and transcribe recordings on the application server."""

import logging
from pathlib import Path
from time import perf_counter
from typing import Callable

import av
import numpy as np
from faster_whisper import WhisperModel
from faster_whisper.audio import decode_audio

from rubric import Segment

LOGGER = logging.getLogger(__name__)
SAMPLE_RATE = 16_000


class RecordingError(ValueError):
    """Recording failure that can be displayed to a reviewer."""


def transcribe(
    path: Path,
    load_model: Callable[[], WhisperModel],
    progress: Callable[[int, str], None],
    *,
    beam_size: int = 1,
) -> tuple[list[Segment], float, str]:
    progress(10, "Checking the recording and decoding audio")
    try:
        with av.open(str(path)) as container:
            if not container.streams.audio:
                raise RecordingError("The recording has no audio track.")
            duration = (container.duration or 0) / av.time_base
        samples = decode_audio(str(path), sampling_rate=SAMPLE_RATE)
    except RecordingError:
        raise
    except (av.FFmpegError, OSError, ValueError) as exc:
        LOGGER.warning("Media decoding failed (%s)", type(exc).__name__)
        raise RecordingError("The recording could not be opened or decoded.") from None

    audio_duration = len(samples) / SAMPLE_RATE
    if not len(samples) or np.max(np.abs(samples)) < 0.001:
        raise RecordingError(
            "The recording has no usable audio. The track is empty or nearly silent."
        )
    duration = max(duration, audio_duration)
    progress(25, "Loading the local Whisper model")
    try:
        model = load_model()
    except Exception as exc:
        LOGGER.warning("Model initialization failed (%s)", type(exc).__name__)
        raise RecordingError(
            "Whisper could not load. Check the model setting and local cache."
        ) from None

    progress(35, "Transcribing speech")
    started = perf_counter()
    try:
        generated, info = model.transcribe(
            samples, vad_filter=True, beam_size=beam_size
        )
        segments = []
        last_progress = 35
        for item in generated:
            if item.text.strip() and item.avg_logprob >= -1.0:
                segments.append(Segment(item.start, item.end, item.text.strip()))
            percent = min(93, 35 + int(58 * item.end / audio_duration))
            if percent > last_progress:
                progress(percent, "Transcribing speech")
                last_progress = percent
    except Exception as exc:
        LOGGER.warning("Transcription failed (%s)", type(exc).__name__)
        raise RecordingError("Whisper could not transcribe the recording.") from None

    if not segments:
        raise RecordingError("No usable speech was transcribed from the audio.")
    LOGGER.info(
        "Transcription finished in %.1f seconds (%.0f seconds of audio)",
        perf_counter() - started,
        audio_duration,
    )
    return segments, duration, info.language
