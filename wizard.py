"""First-run setup window (GTK 4 + libadwaita):  1. license  2. choose models  3. download / install with a playful progress scene.

Opened automatically the first time Invincible starts after installation, and again from  Menu -> Setup wizard
or  `invincible --setup`.  It only changes settings through the shared Settings object (gui.py) and saves them itself.
The download work is models.py (no GTK); the progress scene is anim.py; shared widgets are in ui_models.py.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Callable, Dict, List, Optional

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

import models
import ui_models as ui

DISCLAIMER_TITLE = "⚠  THE AUTHORS DENY ANY RESPONSIBILITY  ·  المطورون يخلون مسؤوليتهم بالكامل"
DISCLAIMER_EN = ("Invincible can create, move, copy, delete and open files and, in Unrestricted mode, run commands on your computer, "
                 "guided by an AI language model that can make mistakes. It is provided \"AS IS\", without warranty of any kind. "
                 "The authors and contributors accept NO responsibility or liability for any damage, data loss, security problem "
                 "or any other consequence of installing or using it. You use it entirely at your own risk.")
DISCLAIMER_AR = ("قد يقوم Invincible بإنشاء الملفات ونقلها ونسخها وحذفها وفتحها، وتشغيل أوامر على جهازك في الوضع غير المقيد، "
                 "بتوجيه من نموذج ذكاء اصطناعي قد يخطئ. يُقدَّم البرنامج «كما هو» دون أي ضمان من أي نوع. "
                 "ولا يتحمل المطورون والمساهمون أي مسؤولية عن أي ضرر أو فقدان بيانات أو مشكلة أمنية أو أي نتيجة أخرى "
                 "لتثبيته أو استخدامه. أنت تستخدمه على مسؤوليتك الكامل.")
MIT_FALLBACK = """MIT License

Copyright (c) 2026 Team Invincible

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation
files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy,
modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software
is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES
OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE
LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR
IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""
STEPS = {"license": "Step 1 of 3 · License · الرخصة",
         "models": "Step 2 of 3 · Choose models · اختيار النماذج",
         "progress": "Step 3 of 3 · Installing · التثبيت"}
KINDS = ("llm", "stt", "tts")


def license_text(here: Path) -> str:
    for candidate in (here / "LICENSE", Path("/usr/share/doc/invincible/LICENSE"), Path("/usr/share/invincible/LICENSE")):
        try:
            return candidate.read_text(encoding="utf-8")
        except OSError:
            continue
    return MIT_FALLBACK


