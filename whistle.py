"""A Windows companion that plays a guard whistle on a global key press."""

import base64
import ctypes
from ctypes import wintypes
from collections import Counter
from contextlib import closing
import json
import os
from pathlib import Path
import queue
import tempfile
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import wave

import random
import urllib.request
import webbrowser

import miniaudio

from whistle_icon import ICON_DATA


APP_NAME = "Guard Whistle"
APP_VERSION = "1.1.0"
APP_USER_MODEL_ID = "frankriezebos.GuardWhistle"
RELEASES_URL = "https://github.com/frankriezebos/guard-whistle-mod/releases"
RELEASES_API_URL = "https://api.github.com/repos/frankriezebos/guard-whistle-mod/releases/latest"
ALL_APPS = "All applications"
TRAIN_EXECUTABLES = {"railworks.exe", "railworks64.exe", "railworksdx12_64.exe"}
MAX_AUDIO_BYTES = 64 * 1024 * 1024
MAX_AUDIO_SECONDS = 120
MAX_INPUT_EVENTS = 256
DOOR_TIMER_SECONDS = 35
SETTINGS_PATH = Path(os.environ["LOCALAPPDATA"]) / "GuardWhistle" / "settings.json"
KEYS = {chr(code): code for code in range(ord("A"), ord("Z") + 1)}
KEYS.update({f"F{number}": 0x6F + number for number in range(1, 13)})
SOUND_DIR = Path(__file__).resolve().parent
SPLIT_NAMES = (
    ("whistle-start.mp3", "whiste-start.mp3", "whistle-start.wav"),
    ("whistle-center.mp3", "whistle-center.wav"),
    ("whistle-end.mp3", "whistle-end.wav"),
)
SINGLE_NAMES = ("whistle.mp3", "whistle.wav")


def split_paths():
    return [next((SOUND_DIR / name for name in names if (SOUND_DIR / name).is_file()), SOUND_DIR / names[0])
            for names in SPLIT_NAMES]


def default_single_path():
    return next((SOUND_DIR / name for name in SINGLE_NAMES if (SOUND_DIR / name).is_file()), SOUND_DIR / SINGLE_NAMES[0])


def _default_mode():
    if all(path.is_file() for path in split_paths()):
        return "split"
    if default_single_path().is_file():
        return "single"
    return "split"


DEFAULT_SETTINGS = {
    "key": "B", "sound": "", "enabled": True,
    "mode": _default_mode(),
    "target": "", "timer": False, "timer_seconds": DOOR_TIMER_SECONDS,
    "auto_whistle": False, "extra_sounds": [], "dark_mode": None,
}

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
shell32 = ctypes.WinDLL("shell32", use_last_error=True)
winmm = ctypes.WinDLL("winmm")

LRESULT = ctypes.c_ssize_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


class KeyboardEvent(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
user32.SetWindowsHookExW.restype = wintypes.HHOOK
user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
user32.CallNextHookEx.restype = LRESULT
user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL
user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.GetForegroundWindow.restype = wintypes.HWND
user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD
user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
user32.EnumWindows.restype = wintypes.BOOL
user32.IsWindowVisible.argtypes = [wintypes.HWND]
user32.IsWindowVisible.restype = wintypes.BOOL
user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
user32.GetWindowTextLengthW.restype = ctypes.c_int
user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
user32.GetWindowTextW.restype = ctypes.c_int
user32.GetParent.argtypes = [wintypes.HWND]
user32.GetParent.restype = wintypes.HWND
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.UINT]
user32.SetWindowPos.restype = wintypes.BOOL
user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.SendMessageW.restype = LRESULT
user32.CreateIconFromResourceEx.argtypes = [
    ctypes.c_void_p, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD,
    ctypes.c_int, ctypes.c_int, wintypes.UINT,
]
user32.CreateIconFromResourceEx.restype = wintypes.HICON
user32.DestroyIcon.argtypes = [wintypes.HICON]
user32.DestroyIcon.restype = wintypes.BOOL
shell32.SetCurrentProcessExplicitAppUserModelID.argtypes = [wintypes.LPCWSTR]
shell32.SetCurrentProcessExplicitAppUserModelID.restype = ctypes.c_long
get_window_long = user32.GetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.GetWindowLongW
set_window_long = user32.SetWindowLongPtrW if ctypes.sizeof(ctypes.c_void_p) == 8 else user32.SetWindowLongW
get_window_long.argtypes = [wintypes.HWND, ctypes.c_int]
get_window_long.restype = ctypes.c_ssize_t
set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
set_window_long.restype = ctypes.c_ssize_t
kernel32.GetCurrentThreadId.restype = wintypes.DWORD
kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = wintypes.HMODULE
kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = wintypes.HANDLE
kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
kernel32.CloseHandle.restype = wintypes.BOOL
winmm.mciSendStringW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.UINT, wintypes.HWND]
winmm.mciSendStringW.restype = wintypes.DWORD
winmm.mciGetErrorStringW.argtypes = [wintypes.DWORD, wintypes.LPWSTR, wintypes.UINT]
winmm.mciGetErrorStringW.restype = wintypes.BOOL


def set_app_user_model_id():
    """Give the process its own taskbar identity so Windows does not show Python's icon."""
    shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


def apply_window_icons(root):
    """Apply the whistle icon to the top-level window for the taskbar and Alt+Tab."""
    root.update_idletasks()
    hwnd = user32.GetParent(root.winfo_id()) or root.winfo_id()
    handles = []
    for icon_type, data in ((0, ICON_DATA[0]), (1, ICON_DATA[-1])):  # ICON_SMALL, ICON_BIG
        raw = base64.b64decode(data)
        buffer = ctypes.create_string_buffer(raw, len(raw))
        handle = user32.CreateIconFromResourceEx(buffer, len(raw), True, 0x00030000, 0, 0, 0)
        if handle:
            user32.SendMessageW(hwnd, 0x0080, icon_type, handle)  # WM_SETICON
            handles.append(handle)
    return handles


