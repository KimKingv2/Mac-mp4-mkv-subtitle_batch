import importlib.util
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPT = Path(__file__).resolve().parents[1] / "frame_mkv_batch.py"
spec = importlib.util.spec_from_file_location("frame_mkv_batch", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class ProgressiveFlagNormalizationTests(unittest.TestCase):
    @staticmethod
    def probe(field_order):
        return {
            "streams": [
                {"codec_type": "video", "field_order": field_order},
                {"codec_type": "audio", "codec_name": "aac"},
            ]
        }

    def make_mkvtoolnix_pair(self, folder):
        tool_dir = Path(folder) / "MKVToolNix" / "Contents" / "MacOS"
        tool_dir.mkdir(parents=True)
        mkvmerge = tool_dir / "mkvmerge"
        mkvpropedit = tool_dir / "mkvpropedit"
        mkvmerge.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        mkvpropedit.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        mkvmerge.chmod(0o755)
        mkvpropedit.chmod(0o755)
        return str(mkvmerge), str(mkvpropedit)

    def test_progressive_source_gets_explicit_matroska_flag_and_is_reprobed(self):
        with tempfile.TemporaryDirectory() as folder:
            mkvmerge, mkvpropedit = self.make_mkvtoolnix_pair(folder)
            output = Path(folder) / "episode.mkv"
            output.write_bytes(b"test")
            source = self.probe("progressive")
            with mock.patch.object(
                mod, "ffprobe_info",
                side_effect=[
                    (self.probe(None), ""),
                    (self.probe("progressive"), ""),
                ],
            ), mock.patch.object(
                mod, "run_text",
                return_value=SimpleNamespace(returncode=0, stdout="updated", stderr=""),
            ) as run:
                ok, message = mod.normalize_progressive_mkv_flag(
                    mkvmerge, "ffprobe", source, output, Path(folder) / "test.log")

            self.assertTrue(ok, message)
            run.assert_called_once_with([
                mkvpropedit, str(output), "--edit", "track:v1", "--set", "interlaced=2",
            ])

    def test_already_progressive_output_is_not_modified(self):
        with tempfile.TemporaryDirectory() as folder:
            mkvmerge, _ = self.make_mkvtoolnix_pair(folder)
            output = Path(folder) / "episode.mkv"
            output.write_bytes(b"test")
            with mock.patch.object(
                mod, "ffprobe_info", return_value=(self.probe("progressive"), "")
            ), mock.patch.object(mod, "run_text") as run:
                ok, message = mod.normalize_progressive_mkv_flag(
                    mkvmerge, "ffprobe", self.probe("progressive"), output, Path(folder) / "test.log")

            self.assertTrue(ok, message)
            run.assert_not_called()

    def test_non_progressive_or_unknown_source_is_not_modified(self):
        with tempfile.TemporaryDirectory() as folder:
            mkvmerge, _ = self.make_mkvtoolnix_pair(folder)
            output = Path(folder) / "episode.mkv"
            output.write_bytes(b"test")
            with mock.patch.object(mod, "ffprobe_info") as probe, mock.patch.object(
                mod, "run_text"
            ) as run:
                ok, message = mod.normalize_progressive_mkv_flag(
                    mkvmerge, "ffprobe", self.probe("unknown"), output, Path(folder) / "test.log")

            self.assertTrue(ok, message)
            probe.assert_not_called()
            run.assert_not_called()

    def test_missing_mkvpropedit_keeps_validation_strict(self):
        with tempfile.TemporaryDirectory() as folder:
            tool_dir = Path(folder) / "MKVToolNix"
            tool_dir.mkdir()
            mkvmerge = tool_dir / "mkvmerge"
            mkvmerge.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
            mkvmerge.chmod(0o755)
            output = Path(folder) / "episode.mkv"
            output.write_bytes(b"test")
            with mock.patch.object(
                mod, "ffprobe_info", return_value=(self.probe(None), "")
            ), mock.patch.object(mod, "run_text") as run:
                ok, message = mod.normalize_progressive_mkv_flag(
                    str(mkvmerge), "ffprobe", self.probe("progressive"), output, Path(folder) / "test.log")

            self.assertFalse(ok)
            self.assertIn("找不到", message)
            run.assert_not_called()

    def test_failed_post_edit_probe_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            mkvmerge, _ = self.make_mkvtoolnix_pair(folder)
            output = Path(folder) / "episode.mkv"
            output.write_bytes(b"test")
            with mock.patch.object(
                mod, "ffprobe_info",
                side_effect=[
                    (self.probe(None), ""),
                    (self.probe(None), ""),
                ],
            ), mock.patch.object(
                mod, "run_text",
                return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
            ):
                ok, message = mod.normalize_progressive_mkv_flag(
                    mkvmerge, "ffprobe", self.probe("progressive"), output, Path(folder) / "test.log")

            self.assertFalse(ok)
            self.assertIn("仍未回報 progressive", message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
