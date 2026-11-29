import unittest

from rubric import InsufficientEvidence, Segment, rating_for_score, score_transcript


class RubricTests(unittest.TestCase):
    def setUp(self) -> None:
        self.lesson = [
            Segment(0, 4, "Good morning everyone. Today we learn how to add fractions."),
            Segment(12, 16, "For example, one half plus one half is one whole."),
            Segment(17, 19, "What happens when we add two quarters?", "teacher"),
            Segment(20, 22, "We get one half.", "student"),
            Segment(23, 27, "Exactly, because two of the four parts make a half.", "teacher"),
            Segment(30, 34, "To recap, we learned to add fractions. For practice, draw two halves."),
        ]

    def test_rating_boundaries(self) -> None:
        cases = (
            (0, 0, 0, "Poor"),
            (3, 1, 0, "Poor"),
            (3, 2, 1, "Average"),
            (4, 3, 2, "Average"),
            (5, 4, 2, "Good"),
            (7, 6, 3, "Good"),
            (7, 6, 4, "Excellent"),
            (10, 8, 5, "Excellent"),
        )
        for score, core, participation, label in cases:
            with self.subTest(score=score):
                actual = rating_for_score(
                    score, core=core, participation=participation
                )
                self.assertEqual(actual, label)

    def test_full_lesson_has_grounded_exchange(self) -> None:
        result = score_transcript(reversed(self.lesson))
        self.assertEqual(result.rating, "Good")
        self.assertEqual(result.scores["Participation"], 3)
        exchange = next(item for item in result.observations
                        if item.criterion == "Participation")
        self.assertEqual((exchange.start, exchange.end), (17, 27))
        self.assertEqual(exchange.excerpts, tuple(self.lesson[2:5]))

    def test_empty_and_short_transcripts(self) -> None:
        for segments in ([], self.lesson[:1]):
            with self.subTest(segments=segments):
                with self.assertRaises(InsufficientEvidence):
                    score_transcript(segments)

    def test_non_speech_captions_do_not_fill_a_missing_phase(self) -> None:
        segments = [
            Segment(0, 5, "Please open your books to the page with the grid."),
            Segment(5, 9, "Today we will work with the shapes on the worksheet."),
            Segment(14, 19, "[Music]"),
            Segment(24, 27, "For practice, draw three shapes with the same area."),
            Segment(31, 35, "Keep your work in your notebook for next class."),
        ]
        with self.assertRaisesRegex(InsufficientEvidence, "beginning, middle, and end"):
            score_transcript(segments)

    def test_truncated_transcript_with_known_duration(self) -> None:
        with self.assertRaisesRegex(InsufficientEvidence, "beginning, middle, and end"):
            score_transcript(self.lesson, duration=75)

    def test_weak_evidence_still_produces_timestamped_observations(self) -> None:
        segments = [
            Segment(start, start + 4, "The page contains several lines printed in blue ink.")
            for start in (0, 10, 20, 30)
        ]
        result = score_transcript(segments)
        self.assertEqual(result.rating, "Poor")
        self.assertEqual(len(result.observations), 2)
        for item in result.observations:
            self.assertIn(item.excerpts[0], segments)
            self.assertEqual(item.start, item.excerpts[0].start)

    def test_same_speaker_cannot_earn_exchange_point(self) -> None:
        self.lesson[3] = Segment(20, 22, "We get one half.", "teacher")
        result = score_transcript(self.lesson)
        self.assertEqual(result.scores["Participation"], 0)

    def test_reasoned_follow_up_earns_more_than_acknowledgment(self) -> None:
        detailed = score_transcript(self.lesson)
        self.lesson[4] = Segment(23, 27, "Exactly.", "teacher")
        acknowledgment = score_transcript(self.lesson)
        self.assertEqual(
            detailed.scores["Participation"],
            acknowledgment.scores["Participation"] + 1,
        )

    def test_filler_does_not_count_as_a_student_answer(self) -> None:
        self.lesson[3] = Segment(20, 22, "Um, okay.", "student")
        result = score_transcript(self.lesson)
        self.assertEqual(result.scores["Participation"], 0)

    def test_participation_rewards_prompts_spread_through_the_lesson(self) -> None:
        narration = [
            Segment(start, start + 4, "Our worksheet has a picture beside the table.")
            for start in (0, 200, 400, 580)
        ]
        scattered = [
            Segment(start, start + 3, "How would you count the shaded shapes?")
            for start in (20, 150, 300, 440)
        ]
        clustered = [
            Segment(start, start + 3, "How would you count the shaded shapes?")
            for start in (20, 30, 40, 50)
        ]
        sustained = score_transcript(narration + scattered, duration=600)
        confined = score_transcript(narration + clustered, duration=600)
        self.assertEqual(sustained.scores["Participation"], 5)
        self.assertEqual(confined.scores["Participation"], 0)

    def test_overlapping_copies_do_not_inflate_prompt_rate(self) -> None:
        narration = [
            Segment(start, start + 4, "Our worksheet has a picture beside the table.")
            for start in (0, 850, 1500, 2380)
        ]
        prompts = [
            Segment(start + offset, start + offset + 5,
                    "How would you count the shaded shapes?")
            for start in (60, 880, 1500)
            for offset in (0, 1, 2)
        ]
        result = score_transcript(narration + prompts, duration=2400)
        self.assertEqual(result.scores["Participation"], 0)

    def test_explanation_prefers_complete_excerpt_over_fragment(self) -> None:
        fragment = Segment(8, 11, "we move it because that is the")
        complete = Segment(18, 22, "The sums match because the two groups are equal.")
        segments = [
            Segment(0, 5, "Please open your books to the page with the grid."),
            fragment,
            complete,
            Segment(27, 31, "We have enough time to look at one more page."),
        ]
        result = score_transcript(segments)
        explanation = next(
            item for item in result.observations if item.criterion == "Explanation"
        )
        self.assertEqual(explanation.excerpts, (complete,))

    def test_fragments_and_schedule_mentions_do_not_earn_points(self) -> None:
        segments = [
            Segment(0, 4, "Good morning everyone. Please open your notebooks."),
            Segment(12, 16, "We put the last figure in the right column, because."),
            Segment(17, 20, "Can you tell me what is"),
            Segment(30, 34, "Will we have time to look at that again next class?"),
        ]
        result = score_transcript(segments)
        self.assertEqual(result.scores["Opening and rapport"], 1)
        self.assertEqual(result.scores["Explanation"], 0)
        self.assertEqual(result.scores["Participation"], 0)
        self.assertEqual(result.scores["Closing"], 0)

    def test_explicit_plan_earns_closing_point(self) -> None:
        self.lesson[-1] = Segment(30, 34, "Next class we'll learn equivalent fractions.")
        result = score_transcript(self.lesson)
        self.assertEqual(result.scores["Closing"], 1)