class SetupWizard(Adw.ApplicationWindow):
    def __init__(self, app, settings, here: Path, on_finished: Callable[[], None]) -> None:
        super().__init__(application=app, title="Invincible — Setup · الإعداد", default_width=800, default_height=700)
        self._app, self.settings, self._here, self._on_finished = app, settings, here, on_finished
        self._ram = models.total_ram_gb()
        self._job: Optional[ui.Job] = None
        self._results: List[dict] = []
        self._tasks: List[models.Task] = []
        self._finished = False
        self._ready = False
        self._with_license = not settings.license_accepted             # Back only makes sense if the license page was shown now
        self._groups: Dict[str, ui.ModelChoiceGroup] = {}

        self.toasts = Adw.ToastOverlay()
        view = Adw.ToolbarView()
        header = Adw.HeaderBar()
        self.wtitle = Adw.WindowTitle(title="Invincible", subtitle="")
        header.set_title_widget(self.wtitle)
        view.add_top_bar(header)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(250)
        self.stack.add_named(self._license_page(), "license")
        self.stack.add_named(self._models_page(), "models")
        self.stack.add_named(self._progress_page(), "progress")
        view.set_content(self.stack)
        self.toasts.set_child(view)
        self.set_content(self.toasts)
        self.connect("close-request", self._on_close)

        self._ready = True
        self._refresh_models()
        self._goto("models" if settings.license_accepted else "license")

    # ------------------------------------------------------------------ small helpers
    @staticmethod
    def _page() -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        for setter in (box.set_margin_top, box.set_margin_bottom, box.set_margin_start, box.set_margin_end):
            setter(20)
        return box

    @staticmethod
    def _buttons() -> Gtk.Box:
        return Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)

    @staticmethod
    def _spacer() -> Gtk.Box:
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        return spacer

    @staticmethod
    def _button(label: str, callback: Callable[[], None], css: str = "") -> Gtk.Button:
        button = Gtk.Button(label=label)
        if css:
            button.add_css_class(css)
        button.connect("clicked", lambda _b: callback())
        return button

    def _goto(self, name: str) -> None:
        self.stack.set_visible_child_name(name)
        self.wtitle.set_subtitle(STEPS[name])

    def toast(self, text: str) -> None:
        self.toasts.add_toast(Adw.Toast.new(text))

    # ------------------------------------------------------------------ 1. license
    def _license_page(self) -> Gtk.Box:
        page = self._page()
        head = Gtk.Label(label="الرخصة والمسؤولية · License & responsibility", xalign=0.0)
        head.add_css_class("title-2")
        page.append(head)

        warn = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)       # the red notice at the very top
        warn.add_css_class("disclaimer")
        t1 = Gtk.Label(label=DISCLAIMER_TITLE, wrap=True, xalign=0.0)
        t1.add_css_class("disclaimer-title")
        t2 = Gtk.Label(label=DISCLAIMER_EN, wrap=True, xalign=0.0)
        t2.add_css_class("disclaimer-text")
        t3 = Gtk.Label(label=DISCLAIMER_AR, wrap=True, xalign=0.0)
        t3.set_direction(Gtk.TextDirection.RTL)
        t3.add_css_class("disclaimer-text")
        for label in (t1, t2, t3):
            warn.append(label)
        page.append(warn)

        sub = Gtk.Label(label="MIT License", xalign=0.0)
        sub.add_css_class("heading")
        page.append(sub)
        view = Gtk.TextView(editable=False, cursor_visible=False, wrap_mode=Gtk.WrapMode.WORD, monospace=True,
                            left_margin=12, right_margin=12, top_margin=10, bottom_margin=10)
        view.get_buffer().set_text(license_text(self._here))
        scroll = Gtk.ScrolledWindow(vexpand=True, min_content_height=150)
        scroll.add_css_class("card")
        scroll.set_child(view)
        page.append(scroll)

        self.accept = Gtk.CheckButton(label="I have read the MIT license and the disclaimer above, and I accept them.\n"
                                            "قرأت الرخصة وإخلاء المسؤولية أعلاه وأوافق عليهما.")
        self.accept.connect("toggled", lambda b: self.continue_btn.set_sensitive(b.get_active()))
        page.append(self.accept)

        row = self._buttons()
        row.append(self._button("خروج · Quit", self._decline))
        row.append(self._spacer())
        self.continue_btn = self._button("متابعة · Continue  ▶", self._accept, "suggested-action")
        self.continue_btn.set_sensitive(False)
        row.append(self.continue_btn)
        page.append(row)
        return page

    def _decline(self) -> None:
        self._finished = True                                           # closing now is not "unfinished setup"
        self._app.quit()

    def _accept(self) -> None:
        if not self.accept.get_active():
            return
        self.settings.license_accepted = True
        self.settings.save()
        self._goto("models")

    # ------------------------------------------------------------------ 2. models
    def _models_page(self) -> Gtk.Box:
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        for setter in (inner.set_margin_top, inner.set_margin_bottom, inner.set_margin_start, inner.set_margin_end):
            setter(20)

        head = Gtk.Label(label="النماذج · Meet the three models", xalign=0.0)
        head.add_css_class("title-2")
        inner.append(head)
        ram = f"{self._ram:.0f} GB" if self._ram > 0 else "unknown"
        intro = Gtk.Label(wrap=True, xalign=0.0, use_markup=True, label=ui.esc(
            "Invincible works offline with three small AI models that live on your computer: 🧠 one understands you, "
            "🎙️ one listens, 🔊 one speaks. Choose a size for each one (the ★ fits this computer's memory), "
            f"use a file you already have, or choose None. This computer has {ram} of RAM. "
            "Downloading needs the internet once; after that nothing leaves your computer."))
        inner.append(intro)

        for kind in KINDS:
            group = ui.ModelChoiceGroup(kind, self._ram, self._dest(kind), self._refresh_models,
                                        default="none" if kind == "tts" else "recommended")
            self._groups[kind] = group
            inner.append(group)

        clamp = Adw.Clamp()
        clamp.set_maximum_size(720)
        clamp.set_child(inner)
        scroll = Gtk.ScrolledWindow(vexpand=True)
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroll.set_child(clamp)
        page.append(scroll)

        bar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        for setter in (bar.set_margin_top, bar.set_margin_bottom, bar.set_margin_start, bar.set_margin_end):
            setter(14)
        self.total_label = Gtk.Label(xalign=0.0, wrap=True)
        self.total_label.add_css_class("dim-label")
        bar.append(self.total_label)
        row = self._buttons()
        self.back_btn = self._button("◀ رجوع · Back", lambda: self._goto("license"))
        row.append(self.back_btn)
        row.append(self._spacer())
        row.append(self._button("تخطي · Skip for now", self._skip))
        self.install_btn = self._button("تثبيت · Install", self._install, "suggested-action")
        row.append(self.install_btn)
        bar.append(row)
        page.append(bar)
        return page

    def _dest(self, kind: str) -> str:
        return {"llm": self.settings.llm_dir, "stt": self.settings.stt_dir, "tts": self.settings.tts_dir}[kind]

    def _refresh_models(self) -> None:
        if not self._ready or len(self._groups) < len(KINDS):          # radios fire while the page is still being built
            return
        download = copy = 0
        for g in self._groups.values():
            d, c = g.bytes()
            download, copy = download + d, copy + c
        parts = []
        if download:
            parts.append(f"⬇ Download: {models.human_size(download)} (internet needed once)")
        if copy:
            parts.append(f"📋 Copy from this computer: {models.human_size(copy)}")
        chosen = any(g.selection()[0] != "none" for g in self._groups.values())
        if not chosen:
            parts.append("No models chosen — typing works with the built-in rules; add models any time in Settings.")
        elif not parts:
            parts.append("Everything you chose is already on this computer.")
        self.total_label.set_text("   ·   ".join(parts))
        self.install_btn.set_label("تثبيت · Install" if chosen else "إنهاء · Finish")
        self.back_btn.set_visible(self._with_license)

    def _skip(self) -> None:
        self._results = []
        self._finish()

    def _install(self) -> None:
        tasks = [t for kind in KINDS if (t := self._groups[kind].task()) is not None]
        if not tasks:
            self._finish()
            return
        self._tasks = tasks
        self._start_job()

    # ------------------------------------------------------------------ 3. progress
    def _progress_page(self) -> Gtk.Box:
        page = self._page()
        page.set_valign(Gtk.Align.CENTER)
        self.panel = ui.ProgressPanel(300)
        clamp = Adw.Clamp()
        clamp.set_maximum_size(680)
        clamp.set_child(self.panel)
        page.append(clamp)
        row = self._buttons()
        row.set_halign(Gtk.Align.CENTER)
        self.cancel_btn = self._button("إلغاء · Cancel", self._cancel)
        self.retry_btn = self._button("إعادة المحاولة · Try again", self._start_job, "suggested-action")
        self.skip_btn = self._button("متابعة بدون · Continue anyway", self._finish)
        self.open_btn = self._button("افتح Invincible · Open Invincible  ▶", self._finish, "suggested-action")
        for b in (self.cancel_btn, self.retry_btn, self.skip_btn, self.open_btn):
            row.append(b)
        page.append(row)
        return page

    def _progress_buttons(self, cancel: bool = False, retry: bool = False, skip: bool = False, done: bool = False) -> None:
        self.cancel_btn.set_visible(cancel)
        self.retry_btn.set_visible(retry)
        self.skip_btn.set_visible(skip)
        self.open_btn.set_visible(done)

    def _start_job(self) -> None:
        self._results = []
        copying = all(t.entry is None for t in self._tasks)
        self.panel.reset("جاري النسخ… · Copying your models…" if copying else "جاري التنزيل… · Fetching your models…")
        self._progress_buttons(cancel=True)
        self.cancel_btn.set_sensitive(True)
        self._goto("progress")
        self._job = ui.Job(self._tasks, self.panel, self._results.append, self._on_job_finished, self._on_job_failed,
                           self._on_job_cancelled)
        self._job.start()

    def _cancel(self) -> None:
        self.cancel_btn.set_sensitive(False)
        self.panel.stage.set_text("Stopping… · جاري الإيقاف")
        if self._job is not None:
            self._job.cancel()

    def _on_job_finished(self, results: List[dict], warnings: List[str]) -> None:
        self._results = list(results)
        self.panel.show_done("🎉 كل شيء جاهز · All set!", ui.summary_line(results), "\n".join(warnings))
        self._progress_buttons(done=True)

    def _on_job_failed(self, message: str) -> None:
        self.panel.show_error("⚠ حدث خطأ · Something went wrong", message)
        self._progress_buttons(retry=True, skip=True)

    def _on_job_cancelled(self) -> None:
        self._goto("models")
        self.toast("Cancelled — partial downloads are kept, so trying again resumes. · تم الإلغاء")

    # ------------------------------------------------------------------ finishing
    def _apply(self) -> None:
        """Remember the models that are now on disk (also the ones that finished before an error)."""
        s = self.settings
        for r in self._results:
            folder = os.path.dirname(r["path"])
            if r["kind"] == "llm":
                s.llm_dir, s.llm_model = folder, r["name"]
            elif r["kind"] == "stt":
                s.stt_dir, s.model = folder, r["path"]
            elif r["kind"] == "tts":
                s.tts_dir, s.tts_model = folder, r["name"]

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        self._apply()
        self.settings.license_accepted = True
        self.settings.setup_done = True
        self.settings.save()
        self._on_finished()
        self.close()

    def _on_close(self, *_args) -> bool:
        if self._job is not None:
            self._job.cancel()                                          # partial downloads stay on disk for a later resume
            self._job.dead = True
        return False
