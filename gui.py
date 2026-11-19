#!/usr/bin/env python3
"""Invincible window — GTK 4 + libadwaita on top of the bash backend (invincible.sh --gui).

The window does no thinking of its own: it sends what you type (or say) to the backend and shows what
comes back.  Everything runs on this computer; there is no network code and no API key anywhere.

  window --TEXT/LISTEN/ANSWER--> invincible.sh --gui --intent.py / stt.py / Ubuntu--> events --> window

Threading rule (GTK is single-threaded): a reader thread parses the backend's output and hands every
event to the main thread with GLib.idle_add.  Widgets are only touched from the main thread.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
from collections import deque
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional

HERE = Path(__file__).resolve().parent
APP_ID = "org.invincible.Assistant"
APP_NAME = "Invincible"
VERSION = "3.1.0"
DEVELOPERS = ["Omar Ayman Salah El-Din Zaki", "Mohamed Hussein Mohamed", "Omar Mohamed Anwar", "Fares Ahmed Hassan",
              "Hussein Sameh Mohamed", "Abdullah Mohamed Awad", "Yassin Salah Hussein", "Moaz Saber Abdullah"]

try:
    import gi

    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, Gio, GLib, Gtk, Pango
except (ImportError, ValueError) as exc:
    sys.exit("GTK 4 / libadwaita are not available for Python.\n"
             "Install them with:  sudo apt install python3-gi gir1.2-gtk-4.0 gir1.2-adw-1\n"
             f"({exc})")

from ui_models import add_get_model_rows        # noqa: E402  (needs GTK, so it comes after the check above)
from wizard import SetupWizard                  # noqa: E402


# =====================================================================================================
#  Settings  (~/.config/invincible/settings.json) — only what the backend needs
# =====================================================================================================
def _xdg(var: str, fallback: str) -> Path:
    return Path(os.environ.get(var) or Path.home() / fallback)


CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config") / "invincible"          # settings, your own copy of the system prompt
DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share") / "invincible"        # your models live in DATA_DIR/models/{stt,llm,tts}
CONFIG_FILE = CONFIG_DIR / "settings.json"
LEGACY_MODEL_DIRS = {"stt": Path.home() / "models", "llm": Path.home() / "models" / "llm",
                     "tts": Path.home() / "models" / "tts"}             # where older versions looked


def models_dir(kind: str) -> str:
    """Default folder for stt / llm / tts models.  An older ~/models/... folder is still used if it exists and the new one doesn't."""
    new = DATA_DIR / "models" / kind
    old = LEGACY_MODEL_DIRS[kind]
    return str(old if not new.is_dir() and old.is_dir() else new)


def make_model_dirs() -> None:
    for kind in ("stt", "llm", "tts"):
        try:
            (DATA_DIR / "models" / kind).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass


# the launcher (bin/invincible) sets this so "Start on login" points at it, not at a script inside share/
LAUNCHER = os.environ.get("INVINCIBLE_LAUNCHER") or str(HERE / "run.sh")
THEMES = ["system", "light", "dark"]
STT_LANGS = ["ar", "en", "auto"]
STT_LANG_LABELS = ["العربية · Arabic", "English · الإنجليزية", "Auto-detect · تلقائي"]
TTS_ENGINES = ["auto", "espeak", "piper", "spd"]
TTS_ENGINE_LABELS = ["Auto · تلقائي", "eSpeak NG", "Piper (neural voices)", "speech-dispatcher"]
FORCE_SETUP = "--setup" in sys.argv[1:]                                   # `invincible --setup` opens the setup wizard again
SKIP_SETUP = os.environ.get("INVINCIBLE_SKIP_SETUP") == "1"              # for scripts / headless tests
AUTOSTART_FILE = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "autostart" / f"{APP_ID}.desktop"


def autostart_enabled() -> bool:
    """Start on login = an autostart entry exists (that file, not the JSON, is the truth)."""
    return AUTOSTART_FILE.is_file()


def set_autostart(enabled: bool) -> bool:
    """Create or remove ~/.config/autostart/org.invincible.Assistant.desktop.  Returns True if it worked."""
    try:
        if enabled:
            AUTOSTART_FILE.parent.mkdir(parents=True, exist_ok=True)
            run_sh = LAUNCHER.replace("%", "%%")
            AUTOSTART_FILE.write_text(
                "[Desktop Entry]\nType=Application\nName=Invincible\nName[ar]=إنفنسبل\n"
                "Comment=Offline voice and text assistant for Ubuntu\n"
                f'Exec=bash "{run_sh}"\n'
                f"Icon={APP_ID}\nTerminal=false\nX-GNOME-Autostart-enabled=true\nX-GNOME-Autostart-Delay=3\n",
                encoding="utf-8")
        else:
            AUTOSTART_FILE.unlink(missing_ok=True)
        return autostart_enabled() == enabled
    except OSError:
        return False


