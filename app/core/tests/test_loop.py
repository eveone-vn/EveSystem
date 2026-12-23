import logging
import os
import signal
import tempfile
from datetime import timedelta
from pathlib import Path

from django.test import SimpleTestCase

from core.loop import run_forever


class LoopTests(SimpleTestCase):
    def setUp(self):
        for number in (signal.SIGTERM, signal.SIGINT):
            self.addCleanup(signal.signal, number, signal.getsignal(number))
        self.heartbeat = Path(tempfile.mkdtemp()) / "nhip"

    def test_failed_turn_is_retried_and_does_not_count_as_alive(self):
        alive = []

        def tick():
            alive.append(self.heartbeat.exists())
            if len(alive) == 1:
                raise ValueError("lỗi thử")
            if len(alive) == 3:
                os.kill(os.getpid(), signal.SIGTERM)

        with self.assertLogs("eve.loop", logging.INFO) as logs:
            run_forever("Thử", tick, timedelta(0), self.heartbeat)
        self.assertEqual(alive, [False, False, True])
        self.assertIn("lỗi thử", "\n".join(logs.output))
