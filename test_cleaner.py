import io
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import call, patch

import cleaner


def completed(returncode=0, stdout="", stderr=""):
    return subprocess.CompletedProcess([], returncode, stdout, stderr)


class CleanerTests(unittest.TestCase):
    def test_ocr_worker_count_uses_half_cpus_with_a_four_worker_cap(self):
        self.assertEqual(cleaner.get_ocr_worker_count(1), 1)
        self.assertEqual(cleaner.get_ocr_worker_count(2), 1)
        self.assertEqual(cleaner.get_ocr_worker_count(4), 2)
        self.assertEqual(cleaner.get_ocr_worker_count(8), 4)
        self.assertEqual(cleaner.get_ocr_worker_count(16), 4)

    def test_elapsed_time_formats_hours_minutes_and_seconds(self):
        self.assertEqual(cleaner.format_elapsed_time(0), "00:00:00")
        self.assertEqual(cleaner.format_elapsed_time(3661.9), "01:01:01")

    def test_main_prints_total_elapsed_time_after_run(self):
        with redirect_stdout(io.StringIO()) as output:
            with (
                patch.object(cleaner, "run_application"),
                patch.object(cleaner.time, "monotonic", side_effect=[10.0, 15.8]),
            ):
                cleaner.main()

        self.assertIn("本次執行總耗時：00:00:05", output.getvalue())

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

    def test_pull_batches_by_parent_and_preserves_unique_local_names(self):
        phone_images = [
            "/storage/a/duplicate.jpg",
            "/storage/b/duplicate.jpg",
            "/storage/a/second image.png",
        ]

        def fake_run_adb(adb, args, device_id=None):
            staging_dir = Path(args[-1])
            for remote_path in args[1:-1]:
                (staging_dir / remote_path.rsplit("/", 1)[-1]).write_bytes(b"image")
            return completed()

        with tempfile.TemporaryDirectory() as temp_dir, redirect_stdout(io.StringIO()):
            with patch.object(cleaner, "run_adb", side_effect=fake_run_adb) as run:
                file_origin_map, errors = cleaner.pull_phone_images(
                    "adb",
                    "device-123",
                    phone_images,
                    Path(temp_dir),
                )

            self.assertEqual(
                set(file_origin_map),
                {
                    "00001_a__duplicate.jpg",
                    "00002_b__duplicate.jpg",
                    "00003_a__second image.png",
                },
            )
            self.assertEqual(set(file_origin_map.values()), set(phone_images))
            self.assertEqual(run.call_count, 2)
            self.assertEqual(errors, [])

    def test_pull_falls_back_to_individual_files_when_batch_fails(self):
        phone_images = ["/storage/a/one.jpg", "/storage/a/two.jpg"]

        def fake_run_adb(adb, args, device_id=None):
            if len(args) > 3:
                return completed(returncode=1, stderr="batch unavailable")
            Path(args[-1]).write_bytes(b"image")
            return completed()

        with tempfile.TemporaryDirectory() as temp_dir, redirect_stdout(io.StringIO()):
            with patch.object(cleaner, "run_adb", side_effect=fake_run_adb) as run:
                file_origin_map, errors = cleaner.pull_phone_images(
                    "adb",
                    "device-123",
                    phone_images,
                    Path(temp_dir),
                )

        self.assertEqual(len(file_origin_map), 2)
        self.assertEqual(errors, [])
        self.assertEqual(run.call_count, 3)

    def test_pull_reports_files_that_fail_batch_and_individual_transfer(self):
        phone_path = "/storage/a/one.jpg"
        with tempfile.TemporaryDirectory() as temp_dir, redirect_stdout(io.StringIO()):
            with patch.object(
                cleaner,
                "run_adb",
                side_effect=[
                    completed(returncode=1, stderr="batch failed"),
                    completed(returncode=1, stderr="device offline"),
                ],
            ):
                file_origin_map, errors = cleaner.pull_phone_images(
                    "adb",
                    "device-123",
                    [phone_path],
                    Path(temp_dir),
                )

        self.assertEqual(file_origin_map, {})
        self.assertEqual(errors, [(phone_path, "device offline")])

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

    def test_delete_batch_quotes_paths_and_deletes_media_store_rows(self):
        phone_paths = [
            "/sdcard/Pictures/O'Brien/a image.jpg",
            "/sdcard/Pictures/second.jpg",
        ]
        with patch.object(cleaner, "run_adb", side_effect=[completed(), completed()]) as run:
            deleted, error = cleaner.delete_phone_image_batch("adb", "device-123", phone_paths)

        where = "_data IN ('/sdcard/Pictures/O''Brien/a image.jpg', '/sdcard/Pictures/second.jpg')"
        expected_media_command = (
            "content delete --uri 'content://media/external/images/media' "
            f"--where {cleaner.shell_quote(where)}"
        )
        expected_remove_command = "rm -f " + " ".join(cleaner.shell_quote(path) for path in phone_paths)
        self.assertTrue(deleted)
        self.assertIsNone(error)
        self.assertEqual(
            run.call_args_list,
            [
                call("adb", ["shell", expected_media_command], device_id="device-123"),
                call("adb", ["shell", expected_remove_command], device_id="device-123"),
            ],
        )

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

    def test_check_device_retries_after_no_device_is_detected(self):
        devices_output = "List of devices attached\nphone-123\tdevice\n"
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(
                    cleaner,
                    "run_adb",
                    side_effect=[
                        completed(),
                        completed(stdout="List of devices attached\n"),
                        completed(),
                        completed(stdout=devices_output),
                    ],
                ) as run,
                patch("builtins.input", return_value="r"),
            ):
                device_id = cleaner.check_device("adb")

        self.assertEqual(device_id, "phone-123")
        self.assertEqual(run.call_args_list[0].args[1], ["start-server"])
        self.assertEqual(run.call_args_list[2].args[1], ["start-server"])

    def test_check_device_can_exit_without_scanning_when_no_device_is_detected(self):
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(
                    cleaner,
                    "run_adb",
                    side_effect=[
                        completed(),
                        completed(stdout="List of devices attached\n"),
                    ],
                ),
                patch("builtins.input", return_value="q"),
            ):
                device_id = cleaner.check_device("adb")

        self.assertIsNone(device_id)

    def test_device_is_connected_matches_selected_serial(self):
        devices_output = "List of devices attached\nfirst\tdevice\nsecond\toffline\n"
        with patch.object(cleaner, "run_adb", return_value=completed(stdout=devices_output)):
            self.assertTrue(cleaner.device_is_connected("adb", "first"))
            self.assertFalse(cleaner.device_is_connected("adb", "second"))

    def test_wait_for_device_rechecks_after_user_reconnects(self):
        devices_output = "List of devices attached\nphone-123\tdevice\n"
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(
                    cleaner,
                    "run_adb",
                    side_effect=[
                        completed(stdout="List of devices attached\n"),
                        completed(stdout=devices_output),
                    ],
                ),
                patch("builtins.input", return_value="r"),
            ):
                self.assertTrue(cleaner.wait_for_device("adb", "phone-123"))

    def test_delete_phone_images_retries_after_reconnection(self):
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(cleaner, "device_is_connected", side_effect=[True, False, True, True]),
                patch.object(cleaner, "delete_phone_image_batch", return_value=(False, "batch failed")),
                patch.object(
                    cleaner,
                    "delete_phone_image",
                    side_effect=[(False, "device offline"), (True, None)],
                ) as delete_image,
                patch("builtins.input", side_effect=["r", "r"]),
            ):
                result = cleaner.delete_phone_images(
                    "adb",
                    "phone-123",
                    ["/sdcard/Pictures/image.jpg"],
                )

        self.assertEqual(result, (1, [], False))
        self.assertEqual(delete_image.call_count, 2)

    def test_delete_phone_images_uses_small_batches_when_available(self):
        phone_paths = [f"/sdcard/Pictures/{index}.jpg" for index in range(26)]
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(cleaner, "device_is_connected", return_value=True),
                patch.object(
                    cleaner,
                    "delete_phone_image_batch",
                    side_effect=[(True, None), (True, None)],
                ) as delete_batch,
                patch.object(cleaner, "delete_phone_image") as delete_image,
            ):
                result = cleaner.delete_phone_images("adb", "phone-123", phone_paths)

        self.assertEqual(result, (26, [], False))
        self.assertEqual([len(call.args[2]) for call in delete_batch.call_args_list], [25, 1])
        delete_image.assert_not_called()

    def test_delete_phone_images_can_cancel_before_deleting_when_disconnected(self):
        with redirect_stdout(io.StringIO()):
            with (
                patch.object(cleaner, "device_is_connected", return_value=False),
                patch.object(cleaner, "delete_phone_image_batch") as delete_batch,
                patch.object(cleaner, "delete_phone_image") as delete_image,
                patch("builtins.input", return_value="q"),
            ):
                result = cleaner.delete_phone_images(
                    "adb",
                    "phone-123",
                    ["/sdcard/Pictures/image.jpg"],
                )

        self.assertEqual(result, (0, [], True))
        delete_batch.assert_not_called()
        delete_image.assert_not_called()


if __name__ == "__main__":
    unittest.main()