def window_process_id(hwnd):
    pid = wintypes.DWORD()
    if not hwnd or not user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid)):
        raise OSError("Could not identify the foreground window.")
    return pid.value


def process_image(pid):
    handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        size = wintypes.DWORD(32768)
        name = ctypes.create_unicode_buffer(size.value)
        if not kernel32.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(size)):
            raise ctypes.WinError(ctypes.get_last_error())
        return name.value
    finally:
        kernel32.CloseHandle(handle)


def foreground_identity():
    hwnd = user32.GetForegroundWindow()
    return hwnd, window_process_id(hwnd)


def foreground_image(hwnd, pid):
    if foreground_identity() != (hwnd, pid):
        raise OSError("The foreground application changed before it could be identified.")
    image = process_image(pid)
    if foreground_identity() != (hwnd, pid):
        raise OSError("The foreground application changed before it could be identified.")
    return image


def running_applications():
    windows = []
    inaccessible = []

    @WNDENUMPROC
    def collect(hwnd, _):
        length = user32.GetWindowTextLengthW(hwnd) if user32.IsWindowVisible(hwnd) else 0
        if length:
            title = ctypes.create_unicode_buffer(min(length + 1, 512))
            if not user32.GetWindowTextW(hwnd, title, len(title)):
                return True
            try:
                windows.append((" ".join(title.value.split()), process_image(window_process_id(hwnd))))
            except OSError:
                inaccessible.append(True)
        return True

    if not user32.EnumWindows(collect, 0):
        raise ctypes.WinError(ctypes.get_last_error())
    return windows, len(inaccessible)


def same_application(first, second):
    return os.path.normcase(os.path.normpath(first)) == os.path.normcase(os.path.normpath(second))


def application_choices(windows, selected):
    entries = []
    seen = set()
    for title, path in windows:
        identity = (title.casefold(), os.path.normcase(os.path.normpath(path)))
        if not title or identity in seen:
            continue
        seen.add(identity)
        entries.append((f"{title} - {Path(path).name}", path))
    if selected and not any(same_application(path, selected) for _, path in entries):
        entries.append((f"{Path(selected).name} (not currently open)", selected))

    counts = Counter(label.casefold() for label, _ in entries)
    choices = {}
    for label, path in sorted(entries, key=lambda item: item[0].casefold()):
        if counts[label.casefold()] > 1:
            label = f"{label} - {path}"
        base = label
        suffix = 2
        while label in choices or label == ALL_APPS:
            label = f"{base} [{suffix}]"
            suffix += 1
        choices[label] = path
    return choices


def validate_audio(path):
    if path.stat().st_size > MAX_AUDIO_BYTES:
        raise ValueError("The audio file is larger than 64 MB.")
    try:
        info = miniaudio.get_file_info(str(path))
    except miniaudio.MiniaudioError as error:
        raise ValueError(f"Could not inspect audio file: {error}") from error
    if not 0 < info.duration <= MAX_AUDIO_SECONDS:
        raise ValueError("Audio files must be between 0 and 120 seconds long.")


def decode_audio(path):
    validate_audio(path)
    samples = bytearray()
    limit = int(MAX_AUDIO_SECONDS * 44100 * 4)
    try:
        with closing(miniaudio.stream_file(str(path), nchannels=2, sample_rate=44100, frames_to_read=4096)) as stream:
            for block in stream:
                data = block.tobytes()
                if len(samples) + len(data) > limit:
                    raise ValueError("Decoded audio exceeds the 120-second limit.")
                samples.extend(data)
    except miniaudio.MiniaudioError as error:
        raise RuntimeError(f"Could not decode {path.name}: {error}") from error
    if not samples:
        raise ValueError("The audio file contains no samples.")
    return bytes(samples)


def system_prefers_dark():
    """Return True if Windows is set to dark app mode."""
    try:
        import winreg
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                             r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize")
        value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
        winreg.CloseKey(key)
        return value == 0
    except Exception:
        return False


THEME = {
    "dark": {
        "bg": "#1e1e1e", "fg": "#f0f0f0",
        "entry_bg": "#2d2d2d", "entry_fg": "#f0f0f0",
        "select_bg": "#0078d4", "select_fg": "#ffffff",
        "frame_bg": "#1e1e1e", "button_bg": "#3a3a3a",
        "trough": "#2d2d2d", "highlight": "#0078d4",
    },
    "light": {
        "bg": "#f0f0f0", "fg": "#000000",
        "entry_bg": "#ffffff", "entry_fg": "#000000",
        "select_bg": "#0078d4", "select_fg": "#ffffff",
        "frame_bg": "#f0f0f0", "button_bg": "#e1e1e1",
        "trough": "#c8c8c8", "highlight": "#0078d4",
    },
}


