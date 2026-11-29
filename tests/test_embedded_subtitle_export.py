import importlib.util
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "frame_mkv_batch.py"
spec = importlib.util.spec_from_file_location("frame_mkv_batch_embedded_subtitles", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class EmbeddedSubtitleExportNamingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.output_dir = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_uses_ietf_language_tag_and_track_ordinal(self):
        track = {
            "id": 4,
            "type": "subtitles",
            "codec": "SubRip/SRT",
            "properties": {
                "codec_id": "S_TEXT/UTF8",
                "language": "eng",
                "language_ietf": "en-US",
                "track_name": "English",
            },
        }
        plan, error = mod.plan_embedded_subtitle_export(
            Path("Elementary.S02E01.mp4"), self.output_dir, track, 2
        )
        self.assertIsNone(error)
        self.assertEqual(
            plan["final_paths"],
            [self.output_dir / "Elementary.S02E01.track02.en-US.English.srt"],
        )

    def test_unknown_language_is_not_guessed_from_track_name(self):
        self.assertEqual(
            mod.embedded_subtitle_language_tag({
                "language": "und",
                "track_name": "English",
            }),
            "und",
        )

    def test_track_name_is_made_filename_safe(self):
        self.assertEqual(
            mod.embedded_subtitle_name_component("Chinese / English: SDH?"),
            "Chinese_English_SDH",
        )

    def test_vobsub_creates_idx_and_sub_companion_paths(self):
        track = {
            "id": 7,
            "type": "subtitles",
            "properties": {
                "codec_id": "S_VOBSUB",
                "language": "eng",
                "track_name": "English",
            },
        }
        plan, error = mod.plan_embedded_subtitle_export(
            Path("Movie.mkv"), self.output_dir, track, 1
        )
        self.assertIsNone(error)
        self.assertEqual(
            plan["final_paths"],
            [
                self.output_dir / "Movie.track01.eng.English.idx",
                self.output_dir / "Movie.track01.eng.English.sub",
            ],
        )

    def test_unsupported_codec_is_reported_instead_of_mislabeled(self):
        plan, error = mod.plan_embedded_subtitle_export(
            Path("Movie.mkv"),
            self.output_dir,
            {"id": 1, "type": "subtitles", "properties": {"codec_id": "S_UNKNOWN"}},
            1,
        )
        self.assertIsNone(plan)
        self.assertIn("S_UNKNOWN", error)


if __name__ == "__main__":
    unittest.main()