@dataclass
class Settings:
    workdir: str = ""          # file commands only work inside this folder
    model: str = ""            # folder of the Whisper (CTranslate2) model (STT)
    stt_dir: str = ""          # folder that holds Whisper model folders (default: parent of `model`)
    stt_lang: str = "ar"       # ar | en | auto
    rec_secs: int = 5          # how long each recording lasts
    speak: bool = True         # spoken replies
    tts_engine: str = "auto"   # auto | espeak | piper | spd
    tts_voice: str = "ar"      # eSpeak voice name
    tts_dir: str = ""          # folder that holds Piper voices (.onnx)
    tts_model: str = ""        # Piper voice file name inside tts_dir ("" = none)
    tts_speed: int = 145       # speaking speed, words per minute
    llm_dir: str = ""          # folder that holds the .gguf language models
    llm_model: str = ""        # file name inside llm_dir; "" = no language model (built-in rules only)
    sys_prompt: str = ""       # the model's instructions (default: sys_pro.txt next to this file)
    theme: str = "system"      # system | light | dark
    autostart: bool = False    # start Invincible when you log in (mirrors the autostart file)
    first_run: bool = True     # True until Settings has been opened once (drives the "no models chosen yet" hints)
    license_accepted: bool = False  # the MIT license + disclaimer were accepted in the setup wizard
    setup_done: bool = False   # the first-run setup wizard was finished or skipped
    unrestricted: bool = False  # experimental: commands may use any path on the system (see README)

    def __post_init__(self) -> None:
        self.workdir = self.workdir or os.environ.get("INVINCIBLE_DIR") or str(Path.home() / "Invincible")
        # no model is chosen by default: the app starts without any and Settings tells the user (model == "")
        self.stt_dir = self.stt_dir or (str(Path(os.path.expanduser(self.model)).parent) if self.model else models_dir("stt"))
        self.tts_dir = self.tts_dir or models_dir("tts")
        self.llm_dir = self.llm_dir or models_dir("llm")
        own_prompt = CONFIG_DIR / "sys_pro.txt"                    # your editable copy wins over the packaged one
        self.sys_prompt = self.sys_prompt or str(own_prompt if own_prompt.is_file() else HERE / "sys_pro.txt")

    @classmethod
    def load(cls) -> "Settings":
        try:
            data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        if isinstance(data, dict) and data and "first_run" not in data:
            data["first_run"] = False                           # settings from an older version: not a first run
        if isinstance(data, dict) and data and "setup_done" not in data:
            data["setup_done"] = data["license_accepted"] = True   # an existing install: don't show the setup wizard again
        known = {f.name: f.type for f in fields(cls)}
        clean = {"model": os.environ.get("INVINCIBLE_MODEL", "")}
        for key, value in (data.items() if isinstance(data, dict) else []):
            if key in known and isinstance(value, (str, int, bool)):
                clean[key] = value
        settings = cls(**clean)
        settings.autostart = autostart_enabled()
        try:
            settings.rec_secs = max(2, min(15, int(settings.rec_secs)))
        except (TypeError, ValueError):
            settings.rec_secs = 5
        if settings.theme not in THEMES:
            settings.theme = "system"
        if settings.stt_lang not in STT_LANGS:
            settings.stt_lang = "ar"
        if settings.tts_engine not in TTS_ENGINES:
            settings.tts_engine = "auto"
        try:
            settings.tts_speed = max(80, min(300, int(settings.tts_speed)))
        except (TypeError, ValueError):
            settings.tts_speed = 145
        return settings

    def save(self) -> None:
        try:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_FILE.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            pass                                            # settings are a convenience, never a crash

    def env(self) -> Dict[str, str]:
        env = dict(os.environ)
        llm = os.path.join(os.path.expanduser(self.llm_dir), os.path.basename(self.llm_model)) if self.llm_model else ""
        env.update(INVINCIBLE_DIR=self.workdir, INVINCIBLE_MODEL=self.model,
                   INVINCIBLE_REC_SECS=str(self.rec_secs), INVINCIBLE_SPEAK="1" if self.speak else "0",
                   INVINCIBLE_UNRESTRICTED="1" if self.unrestricted else "0",
                   INVINCIBLE_STT_LANG=self.stt_lang, INVINCIBLE_TTS_ENGINE=self.tts_engine,
                   INVINCIBLE_TTS_VOICE=self.tts_voice or "ar", INVINCIBLE_TTS_SPEED=str(self.tts_speed),
                   INVINCIBLE_TTS_MODEL=(os.path.join(os.path.expanduser(self.tts_dir), os.path.basename(self.tts_model))
                                         if self.tts_model else ""),
                   INVINCIBLE_LLM=llm,                          # set but empty = rules only (the backend checks)
                   INVINCIBLE_SYSPROMPT=os.path.expanduser(self.sys_prompt))
        return env


def list_models(folder: str) -> List[str]:
    """File names of the .gguf language models found in a folder (sorted, no sub-folders)."""
    try:
        return sorted(f.name for f in Path(os.path.expanduser(folder)).iterdir()
                      if f.is_file() and f.suffix.lower() == ".gguf")
    except OSError:
        return []


def list_stt_models(folder: str) -> List[str]:
    """Names of Whisper (CTranslate2) model folders inside `folder` (a folder holding model.bin)."""
    try:
        return sorted(d.name for d in Path(os.path.expanduser(folder)).iterdir()
                      if d.is_dir() and (d / "model.bin").is_file())
    except OSError:
        return []


def list_tts_models(folder: str) -> List[str]:
    """File names of Piper voices (.onnx) in a folder."""
    try:
        return sorted(f.name for f in Path(os.path.expanduser(folder)).iterdir()
                      if f.is_file() and f.suffix.lower() == ".onnx")
    except OSError:
        return []


