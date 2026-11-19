"""GTK pieces for getting models (GTK 4 + libadwaita).  Used by the setup wizard (wizard.py) and by Settings (gui.py).

    make_scene()          the playful progress scene (anim.py) -- or a plain progress bar if pycairo isn't there
    ProgressPanel         scene + "what is happening" + speed / time left
    Job                   runs a models.Runner and hands its events to the GTK main thread
    DownloadDialog        a small dialog with a ProgressPanel (Settings opens it)
    add_get_model_rows    the "download a model / add one from this computer" rows under one Settings section
    ModelChoiceGroup      radio list for the wizard: catalogue models, "from this computer", or none

The download logic itself is in models.py (no GTK there).  Widgets are only touched on the main thread.
"""
from __future__ import annotations

import os
import sys
from typing import Callable, Dict, List, Optional, Tuple

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gio, GLib, Gtk, Pango

import models

try:                                    # the animated scene needs pycairo + python3-gi-cairo; without them a plain bar is used
    gi.require_foreign("cairo")
    import anim
except Exception:                       # ImportError (cairo / gi cairo bridge missing) or anything odd inside anim.py
    anim = None

PROGRESS_CAP = 0.985                    # 100 % is only shown when everything (even the engine install) is finished

# what each kind of model is, in the app's "عربي · English" style
KIND_UI: Dict[str, Dict[str, str]] = {
    "llm": {"icon": "🧠", "title": "التفكير · Thinking model (LLM)",
            "blurb": "Understands what you say or type and picks the action. Qwen 2.5 Instruct comes in several sizes: "
                     "bigger = smarter, but slower and needs more memory. Pick one that fits this computer.",
            "local_title": "اختر من هذا الجهاز · Use a .gguf file from this computer",
            "local_hint": "A chat model in .gguf format. It is copied into your models folder."},
    "stt": {"icon": "🎙️", "title": "الاستماع · Speech to text (STT)",
            "blurb": "Whisper turns your voice into text. Bigger = better Arabic, but slower on a CPU.",
            "local_title": "اختر من هذا الجهاز · Use a Whisper folder from this computer",
            "local_hint": "A faster-whisper (CTranslate2) folder that contains model.bin. It is copied into your models folder."},
    "tts": {"icon": "🔊", "title": "الرد بالصوت · Text to speech (TTS)",
            "blurb": "Optional natural voices (Piper). Without one, the built-in eSpeak voice is used, which needs nothing.",
            "local_title": "اختر من هذا الجهاز · Use a Piper voice from this computer",
            "local_hint": "A Piper voice (.onnx, with its .onnx.json next to it). It is copied into your models folder."},
}
NONE_TITLE = {"llm": "بدون · None — built-in rules only", "stt": "بدون · None — typing only, no voice input",
              "tts": "بدون · None — use the built-in eSpeak voice"}


def esc(text: str) -> str:
    return GLib.markup_escape_text(text, -1)


def size_text(entry: models.ModelEntry) -> str:
    return models.human_size(entry.size_mb * models.MiB)


