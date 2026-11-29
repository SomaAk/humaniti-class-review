"""Deterministic scoring for timestamped English lesson transcripts."""

import re
from dataclasses import dataclass
from math import isfinite
from typing import Iterable


@dataclass(frozen=True)
class Segment:
    start: float
    end: float
    text: str
    speaker: str | None = None


@dataclass(frozen=True)
class Observation:
    criterion: str
    start: float
    end: float
    description: str
    excerpts: tuple[Segment, ...]


@dataclass(frozen=True)
class Assessment:
    rating: str
    scores: dict[str, int]
    observations: tuple[Observation, ...]
    suggestion: str


class InsufficientEvidence(ValueError):
    """Too little usable transcript to assess the lesson."""


# Phrase cues used to anchor evidence in the transcript.
CRITERIA = {
    "Opening and rapport": (
        (r"\b(welcome|good morning|good afternoon|hello|hi everyone)\b",
         "The opening includes a greeting."),
        (r"\b(today we|we(?:'re| are) going to (?:learn|look at|explore)|"
         r"our goal|by the end of (?:this|the) lesson)\b",
         "The opening previews the lesson or its goal."),
    ),
    "Explanation": (
        (r"\b(?:for example|for instance|let(?:'s| us) say|imagine|such as)"
         r"[, ]+(?:[\w'-]+\s+){2}[\w'-]+\b",
         "The transcript introduces an example or illustration."),
        (r"\b(?:because|which means|in other words|the reason is|that means)"
         r"[, ]+(?:[\w'-]+\s+){2}[\w'-]+\b",
         "The transcript gives a reason or restates an idea."),
    ),
    "Participation": (
        (r"\b(can (?:you|anyone) (?:tell|explain|show|try|solve|answer)|"
         r"what do you think|how did you|who (?:can|wants to)|"
         r"what (?:is|are|would|happens)|why (?:do|does|is|would)|"
         r"how (?:do|does|would|many)|raise your hand)\b",
         "The lesson includes an invitation to answer or explain."),
        (r"\b(that(?:'s| is) right|correct|exactly|good (?:answer|point)|"
         r"why do you think that|can you explain why|almost|try again)\b",
         "A question is followed by a response and feedback."),
    ),
    "Closing": (
        (r"\b(?:to recap|to sum up|we (?:learned|learnt|covered)|in summary)"
         r"[, ]+(?:[\w'-]+\s+){2}[\w'-]+\b",
         "The closing includes a recap cue."),
        (r"\b(?:"
         r"(?:for (?:practice|homework)|your homework is to)[, ]+"
         r"[\w'-]+\s+[\w'-]+|"
         r"(?:next (?:time|lesson|class)|in (?:the|our) next (?:lesson|class))"
         r"[, ]+we(?:'ll| will| are going to)\s+[\w'-]+\s+[\w'-]+|"
         r"(?:please |you should )?(?:complete|solve|read|finish|try|practice)"
         r"\s+[\w'-]+(?:\s+[\w'-]+){0,5}\s+"
         r"(?:at home|for homework|before (?:our |the )?next (?:lesson|class))"
         r")\b",
         "The closing gives a practice task or previews a next step."),
    ),
}
# The core teaching criteria carry eight of the ten available points.
MAX_POINTS = {
    "Opening and rapport": 1, "Explanation": 3, "Participation": 5, "Closing": 1
}
RATING_THRESHOLDS = (
    (7, "Excellent"), (5, "Good"), (3, "Average"), (0, "Poor")
)
MIN_CORE_POINTS = 2
EXCELLENT_PARTICIPATION_POINTS = 4
EVIDENCE_WINDOW_COUNT = 5
RATE_INTERVAL_SECONDS = 600
PROMPT_BANDS = ((2, 1), (3, 2), (4, 3))  # Distinct windows and cues per ten minutes.
REASONING_PROMPT = re.compile(
    r"\b(?:why|how (?:do|did|does|would)|what do you think|"
    r"can (?:you|anyone) (?:tell|explain|show|try|solve|answer)|"
    r"who (?:can|wants to))\b",
    re.IGNORECASE,
)
INCOMPLETE_PROMPT = re.compile(
    r"\b(?:what (?:is|are|would)|why (?:do|does|is|would)|"
    r"how (?:do|does|would|many)|can you (?:tell me|show me)|"
    r"can (?:you|anyone) (?:tell|explain|show|try|solve|answer))"
    r"[\s.!?…]*$",
    re.IGNORECASE,
)
NON_SPEECH = re.compile(
    r"[\[(]\s*(?:music(?: playing)?|applause|silence|laughter|"
    r"inaudible|unintelligible|background noise)\s*[\])]",
    re.IGNORECASE,
)
FILLER_RESPONSE = re.compile(
    r"(?:um|uh|hmm|mm|mhm|okay|ok|yeah|yep|yes|no|right|sure)"
    r"(?:[,.\s-]+(?:um|uh|hmm|mm|mhm|okay|ok|yeah|yep|yes|no|right|sure))*"
    r"[.!?,…\s]*",
    re.IGNORECASE,
)
SUGGESTIONS = {
    "Opening and rapport": "Open with a greeting and state one learning goal.",
    "Explanation": "Work through one example aloud and explain why each step works.",
    "Participation": (
        "Invite one student to explain their reasoning, pause for an answer, "
        "then respond to a detail from it."
    ),
    "Closing": "End with a one-sentence recap and one concrete practice task.",
}


