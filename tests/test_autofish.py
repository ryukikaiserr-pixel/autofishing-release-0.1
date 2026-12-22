import importlib.machinery
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

import numpy as np


ROOT = Path(__file__).resolve().parents[1]


def load_autofish():
    for name in ("keyboard", "mss", "pydirectinput"):
        module = types.ModuleType(name)
        module.__spec__ = importlib.machinery.ModuleSpec(name, loader=None)
        if name == "pydirectinput":
            module.PAUSE = 0.1
            module.FAILSAFE = True
            module.mouseDown = mock.Mock()
            module.mouseUp = mock.Mock()
        sys.modules[name] = module
    with mock.patch("importlib.util.find_spec", return_value=object()):
        spec = importlib.util.spec_from_file_location("autofish_under_test", ROOT / "autofish.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


af = load_autofish()


class FakeClock:
    def __init__(self, now=0.0):
        self.now = now

    def time(self):
        return self.now

    def perf_counter(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class CoordinateTests(unittest.TestCase):
    def test_relative_point_follows_window_move(self):
        old = {"left": 100, "top": 50, "width": 1000, "height": 800}
        new = {"left": 500, "top": 200, "width": 1000, "height": 800}
        rel = af.point_to_relative(old, 600, 450)
        x, y = af.point_from_relative(new, rel)
        self.assertAlmostEqual(x, 1000)
        self.assertAlmostEqual(y, 600)

    def test_legacy_absolute_point_is_migrated_once(self):
        old = {"left": 100, "top": 50, "width": 1000, "height": 800}
        new = {"left": 500, "top": 200, "width": 1000, "height": 800}
        cfg = dict(af.DEFAULTS)
        cfg["click_pos"] = [600, 450]
        cfg["click_rel"] = None
        bot = af.FishBot(cfg, {}, lambda _line: None)
        bot.rect = old
        with mock.patch.object(af, "save_cfg"):
            self.assertTrue(bot._migrate_click_pos(new))
        self.assertEqual(cfg["click_rel"], af.point_to_relative(old, 600, 450))

    def test_invalid_relative_point_is_rejected(self):
        rect = {"left": 0, "top": 0, "width": 1000, "height": 800}
        cfg = dict(af.DEFAULTS)
        cfg["click_rel"] = [2.0, 0.5]
        bot = af.FishBot(cfg, {}, lambda _line: None)
        self.assertFalse(bot._migrate_click_pos(rect))

    def test_move_uses_relative_point_in_current_window(self):
        rect = {"left": 500, "top": 200, "width": 1000, "height": 800}
        cfg = dict(af.DEFAULTS)
        cfg["click_rel"] = [0.5, 0.5]
        bot = af.FishBot(cfg, {}, lambda _line: None)
        bot.rect = rect
        with mock.patch.object(af, "move_cursor") as move, mock.patch.object(af.time, "sleep"):
            self.assertTrue(bot.move_to_click_pos())
        move.assert_called_once_with(1000.0, 600.0)


class BiteDetectionTests(unittest.TestCase):
    def test_pink_marker_is_counted(self):
        region = np.full((100, 100, 3), (30, 60, 120), dtype=np.uint8)
        base = af.redness(region)
        region[20:40, 20:40] = (220, 30, 40)
        count = af.new_red_pixels(region, base)
        self.assertGreaterEqual(count, 300)

    def test_orangeHairIsIgnored(self):
        region = np.full((100, 100, 3), (30, 60, 120), dtype=np.uint8)
        base = af.redness(region)
        region[20:40, 20:40] = (200, 100, 20)
        self.assertEqual(af.new_red_pixels(region, base), 0)

    def test_fish_card_requires_two_symmetric_edges(self):
        image = np.full((200, 400, 3), 100, dtype=np.uint8)
        band = slice(96, 122)
        image[band, 90:96] = 180
        image[band, 304:310] = 180
        self.assertTrue(af.has_fish_card(image))
        self.assertFalse(af.has_fish_card(np.full_like(image, 100)))


class ReelOutcomeTests(unittest.TestCase):
    def classify(self, last, maximum, inactive, active=True, duration=10.0, timeout=False):
        return af.classify_reel(last, maximum, inactive, active, duration, timeout, 0.35, 2.0)

    def test_full_progress_is_caught(self):
        self.assertEqual(self.classify(0.9, 0.9, 0.1), "caught")

    def test_low_final_progress_is_escaped(self):
        self.assertEqual(self.classify(0.2, 0.6, 0.1), "escaped")

    def test_long_gray_tail_is_escaped(self):
        self.assertEqual(self.classify(0.6, 0.6, 2.1), "escaped")

    def test_unknown_is_not_counted_as_caught(self):
        self.assertEqual(self.classify(0.6, 0.6, 0.1), "unknown")

    def test_short_or_unseen_reel_is_incomplete(self):
        self.assertEqual(self.classify(0.9, 0.9, 0.1, active=False), "incomplete")
        self.assertEqual(self.classify(0.9, 0.9, 0.1, duration=2.0), "incomplete")
        self.assertEqual(self.classify(0.9, 0.9, 0.1, timeout=True), "incomplete")


class CycleTests(unittest.TestCase):
    def make_bot(self, result):
        cfg = dict(af.DEFAULTS)
        cfg["pre_cast_delay"] = 0
        cfg["cast_settle"] = [0, 0]
        cfg["after_card_delay"] = 0
        bot = af.FishBot(cfg, {"caught": 0}, lambda _line: None)
        bot.rect = {"left": 0, "top": 0, "width": 1000, "height": 800}
        bot.sleep = mock.Mock()
        bot.cast_rod = mock.Mock(return_value=True)
        bot.take_baseline = mock.Mock(return_value=object())
        bot.wait_for_bite = mock.Mock(return_value={"x0": 0})
        bot.play = mock.Mock(return_value=result)
        bot.close_fish_card = mock.Mock(return_value=True)
        return bot

    def run_cycle(self, bot):
        with mock.patch.object(af, "has_fish_card", return_value=False), \
                mock.patch.object(af, "grab", return_value=None):
            return bot.cycle(None)

    def test_escaped_fish_never_opens_catch_card_flow(self):
        bot = self.make_bot("escaped")
        self.assertFalse(self.run_cycle(bot))
        bot.close_fish_card.assert_not_called()
        self.assertEqual(bot.state["caught"], 0)

    def test_unknown_result_never_opens_catch_card_flow(self):
        bot = self.make_bot("unknown")
        self.assertFalse(self.run_cycle(bot))
        bot.close_fish_card.assert_not_called()
        self.assertEqual(bot.state["caught"], 0)

    def test_caught_fish_runs_catch_card_flow_once(self):
        bot = self.make_bot("caught")
        self.assertTrue(self.run_cycle(bot))
        bot.close_fish_card.assert_called_once()
        self.assertEqual(bot.state["caught"], 1)


class PlayLoopTests(unittest.TestCase):
    def test_stationary_gray_box_after_active_is_escaped(self):
        class Clock:
            now = 0.0

            def perf_counter(self):
                return self.now

            def sleep(self, seconds):
                self.now += seconds

        clock = Clock()
        cfg = dict(af.DEFAULTS)
        cfg["start_click_delay"] = [0, 0]
        cfg["gray_retry_delay"] = 0.01
        cfg["gray_miss_time"] = 0.05
        cfg["end_timeout"] = 0.01
        cfg["end_confirm"] = 0
        bot = af.FishBot(cfg, {}, mock.Mock())
        bot.rect = {"left": 0, "top": 0, "width": 1000, "height": 800}
        bot.sleep = clock.sleep
        bot.dump_diag = mock.Mock()
        geo = {"x0": 100, "x1": 500, "by0": 400, "by1": 450, "ty0": 440, "ty1": 450}
        reads = {"count": 0}

        def fake_grab(_sct, _region):
            clock.sleep(0.01)
            return None

        def fake_read(_image, _geo):
            reads["count"] += 1
            if reads["count"] <= 3:
                return True, 50.0, 50.0, 10, True
            return True, 60.0, 50.0, 10, False

        controller = mock.Mock()
        controller.update.return_value = False
        with mock.patch.object(af.time, "perf_counter", clock.perf_counter), \
                mock.patch.object(af.time, "sleep", clock.sleep), \
                mock.patch.object(af, "grab", side_effect=fake_grab), \
                mock.patch.object(af, "find_minigame", return_value=geo), \
                mock.patch.object(af, "read_minigame", side_effect=fake_read), \
                mock.patch.object(af, "read_progress", return_value=0.5), \
                mock.patch.object(af, "read_chest", return_value=None), \
                mock.patch.object(af, "SmartController", return_value=controller), \
                mock.patch.object(af, "click"):
            result = bot.play(None, geo)
        self.assertEqual(result, "escaped")
        self.assertEqual(bot.state["escapes"], 1)
        bot.dump_diag.assert_called_once_with("ca_thoat")


class ChestDetectionTests(unittest.TestCase):
    def test_gold_chest_is_found_at_its_static_position(self):
        image = np.full((100, 200, 3), (20, 20, 20), dtype=np.uint8)
        image[20:60, 120:150] = (210, 170, 40)
        geo = {"by0": 0, "by1": 100, "ty0": 90, "ty1": 100}
        chest = af.read_chest(image, geo)
        self.assertIsNotNone(chest)
        self.assertAlmostEqual(chest[0], 135, delta=2)
        self.assertEqual(chest[1], 30)

    def test_blue_fish_and_small_speck_are_not_chest(self):
        geo = {"by0": 0, "by1": 100, "ty0": 90, "ty1": 100}
        blue = np.full((100, 200, 3), (20, 20, 20), dtype=np.uint8)
        blue[20:60, 120:150] = (40, 80, 220)
        self.assertIsNone(af.read_chest(blue, geo))
        speck = blue.copy()
        speck[30:32, 130:132] = (210, 170, 40)
        self.assertIsNone(af.read_chest(speck, geo))

    def test_controller_retarget_and_large_jump_reset_filter(self):
        ctrl = af.SmartController("increase", 100, 0.05)
        ctrl.update(10.0, 10.0, 0.0)
        ctrl.retarget()
        self.assertIsNone(ctrl.fish.x)
        ctrl.update(10.0, 10.0, 0.01)
        ctrl.update(90.0, 10.0, 0.02)
        self.assertEqual(ctrl.fish.v, 0.0)


class ChestPriorityTests(unittest.TestCase):
    def test_chest_is_prioritized_then_fish_resumes(self):
        clock = FakeClock()
        cfg = dict(af.DEFAULTS)
        cfg.update({
            "start_click_delay": [0, 0],
            "chest_enabled": True,
            "chest_hold": 0.05,
            "chest_travel_grace": 1.0,
            "chest_min_progress": 0.0,
            "chest_max_grabs": 1,
            "end_timeout": 0.01,
            "end_confirm": 0,
        })
        bot = af.FishBot(cfg, {}, mock.Mock())
        bot.rect = {"left": 0, "top": 0, "width": 1000, "height": 800}
        bot.sleep = clock.sleep
        bot.dump_diag = mock.Mock()
        geo = {"x0": 100, "x1": 500, "by0": 400, "by1": 450, "ty0": 440, "ty1": 450}
        reads = {"count": 0}

        def fake_grab(_sct, _region):
            clock.sleep(0.01)
            return None

        def fake_read(_image, _geo):
            reads["count"] += 1
            if reads["count"] <= 30:
                return True, 80.0, 50.0, 10, True
            return False, None, None, 0, False

        controller = mock.Mock()
        controller.update.return_value = False
        with mock.patch.object(af.time, "perf_counter", clock.perf_counter), \
                mock.patch.object(af.time, "sleep", clock.sleep), \
                mock.patch.object(af, "grab", side_effect=fake_grab), \
                mock.patch.object(af, "find_minigame", return_value=geo), \
                mock.patch.object(af, "read_minigame", side_effect=fake_read), \
                mock.patch.object(af, "read_progress", return_value=0.5), \
                mock.patch.object(af, "read_chest", return_value=(50.0, 10)), \
                mock.patch.object(af, "SmartController", return_value=controller), \
                mock.patch.object(af, "click"):
            bot.play(None, geo)
        targets = [call.args[0] for call in controller.update.call_args_list]
        self.assertIn(50.0, targets)
        self.assertIn(80.0, targets)
        self.assertEqual(bot.state["chests"], 1)
        self.assertGreaterEqual(controller.retarget.call_count, 2)


class CriticalFlowTests(unittest.TestCase):
    def make_bot(self, cfg=None):
        cfg = dict(cfg or af.DEFAULTS)
        bot = af.FishBot(cfg, {}, mock.Mock())
        bot.rect = {"left": 0, "top": 0, "width": 1000, "height": 800}
        return bot

    def test_cast_verified_releases_and_counts(self):
        clock = FakeClock()
        cfg = dict(af.DEFAULTS)
        cfg.update({"click_rel": [0.5, 0.5], "cast_hold": 0.03, "cast_attempts": 1})
        bot = self.make_bot(cfg)
        bot.sleep = clock.sleep
        with mock.patch.object(af.time, "perf_counter", clock.perf_counter), \
                mock.patch.object(af.time, "sleep", clock.sleep), \
                mock.patch.object(af, "move_cursor"), \
                mock.patch.object(af, "grab", return_value=None), \
                mock.patch.object(af, "meter_score", return_value=100):
            result = bot.cast_rod(None)
        self.assertTrue(result)
        self.assertEqual(bot.state["casts"], 1)

    def test_bite_requires_two_frames_then_clicks(self):
        clock = FakeClock(10.0)
        cfg = dict(af.DEFAULTS)
        cfg.update({"wait_timeout": 1.0, "bite_confirm": 2, "bite_auto": False})
        bot = self.make_bot(cfg)
        bot.sleep = clock.sleep
        bot.red_region = mock.Mock(return_value=object())
        bot.bite_count = mock.Mock(side_effect=[200, 200])
        bot.bite_limit = mock.Mock(return_value=100)
        bot.wait_for_bar = mock.Mock(return_value={"x0": 0})
        bot.move_to_click_pos = mock.Mock(return_value=True)
        bot.watchdog = mock.Mock(return_value=False)
        with mock.patch.object(af.time, "time", clock.time), \
                mock.patch.object(af, "grab", return_value=None), \
                mock.patch.object(af, "find_minigame", return_value=None), \
                mock.patch.object(af, "has_fish_card", return_value=False), \
                mock.patch.object(af, "click") as click:
            geo = bot.wait_for_bite(None, object())
        self.assertEqual(geo, {"x0": 0})
        click.assert_called_once()
        self.assertEqual(bot.state["bites"], 1)

    def test_card_not_seen_does_not_click_twice(self):
        clock = FakeClock()
        cfg = dict(af.DEFAULTS)
        cfg.update({"after_game_delay": 0, "card_gap": 0.1})
        bot = self.make_bot(cfg)
        bot.sleep = clock.sleep
        bot.move_to_click_pos = mock.Mock(return_value=True)
        bot.dump_diag = mock.Mock()
        with mock.patch.object(af.time, "time", clock.time), \
                mock.patch.object(af, "grab", return_value=None), \
                mock.patch.object(af, "has_fish_card", return_value=False), \
                mock.patch.object(af, "click") as click:
            result = bot.close_fish_card(None)
        self.assertFalse(result)
        click.assert_called_once()
        bot.dump_diag.assert_called_once_with("khong_thay_bang_ca")

    def test_card_seen_then_closed(self):
        clock = FakeClock()
        cfg = dict(af.DEFAULTS)
        cfg.update({"after_game_delay": 0, "card_gap": 0.1})
        bot = self.make_bot(cfg)
        bot.sleep = clock.sleep
        bot.move_to_click_pos = mock.Mock(return_value=True)
        with mock.patch.object(af.time, "time", clock.time), \
                mock.patch.object(af, "grab", return_value=None), \
                mock.patch.object(af, "has_fish_card", side_effect=[False, True, False, False]), \
                mock.patch.object(af, "click") as click:
            result = bot.close_fish_card(None)
        self.assertTrue(result)
        self.assertEqual(click.call_count, 2)

    def test_format_elapsed(self):
        self.assertEqual(af.format_elapsed(0), "00:00:00")
        self.assertEqual(af.format_elapsed(3661), "01:01:01")
        self.assertEqual(af.format_elapsed(-5), "00:00:00")


class LogTests(unittest.TestCase):
    def test_log_is_written_only_when_requested(self):
        with TemporaryDirectory() as tmp:
            self.assertEqual(list(Path(tmp).glob("*.log")), [])
            path = af.save_log(["one", "two"], tmp)
            self.assertTrue(Path(path).exists())
            self.assertEqual(Path(path).read_text(encoding="utf-8"), "one\ntwo")
            self.assertEqual(len(list(Path(tmp).glob("*.log"))), 1)
        self.assertFalse(hasattr(af, "file_log"))


class ConfigTests(unittest.TestCase):
    def test_current_defaults_have_safety_fields(self):
        self.assertEqual(af.CFG_VERSION, 8)
        self.assertIn("click_rel", af.DEFAULTS)
        self.assertIn("bite_confirm", af.DEFAULTS)
        self.assertIn("end_confirm", af.DEFAULTS)
        self.assertIn("chest_enabled", af.DEFAULTS)
        self.assertIn("chest_hold", af.DEFAULTS)
        self.assertLess(af.DEFAULTS["bite_threshold"], 200)


if __name__ == "__main__":
    unittest.main()