# =====================================================================================================
#  The playful scene
# =====================================================================================================
class Scene(Gtk.DrawingArea):
    """anim.draw_scene on a timer: night turns into day as the download advances, a robot runs along the bar."""

    def __init__(self, height: int = 260) -> None:
        super().__init__()
        self.set_content_height(height)
        self.set_hexpand(True)
        self._target = 0.0
        self._shown = 0.0
        self._t = 0.0
        self._last: Optional[float] = None
        self._tick = 0
        self._broken = False
        self.set_draw_func(self._draw)
        self.connect("map", self._on_map)
        self.connect("unmap", self._on_unmap)

    def set_progress(self, fraction: float) -> None:
        self._target = max(0.0, min(1.0, fraction))

    def _on_map(self, *_a) -> None:
        self._last = None
        if not self._tick:
            self._tick = self.add_tick_callback(self._on_tick)

    def _on_unmap(self, *_a) -> None:
        if self._tick:
            self.remove_tick_callback(self._tick)
            self._tick = 0

    def _on_tick(self, _widget, clock) -> bool:
        now = clock.get_frame_time() / 1_000_000
        dt = 0.0 if self._last is None else min(0.1, max(0.0, now - self._last))
        self._last = now
        self._t += dt
        self._shown += (self._target - self._shown) * min(1.0, dt * 5)       # glide to the real value
        if abs(self._target - self._shown) < 0.0008:
            self._shown = self._target
        self.queue_draw()
        return GLib.SOURCE_CONTINUE

    @staticmethod
    def _animate() -> bool:
        settings = Gtk.Settings.get_default()
        return bool(settings.get_property("gtk-enable-animations")) if settings is not None else True

    def _draw(self, _area, cr, width, height) -> None:
        if self._broken:
            return
        try:
            anim.draw_scene(cr, width, height, self._t, self._shown, animate=self._animate())
        except Exception as exc:                                         # never crash the window over decoration
            self._broken = True
            print(f"[invincible] progress scene disabled: {exc}", file=sys.stderr)


class PlainBar(Gtk.ProgressBar):
    """Fallback when pycairo / python3-gi-cairo is missing: same interface as Scene."""

    def __init__(self, _height: int = 0) -> None:
        super().__init__()
        self.set_valign(Gtk.Align.CENTER)
        self.set_margin_top(24)
        self.set_margin_bottom(24)

    def set_progress(self, fraction: float) -> None:
        self.set_fraction(max(0.0, min(1.0, fraction)))


def make_scene(height: int = 260):
    return Scene(height) if anim is not None else PlainBar(height)


# =====================================================================================================
#  Progress panel
# =====================================================================================================
class ProgressPanel(Gtk.Box):
    def __init__(self, scene_height: int = 260) -> None:
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        frame = Gtk.Box()
        frame.add_css_class("scene-frame")
        frame.set_overflow(Gtk.Overflow.HIDDEN)                         # rounded corners clip the drawing
        self.scene = make_scene(scene_height)
        frame.append(self.scene)
        self.append(frame)

        self.title = Gtk.Label(wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER)
        self.title.add_css_class("title-3")
        self.append(self.title)
        self.stage = Gtk.Label(wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER)
        self.append(self.stage)
        self.stats = Gtk.Label(wrap=True, xalign=0.5, justify=Gtk.Justification.CENTER)
        self.stats.add_css_class("dim-label")
        self.stats.add_css_class("numeric")
        self.append(self.stats)
        self.note = Gtk.Label(xalign=0.5, ellipsize=Pango.EllipsizeMode.END, max_width_chars=70)
        self.note.add_css_class("dim-label")
        self.note.add_css_class("caption")
        self.append(self.note)
        self._busy = False
        self.reset("جاري التجهيز… · Getting things ready…")

    def reset(self, title: str) -> None:
        self._busy = False
        self.title.set_text(title)
        self.stage.set_text("")
        self.stats.set_text("")
        self.note.set_text("")
        self.scene.set_progress(0.0)

    def handle(self, kind: str, args: tuple) -> None:
        """Feed one models.Runner event (stage / progress / busy / log)."""
        if kind == "stage":
            self.stage.set_text(str(args[0]))
        elif kind == "progress":
            fraction, done, total, bps = args
            self.scene.set_progress(min(float(fraction), PROGRESS_CAP))
            if not self._busy:
                parts = [f"{int(fraction * 100)}%", f"{models.human_size(done)} / {models.human_size(total)}"]
                if bps > 0:
                    parts.append(f"{models.human_size(bps)}/s")
                    if total > done:
                        parts.append(f"{models.human_time((total - done) / bps)} left · متبقي")
                self.stats.set_text("   ·   ".join(parts))
        elif kind == "busy":
            self._busy = bool(args[0])
            if self._busy:
                self.stats.set_text("Installing the engines — this can take a few minutes · جاري تثبيت المحركات، قد يستغرق دقائق")
        elif kind == "log":
            self.note.set_text(str(args[0]))

    def show_done(self, title: str, text: str, extra: str = "") -> None:
        self._busy = False
        self.scene.set_progress(1.0)                                    # the robot celebrates
        self.title.set_text(title)
        self.stage.set_text(text)
        self.stats.set_text(extra)
        self.note.set_text("")

    def show_error(self, title: str, text: str) -> None:
        self._busy = False
        self.title.set_text(title)
        self.stage.set_text(text)
        self.stats.set_text("")
        self.note.set_text("")