def apply_theme(root, dark, listboxes=None):
    t = THEME["dark"] if dark else THEME["light"]
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background=t["bg"], foreground=t["fg"],
                    fieldbackground=t["entry_bg"], troughcolor=t["trough"],
                    selectbackground=t["select_bg"], selectforeground=t["select_fg"],
                    insertcolor=t["fg"])
    style.configure("TFrame", background=t["bg"])
    style.configure("TLabel", background=t["bg"], foreground=t["fg"])
    style.configure("TButton", background=t["button_bg"], foreground=t["fg"])
    style.map("TButton", background=[("active", t["highlight"]), ("pressed", t["highlight"])],
              foreground=[("active", "#ffffff"), ("pressed", "#ffffff")])
    style.configure("TCheckbutton", background=t["bg"], foreground=t["fg"])
    style.map("TCheckbutton", background=[("active", t["bg"])])
    style.configure("TCombobox", fieldbackground=t["entry_bg"], foreground=t["entry_fg"],
                    background=t["button_bg"], selectbackground=t["select_bg"],
                    selectforeground=t["select_fg"])
    style.map("TCombobox", fieldbackground=[("readonly", t["entry_bg"])],
              foreground=[("readonly", t["entry_fg"])])
    style.configure("TSpinbox", fieldbackground=t["entry_bg"], foreground=t["entry_fg"],
                    background=t["button_bg"])
    style.configure("TScrollbar", background=t["button_bg"], troughcolor=t["trough"],
                    arrowcolor=t["fg"])
    root.configure(bg=t["bg"])
    if listboxes:
        for lb in listboxes:
            lb.configure(bg=t["entry_bg"], fg=t["entry_fg"],
                         selectbackground=t["select_bg"], selectforeground=t["select_fg"])



    """Fetch the latest release tag in a background thread and call callback(tag) if newer."""
    def _run():
        try:
            req = urllib.request.Request(RELEASES_API_URL,
                                         headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": APP_NAME})
            with urllib.request.urlopen(req, timeout=8) as response:
                data = json.loads(response.read().decode())
            tag = data.get("tag_name", "").lstrip("v")
            if not tag:
                return
            latest = tuple(int(x) for x in tag.split("."))
            current = tuple(int(x) for x in APP_VERSION.split("."))
            if latest > current:
                callback(tag)
        except Exception:
            pass  # Silently ignore network errors, timeouts, bad responses
    threading.Thread(target=_run, name="update-check", daemon=True).start()


def check_for_update(callback):
    """Fetch the latest release tag in a background thread and call callback(tag) if newer."""
    def _run():
        try:
            req = urllib.request.Request(RELEASES_API_URL,
                                         headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": APP_NAME})
            with urllib.request.urlopen(req, timeout=8) as response:
                data = json.loads(response.read().decode())
            tag = data.get("tag_name", "").lstrip("v")
            if not tag:
                return
            latest = tuple(int(x) for x in tag.split("."))
            current = tuple(int(x) for x in APP_VERSION.split("."))
            if latest > current:
                callback(tag)
        except Exception:
            pass
    threading.Thread(target=_run, name="update-check", daemon=True).start()


def load_settings(path):
    if not path.exists():
        return DEFAULT_SETTINGS.copy()
    if path.stat().st_size > 65536:
        raise ValueError("Settings file is too large.")
    with path.open(encoding="utf-8") as file:
        settings = json.load(file)
    if (
        not isinstance(settings, dict)
        or not isinstance(settings.get("key"), str)
        or settings["key"] not in KEYS
        or not isinstance(settings.get("sound"), str)
        or not isinstance(settings.get("enabled"), bool)
        or settings.get("mode", DEFAULT_SETTINGS["mode"]) not in ("single", "split")
        or not isinstance(settings.get("target", ""), str)
        or not isinstance(settings.get("timer", False), bool)
        or not isinstance(settings.get("timer_seconds", DOOR_TIMER_SECONDS), int)
        or not (5 <= settings.get("timer_seconds", DOOR_TIMER_SECONDS) <= 300)
        or not isinstance(settings.get("auto_whistle", False), bool)
        or not isinstance(settings.get("extra_sounds", []), list)
        or not all(isinstance(s, str) for s in settings.get("extra_sounds", []))
        or (settings.get("dark_mode") is not None and not isinstance(settings.get("dark_mode"), bool))
    ):
        raise ValueError("Settings are invalid.")
    settings.setdefault("mode", DEFAULT_SETTINGS["mode"])
    settings.setdefault("target", "")
    settings.setdefault("timer", False)
    settings.setdefault("timer_seconds", DOOR_TIMER_SECONDS)
    settings.setdefault("auto_whistle", False)
    settings.setdefault("extra_sounds", [])
    settings.setdefault("dark_mode", None)
    if settings["target"] and (not Path(settings["target"]).is_absolute() or Path(settings["target"]).suffix.lower() != ".exe"):
        raise ValueError("The saved application path is invalid.")
    return settings


def save_settings(path, settings):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".guard-whistle-", suffix=".tmp", delete=False) as file:
            temporary_path = Path(file.name)
            json.dump(settings, file, indent=2)
        os.replace(temporary_path, path)
    finally:
        if temporary_path:
            temporary_path.unlink(missing_ok=True)



class KeyPressFilter:
    """Recognize one press per key-down/up cycle without consuming the key."""

    def __init__(self):
        self.held = set()
        self.active = set()

    def process(self, message, key, selected, enabled, timer_enabled=False):
        if message in (0x101, 0x105):  # WM_KEYUP, WM_SYSKEYUP
            self.held.discard(key)
            if key in self.active:
                self.active.discard(key)
                return "up"
        elif message in (0x100, 0x104):  # WM_KEYDOWN, WM_SYSKEYDOWN
            if not ((enabled and key == selected) or (timer_enabled and key == ord("T"))):
                return None
            fresh = key not in self.held
            self.held.add(key)
            if fresh:
                self.active.add(key)
                return "down"
        return None

    def forget(self, key):
        self.held.discard(key)
        self.active.discard(key)


class KeyboardHook:
    def __init__(self, events, key, enabled):
        self.events = events
        self.key = key
        self.enabled = enabled
        self.timer_enabled = False
        self.ready = threading.Event()
        self.error = None
        self.thread_id = None
        self.key_filter = KeyPressFilter()
        self.filter_lock = threading.Lock()
        self.overflow = threading.Event()
        self.thread = threading.Thread(target=self._run, name="keyboard-hook", daemon=True)
        self.thread.start()
        if not self.ready.wait(5):
            raise RuntimeError("The keyboard listener did not start.")
        if self.error:
            raise self.error

    def _run(self):
        self.thread_id = kernel32.GetCurrentThreadId()
        msg = wintypes.MSG()
        # Create the thread message queue before another thread can stop it.
        user32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)
        @HOOKPROC
        def callback(code, message, data):
            if code == 0:
                event = ctypes.cast(data, ctypes.POINTER(KeyboardEvent)).contents
                with self.filter_lock:
                    action = self.key_filter.process(message, event.vkCode, self.key, self.enabled, self.timer_enabled)
                    if action == "down":
                        try:
                            hwnd, pid = foreground_identity()
                        except OSError:
                            hwnd, pid = None, 0
                        self.emit((action, event.vkCode, hwnd, pid, time.monotonic()))
                    elif action == "up":
                        self.emit((action, event.vkCode))
            return user32.CallNextHookEx(None, code, message, data)

        hook = user32.SetWindowsHookExW(13, callback, kernel32.GetModuleHandleW(None), 0)
        if not hook:
            self.error = ctypes.WinError(ctypes.get_last_error())
            self.ready.set()
            return
        self.ready.set()
        while True:
            result = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
            if result <= 0:
                if result == -1:
                    self.emit(("error", f"Keyboard listener stopped: {ctypes.WinError(ctypes.get_last_error())}"))
                break
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if not user32.UnhookWindowsHookEx(hook):
            self.emit(("error", f"Could not remove keyboard listener: {ctypes.WinError(ctypes.get_last_error())}"))

    def emit(self, event):
        try:
            self.events.put_nowait(event)
        except queue.Full:
            self.overflow.set()

    def forget_key(self, key):
        with self.filter_lock:
            self.key_filter.forget(key)

    def close(self):
        if self.thread.is_alive():
            if not user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0):
                raise ctypes.WinError(ctypes.get_last_error())
            self.thread.join(timeout=5)
            if self.thread.is_alive():
                raise RuntimeError("The keyboard listener did not stop.")


