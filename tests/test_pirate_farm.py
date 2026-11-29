# -*- coding: utf-8 -*-
"""Comprehensive unit, regression, OpenCV template, Win32 struct, and headless UI tests for Pirate Token Farm."""

import ctypes
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch

import cv2
import mss
import numpy as np

os.environ["PIRATE_HEADLESS"] = "1"
ROOT = Path(__file__).resolve().parent.parent
ART = Path(tempfile.gettempdir()) / "pirate_token_farm_test_art"
ART.mkdir(parents=True, exist_ok=True)
sys.path.insert(0, str(ROOT))

import tkinter as tk
import fortnite_farm as ff


class TestWin32AndInputSafety(unittest.TestCase):
    def test_input_struct_size_and_ctypes_prototypes(self):
        expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
        self.assertEqual(ctypes.sizeof(ff.INPUT), expected)
        self.assertIsNotNone(ff.user32.GetForegroundWindow.restype)
        self.assertIsNotNone(ff.user32.IsIconic.argtypes)
        self.assertEqual(ff.user32.SendInput.restype, ctypes.wintypes.UINT)

    def test_extended_key_flag_on_arrows_and_scan_code_on_wasd(self):
        sent_inputs = []

        def fake_send(count, p_inputs, cb_size):
            inp = ctypes.cast(p_inputs, ctypes.POINTER(ff.INPUT)).contents
            sent_inputs.append((inp.type, inp.ii.ki.wScan, inp.ii.ki.dwFlags))
            return 1

        with patch.object(ff.user32, "SendInput", side_effect=fake_send):
            ff.send_key_hw("w", True)
            ff.send_key_hw("right", True)
            ff.send_key_hw("right", False)

        self.assertEqual(len(sent_inputs), 3)
        self.assertEqual(sent_inputs[0][1], 0x11)
        self.assertEqual(sent_inputs[0][2] & ff.KEYEVENTF_EXTENDEDKEY, 0)
        self.assertTrue(sent_inputs[1][2] & ff.KEYEVENTF_EXTENDEDKEY)
        self.assertTrue(sent_inputs[2][2] & ff.KEYEVENTF_EXTENDEDKEY)
        self.assertTrue(sent_inputs[2][2] & ff.KEYEVENTF_KEYUP)

    def test_send_mouse_button_left_and_right_flags(self):
        mouse_flags = []

        def fake_send(count, p_inputs, cb_size):
            inp = ctypes.cast(p_inputs, ctypes.POINTER(ff.INPUT)).contents
            mouse_flags.append((inp.type, inp.ii.mi.dwFlags))
            return 1

        with patch.object(ff.user32, "SendInput", side_effect=fake_send):
            ff.send_mouse_button(True)
            ff.send_mouse_button(False, "left")
            ff.send_mouse_button(True, "right")
            ff.send_mouse_button(False, "right")

        self.assertEqual(mouse_flags, [
            (ff.INPUT_MOUSE, ff.MOUSEEVENTF_LEFTDOWN),
            (ff.INPUT_MOUSE, ff.MOUSEEVENTF_LEFTUP),
            (ff.INPUT_MOUSE, ff.MOUSEEVENTF_RIGHTDOWN),
            (ff.INPUT_MOUSE, ff.MOUSEEVENTF_RIGHTUP),
        ])

    def test_active_fortnite_hwnd_excludes_self_and_minimized(self):
        with patch.object(ff.user32, "GetForegroundWindow", return_value=12345), \
             patch.object(ff.user32, "IsIconic", return_value=0), \
             patch.object(ff.user32, "GetWindowTextLengthW", return_value=17), \
             patch.object(ff.user32, "GetWindowTextW", side_effect=lambda h, b, n: setattr(b, "value", "Pirate Token Farm") or 17):
            self.assertIsNone(ff.active_fortnite_hwnd(allow_any_window=False))
            self.assertIsNone(ff.active_fortnite_hwnd(allow_any_window=True))

        with patch.object(ff.user32, "GetForegroundWindow", return_value=12345), \
             patch.object(ff.user32, "IsIconic", return_value=1):
            self.assertIsNone(ff.active_fortnite_hwnd(allow_any_window=False))

        with patch.object(ff.user32, "GetForegroundWindow", return_value=55555), \
             patch.object(ff.user32, "GetClassNameW", side_effect=lambda h, b, n: setattr(b, "value", "UnrealWindow") or 12), \
             patch.object(ff.user32, "IsIconic", return_value=0), \
             patch.object(ff.user32, "GetWindowTextLengthW", return_value=8), \
             patch.object(ff.user32, "GetWindowTextW", side_effect=lambda h, b, n: setattr(b, "value", "Fortnite") or 8):
            self.assertEqual(ff.active_fortnite_hwnd(allow_any_window=False), 55555)