# =====================================================================================================
#  Job: a models.Runner whose events arrive on the GTK main thread
# =====================================================================================================
class Job:
    def __init__(self, tasks: List[models.Task], panel: ProgressPanel,
                 on_task_done: Callable[[dict], None], on_finished: Callable[[list, list], None],
                 on_failed: Callable[[str], None], on_cancelled: Callable[[], None],
                 install_engines: bool = True) -> None:
        self.panel = panel
        self._cb = (on_task_done, on_finished, on_failed, on_cancelled)
        self.dead = False                                               # set when the window is gone: ignore late events
        self.ended = False
        self.runner = models.Runner(tasks, self._from_worker, install_engines=install_engines)

    def start(self) -> None:
        self.runner.start()

    def cancel(self) -> None:
        self.runner.cancel()

    def _from_worker(self, kind: str, *args) -> None:                   # worker thread
        GLib.idle_add(self._dispatch, kind, args)

    def _dispatch(self, kind: str, args: tuple) -> bool:                # main thread
        if self.dead or self.ended:
            return False
        on_task_done, on_finished, on_failed, on_cancelled = self._cb
        if kind == "task_done":
            on_task_done(args[0])
        elif kind == "finished":
            self.ended = True
            on_finished(args[0], args[1])
        elif kind == "failed":
            self.ended = True
            on_failed(args[0])
        elif kind == "cancelled":
            self.ended = True
            on_cancelled()
        else:
            self.panel.handle(kind, args)
        return False                                                    # run once


def summary_line(results: List[dict]) -> str:
    return "  ·  ".join(f"{KIND_UI[r['kind']]['icon']} {r['name']}" for r in results) or "—"


