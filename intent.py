#!/usr/bin/env python3
"""Turn a spoken/typed command (Arabic, Egyptian or English) into: action|arg1|arg2
Rule-based on purpose: instant, offline, and it can only produce actions that
invincible.sh knows how to run safely."""
import glob, os, re, shutil, sys

# ---------- text helpers ----------
def norm(w):
    w = w.lower()
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ى", "ي"), ("ة", "ه"), ("ئ", "ي"), ("ؤ", "و")):
        w = w.replace(a, b)
    return w[2:] if w.startswith("ال") and len(w) > 4 else w

def tokens(text):
    text = re.sub(r"[\u064B-\u0652\u0640]", "", text)                       # diacritics
    text = re.sub(r"\s*\b(نقطة|نقطه|dot)\b\s*", ".", text, flags=re.I)       # "test dot txt"
    text = re.sub(r"[^\w\s.\-]", " ", text)
    raw = [t.strip(".-") for t in text.split()]
    return [(r, norm(r)) for r in raw if r]

def name_from(pairs, drop):
    name = "_".join(r for r, n in pairs if n not in drop)
    return re.sub(r'[\\/|:*?"<>]', "", name).lstrip(".")[:80]

# ---------- vocabulary (normalized: no ال, ة->ه, أإآ->ا, ى->ي) ----------
CREATE = {"انشي", "انشاء", "اعمل", "اعملي", "سوي", "اصنع", "create", "make", "new"}
FOLDER = {"مجلد", "فولدر", "فولدير", "فولدار", "دليل", "folder", "directory", "dir"}
FILE   = {"ملف", "ملفا", "file"}
DELETE = {"احذف", "امسح", "امسحي", "ازل", "شيل", "delete", "remove", "rm"}
RENAME = {"تسميه", "rename", "سمي"}
LIST_V = {"اعرض", "عرض", "وريني", "ورني", "اظهر", "هات", "list", "show", "ls"}
LIST_O = {"ملفات", "files", "محتويات", "مجلد", "folder", "فولدر"}
OPEN_V = {"افتح", "افتحي", "شغل", "شغلي", "open", "launch", "start", "run"}
CLOSE_V = {"اقفل", "اقفلي", "اغلق", "سكر", "close", "kill", "quit"}
RES    = {"موارد", "معالج", "cpu", "ram", "رام", "ذاكره", "قرص", "هارد", "مساحه", "disk", "memory", "usage", "resources"}
PROC   = {"عمليات", "process", "processes", "ps", "tasks"}
PROC_WEAK = {"برامج", "تطبيقات", "مهام", "apps", "programs"}
RUNNING = {"شغاله", "شغال", "تعمل", "تشتغل", "مفتوحه", "running"}
QUIT   = {"خروج", "اخرج", "exit", "quit", "bye", "وداعا"}
FILLER = {"جديد", "جديده", "باسم", "اسمه", "اسمها", "اسم", "ده", "دا", "دي", "لي", "ليا", "من", "فضلك",
          "سمحت", "please", "named", "called", "new", "a", "the", "تطبيق", "برنامج", "app", "application", "program"}

# aliases -> (label, launch candidates, process names or None = never close)
APPS = [
    ({"فايرفوكس", "فيرفوكس", "firefox", "متصفح", "browser"}, "فايرفوكس", ["firefox"], ["firefox"]),
    ({"كروم", "chrome"}, "كروم", ["google-chrome", "google-chrome-stable", "chromium"], ["chrome", "chromium"]),
    ({"تيرمينال", "ترمينال", "terminal", "طرفيه", "كونسول"}, "الطرفية", ["ptyxis", "gnome-terminal", "kgx", "xterm"], None),
    ({"ملفات", "files", "nautilus", "نوتيلس"}, "مدير الملفات", ["nautilus"], ["nautilus"]),
    ({"حاسبه", "calculator", "calc"}, "الحاسبة", ["gnome-calculator"], ["gnome-calculator"]),
    ({"محرر", "نوتباد", "notepad", "editor", "gedit"}, "محرر النصوص", ["gnome-text-editor", "gedit"], ["gnome-text-editor", "gedit"]),
    ({"اعدادات", "settings"}, "الإعدادات", ["gnome-control-center"], ["gnome-control-center"]),
    ({"مراقب", "monitor"}, "مراقب النظام", ["gnome-system-monitor"], ["gnome-system-monitor"]),
    ({"vscode", "code", "فيجوال"}, "فيجوال ستوديو كود", ["code"], ["code"]),
    ({"vlc", "فيديو"}, "في إل سي", ["vlc"], ["vlc"]),
    ({"تيليجرام", "telegram"}, "تيليجرام", ["telegram-desktop"], ["telegram-desktop"]),
]
DESKTOP_DIRS = ["/usr/share/applications", "/var/lib/snapd/desktop/applications",
                "/var/lib/flatpak/exports/share/applications",
                os.path.expanduser("~/.local/share/applications")]

