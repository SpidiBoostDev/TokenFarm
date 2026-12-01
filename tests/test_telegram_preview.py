from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import telegram_test


class Preview(unittest.TestCase):
    def test_explicit_choice_or_close(self):
        for event in ("/token", "/test", None):
            with self.subTest(event=event), patch.object(telegram_test, "choose_event", return_value=event), patch.object(telegram_test, "messagebox") as box:
                notifier = Mock()
                telegram_test.run_test(notifier, None)
                if event is None:
                    notifier.send.assert_not_called()
                    box.showinfo.assert_not_called()
                else:
                    notifier.send.assert_called_once_with(event)
                    box.showinfo.assert_called_once()
                notifier.queue.assert_not_called()

    def test_failed_delivery_reports_error(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(telegram_test, "choose_event", return_value="/token"), patch.object(telegram_test, "messagebox") as box:
            notifier = Mock()
            notifier.send.side_effect = ValueError("HTTP 403")
            log = Path(tmp, "log")
            telegram_test.run_test(notifier, log)
            self.assertIn("HTTP 403", log.read_text(encoding="utf-8"))
            box.showerror.assert_called_once()
            box.showinfo.assert_not_called()
