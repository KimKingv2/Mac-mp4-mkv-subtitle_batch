import builtins
from contextlib import ExitStack
import importlib.util
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock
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


class EmbeddedSubtitleExportFlowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.video_root = self.root / "source"
        self.output_root = self.root / "output"
        self.video_root.mkdir()
        self.output_root.mkdir()
        self.video_bytes = b"original video bytes"
        self.subtitle_bytes = (
            b"1\n00:00:01,000 --> 00:00:02,000\nEmbedded subtitle\n"
        )
        self.track = {
            "id": 2,
            "type": "subtitles",
            "codec": "SubRip/SRT",
            "properties": {
                "codec_id": "S_TEXT/UTF8",
                "language": "eng",
                "language_ietf": "en",
                "track_name": "English",
            },
        }

    def tearDown(self):
        self.temp.cleanup()

    def _fake_extract(self, command):
        self.assertEqual(command[0], "mkvextract")
        self.assertEqual(command[1], "tracks")
        for spec in command[3:]:
            _, destination = spec.split(":", 1)
            Path(destination).write_bytes(self.subtitle_bytes)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    def _run_export(self, video, source_info, staged_info=None):
        calls = {"identify": 0}
        def fake_identify(_tool, path):
            calls["identify"] += 1
            if calls["identify"] == 1:
                return source_info, 0, ""
            self.assertIsNotNone(staged_info)
            return staged_info, 0, ""

        def fake_run_text(command):
            if command[0] == "mkvmerge":
                self.assertIn("--no-video", command)
                self.assertIn("--no-audio", command)
                Path(command[2]).write_bytes(b"subtitle-only-matroska")
                return SimpleNamespace(returncode=0, stdout="", stderr="")
            return self._fake_extract(command)

        with ExitStack() as stack:
            stack.enter_context(mock.patch.object(
                mod, "choose_folder", side_effect=[self.video_root, self.output_root]
            ))
            stack.enter_context(mock.patch.object(
                mod, "mkvmerge_info", side_effect=fake_identify
            ))
            stack.enter_context(mock.patch.object(
                mod, "run_text", side_effect=fake_run_text
            ))
            stack.enter_context(mock.patch.object(
                mod, "validate_subtitle_source",
                return_value=({"codec_name": "subrip"}, 1, "")
            ))
            stack.enter_context(mock.patch.object(
                builtins, "input", side_effect=["YES", ""]
            ))
            return mod.run_embedded_subtitle_export("mkvmerge", "mkvextract", "ffprobe")


    def test_matroska_source_exports_embedded_subtitle_without_modifying_video(self):
        video = self.video_root / "Episode.S01E01.mkv"
        video.write_bytes(self.video_bytes)
        source_info = {
            "container": {"type": "Matroska"},
            "tracks": [self.track],
        }
        result = self._run_export(video, source_info)
        sidecar = self.output_root / "Episode.S01E01.track01.en.English.srt"
        self.assertEqual(result, 0)
        self.assertEqual(sidecar.read_bytes(), self.subtitle_bytes)
        self.assertEqual(video.read_bytes(), self.video_bytes)

    def test_mp4_source_uses_subtitle_only_temporary_container(self):
        video = self.video_root / "Episode.S01E01.mp4"
        video.write_bytes(self.video_bytes)
        source_info = {
            "container": {"type": "QuickTime/MP4"},
            "tracks": [self.track],
        }
        staged_track = dict(self.track, id=0)
        staged_info = {
            "container": {"type": "Matroska"},
            "tracks": [staged_track],
        }
        result = self._run_export(video, source_info, staged_info)
        sidecar = self.output_root / "Episode.S01E01.track01.en.English.srt"
        self.assertEqual(result, 0)
        self.assertEqual(sidecar.read_bytes(), self.subtitle_bytes)
        self.assertEqual(video.read_bytes(), self.video_bytes)


if __name__ == "__main__":
    unittest.main()