def find_app(pairs, drop):
    S = {n for _, n in pairs}
    for aliases, label, cands, procs in APPS:
        if aliases & S:
            return label, cands, procs
    rest = [r for r, n in pairs if n not in drop]
    if rest and rest[0].isascii() and len(rest[0]) >= 3:          # unknown English name -> .desktop file?
        w = rest[0].lower()
        for d in DESKTOP_DIRS:
            for f in sorted(glob.glob(os.path.join(d, "*.desktop"))):
                if w in os.path.basename(f).lower():
                    return rest[0], [f], None
    return (rest[0] if rest else ""), None, None

# ---------- open / close (shared by the rules and by the language model) ----------
def open_app(pairs, drop):
    label, cands, _ = find_app(pairs, drop)
    if cands:
        found = next((c for c in cands if c.endswith(".desktop") or shutil.which(c)), None)
        return ("open", found, label) if found else ("missing", label, "")
    return "unknown", label, ""

def close_app(pairs, drop):
    label, cands, procs = find_app(pairs, drop)
    if procs:
        return "close", ",".join(procs), label
    return ("noclose" if label and cands else "unknown"), label, ""

# ---------- the parser ----------
def parse_basic(text):
    pairs = tokens(text)
    S = {n for _, n in pairs}
    if not pairs:
        return "none", "", ""
    if S & QUIT and len(pairs) <= 3:
        return "quit", "", ""
    if S & RES:
        return "resources", "", ""
    if S & PROC or (S & PROC_WEAK and S & RUNNING):
        return "processes", "", ""
    if S & DELETE:
        return "delete", name_from(pairs, DELETE | FILE | FILLER), ""
    if S & RENAME or (S & {"غير", "غيري"} and "اسم" in S):
        drop = RENAME | FILE | FILLER | {"غير", "غيري", "اعاده", "من", "from"}
        rest = [(r, n) for r, n in pairs if n not in drop]
        cut = next((i for i, (_, n) in enumerate(rest) if n in {"الي", "to"}), None)
        if cut is None:
            return "rename", "", ""
        old = "_".join(r for r, _ in rest[:cut])
        new = "_".join(r for r, _ in rest[cut + 1:])
        return "rename", re.sub(r'[\\/|]', "", old), re.sub(r'[\\/|]', "", new)
    if S & CREATE and S & FOLDER:
        return "create_folder", name_from(pairs, CREATE | FOLDER | FILE | FILLER), ""
    if S & CREATE and S & FILE:
        name = name_from(pairs, CREATE | FOLDER | FILE | FILLER)
        return "create_file", (name if not name or "." in name else name + ".txt"), ""
    if "ls" in S or (S & LIST_V and S & LIST_O):
        return "list", "", ""
    if S & CLOSE_V:
        return close_app(pairs, CLOSE_V | FILLER)
    if S & OPEN_V:
        return open_app(pairs, OPEN_V | FILLER)
    return "unknown", "", ""