def rating_for_score(score: int, *, core: int, participation: int) -> str:
    if not 0 <= score <= sum(MAX_POINTS.values()):
        raise ValueError("Score is outside the rubric range.")
    if core < MIN_CORE_POINTS:
        return "Poor"
    if participation < EXCELLENT_PARTICIPATION_POINTS:
        score = min(score, RATING_THRESHOLDS[0][0] - 1)
    return next(label for minimum, label in RATING_THRESHOLDS if score >= minimum)


def _matches(pattern: str, segment: Segment) -> bool:
    return re.search(pattern, segment.text.replace("’", "'"), re.IGNORECASE) is not None


def _hits(criterion: str, scope: list[Segment]) -> list[list[Segment]]:
    return [
        [segment for segment in scope if _matches(pattern, segment)]
        for pattern, _ in CRITERIA[criterion]
    ]


def _distinct_windows(segments: Iterable[Segment], duration: float) -> list[Segment]:
    windows: dict[int, Segment] = {}
    for segment in sorted(segments, key=lambda item: item.start):
        period = int(EVIDENCE_WINDOW_COUNT * segment.start / duration)
        windows.setdefault(period, segment)
    return list(windows.values())


def _observation(
    criterion: str, description: str, excerpts: Iterable[Segment]
) -> Observation:
    ordered = tuple(sorted(set(excerpts), key=lambda item: item.start))
    return Observation(criterion, ordered[0].start, max(s.end for s in ordered),
                       description, ordered)


def _phase_evidence(criterion: str, scope: list[Segment]) -> Observation | None:
    hits = _hits(criterion, scope)
    excerpts = [matches[0] for matches in hits if matches]
    if not excerpts:
        return None
    description = " ".join(
        description for (_, description), matches in zip(CRITERIA[criterion], hits)
        if matches
    )
    return _observation(criterion, description, excerpts)


def _representative_excerpt(segments: list[Segment]) -> Segment:
    # Prefer enough context to read as a complete thought in the results.
    return max(segments, key=lambda item: (
        item.text.rstrip().endswith((".", "!")),
        min(len(item.text.split()), 20),
    ))


