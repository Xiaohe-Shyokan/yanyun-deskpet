from dataclasses import replace
from datetime import date
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call, patch
from zipfile import ZipFile

from PIL import Image, ImageDraw

from yanyun_deskpet.packages.character_import import (ACTION_LABELS, GENERATION_GUIDE, CharacterImportError,
                                                     CharacterLibrary, find_character_sources,
                                                     generation_instruction, prepare_character)
from yanyun_deskpet.packages.petgen_manifest import AnimationSpec
from yanyun_deskpet.runtime.animation import AnimationScheduler, active_scene, motion_fallbacks, press_clip, work_idle_due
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

    def write_turn(self, strokes, durations):
        frames = []
        for offset in strokes:
            frame = Image.new("RGB", (80, 80), (0, 240, 60))
            draw = ImageDraw.Draw(frame)
            draw.rectangle((12, 10, 69, 71), fill=(214, 66, 42))
            draw.rectangle((21 + offset, 27, 31 + offset, 52), fill=(254, 229, 108))
            frames.append(frame)
        path = self.root / "翻书.gif"
        frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, optimize=False)
        return path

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
        movement = self.write_turn(range(10), [90, 170, *([100] * 8)])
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
                for _ in range(9):
                    scheduler.advance()
                self.assertEqual(scheduler.name, fallback)

    def test_page_turn_rejects_short_flash_and_repeated_images(self):
        for offsets, durations, message in (
            (range(3), [400] * 3, "至少 1 秒、至少 8 帧"),
            (range(10), [60] * 10, "至少 1 秒、至少 8 帧"),
            ((0, 1) * 5, [120] * 10, "至少 8 帧不同"),
        ):
            with self.subTest(message=message), self.assertRaisesRegex(CharacterImportError, message):
                prepare_character("翻页检查", {"idle": self.still, "reading": self.still,
                                                "page_turn": self.write_turn(offsets, durations)})

    def test_hand_pose_can_be_a_still_and_keeps_desk_alignment(self):
        work_sources = {}
        for action, hand in (("typing_ready", None), ("key_press_left", (12, 17, 37, 26)),
                             ("key_press_right", (58, 17, 83, 26))):
            canvas = Image.new("RGBA", (96, 96))
            draw = ImageDraw.Draw(canvas)
            draw.rectangle((29, 39, 66, 87), fill="teal")
            if hand is not None:
                draw.rectangle(hand, fill="orange")
            path = self.root / f"{action}.png"
            canvas.save(path)
            work_sources[action] = path
        prepared = prepare_character("工作", {"idle": self.still, **work_sources})
        atlas = prepared.preview_atlas()
        ready, left, right = (atlas.crop(prepared.animations[name].frames[0]) for name in work_sources)
        desk_box = (0, 116, 176, 176)
        self.assertEqual(ready.crop(desk_box).tobytes(), left.crop(desk_box).tobytes())
        self.assertEqual(ready.crop(desk_box).tobytes(), right.crop(desk_box).tobytes())
        self.assertNotEqual(left.tobytes(), right.tobytes())
        scheduler = AnimationScheduler(prepared.animations)
        scheduler.play("key_press_left")
        self.assertEqual(scheduler.interval_ms, 180)
        scheduler.advance()
        self.assertEqual(scheduler.name, "typing_ready")

    def test_default_still_gets_motion_without_moving_the_feet(self):
        prepared = prepare_character("缺省动作", {"idle": self.still})
        clips, frames = motion_fallbacks(prepared.animations, prepared.preview_atlas(), prepared.frame_spec.frame_count)
        for action in ("idle", "dragging"):
            self.assertGreater(len({frames[index].tobytes() for index in clips[action].frames}), 1)
            self.assertTrue(clips[action].loop)
        self.assertEqual(len({frames[index].getbbox()[3] for index in clips["idle"].frames}), 1)

    def test_bad_replacement_leaves_existing_character_available(self):
        prepared = prepare_character("先前的角色", {"idle": self.still})
        identifier = self.library.publish(prepared)
        with self.assertRaisesRegex(CharacterImportError, "同时选择阅读"):
            prepare_character("后续版本", {"idle": self.still, "page_turn": self.still})
        with self.assertRaisesRegex(CharacterImportError, "至少 1 秒、至少 8 帧"):
            prepare_character("后续版本", {"idle": self.still, "reading": self.still, "page_turn": self.still})
        with self.assertRaisesRegex(CharacterImportError, "保存失败"):
            self.library.publish(replace(prepared, sheet=Image.new("RGBA", (1, 1))))
        self.assertEqual(self.library.entries(), [(identifier, "先前的角色")])
        self.assertEqual([path.name for path in self.library.root.iterdir()], [identifier])
        self.assertEqual(self.library.load(identifier)[0].display_name, "先前的角色")

    def test_share_keeps_art_and_animation_timings_without_adding_duplicates(self):
        turn = self.write_turn(range(10), [90, 170, *([100] * 8)])
        prepared = prepare_character("送给朋友的桌宠", {"idle": self.still, "reading": self.still, "page_turn": turn})
        identifier = self.library.publish(prepared)
        (self.library.root / identifier / "session.json").write_text("local user preferences", encoding="utf-8")
        package = self.root / "分享.ydpet"
        self.library.export_package(identifier, package)
        with ZipFile(package) as bundle:
            self.assertCountEqual(bundle.namelist(), ["package.json", "pet.json", "sprite.png"])

        recipient = CharacterLibrary(self.root / "朋友的角色库")
        self.assertEqual(recipient.import_package(package), identifier)
        self.assertEqual(recipient.import_package(package), identifier)
        self.assertEqual(self.library.import_package(package), identifier)
        self.assertEqual(recipient.entries(), [(identifier, "送给朋友的桌宠")])
        manifest, atlas = recipient.load(identifier)
        self.assertEqual(manifest.animations, prepared.animations)
        original = prepared.preview_atlas()
        for clip in manifest.animations.values():
            for index in clip.frames:
                self.assertEqual(atlas.crop(index).tobytes(), original.crop(index).tobytes())

    def test_export_failure_preserves_previous_package_and_cleans_temporary_file(self):
        identifier = self.library.publish(prepare_character("导出测试", {"idle": self.still}))
        package = self.root / "分享.ydpet"
        self.library.export_package(identifier, package)
        contents = package.read_bytes()
        with patch.object(Path, "replace", side_effect=PermissionError):
            with self.assertRaisesRegex(CharacterImportError, "角色包导出失败"):
                self.library.export_package(identifier, package)
        self.assertEqual(package.read_bytes(), contents)
        self.assertEqual(list(self.root.glob(".ydpet-*.tmp")), [])

    def test_invalid_package_keeps_existing_library(self):
        original = self.library.publish(prepare_character("已有角色", {"idle": self.still}))
        package = self.root / "损坏.ydpet"
        package.write_bytes(b"not a zip archive")
        with self.assertRaisesRegex(CharacterImportError, "无法读取这个角色包"):
            self.library.import_package(package)
        self.library.export_package(original, package)
        with ZipFile(package, "a") as bundle:
            bundle.writestr("extra.txt", b"unexpected resource")
        with self.assertRaisesRegex(CharacterImportError, "文件清单不正确"):
            self.library.import_package(package)
        self.assertEqual(self.library.entries(), [(original, "已有角色")])
        self.assertEqual([path.name for path in self.library.root.iterdir()], [original])

    def test_package_with_same_id_and_different_content_cannot_replace_role(self):
        original = self.library.publish(prepare_character("保留原角色", {"idle": self.still}))
        package = self.root / "同一角色.ydpet"
        self.library.export_package(original, package)
        with ZipFile(package) as bundle:
            manifest = json.loads(bundle.read("pet.json"))
            index, sprite = bundle.read("package.json"), bundle.read("sprite.png")
        manifest["displayName"] = "不同的角色"
        with ZipFile(package, "w") as bundle:
            bundle.writestr("package.json", index)
            bundle.writestr("pet.json", json.dumps(manifest))
            bundle.writestr("sprite.png", sprite)
        with self.assertRaisesRegex(CharacterImportError, "编号已被不同的角色素材使用"):
            self.library.import_package(package)
        self.assertEqual(self.library.entries(), [(original, "保留原角色")])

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
        with self.assertRaisesRegex(CharacterImportError, "站姿呼吸或角色立绘.*多个文件"):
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

    def test_installed_reference_folder_contains_playable_variants(self):
        examples = Path(__file__).resolve().parents[1] / "examples" / "motion-reference"
        prepared = prepare_character("动作参考", find_character_sources(examples))
        expected = set(ACTION_LABELS) - {"rest", "key_press"}
        self.assertEqual(set(prepared.animations), expected)
        turn = prepared.animations["page_turn"]
        self.assertGreaterEqual(sum(turn.frame_durations_ms), 1000)
        self.assertEqual(turn.fallback, "reading")
        for name in ("idle", "idle_folded", "idle_scabbard", "dragging", "dragging_startled", "dragging_dangle"):
            self.assertTrue(prepared.animations[name].loop)
            self.assertGreaterEqual(len(prepared.animations[name].frames), 8)

    def test_revised_pose_reference_folders_can_be_imported_separately(self):
        examples = Path(__file__).resolve().parents[1] / "examples" / "pose-references"
        reading_actions = {"idle", "reading", "page_turn", "typing_ready", "key_press_left", "key_press_right"}
        for name in ("kneeling", "side-lying"):
            with self.subTest(pose=name):
                clips = prepare_character(name, find_character_sources(examples / name)).animations
                self.assertEqual(set(clips), reading_actions)
                self.assertTrue(clips["reading"].loop)
                self.assertGreater(len(clips["reading"].frames), 1)
                self.assertEqual(len(clips["page_turn"].frames), 24)
                self.assertEqual(sum(clips["page_turn"].frame_durations_ms), 1440)
                self.assertEqual(clips["page_turn"].fallback, "reading")
        for name in ("chenyin", "dufeng"):
            with self.subTest(pose=name):
                clips = prepare_character(name, find_character_sources(examples / name)).animations
                self.assertEqual(set(clips), {"idle"})
                self.assertTrue(clips["idle"].loop)
                self.assertGreater(len(clips["idle"].frames), 1)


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
        self.assertIsNone(PetWindow._prop_bounds(window))
        window._builtin, window._scene = True, "rest"
        self.assertEqual(PetWindow._prop_bounds(window), PROPS["rest"])

    def test_legacy_three_frame_turn_keeps_reading_pose_but_does_not_flash(self):
        scheduler = AnimationScheduler({"idle": AnimationSpec((0,), 5, True, "idle"),
                                        "reading": AnimationSpec((1,), 5, True, "idle"),
                                        "page_turn": AnimationSpec((2, 3, 4), 8, False, "reading")})
        self.assertTrue(scheduler.has_clip("reading"))
        self.assertFalse(scheduler.has_clip("page_turn"))

    def test_work_input_alternates_hand_clips_and_can_clear_feedback(self):
        ready, left, right = (AnimationSpec((index,), 5, index == 0, "typing_ready") for index in range(3))
        scheduler = AnimationScheduler({"typing_ready": ready, "key_press_left": left, "key_press_right": right})
        window = SimpleNamespace(_preferences=SimpleNamespace(mode="work"), _resting=False, _dragging=False,
                                 _scene="work", _hand=1, _scheduler=scheduler, _update_scene=Mock(),
                                 _play_clip=Mock(wraps=scheduler.play), update=Mock())
        PetWindow.react_to_key(window)
        PetWindow.react_to_key(window)
        PetWindow.clear_key_feedback(window)
        self.assertEqual(window._play_clip.call_args_list,
                         [call("key_press_left"), call("key_press_right"), call("typing_ready")])
        legacy = AnimationScheduler({"typing_ready": ready, "key_press": left})
        self.assertEqual(press_clip(legacy, 1), "key_press")

    def test_motion_choices_survive_restart(self):
        session = Session.load("", date(2026, 1, 1), 100)
        session.preferences.character_pose = "idle_scabbard"
        session.preferences.drag_pose = "dragging_startled"
        reloaded = Session.load(session.dump(), date(2026, 1, 1), 101)
        self.assertEqual(reloaded.preferences.character_pose, "idle_scabbard")
        self.assertEqual(reloaded.preferences.drag_pose, "dragging_startled")