class TestMatcherTemplates(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matcher = ff.Matcher()

    def test_all_five_templates_loaded_and_match_exact_crops(self):
        expected = {
            "play_again",
            "play_button",
            "menu_button",
            "return_lobby",
            "connecting",
            "mode_squad_fill",
            "mode_solo",
            "esc_gotovo",
            "play_again_en",
            "play_button_en",
            "return_lobby_en",
            "connecting_en",
            "mode_squad_fill_en",
            "mode_fill_en",
            "mode_solo_en",
            "esc_done_en",
        }
        self.assertEqual(set(self.matcher.data.keys()), expected)
        for name in expected:
            tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / f"{name}.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            canvas = np.full((tpl.shape[0] + 120, tpl.shape[1] + 160), 32, dtype=np.uint8)
            canvas[60:60 + tpl.shape[0], 80:80 + tpl.shape[1]] = tpl
            score, box = self.matcher.find(canvas, name)
            self.assertIsNotNone(box, f"{name} failed to match own template")
            self.assertGreaterEqual(score, 0.88, f"{name} score too low: {score}")

    def test_connecting_halo_rejects_flat_screens_and_accepts_seasonal_backgrounds(self):
        tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "connecting.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        fg = tpl > 195
        h, w = tpl.shape

        for flat_val in (0, 128, 255):
            flat = np.full((h + 120, w + 160), flat_val, dtype=np.uint8)
            score, box = self.matcher.find(flat, "connecting")
            self.assertIsNone(box, f"False positive on flat={flat_val} (score={score})")
            self.assertLess(score, 0.25)

        for bg_mode in ("dark", "blue_tint", "noisy"):
            canvas = np.full((h + 120, w + 160), 18 if bg_mode == "dark" else 95, dtype=np.uint8)
            if bg_mode == "noisy":
                rng = np.random.default_rng(7)
                canvas = rng.integers(35, 110, size=canvas.shape, dtype=np.uint8)
            patch_roi = canvas[60:60 + h, 80:80 + w]
            patch_roi[fg] = tpl[fg]
            score, box = self.matcher.find(canvas, "connecting")
            self.assertIsNotNone(box, f"Missed connecting badge on {bg_mode} (score={score})")
            self.assertGreaterEqual(score, 0.90)


class TestAppAndUI(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_cfg_path = ff.CONFIG
        self.tmp_cfg = Path(self.tmpdir.name) / "settings.json"
        ff.CONFIG = self.tmp_cfg
        self.root = tk.Tk()
        self.app = ff.App(self.root)

    def tearDown(self):
        try:
            self.root.destroy()
        except Exception:
            pass
        ff.CONFIG = self.orig_cfg_path
        self.tmpdir.cleanup()

    def test_legacy_no_method_migration_and_atomic_save(self):
        self.tmp_cfg.write_text(json.dumps({"no_method": True, "method": 2, "min": 5, "max": 9, "turn_px": 3100}), encoding="utf-8")
        self.app._load()
        self.assertEqual(self.app.live("method"), 0)
        self.assertEqual(self.app.live("min"), 5)
        self.assertEqual(self.app.live("max"), 9)
        self.assertEqual(self.app.live("turn_px"), 3100)

        self.app.set_cfg("turn_px", 2600)
        self.app.save()
        self.assertTrue(self.tmp_cfg.exists())
        self.assertFalse(self.tmp_cfg.with_suffix(".tmp").exists())
        loaded = json.loads(self.tmp_cfg.read_text(encoding="utf-8"))
        self.assertEqual(loaded["turn_px"], 2600)

    def test_undo_clear_on_flip_and_bump_turn_and_reset_undo(self):
        self.app.set_cfg("min", 13)
        self.app.set_cfg("max", 14)
        self.app.set_cfg("turn_px", 2400)
        self.app.reset_all()
        self.assertIsNotNone(self.app.undo_snap)
        self.assertEqual(self.app.live("min"), ff.DEFAULTS["min"])
        self.app.undo_reset()
        self.assertIsNone(self.app.undo_snap)
        self.assertEqual(self.app.live("min"), 13)
        self.assertEqual(self.app.live("turn_px"), 2400)

        # Undo cleared on flip("safe") & bump_turn() triggers clean rebuild
        self.app.reset_all()
        self.assertIsNotNone(self.app.undo_snap)
        self.app.flip("safe")
        self.assertIsNone(self.app.undo_snap)
        self.app.reset_all()
        self.app.bump_turn(100)
        self.assertIsNone(self.app.undo_snap)
        self.assertEqual(self.app.live("turn_px"), ff.DEFAULTS["turn_px"] + 100)

    def test_layout_independent_hotkey_capture_cyrillic_and_reserved(self):
        self.app.begin_capture("start")
        # Cyrillic_el ('л') on VK 0x4B ('K') -> must resolve to 'k', NOT 'cyrillic_el'
        ev_ru_k = types.SimpleNamespace(keysym="Cyrillic_el", keycode=0x4B, char="")
        self.app.on_key(ev_ru_k)
        self.assertIsNone(self.app.capturing)
        self.assertEqual(self.app.live("start_key"), "k")

        # Reserved physical key under Cyrillic layout ('Cyrillic_ef' on VK 0x41 = 'A') -> rejected cleanly
        self.app.begin_capture("start")
        ev_ru_a = types.SimpleNamespace(keysym="Cyrillic_ef", keycode=0x41, char="")
        self.app.on_key(ev_ru_a)
        self.assertIsNone(self.app.capturing)
        self.assertEqual(self.app.live("start_key"), "k")

        # Reserved key ('w') -> rejected cleanly
        self.app.begin_capture("start")
        ev_w = types.SimpleNamespace(keysym="w", keycode=0x57, char="w")
        self.app.on_key(ev_w)
        self.assertIsNone(self.app.capturing)
        self.assertEqual(self.app.live("start_key"), "k")

        # Escape cancels without overwriting
        self.app.begin_capture("start")
        ev_esc = types.SimpleNamespace(keysym="Escape", keycode=0x1B, char="")
        self.app.on_key(ev_esc)
        self.assertIsNone(self.app.capturing)
        self.assertEqual(self.app.live("start_key"), "k")

    def test_render_expanded_undo_running_and_en_previews(self):
        # 1. Clean default RU main screen preview
        self.app.set_lang("ru")
        self.app.set_cfg("method", 1)
        self.app.set_cfg("min", 13)
        self.app.set_cfg("max", 14)
        self.app.set_cfg("safe", True)
        self.app.set_cfg("immediate", True)
        self.app.set_cfg("human", True)
        self.app.set_cfg("space", True)
        self.app.params_open = False
        self.app.running = False
        self.app.state = "ready"
        self.app.undo_snap = None
        self.app.detail_ref = {"key": "dt_idle"}
        self.app.page = "main"
        self.app.rebuild_ui(snap=True)
        self.assertEqual([t for t in self.app.cv.find_all() if self.app.cv.type(t) == "text"], [])
        img_main = self.app.render_headless_preview()
        self.assertIsNotNone(img_main)
        out_main = ART / "pirate_app_main.png"
        img_main.save(out_main)
        self.assertTrue(out_main.exists())

        # 2. Settings screen (RU)
        self.app.page = "set"
        self.app.rebuild_ui(snap=True)
        self.assertEqual([t for t in self.app.cv.find_all() if self.app.cv.type(t) == "text"], [])
        img_set = self.app.render_headless_preview()
        self.assertIsNotNone(img_set)
        out_set = ART / "pirate_app_set.png"
        img_set.save(out_set)
        self.assertTrue(out_set.exists())

        # 3. Expanded parameters + Undo + Running preview
        self.app.page = "main"
        self.app.reset_all()  # shows Undo banner
        self.app.set_cfg("method", 2)
        self.app.set_cfg("min", 13)
        self.app.set_cfg("max", 14)
        self.app.params_open = True
        self.app.state = "running"
        self.app.running = True
        self.app.detail_ref = {"key": "dt_waiting", "m": 11}
        self.app.rebuild_ui(snap=True)
        img_exp = self.app.render_headless_preview()
        self.assertIsNotNone(img_exp)
        out_exp = ART / "pirate_app_expanded_running.png"
        img_exp.save(out_exp)
        self.assertTrue(out_exp.exists())

        # 4. English main screen preview
        self.app.running = False
        self.app.state = "ready"
        self.app.undo_snap = None
        self.app.params_open = False
        self.app.set_cfg("method", 1)
        self.app.detail_ref = {"key": "dt_idle"}
        self.app.set_lang("en")
        self.app.log.clear()
        self.app.add_log(self.app.tr("log_ready") + " · " + (self.app.tr("admin_ok") if ff.is_admin() else self.app.tr("admin_no")))
        self.app._stop_all_anims(snap=True)
        self.app.refresh_dynamic_items()
        img_en = self.app.render_headless_preview()
        self.assertIsNotNone(img_en)
        out_en = ART / "pirate_app_en.png"
        img_en.save(out_en)
        self.assertTrue(out_en.exists())

    def test_localization_parity_and_placeholders(self):
        ru_keys = set(ff.TEXT["ru"].keys())
        en_keys = set(ff.TEXT["en"].keys())
        self.assertEqual(ru_keys, en_keys)
        for k in ru_keys:
            ru_val = ff.TEXT["ru"][k]
            en_val = ff.TEXT["en"][k]
            self.assertTrue(ru_val and en_val, f"Empty string for key {k}")
            self.assertNotIn("слаб", ru_val.lower(), f"Unexpected legacy phrase in ru[{k}]")
            self.assertNotIn("casual", en_val.lower(), f"Unexpected legacy phrase in en[{k}]")
            if "{m}" in ru_val or "{m}" in en_val:
                self.assertEqual(ru_val.format(m=5)[:0], "")
                self.assertEqual(en_val.format(m=5)[:0], "")
            if "{keys}" in ru_val or "{keys}" in en_val:
                self.assertEqual(ru_val.format(keys="W+A")[:0], "")
                self.assertEqual(en_val.format(keys="W+A")[:0], "")
        self.assertEqual(ff.TEXT["ru"]["human_title"], "Анти-АФК")
        self.assertEqual(ff.TEXT["en"]["human_title"], "Anti-AFK")

    def test_saved_anim_setting_preserved_when_system_reduced_motion_enabled(self):
        self.tmp_cfg.write_text(json.dumps({"anim": True}), encoding="utf-8")
        r1 = tk.Toplevel(self.root)
        r1.withdraw()
        try:
            with patch.object(ff, "HEADLESS", False), \
                 patch.object(ff, "system_reduced_motion", return_value=True), \
                 patch.object(ff.App, "place_window"), \
                 patch.object(ff.App, "dark_titlebar"), \
                 patch.object(ff.App, "bind_hotkeys"):
                a1 = ff.App(r1)
                self.assertTrue(a1.live("anim"))
                a1.close()
        finally:
            try:
                r1.destroy()
            except Exception:
                pass

        self.tmp_cfg.unlink()
        r2 = tk.Toplevel(self.root)
        r2.withdraw()
        try:
            with patch.object(ff, "HEADLESS", False), \
                 patch.object(ff, "system_reduced_motion", return_value=True), \
                 patch.object(ff.App, "place_window"), \
                 patch.object(ff.App, "dark_titlebar"), \
                 patch.object(ff.App, "bind_hotkeys"):
                a2 = ff.App(r2)
                self.assertFalse(a2.live("anim"))
                a2.close()
        finally:
            try:
                r2.destroy()
            except Exception:
                pass

    def _drive_anims(self, fake_clock: list[float], t_start: float) -> tuple[bool, bool]:
        saw_mid = False
        fake_clock[0] = t_start + 0.08
        self.app._step_anims()
        if self.app.anim_jobs:
            saw_mid = True
        fake_clock[0] = t_start + 0.30
        self.app._step_anims()
        return saw_mid, (not self.app.anim_running and len(self.app.anim_jobs) == 0)

    def test_all_switches_including_swing_walk_safe_animate_and_idle_cleanly(self):
        self.app.params_open = True
        self.app.rebuild_ui(snap=True)
        clock = [500.0]
        with patch.object(ff.time, "monotonic", side_effect=lambda: clock[0]):
            for skey in ("immediate", "human", "swing", "space", "walk", "safe"):
                clock[0] += 1.0
                before_on = bool(self.app.live(skey))
                sw_tuple_id = id(self.app._switch_items[skey])
                self.app.flip(skey)
                self.assertIn(f"sw:{skey}", self.app.anim_jobs, f"Missing switch anim for {skey}")
                self.assertEqual(id(self.app._switch_items[skey]), sw_tuple_id, f"Unexpected rebuild on flip({skey})")
                if skey in ("swing", "walk"):
                    sub_k = "pickaxe" if skey == "swing" else "pace"
                    self.assertIn(f"sub:{sub_k}", self.app.anim_jobs, f"Missing inline scrim fade for {skey}")
                saw_mid, settled = self._drive_anims(clock, clock[0])
                self.assertTrue(saw_mid, f"Midpoint never observed for {skey}")
                self.assertTrue(settled, f"Anim did not return to idle for {skey}")
                self.assertFalse(self.app._timer_1ms)
                _, thm_id_after, tx_off, tx_on = self.app._switch_items[skey]
                expected_x = tx_on if (not before_on) else tx_off
                actual_x_dp = self.app.cv.coords(thm_id_after)[0] / self.app.S
                self.assertAlmostEqual(actual_x_dp, expected_x, delta=1.5)
                if skey in ("swing", "walk"):
                    sub_k = "pickaxe" if skey == "swing" else "pace"
                    sid, _ = self.app._sub_scrims[sub_k]
                    self.assertEqual(self.app.cv.itemcget(sid, "state"), "hidden" if self.app.live(skey) else "normal")
                    clock[0] += 1.0
                    self.app.flip(skey)
                    self.assertIn(f"sw:{skey}", self.app.anim_jobs)
                    self.assertIn(f"sub:{sub_k}", self.app.anim_jobs)
                    saw_mid2, settled2 = self._drive_anims(clock, clock[0])
                    self.assertTrue(saw_mid2 and settled2)
                    sid2, _ = self.app._sub_scrims[sub_k]
                    self.assertEqual(self.app.cv.itemcget(sid2, "state"), "hidden" if self.app.live(skey) else "normal")

    def test_page_method_lang_chip_params_and_hover_animations_land_cleanly(self):
        clock = [800.0]
        with patch.object(ff.time, "monotonic", side_effect=lambda: clock[0]):
            # Params accordion open & close
            self.app.toggle_params()
            self.assertIn("grp:ui_bot", self.app.anim_jobs)
            self.assertIn("grp:ui_mid", self.app.anim_jobs)
            mid1, done1 = self._drive_anims(clock, clock[0])
            self.assertTrue(mid1 and done1)

            clock[0] += 1.0
            self.app.toggle_params()
            self.assertIn("grp:ui_bot", self.app.anim_jobs)
            mid2, done2 = self._drive_anims(clock, clock[0])
            self.assertTrue(mid2 and done2)
            self.assertEqual(len(self.app.cv.find_withtag("ui_mid")), 0)

            # Method switch without full rebuild
            clock[0] += 1.0
            sw_dict_id = id(self.app._switch_items["human"])
            self.app.select_method(2)
            self.assertEqual(id(self.app._switch_items["human"]), sw_dict_id)
            self.assertIn("rad:1", self.app.anim_jobs)
            self.assertIn("rad:2", self.app.anim_jobs)
            self.assertIn("item_y:method_act", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))

            # Language switch (RU -> EN) crossfades body smoothly without vertical jump
            clock[0] += 1.0
            self.app.set_lang("en")
            self.assertIn("item_x:seg_thumb", self.app.anim_jobs)
            self.assertIn("fade:lang", self.app.anim_jobs)
            self.assertNotIn("grp:ui_body", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))
            self.assertEqual(len(self.app.cv.find_withtag("ui_trans")), 0)

            # Page switch (Main -> Settings -> Main)
            clock[0] += 1.0
            self.app.toggle_page()
            self.assertEqual(self.app.page, "set")
            self.assertIn("grp:ui_body", self.app.anim_jobs)
            self.assertIn("fade:page", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))
            self.assertEqual(len(self.app.cv.find_withtag("ui_trans")), 0)

            # Toggle any_win on Settings
            clock[0] += 1.0
            self.app.flip("any_win")
            self.assertIn("sw:any_win", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))

            clock[0] += 1.0
            self.app.toggle_page()
            self.assertEqual(self.app.page, "main")
            self.assertIn("grp:ui_body", self.app.anim_jobs)
            self.assertIn("fade:page", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))
            self.assertEqual(len(self.app.cv.find_withtag("ui_trans")), 0)

            # Chip pair without rebuild
            clock[0] += 1.0
            self.app.set_bool("mouse", True)
            self.assertIn("chip:lmb_swing", self.app.anim_jobs)
            self.assertIn("chip:lmb_hold", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))

            # Hover glow fade-in and fade-out
            r_nav = next(r for r in self.app.regions if r[0] == "nav_set")
            cx = int(round((r_nav[1] + r_nav[3]) * 0.5 * self.app.S))
            cy = int(round((r_nav[2] + r_nav[4]) * 0.5 * self.app.S))
            clock[0] += 1.0
            self.app.on_move(types.SimpleNamespace(x=cx, y=cy))
            self.assertIn("hov:nav_set", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))
            self.assertIn("nav_set", self.app._hover_items)

            clock[0] += 1.0
            self.app.on_leave()
            self.assertIn("hov:nav_set", self.app.anim_jobs)
            self.assertTrue(all(self._drive_anims(clock, clock[0])))
            self.assertNotIn("nav_set", self.app._hover_items)

    def test_running_pulse_and_instant_cancel_when_anim_disabled(self):
        clock = [1200.0]
        with patch.object(ff.time, "monotonic", side_effect=lambda: clock[0]):
            self.app.running = True
            self.app.state = "running"
            self.app.refresh_dynamic_items()
            self.assertIn("pulse", self.app.anim_jobs)
            self.assertEqual(self.app.cv.itemcget(self.app._canvas_items["st_pulse"], "state"), "normal")

            clock[0] += 0.25
            self.app._step_anims()
            self.assertIn("pulse", self.app.anim_jobs)

            # Turn off animations mid-pulse -> stops immediately with 0% CPU
            self.app.set_bool("anim", False)
            self.assertEqual(len(self.app.anim_jobs), 0)
            self.assertFalse(self.app.anim_running)
            self.assertEqual(self.app.cv.itemcget(self.app._canvas_items["st_pulse"], "state"), "hidden")

            # Re-enable animations while running -> resumes pulse cleanly, then stops on ready
            clock[0] += 1.0
            self.app.set_bool("anim", True)
            self._drive_anims(clock, clock[0])
            self.app.refresh_dynamic_items()
            self.assertIn("pulse", self.app.anim_jobs)
            self.app.running = False
            self.app.state = "ready"
            self.app.refresh_dynamic_items()
            self.assertNotIn("pulse", self.app.anim_jobs)
            self.assertFalse(self.app.anim_running)
            self.assertEqual(self.app.cv.itemcget(self.app._canvas_items["st_pulse"], "state"), "hidden")