def _explanation(
    scope: list[Segment], duration: float
) -> tuple[int, Observation | None]:
    examples, reasons = _hits("Explanation", scope)
    if not examples and not reasons:
        return 0, None
    example_windows = _distinct_windows(examples, duration)
    reason_windows = _distinct_windows(reasons, duration)
    reason_rate = len(reasons) * RATE_INTERVAL_SECONDS / duration
    sustained_reasoning = len(reason_windows) >= 3 and reason_rate >= 2
    score = 1
    if (examples and reasons) or sustained_reasoning:
        score = 2
    if (len(example_windows) >= 2 and len(reason_windows) >= 2) or (
        sustained_reasoning and reason_rate >= 3
    ):
        score = 3
    excerpts = []
    for matches in (examples, reasons):
        if not matches:
            continue
        sample = _representative_excerpt(matches)
        excerpts.append(sample)
        window = int(EVIDENCE_WINDOW_COUNT * sample.start / duration)
        elsewhere = [
            item for item in matches
            if int(EVIDENCE_WINDOW_COUNT * item.start / duration) != window
        ]
        if score > 1 and elsewhere:
            excerpts.append(_representative_excerpt(elsewhere))
    kinds = (
        "examples and reasoning" if examples and reasons
        else "examples" if examples else "reasoning"
    )
    count = len(_distinct_windows([*examples, *reasons], duration))
    description = (
        f"The rubric found language that may signal {kinds} in {count} of "
        f"{EVIDENCE_WINDOW_COUNT} parts of the lesson."
    )
    return score, _observation("Explanation", description, excerpts)


def _exchange(question: Segment, answer: Segment, feedback: Segment) -> bool:
    if not question.start < answer.start < feedback.start <= question.end + 35:
        return False
    pattern = CRITERIA["Participation"][1][0]
    if (
        not _matches(pattern, feedback)
        or "?" in answer.text
        or FILLER_RESPONSE.fullmatch(answer.text.strip())
    ):
        return False
    if question.speaker and answer.speaker:
        return question.speaker != answer.speaker and (
            not feedback.speaker or question.speaker == feedback.speaker
        )
    return (
        "?" in question.text
        and 1 <= len(answer.text.split()) <= 16
        and re.match(pattern, feedback.text.replace("’", "'"), re.IGNORECASE)
        is not None
    )


def _participation(
    segments: list[Segment], duration: float
) -> tuple[int, Observation | None]:
    criterion = "Participation"
    invite_pattern = CRITERIA[criterion][0][0]
    prompts = [
        item for item in segments if _matches(invite_pattern, item)
        and not INCOMPLETE_PROMPT.search(item.text)
    ]
    if not prompts:
        return 0, None

    windows = _distinct_windows(prompts, duration)
    prompt_rate = len(prompts) * RATE_INTERVAL_SECONDS / duration
    score = sum(
        len(windows) >= minimum_windows and prompt_rate >= minimum_rate
        for minimum_windows, minimum_rate in PROMPT_BANDS
    )
    detailed_prompts = _distinct_windows(
        (item for item in prompts if REASONING_PROMPT.search(item.text)), duration
    )
    if score == 3:
        score += int(len(detailed_prompts) >= 3) + int(len(detailed_prompts) >= 4)

    prompt_set = set(prompts)
    exchanges = [
        (question, answer, feedback)
        for question, answer, feedback in zip(segments, segments[1:], segments[2:])
        if question in prompt_set and _exchange(question, answer, feedback)
    ]
    if exchanges:
        # Prefer a follow-up with an explanation or request for reasoning.
        reason_pattern = CRITERIA["Explanation"][1][0]
        detailed = next(
            (items for items in exchanges if _matches(reason_pattern, items[-1])
             or REASONING_PROMPT.search(items[-1].text)),
            None,
        )
        score = min(MAX_POINTS[criterion], max(1, score) + (2 if detailed else 1))
        description = (
            "These excerpts suggest a question, possible response, and "
            + ("follow-up that adds reasoning." if detailed else "acknowledgment.")
        )
        return score, _observation(criterion, description, detailed or exchanges[0])

    if score == 0:
        return 0, _observation(
            criterion, "This prompt invites an answer. Participation cues were too "
            "infrequent for a point.", prompts[:1]
        )
    excerpts = detailed_prompts if score > 3 else windows
    description = (
        f"Prompts appear in {len(windows)} of {EVIDENCE_WINDOW_COUNT} parts of "
        "the lesson. The excerpts show invitations to respond."
    )
    return score, _observation(criterion, description, (excerpts[0], excerpts[-1]))


