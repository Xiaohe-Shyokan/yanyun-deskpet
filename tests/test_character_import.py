from dataclasses import replace
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from yanyun_deskpet.packages.character_import import (ACTION_LABELS, GENERATION_GUIDE, CharacterImportError,
                                                     CharacterLibrary, find_character_sources,
                                                     generation_instruction, prepare_character)
from yanyun_deskpet.runtime.animation import AnimationScheduler, active_scene, work_idle_due
from yanyun_deskpet.runtime.desktop_window import PetWindow
from yanyun_deskpet.runtime.scene import PROPS
from yanyun_deskpet.runtime.session import Session


class CharacterImportTests(unittest.TestCase):
    def setUp(self):
        working = TemporaryDirectory()
        self.addCleanup(working.cleanup)
        self.root = Path(working.name)
        self.still = self.root / "燕云角色.png"
        self.write_pose(self.still)
        self.library = CharacterLibrary(self.root / "角色库")

    @staticmethod
    def write_pose(path):
        pose = Image.new("RGBA", (96, 96))
        ImageDraw.Draw(pose).rectangle((26, 12, 69, 83), fill=(184, 61, 37, 255))
        pose.save(path)

    def test_single_transparent_still_applies_and_persists(self):
        prepared = prepare_character("", {"idle": self.still})
        identifier = self.library.publish(prepared)
        self.assertEqual(self.library.entries(), [(identifier, "燕云角色")])
        self.still.unlink()
        manifest, atlas = self.library.load(identifier)
        self.assertEqual(set(manifest.animations), {"idle"})
        frame = atlas.crop(manifest.animations["idle"].frames[0])
        self.assertEqual(frame.tobytes(), prepared.preview_atlas().crop(0).tobytes())
        self.assertEqual(frame.getpixel((0, 0))[3], 0)
        left, _, right, bottom = frame.getchannel("A").getbbox()
        self.assertLessEqual(abs((left + right) - frame.width), 1)
        self.assertEqual(frame.height - bottom, 10)

        session = Session.load("", date(2026, 1, 1), 100)
        session.preferences.character_id = identifier
        session.preferences.work_idle_seconds = 42
        restored = Session.load(session.dump(), date(2026, 1, 1), 200)
        self.assertEqual(restored.preferences.character_id, identifier)
        self.assertEqual(restored.preferences.work_idle_seconds, 42)

    def test_solid_backdrop_only_removes_edge_connected_pixels(self):
        green = (13, 250, 26)
        image = Image.new("RGB", (96, 96), green)
        draw = ImageDraw.Draw(image)
        draw.rectangle((16, 16, 79, 79), fill=(190, 30, 70))
        draw.rectangle((38, 38, 57, 57), fill=green)
        image.save(self.still)
        sprite = prepare_character("纯色底", {"idle": self.still}).preview_atlas().crop(0)
        self.assertEqual(sprite.getpixel((0, 0))[3], 0)
        self.assertEqual(sprite.getpixel((88, 88)), (*green, 255))

    def test_one_shot_clips_keep_frame_timings_and_return_to_their_poses(self):
        first = Image.new("RGB", (80, 80), (0, 240, 60))
        ImageDraw.Draw(first).rectangle((12, 10, 69, 71), fill=(214, 66, 42))
        second = first.copy()
        ImageDraw.Draw(second).rectangle((38, 28, 48, 55), fill=(254, 229, 108))
        movement = self.root / "动作.gif"
        first.save(movement, save_all=True, append_images=[second], duration=[90, 170], loop=0, optimize=False)
        prepared = prepare_character("动作测试", {"idle": self.still, "reading": self.still,
                                                "page_turn": movement, "typing_ready": self.still,
                                                "key_press": movement})
        manifest, _ = self.library.load(self.library.publish(prepared))
        scheduler = AnimationScheduler(manifest.animations)
        for name, fallback in (("page_turn", "reading"), ("key_press", "typing_ready")):
            with self.subTest(action=name):
                scheduler.play(name)
                first_index = scheduler.current_index()
                self.assertEqual(scheduler.interval_ms, 90)
                scheduler.advance()
                self.assertNotEqual(scheduler.current_index(), first_index)
                self.assertEqual(scheduler.interval_ms, 170)
                scheduler.advance()
                self.assertEqual(scheduler.name, fallback)

    def test_bad_replacement_leaves_existing_character_available(self):
        prepared = prepare_character("先前的角色", {"idle": self.still})
        identifier = self.library.publish(prepared)
        with self.assertRaisesRegex(CharacterImportError, "同时选择阅读"):
            prepare_character("后续版本", {"idle": self.still, "page_turn": self.still})
        with self.assertRaisesRegex(CharacterImportError, "至少两帧"):
            prepare_character("后续版本", {"idle": self.still, "reading": self.still, "page_turn": self.still})
        with self.assertRaisesRegex(CharacterImportError, "保存失败"):
            self.library.publish(replace(prepared, sheet=Image.new("RGBA", (1, 1))))
        self.assertEqual(self.library.entries(), [(identifier, "先前的角色")])
        self.assertEqual([path.name for path in self.library.root.iterdir()], [identifier])
        self.assertEqual(self.library.load(identifier)[0].display_name, "先前的角色")

    def test_rejects_an_opaque_image_with_inconsistent_corner_colors(self):
        image = Image.new("RGB", (96, 96), "white")
        ImageDraw.Draw(image).rectangle((48, 0, 95, 95), fill="black")
        image.save(self.still)
        with self.assertRaisesRegex(CharacterImportError, "四角底色不一致"):
            prepare_character("背景测试", {"idle": self.still})

    def test_named_folder_prepares_multiple_clips_in_one_import(self):
        self.write_pose(self.root / "IDLE.png")
        self.write_pose(self.root / "reading.PNG")
        self.write_pose(self.root / "reference.png")
        (self.root / "rest.png").mkdir()
        (self.root / "key_press.mp4").touch()
        sources = find_character_sources(self.root)
        self.assertEqual({action: path.name for action, path in sources.items()},
                         {"idle": "IDLE.png", "reading": "reading.PNG"})
        prepared = prepare_character("试装", sources)
        self.assertEqual(set(prepared.animations), {"idle", "reading"})

    def test_named_folder_requires_idle_and_reports_duplicate_actions(self):
        self.write_pose(self.root / "reading.png")
        with self.assertRaisesRegex(CharacterImportError, "没有找到.*idle.png"):
            find_character_sources(self.root)
        self.write_pose(self.root / "idle.png")
        (self.root / "idle.gif").touch()
        with self.assertRaisesRegex(CharacterImportError, "角色立绘或待机.*多个文件"):
            find_character_sources(self.root)

    def test_named_folder_reports_unreadable_directory(self):
        with self.assertRaisesRegex(CharacterImportError, "无法读取素材文件夹"):
            find_character_sources(self.root / "不存在")