# ---------- unrestricted mode (experimental, off by default) ----------
# INVINCIBLE_UNRESTRICTED=1 lets commands name ANY path on the system and adds actions (cd, move, copy, find, run ...).
# Paths are kept as said here; invincible.sh resolves them (nicknames like "downloads", ~, ..) and asks before it
# deletes anything or runs a shell command.  The language model gets the same extra actions, checked by from_llm().
UNRESTRICTED = os.environ.get("INVINCIBLE_UNRESTRICTED") == "1"
EXTRA_ACTIONS = ("cd", "pwd", "ls", "move", "copy", "remove", "find", "mkdir", "touch", "read", "open_path", "size", "run")
RENAMED = {"list": "ls", "create_file": "touch", "create_folder": "mkdir", "delete": "remove"}   # plain action -> path-aware twin

def clean_path(value):
    return re.sub(r"[\x00-\x1f]+", " ", str(value or "")).strip().strip("\"'`").strip()[:300]

def spoken_paths(text):                                                   # "notes dot txt" -> "notes.txt"
    text = re.sub(r"\s+(?:dot|نقطة|نقطه)\s+", ".", text, flags=re.I)
    return re.sub(r"\s+(?:slash|سلاش)\s+", "/", text, flags=re.I)

_TO = r"\s+(?:to|into|->|إلى|الى|الي)\s+"
_IN = r"(?:in|inside|under|within|في|داخل|جوه)"
_SHOW = r"(?:list|show|اعرض|عرض|وريني|ورني|هات|اظهر)"
_RUN = re.compile(r"^(?:shell|bash|exec|execute|run (?:the )?(?:command|cmd)|نفذ(?: الامر| الأمر)?|شغل (?:الامر|الأمر)|\$)\s*[:\s]\s*(?P<a>.+)$", re.I)
_U_RULES = [(name, re.compile(rx, re.I)) for name, rx in [
    ("pwd",   r"^(?:pwd|where am i|(?:what(?:'s| is) )?(?:the )?current (?:directory|folder|dir)|انا فين|أنا فين|المجلد الحالي|الفولدر الحالي)\??$"),
    ("cd_home", r"^(?:cd|go home|روح البيت|ارجع للبيت)$"),
    ("cd",    r"^(?:cd|go to|goto|go into|change (?:the )?(?:directory|dir|folder) to|switch to|navigate to|enter|روح(?:ي)?(?: الى| إلى| الي| ل)?|اذهب(?: الى| إلى| الي| ل)?|انتقل(?: الى| إلى| الي| ل)?|ادخل(?: في| الى| إلى)?|غير (?:المجلد|الفولدر|الدليل) (?:الى|إلى|الي))\s+(?P<a>.+)$"),
    ("find",  rf"^(?:find|search(?: for)?|locate|where is|ابحث(?: عن)?|دور(?: على)?|لاقي|لاقيلي|فين)\s+(?:(?:the )?(?:files?|folders?|director(?:y|ies)|ملف|مجلد|ملفات)\s+)?(?P<a>.+?)(?:\s+{_IN}\s+(?P<b>.+))?$"),
    ("move",  rf"^(?:move|mv|انقل|حرك)\s+(?P<a>.+?){_TO}(?P<b>.+)$"),
    ("copy",  rf"^(?:copy|cp|انسخ)\s+(?P<a>.+?){_TO}(?P<b>.+)$"),
    ("rename", rf"^(?:rename|غير اسم|سمي)\s+(?:(?:file|folder|ملف|مجلد)\s+)?(?P<a>.+?){_TO}(?P<b>.+)$"),
    ("remove", r"^(?:remove|delete|rm|trash|احذف|امسح|شيل)\s+(?:(?:the )?(?:file|folder|directory|ملف|مجلد)\s+)?(?P<a>.+)$"),
    ("mkdir", r"^(?:mkdir|(?:create|make|new)\s+(?:a\s+)?(?:folder|directory|dir)|اعمل مجلد|اعمل فولدر|انشئ مجلد|أنشئ مجلد)\s+(?P<a>.+)$"),
    ("touch", r"^(?:touch|(?:create|make|new)\s+(?:a\s+)?file|اعمل ملف|انشئ ملف|أنشئ ملف)\s+(?P<a>.+)$"),
    ("read",  r"^(?:cat|read|view|show (?:me )?(?:the )?contents? of|اقرأ|اقرا|اعرض محتوى|وريني محتوى)\s+(?:(?:file|ملف)\s+)?(?P<a>.+)$"),
    ("size",  r"^(?:du|size of|how big is|disk usage of|كام حجم|حجم)\s+(?P<a>.+)$"),
    ("open_path", r"^(?:open|xdg-open|افتح)\s+(?P<a>.+)$"),
    ("ls",    r"^(?:ls|dir)(?:\s+(?P<a>.+))?$"),
    ("ls",    rf"^{_SHOW}\s+(?:me\s+)?(?:the\s+)?(?:files|folders|contents?(?: of)?|ملفات|الملفات|محتويات|محتوى|ما في|اللي في)(?:\s+(?:in|inside|of|under|في|داخل|جوه))?(?:\s+(?P<a>.+))?$"),
    ("ls",    r"^list\s+(?P<a>.+)$"),
]]

