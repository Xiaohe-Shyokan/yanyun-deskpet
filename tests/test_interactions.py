from datetime import date, timedelta
import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from PySide6.QtCore import QByteArray, QPoint, QRect, QSize
from PySide6.QtGui import QRegion

from yanyun_deskpet.runtime.desktop_window import PetWindow
from yanyun_deskpet.runtime.app import DeskPet
from yanyun_deskpet.runtime.scene import tint_frame
from yanyun_deskpet.runtime.session import KeyCounts, Pomodoro, PressTracker, Session, status_text
from yanyun_deskpet.runtime.windows_input import _Header, _Key, _key_transition
from PIL import Image


class SessionTests(unittest.TestCase):
    day = date(2026, 1, 1)

    def test_character_switch_keeps_session_and_restores_selection_after_restart(self):
        session = Session.load("", self.day, 100)
        session.preferences.position = (140, 250)
        session.preferences.mode = "work"
        session.counts.record(self.day)
        session.timer.start(100, 25, 5)
        first, second = "a" * 32, "b" * 32
        assets = {first: (object(), object()), second: (object(), object())}
        controller = SimpleNamespace(preferences=session.preferences, window=Mock(), tray=None, save=Mock(),
                                     library=SimpleNamespace(load=assets.__getitem__),
                                     _sync_character_actions=Mock(), builtin_character=(object(), object()))
        for identifier in (first, second):
            DeskPet._activate_character(controller, identifier)
            controller.window.set_character.assert_called_with(*assets[identifier], builtin=False)
            self.assertEqual(Session.load(session.dump(), self.day, 101).preferences.character_id, identifier)
        DeskPet._activate_character(controller, None)
        controller.window.set_character.assert_called_with(*controller.builtin_character, builtin=True)
        self.assertIsNone(session.preferences.character_id)
        self.assertEqual(session.preferences.position, (140, 250))
        self.assertEqual(session.preferences.mode, "work")
        self.assertEqual((session.counts.today, session.counts.total), (1, 1))
        self.assertEqual(status_text(session.counts, session.timer.current(101)), "专注 24:59")
        self.assertEqual(controller.save.call_count, 3)

    def test_status_prioritizes_running_timer(self):
        counts = KeyCounts(self.day, today=1234, total=1234)
        timer = Pomodoro()
        timer.start(100, 25, 5)
        self.assertEqual(status_text(counts, timer.current(100.1)), "专注 25:00")
        self.assertEqual(status_text(counts, timer.current(1600)), "休息 05:00")
        self.assertEqual(status_text(counts, timer.current(1900)), "今日按键 1,234")
        timer.stop()
        self.assertEqual(status_text(counts, timer.current(100)), "今日按键 1,234")

    def test_outfit_change_preserves_mode_count_and_active_timer(self):
        session = Session.load("", self.day, 100)
        session.preferences.mode = "work"
        session.preferences.keyboard_enabled = True
        session.preferences.position = (-90, 40)
        session.counts.record(self.day)
        session.timer.start(100, 2, 1)
        controller = SimpleNamespace(preferences=session.preferences, window=Mock(), save=Mock())
        DeskPet._choose(controller, "outfit", "festival")
        controller.window.apply_preferences.assert_called_once_with()
        restored = Session.load(session.dump(), self.day, 200)
        self.assertEqual(restored.preferences.mode, "work")
        self.assertEqual(restored.preferences.outfit, "festival")
        self.assertEqual(restored.preferences.position, (-90, 40))
        self.assertTrue(restored.preferences.keyboard_enabled)
        self.assertEqual((restored.counts.today, restored.counts.current_run, restored.counts.total), (1, 0, 1))
        self.assertEqual(restored.timer.current(200), ("focus", 20))
        self.assertIsNone(Session.load(session.dump(), self.day, 400).timer.current(400))
        self.assertEqual(set(json.loads(session.dump())["counts"]), {"day", "today", "total"})

    def test_day_rollover_and_reset_preserve_expected_totals(self):
        session = Session.load("", self.day, 100)
        session.counts.record(self.day)
        after_midnight = self.day + timedelta(days=1)
        session.counts.record(after_midnight)
        self.assertEqual((session.counts.today, session.counts.total, session.counts.current_run), (1, 2, 2))
        next_day = after_midnight + timedelta(days=1)
        restored = Session.load(session.dump(), next_day, 200)
        self.assertEqual((restored.counts.today, restored.counts.total), (0, 2))
        restored.counts.reset(next_day)
        self.assertEqual((restored.counts.today, restored.counts.total, restored.counts.current_run), (0, 0, 0))

    def test_missing_or_invalid_preference_values_fall_back(self):
        corrupted = '{"preferences":{"mode":[],"outfit":"missing","reading_seconds":true,' \
                    '"scale":Infinity,"keyboard_enabled":"yes","position":[null,1]},' \
                    '"counts":{"total":-1},"timer":{"focus_until":0,"rest_until":9999999}}'
        defaults = Session.load("", self.day, 100)
        self.assertEqual(Session.load(corrupted, self.day, 100), defaults)
        self.assertEqual(Session.load("[1,2]", self.day, 100), defaults)