# =====================================================================================================
#  Download dialog (Settings)
# =====================================================================================================
class DownloadDialog(Adw.Dialog):
    def __init__(self, tasks: List[models.Task], title: str,
                 on_done: Callable[[List[dict], List[str]], None]) -> None:
        super().__init__()
        self.set_title(title)
        self.set_content_width(560)
        self.set_can_close(False)                                       # Cancel is the way out while it works
        self._tasks, self._on_done = tasks, on_done
        self._results: List[dict] = []
        self._job: Optional[Job] = None

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        header.set_show_end_title_buttons(False)
        toolbar.add_top_bar(header)
        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for setter in (body.set_margin_top, body.set_margin_bottom, body.set_margin_start, body.set_margin_end):
            setter(18)
        self.panel = ProgressPanel(230)
        body.append(self.panel)
        buttons = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, halign=Gtk.Align.CENTER)
        self.cancel_btn = Gtk.Button(label="إلغاء · Cancel")
        self.cancel_btn.connect("clicked", lambda _b: self._cancel())
        self.retry_btn = Gtk.Button(label="إعادة المحاولة · Try again")
        self.retry_btn.add_css_class("suggested-action")
        self.retry_btn.connect("clicked", lambda _b: self._start())
        self.close_btn = Gtk.Button(label="تم · Done")
        self.close_btn.add_css_class("suggested-action")
        self.close_btn.connect("clicked", lambda _b: self._leave())
        for b in (self.cancel_btn, self.retry_btn, self.close_btn):
            buttons.append(b)
        body.append(buttons)
        toolbar.set_content(body)
        self.set_child(toolbar)

    def run(self, parent: Gtk.Widget) -> None:
        self.present(parent)
        self._start()

    def _show_buttons(self, cancel: bool = False, retry: bool = False, close: bool = False) -> None:
        self.cancel_btn.set_visible(cancel)
        self.retry_btn.set_visible(retry)
        self.close_btn.set_visible(close)
        if close:
            self.close_btn.set_label("إغلاق · Close" if retry else "تم · Done")

    def _start(self) -> None:
        self._results = []
        self.panel.reset("جاري التنزيل… · Downloading…" if any(t.entry for t in self._tasks) else "جاري النسخ… · Copying…")
        self._show_buttons(cancel=True)
        self._job = Job(self._tasks, self.panel, self._results.append, self._finished, self._failed, self._cancelled)
        self._job.start()

    def _cancel(self) -> None:
        self.cancel_btn.set_sensitive(False)
        self.panel.stage.set_text("Stopping… · جاري الإيقاف")
        if self._job is not None:
            self._job.cancel()

    def _leave(self) -> None:
        self.set_can_close(True)
        self.close()

    def _finished(self, results: List[dict], warnings: List[str]) -> None:
        self.cancel_btn.set_sensitive(True)
        self.panel.show_done("🎉 تم · All done!", summary_line(results), "\n".join(warnings))
        self._show_buttons(close=True)
        self.set_can_close(True)
        self._on_done(results, warnings)

    def _failed(self, message: str) -> None:
        self.cancel_btn.set_sensitive(True)
        self.panel.show_error("⚠ حدث خطأ · Something went wrong", message)
        self._show_buttons(retry=True, close=True)
        self.set_can_close(True)
        if self._results:                                               # models that did finish are still usable
            self._on_done(list(self._results), [])

    def _cancelled(self) -> None:
        self._leave()


# =====================================================================================================
#  Choosing a model that is already on this computer
# =====================================================================================================
def choose_local(kind: str, widget: Gtk.Widget, callback: Callable[[str], None]) -> None:
    """File / folder chooser; calls callback(path) only if something was chosen."""
    chooser = Gtk.FileDialog()

    def done(dialog, result) -> None:
        try:
            gfile = dialog.select_folder_finish(result) if kind == "stt" else dialog.open_finish(result)
        except GLib.Error:
            return                                                      # cancelled
        if gfile is not None and gfile.get_path():
            callback(gfile.get_path())

    parent = widget.get_root()
    if kind == "stt":
        chooser.set_title("Choose a Whisper model folder · اختر مجلد نموذج Whisper")
        chooser.select_folder(parent, None, done)
        return
    suffix, label = ("gguf", "GGUF models (*.gguf)") if kind == "llm" else ("onnx", "Piper voices (*.onnx)")
    flt = Gtk.FileFilter()
    flt.set_name(label)
    flt.add_suffix(suffix)
    filters = Gio.ListStore.new(Gtk.FileFilter)
    filters.append(flt)
    chooser.set_title("Choose a model file · اختر ملف النموذج")
    chooser.set_filters(filters)
    chooser.set_default_filter(flt)
    chooser.open(parent, None, done)