def parse_unrestricted(text):
    base = parse_basic(text)
    if base[0] in ("none", "quit", "resources", "processes", "open", "missing", "close", "noclose"):
        return base                                                       # apps / system info behave as always
    m = _RUN.match(text.strip())
    if m:
        return "run", "", m.group("a").strip()[:500]
    t = spoken_paths(" ".join(text.split()))
    for name, rx in _U_RULES:
        m = rx.match(t)
        if not m:
            continue
        a, b = clean_path(m.groupdict().get("a")), clean_path(m.groupdict().get("b"))
        if name == "cd_home":
            return "cd", "~", ""
        if name == "cd":                                                  # "روح للتنزيلات" = to + the downloads
            a = re.sub(r"^لل", "ال", a)
            a = re.sub(r"^ل(?=سطح)", "", a)
        if name == "pwd":
            return "pwd", "", ""
        if name == "find" and not a:
            continue
        if name in ("move", "copy", "rename", "find"):
            return name, a, b
        return name, a, ""
    action, a1, a2 = base                                                 # nothing path-like was said: the plain parse, path-aware
    return RENAMED.get(action, action), a1, a2

def parse(text):
    return parse_unrestricted(text) if UNRESTRICTED else parse_basic(text)

# ---------- language-model answers ----------
# think.py asks a local GGUF model for {"action", "arg1", "arg2"}.  The model only *chooses*; this function is the
# safety layer: it accepts nothing but the actions below, cleans every name, and resolves apps through the same
# table as the rules, so the model can never invent a command, a path or a program to run.
ACTIONS = ("list", "create_file", "create_folder", "rename", "delete", "open", "close",
           "processes", "resources", "quit", "unknown")

def allowed_actions():
    return ACTIONS + EXTRA_ACTIONS if UNRESTRICTED else ACTIONS

def clean_name(value):
    value = re.sub(r'[\\/|:*?"<>]', "", str(value or ""))
    value = "_".join(value.split())                                      # one line, no spaces
    return value.lstrip(".")[:80]

def from_llm(action, arg1="", arg2=""):
    action = str(action or "").strip().lower()
    if action not in allowed_actions():
        return "unknown", "", ""
    if action in ("open", "close"):
        pairs = tokens(str(arg1 or ""))
        return open_app(pairs, OPEN_V | FILLER) if action == "open" else close_app(pairs, CLOSE_V | FILLER)
    if UNRESTRICTED and action not in ("processes", "resources", "quit", "unknown"):
        action = RENAMED.get(action, action)
        if action == "run":                                              # the command travels in the LAST field (it may contain |)
            return "run", "", re.sub(r"[\r\n]+", " ", str(arg2 or arg1 or "")).strip()[:500]
        if action == "pwd":
            return "pwd", "", ""
        if action in ("rename", "move", "copy", "find"):
            return action, clean_path(arg1), clean_path(arg2)
        return action, clean_path(arg1), ""
    if action == "create_file":
        name = clean_name(arg1)
        return "create_file", (name if not name or "." in name else name + ".txt"), ""
    if action in ("create_folder", "delete"):
        return action, clean_name(arg1), ""
    if action == "rename":
        return "rename", clean_name(arg1), clean_name(arg2)
    return action, "", ""

if __name__ == "__main__":
    print("|".join(parse(" ".join(sys.argv[1:]))))