class InputTests(unittest.TestCase):
    def test_physical_presses_deduplicate_repeats_and_devices(self):
        keys = PressTracker()
        self.assertTrue(keys.accept(1, 25, False))
        self.assertFalse(keys.accept(1, 25, False))
        self.assertTrue(keys.accept(1, 26, False))
        self.assertTrue(keys.accept(2, 25, False))
        self.assertFalse(keys.accept(1, 25, True))
        self.assertTrue(keys.accept(1, 25, False))
        keys.remove_device(1)
        self.assertTrue(keys.accept(1, 25, False))
        self.assertFalse(keys.accept(2, 25, False))
        keys.clear()
        self.assertTrue(keys.accept(2, 25, False))

    def test_raw_packets_keep_only_transition_identity(self):
        header = bytes(_Header(1, 40, 2, 0))
        key = _Key(28, 0, 0, 13, 0, 0)
        down = _key_transition(header + bytes(key))
        key.flags = 1
        up = _key_transition(header + bytes(key))
        self.assertEqual(down, (2, 28, False, False))
        self.assertEqual(up, (2, 28, True, False))
        key.flags = 2
        extended = _key_transition(header + bytes(key))
        self.assertNotEqual(extended[1], down[1])
        self.assertIsNone(_key_transition(header))
        self.assertIsNone(_key_transition(bytes(_Header(0, 40, 2, 0)) + bytes(key)))
        self.assertEqual(QByteArray(b"windows_generic_MSG"), b"windows_generic_MSG")


class MenuGeometryTests(unittest.TestCase):
    def test_outfit_tint_preserves_transparent_pixels(self):
        original = Image.new("RGBA", (2, 1))
        original.putdata([(240, 80, 20, 255), (240, 80, 20, 40)])
        recolored = tint_frame(original, 78)
        self.assertNotEqual(recolored.getpixel((0, 0)), original.getpixel((0, 0)))
        self.assertEqual(recolored.getchannel("A").tobytes(), original.getchannel("A").tobytes())

    def test_virtual_hover_path_leaves_gap_click_through(self):
        window = Mock()
        window._body = QRegion(75, 15, 98, 126)
        window._status.geometry.return_value = QRect(60, 151, 130, 29)
        window._menu_button.geometry.return_value = QRect(196, 151, 60, 29)
        window._menu_button.isHidden.return_value = True
        window.mask.return_value = QRegion()
        window._hovered = window._menu_open = window._dragging = False
        gap = QPoint(179, 146)
        button = QPoint(215, 163)
        status = QPoint(107, 163)
        self.assertTrue(PetWindow._hover_area(window).contains(gap))

        PetWindow._update_mask(window)
        mask = window.setMask.call_args.args[0]
        self.assertTrue(mask.contains(status))
        self.assertFalse(mask.contains(button))
        self.assertFalse(mask.contains(gap))

        for hover, popup_open in ((True, False), (False, True)):
            window._hovered, window._menu_open = hover, popup_open
            PetWindow._update_mask(window)
            mask = window.setMask.call_args.args[0]
            self.assertTrue(mask.contains(button))
            self.assertFalse(mask.contains(gap))

        window._dragging = True
        PetWindow._update_mask(window)
        self.assertFalse(window.setMask.call_args.args[0].contains(button))

    def test_popup_position_stays_on_the_current_screen(self):
        area = QRect(-1920, 40, 1920, 1020)
        self.assertEqual(PetWindow._fit_position(QPoint(-25, 1040), QSize(240, 330), area),
                         QPoint(-240, 730))
        self.assertEqual(PetWindow._fit_position(QPoint(-2000, 0), QSize(240, 330), area),
                         QPoint(-1920, 40))