# =====================================================================================================
#  Settings: "download / add from this computer" rows under one section
# =====================================================================================================
def add_get_model_rows(group: Adw.PreferencesGroup, kind: str, folder_row,
                       on_installed: Callable[[str], None], toast: Callable[[str], None]) -> None:
    """Adds two rows to `group`: a drop-down of catalogue models with a Download button, and an "add from this computer" row.
    `folder_row` is the section's models-folder row (where models are saved); `on_installed(name)` selects the new model."""
    ui = KIND_UI[kind]
    entries = models.CATALOG[kind]
    rec = models.recommended(kind)

    combo = Adw.ComboRow(title="تنزيل نموذج · Download a model")
    download = Gtk.Button(label="⬇ تنزيل · Download")
    download.add_css_class("suggested-action")
    download.set_valign(Gtk.Align.CENTER)
    combo.add_suffix(download)
    group.add(combo)

    local = Adw.ActionRow(title="من هذا الجهاز · Add from this computer", subtitle=esc(ui["local_hint"]))
    choose = Gtk.Button(label="اختر… · Choose…")
    choose.set_valign(Gtk.Align.CENTER)
    local.add_suffix(choose)
    group.add(local)

    def folder() -> str:
        return os.path.expanduser(folder_row.get_text().strip())

    def labels() -> List[str]:
        out = []
        for e in entries:
            tag = "  ✓" if models.is_installed(e, folder()) else ("  ★" if rec is not None and e.key == rec.key else "")
            out.append(f"{e.title} — {size_text(e)}{tag}")
        return out

    def describe(*_a) -> None:
        index = int(combo.get_selected())
        if 0 <= index < len(entries):
            e = entries[index]
            have = "  ✓ already on this computer" if models.is_installed(e, folder()) else ""
            star = "  ★ recommended for this computer" if rec is not None and e.key == rec.key else ""
            combo.set_subtitle(esc(f"{e.blurb}{star}{have}"))

    first_fill = [True]

    def refresh(*_a) -> None:
        keep = -1 if first_fill[0] else int(combo.get_selected())      # first time: start on the recommended size
        first_fill[0] = False
        combo.set_model(Gtk.StringList.new(labels()))
        if 0 <= keep < len(entries):
            combo.set_selected(keep)
        elif rec is not None:
            combo.set_selected(entries.index(rec))
        describe()

    def launch(tasks: List[models.Task], title: str) -> None:
        def done(results: List[dict], _warnings: List[str]) -> None:
            for r in results:
                if r["kind"] == kind:
                    on_installed(r["name"])
            refresh()
        DownloadDialog(tasks, title, done).run(group)

    def on_download(_b) -> None:
        if not folder():
            toast("Choose the models folder first · اختر مجلد النماذج أولاً")
            return
        e = entries[int(combo.get_selected())]
        launch([models.Task(kind, folder(), entry=e)], f"{ui['icon']} {e.title}")

    def on_choose(_b) -> None:
        if not folder():
            toast("Choose the models folder first · اختر مجلد النماذج أولاً")
            return

        def picked(path: str) -> None:
            why = models.validate_local(kind, path)
            if why:
                toast(why)
                return
            launch([models.Task(kind, folder(), local_path=path)], f"{ui['icon']} {os.path.basename(path.rstrip('/'))}")

        choose_local(kind, group, picked)

    download.connect("clicked", on_download)
    choose.connect("clicked", on_choose)
    combo.connect("notify::selected", describe)
    folder_row.connect("changed", refresh)
    refresh()


