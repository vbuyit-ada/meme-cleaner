import io
import subprocess
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

import cleaner


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class CleanerTests(unittest.TestCase):
    def test_progress_bar_shows_fraction_and_completion(self):
        self.assertEqual(
            cleaner.format_progress("Pull", 1, 4),
            "Pull [######------------------] 1/4  25%",
        )
        self.assertEqual(
            cleaner.format_progress("OCR", 4, 4),
            "OCR [########################] 4/4 100%",
        )

    def test_gallery_paths_use_posix_semantics_and_selected_device(self):
        phone_path = "/storage/emulated/0/Pictures/Camera Roll/image.JPG"
        with patch.object(
            cleaner,
            "run_adb",
            return_value=completed(stdout=f"Row: 0 _data={phone_path}\n"),
        ) as run:
            images = cleaner.get_all_gallery_images("adb", "device-123")

        self.assertEqual(images, [phone_path])
        self.assertEqual(run.call_args.kwargs["device_id"], "device-123")

    def test_delete_quotes_paths_and_updates_selected_device_media_store(self):
        phone_path = "/storage/emulated/0/Pictures/O'Brien/a image.jpg"
        with patch.object(cleaner, "run_adb", side_effect=[completed(), completed()]) as run:
            deleted, error = cleaner.delete_phone_image("adb", "device-123", phone_path)

        where = "_data='/storage/emulated/0/Pictures/O''Brien/a image.jpg'"
        expected_media_command = (
            "content delete --uri 'content://media/external/images/media' "
            f"--where {cleaner.shell_quote(where)}"
        )
        expected_remove_command = "rm -f " + cleaner.shell_quote(phone_path)
        self.assertTrue(deleted)
        self.assertIsNone(error)
        self.assertEqual(
            run.call_args_list,
            [
                call("adb", ["shell", expected_media_command], device_id="device-123"),
                call("adb", ["shell", expected_remove_command], device_id="device-123"),
            ],
        )

    def test_delete_reports_media_store_failure_even_when_file_removal_succeeds(self):
        with patch.object(
            cleaner,
            "run_adb",
            side_effect=[completed(returncode=1, stderr="permission denied"), completed()],
        ):
            deleted, error = cleaner.delete_phone_image("adb", "device-123", "/sdcard/Pictures/image.jpg")

        self.assertTrue(deleted)
        self.assertIn("MediaStore 更新失敗", error)
        self.assertIn("permission denied", error)

    def test_ocr_failure_is_returned_for_reporting(self):
        image = Path("image.jpg")
        with patch.object(cleaner, "_ocr_engine", side_effect=RuntimeError("decode failed")):
            result = cleaner.scan_single_image(image)

        self.assertEqual(result, (image, False, "", "RuntimeError: decode failed"))

    def test_run_adb_targets_the_requested_device(self):
        with patch.object(cleaner.subprocess, "run", return_value=completed()) as run:
            cleaner.run_adb("adb", ["shell", "ls"], device_id="device-123")

        self.assertEqual(run.call_args.args[0], ["adb", "-s", "device-123", "shell", "ls"])

    def test_check_device_prompts_when_multiple_devices_are_connected(self):
        devices_output = "List of devices attached\nfirst\tdevice\nsecond\tdevice\n"
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(cleaner, "run_adb", side_effect=[completed(), completed(stdout=devices_output)]),
                patch("builtins.input", return_value="second"),
            ):
                device_id = cleaner.check_device("adb")

        self.assertEqual(device_id, "second")


if __name__ == "__main__":
    unittest.main()
