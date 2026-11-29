import unittest

from review_vtt import parse_vtt
from rubric import Segment


class WebVttTests(unittest.TestCase):
    def test_header_metadata_cue_settings_and_voice_tags(self) -> None:
        sample = (
            "\ufeffWEBVTT\r\nKind: captions\r\n\r\n"
            "NOTE synthetic fixture\r\nIgnore this block\r\n\r\n"
            "cue-1\r\n00:01:03.500 --> 00:01:05.250 align:start\r\n"
            "<v Teacher><b>First &amp; second</b>\r\nparts.</v>\r\n\r\n"
            "01:06.000 --> 01:07.000\r\nTwo parts.\r\n"
        )
        self.assertEqual(parse_vtt(sample), [
            Segment(63.5, 65.25, "First & second parts.", "Teacher"),
            Segment(66, 67, "Two parts."),
        ])

    def test_rejects_wrong_header(self) -> None:
        with self.assertRaisesRegex(ValueError, "WEBVTT"):
            parse_vtt("00:01.000 --> 00:02.000\nText.")

    def test_skips_invalid_cue_and_accepts_empty_document(self) -> None:
        self.assertEqual(parse_vtt("WEBVTT"), [])
        self.assertEqual(
            parse_vtt("WEBVTT\n\n00:03.000 --> 00:02.000\nInvalid."),
            [],
        )
