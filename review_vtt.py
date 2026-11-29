"""Apply the app's rubric to a local WebVTT transcript."""

import argparse
import json
import re
from dataclasses import asdict
from html import unescape
from pathlib import Path

from rubric import InsufficientEvidence, Segment, score_transcript

TIMESTAMP = r"(?:\d{2,}:)?[0-5]\d:[0-5]\d\.\d{3}"
TIMING = re.compile(
    rf"^({TIMESTAMP})[ \t]+-->[ \t]+({TIMESTAMP})(?:[ \t]+.*)?$"
)
VOICE = re.compile(r"^<v(?:\.[\w-]+)*\s+([^>]+)>", re.IGNORECASE)
TAG = re.compile(r"<[^>]+>")


def _seconds(timestamp: str) -> float:
    parts = timestamp.split(":")
    seconds = float(parts.pop())
    return seconds + sum(int(part) * 60**i
                         for i, part in enumerate(reversed(parts), start=1))


def parse_vtt(content: str) -> list[Segment]:
    normalized = content.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n[ \t]*\n", normalized.strip())
    if not re.fullmatch(r"WEBVTT(?:[ \t].*)?", blocks[0].split("\n")[0]):
        raise ValueError("Expected a WEBVTT header.")
    segments = []
    for block in blocks[1:]:
        lines = block.split("\n")
        if re.match(r"^(NOTE|STYLE|REGION)(?:[ \t]|$)", lines[0]):
            continue
        timing_index = 0 if "-->" in lines[0] else 1
        if timing_index >= len(lines):
            continue
        timing = TIMING.fullmatch(lines[timing_index].strip())
        if not timing:
            continue

        start, end = map(_seconds, timing.groups())
        payload = " ".join(lines[timing_index + 1:]).strip()
        voice = VOICE.match(payload)
        speaker = unescape(voice[1]).strip() if voice else None
        text = " ".join(unescape(TAG.sub("", payload)).split())
        if text and start < end:
            cue = Segment(start, end, text, speaker)
            if not segments or cue != segments[-1]:
                segments.append(cue)
    return segments


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("transcript", type=Path)
    parser.add_argument(
        "--duration", type=float, help="Full recording duration in seconds"
    )
    args = parser.parse_args()
    try:
        segments = parse_vtt(args.transcript.read_text(encoding="utf-8-sig"))
        result = score_transcript(segments, duration=args.duration)
    except InsufficientEvidence as exc:
        parser.exit(2, f"Insufficient evidence. {exc}\n")
    except UnicodeError:
        parser.exit(2, "Could not read the transcript as UTF-8.\n")
    except OSError:
        parser.exit(2, "Could not open the transcript.\n")
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps(asdict(result), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
