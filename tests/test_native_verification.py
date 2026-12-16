from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools import verify_native_target


class NativeStartupTests(unittest.TestCase):
    def launch(self, startup_log: str, teardown_log: str = "", returncode: int | None = None) -> dict:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            process = mock.Mock()
            process.poll.return_value = returncode
            output_stream = None

            def start(*args, **kwargs):
                nonlocal output_stream
                output_stream = kwargs["stdout"]
                output_stream.write(startup_log.encode("utf-8"))
                output_stream.flush()
                return process

            def stop(stopped_process):
                self.assertIs(stopped_process, process)
                output_stream.write(teardown_log.encode("utf-8"))
                output_stream.flush()

            with (
                mock.patch.object(verify_native_target, "app_executable", return_value=directory / "app"),
                mock.patch.object(verify_native_target.subprocess, "Popen", side_effect=start),
                mock.patch.object(verify_native_target.time, "monotonic", side_effect=[0, 15, 15]),
                mock.patch.object(verify_native_target, "stop_tree", side_effect=stop) as stopped,
            ):
                try:
                    return verify_native_target.launch_check(directory / "resources", directory, "localized")
                finally:
                    stopped.assert_called_once_with(process)

    def test_shutdown_fatal_does_not_fail_successful_startup(self) -> None:
        startup = "App ready time: 300ms\nRenderer ready time: 500ms\n"
        teardown = "FATAL:gpu_data_manager_impl_private.cc GPU process isn't usable. Goodbye.\n"
        result = self.launch(startup, teardown)
        self.assertTrue(result["remained_running"])
        self.assertEqual(result["log_tail"], startup)
        self.assertEqual(result["teardown_log_tail"], teardown)
        self.assertEqual(result["running_after_seconds"], 15)

    def test_startup_fatal_still_fails_even_if_process_remains_alive(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "native startup reported a fatal error"):
            self.launch("FATAL: failed before shutdown\n", "Normal shutdown\n")

    def test_early_exit_still_fails_without_fatal_log(self) -> None:
        with self.assertRaisesRegex(RuntimeError, "app exited before native startup check completed"):
            self.launch("App stopped unexpectedly\n", returncode=7)


if __name__ == "__main__":
    unittest.main()