class TestEngineConcurrencyAndMechanics(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        self.orig_cfg = ff.CONFIG
        ff.CONFIG = Path(self.tmpdir.name) / "settings.json"
        self.root = tk.Tk()
        self.app = ff.App(self.root)
        self.cap = types.SimpleNamespace(
            monitors=[
                {"left": 0, "top": 0, "width": 1920, "height": 1080},
                {"left": 0, "top": 0, "width": 1920, "height": 1080},
            ],
            grab=lambda r: (_ for _ in ()).throw(mss.ScreenShotError("boom")),
        )
        self.engine = ff.Engine(self.app, self.cap)

    def tearDown(self):
        self.engine.stop.set()
        self.engine.release_all()
        try:
            self.root.destroy()
        except Exception:
            pass
        ff.CONFIG = self.orig_cfg
        self.tmpdir.cleanup()

    def test_frame_handles_mss_screenshot_error_gracefully(self):
        with patch.object(ff, "active_fortnite_hwnd", return_value=None):
            self.assertIsNone(self.engine.frame())

    def test_click_refuses_background_window_and_uses_monitor_coords(self):
        tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_button.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        gray = np.full((600, 800), 25, dtype=np.uint8)
        gray[100:100 + tpl.shape[0], 200:200 + tpl.shape[1]] = tpl

        with patch.object(self.engine, "is_target_focused", return_value=False), \
             patch.object(ff, "click_screen_pos") as m_click:
            ok = self.engine.click("play_button", "Play", timeout=0.25)
            self.assertFalse(ok)
            m_click.assert_not_called()

        self.engine.monitor = {"left": -1920, "top": 0, "width": 1920, "height": 1080}
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame", return_value=gray), \
             patch.object(ff, "click_screen_pos") as m_click, \
             patch.object(time, "sleep"):
            ok = self.engine.click("play_button", "Play", timeout=1.0)
            self.assertTrue(ok)
            m_click.assert_called_once()
            cx, cy = m_click.call_args[0]
            self.assertEqual(cx, -1920 + 200 + tpl.shape[1] // 2)
            self.assertEqual(cy, 0 + 100 + tpl.shape[0] // 2)

    def test_release_all_releases_all_movement_and_mouse_keys(self):
        released = []
        with patch.object(ff, "send_key_hw", side_effect=lambda k, d: released.append((k, d))), \
             patch.object(ff, "send_mouse_button", side_effect=lambda d, b="left": released.append((f"mb_{b}", d))):
            self.engine.key_down("w")
            self.engine.key_down("shift")
            self.engine.key_down("space")
            self.engine.key_down("ctrl")
            self.engine.mouse_hold_set(True)
            self.engine.rmb_hold_set(True)
            released.clear()
            self.engine.release_all()

        released_keys = {k for k, d in released if d is False}
        self.assertTrue({"w", "shift", "space", "ctrl", "mb_left", "mb_right"}.issubset(released_keys))
        self.assertEqual(len(self.engine.held_keys), 0)
        self.assertFalse(self.engine.mouse_down)
        self.assertFalse(self.engine.rmb_down)
        self.assertFalse(self.engine.w_down)

    def test_pickaxe_swing_restores_shift_sprint(self):
        events = []
        with patch.object(ff, "send_key_hw", side_effect=lambda k, d: events.append((k, d))), \
             patch.object(ff, "send_mouse_button", side_effect=lambda d, b="left": events.append((f"mb_{b}", d))), \
             patch.object(ff, "send_mouse_rel"), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "anti_sleep", return_value=True):
            self.app.set_cfg("mouse", False)
            self.engine.w_down = True
            self.engine.key_down("shift")
            events.clear()
            self.engine.do_pickaxe_swing()

        self.assertIn(("shift", False), events)
        self.assertIn(("shift", True), events)
        self.assertEqual(events[-1], ("shift", True))
        self.assertIn("shift", self.engine.held_keys)

    def test_slide_burst_and_slide_hop_cleanup(self):
        events = []
        with patch.object(ff, "send_key_hw", side_effect=lambda k, d: events.append((k, d))), \
             patch.object(ff, "send_mouse_rel"), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "anti_sleep", return_value=True), \
             patch.object(time, "sleep"):
            events.clear()
            # Force allow_jump=False -> never sends space, balances ctrl toggle
            self.engine.do_slide_burst(allow_jump=False)
            ctrl_downs = [e for e in events if e == ("ctrl", True)]
            space_downs = [e for e in events if e == ("space", True)]
            self.assertEqual(len(ctrl_downs) % 2, 0, f"Expected even ctrl toggles when no jump: {events}")
            self.assertEqual(len(space_downs), 0)
            self.assertEqual(len(self.engine.held_keys), 0)

            events.clear()
            # Force slide-hop path via low random draw
            with patch.object(ff.random, "random", return_value=0.10):
                self.engine.do_slide_burst(allow_jump=True)
            self.assertIn(("w", True), events)
            self.assertIn(("shift", True), events)
            self.assertIn(("ctrl", True), events)
            self.assertIn(("space", True), events)
            self.assertEqual(len(self.engine.held_keys), 0)
            self.assertFalse(self.engine.w_down)

    def test_combat_wiggle_alternates_sides_and_releases_keys(self):
        events = []
        mouse_moves = []
        with patch.object(ff, "send_key_hw", side_effect=lambda k, d: events.append((k, d))), \
             patch.object(ff, "send_mouse_rel", side_effect=lambda dx, dy: mouse_moves.append((dx, dy))), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "anti_sleep", return_value=True):
            ok = self.engine.do_combat_wiggle()

        self.assertTrue(ok)
        pressed = {k for k, d in events if d is True}
        self.assertTrue("a" in pressed and "d" in pressed, f"Expected both A and D in wiggle: {events}")
        self.assertEqual(len(self.engine.held_keys), 0)

    def test_crouch_peek_balances_ctrl_toggle_in_both_modes(self):
        for strafe_flag in (True, False):
            events = []
            with patch.object(ff, "send_key_hw", side_effect=lambda k, d: events.append((k, d))), \
                 patch.object(ff, "send_mouse_rel"), \
                 patch.object(ff.random, "random", return_value=0.10), \
                 patch.object(self.engine, "is_target_focused", return_value=True), \
                 patch.object(self.engine, "anti_sleep", return_value=True), \
                 patch.object(time, "sleep"):
                self.engine.do_crouch_peek(allow_strafe=strafe_flag)
            ctrl_presses = [e for e in events if e == ("ctrl", True)]
            self.assertGreaterEqual(len(ctrl_presses), 2)
            self.assertEqual(len(ctrl_presses) % 2, 0, f"Unbalanced crouch toggle ({strafe_flag}): {events}")
            self.assertEqual(len(self.engine.held_keys), 0)

    def test_rmb_peek_and_jump_swing_safety_and_locks(self):
        mb_events = []
        key_events = []
        with patch.object(ff, "send_mouse_button", side_effect=lambda d, b="left": mb_events.append((b, d))), \
             patch.object(ff, "send_key_hw", side_effect=lambda k, d: key_events.append((k, d))), \
             patch.object(ff, "send_mouse_rel"), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "anti_sleep", return_value=True), \
             patch.object(time, "sleep"):
            self.app.set_cfg("mouse", False)
            self.engine.do_rmb_peek()
            self.assertEqual(mb_events[0], ("right", True))
            self.assertEqual(mb_events[-1], ("right", False))
            self.assertFalse(self.engine.rmb_down)

            # Must skip RMB peek when holding LMB for farming
            mb_events.clear()
            self.engine.mouse_down = True
            self.engine.do_rmb_peek()
            self.assertEqual(mb_events, [])
            self.engine.mouse_down = False

            # Jump-swing presses Space + LMB and releases cleanly
            mb_events.clear()
            key_events.clear()
            self.engine.do_jump_swing()
            self.assertIn(("space", True), key_events)
            self.assertIn(("space", False), key_events)
            self.assertIn(("left", True), mb_events)
            self.assertIn(("left", False), mb_events)
            self.assertFalse(self.engine.mouse_down)
            self.assertEqual(len(self.engine.held_keys), 0)

    def test_anti_loop_aborts_maneuvers_cleanly_on_stop(self):
        self.app.set_cfg("method", 0)
        self.app.set_cfg("immediate", True)
        self.app.set_cfg("human", True)
        self.app.set_cfg("walk", False)
        self.app.set_cfg("space", True)
        self.app.set_cfg("swing", True)
        self.app.set_cfg("mouse", False)

        now = time.monotonic()
        self.engine.next_slide = now - 0.1  # force slide right on start

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(ff, "send_key_hw"), \
             patch.object(ff, "send_mouse_button"), \
             patch.object(ff, "send_mouse_rel"):
            t = threading.Thread(target=self.engine.anti_loop)
            t.start()
            time.sleep(0.18)
            self.engine.stop.set()
            t.join(timeout=1.5)
            self.assertFalse(t.is_alive())

        self.assertEqual(len(self.engine.held_keys), 0)
        self.assertFalse(self.engine.mouse_down)
        self.assertFalse(self.engine.rmb_down)
        self.assertFalse(self.engine.w_down)

    def test_human_look_clamps_pitch_accumulation(self):
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(ff, "send_mouse_rel"), \
             patch.object(self.engine, "anti_sleep", return_value=True), \
             patch.object(time, "sleep"):
            for _ in range(120):
                self.engine.human_look()
        self.assertLessEqual(abs(self.engine.pitch_acc), 350)

    def test_engine_run_cleans_up_anti_thread_without_zombies(self):
        with patch.object(self.engine, "anti_loop", side_effect=lambda: self.engine.stop.wait(1.0)):
            t = threading.Thread(target=self.engine.run, args=(0,))
            t.start()
            time.sleep(0.15)
            self.engine.stop.set()
            t.join(timeout=3.0)
            self.assertFalse(t.is_alive())
            if self.engine.anti_thread is not None:
                self.assertFalse(self.engine.anti_thread.is_alive())

    def test_anti_afk_strafes_with_walk_disabled(self):
        # User's saved config has human=True and walk=False: Anti-AFK must still strafe WASD
        self.app.set_cfg("method", 0)
        self.app.set_cfg("immediate", True)
        self.app.set_cfg("human", True)
        self.app.set_cfg("walk", False)
        self.app.set_cfg("space", False)
        self.app.set_cfg("swing", False)
        self.app.set_cfg("mouse", False)

        key_events = []

        class FakeMSS:
            monitors = [{"left": 0, "top": 0, "width": 1920, "height": 1080}, {"left": 0, "top": 0, "width": 1920, "height": 1080}]
            def __enter__(self): return self
            def __exit__(self, *a): pass
            def grab(self, r): return np.zeros((1080, 1920, 4), dtype=np.uint8)

        with patch.object(ff.mss, "MSS", return_value=FakeMSS()), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "_pick_human_move", return_value=("w+d", {"w", "d"}, 0.25)), \
             patch.object(ff, "send_key_hw", side_effect=lambda k, d: key_events.append((k, d))), \
             patch.object(ff, "send_mouse_rel"):
            t = threading.Thread(target=self.engine.anti_loop)
            t.start()
            time.sleep(0.25)
            self.engine.stop.set()
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive())

        pressed = {k for k, d in key_events if d is True}
        self.assertTrue({"w", "d"}.issubset(pressed), f"Expected W+D strafe, got {key_events}")
        released = {k for k, d in key_events if d is False}
        self.assertTrue({"w", "d"}.issubset(released))

    def test_start_clears_undo_and_worker_releases_engine(self):
        self.app.set_cfg("method", 0)
        self.app.set_cfg("human", True)
        self.app.reset_all()
        self.assertIsNotNone(self.app.undo_snap)
        self.app.emit("detail", "stale_detail")

        with patch.object(ff.Engine, "run", side_effect=lambda m: time.sleep(0.05)):
            self.app.start()
            self.assertIsNone(self.app.undo_snap)
            self.app.worker.join(timeout=3.0)
            self.assertFalse(self.app.worker.is_alive())
            self.assertIsNone(self.app.engine)
            self.app.poll()
            self.assertFalse(self.app.running)
            self.assertEqual(self.app.state, "ready")

    def test_set_move_keys_releases_unwanted_keys_even_when_busy_or_unfocused(self):
        events = []
        with patch.object(ff, "send_key_hw", side_effect=lambda k, d: events.append((k, d))):
            self.engine.key_down("w")
            self.engine.key_down("shift")
            events.clear()
            self.engine.busy.set()
            with patch.object(self.engine, "is_target_focused", return_value=False):
                self.engine.set_move_keys({"a"})
            self.engine.busy.clear()

        self.assertIn(("w", False), events)
        self.assertIn(("shift", False), events)
        self.assertNotIn(("a", True), events)
        self.assertEqual(len(self.engine.held_keys), 0)

    def test_idle_micro_fidget_emits_detail_without_log_spam(self):
        emitted = []
        with patch.object(self.app, "emit", side_effect=lambda kind, payload: emitted.append((kind, payload))), \
             patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "smooth_mouse_move", return_value=True) as m_move:
            self.engine.idle_micro_fidget()

        m_move.assert_called_once()
        self.assertIn(("detail", {"key": "dt_idle_look"}), emitted)
        self.assertFalse(any(kind == "log" for kind, _ in emitted))

    def test_method0_bypasses_opencv_and_frame_capture(self):
        self.app.set_cfg("method", 0)
        self.app.set_cfg("immediate", True)
        self.app.set_cfg("human", True)
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame") as m_frame, \
             patch.object(self.engine.matcher, "find") as m_find, \
             patch.object(ff, "send_key_hw"), \
             patch.object(ff, "send_mouse_button"), \
             patch.object(ff, "send_mouse_rel"):
            t = threading.Thread(target=self.engine.anti_loop)
            t.start()
            time.sleep(0.22)
            self.engine.stop.set()
            t.join(timeout=2.0)
            self.assertFalse(t.is_alive())

        m_frame.assert_not_called()
        m_find.assert_not_called()

    def test_stand_pause_suppresses_slide_and_wiggle_and_keeps_crouch_stationary(self):
        self.app.set_cfg("method", 0)
        self.app.set_cfg("immediate", True)
        self.app.set_cfg("human", True)
        self.app.set_cfg("walk", True)
        self.app.set_cfg("stand", True)
        self.app.set_cfg("space", False)
        self.app.set_cfg("swing", False)
        self.app.set_cfg("mouse", False)

        # Force immediate transition into stand after 1 walk step, and trigger slide/wiggle/crouch checks
        crouch_calls = []

        def fake_crouch(allow_strafe=True):
            crouch_calls.append(allow_strafe)
            self.engine.stop.set()
            return False

        now = time.monotonic()
        self.engine.next_slide = now + 0.05
        self.engine.next_wiggle = now + 0.05
        self.engine.next_crouch = now + 0.20

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "do_slide_burst") as m_slide, \
             patch.object(self.engine, "do_combat_wiggle") as m_wiggle, \
             patch.object(self.engine, "do_crouch_peek", side_effect=fake_crouch), \
             patch.object(self.engine, "_pick_human_move", return_value=("w", {"w"}, 0.02)), \
             patch.object(ff.random, "randint", return_value=1), \
             patch.object(ff, "send_key_hw"), \
             patch.object(ff, "send_mouse_rel"):
            # Pre-seed stand entry cleanly by letting slide/wiggle become due only after stand enters
            self.engine.next_slide = now + 0.18
            self.engine.next_wiggle = now + 0.18
            t = threading.Thread(target=self.engine.anti_loop)
            t.start()
            t.join(timeout=2.5)
            self.assertFalse(t.is_alive())

        m_slide.assert_not_called()
        m_wiggle.assert_not_called()
        self.assertEqual(crouch_calls, [False])

    def test_assets_fonts_and_templates_dirs_exist_and_icon_valid(self):
        self.assertTrue(ff.TEMPLATES.is_dir())
        self.assertTrue(ff.ASSETS.is_dir())
        self.assertTrue(ff.FONTS_DIR.is_dir())
        self.assertTrue((ff.ASSETS / "icon.ico").is_file())
        self.assertTrue((ff.ASSETS / "icon.png").is_file())
        self.assertGreater((ff.ASSETS / "icon.ico").stat().st_size, 10000)

    def test_rhythm_delay_bands_and_human_move_non_repetition(self):
        with patch.object(ff.random, "random", return_value=0.05):
            d_burst = self.engine._next_rhythm_delay(10.0, 20.0)
            self.assertTrue(3.5 <= d_burst <= 7.0)
        with patch.object(ff.random, "random", return_value=0.50):
            d_norm = self.engine._next_rhythm_delay(10.0, 20.0)
            self.assertTrue(10.0 <= d_norm <= 20.0)
        with patch.object(ff.random, "random", return_value=0.95):
            d_relax = self.engine._next_rhythm_delay(10.0, 20.0)
            self.assertTrue(22.0 <= d_relax <= 29.6)

        valid_keys = {"w", "a", "s", "d", "shift"}
        seen_tags = set()
        prev = ""
        for _ in range(180):
            tag, keys, dur = self.engine._pick_human_move(prev)
            self.assertNotEqual(tag, prev)
            self.assertTrue(keys.issubset(valid_keys))
            self.assertGreater(dur, 0.2)
            seen_tags.add(tag)
            prev = tag
        self.assertIn("w+a+shift", seen_tags)
        self.assertIn("w+d+shift", seen_tags)

    def test_matcher_4k_scale_and_1080p_connecting_speed(self):
        matcher = ff.Matcher()
        tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "connecting.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        # 1. Verify 1080p non-match speed (< 600ms instead of 8000ms)
        flat_1080 = np.full((1080, 1920), 64, dtype=np.uint8)
        t0 = time.perf_counter()
        score0, box0 = matcher.find(flat_1080, "connecting")
        dt_ms = (time.perf_counter() - t0) * 1000.0
        self.assertIsNone(box0)
        self.assertLess(dt_ms, 650.0, f"1080p connecting scan too slow: {dt_ms:.1f} ms")

        # 2. Verify 4K (3840x2160) 2.0x scale match on seasonal gradient background
        h4, w4 = 2160, 3840
        y_grad = np.linspace(30, 175, h4, dtype=np.float32)[:, None]
        x_grad = np.linspace(25, 160, w4, dtype=np.float32)[None, :]
        canvas_4k = np.clip(0.55 * y_grad + 0.45 * x_grad, 0, 210).astype(np.uint8)
        tw, th = tpl.shape[1] * 2, tpl.shape[0] * 2
        tpl_2x = cv2.resize(tpl, (tw, th), interpolation=cv2.INTER_CUBIC)
        fg_2x = tpl_2x > 180
        ox, oy = 420, 980
        roi = canvas_4k[oy:oy + th, ox:ox + tw]
        roi[fg_2x] = tpl_2x[fg_2x]
        score4, box4 = matcher.find(canvas_4k, "connecting", 0.72)
        self.assertIsNotNone(box4, f"Failed to detect 2.0x connecting on 4K frame (score={score4})")
        self.assertGreaterEqual(score4, 0.90)

    def test_all_vk_by_name_hotkeys_bind_cleanly_including_numpad_and_symbols(self):
        if ff.keyboard is not None:
            for kname in ff.VK_BY_NAME:
                spec = ff.kb_hotkey_spec(kname)
                h = ff.keyboard.add_hotkey(spec, lambda: None)
                ff.keyboard.remove_hotkey(h)
        # Also verify per-hotkey try/except isolation if start_key fails
        calls = []
        def fake_add(spec, cb):
            if spec == "bad_key":
                raise ValueError("bad key")
            calls.append(spec)
            return spec
        with patch.object(ff, "keyboard") as m_kb:
            m_kb.add_hotkey.side_effect = fake_add
            self.app.set_cfg("start_key", "bad_key")
            self.app.set_cfg("stop_key", "kp_5")
            self.app.bind_hotkeys()
        self.assertEqual(calls, [ff.kb_hotkey_spec("kp_5")])

    def test_poll_ignores_stale_start_cmd_queued_before_stop_or_finish(self):
        with patch.object(self.app, "start") as m_start:
            self.app.running = True
            self.app.state = "running"
            # Queue stale start command BEFORE finished event arrives
            self.app.emit("cmd", "start")
            time.sleep(0.01)
            self.app.emit("finished", time.monotonic())
            with patch.object(self.app.root, "after"):
                self.app.poll()
            self.assertFalse(self.app.running)
            m_start.assert_not_called()

            # Fresh start command AFTER finished must succeed
            time.sleep(0.01)
            self.app.emit("cmd", "start")
            with patch.object(self.app.root, "after"):
                self.app.poll()
            m_start.assert_called_once()

    def test_method2_exit_holds_busy_continuously_across_esc_menu_and_lobby(self):
        self.app.set_cfg("min", 1)
        self.app.set_cfg("max", 1)
        busy_samples = []

        def fake_click(name, label, timeout=None):
            busy_samples.append((name, self.engine.busy.is_set()))
            if name == "play_button":
                return True
            if name == "return_lobby":
                return True
            return True

        def fake_wait(sec):
            busy_samples.append((f"wait:{sec}", self.engine.busy.is_set()))
            if sec == 3.0:
                self.engine.stop.set()

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "click", side_effect=fake_click), \
             patch.object(self.engine, "wait", side_effect=fake_wait), \
             patch.object(ff.random, "uniform", return_value=0.0), \
             patch.object(ff, "send_key_hw"):
            self.engine.method2()

        # After Esc is sent, wait(0.8), click(menu_button), click(return_lobby), and wait(3.0) must all see busy=True
        post_esc = [b for tag, b in busy_samples if tag != "play_button"]
        self.assertEqual(len(post_esc), 4)
        self.assertTrue(all(post_esc), f"busy dropped during method2 exit sequence: {busy_samples}")
        self.assertFalse(self.engine.busy.is_set(), "busy must clear in finally after exit sequence")

    def test_hover_z_order_below_text_and_scrimmed_sub_bars_ineligible(self):
        self.app.page = "main"
        self.app.running = False
        self.app.set_cfg("swing", False)
        self.app.set_cfg("walk", False)
        self.app.rebuild_ui(snap=True)

        self.assertFalse(self.app._is_hover_eligible("lmb_swing"))
        self.assertFalse(self.app._is_hover_eligible("lmb_hold"))
        self.assertFalse(self.app._is_hover_eligible("pace_norm"))
        self.assertFalse(self.app._is_hover_eligible("pace_stand"))

        self.app._set_hover_visual("cta_start", 1.0)
        hid = self.app._hover_items.get("cta_start")
        tx_id = self.app._canvas_items.get("cta_start_tx")
        bg_id = self.app._canvas_items.get("cta_start_bg")
        all_items = list(self.app.cv.find_all())
        self.assertLess(all_items.index(bg_id), all_items.index(hid))
        self.assertLess(all_items.index(hid), all_items.index(tx_id))

        # Starting must clear ineligible cta_start hover
        with patch.object(ff.threading, "Thread") as m_th:
            self.app.start()
            m_th.return_value.start.assert_called_once()
        self.assertNotIn("cta_start", self.app._hover_items)

    def test_rebuild_ui_stamps_animation_t0_after_prep_and_truncates_long_logs(self):
        self.app.set_cfg("anim", True)
        self.app.page = "main"
        self.app.params_open = False
        self.app.rebuild_ui(snap=True)
        self.app.toggle_params()
        after_toggle = time.monotonic()
        grp_jobs = [j for k, j in self.app.anim_jobs.items() if k.startswith("grp:")]
        self.assertTrue(grp_jobs)
        for job in grp_jobs:
            self.assertLess(after_toggle - job["t0"], 0.05, "Animation t0 was stamped before heavy prep!")

        long_txt = "Очень длинное сообщение диагностического лога " * 5
        fitted = self.app._fit_text(long_txt, 11.5, "rg", 500.0)
        self.assertTrue(fitted.endswith("…"))
        self.assertLess(len(fitted), len(long_txt))

        # Check localized pause and Method 0 summary in Russian
        self.app.set_cfg("lang", "ru")
        self.assertEqual(self.app.ref({"key": "dt_strafe", "keys": None}), "Анти-АФК: пауза")
        self.assertEqual(
            self.app.ref({"key": "dt_m0_summary", "parts": ["m0_part_human", "m0_part_swing"]}),
            "Анти-АФК + Кирка",
        )

    def test_play_button_no_accidental_double_click_and_cursor_recentered(self):
        tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_button.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        gray_with_play = np.full((600, 800), 25, dtype=np.uint8)
        gray_with_play[100:100 + tpl.shape[0], 200:200 + tpl.shape[1]] = tpl
        gray_cancel = np.full((600, 800), 25, dtype=np.uint8)

        self.engine.monitor = {"left": 0, "top": 0, "width": 1920, "height": 1080}

        # 1. If user just clicked Play manually and button turns into Cancel during 0.30s check, do NOT click a second time
        frames = [gray_with_play, gray_cancel]
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame", side_effect=lambda *a: frames.pop(0) if frames else gray_cancel), \
             patch.object(ff, "click_screen_pos") as m_click, \
             patch.object(ff, "set_cursor_pos") as m_center, \
             patch.object(time, "sleep"):
            ok = self.engine.click("play_button", "Play", timeout=0.01)
            self.assertFalse(ok)
            m_click.assert_not_called()
            m_center.assert_called_with(960, 540)

        # 2. When Play stays visible, click once, recenter cursor to (960, 540), and block rapid second click
        center_calls = []
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame", return_value=gray_with_play), \
             patch.object(ff, "click_screen_pos") as m_click, \
             patch.object(ff, "set_cursor_pos", side_effect=lambda x, y: center_calls.append((x, y))), \
             patch.object(time, "sleep"):
            ok1 = self.engine.click("play_button", "Play", timeout=0.5)
            self.assertTrue(ok1)
            m_click.assert_called_once()
            self.assertEqual(center_calls[-1], (960, 540))
            self.assertGreater(self.engine.lmb_safe_after, time.monotonic() + 5.0)

            # Immediate second click AND a retry at +8.0s (past Method 1 wait(7.5)) must BOTH be refused within 10s cooldown
            ok2 = self.engine.click("play_button", "Play", timeout=0.01)
            self.assertFalse(ok2)
            self.engine._last_button_click_ts["play_button"] = time.monotonic() - 8.0
            ok3 = self.engine.click("play_button", "Play", timeout=0.01)
            self.assertFalse(ok3)
            self.assertEqual(m_click.call_count, 1)

        # 3. Real color Cancel/Matchmaking purple box must be rejected even if grayscale structure looks similar
        pb_en_bgr = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_button_en.png"), dtype=np.uint8), cv2.IMREAD_COLOR)
        purple_cancel_bgr = pb_en_bgr.copy()
        purple_cancel_bgr[:, :] = (210, 75, 110)
        self.assertTrue(self.engine._is_yellow_play_box(pb_en_bgr, (0, 0, pb_en_bgr.shape[1], pb_en_bgr.shape[0])))
        self.assertFalse(self.engine._is_yellow_play_box(purple_cancel_bgr, (0, 0, pb_en_bgr.shape[1], pb_en_bgr.shape[0])))

    def test_all_mouse_movements_strictly_horizontal_and_centered(self):
        rel_moves = []
        center_positions = []
        self.engine.monitor = {"left": 0, "top": 0, "width": 1920, "height": 1080}
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "current_monitor", return_value=self.engine.monitor), \
             patch.object(ff, "send_mouse_rel", side_effect=lambda dx, dy: rel_moves.append((dx, dy))), \
             patch.object(ff, "set_cursor_pos", side_effect=lambda x, y: center_positions.append((x, y))), \
             patch.object(ff, "send_key_hw"), \
             patch.object(ff, "send_mouse_button"), \
             patch.object(self.engine, "anti_sleep", return_value=True), \
             patch.object(time, "sleep"):
            self.engine.smooth_mouse_move(120, 85, duration=0.12)
            self.engine.turn_around()
            self.engine.human_look()
            self.engine.idle_micro_fidget()
            self.engine.do_jump_swing()
            self.engine.do_pickaxe_swing(allow_jump=False)
            self.engine.do_slide_burst(allow_jump=True)
            self.engine.do_combat_wiggle()
            self.engine.do_crouch_peek(allow_strafe=True)
            self.engine.do_rmb_peek()

        self.assertTrue(rel_moves, "Expected horizontal mouse movements")
        self.assertTrue(all(dy == 0 for _, dy in rel_moves), f"Found non-zero vertical mouse move: {rel_moves}")
        self.assertTrue(center_positions, "Expected cursor centering calls")
        self.assertTrue(all(pos == (960, 540) for pos in center_positions), f"Unexpected center coords: {center_positions}")

    def test_autofarm_stops_automatically_when_fortnite_minimized_or_unfocused(self):
        emitted = []
        focus_states = [True, True, False]

        def fake_focus():
            return focus_states.pop(0) if focus_states else False

        with patch.object(self.app, "emit", side_effect=lambda k, p: emitted.append((k, p))), \
             patch.object(self.engine, "is_target_focused", side_effect=fake_focus), \
             patch.object(ff, "send_key_hw"), \
             patch.object(ff, "send_mouse_button"):
            self.engine.key_down("w")
            self.engine.mouse_hold_set(True)
            self.assertTrue(self.engine.check_target_window_active())
            self.assertTrue(self.engine._ever_focused)
            self.assertTrue(self.engine.check_target_window_active())
            # Now window is minimized / loses focus -> must auto-stop and release all inputs
            self.assertFalse(self.engine.check_target_window_active())

        self.assertTrue(self.engine.stop.is_set(), "Autofarm must stop when Fortnite is minimized/unfocused")
        self.assertEqual(len(self.engine.held_keys), 0)
        self.assertFalse(self.engine.mouse_down)
        self.assertIn(("log", {"key": "log_fn_minimized"}), emitted)
        self.assertIn(("detail", {"key": "dt_fn_minimized"}), emitted)

    def test_play_again_across_all_monitor_resolutions_backgrounds_and_polarities(self):
        im = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_again.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        th, tw = im.shape[:2]
        pill_mask = (im > 130) | (
            (np.arange(th)[:, None] >= 25)
            & (np.arange(th)[:, None] <= 70)
            & (np.arange(tw)[None, :] >= 100)
            & (np.arange(tw)[None, :] <= 388)
        )
        unselected_im = np.where(im < 90, 200, 49).astype(np.uint8)

        resolutions = [
            (1280, 720),
            (1366, 768),
            (1600, 900),
            (1440, 1080),
            (1280, 1024),
            (1680, 1050),
            (1920, 1080),
            (1920, 1200),
            (2560, 1080),
            (2560, 1440),
            (2560, 1600),
            (3440, 1440),
            (3840, 2160),
        ]
        bx0, by0 = 1350, 880
        true_cx_1080 = bx0 + tw / 2.0
        true_cy_1080 = by0 + th / 2.0

        for state_name, btn_img in (("selected", im), ("unselected", unselected_im)):
            for bg_val in (30, 210):
                base = np.full((1080, 1920), bg_val, dtype=np.uint8)
                base[60:110, 200:750] = 200
                base[68:102, 220:730] = 35
                roi = base[by0:by0 + th, bx0:bx0 + tw]
                roi[pill_mask] = btn_img[pill_mask]
                for res_w, res_h in resolutions:
                    interp = cv2.INTER_AREA if res_h < 1080 else cv2.INTER_CUBIC
                    scaled = cv2.resize(base, (res_w, res_h), interpolation=interp)
                    score, box = self.engine.matcher.find(scaled, "play_again")
                    self.assertIsNotNone(
                        box,
                        f"Failed to detect play_again ({state_name}, bg={bg_val}) at {res_w}x{res_h} (score={score:.3f})",
                    )
                    x, y, w, h = box
                    cx = x + w / 2.0
                    cy = y + h / 2.0
                    exp_cx = true_cx_1080 * (res_w / 1920.0)
                    exp_cy = true_cy_1080 * (res_h / 1080.0)
                    self.assertLess(abs(cx - exp_cx), max(28.0, res_w * 0.02))
                    self.assertLess(abs(cy - exp_cy), max(20.0, res_h * 0.02))

    def test_method1_reclicks_play_again_if_first_click_only_focuses_button(self):
        im = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_again.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        unselected_im = np.where(im < 90, 200, 49).astype(np.uint8)
        frame_unselected = np.full((1080, 1920), 40, dtype=np.uint8)
        frame_unselected[880:880 + im.shape[0], 1350:1350 + im.shape[1]] = unselected_im
        frame_selected = np.full((1080, 1920), 40, dtype=np.uint8)
        frame_selected[880:880 + im.shape[0], 1350:1350 + im.shape[1]] = im

        clicks = []

        def fake_click(name, label, timeout=None):
            clicks.append(name)
            return True

        def fake_wait(sec):
            if sec == 4.5:
                self.engine.stop.set()

        frames = [frame_unselected, frame_selected]
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame", side_effect=lambda *a: frames.pop(0) if frames else frame_selected), \
             patch.object(self.engine, "click", side_effect=fake_click), \
             patch.object(self.engine, "wait", side_effect=fake_wait):
            self.engine.method1()

        self.assertEqual(clicks, ["play_again", "play_again"])

    def test_lobby_mode_squad_vs_solo_and_modal_switching(self):
        pb = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_button.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        sq = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "mode_squad_fill.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        so = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "mode_solo.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        eg = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "esc_gotovo.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)

        self.engine.monitor = {"left": 0, "top": 0, "width": 1920, "height": 1080}

        # 1. Lobby with Squads + Fill ('Отряд, Заполнить') must NOT open modal (tested at both 1080p and 4K!)
        lobby_squad = np.full((1080, 1920), 40, dtype=np.uint8)
        bx, by = 1480, 920
        lobby_squad[by:by + pb.shape[0], bx:bx + pb.shape[1]] = pb
        lobby_squad[by - 150:by - 150 + sq.shape[0], bx + 35:bx + 35 + sq.shape[1]] = sq
        lobby_squad_4k = cv2.resize(lobby_squad, (3840, 2160), interpolation=cv2.INTER_CUBIC)
        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(ff, "click_screen_pos") as m_click:
            changed = self.engine.ensure_squad_fill_in_lobby(lobby_squad)
            self.assertFalse(changed)
            changed_4k = self.engine.ensure_squad_fill_in_lobby(lobby_squad_4k)
            self.assertFalse(changed_4k)
            m_click.assert_not_called()

        # 2. Realistic async modal simulation:
        #    When Solo opens, Fill is LOCKED/DIM (odin_tail >= 0.11, lbl_white == 0.000).
        #    Right after Squads icon is clicked, Fortnite takes 1 frame still locked, then unlocks as ОТРЯД + ЗАПОЛНИТЬ (ON)!
        #    We MUST wait for unlock and NOT toggle ЗАПОЛНИТЬ off, then close cleanly via Esc.
        lobby_solo = np.full((1080, 1920), 40, dtype=np.uint8)
        lobby_solo[by:by + pb.shape[0], bx:bx + pb.shape[1]] = pb
        lobby_solo[by - 150:by - 150 + so.shape[0], bx + 35:bx + 35 + so.shape[1]] = so

        gx, gy = 1556, 912
        gw_b, gh_b = eg.shape[1], eg.shape[0]
        hx0, hx1 = int(round(gx - 1.120 * gw_b)), int(round(gx - 0.770 * gw_b))
        hy0, hy1 = int(round(gy - 5.920 * gh_b)), int(round(gy - 5.680 * gh_b))
        tx0, tx1 = int(round(gx - 1.600 * gw_b)), int(round(gx - 0.370 * gw_b))
        ty0, ty1 = int(round(gy - 4.460 * gh_b)), int(round(gy - 4.240 * gh_b))
        ntx0, ntx1 = int(round(gx - 0.835 * gw_b)), int(round(gx - 0.415 * gw_b))
        fx_rel = int(round(gx + 0.585 * gw_b))
        fy_rel = int(round(gy - 4.560 * gh_b))

        # Construct realistic BGR modal frames for Solo-Locked, Squad-ON (ЗАПОЛНИТЬ), and Squad-OFF (НЕ ЗАПОЛНЯТЬ)
        modal_base_bgr = np.full((1080, 1920, 3), (95, 18, 45), dtype=np.uint8)  # dark Fortnite modal purple
        modal_base_bgr[gy:gy + gh_b, gx:gx + gw_b] = cv2.cvtColor(eg, cv2.COLOR_GRAY2BGR)

        modal_solo_locked = modal_base_bgr.copy()
        modal_solo_locked[hy0:hy1, hx0:hx1] = (230, 230, 230)  # ОДИНОЧКИ tail bright, Fill locked dim (lbl=0)

        modal_squad_on = modal_base_bgr.copy()
        modal_squad_on[ty0:ty1, tx0:ntx0 - 2] = (235, 235, 235)  # 'ЗАПОЛНИТЬ' text (ne_tail stays dim)
        modal_squad_on[fy_rel - 16:fy_rel + 16, fx_rel - 26:fx_rel + 12] = (0, 235, 245)  # Yellow HSV Fill ON track

        modal_squad_off = modal_base_bgr.copy()
        modal_squad_off[ty0:ty1, tx0:ntx1] = (235, 235, 235)  # 'НЕ ЗАПОЛНЯТЬ' extends into ne_tail!

        lobby_squad_bgr = cv2.cvtColor(lobby_squad, cv2.COLOR_GRAY2BGR)

        # Case A: Solo-locked stays locked 1 check after Squads click, then auto-unlocks with Fill ALREADY ON -> must NOT click Fill toggle!
        state_a = {"phase": "opening", "squad_checks": 0, "clicks": [], "keys": []}

        def fake_frame_a():
            ph = state_a["phase"]
            if ph == "opening":
                return cv2.cvtColor(modal_solo_locked, cv2.COLOR_BGR2GRAY), modal_solo_locked
            if ph == "wait_squad":
                state_a["squad_checks"] += 1
                if state_a["squad_checks"] < 2:
                    return cv2.cvtColor(modal_solo_locked, cv2.COLOR_BGR2GRAY), modal_solo_locked
                return cv2.cvtColor(modal_squad_on, cv2.COLOR_BGR2GRAY), modal_squad_on
            return lobby_squad, lobby_squad_bgr

        def fake_click_a(x, y):
            state_a["clicks"].append((x, y))
            if len(state_a["clicks"]) == 2:
                state_a["phase"] = "wait_squad"

        def fake_tap_a(key, hold_s=0.06):
            state_a["keys"].append(key)
            if key == "esc":
                state_a["phase"] = "closed"

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame_color", side_effect=fake_frame_a), \
             patch.object(ff, "click_screen_pos", side_effect=fake_click_a), \
             patch.object(self.engine, "tap_key", side_effect=fake_tap_a), \
             patch.object(ff, "set_cursor_pos"), \
             patch.object(time, "sleep"):
            changed2 = self.engine.ensure_squad_fill_in_lobby(lobby_solo)
            self.assertTrue(changed2)
            # Only 2 clicks: (1) mode pill, (2) Squads icon! Never toggled ЗАПОЛНИТЬ off, closed cleanly via Esc!
            self.assertEqual(len(state_a["clicks"]), 2, f"Should not touch Fill when auto-unlocked ON: {state_a['clicks']}")
            self.assertEqual(state_a["keys"], ["esc"])

        # Case B: Squads unlocks as 'НЕ ЗАПОЛНЯТЬ' (OFF) -> must click Fill ONCE, wait for ON, Esc ignored once -> click ESC ГОТОВО fallback!
        state_b = {"phase": "wait_squad", "fill_checks": 0, "clicks": [], "keys": []}

        def fake_frame_b():
            ph = state_b["phase"]
            if ph == "wait_squad":
                return cv2.cvtColor(modal_squad_off, cv2.COLOR_BGR2GRAY), modal_squad_off
            if ph == "wait_fill":
                state_b["fill_checks"] += 1
                if state_b["fill_checks"] < 2:
                    return cv2.cvtColor(modal_squad_off, cv2.COLOR_BGR2GRAY), modal_squad_off
                return cv2.cvtColor(modal_squad_on, cv2.COLOR_BGR2GRAY), modal_squad_on
            if ph == "esc_missed":
                return cv2.cvtColor(modal_squad_on, cv2.COLOR_BGR2GRAY), modal_squad_on
            return lobby_squad, lobby_squad_bgr

        def fake_click_b(x, y):
            state_b["clicks"].append((x, y))
            if len(state_b["clicks"]) == 3:
                state_b["phase"] = "wait_fill"
            elif len(state_b["clicks"]) >= 4:
                state_b["phase"] = "closed"

        def fake_tap_b(key, hold_s=0.06):
            state_b["keys"].append(key)
            # Simulate Esc failing once so ESC ГОТОВО fallback click runs
            if state_b["phase"] == "wait_fill":
                state_b["phase"] = "esc_missed"

        clock_b = [1000.0]
        def fake_sleep_b(sec):
            clock_b[0] += sec

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame_color", side_effect=fake_frame_b), \
             patch.object(ff, "click_screen_pos", side_effect=fake_click_b), \
             patch.object(self.engine, "tap_key", side_effect=fake_tap_b), \
             patch.object(ff, "set_cursor_pos"), \
             patch.object(ff.time, "sleep", side_effect=fake_sleep_b), \
             patch.object(ff.time, "monotonic", side_effect=lambda: clock_b[0]):
            changed3 = self.engine.ensure_squad_fill_in_lobby(lobby_solo)
            self.assertTrue(changed3)
            # 4 clicks: mode pill, Squads icon, Fill toggle (was OFF), ESC ГОТОВО fallback after Esc miss
            self.assertEqual(len(state_b["clicks"]), 4, f"Expected 4 clicks with fallback close, got {state_b['clicks']}")

    def test_method1_periodic_10_to_15_min_lobby_return_and_squad_check(self):
        pa = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_again.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        frame_post = np.full((1080, 1920), 40, dtype=np.uint8)
        frame_post[880:880 + pa.shape[0], 1350:1350 + pa.shape[1]] = pa

        events = []

        def fake_return_lobby(g=None):
            events.append("return_to_lobby")
            return True

        def fake_click(name, label, timeout=None):
            events.append(f"click:{name}")
            self.engine.stop.set()
            return True

        with patch.object(self.engine, "is_target_focused", return_value=True), \
             patch.object(self.engine, "frame", return_value=frame_post), \
             patch.object(self.engine, "return_to_lobby_from_match", side_effect=fake_return_lobby), \
             patch.object(self.engine, "click", side_effect=fake_click), \
             patch.object(self.engine, "wait"):
            # Force periodic check due right on start by returning 0.0 for initial random.uniform
            with patch.object(ff.random, "uniform", side_effect=[-1.0, 720.0]):
                self.engine.method1()

        self.assertEqual(events, ["return_to_lobby", "click:play_button"])
        self.assertGreater(self.engine.next_lobby_mode_check, time.monotonic() + 600.0)

    def test_english_ui_aliases_no_fill_rejection_and_013921_modal_trace(self):
        # 1. Logical aliases resolve English Fortnite screens automatically
        for logical, en_name in (
            ("play_button", "play_button_en"),
            ("play_again", "play_again_en"),
            ("return_lobby", "return_lobby_en"),
            ("connecting", "connecting_en"),
            ("mode_solo", "mode_solo_en"),
            ("esc_gotovo", "esc_done_en"),
        ):
            tpl = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / f"{en_name}.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            canvas = np.full((1080, 1920), 40, dtype=np.uint8)
            canvas[500:500 + tpl.shape[0], 800:800 + tpl.shape[1]] = tpl
            score, box = self.engine.matcher.find(canvas, logical)
            self.assertIsNotNone(box, f"Logical '{logical}' failed to resolve EN '{en_name}' (score={score:.3f})")

        # 2. English Lobby: 'Squad + Fill' passes; 'Squad + No Fill' and 'Solo' must NOT pass as Squads+Fill
        pb_en = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "play_button_en.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        sq_en = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "mode_squad_fill_en.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        fl_en = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "mode_fill_en.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        so_en = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "mode_solo_en.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)

        self.engine.monitor = {"left": 0, "top": 0, "width": 1920, "height": 1080}
        bx, by = 1480, 920
        lobby_en_sq_fill = np.full((1080, 1920), 40, dtype=np.uint8)
        lobby_en_sq_fill[by:by + pb_en.shape[0], bx:bx + pb_en.shape[1]] = pb_en
        # Synthetic tan pill matching Zero Build, Squad, Fill layout
        lobby_en_sq_fill[by - 190:by - 95, bx:bx + pb_en.shape[1]] = 184
        lobby_en_sq_fill[by - 178:by - 178 + sq_en.shape[0], bx + 200:bx + 200 + sq_en.shape[1]] = sq_en
        lobby_en_sq_fill[by - 140:by - 140 + fl_en.shape[0], bx + 60:bx + 60 + fl_en.shape[1]] = fl_en

        ok_sq, _, _, _, _, _ = self.engine._lobby_mode_state(lobby_en_sq_fill)
        self.assertTrue(ok_sq, "English Squad + Fill lobby must be accepted")

        # Insert dark 'No ' strokes inside the leading blank gap before 'Fill'
        lobby_en_no_fill = lobby_en_sq_fill.copy()
        fy0 = by - 140
        fx0 = bx + 60
        lobby_en_no_fill[fy0 + fl_en.shape[0] // 4:fy0 + (2 * fl_en.shape[0]) // 3, fx0:fx0 + int(0.11 * fl_en.shape[1])] = 20
        ok_nf, has_pill_nf, _, _, _, _ = self.engine._lobby_mode_state(lobby_en_no_fill)
        self.assertFalse(ok_nf, "English Squad + No Fill must NOT be accepted as Fill ON")
        self.assertTrue(has_pill_nf)

        lobby_en_solo = np.full((1080, 1920), 40, dtype=np.uint8)
        lobby_en_solo[by:by + pb_en.shape[0], bx:bx + pb_en.shape[1]] = pb_en
        lobby_en_solo[by - 160:by - 160 + so_en.shape[0], bx + 80:bx + 80 + so_en.shape[1]] = so_en
        ok_so, _, _, so_box_en, _, _ = self.engine._lobby_mode_state(lobby_en_solo)
        self.assertFalse(ok_so)
        self.assertIsNotNone(so_box_en)

        # 3. Real 01.39.21 bug trace: even if esc_gotovo matches 0.96x (1560, 912, 220, 87) while Squads settles
        #    with icon-1 -> icon-4 yellow bars and Fill auto-unlocks ON, Fill toggle must NEVER be clicked off,
        #    and if Fill flickers OFF during 2-frame check it is caught before closing.
        eg = cv2.imdecode(np.fromfile(str(ff.TEMPLATES / "esc_gotovo.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        eg96 = cv2.resize(eg, (220, 87), interpolation=cv2.INTER_AREA)
        base_modal = np.full((1080, 1920, 3), (95, 18, 45), dtype=np.uint8)
        base_modal[910:910 + eg.shape[0], 1555:1555 + eg.shape[1]] = cv2.cvtColor(eg, cv2.COLOR_GRAY2BGR)
        # Icon 1 yellow underline (Solo selected + Fill locked)
        locked_f = base_modal.copy()
        locked_f[402:414, 1478:1538] = (0, 235, 245)

        # Icon 4 yellow underline + white card + yellow Fill ON track (with 0.96x matched box (1560,912,220,87))
        sq_on_096 = np.full((1080, 1920, 3), (95, 18, 45), dtype=np.uint8)
        sq_on_096[912:912 + 87, 1560:1560 + 220] = cv2.cvtColor(eg96, cv2.COLOR_GRAY2BGR)
        sq_on_096[352:404, 1723:1785] = (240, 240, 240)
        sq_on_096[402:414, 1723:1785] = (0, 235, 245)
        sq_on_096[475:517, 1648:1730] = (0, 235, 245)
        sq_on_096[506:524, 1200:1360] = (235, 235, 235)

        sl, sq, fu, fo = self.engine._modal_team_and_fill_state(
            cv2.cvtColor(locked_f, cv2.COLOR_BGR2GRAY), locked_f, 1555, 910, 229, 91
        )
        self.assertEqual((sl, sq, fu, fo), (True, False, False, False))

        sl2, sq2, fu2, fo2 = self.engine._modal_team_and_fill_state(
            cv2.cvtColor(sq_on_096, cv2.COLOR_BGR2GRAY), sq_on_096, 1560, 912, 220, 87
        )
        self.assertEqual((sl2, sq2, fu2, fo2), (False, True, True, True))


if __name__ == "__main__":
    unittest.main(verbosity=2)