class AudioPlayer:
    _global_id = 0

    def __init__(self):
        self.alias = None
        self.temp = tempfile.TemporaryDirectory(prefix="guard-whistle-audio-")
        self.decoded_path = None

    @classmethod
    def _next_alias(cls):
        cls._global_id += 1
        return f"guardwhistle{cls._global_id}"

    @staticmethod
    def command(command):
        result = winmm.mciSendStringW(command, None, 0, None)
        if result:
            buffer = ctypes.create_unicode_buffer(512)
            if not winmm.mciGetErrorStringW(result, buffer, len(buffer)):
                raise RuntimeError(f"Windows audio error {result}.")
            raise RuntimeError(buffer.value)

    def open(self, path):
        path = Path(path).resolve()
        if '"' in str(path):
            raise ValueError("The sound path contains an unsupported quote character.")
        alias = self._next_alias()
        decoded_path = None
        try:
            decoded = decode_audio(path)
            decoded_path = Path(self.temp.name) / f"{alias}.wav"
            with wave.open(str(decoded_path), "wb") as file:
                file.setnchannels(2)
                file.setsampwidth(2)
                file.setframerate(44100)
                file.writeframes(decoded)
            self.command(f'open "{decoded_path}" alias {alias}')
            if self.alias:
                try:
                    self.command(f"close {self.alias}")
                except RuntimeError:
                    self.command(f"close {alias}")
                    raise
        except (OSError, RuntimeError, ValueError):
            if decoded_path:
                decoded_path.unlink(missing_ok=True)
            raise
        if self.decoded_path:
            self.decoded_path.unlink(missing_ok=True)
        self.decoded_path = decoded_path
        self.alias = alias

    def play(self):
        if not self.alias:
            raise RuntimeError("No sound is open.")
        self.command(f"stop {self.alias}")
        self.command(f"play {self.alias} from 0")

    def stop(self):
        if self.alias:
            self.command(f"stop {self.alias}")

    def close(self):
        if self.alias:
            self.command(f"close {self.alias}")
            self.alias = None
        self.temp.cleanup()


class RandomAudioPlayer:
    """Holds a pool of AudioPlayers and picks one at random on each play(), avoiding immediate repeats."""

    def __init__(self):
        self.players = []   # list of AudioPlayer
        self.last_index = None

    def load(self, paths):
        """Replace the pool with players for the given list of paths. Raises on any failure."""
        new_players = []
        try:
            for path in paths:
                p = AudioPlayer()
                p.open(path)
                new_players.append(p)
        except Exception:
            for p in new_players:
                try:
                    p.close()
                except RuntimeError:
                    pass
            raise
        for p in self.players:
            try:
                p.close()
            except RuntimeError:
                pass
        self.players = new_players
        self.last_index = None

    def play(self):
        if not self.players:
            raise RuntimeError("No sounds are loaded.")
        if len(self.players) == 1:
            self.players[0].play()
            return
        candidates = [i for i in range(len(self.players)) if i != self.last_index]
        index = random.choice(candidates)
        self.last_index = index
        self.players[index].play()

    def stop(self):
        for p in self.players:
            try:
                p.stop()
            except RuntimeError:
                pass

    def close(self):
        for p in self.players:
            try:
                p.close()
            except RuntimeError:
                pass
        self.players = []
        self.last_index = None


class SplitSequence:
    """Render start, repeating center, and end clips into one PCM stream."""

    def __init__(self, clips):
        if len(clips) != 3 or any(not clip or len(clip) % 4 for clip in clips):
            raise ValueError("Whistle clips must contain complete stereo audio frames.")
        self.clips = clips
        self.lock = threading.Lock()
        self.notes = []
        self.stage = 0
        self.position = 0

    def press(self, source):
        with self.lock:
            if not any(note["source"] == source and note["held"] for note in self.notes):
                self.notes.append({"source": source, "held": True})

    def release(self, source):
        with self.lock:
            if self.notes:
                if self.notes[0]["source"] == source:
                    self.notes[0]["held"] = False
                self.notes[1:] = [note for note in self.notes[1:] if note["source"] != source]

    def cancel(self):
        with self.lock:
            self.notes.clear()
            self.stage = 0
            self.position = 0

    def render(self, frames):
        remaining = frames * 4
        output = bytearray()
        with self.lock:
            while remaining and self.notes:
                note = self.notes[0]
                if self.stage == 1 and not note["held"]:
                    self.stage = 2
                    self.position = 0
                clip = self.clips[self.stage]
                count = min(remaining, len(clip) - self.position)
                output.extend(clip[self.position:self.position + count])
                self.position += count
                remaining -= count
                if self.position == len(clip):
                    self.position = 0
                    if self.stage == 0:
                        self.stage = 1 if note["held"] else 2
                    elif self.stage == 2:
                        self.notes.pop(0)
                        self.stage = 0
            output.extend(bytes(remaining))
        return bytes(output)