# =====================================================================================================
#  Backend — the bash script, driven over a pipe.  No GTK in here.
# =====================================================================================================
class Backend:
    """Runs ``invincible.sh --gui``.  ``on_event(kind, text)`` is called from a reader thread."""

    def __init__(self, settings: Settings, on_event: Callable[[str, str], None]) -> None:
        self.settings, self.on_event = settings, on_event
        self.proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    def start(self) -> None:
        proc = subprocess.Popen(["bash", str(HERE / "invincible.sh"), "--gui"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, encoding="utf-8", errors="replace", bufsize=1,
                                env=self.settings.env(), start_new_session=True)
        self.proc = proc
        threading.Thread(target=self._read, args=(proc,), name="backend-reader", daemon=True).start()

    def _read(self, proc: subprocess.Popen) -> None:
        for line in proc.stdout:
            if proc is not self.proc:                       # an old backend that was replaced: ignore it
                return
            kind, _, text = line.rstrip("\n").partition("\t")
            self.on_event(kind, text)
        if proc is self.proc:
            self.on_event("EXIT", "")

    def send(self, line: str) -> bool:
        with self._lock:
            try:
                self.proc.stdin.write(line.replace("\n", " ") + "\n")
                self.proc.stdin.flush()
                return True
            except (OSError, ValueError, AttributeError):
                return False

    def stop(self) -> None:
        proc, self.proc = self.proc, None
        if proc is None:
            return
        try:
            proc.stdin.close()                              # EOF = "please finish": the backend cleans up itself
        except OSError:
            pass
        try:
            proc.wait(timeout=1.5)
        except subprocess.TimeoutExpired:                   # still busy (e.g. speaking): stop its whole group
            try:
                os.killpg(proc.pid, signal.SIGTERM)
                proc.wait(timeout=1.5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except OSError:
                    pass

    def restart(self) -> None:
        self.stop()
        self.start()


# =====================================================================================================
#  Suggestions (a trie: all phrases that start with what you typed, independent of how many phrases)
# =====================================================================================================
class Trie:
    class _Node:
        __slots__ = ("children", "terminal")

        def __init__(self) -> None:
            self.children: Dict[str, "Trie._Node"] = {}
            self.terminal = False

    def __init__(self, phrases=()) -> None:
        self._root = Trie._Node()
        for phrase in phrases:
            node = self._root
            for ch in phrase.lower():
                node = node.children.setdefault(ch, Trie._Node())
            node.terminal = True

    def complete(self, prefix: str, limit: int = 3) -> List[str]:
        node, prefix = self._root, prefix.lower()
        for ch in prefix:
            node = node.children.get(ch)
            if node is None:
                return []
        found: List[str] = []

        def walk(n: "Trie._Node", path: str) -> None:
            if len(found) >= limit:
                return
            if n.terminal and path != prefix:
                found.append(path)
            for ch in sorted(n.children):
                walk(n.children[ch], path + ch)

        walk(node, prefix)
        return found


# (button label, command it sends) — Arabic first, English next to it
EXAMPLES = [("📁 اعرض الملفات · list files", "اعرض الملفات"),
            ("🦊 افتح فايرفوكس · open firefox", "افتح فايرفوكس"),
            ("📊 موارد النظام · resources", "موارد النظام"),
            ("⚙️ العمليات · processes", "اعرض العمليات")]
PHRASES = ["اعرض الملفات", "اعمل ملف جديد ", "اعمل مجلد جديد ", "امسح ملف ", "غير اسم ملف ", "افتح فايرفوكس", "اقفل فايرفوكس",
           "افتح كروم", "افتح الحاسبة", "افتح الطرفية", "افتح مدير الملفات", "اعرض العمليات", "موارد النظام", "خروج",
           "list files", "create file ", "create folder ", "delete file ", "rename file ", "open firefox", "close firefox",
           "open calculator", "open terminal", "show processes", "system resources", "exit"]

UNRESTRICTED_PHRASES = ["go to downloads", "go to documents", "go to desktop", "where am i", "list files in ", "move ", "copy ",
                        "remove ", "find ", "read ", "open downloads", "how big is ", "create file ", "create folder ",
                        "روح للتنزيلات", "روح للمستندات", "روح لسطح المكتب", "انا فين", "ابحث عن ", "انقل ", "انسخ "]

ARABIC = re.compile(r"[\u0600-\u06FF]")
LETTER = re.compile(r"[^\W\d_]", re.UNICODE)


def starts_arabic(text: str) -> bool:
    first = LETTER.search(text)
    return bool(first and ARABIC.match(first.group(0)))


# =====================================================================================================
#  Main window
# =====================================================================================================
def apply_color_scheme(name: str) -> None:
    scheme = {"light": Adw.ColorScheme.FORCE_LIGHT, "dark": Adw.ColorScheme.FORCE_DARK}.get(name, Adw.ColorScheme.DEFAULT)
    Adw.StyleManager.get_default().set_color_scheme(scheme)


def clear_children(box) -> None:
    child = box.get_first_child()
    while child is not None:
        nxt = child.get_next_sibling()
        box.remove(child)
        child = nxt


MAX_BUBBLES = 300
STATUS_READY = "جاهز · Ready"


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, settings: Settings) -> None:
        super().__init__(application=app, title=APP_NAME, default_width=760, default_height=700)
        self.settings = settings
        self._busy = True                                   # until the backend says HELLO
        self._hands_free = False
        self._voice_ok = False
        self._voice_why = ""
        self._closing = False
        self._restarts = 0
        self._out: List[str] = []                           # OUT lines waiting to become one bubble
        self._bubbles = 0
        self._history: Deque[str] = deque(maxlen=50)
        self._history_pos = 0
        self._tick_id = 0
        self._left = 0
        self._trie = Trie(PHRASES + (UNRESTRICTED_PHRASES if settings.unrestricted else []))

        self._build_ui()
        apply_color_scheme(settings.theme)
        self.connect("close-request", self._on_close)
        self.backend = Backend(settings, lambda kind, text: GLib.idle_add(self._on_event, kind, text))
        self._start_backend()

    # ------------------------------------------------------------------ layout
    def _build_ui(self) -> None:
        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()

        header = Adw.HeaderBar()
        self.window_title = Adw.WindowTitle(title=APP_NAME, subtitle=STATUS_READY)
        header.set_title_widget(self.window_title)
        self.hands_free_btn = Gtk.ToggleButton(label="🎧 استماع مستمر")
        self.hands_free_btn.set_tooltip_text("Hands-free: keep listening / استمع باستمرار")
        self.hands_free_btn.connect("toggled", self._on_hands_free)
        header.pack_start(self.hands_free_btn)
        header.pack_end(Gtk.MenuButton(icon_name="open-menu-symbolic", menu_model=self._build_menu(), primary=True))
        view.add_top_bar(header)

        self.banner = Adw.Banner(title="", button_label="الإعدادات · Settings")
        self.banner.connect("button-clicked", lambda _b: self.open_settings())
        view.add_top_bar(self.banner)

        self.stack = Gtk.Stack()
        self.empty_page = Adw.StatusPage(icon_name="audio-input-microphone-symbolic", title="كيف أساعدك؟ · How can I help?")
        chips = Gtk.FlowBox()
        chips.set_selection_mode(Gtk.SelectionMode.NONE)
        chips.set_max_children_per_line(2)
        chips.set_halign(Gtk.Align.CENTER)
        for label, command in EXAMPLES:
            button = Gtk.Button(label=label)
            button.add_css_class("pill")
            button.connect("clicked", lambda _b, text=command: self._submit(text))
            chips.insert(button, -1)
        self.empty_page.set_child(chips)
        self._set_empty_description("")
        self.stack.add_named(self.empty_page, "empty")
        self.stack.add_named(self._build_chat_page(), "chat")
        view.set_content(self.stack)
        view.add_bottom_bar(self._build_input_area())

        self.toasts.set_child(view)
        self.set_content(self.toasts)

    @staticmethod
    def _build_menu():
        menu = Gio.Menu()
        menu.append("الإعدادات · Settings", "app.preferences")
        menu.append("معالج الإعداد وتنزيل النماذج · Setup wizard (get models)", "app.setup")
        menu.append("مسح المحادثة · Clear conversation", "app.clear")
        menu.append("إعادة تشغيل · Restart assistant", "app.restart")
        section = Gio.Menu()
        section.append("حول · About Invincible", "app.about")
        section.append("خروج · Quit", "app.quit")
        menu.append_section(None, section)
        return menu

    def _build_chat_page(self):
        self.chat_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for setter in (self.chat_box.set_margin_top, self.chat_box.set_margin_bottom,
                       self.chat_box.set_margin_start, self.chat_box.set_margin_end):
            setter(12)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(720)
        clamp.set_child(self.chat_box)
        self.scroller = Gtk.ScrolledWindow()
        self.scroller.set_vexpand(True)
        self.scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.scroller.set_child(clamp)
        return self.scroller

    def _build_input_area(self):
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        for setter in (outer.set_margin_top, outer.set_margin_bottom, outer.set_margin_start, outer.set_margin_end):
            setter(10)
        self.chips = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        outer.append(self.chips)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.entry = Gtk.Entry()
        self.entry.set_hexpand(True)
        self.entry.set_placeholder_text("اكتب أمراً… · Type a command…")
        self.entry.connect("activate", lambda _e: self._on_send())
        self.entry.connect("changed", self._on_entry_changed)
        keys = Gtk.EventControllerKey()
        keys.connect("key-pressed", self._on_key)
        self.entry.add_controller(keys)
        row.append(self.entry)

        self.send_btn = Gtk.Button.new_from_icon_name("go-next-symbolic")
        self.send_btn.add_css_class("suggested-action")
        self.send_btn.add_css_class("circular")
        self.send_btn.set_tooltip_text("Send / إرسال")
        self.send_btn.connect("clicked", lambda _b: self._on_send())
        row.append(self.send_btn)

        self.mic_btn = Gtk.Button.new_from_icon_name("audio-input-microphone-symbolic")
        self.mic_btn.add_css_class("circular")
        self.mic_btn.set_tooltip_text("Speak a command / تكلم")
        self.mic_btn.connect("clicked", lambda _b: self._listen())
        row.append(self.mic_btn)
        outer.append(row)
        self.entry.grab_focus()
        self._refresh_controls()
        return outer

    # ------------------------------------------------------------------ small helpers
    def _set_empty_description(self, workdir: str) -> None:
        text = "اكتب أمراً أو اضغط على الميكروفون\nType a command or press the microphone."
        if workdir:
            text += "\n\n📁 " + GLib.markup_escape_text(workdir, -1)
        self.empty_page.set_description(text)

    def _set_status(self, text: str) -> None:
        self.window_title.set_subtitle(text)

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast.new(text))

    def _refresh_controls(self) -> None:
        self.send_btn.set_sensitive(not self._busy)
        self.mic_btn.set_sensitive(self._voice_ok and not self._busy)
        self.hands_free_btn.set_sensitive(self._voice_ok)

    def _first_run_text(self) -> str:
        stt = self.settings.model and os.path.isdir(os.path.expanduser(self.settings.model))
        llm = self.settings.llm_model and os.path.isfile(os.path.join(os.path.expanduser(self.settings.llm_dir),
                                                                       os.path.basename(self.settings.llm_model)))
        lines = ["👋 أهلاً! لم تختر النماذج بعد · Welcome! You haven't chosen your models yet:",
                 ("✅ " if stt else "⬜ ") + "🎙️ STT (speech → text): " + (os.path.basename(self.settings.model) if stt
                                                                         else "not chosen — voice input is off"),
                 ("✅ " if llm else "⬜ ") + "🧠 Thinking model: " + (self.settings.llm_model if llm
                                                                    else "not chosen — using the built-in rules"),
                 "🔊 TTS (voice replies): eSpeak (built in, no model needed)",
                 "⌨️ Typing works right now. Menu → Setup wizard (or Settings) to download or choose models."]
        return "\n".join(lines) if not (stt and llm) else ""

    def _update_banner(self) -> None:
        text = self._voice_why
        if self.settings.first_run and self._first_run_text():
            text = "👋 لم تختر النماذج بعد · No models chosen yet — pick them in Settings (typing works already)."
        self.banner.set_title(text)
        self.banner.set_revealed(bool(text))

    def _set_voice(self, ok: bool, why: str = "") -> None:
        self._voice_ok = ok
        self._voice_why = why
        self._update_banner()
        if not ok and self.hands_free_btn.get_active():
            self.hands_free_btn.set_active(False)
        self.mic_btn.set_tooltip_text("Speak a command / تكلم" if ok else why)
        self._refresh_controls()

    def add_bubble(self, kind: str, text: str) -> None:
        """kind: user | assistant | error | notice | output"""
        label = Gtk.Label(label=text)
        label.set_wrap(True)
        label.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
        label.set_xalign(0.0)
        label.set_selectable(True)
        label.set_max_width_chars(60)
        if kind == "output":
            label.add_css_class("monospace")
        elif starts_arabic(text):                           # Arabic reads right-to-left
            label.set_direction(Gtk.TextDirection.RTL)
        bubble = Gtk.Box()
        bubble.append(label)
        bubble.add_css_class("bubble")
        bubble.add_css_class(kind)
        bubble.set_halign(Gtk.Align.END if kind == "user" else Gtk.Align.START)
        self.chat_box.append(bubble)
        self._bubbles += 1
        if self._bubbles > MAX_BUBBLES:                     # bounded memory for long sessions
            self.chat_box.remove(self.chat_box.get_first_child())
            self._bubbles -= 1
        self.stack.set_visible_child_name("chat")
        GLib.idle_add(self._scroll_down)

    def _flush_output(self) -> None:
        if self._out:
            self.add_bubble("output", "\n".join(self._out))
            self._out = []

    def _scroll_down(self) -> bool:
        adj = self.scroller.get_vadjustment()
        adj.set_value(adj.get_upper() - adj.get_page_size())
        return False

    def clear_conversation(self) -> None:
        clear_children(self.chat_box)
        self._bubbles = 0
        self._out = []
        self.stack.set_visible_child_name("empty")

    # ------------------------------------------------------------------ recording countdown
    def _start_countdown(self, secs: int) -> None:
        self._stop_countdown()
        self._left = secs
        self.mic_btn.add_css_class("recording")
        self._set_status(f"🎙️ تكلم الآن · Speak now… {self._left}s")
        self._tick_id = GLib.timeout_add(1000, self._tick)

    def _tick(self) -> bool:
        self._left -= 1
        if self._left <= 0:
            self._tick_id = 0
            self.mic_btn.remove_css_class("recording")
            self._set_status("جاري الفهم · Thinking…")
            return False
        self._set_status(f"🎙️ تكلم الآن · Speak now… {self._left}s")
        return True

    def _stop_countdown(self) -> None:
        if self._tick_id:
            GLib.source_remove(self._tick_id)
            self._tick_id = 0
        self.mic_btn.remove_css_class("recording")

    # ------------------------------------------------------------------ talking to the backend
    def _start_backend(self) -> None:
        try:
            self.backend.start()
        except OSError as exc:
            self.add_bubble("error", f"Could not start the backend (bash): {exc}")

    def _send(self, line: str, status: str) -> bool:
        if self._busy:
            return False
        if not self.backend.send(line):
            self.add_bubble("error", "المساعد متوقف · The assistant is not running. Menu → Restart assistant.")
            return False
        self._busy = True
        self._set_status(status)
        self._refresh_controls()
        return True

    def _submit(self, text: str) -> None:
        if self._busy:
            return
        if self._send("TEXT " + text, "جاري الفهم · Thinking…"):
            self._history.append(text)
            self._history_pos = len(self._history)
            self.add_bubble("user", text)

    def _listen(self) -> None:
        if self._voice_ok:
            self._send("LISTEN", "جاري الاستعداد · Getting ready…")

    def _on_event(self, kind: str, text: str) -> bool:      # always on the GTK main thread
        if kind == "HELLO":
            self._busy = False
            self._set_empty_description(text)
            self._set_status(STATUS_READY)
            self._refresh_controls()
            if self.settings.first_run and self._first_run_text():
                self.add_bubble("notice", self._first_run_text())
        elif kind == "VOICE":
            self._stop_countdown()
            self._set_voice(text == "ok", "" if text == "ok" else text)
        elif kind == "OUT":
            self._out.append(text)
        elif kind in ("SAY", "ERR"):
            self._flush_output()
            self.add_bubble("assistant" if kind == "SAY" else "error", text)
        elif kind == "REC":
            self._start_countdown(int(text) if text.isdigit() else 5)
        elif kind == "STATE":
            self._set_status({"loading": "تحميل نموذج الصوت · Loading speech model…",
                              "loadingllm": "تحميل نموذج اللغة · Loading language model…"}.get(text, "جاري الفهم · Thinking…"))
        elif kind == "NOTICE":
            self.add_bubble("notice", text)
        elif kind == "HEARD":
            self._stop_countdown()
            self.add_bubble("user", text)
        elif kind == "NOHEAR":
            self._stop_countdown()
            if not self._hands_free:
                self.add_bubble("notice", "لم أسمع شيئا · Didn't catch that")
        elif kind == "ASK":
            self._ask_delete(text)
        elif kind == "ASKCMD":
            self._ask("تأكيد؟ · Please confirm", text, "متابعة · Proceed")
        elif kind == "DONE":
            self._stop_countdown()
            self._flush_output()
            self._busy = False
            self._restarts = 0
            self._set_status("استماع مستمر · Hands-free listening…" if self._hands_free else STATUS_READY)
            self._refresh_controls()
            if self._hands_free:
                GLib.timeout_add(300, self._hands_free_tick)
        elif kind == "BYE":
            self._closing = True
            GLib.timeout_add(600, lambda: (self.close(), False)[1])
        elif kind == "EXIT":
            self._on_backend_exit()
        return False

    def _on_backend_exit(self) -> None:
        self._stop_countdown()
        self._busy = True
        self._refresh_controls()
        if self._closing:
            return
        self._restarts += 1
        if self._restarts > 3:
            self.add_bubble("error", "المساعد يتوقف باستمرار · The assistant keeps stopping. See ~/.local/state/invincible/invincible.log")
            return
        self.add_bubble("error", "توقف المساعد، جاري إعادة التشغيل… · The assistant stopped, restarting…")
        GLib.timeout_add(700, self._restart_backend)

    def _restart_backend(self) -> bool:
        self._busy = True
        self._set_status("جاري التشغيل · Starting…")
        self._refresh_controls()
        threading.Thread(target=self._restart_worker, name="backend-restart", daemon=True).start()
        return False

    def _restart_worker(self) -> None:
        try:
            self.backend.restart()
        except OSError as exc:
            GLib.idle_add(lambda: (self.add_bubble("error", f"Could not start the backend: {exc}"), False)[1])

    def restart_assistant(self) -> None:
        self._restarts = 0
        self.hands_free_btn.set_active(False)
        self._restart_backend()

    def models_changed(self) -> None:
        """The setup wizard changed which models are used: refresh the hints and restart the assistant."""
        self._update_banner()
        self.restart_assistant()
        self.toast("تم تحديث النماذج · Models updated")

    # ------------------------------------------------------------------ delete confirmation
    def _ask_delete(self, name: str) -> None:
        self._ask("حذف الملف؟ · Delete this file?", name, "حذف · Delete")

    def _ask(self, title: str, body: str, yes_label: str) -> None:
        """Cancel / destructive-confirm dialog; the answer goes back to the backend as ANSWER y|n."""
        dialog = Adw.AlertDialog.new(title, body)
        dialog.add_response("no", "إلغاء · Cancel")
        dialog.add_response("yes", yes_label)
        dialog.set_response_appearance("yes", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("no")
        dialog.set_close_response("no")
        dialog.connect("response", lambda _d, response: self.backend.send("ANSWER y" if response == "yes" else "ANSWER n"))
        dialog.present(self)

    # ------------------------------------------------------------------ hands-free
    def _on_hands_free(self, button) -> None:
        self._hands_free = button.get_active()
        if self._hands_free:
            self.toast("أستمع باستمرار · Listening hands-free")
            self._set_status("استماع مستمر · Hands-free listening…")
            self._hands_free_tick()
        elif not self._busy:
            self._set_status(STATUS_READY)

    def _hands_free_tick(self) -> bool:
        if self._hands_free and self._voice_ok and not self._busy:
            self._listen()
        return False

    # ------------------------------------------------------------------ typing
    def _on_entry_changed(self, entry) -> None:
        clear_children(self.chips)
        text = entry.get_text().strip()
        if not text:
            return
        for suggestion in self._trie.complete(text, limit=3):
            button = Gtk.Button(label=suggestion.strip())
            button.add_css_class("pill")
            button.add_css_class("chip")
            button.connect("clicked", lambda _b, s=suggestion: (self.entry.set_text(s), self.entry.set_position(-1)))
            self.chips.append(button)

    def _on_key(self, _controller, keyval, _keycode, _state) -> bool:
        if keyval in (Gdk.KEY_Up, Gdk.KEY_Down) and self._history:
            step = -1 if keyval == Gdk.KEY_Up else 1
            self._history_pos = max(0, min(len(self._history), self._history_pos + step))
            self.entry.set_text(self._history[self._history_pos] if self._history_pos < len(self._history) else "")
            self.entry.set_position(-1)
            return True
        if keyval == Gdk.KEY_Tab:
            first = self.chips.get_first_child()
            if first is not None:
                first.emit("clicked")
                return True
        return False

    def _on_send(self) -> None:
        text = self.entry.get_text().strip()
        if text and not self._busy:                          # keep the text if the assistant is still busy
            self.entry.set_text("")
            self._submit(text)

    # ------------------------------------------------------------------ settings / closing
    def open_settings(self) -> None:
        SettingsDialog(self, self.settings, self._on_settings_closed).present(self)

    def _on_settings_closed(self, changed: bool) -> None:
        if self.settings.first_run:                             # Settings was looked at: stop nagging about the first run
            self.settings.first_run = False
            self.settings.save()
            self._update_banner()
        if not changed:
            return
        self.settings.save()
        apply_color_scheme(self.settings.theme)
        self._trie = Trie(PHRASES + (UNRESTRICTED_PHRASES if self.settings.unrestricted else []))
        self.restart_assistant()
        self.toast("تم تطبيق الإعدادات · Settings applied")

    def _on_close(self, *_args) -> bool:
        self._closing = True
        self._stop_countdown()
        self.backend.stop()
        return False


# =====================================================================================================
#  Settings dialog
# =====================================================================================================
class SettingsDialog(Adw.PreferencesDialog):
    def __init__(self, parent, settings: Settings, on_closed: Callable[[bool], None]) -> None:
        super().__init__(title="الإعدادات · Settings")
        self._parent, self._settings, self._on_closed = parent, settings, on_closed

        page = Adw.PreferencesPage()
        general = Adw.PreferencesGroup(title="عام · General")
        self.autostart = Adw.SwitchRow(title="التشغيل عند تسجيل الدخول · Start on login",
                                       subtitle="Opens Invincible automatically when you log in to your computer.")
        self.autostart.set_active(autostart_enabled())
        general.add(self.autostart)
        page.add(general)

        files = Adw.PreferencesGroup(title="الملفات · Files",
                                     description="Commands like create / rename / delete only work inside the work folder.")
        self.workdir = self._folder_row("مجلد العمل · Work folder", settings.workdir)
        files.add(self.workdir)
        page.add(files)

        stt = Adw.PreferencesGroup(title="الاستماع · Speech to text (STT)",
                                   description="Whisper (CTranslate2) models. Everything runs offline on this computer.")
        self.stt_dir = self._folder_row("مجلد نماذج Whisper · Whisper models folder", settings.stt_dir)
        stt.add(self.stt_dir)
        self.stt = Adw.ComboRow(title="نموذج الاستماع · STT model")
        self._stt_names: List[str] = []
        model_path = os.path.normpath(os.path.expanduser(settings.model)) if settings.model else ""
        self._fill_stt(os.path.basename(model_path) if model_path else "", model_path or None)
        self.stt_dir.connect("changed", lambda _r: self._fill_stt(self._selected_stt(), None))
        stt.add(self.stt)
        add_get_model_rows(stt, "stt", self.stt_dir, lambda name: self._fill_stt(name, None), self._toast)
        self.stt_lang = Adw.ComboRow(title="لغة الاستماع · Language")
        self.stt_lang.set_model(Gtk.StringList.new(STT_LANG_LABELS))
        self.stt_lang.set_selected(STT_LANGS.index(settings.stt_lang) if settings.stt_lang in STT_LANGS else 0)
        stt.add(self.stt_lang)
        self.secs = Adw.SpinRow.new_with_range(2, 15, 1)
        self.secs.set_title("مدة التسجيل · Recording seconds")
        self.secs.set_value(settings.rec_secs)
        stt.add(self.secs)
        page.add(stt)

        tts = Adw.PreferencesGroup(title="الرد بالصوت · Text to speech (TTS)",
                                   description="Pick the voice engine. Piper needs `pip install piper-tts` and a .onnx voice file.")
        self.speak = Adw.SwitchRow(title="الرد بالصوت · Spoken replies")
        self.speak.set_active(settings.speak)
        tts.add(self.speak)
        self.tts_engine = Adw.ComboRow(title="المحرك · Engine")
        self.tts_engine.set_model(Gtk.StringList.new(TTS_ENGINE_LABELS))
        self.tts_engine.set_selected(TTS_ENGINES.index(settings.tts_engine) if settings.tts_engine in TTS_ENGINES else 0)
        tts.add(self.tts_engine)
        self.tts_voice = Adw.EntryRow(title="صوت eSpeak · eSpeak voice (ar, en-us, ar+f3 …)")
        self.tts_voice.set_text(settings.tts_voice)
        tts.add(self.tts_voice)
        self.tts_dir = self._folder_row("مجلد أصوات Piper · Piper voices folder (.onnx)", settings.tts_dir)
        tts.add(self.tts_dir)
        self.tts_model = Adw.ComboRow(title="صوت Piper · Piper voice")
        self._tts_names: List[str] = []
        self._fill_tts(settings.tts_model)
        self.tts_dir.connect("changed", lambda _r: self._fill_tts(self._selected_tts()))
        tts.add(self.tts_model)
        add_get_model_rows(tts, "tts", self.tts_dir, self._fill_tts, self._toast)
        self.tts_speed = Adw.SpinRow.new_with_range(80, 300, 5)
        self.tts_speed.set_title("السرعة · Speed (words per minute)")
        self.tts_speed.set_value(settings.tts_speed)
        tts.add(self.tts_speed)
        test = Adw.ActionRow(title="تجربة الصوت · Test voice", subtitle="Plays a short sentence with the choices above.")
        test_btn = Gtk.Button(label="▶ Play · تشغيل", valign=Gtk.Align.CENTER)
        test_btn.connect("clicked", lambda _b: self._test_voice())
        test.add_suffix(test_btn)
        tts.add(test)
        page.add(tts)

        brain = Adw.PreferencesGroup(
            title="التفكير · Thinking (language model)",
            description="What you say or type goes to this local model, which picks the action. "
                        "Off = built-in rules only. Offline, no internet.")
        self.llm_dir = self._folder_row("مجلد النماذج · Models folder (.gguf)", settings.llm_dir)
        brain.add(self.llm_dir)
        self.llm = Adw.ComboRow(title="النموذج · Model")
        self._model_names: List[str] = []
        self._fill_models(settings.llm_model)
        self.llm_dir.connect("changed", lambda _r: self._fill_models(self._selected_model()))   # re-scan on edit
        brain.add(self.llm)
        add_get_model_rows(brain, "llm", self.llm_dir, self._fill_models, self._toast)
        self.prompt = Adw.EntryRow(title="تعليمات النموذج · System prompt file (edits apply instantly)")
        self.prompt.set_text(settings.sys_prompt)
        edit = Gtk.Button.new_from_icon_name("document-edit-symbolic")
        edit.add_css_class("flat")
        edit.set_valign(Gtk.Align.CENTER)
        edit.set_tooltip_text("Open in text editor / تعديل")
        edit.connect("clicked", lambda _b: self._edit_prompt())
        self.prompt.add_suffix(edit)
        brain.add(self.prompt)
        page.add(brain)

        look = Adw.PreferencesGroup(title="المظهر · Appearance")
        self.theme = Adw.ComboRow(title="السمة · Theme")
        self.theme.set_model(Gtk.StringList.new(["System · النظام", "Light · فاتح", "Dark · داكن"]))
        self.theme.set_selected(THEMES.index(settings.theme) if settings.theme in THEMES else 0)
        look.add(self.theme)
        page.add(look)

        experimental = Adw.PreferencesGroup(title="تجريبي · Experimental",
                                            description="Features that are still being tested. Off by default.")
        self.unrestricted = Adw.SwitchRow(
            title="الوضع غير المقيد · Unrestricted mode",
            subtitle="Ask for anything system-wide: change directory, list files of any folder, move, copy, find and remove "
                     "files anywhere, read files, open them, run shell commands. Deleting and shell commands always ask first "
                     "(deleted items go to the Trash). Use with care.")
        self.unrestricted.set_active(settings.unrestricted)
        experimental.add(self.unrestricted)
        page.add(experimental)

        self.add(page)
        self.connect("closed", self._on_dialog_closed)

    def _toast(self, text: str) -> None:
        self.add_toast(Adw.Toast.new(text))

    OFF_LABEL = "بدون نموذج · Off (rules only)"

    def _fill_models(self, wanted: str) -> None:
        """Fill the model drop-down from the models folder; keep `wanted` selected (even if its file is missing)."""
        names = list_models(self.llm_dir.get_text())
        labels = [self.OFF_LABEL] + names
        if wanted and wanted not in names:
            names = names + [wanted]
            labels.append(f"{wanted}  ⚠ not found")
        self._model_names = names
        self.llm.set_model(Gtk.StringList.new(labels))
        self.llm.set_selected(names.index(wanted) + 1 if wanted in names else 0)
        self.llm.set_subtitle(f"{len(list_models(self.llm_dir.get_text()))} .gguf in folder")

    def _selected_model(self) -> str:
        index = int(self.llm.get_selected())
        return self._model_names[index - 1] if 0 < index <= len(self._model_names) else ""

    OFF_VOICE = "بدون · None"

    NONE_STT = "لم يُختر بعد · Not chosen yet"

    def _fill_stt(self, wanted: str, wanted_path) -> None:
        """Whisper model drop-down from the STT folder; keeps the current model selected even if it lives elsewhere."""
        folder = os.path.normpath(os.path.expanduser(self.stt_dir.get_text().strip()))
        names = list_stt_models(folder)
        labels = [self.NONE_STT] + names
        self._stt_extra = None
        if wanted and wanted not in names:
            names = names + [wanted]
            labels.append(f"{wanted}  ⚠ not in folder")
            self._stt_extra = wanted_path                        # remember the full path of a model outside the folder
        self._stt_names = names
        self.stt.set_model(Gtk.StringList.new(labels))
        self.stt.set_selected(names.index(wanted) + 1 if wanted in names else 0)
        found = len(list_stt_models(folder))
        self.stt.set_subtitle(f"{found} model(s) in folder" if found else
                              "No Whisper model in this folder yet — voice input stays off until you add one")

    def _selected_stt(self) -> str:
        i = int(self.stt.get_selected())
        return self._stt_names[i - 1] if 0 < i <= len(self._stt_names) else ""

    def _stt_path(self) -> str:
        name = self._selected_stt()
        if not name:
            return ""
        if self._stt_extra and name == os.path.basename(self._stt_extra):
            return self._stt_extra
        return os.path.join(os.path.expanduser(self.stt_dir.get_text().strip()), name)

    def _fill_tts(self, wanted: str) -> None:
        names = list_tts_models(self.tts_dir.get_text())
        labels = [self.OFF_VOICE] + names
        if wanted and wanted not in names:
            names = names + [wanted]
            labels.append(f"{wanted}  ⚠ not found")
        self._tts_names = names
        self.tts_model.set_model(Gtk.StringList.new(labels))
        self.tts_model.set_selected(names.index(wanted) + 1 if wanted in names else 0)
        self.tts_model.set_subtitle(f"{len(list_tts_models(self.tts_dir.get_text()))} .onnx in folder")

    def _selected_tts(self) -> str:
        i = int(self.tts_model.get_selected())
        return self._tts_names[i - 1] if 0 < i <= len(self._tts_names) else ""

    def _test_voice(self) -> None:
        trial = self._collect()
        trial.speak = True
        try:
            subprocess.Popen(["bash", str(HERE / "invincible.sh"), "--say", "مرحبا، أنا جاهز. Hello, I am ready."],
                             env=trial.env(), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.add_toast(Adw.Toast.new("Could not play · تعذر التشغيل"))

    def _edit_prompt(self) -> None:
        path = os.path.expanduser(self.prompt.get_text().strip())
        if os.path.isfile(path) and not os.access(path, os.W_OK):      # packaged copy (read-only): edit your own copy
            mine = CONFIG_DIR / "sys_pro.txt"
            try:
                CONFIG_DIR.mkdir(parents=True, exist_ok=True)
                if not mine.is_file():
                    shutil.copyfile(path, mine)
                path = str(mine)
                self.prompt.set_text(path)
            except OSError:
                pass
        if not os.path.isfile(path):
            self.add_toast(Adw.Toast.new("File not found · الملف غير موجود"))
            return
        try:
            subprocess.Popen(["xdg-open", path], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError:
            self.add_toast(Adw.Toast.new("Could not open an editor · تعذر فتح المحرر"))

    def _folder_row(self, title: str, value: str):
        row = Adw.EntryRow(title=title)
        row.set_text(value)
        button = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        button.add_css_class("flat")
        button.set_valign(Gtk.Align.CENTER)
        button.set_tooltip_text("Browse… / استعراض")
        button.connect("clicked", lambda _b: self._browse(row))
        row.add_suffix(button)
        return row

    def _browse(self, row) -> None:
        chooser = Gtk.FileDialog()
        chooser.set_title("Choose a folder · اختر مجلداً")

        def done(dialog, result) -> None:
            try:
                folder = dialog.select_folder_finish(result)
            except GLib.Error:
                return                                       # cancelled
            if folder is not None and folder.get_path():
                row.set_text(folder.get_path())

        chooser.select_folder(self._parent, None, done)

    def _collect(self) -> "Settings":
        s = self._settings
        return Settings(workdir=os.path.expanduser(self.workdir.get_text().strip()) or s.workdir,
                        model=self._stt_path(),
                        stt_dir=os.path.expanduser(self.stt_dir.get_text().strip()) or s.stt_dir,
                        stt_lang=STT_LANGS[min(int(self.stt_lang.get_selected()), len(STT_LANGS) - 1)],
                        rec_secs=int(self.secs.get_value()), speak=bool(self.speak.get_active()),
                        tts_engine=TTS_ENGINES[min(int(self.tts_engine.get_selected()), len(TTS_ENGINES) - 1)],
                        tts_voice=self.tts_voice.get_text().strip() or "ar",
                        tts_dir=os.path.expanduser(self.tts_dir.get_text().strip()) or s.tts_dir,
                        tts_model=self._selected_tts(), tts_speed=int(self.tts_speed.get_value()),
                        llm_dir=os.path.expanduser(self.llm_dir.get_text().strip()) or s.llm_dir,
                        llm_model=self._selected_model(),
                        sys_prompt=os.path.expanduser(self.prompt.get_text().strip()) or s.sys_prompt,
                        theme=THEMES[min(int(self.theme.get_selected()), len(THEMES) - 1)],
                        autostart=bool(self.autostart.get_active()), first_run=False,
                        license_accepted=s.license_accepted, setup_done=s.setup_done,
                        unrestricted=bool(self.unrestricted.get_active()))

    def _on_dialog_closed(self, *_args) -> None:
        s = self._settings
        new = self._collect()
        if new.autostart != autostart_enabled() and not set_autostart(new.autostart):   # applies at once, no restart needed
            self._parent.toast("تعذر تغيير التشغيل عند الدخول · Could not change start on login")
        new.autostart = autostart_enabled()
        old, now = asdict(s), asdict(new)
        old.pop("first_run"); now.pop("first_run")        # (license_accepted / setup_done are passed through unchanged)
        autostart_changed = old.pop("autostart") != now.pop("autostart")
        changed = old != now                                   # anything but autostart needs the assistant restarted
        for key, value in asdict(new).items():
            setattr(s, key, value)
        if autostart_changed and not changed:
            s.save()
        self._on_closed(changed)


# =====================================================================================================
#  Application
# =====================================================================================================
class InvincibleApplication(Adw.Application):
    def __init__(self) -> None:
        flags = getattr(Gio.ApplicationFlags, "DEFAULT_FLAGS", None) or Gio.ApplicationFlags.FLAGS_NONE
        super().__init__(application_id=APP_ID, flags=flags)
        make_model_dirs()
        self.settings = Settings.load()

    def do_startup(self) -> None:                            # vfunc: chain up first so GTK + libadwaita are initialised
        Adw.Application.do_startup(self)
        self._load_css()
        theme = Gtk.IconTheme.get_for_display(Gdk.Display.get_default())
        theme.add_search_path(str(HERE / "icons"))           # finds the app icon without installing anything
        Gtk.Window.set_default_icon_name(APP_ID)
        for name, callback, accels in (("preferences", lambda *_: self._with_window("open_settings"), ["<primary>comma"]),
                                       ("clear", lambda *_: self._with_window("clear_conversation"), ["<primary>l"]),
                                       ("restart", lambda *_: self._with_window("restart_assistant"), []),
                                       ("setup", lambda *_: self.show_setup(first=False), []),
                                       ("about", self._act_about, []),
                                       ("quit", lambda *_: self.quit(), ["<primary>q"])):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", callback)
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def do_activate(self) -> None:
        window = self.props.active_window
        if window is None:
            if FORCE_SETUP or (not self.settings.setup_done and not SKIP_SETUP):
                self.show_setup(first=True)                      # first launch after installing: license, models, download
                return
            window = MainWindow(self, self.settings)
        window.present()

    def show_setup(self, first: bool = False) -> None:
        """The setup wizard.  `first`: it was the first thing shown, so the main window opens when it is done."""
        def finished() -> None:
            if first:
                MainWindow(self, self.settings).present()        # opened before the wizard closes, so the app keeps running
            else:
                self._with_window("models_changed")

        for window in self.get_windows():
            if isinstance(window, SetupWizard):                  # already open: just bring it forward
                window.present()
                return
        SetupWizard(self, self.settings, HERE, finished).present()

    def _main_window(self):
        """The chat window (the active window can also be the setup wizard, which has no such methods)."""
        for window in self.get_windows():
            if isinstance(window, MainWindow):
                return window
        return None

    def _with_window(self, method: str) -> None:
        window = self._main_window()
        if window is not None:
            getattr(window, method)()

    @staticmethod
    def _load_css() -> None:
        provider = Gtk.CssProvider()
        css = (HERE / "style.css").read_text(encoding="utf-8")
        try:
            provider.load_from_string(css)                   # GTK 4.12+
        except AttributeError:
            provider.load_from_data(css.encode("utf-8"), -1)
        Gtk.StyleContext.add_provider_for_display(Gdk.Display.get_default(), provider,
                                                  Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)

    def _act_about(self, *_args) -> None:
        about = Adw.AboutDialog()
        about.set_application_name(APP_NAME)
        about.set_application_icon(APP_ID)
        about.set_developer_name("Team Invincible")
        about.set_version(VERSION)
        about.set_comments("مساعد صوتي لأوبونتو · An offline voice/text assistant for Ubuntu (GTK 4 + bash).")
        about.set_license_type(Gtk.License.MIT_X11)
        about.set_developers(DEVELOPERS)
        about.present(self.props.active_window)


def main() -> int:
    GLib.set_prgname(APP_ID)
    GLib.set_application_name(APP_NAME)
    return InvincibleApplication().run(sys.argv[:1])


if __name__ == "__main__":
    raise SystemExit(main())