class GenerationGuideTests(unittest.TestCase):
    def test_readme_and_copied_instruction_point_to_packaged_guide(self):
        repository = Path(__file__).resolve().parents[1]
        readme = (repository / "README.md").read_text(encoding="utf-8")
        guide = (repository / GENERATION_GUIDE).read_text(encoding="utf-8")
        self.assertIn(f"> {generation_instruction()}", readme.splitlines())
        selected_path = Path("D:/我的应用/燕云桌宠")
        self.assertIn(str(selected_path / GENERATION_GUIDE), generation_instruction(selected_path))
        documented_actions = {Path(row.split("`")[1]).stem for row in guide.splitlines() if row.startswith("| `")}
        self.assertEqual(documented_actions, set(ACTION_LABELS))


class WorkIdleTests(unittest.TestCase):
    def test_waiting_and_resuming_respect_the_configured_delay(self):
        self.assertFalse(work_idle_due(14.9, 0, 15, True))
        self.assertTrue(work_idle_due(15, 0, 15, True))
        self.assertFalse(work_idle_due(16, 16, 15, True))
        self.assertFalse(work_idle_due(60, 0, 0, True))
        self.assertFalse(work_idle_due(60, 0, 15, False))

    def test_work_idle_does_not_override_a_rest_or_drag_pose(self):
        self.assertEqual(active_scene("work", dragging=False, resting=False, idle_after_work=True), "idle")
        self.assertEqual(active_scene("work", dragging=False, resting=False, idle_after_work=False), "work")
        self.assertEqual(active_scene("study", dragging=False, resting=False, idle_after_work=True), "study")
        self.assertEqual(active_scene("work", dragging=False, resting=True, idle_after_work=True), "rest")
        self.assertEqual(active_scene("work", dragging=True, resting=True, idle_after_work=True), "dragging")

    def test_authored_poses_hide_fallback_props_while_builtin_rest_preserves_them(self):
        window = SimpleNamespace(_builtin=False, _scene="study", _scheduler=Mock())
        window._scheduler.has_clip.side_effect = {"reading": True, "typing_ready": False}.get
        self.assertIsNone(PetWindow._prop_bounds(window))
        window._scene = "work"
        self.assertEqual(PetWindow._prop_bounds(window), PROPS["work"])
        window._builtin, window._scene = True, "rest"
        self.assertEqual(PetWindow._prop_bounds(window), PROPS["rest"])