class SplitPlayer:
    def __init__(self, paths):
        clips = []
        for path in paths:
            clips.append(decode_audio(path))
        self.sequence = SplitSequence(clips)
        try:
            self.device = miniaudio.PlaybackDevice(nchannels=2, sample_rate=44100, buffersize_msec=40)
            stream = self._stream()
            next(stream)
            try:
                self.device.start(stream)
            except miniaudio.MiniaudioError:
                self.device.close()
                raise
        except miniaudio.MiniaudioError as error:
            raise RuntimeError(f"Could not start the audio device: {error}") from error

    def _stream(self):
        frames = yield b""
        while True:
            frames = yield self.sequence.render(frames)

    def close(self):
        self.device.close()


class DoorTimer:
    def __init__(self):
        self.started = None
        self.seconds = DOOR_TIMER_SECONDS

    def start(self, now, seconds):
        self.started = now
        self.seconds = seconds

    def clear(self):
        self.started = None

    def display(self, now):
        if self.started is None:
            return None
        elapsed = max(0, now - self.started)
        remaining = max(0, self.seconds - elapsed)
        whistle_start = max(0, self.seconds - 7)
        whistle_end = max(0, self.seconds - 4)
        if elapsed < whistle_start:
            return f"Doors: {remaining:04.1f}s remaining", "#242424", False
        if elapsed < whistle_end:
            return f"SOUND WHISTLE NOW\n{remaining:04.1f}s remaining", "#a00000", True
        if elapsed < self.seconds:
            return f"Whistle window passed\n{remaining:04.1f}s remaining", "#7a4d00", False
        if elapsed < self.seconds + 2:
            return f"{self.seconds}-second timer finished", "#242424", False
        self.clear()
        return None