# =====================================================================================================
#  Wizard: radio list for one kind of model
# =====================================================================================================
class ModelChoiceGroup(Adw.PreferencesGroup):
    """One section of the wizard.  Exactly one of: a catalogue model, a model from this computer, or none."""

    def __init__(self, kind: str, ram_gb: float, dest_dir: str, on_change: Callable[[], None],
                 default: str = "recommended") -> None:
        super().__init__()
        ui = KIND_UI[kind]
        self.kind, self._on_change = kind, on_change
        self._dest = dest_dir
        self._radios: Dict[str, Gtk.CheckButton] = {}
        self._local_path = ""
        self._local_bytes = 0
        self._key = "none"
        self.set_title(f"{ui['icon']} {ui['title']}")
        self.set_description(esc(ui["blurb"]))

        rec = models.recommended(kind, ram_gb)
        wanted = (rec.key if rec is not None else "none") if default == "recommended" else default
        for e in models.CATALOG[kind]:
            lines = [e.blurb]
            if ram_gb > 0 and e.min_ram_gb > ram_gb + 0.5:
                lines.append(f"⚠ Needs about {e.min_ram_gb} GB of RAM; this computer has {ram_gb:.0f} GB.")
            if models.is_installed(e, dest_dir):
                lines.append("✓ Already on this computer — nothing to download.")
            row = Adw.ActionRow(title=esc(e.title), subtitle=esc("\n".join(lines)))
            suffix = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8, valign=Gtk.Align.CENTER)
            if rec is not None and e.key == rec.key:
                badge = Gtk.Label(label="★ Recommended · مناسب لجهازك")
                badge.add_css_class("badge")
                suffix.append(badge)
            size = Gtk.Label(label=size_text(e))
            size.add_css_class("dim-label")
            suffix.append(size)
            row.add_suffix(suffix)
            self._add_radio(e.key, row)

        self.local_row = Adw.ActionRow(title=esc(ui["local_title"]), subtitle=esc(ui["local_hint"]))
        browse = Gtk.Button(label="استعراض · Browse…")
        browse.set_valign(Gtk.Align.CENTER)
        browse.connect("clicked", lambda _b: self._pick(select=True))
        self.local_row.add_suffix(browse)
        self._add_radio("local", self.local_row)

        none_row = Adw.ActionRow(title=esc(NONE_TITLE[kind]))
        self._add_radio("none", none_row)

        self._radios[wanted if wanted in self._radios else "none"].set_active(True)

    # ---- building
    def _add_radio(self, key: str, row: Adw.ActionRow) -> None:
        radio = Gtk.CheckButton()
        radio.set_valign(Gtk.Align.CENTER)
        if self._radios:
            radio.set_group(next(iter(self._radios.values())))
        radio.connect("toggled", self._on_toggled, key)
        row.add_prefix(radio)
        row.set_activatable_widget(radio)
        self._radios[key] = radio
        self.add(row)

    def _on_toggled(self, radio: Gtk.CheckButton, key: str) -> None:
        if not radio.get_active():
            return
        if key == "local" and not self._local_path:                     # nothing chosen yet: ask now
            previous = self._key
            self._pick(select=False, fallback=previous)
            return
        self._key = key
        self._on_change()

    def _pick(self, select: bool, fallback: str = "") -> None:
        def picked(path: str) -> None:
            why = models.validate_local(self.kind, path)
            if why:
                self.local_row.set_subtitle(f'<span foreground="#e01b24">{esc(why)}</span>')
                if fallback:
                    self._radios[fallback].set_active(True)
                return
            self._local_path = path
            self._local_bytes = models.path_size(path)
            self.local_row.set_subtitle(esc(f"{os.path.basename(path.rstrip('/'))} — {models.human_size(self._local_bytes)}"
                                            f"  ·  will be copied into your models folder"))
            self._radios["local"].set_active(True)
            self._key = "local"
            self._on_change()

        # revert to the previous choice if the chooser is cancelled (no callback arrives in that case)
        if fallback:
            self._radios[fallback].set_active(True)
        choose_local(self.kind, self, picked)

    # ---- reading the choice
    def selection(self) -> Tuple[str, str]:
        if self._key == "local" and self._local_path:
            return "local", self._local_path
        if self._key in ("none", "local"):
            return "none", ""
        return "catalog", self._key

    def task(self) -> Optional[models.Task]:
        mode, value = self.selection()
        if mode == "catalog":
            entry = next(e for e in models.CATALOG[self.kind] if e.key == value)
            return None if models.is_installed(entry, self._dest) else models.Task(self.kind, self._dest, entry=entry)
        if mode == "local":
            return models.Task(self.kind, self._dest, local_path=value)
        return None

    def bytes(self) -> Tuple[int, int]:
        """(to download, to copy) in bytes for the current choice."""
        mode, value = self.selection()
        if mode == "catalog":
            entry = next(e for e in models.CATALOG[self.kind] if e.key == value)
            return (0 if models.is_installed(entry, self._dest) else entry.size_mb * models.MiB), 0
        if mode == "local":
            return 0, self._local_bytes
        return 0, 0