def _usable_segments(segments: Iterable[Segment]) -> list[Segment]:
    ordered = sorted(
        (item for item in segments
         if isfinite(item.start) and isfinite(item.end)
         and 0 <= item.start < item.end
         and re.search(r"\w", item.text)
         and not NON_SPEECH.fullmatch(item.text.strip())),
        key=lambda item: item.start,
    )
    usable = []
    active_until: dict[tuple[str, str | None], float] = {}
    # Rolling captions can show the same words in several overlapping cues.
    for item in ordered:
        words = re.findall(r"\w+", item.text.casefold())
        key = (" ".join(words), item.speaker)
        previous_end = active_until.get(key, -1)
        active_until[key] = max(previous_end, item.end)
        if item.start >= previous_end:
            usable.append(item)
    return usable


def score_transcript(
    segments: Iterable[Segment], duration: float | None = None
) -> Assessment:
    ordered = _usable_segments(segments)
    if len(ordered) < 4 or sum(len(item.text.split()) for item in ordered) < 30:
        raise InsufficientEvidence(
            "At least four spoken segments and 30 words are needed."
        )

    last_end = max(item.end for item in ordered)
    length = max(last_end, duration or 0)
    if length < 20 or last_end - ordered[0].start < 12:
        raise InsufficientEvidence("The transcript covers too little of the recording.")

    opening = [item for item in ordered if item.start < length / 3]
    middle = [item for item in ordered if length / 3 <= item.start < 2 * length / 3]
    closing = [item for item in ordered if item.start >= 2 * length / 3]
    if not all((opening, middle, closing)):
        raise InsufficientEvidence(
            "Usable speech is required in the beginning, middle, and end."
        )

    teaching = [
        item for item in ordered if length * 0.10 <= item.start < length * 0.90
    ]
    introduction = _phase_evidence("Opening and rapport", opening)
    ending = _phase_evidence("Closing", closing)
    explanation_score, explanation = _explanation(teaching, length)
    participation_score, participation = _participation(ordered, length)
    scores = {
        "Opening and rapport": int(introduction is not None),
        "Explanation": explanation_score,
        "Participation": participation_score,
        "Closing": int(ending is not None),
    }
    observations = [
        item for item in (introduction, explanation, participation, ending)
        if item is not None
    ]
    used = {item.start for observation in observations for item in observation.excerpts}
    for criterion, phase in (
        ("Opening and rapport", opening), ("Explanation", middle), ("Closing", closing)
    ):
        if len(observations) >= 2:
            break
        excerpt = next((item for item in phase if item.start not in used), None)
        if scores[criterion] == 0 and excerpt is not None:
            observations.append(_observation(
                criterion, f"The rubric found no {criterion.lower()} cue. "
                "This excerpt shows part of the phase reviewed.", (excerpt,)
            ))
    priority = ("Participation", "Explanation", "Closing", "Opening and rapport")
    weakest = max(priority, key=lambda key: MAX_POINTS[key] - scores[key])
    suggestion = SUGGESTIONS[weakest]
    if scores[weakest] == MAX_POINTS[weakest]:
        suggestion = "Ask students to apply the lesson to a new example as an exit ticket."
    return Assessment(
        rating_for_score(
            sum(scores.values()),
            core=explanation_score + participation_score,
            participation=participation_score,
        ),
        scores, tuple(sorted(observations, key=lambda item: item.start)), suggestion,
    )
