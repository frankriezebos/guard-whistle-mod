from array import array
import json
from pathlib import Path
import queue
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import wave

from whistle import ALL_APPS, App, AudioPlayer, DEFAULT_SETTINGS, DoorTimer, KeyboardHook, KeyPressFilter, SplitPlayer, SplitSequence, application_choices, decode_audio, load_settings, make_default_whistle, same_application, save_settings, validate_audio


class WhistleTests(unittest.TestCase):
    def test_application_choices_show_titles_and_disambiguate_executables(self):
        windows = [
            ("Train Simulator", r"C:\Games\RailWorks64.exe"),
            ("Train Simulator", r"C:\Other\RailWorks64.exe"),
            ("Scenario Editor", r"C:\Games\RailWorks64.exe"),
            ("Scenario Editor", r"c:\games\railworks64.exe"),
        ]
        choices = application_choices(windows, "")
        self.assertEqual(len(choices), 3)
        self.assertEqual(choices["Scenario Editor - RailWorks64.exe"], r"C:\Games\RailWorks64.exe")
        self.assertEqual(choices[r"Train Simulator - RailWorks64.exe - C:\Games\RailWorks64.exe"],
                         r"C:\Games\RailWorks64.exe")
        self.assertEqual(choices[r"Train Simulator - RailWorks64.exe - C:\Other\RailWorks64.exe"],
                         r"C:\Other\RailWorks64.exe")
        missing = application_choices(windows, r"C:\Closed\game.exe")
        self.assertEqual(missing["game.exe (not currently open)"], r"C:\Closed\game.exe")

    def test_application_selection_saves_executable_path_and_survives_refresh(self):
        app = App.__new__(App)
        app.settings = {"target": r"C:\Games\RailWorks64.exe"}
        app.target = SimpleNamespace(get=Mock(return_value=ALL_APPS), set=Mock())
        app.applications = {}
        app.status = Mock()
        app.release_key = Mock()
        app.update_status = Mock()
        app.persist = Mock()
        with patch("whistle.running_applications", return_value=(
            [("Train Simulator", r"C:\Games\RailWorks64.exe"), ("Editor", r"C:\Other\editor.exe")], 0
        )):
            app.refresh_applications()
        app.target.set.assert_called_with("Train Simulator - RailWorks64.exe")
        app.target.get.return_value = "Editor - editor.exe"
        app.change_target()
        self.assertEqual(app.settings["target"], r"C:\Other\editor.exe")
        app.persist.assert_called_once()
        with patch("whistle.running_applications", return_value=([], 0)):
            app.refresh_applications()
        app.target.set.assert_called_with("editor.exe (not currently open)")
        self.assertEqual(app.application_paths["editor.exe (not currently open)"], r"C:\Other\editor.exe")

    def test_key_fires_once_until_released(self):
        keys = KeyPressFilter()
        self.assertEqual(keys.process(0x100, 66, 66, True), "down")
        self.assertIsNone(keys.process(0x100, 66, 66, True))
        self.assertEqual(keys.process(0x101, 66, 66, True), "up")
        self.assertEqual(keys.process(0x100, 66, 66, True), "down")
        self.assertIsNone(keys.process(0x100, 67, 66, True))
        self.assertEqual(keys.process(0x101, 66, 67, False), "up")
        self.assertIsNone(keys.process(0x100, 66, 66, False))
        self.assertIsNone(keys.process(0x100, 65, 66, True, True))
        self.assertNotIn(65, keys.held)
        self.assertEqual(keys.process(0x100, 84, 66, False, True), "down")
        self.assertIsNone(keys.process(0x100, 84, 66, False, True))
        self.assertEqual(keys.process(0x101, 84, 66, False, False), "up")

    def test_missed_release_is_recovered_and_key_can_be_pressed_again(self):
        keys = KeyPressFilter()
        self.assertEqual(keys.process(0x100, 66, 66, True), "down")
        app = App.__new__(App)
        app.active_key = 66
        app.active_focus = None
        app.key_up_checks = 0
        app.hook = SimpleNamespace(forget_key=keys.forget)
        sequence = SplitSequence([b"AAAA", b"BBBB", b"CCCC"])
        sequence.press("key")
        app.split_player = SimpleNamespace(sequence=sequence)
        app.status = Mock()
        with patch("whistle.user32.GetAsyncKeyState", side_effect=[0, -32768, 0, 0]):
            app.check_key_state()
            app.check_key_state()
            app.check_key_state()
            self.assertEqual(app.active_key, 66)
            self.assertEqual(sequence.render(3), b"AAAA" + b"BBBB" * 2)
            app.check_key_state()
        self.assertIsNone(app.active_key)
        self.assertEqual(sequence.render(2), b"CCCC" + bytes(4))
        self.assertEqual(keys.process(0x100, 66, 66, True), "down")

    def test_timer_notification_window_and_restart(self):
        timer = DoorTimer()
        self.assertIsNone(timer.display(1))
        timer.start(100)
        self.assertIn("30.0s remaining", timer.display(100)[0])
        self.assertNotIn("WHISTLE", timer.display(122.999)[0])
        self.assertIn("SOUND WHISTLE NOW", timer.display(123)[0])
        self.assertIn("SOUND WHISTLE NOW", timer.display(125.999)[0])
        self.assertIn("window passed", timer.display(126)[0])
        self.assertIn("window passed", timer.display(129.999)[0])
        self.assertIn("30-second timer finished", timer.display(130)[0])
        timer.start(126)
        self.assertIn("remaining", timer.display(126)[0])
        self.assertIsNone(timer.display(158))

    def test_targeted_whistle_and_tsc_timer_check_foreground(self):
        app = App.__new__(App)
        app.events = queue.SimpleQueue()
        app.root = Mock()
        app.hook = SimpleNamespace(key=66, overflow=threading.Event())
        app.settings = {"enabled": True, "timer": True, "target": r"C:\Games\RailWorks64.exe", "mode": "split"}
        app.active_key = None
        app.active_focus = None
        app.key_up_checks = 0
        app.split_player = SimpleNamespace(sequence=Mock())
        app.status = Mock()
        app.start_door_timer = Mock()
        app.update_door_timer = Mock()
        app.check_key_state = Mock()
        app.events.put(("down", 66, 1, 10, 100))
        app.events.put(("down", 66, 1, 10, 101))
        app.events.put(("up", 66))
        app.events.put(("down", 84, 1, 10, 102))
        app.events.put(("down", 84, 1, 10, 103))
        app.events.put(("down", 66, 1, 10, 104))
        with patch("whistle.foreground_image", side_effect=[
            r"C:\Other\RailWorks64.exe", r"C:\Games\RailWorks64.exe",
            r"C:\Games\RailWorks64.exe", r"C:\Games\Other.exe", OSError("access denied"),
        ]):
            app.process_events()
        app.split_player.sequence.press.assert_called_once_with("key")
        app.split_player.sequence.release.assert_called_once_with("key")
        app.start_door_timer.assert_called_once_with(102)
        self.assertIn("access denied", app.status.set.call_args.args[0])
        self.assertFalse(same_application(r"C:\Other\RailWorks64.exe", r"C:\Games\RailWorks64.exe"))

    def test_targeted_sound_stops_when_focus_changes(self):
        app = App.__new__(App)
        app.active_key = 66
        app.active_focus = (1, 10)
        app.key_up_checks = 0
        app.split_player = SimpleNamespace(sequence=Mock())
        app.status = Mock()
        with patch("whistle.foreground_identity", return_value=(2, 20)):
            app.check_key_state()
        self.assertIsNone(app.active_key)
        app.split_player.sequence.release.assert_called_once_with("key")

    def test_input_overflow_drops_pending_events_and_releases_sound(self):
        events = queue.Queue(maxsize=1)
        hook = KeyboardHook.__new__(KeyboardHook)
        hook.events = events
        hook.overflow = threading.Event()
        hook.filter_lock = threading.Lock()
        hook.key_filter = KeyPressFilter()
        hook.key_filter.process(0x100, 66, 66, True)
        hook.emit(("down", 66, 1, 10, 0))
        hook.emit(("up", 66))
        self.assertTrue(hook.overflow.is_set())
        app = App.__new__(App)
        app.hook = hook
        app.events = events
        app.active_key = 66
        app.active_focus = None
        app.key_up_checks = 0
        app.split_player = SimpleNamespace(sequence=Mock())
        app.door_timer = DoorTimer()
        app.door_timer.start(0)
        app.door_overlay = None
        app.status = Mock()
        app.recover_input_overflow()
        self.assertTrue(events.empty())
        self.assertFalse(hook.overflow.is_set())
        self.assertIsNone(app.active_key)
        self.assertIsNone(app.door_timer.started)
        app.split_player.sequence.release.assert_called_once_with("key")
        self.assertEqual(hook.key_filter.process(0x100, 66, 66, True), "down")

    def test_split_sequence_loops_and_finishes_on_release(self):
        sequence = SplitSequence([b"AAAA" * 2, b"BBBB" * 2, b"CCCC" * 2])
        sequence.press("key")
        self.assertEqual(sequence.render(7), b"AAAA" * 2 + b"BBBB" * 5)
        sequence.release("key")
        self.assertEqual(sequence.render(3), b"CCCC" * 2 + bytes(4))

    def test_released_pending_presses_do_not_replay_after_first_whistle(self):
        sequence = SplitSequence([b"AAAA" * 2, b"BBBB", b"CCCC" * 2])
        sequence.press("key")
        self.assertEqual(sequence.render(1), b"AAAA")
        sequence.release("key")
        for _ in range(5):
            sequence.press("key")
            sequence.release("key")
        self.assertEqual(sequence.render(8), b"AAAA" + b"CCCC" * 2 + bytes(20))
        sequence.press("key")
        self.assertEqual(sequence.render(3), b"AAAA" * 2 + b"BBBB")
        sequence.release("key")
        self.assertEqual(sequence.render(3), b"CCCC" * 2 + bytes(4))

    def test_pending_press_still_held_starts_after_end(self):
        sequence = SplitSequence([b"AAAA", b"BBBB", b"CCCC" * 2])
        sequence.press("key")
        sequence.release("key")
        sequence.press("key")
        self.assertEqual(sequence.render(5), b"AAAA" + b"CCCC" * 2 + b"AAAA" + b"BBBB")
        sequence.release("key")
        self.assertEqual(sequence.render(3), b"CCCC" * 2 + bytes(4))

    def test_split_player_decodes_clips_and_starts(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "whistle.wav"
            make_default_whistle(path)
            player = SplitPlayer([path, path, path])
            try:
                player.sequence.press("test")
                self.assertTrue(player.device.running)
                player.sequence.release("test")
            finally:
                player.close()

    def test_settings_round_trip_and_invalid_data(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            self.assertEqual(load_settings(path), DEFAULT_SETTINGS)
            settings = {"key": "F9", "sound": "C:\\my whistle.mp3", "enabled": False, "mode": "single",
                        "target": r"C:\Games\RailWorks64.exe", "timer": True}
            save_settings(path, settings)
            self.assertEqual(load_settings(path), settings)
            del settings["mode"]
            save_settings(path, settings)
            self.assertEqual(load_settings(path)["mode"], DEFAULT_SETTINGS["mode"])
            path.write_text(json.dumps({"key": "invalid"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_settings(path)
            path.write_text(json.dumps({"key": [], "sound": "", "enabled": True}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_settings(path)
            path.write_text(json.dumps({**DEFAULT_SETTINGS, "target": "relative.exe"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_settings(path)
            path.write_text(json.dumps({**DEFAULT_SETTINGS, "timer": "true"}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_settings(path)

    def test_failed_settings_write_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "settings.json"
            save_settings(path, DEFAULT_SETTINGS)
            with patch("whistle.os.replace", side_effect=OSError("write failed")), self.assertRaises(OSError):
                save_settings(path, {**DEFAULT_SETTINGS, "timer": True})
            self.assertEqual(load_settings(path), DEFAULT_SETTINGS)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_default_sound_opens_and_plays_with_windows_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "whistle.wav"
            make_default_whistle(path)
            with wave.open(str(path), "rb") as sound:
                self.assertGreater(sound.getnframes(), 0)
            player = AudioPlayer()
            try:
                player.open(path)
                player.play()
                player.play()
                with self.assertRaises(OSError):
                    player.open(Path(directory) / "missing.mp3")
                player.play()
            finally:
                player.close()

    def test_mp3_is_decoded_and_failed_selection_preserves_current_sound(self):
        samples = array("h", [0] * 4410)
        with tempfile.TemporaryDirectory() as directory:
            player = AudioPlayer()
            try:
                with patch("whistle.validate_audio"), patch("whistle.miniaudio.stream_file", return_value=(block for block in [samples])):
                    player.open(Path(directory) / "test.mp3")
                with wave.open(str(player.decoded_path), "rb") as sound:
                    self.assertEqual(sound.getframerate(), 44100)
                    self.assertEqual(sound.getnframes(), 2205)
                bad_file = Path(directory) / "bad.mp3"
                bad_file.write_bytes(b"not an mp3")
                with self.assertRaises(ValueError):
                    player.open(bad_file)
                player.play()
            finally:
                player.close()

    def test_audio_limits_reject_large_or_long_files(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "whistle.wav"
            make_default_whistle(path)
            with patch("whistle.MAX_AUDIO_BYTES", 1), self.assertRaises(ValueError):
                validate_audio(path)
            with patch("whistle.MAX_AUDIO_SECONDS", 0.1), self.assertRaises(ValueError):
                validate_audio(path)
            samples = array("h", [0] * 100)
            with patch("whistle.validate_audio"), patch("whistle.MAX_AUDIO_SECONDS", 0.0001), \
                    patch("whistle.miniaudio.stream_file", return_value=(block for block in [samples])), \
                    self.assertRaises(ValueError):
                decode_audio(path)

    def test_keyboard_hook_starts_and_stops(self):
        hook = KeyboardHook(queue.SimpleQueue(), 66, True)
        self.assertTrue(hook.thread.is_alive())
        hook.close()
        self.assertFalse(hook.thread.is_alive())


if __name__ == "__main__":
    unittest.main()
