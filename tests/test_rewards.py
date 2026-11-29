"""Offline checks for reward recognition and the transitions back to the lobby."""
from pathlib import Path
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from reward_screen import RewardAction, RewardReader, button_boxes


def screen(title="ITEMS ACQUIRED", verb="CLAIM ALL", size=(1280, 720), other="EQUIP"):
    w, h = size
    image = Image.new("L", size, 73)
    draw = ImageDraw.Draw(image)
    font = ROOT / "fonts" / "Inter-Bold.otf"
    draw.text((w*.035, h*.28), title, fill=248, font=ImageFont.truetype(str(font), round(h*.045)))
    for x, label in ((.28, other), (.51, verb)):
        rect = (int(w*x), int(h*.88), int(w*(x+.20)), int(h*.95))
        draw.rounded_rectangle(rect, radius=round(h*.014), fill=222)
        draw.text(((rect[0]+rect[2])//2, (rect[1]+rect[3])//2), label, anchor="mm",
                  fill=12, font=ImageFont.truetype(str(font), round(h*.027)))
    return np.array(image)


class RewardRecognition(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reader = RewardReader(ROOT / "tessdata")

    @classmethod
    def tearDownClass(cls):
        cls.reader.close()

    def scan(self, frame):
        return self.reader.read_dialog(frame, button_boxes(frame))

    def test_single_multi_and_next_in_both_languages(self):
        for title, label, expected in (
            ("ITEM ACQUIRED", "CLAIM", "claim"), ("ITEMS ACQUIRED", "CLAIM ALL", "claim all"),
            ("ПРЕДМЕТ ПОЛУЧЕН", "ЗАБРАТЬ", "забрать"),
            ("ПОЛУЧЕНЫ ПРЕДМЕТЫ", "ЗАБРАТЬ ВСЁ", "забрать все"),
            ("ПРЕДМЕТЫ ПОЛУЧЕНЫ", "ПОЛУЧИТЬ", "получить"),
            ("ITEMS ACQUIRED", "NEXT", "next"), ("НАГРАДА ПОЛУЧЕНА", "ДАЛЕЕ", "далее"),
        ):
            for size in ((1280, 720), (1920, 1080), (2560, 1440)):
                with self.subTest(label=label, size=size):
                    present, action = self.scan(screen(title, label, size))
                    self.assertTrue(present)
                    self.assertIsNotNone(action)
                    self.assertEqual(action.label, expected)
                    x, y, w, h = action.box
                    self.assertAlmostEqual((x+w/2)/size[0], .61, delta=.013)
                    self.assertAlmostEqual((y+h/2)/size[1], .915, delta=.013)

    def test_shop_lobby_and_unsupported_labels(self):
        for title in ("ITEM SHOP", "BATTLE PASS", "PLAY", "МАГАЗИН ПРЕДМЕТОВ"):
            self.assertEqual(self.scan(screen(title)), (False, None))
        for verb in ("BUY", "PURCHASE", "BUY CLAIM", "EQUIP", "КУПИТЬ", "В ШКАФЧИК"):
            self.assertEqual(self.scan(screen(verb=verb)), (True, None))
        self.assertEqual(self.scan(np.zeros((720, 1280), np.uint8)), (False, None))

    def test_claim_wins_over_next_and_recheck_requires_same_button(self):
        _, action = self.scan(screen(verb="NEXT", other="CLAIM ALL"))
        self.assertEqual(action.label, "claim all")
        self.assertTrue(action.agrees(action))
        self.assertFalse(action.agrees(None))
        self.assertFalse(action.agrees(RewardAction("next", action.box)))
        self.assertFalse(action.agrees(RewardAction(action.label, (15, 10, 250, 44))))


class RewardFlow(unittest.TestCase):
    def setUp(self):
        import threading
        from types import SimpleNamespace
        from unittest.mock import Mock
        import fortnite_farm as ff

        self.ff = ff
        self.engine = ff.Engine.__new__(ff.Engine)
        e = self.engine
        e._next_reward_scan = 0
        e.lock = threading.RLock()
        e.stop = threading.Event()
        e.stop.wait = lambda seconds: e.stop.is_set()
        e.monitor = {"left": -1350, "top": 42, "width": 1280, "height": 720}
        self.target = (133, e.monitor.copy())
        e._reward_target = Mock(return_value=self.target)
        e.app = SimpleNamespace(emit=Mock())
        e.enter_busy, e.exit_busy, e.release_all = Mock(), Mock(), Mock()
        e._reward_reader = RewardReader(ROOT / "tessdata")

    def tearDown(self):
        self.engine._reward_reader.close()

    def test_two_pages_then_lobby_and_offset(self):
        from unittest.mock import Mock, patch
        e = self.engine
        a, b, lobby = screen(verb="NEXT"), screen(), screen(title="PLAY", verb="PLAY")
        e.frame = Mock(side_effect=[a, b, b, lobby, lobby])
        with patch.object(self.ff, "set_cursor_pos") as pos, patch.object(self.ff, "send_mouse_button") as send:
            self.assertTrue(e.handle_reward(a))
            self.assertEqual([call.args[0] for call in send.call_args_list], [True, False, True, False])
            for call in pos.call_args_list:
                self.assertAlmostEqual(call.args[0], -1350+.61*1280, delta=8)
                self.assertAlmostEqual(call.args[1], 42+.915*720, delta=7)
        self.assertFalse(e.stop.is_set())
        e.enter_busy.assert_called_once()
        e.exit_busy.assert_called_once()

    def test_disappearing_button_focus_loss_and_stop_do_not_click(self):
        from unittest.mock import Mock, patch
        e = self.engine
        a, other = screen(), screen(title="ITEM SHOP")
        for mode in ("disappears", "loses_focus", "stopped", "other_window"):
            with self.subTest(mode=mode), patch.object(self.ff, "send_mouse_button") as send:
                e.stop.clear()
                e._next_reward_scan = 0
                e.frame = Mock(return_value=other if mode == "disappears" else a)
                e._reward_target = Mock(return_value=self.target)
                if mode == "loses_focus":
                    e._reward_target.side_effect = [self.target, self.target, (None, None)]
                if mode == "other_window":
                    e._reward_target.return_value = (None, None)
                if mode == "stopped":
                    e.stop.set()
                e.handle_reward(a)
                send.assert_not_called()

    def test_stuck_reward_stops_after_three_attempts(self):
        from unittest.mock import Mock, patch
        e = self.engine
        a = screen()
        e.frame = Mock(return_value=a)
        with patch.object(self.ff, "set_cursor_pos"), patch.object(self.ff, "send_mouse_button") as send:
            self.assertTrue(e.handle_reward(a))
            self.assertEqual(send.call_count, 6)
        self.assertTrue(e.stop.is_set())
        e.app.emit.assert_called_with("log", {"key": "log_reward_stuck"})

    def test_both_entry_points_check_an_obscured_play_button(self):
        from unittest.mock import Mock
        e = self.engine
        e.frame = Mock(return_value=screen())
        e.check_target_window_active = Mock(return_value=True)
        e.matcher = Mock()
        def consume(_frame):
            e.stop.set()
            return True
        e.handle_reward = Mock(side_effect=consume)
        e._last_button_click_ts = {}
        e.lobby_check_interval_range = (600, 900)
        for mode in (1, 2):
            e.stop.clear()
            getattr(e, f"method{mode}")()
            self.assertTrue(e.stop.is_set())
        self.assertEqual(e.handle_reward.call_count, 2)
        e.matcher.find.assert_not_called()


class WindowAndVisionRegressions(unittest.TestCase):
    def test_browser_tabs_and_other_unreal_games_are_excluded(self):
        import fortnite_farm as ff
        from unittest.mock import patch
        for title, class_name, expected in (("Fortnite", "UnrealWindow", 123),
                                             ("Fortnite - Chromium", "Chrome_WidgetWin_1", None),
                                             ("Unreal Editor", "UnrealWindow", None)):
            with self.subTest(title=title), patch.object(ff.user32, "GetForegroundWindow", return_value=123), \
                 patch.object(ff.user32, "IsIconic", return_value=0), \
                 patch.object(ff.user32, "GetWindowTextLengthW", return_value=len(title)), \
                 patch.object(ff.user32, "GetWindowTextW", side_effect=lambda h,b,n: setattr(b,"value",title) or len(title)), \
                 patch.object(ff.user32, "GetClassNameW", side_effect=lambda h,b,n: setattr(b,"value",class_name) or len(class_name)):
                self.assertEqual(ff.active_fortnite_hwnd(), expected)

    def test_secondary_capture_keeps_primary_color_frame(self):
        from unittest.mock import Mock
        import fortnite_farm as ff
        e = ff.Engine.__new__(ff.Engine)
        e.cap = Mock()
        e.current_monitor = Mock(return_value={"left": 0, "top": 0, "width": 80, "height": 55})
        e.cap.grab.return_value = np.full((55, 80, 4), 173, np.uint8)
        primary = e.frame()
        other = Mock()
        other.grab.return_value = np.zeros((55, 80, 4), np.uint8)
        e.frame(other)
        self.assertIs(e._last_frame_pair[0], primary)
        self.assertTrue((e._last_frame_pair[1] == 173).all())