class DoorOverlay:
    def __init__(self, root):
        self.window = tk.Toplevel(root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.geometry(f"260x76+{max(0, root.winfo_screenwidth() - 280)}+30")
        self.label = tk.Label(self.window, font=("Segoe UI", 13, "bold"), fg="white", padx=8, pady=8)
        self.label.pack(fill="both", expand=True)
        self.window.update_idletasks()
        self.hwnd = user32.GetParent(self.window.winfo_id()) or self.window.winfo_id()
        ctypes.set_last_error(0)
        style = get_window_long(self.hwnd, -20)  # GWL_EXSTYLE
        error = ctypes.get_last_error()
        if not style and error:
            self.window.destroy()
            raise ctypes.WinError(error)
        ctypes.set_last_error(0)
        result = set_window_long(self.hwnd, -20, style | 0x08000000 | 0x00000080)  # NOACTIVATE, TOOLWINDOW
        error = ctypes.get_last_error()
        if not result and error:
            self.window.destroy()
            raise ctypes.WinError(error)
        self.visible = False

    def show(self, text, color):
        self.label.configure(text=text, bg=color)
        if not self.visible:
            self.window.deiconify()
            if not user32.SetWindowPos(self.hwnd, wintypes.HWND(-1), 0, 0, 0, 0, 0x0010 | 0x0001 | 0x0002 | 0x0040):
                raise ctypes.WinError(ctypes.get_last_error())
            self.visible = True

    def hide(self):
        if self.visible:
            self.window.withdraw()
            self.visible = False

    def close(self):
        self.window.destroy()


class App:
    def __init__(self, root):
        self.root = root
        root.title(f"{APP_NAME} {APP_VERSION}")
        self.icons = [tk.PhotoImage(master=root, data=data, format="png") for data in ICON_DATA]
        root.iconphoto(True, *self.icons)
        root.resizable(False, False)
        self._hicons = apply_window_icons(root)
        self.events = queue.Queue(maxsize=MAX_INPUT_EVENTS)
        try:
            self.settings = load_settings(SETTINGS_PATH)
        except (OSError, ValueError, json.JSONDecodeError) as error:
            messagebox.showwarning(APP_NAME, f"Could not load settings: {error}\nUsing defaults.", parent=root)
            self.settings = DEFAULT_SETTINGS.copy()

        self.player = RandomAudioPlayer()
        _all_sounds = [self.settings["sound"]] + self.settings["extra_sounds"] if self.settings["sound"] else self.settings["extra_sounds"]
        if not _all_sounds:
            _all_sounds = [str(default_single_path())]
        _failed = []
        _good = []
        for _p in _all_sounds:
            try:
                validate_audio(Path(_p))
                _good.append(_p)
            except (OSError, ValueError):
                _failed.append(_p)
        if _failed:
            messagebox.showwarning(APP_NAME, f"Could not open {len(_failed)} saved sound(s). They have been removed.", parent=root)
        if not _good:
            _good = [str(default_single_path())]
        try:
            self.player.load([Path(p) for p in _good])
        except (OSError, RuntimeError, ValueError) as error:
            messagebox.showwarning(APP_NAME, f"Could not open sounds: {error}\nUsing folder whistle.", parent=root)
            self.player.load([default_single_path()])
            _good = [str(default_single_path())]
        self.settings["sound"] = _good[0] if _good else ""
        self.settings["extra_sounds"] = _good[1:]

        self.split_player = None
        if self.settings["mode"] == "split":
            try:
                self.split_player = SplitPlayer(split_paths())
            except (OSError, RuntimeError, ValueError) as error:
                messagebox.showwarning(APP_NAME, f"Could not open split whistle sounds: {error}\nUsing single sound mode.", parent=root)
                self.settings["mode"] = "single"

        self.hook = KeyboardHook(self.events, KEYS[self.settings["key"]], self.settings["enabled"])
        self.hook.timer_enabled = self.settings["timer"]
        self.active_key = None
        self.active_focus = None
        self.key_up_checks = 0
        self.door_timer = DoorTimer()
        self.door_overlay = None
        self.key = tk.StringVar(value=self.settings["key"])
        self.enabled = tk.BooleanVar(value=self.settings["enabled"])
        self.target = tk.StringVar(value=ALL_APPS)
        self.application_paths = {}
        self.timer_enabled = tk.BooleanVar(value=self.settings["timer"])
        self.timer_seconds = tk.IntVar(value=self.settings["timer_seconds"])
        self.auto_whistle = tk.BooleanVar(value=self.settings["auto_whistle"])
        self.auto_whistled = False
        self.status = tk.StringVar()
        _dark = self.settings["dark_mode"] if self.settings["dark_mode"] is not None else system_prefers_dark()
        self.dark_mode = tk.BooleanVar(value=_dark)

        frame = ttk.Frame(root, padding=16)
        frame.grid(sticky="nsew")
        ttk.Label(frame, text="Whistle key:").grid(row=0, column=0, sticky="w")
        key_box = ttk.Combobox(frame, textvariable=self.key, values=list(KEYS), state="readonly", width=8)
        key_box.grid(row=0, column=1, sticky="w", padx=8)
        key_box.bind("<<ComboboxSelected>>", self.change_key)
        ttk.Checkbutton(frame, text="Enable global key", variable=self.enabled, command=self.change_enabled).grid(
            row=0, column=2, sticky="w"
        )
        ttk.Label(frame, text="Application:").grid(row=1, column=0, sticky="w", pady=(12, 0))
        self.applications = ttk.Combobox(frame, textvariable=self.target, state="readonly", width=55)
        self.applications.grid(row=1, column=1, sticky="ew", padx=8, pady=(12, 0))
        self.applications.bind("<<ComboboxSelected>>", self.change_target)
        ttk.Button(frame, text="Refresh", command=self.refresh_applications).grid(row=1, column=2, sticky="w", pady=(12, 0))
        ttk.Checkbutton(frame, text="TSC door timer (T starts timer)", variable=self.timer_enabled,
                        command=self.change_timer).grid(row=2, column=0, sticky="w", pady=(10, 0))
        self.timer_seconds_frame = ttk.Frame(frame)
        self.timer_seconds_frame.grid(row=2, column=1, columnspan=2, sticky="w", pady=(10, 0), padx=8)
        ttk.Label(self.timer_seconds_frame, text="Seconds:").pack(side="left")
        seconds_spin = ttk.Spinbox(self.timer_seconds_frame, from_=5, to=300, width=5,
                    textvariable=self.timer_seconds, command=self.change_timer_seconds)
        seconds_spin.pack(side="left", padx=(4, 0))
        seconds_spin.bind("<FocusOut>", lambda _e: self.change_timer_seconds())
        seconds_spin.bind("<Return>", lambda _e: self.change_timer_seconds())
        if not self.settings["timer"]:
            self.timer_seconds_frame.grid_remove()
        self.auto_whistle_check = ttk.Checkbutton(frame, text="Auto-sound whistle at the whistle window",
                                                  variable=self.auto_whistle, command=self.change_auto_whistle)
        self.auto_whistle_check.grid(row=3, column=0, columnspan=3, sticky="w", padx=(20, 0))
        if not self.settings["timer"]:
            self.auto_whistle_check.grid_remove()
        ttk.Label(frame, text="Sounds:").grid(row=4, column=0, sticky="nw", pady=(14, 0))
        sounds_frame = ttk.Frame(frame)
        sounds_frame.grid(row=4, column=1, columnspan=2, sticky="ew", padx=8, pady=(14, 0))
        self.sounds_listbox = tk.Listbox(sounds_frame, height=4, selectmode=tk.SINGLE, width=50)
        sounds_scroll = ttk.Scrollbar(sounds_frame, orient="vertical", command=self.sounds_listbox.yview)
        self.sounds_listbox.configure(yscrollcommand=sounds_scroll.set)
        self.sounds_listbox.pack(side="left", fill="both", expand=True)
        sounds_scroll.pack(side="left", fill="y")
        buttons = ttk.Frame(frame)
        buttons.grid(row=5, column=0, columnspan=3, sticky="w", pady=12)
        ttk.Button(buttons, text="Add sound...", command=self.add_sound).pack(side="left")
        ttk.Button(buttons, text="Remove selected", command=self.remove_sound).pack(side="left", padx=6)
        ttk.Button(buttons, text="Use default whistle", command=self.use_split).pack(side="left")
        test = ttk.Button(buttons, text="Hold to test")
        test.pack(side="left", padx=6)
        test.bind("<ButtonPress-1>", self.test_press)
        test.bind("<ButtonRelease-1>", self.test_release)
        ttk.Label(frame, textvariable=self.status, wraplength=640).grid(row=6, column=0, columnspan=3, sticky="w")
        self.update_label = ttk.Label(frame, text="", cursor="hand2", foreground="blue")
        self.update_label.grid(row=7, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.update_label.bind("<Button-1>", self._open_releases)
        ttk.Checkbutton(frame, text="Dark mode", variable=self.dark_mode,
                        command=self.toggle_dark_mode).grid(row=8, column=0, columnspan=3, sticky="w", pady=(10, 0))
        self.update_sounds_listbox()
        self.update_status()
        self.refresh_applications()
        apply_theme(root, self.dark_mode.get(), listboxes=[self.sounds_listbox])
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.after(30, self.process_events)
        check_for_update(self._on_update_found)


    def update_sounds_listbox(self):
        self.sounds_listbox.delete(0, tk.END)
        if self.settings["mode"] == "split":
            self.sounds_listbox.insert(tk.END, "Split whistle: start, looping center, end")
        else:
            all_sounds = ([self.settings["sound"]] if self.settings["sound"] else []) + self.settings["extra_sounds"]
            if not all_sounds:
                all_sounds = [str(default_single_path())]
            for s in all_sounds:
                self.sounds_listbox.insert(tk.END, s)

    def _all_sound_paths(self):
        paths = ([self.settings["sound"]] if self.settings["sound"] else []) + self.settings["extra_sounds"]
        return paths if paths else [str(default_single_path())]

    def _reload_player(self, paths):
        """Load paths into the random player. Returns True on success."""
        try:
            self.player.load([Path(p) for p in paths])
        except (OSError, RuntimeError, ValueError) as error:
            messagebox.showerror(APP_NAME, f"Could not open the sound: {error}", parent=self.root)
            return False
        return True

    def persist(self):
        try:
            save_settings(SETTINGS_PATH, self.settings)
        except OSError as error:
            messagebox.showerror(APP_NAME, f"Could not save settings: {error}", parent=self.root)

    def change_key(self, _event=None):
        self.release_key()
        self.settings["key"] = self.key.get()
        self.hook.key = KEYS[self.settings["key"]]
        self.persist()

    def change_enabled(self):
        if not self.enabled.get():
            self.release_key()
        self.settings["enabled"] = self.enabled.get()
        self.hook.enabled = self.settings["enabled"]
        self.update_status()
        self.persist()

    def refresh_applications(self):
        try:
            windows, inaccessible = running_applications()
        except OSError as error:
            self.status.set(f"Could not list applications: {error}")
            windows, inaccessible = [], 0
        selected = self.settings["target"]
        current = self.target.get()
        self.application_paths = application_choices(windows, selected)
        self.applications["values"] = [ALL_APPS] + list(self.application_paths)
        if selected:
            if current not in self.application_paths or not same_application(self.application_paths[current], selected):
                current = next(label for label, path in self.application_paths.items() if same_application(path, selected))
            self.target.set(current)
        else:
            self.target.set(ALL_APPS)
        if inaccessible:
            self.status.set(f"{inaccessible} window(s) could not be inspected; run at the same privilege level if needed.")

    def change_target(self, _event=None):
        selected = self.target.get()
        if selected != ALL_APPS and selected not in self.application_paths:
            self.status.set("The selected application is no longer available. Refresh the list.")
            return
        self.release_key()
        self.settings["target"] = "" if selected == ALL_APPS else self.application_paths[selected]
        self.update_status()
        self.persist()

    def change_timer(self):
        self.settings["timer"] = self.timer_enabled.get()
        self.hook.timer_enabled = self.settings["timer"]
        if self.settings["timer"]:
            self.timer_seconds_frame.grid()
            self.auto_whistle_check.grid()
        else:
            self.timer_seconds_frame.grid_remove()
            self.auto_whistle_check.grid_remove()
            self.door_timer.clear()
            self.auto_whistled = False
            if self.door_overlay:
                self.door_overlay.hide()
        self.persist()

    def change_timer_seconds(self):
        try:
            value = int(self.timer_seconds.get())
        except (ValueError, tk.TclError):
            return
        if not 5 <= value <= 300:
            return
        self.settings["timer_seconds"] = value
        self.persist()

    def change_auto_whistle(self):
        self.settings["auto_whistle"] = self.auto_whistle.get()
        self.persist()

    def update_status(self):
        if self.enabled.get():
            scope = "all applications" if not self.settings["target"] else "the selected application"
            self.status.set(f"Whistle enabled for {scope}. The key is also sent to the active application.")
        else:
            self.status.set("Whistle key disabled.")

    def _on_update_found(self, tag):
        def _show():
            link_color = "#4db6ff" if self.dark_mode.get() else "blue"
            self.update_label.configure(
                text=f"Update available: version {tag} — click to download",
                foreground=link_color,
            )
        self.root.after(0, _show)

    def _open_releases(self, _event=None):
        try:
            if not webbrowser.open(RELEASES_URL):
                raise RuntimeError("No web browser was available.")
        except (OSError, RuntimeError, webbrowser.Error) as error:
            messagebox.showerror(APP_NAME, f"Could not open releases page: {error}", parent=self.root)

    def toggle_dark_mode(self):
        dark = self.dark_mode.get()
        self.settings["dark_mode"] = dark
        apply_theme(self.root, dark, listboxes=[self.sounds_listbox])
        link_color = "#4db6ff" if dark else "blue"
        self.update_label.configure(foreground=link_color)
        self.persist()

    def add_sound(self):
        paths = filedialog.askopenfilenames(
            parent=self.root, title="Add whistle sounds",
            filetypes=[("Audio files", "*.mp3 *.wav"), ("MP3 files", "*.mp3"), ("WAV files", "*.wav")],
        )
        if not paths:
            return
        current = self._all_sound_paths()
        # Deduplicate: skip paths already in the list
        new_paths = [p for p in paths if p not in current]
        if not new_paths:
            return
        combined = current + new_paths
        if not self._reload_player(combined):
            return
        self.settings["sound"] = combined[0]
        self.settings["extra_sounds"] = combined[1:]
        self.settings["mode"] = "single"
        if self.split_player:
            self.split_player.sequence.cancel()
        self.active_key = None
        self.update_sounds_listbox()
        self.persist()

    def remove_sound(self):
        sel = self.sounds_listbox.curselection()
        if not sel:
            return
        if self.settings["mode"] == "split":
            return
        index = sel[0]
        current = self._all_sound_paths()
        if len(current) <= 1:
            messagebox.showinfo(APP_NAME, "At least one sound must remain.", parent=self.root)
            return
        current.pop(index)
        if not self._reload_player(current):
            return
        self.settings["sound"] = current[0]
        self.settings["extra_sounds"] = current[1:]
        self.active_key = None
        self.update_sounds_listbox()
        self.persist()

    def use_split(self):
        try:
            player = SplitPlayer(split_paths())
            try:
                self.player.stop()
            except RuntimeError:
                player.close()
                raise
        except (OSError, RuntimeError, ValueError) as error:
            messagebox.showerror(APP_NAME, f"Could not open split whistle sounds: {error}", parent=self.root)
            return
        if self.split_player:
            self.split_player.close()
        self.split_player = player
        self.settings["mode"] = "split"
        self.settings["sound"] = ""
        self.settings["extra_sounds"] = []
        self.active_key = None
        self.update_sounds_listbox()
        self.persist()

    def play(self):
        try:
            self.player.play()
        except RuntimeError as error:
            messagebox.showerror(APP_NAME, f"Could not play the whistle: {error}", parent=self.root)

    def test_press(self, _event=None):
        if self.settings["mode"] == "split":
            self.split_player.sequence.press("test")
        else:
            self.play()

    def test_release(self, _event=None):
        if self.split_player:
            self.split_player.sequence.release("test")

    def release_key(self):
        if self.active_key is not None and self.split_player:
            self.split_player.sequence.release("key")
        self.active_key = None
        self.active_focus = None
        self.key_up_checks = 0

    def check_key_state(self):
        if self.active_key is None:
            return
        if self.active_focus is not None:
            try:
                focus_matches = foreground_identity() == self.active_focus
            except OSError as error:
                self.release_key()
                self.status.set(f"Could not identify the active application: {error}")
                return
            if not focus_matches:
                self.release_key()
                return
        if user32.GetAsyncKeyState(self.active_key) & 0x8000:
            self.key_up_checks = 0
        else:
            self.key_up_checks += 1
            if self.key_up_checks >= 2:
                self.hook.forget_key(self.active_key)
                self.release_key()
                self.status.set("Recovered a missed key release. Listening globally.")

    def start_door_timer(self, started):
        try:
            if not self.door_overlay:
                self.door_overlay = DoorOverlay(self.root)
            self.door_timer.start(started, self.settings["timer_seconds"])
            self.auto_whistled = False
            self.update_door_timer()
        except (OSError, tk.TclError) as error:
            self.door_timer.clear()
            self.status.set(f"Could not display the door timer: {error}")

    def update_door_timer(self):
        if not self.door_overlay:
            return
        display = self.door_timer.display(time.monotonic())
        try:
            if display:
                text, color, in_window = display
                self.door_overlay.show(text, color)
                if in_window and self.settings["auto_whistle"] and not self.auto_whistled:
                    self.auto_whistled = True
                    if self.settings["mode"] == "split":
                        self.split_player.sequence.press("auto")
                        self.root.after(1500, lambda: self.split_player.sequence.release("auto"))
                    else:
                        self.play()
            else:
                self.door_overlay.hide()
        except (OSError, tk.TclError) as error:
            self.door_timer.clear()
            self.status.set(f"Could not update the door timer: {error}")

    def recover_input_overflow(self):
        if not self.hook.overflow.is_set():
            return
        with self.hook.filter_lock:
            while True:
                try:
                    self.events.get_nowait()
                except queue.Empty:
                    break
            self.hook.key_filter.held.clear()
            self.hook.key_filter.active.clear()
            self.hook.overflow.clear()
        self.release_key()
        self.door_timer.clear()
        if self.door_overlay:
            self.door_overlay.hide()
        self.status.set("Too many keyboard events; input was reset. Release the key and try again.")

    def process_events(self):
        self.recover_input_overflow()
        for _ in range(MAX_INPUT_EVENTS):
            try:
                event = self.events.get_nowait()
            except queue.Empty:
                break
            if event[0] == "down":
                key, hwnd, pid, started = event[1:]
                whistle = self.settings["enabled"] and key == self.hook.key
                timer = self.settings["timer"] and key == ord("T")
                image = None
                if (whistle and self.settings["target"]) or timer:
                    try:
                        image = foreground_image(hwnd, pid)
                    except OSError as error:
                        self.status.set(f"Could not identify the active application: {error}")
                if timer and image and Path(image).name.casefold() in TRAIN_EXECUTABLES:
                    self.start_door_timer(started)
                if whistle and (not self.settings["target"] or (image and same_application(image, self.settings["target"]))):
                    self.active_key = key
                    self.active_focus = (hwnd, pid) if self.settings["target"] else None
                    self.key_up_checks = 0
                    if self.settings["mode"] == "split":
                        self.split_player.sequence.press("key")
                    else:
                        self.play()
            elif event[0] == "up" and event[1] == self.active_key:
                self.release_key()
            elif event[0] == "error":
                self.release_key()
                messagebox.showerror(APP_NAME, event[1], parent=self.root)
                self.status.set("Keyboard listener stopped. Restart the application.")
        self.recover_input_overflow()
        self.check_key_state()
        self.update_door_timer()
        self.root.after(30, self.process_events)

    def close(self):
        try:
            self.hook.close()
            self.player.close()
            if self.split_player:
                self.split_player.close()
            if self.door_overlay:
                self.door_overlay.close()
        except (OSError, RuntimeError) as error:
            messagebox.showerror(APP_NAME, f"Could not cleanly close: {error}", parent=self.root)
        self.root.destroy()
        for handle in self._hicons:
            user32.DestroyIcon(handle)
        self._hicons.clear()


def main():
    set_app_user_model_id()
    root = tk.Tk()
    try:
        App(root)
    except (OSError, RuntimeError, ValueError) as error:
        messagebox.showerror(APP_NAME, f"Could not start: {error}", parent=root)
        root.destroy()
        return
    root.mainloop()


if __name__ == "__main__":
    main()
