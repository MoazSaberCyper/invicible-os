#!/usr/bin/env bash
# Invincible backend — Arabic/English voice & text commands for Ubuntu.  bash = main, python = helpers.
#   ./invincible.sh           voice mode in the terminal (mic -> Whisper -> action -> spoken reply)
#   ./invincible.sh --text    typed commands in the terminal (handy for testing)
#   ./invincible.sh --gui     line protocol on stdin/stdout — this is how the window (gui.py) drives it
#
# GUI protocol (one tab-separated event per line):
#   window -> backend :  TEXT <command> | LISTEN | ANSWER y|n | QUIT
#   backend -> window :  HELLO <workdir> | VOICE ok|<reason> | REC <secs> | STATE loading|loadingllm|thinking
#                        HEARD <text> | NOHEAR | OUT <line> | SAY <text> | ERR <text> | NOTICE <text> | ASK <file>
#                        ASKCMD <what will happen>   (unrestricted mode: window shows Cancel / Proceed, answers with ANSWER y|n)
#                        DONE (command finished) | BYE (user said goodbye)
set -u

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WORKDIR="${INVINCIBLE_DIR:-$HOME/Invincible}"      # file commands only work inside this folder
DATA_HOME="${XDG_DATA_HOME:-$HOME/.local/share}/invincible"   # your models: $DATA_HOME/models/{stt,llm,tts}
first_stt() { local d; for d in "$DATA_HOME/models/stt"/*/ "$HOME/models"/*/; do [[ -f "${d}model.bin" ]] && { echo "${d%/}"; return; }; done; }
first_llm() { local f; for f in "$DATA_HOME/models/llm"/*.gguf "$HOME/models/llm"/*.gguf; do [[ -f "$f" ]] && { echo "$f"; return; }; done; }
# The window always passes both variables (empty = "not chosen").  Run from a terminal without them: use the first model found.
if [[ -n "${INVINCIBLE_MODEL+x}" ]]; then MODEL="$INVINCIBLE_MODEL"; else MODEL="$(first_stt)"; fi
REC_SECS="${INVINCIBLE_REC_SECS:-5}"
# Think phase: a local GGUF model (llama.cpp) chooses the action.  INVINCIBLE_LLM="" (set but empty) = rules only.
if [[ -n "${INVINCIBLE_LLM+x}" ]]; then LLM_MODEL="$INVINCIBLE_LLM"; else LLM_MODEL="$(first_llm)"; fi
SYS_PROMPT="${INVINCIBLE_SYSPROMPT:-$DIR/sys_pro.txt}"  # the model's instructions - edit this file any time
SPEAK="${INVINCIBLE_SPEAK:-1}"                     # 0 = no spoken replies
STT_LANG="${INVINCIBLE_STT_LANG:-ar}"              # ar | en | auto  (language Whisper listens for)
TTS_ENGINE="${INVINCIBLE_TTS_ENGINE:-auto}"        # auto | espeak | piper | spd
TTS_VOICE="${INVINCIBLE_TTS_VOICE:-ar}"            # eSpeak voice, e.g. ar, en-us, ar+f3
TTS_MODEL="${INVINCIBLE_TTS_MODEL:-}"              # Piper voice: path to a .onnx file
TTS_SPEED="${INVINCIBLE_TTS_SPEED:-145}"           # words per minute (eSpeak); Piper gets the same ratio
[[ "$TTS_SPEED" =~ ^[0-9]+$ ]] && ((TTS_SPEED >= 80 && TTS_SPEED <= 300)) || TTS_SPEED=145
[[ "$TTS_VOICE" =~ ^[A-Za-z0-9_+.-]+$ ]] || TTS_VOICE=ar
[[ "$STT_LANG" =~ ^(ar|en|auto)$ ]] || STT_LANG=ar
UNRESTRICTED="${INVINCIBLE_UNRESTRICTED:-0}"       # experimental: 1 = any path on the system + more actions (see README)
[[ "$UNRESTRICTED" == 1 ]] || UNRESTRICTED=0
export INVINCIBLE_UNRESTRICTED="$UNRESTRICTED"     # intent.py and think.py read it too
UNRESTRICTED_NOTE="⚠️ الوضع غير المقيد مفعّل: يمكنني الوصول إلى أي ملف في النظام، والحذف والأوامر تسأل أولا · Unrestricted mode is ON: I can reach any file on this system; deleting and shell commands always ask first."
LOG="${INVINCIBLE_LOG:-${XDG_STATE_HOME:-$HOME/.local/state}/invincible/invincible.log}"
MODE=voice
case "${1:-}" in --text) MODE=text ;; --gui) MODE=gui ;; esac

[[ "$REC_SECS" =~ ^[0-9]+$ ]] && ((REC_SECS >= 1)) || REC_SECS=5
mkdir -p "$(dirname "$LOG")" 2>/dev/null || LOG=/tmp/invincible.log
AUDIO="$(mktemp --suffix=.wav)"

if   [[ -n "${INVINCIBLE_PY:-}" ]];            then PY="$INVINCIBLE_PY"
elif [[ -x "$DATA_HOME/venv/bin/python" ]];    then PY="$DATA_HOME/venv/bin/python"
elif [[ -x "$HOME/ai_env/bin/python" ]];       then PY="$HOME/ai_env/bin/python"
else PY=python3; fi

# ---------- voice feedback (TTS) ----------
# Engines: espeak (eSpeak NG), piper (neural voices, needs a .onnx voice), spd (speech-dispatcher).
# "auto" = Piper if a voice file is chosen and Piper works, else eSpeak, else spd-say.
TTS_KIND=""; TTS_WHY=""; PIPER=()
find_piper() {
    if   command -v piper >/dev/null;                                          then PIPER=(piper)
    elif "$PY" -c 'import piper' 2>/dev/null;                                  then PIPER=("$PY" -m piper)
    else return 1; fi
}
pick_tts() {
    TTS_KIND=""; TTS_WHY=""
    [[ "$SPEAK" == 1 ]] || return 0
    if [[ "$TTS_ENGINE" == piper || ( "$TTS_ENGINE" == auto && -n "$TTS_MODEL" ) ]]; then
        if   [[ ! -f "$TTS_MODEL" ]]; then [[ "$TTS_ENGINE" == piper ]] && TTS_WHY="صوت Piper غير موجود / Piper voice not found: ${TTS_MODEL:-none chosen}"
        elif ! find_piper;            then [[ "$TTS_ENGINE" == piper ]] && TTS_WHY="Piper غير مثبت / Piper is not installed (pip install piper-tts)"
        else TTS_KIND=piper; return 0; fi
    fi
    if [[ "$TTS_ENGINE" == spd ]] && command -v spd-say >/dev/null; then TTS_KIND=spd; return 0; fi
    if   command -v espeak-ng >/dev/null; then TTS_KIND=espeak
    elif command -v spd-say   >/dev/null; then TTS_KIND=spd
    else TTS_WHY="لا يوجد محرك صوت / No speech engine: sudo apt install espeak-ng"; fi
    if [[ -n "$TTS_WHY" && "$TTS_ENGINE" == piper ]]; then TTS_WHY="$TTS_WHY — using ${TTS_KIND:-no voice} instead"; fi
}
pick_tts
speak() {                                  # blocking on purpose: the mic never hears the assistant
    [[ -n "$1" ]] || return 0
    case $TTS_KIND in
        espeak) espeak-ng -v "$TTS_VOICE" -s "$TTS_SPEED" "$1" >/dev/null 2>&1 </dev/null ;;
        spd)    spd-say -l "${TTS_VOICE%%[-+_.]*}" -w "$1" >/dev/null 2>&1 </dev/null ;;
        piper)
            local wav ls; wav="$(mktemp --suffix=.wav)"
            ls="$(awk -v s="$TTS_SPEED" 'BEGIN{printf "%.2f", 145/s}')"
            printf '%s' "$1" | "${PIPER[@]}" -m "$TTS_MODEL" --length_scale "$ls" -f "$wav" >/dev/null 2>&1 \
              || printf '%s' "$1" | "${PIPER[@]}" -m "$TTS_MODEL" -f "$wav" >/dev/null 2>&1
            [[ -s "$wav" ]] && aplay -q "$wav" >/dev/null 2>&1 </dev/null
            rm -f "$wav" ;;
    esac
    return 0
}
if [[ "${1:-}" == --say ]]; then           # used by Settings -> "Test voice"
    speak "${2:-}"; [[ -n "$TTS_WHY" ]] && echo "$TTS_WHY" >&2; rm -f "$AUDIO"; exit 0
fi

# ---------- output (console text, or protocol lines for the window) ----------
event() {                                  # event TYPE TEXT
    if [[ $MODE == gui ]]; then printf '%s\t%s\n' "$1" "${2//$'\n'/ }"; return; fi
    case "$1" in
        REC)    echo "────────────────────────────────"; echo "🎙️  تكلم الآن (${2} ثواني)..." ;;
        HEARD)  echo "🗣️  $2" ;;
        NOHEAR) echo "…لم أسمع شيئا" ;;
        NOTICE) echo "ℹ️  $2" ;;
    esac
}
show() { if [[ $MODE == gui ]]; then event OUT "$1"; else echo "$1"; fi; }                     # plain output line
say()  { if [[ $MODE == gui ]]; then event SAY "$1"; else echo "🤖 $1"; fi; speak "$1"; }     # success reply
warn() { if [[ $MODE == gui ]]; then event ERR "$1"; else echo "🤖 ⚠️  $1"; fi; speak "$1"; } # problem reply

# ---------- helpers ----------
valid_name() { [[ -n "$1" && "$1" != */* && "$1" != . && "$1" != .. ]]; }
find_file()  { local c; for c in "$1" "$1.txt"; do [[ -f "$WORKDIR/$c" ]] && { echo "$WORKDIR/$c"; return 0; }; done; return 1; }

# ---------- actions ----------
do_list() {
    local items=() i
    mapfile -t items < <(ls -1A -p --group-directories-first "$WORKDIR")
    for i in "${items[@]}"; do [[ "$i" == */ ]] && show "📁 $i" || show "📄 $i"; done
    if ((${#items[@]})); then say "يوجد ${#items[@]} عنصر في المجلد"; else say "المجلد فارغ"; fi
}

do_create_file() {
    valid_name "$1" || { warn "لم أفهم اسم الملف"; return; }
    [[ -e "$WORKDIR/$1" ]] && { warn "الملف $1 موجود بالفعل"; return; }
    if touch -- "$WORKDIR/$1"; then say "تم إنشاء الملف $1"; else warn "تعذر إنشاء الملف"; fi
}

do_create_folder() {
    valid_name "$1" || { warn "لم أفهم اسم المجلد"; return; }
    [[ -e "$WORKDIR/$1" ]] && { warn "المجلد $1 موجود بالفعل"; return; }
    if mkdir -- "$WORKDIR/$1"; then say "تم إنشاء المجلد $1"; else warn "تعذر إنشاء المجلد"; fi
}

do_rename() {
    valid_name "$1" && valid_name "$2" || { warn "لم أفهم الاسم القديم أو الجديد"; return; }
    local f; f=$(find_file "$1") || { warn "لم أجد الملف $1"; return; }
    [[ -e "$WORKDIR/$2" ]] && { warn "يوجد ملف باسم $2 بالفعل"; return; }
    if mv -n -- "$f" "$WORKDIR/$2"; then say "تمت إعادة تسمية الملف إلى $2"; else warn "تعذرت إعادة التسمية"; fi
}

do_delete() {                                            # always asks first; only files, never folders
    valid_name "$1" || { warn "لم أفهم اسم الملف"; return; }
    local f name ok=0 line ans
    f=$(find_file "$1") || { warn "لم أجد الملف $1"; return; }
    name=$(basename "$f")
    if [[ $MODE == gui ]]; then                          # the window shows a Delete / Cancel dialog
        event SAY "هل تريد حذف الملف $name؟"
        event ASK "$name"
        speak "هل تريد حذف الملف $name؟"
        IFS= read -r line || line=""
        [[ "$line" == "ANSWER y" ]] && ok=1
    else
        say "هل تريد حذف الملف $name؟ اكتب y للتأكيد"
        read -r -p "⚠️  Delete '$name'? (y/N): " ans
        [[ "$ans" =~ ^[Yy]$ ]] && ok=1
    fi
    if ((ok)); then
        gio trash "$f" 2>/dev/null || rm -- "$f"        # trash first (recoverable), rm as fallback
        say "تم حذف الملف"
    else
        say "تم إلغاء الحذف"
    fi
}

do_open() {                                              # $1 = command or .desktop path, $2 = label
    if [[ "$1" == *.desktop ]]; then setsid -f gio launch "$1" >/dev/null 2>&1 </dev/null
    else setsid -f "$1" >/dev/null 2>&1 </dev/null; fi
    say "تم فتح $2"
}

do_close() {                                             # $1 = comma-separated process names, $2 = label
    local p ok=0
    for p in ${1//,/ }; do pkill -x "${p:0:15}" && ok=1; done   # comm is limited to 15 chars
    if ((ok)); then say "تم إغلاق $2"; else warn "$2 غير مفتوح"; fi
}

do_processes() {
    local ps_out=() i top
    mapfile -t ps_out < <(ps -eo pid,comm,%cpu,%mem --sort=-%cpu)
    for ((i = 0; i < ${#ps_out[@]} && i < 11; i++)); do show "${ps_out[i]}"; done
    read -r _ top _ <<< "${ps_out[1]:-0 - -}"
    say "يوجد $((${#ps_out[@]} - 1)) عملية تعمل. الأكثر استهلاكا للمعالج هو $top"
}

cpu_usage() {
    local _ u1 n1 s1 i1 w1 q1 sq1 st1 u2 n2 s2 i2 w2 q2 sq2 st2
    read -r _ u1 n1 s1 i1 w1 q1 sq1 st1 _ < /proc/stat; sleep 0.5
    read -r _ u2 n2 s2 i2 w2 q2 sq2 st2 _ < /proc/stat
    local idle=$(( (i2+w2) - (i1+w1) ))
    local total=$(( (u2+n2+s2+i2+w2+q2+sq2+st2) - (u1+n1+s1+i1+w1+q1+sq1+st1) ))
    echo $(( total > 0 ? 100 * (total - idle) / total : 0 ))
}

do_resources() {
    local cpu ram_pct ram_txt disk_pct disk_txt
    cpu=$(cpu_usage)
    ram_pct=$(free -m | awk '/^Mem:/ {printf "%d", $3*100/$2}')
    ram_txt=$(free -h | awk '/^Mem:/ {print $3" / "$2}')
    disk_pct=$(df --output=pcent / | tail -n 1 | tr -dc '0-9')
    disk_txt=$(df -h --output=used,size / | tail -n 1 | awk '{print $1" / "$2}')
    show "🧠 CPU : ${cpu}%"
    show "💾 RAM : $ram_txt (${ram_pct}%)"
    show "💽 Disk: $disk_txt (${disk_pct}%)"
    say "المعالج $cpu بالمئة، الذاكرة $ram_pct بالمئة، والقرص $disk_pct بالمئة"
}

# ---------- unrestricted mode (experimental) ----------
# Off by default (Settings -> Experimental).  When on, commands work on ANY path of the system, not only the work
# folder, and the backend remembers a "current folder" between commands (cd).  What stays on even then: delete and
# shell commands always ask first, delete goes to the Trash, move/copy never overwrite, and the system's top-level
# folders and your home folder itself are protected.
xdg_dir() {                                              # xdg_dir DOWNLOAD Downloads -> the user's real folder for it
    local d=""
    command -v xdg-user-dir >/dev/null && d="$(xdg-user-dir "$1" 2>/dev/null)"
    [[ -n "$d" && "$d" != "$HOME" ]] || d="$HOME/$2"
    echo "$d"
}

RESOLVED=""
resolve_path() {                                         # resolve_path "what the user said" [new]  ->  RESOLVED (absolute)
    local p="$1" first rest="" base="" e
    p="${p#"${p%%[![:space:]]*}"}"; p="${p%"${p##*[![:space:]]}"}"
    [[ -n "$p" ]] || { RESOLVED="$PWD"; return 0; }
    case "$p" in "~") p="$HOME" ;; "~/"*) p="$HOME/${p:2}" ;; esac
    if [[ "$p" != /* && ! -e "$p" ]]; then               # something that really exists here always wins
        first="${p%%/*}"; [[ "$p" == */* ]] && rest="/${p#*/}"
        if [[ "${2:-}" != new || -n "$rest" ]]; then     # "new" = a name to create: nicknames only at the start of a longer path
            case "${first,,}" in
                downloads|download|التنزيلات|تنزيلات|التحميلات|تحميلات|الداونلودز|داونلودز)  base="$(xdg_dir DOWNLOAD Downloads)" ;;
                documents|document|docs|المستندات|مستندات|الوثائق)                          base="$(xdg_dir DOCUMENTS Documents)" ;;
                desktop|"سطح المكتب"|المكتب|الديسكتوب|ديسكتوب)                               base="$(xdg_dir DESKTOP Desktop)" ;;
                pictures|images|photos|الصور|صور)                                          base="$(xdg_dir PICTURES Pictures)" ;;
                music|الموسيقى|موسيقى|الاغاني|الأغاني)                                      base="$(xdg_dir MUSIC Music)" ;;
                videos|الفيديو|فيديوهات|الفيديوهات)                                         base="$(xdg_dir VIDEOS Videos)" ;;
                home|الرئيسية|البيت|الهوم)                                                  base="$HOME" ;;
                root|الجذر|everywhere|anywhere|system|النظام|الجهاز)                         base="/" ;;
            esac
        fi
        if [[ -n "$base" ]]; then
            p="${base%/}$rest"; [[ -n "$p" ]] || p="/"
        elif [[ "${2:-}" != new && "$p" != */* && "$p" != *[\*\?\[]* ]]; then      # same name, different capital letters
            e="$(find . -maxdepth 1 -mindepth 1 -iname "$p" -print -quit 2>/dev/null)"
            [[ -n "$e" ]] && p="$e"
        fi
    fi
    RESOLVED="$(realpath -m -- "$p" 2>/dev/null)"; [[ -n "$RESOLVED" ]] || RESOLVED="$p"
}

guard_path() {                                           # 1 = a path that must never be moved, copied or deleted
    local p="${1%/}"
    [[ -n "$p" && "$p" != "$HOME" && ! "$p" =~ ^/[^/]+$ ]]
}

confirm() {                                              # confirm "what will happen" -> 0 only if the user says yes
    local line ans
    if [[ $MODE == gui ]]; then
        event ASKCMD "$1"                                # the window shows a Cancel / Proceed dialog
        IFS= read -r line || line=""
        [[ "$line" == "ANSWER y" ]]
    else
        read -r -p "⚠️  $1 (y/N): " ans
        [[ "$ans" =~ ^[Yy]$ ]]
    fi
}

here() { [[ "$PWD" == / ]] && echo "الجذر" || echo "${PWD##*/}"; }      # spoken name of the current folder

u_pwd() { show "📂 $PWD"; say "المجلد الحالي $(here)"; }

u_cd() {
    resolve_path "$1"
    [[ -d "$RESOLVED" ]] || { warn "المجلد غير موجود: $RESOLVED"; return; }
    if cd -- "$RESOLVED" 2>/dev/null; then show "📂 $PWD"; say "أنت الآن في $(here)"; else warn "لا أملك صلاحية دخول هذا المجلد"; fi
}

u_ls() {
    resolve_path "$1"; local t="$RESOLVED" items=() i n shown=0
    [[ -e "$t" ]] || { warn "المسار غير موجود: $t"; return; }
    if [[ ! -d "$t" ]]; then show "📄 $(ls -lh -- "$t")"; say "هذا ملف وليس مجلدا"; return; fi
    [[ -r "$t" && -x "$t" ]] || { warn "لا أملك صلاحية قراءة هذا المجلد"; return; }
    mapfile -t items < <(ls -1A -p --group-directories-first -- "$t" 2>/dev/null)
    n=${#items[@]}
    show "📂 $t"
    for i in "${items[@]}"; do
        ((shown++ >= 100)) && break
        [[ "$i" == */ ]] && show "📁 $i" || show "📄 $i"
    done
    ((n > 100)) && show "… +$((n - 100))"
    if ((n)); then say "يوجد $n عنصر في المجلد"; else say "المجلد فارغ"; fi
}

u_touch() {
    [[ -n "${1// }" ]] || { warn "لم أفهم اسم الملف"; return; }
    resolve_path "$1" new; local f="$RESOLVED"
    [[ -e "$f" ]] && { warn "موجود بالفعل: $f"; return; }
    local parent="${f%/*}"; [[ -n "$parent" ]] || parent=/
    [[ -d "$parent" ]] || { warn "المجلد غير موجود: $parent"; return; }
    if : > "$f" 2>/dev/null; then show "📄 $f"; say "تم إنشاء الملف ${f##*/}"; else warn "تعذر إنشاء الملف (الصلاحيات؟)"; fi
}

u_mkdir() {
    [[ -n "${1// }" ]] || { warn "لم أفهم اسم المجلد"; return; }
    resolve_path "$1" new; local d="$RESOLVED"
    [[ -e "$d" ]] && { warn "موجود بالفعل: $d"; return; }
    if mkdir -p -- "$d" 2>/dev/null; then show "📁 $d"; say "تم إنشاء المجلد ${d##*/}"; else warn "تعذر إنشاء المجلد (الصلاحيات؟)"; fi
}

u_move() {                                               # u_move SRC DEST [new]   (new = rename: DEST is a plain name)
    [[ -n "${1// }" && -n "${2// }" ]] || { warn "لم أفهم المصدر أو الوجهة"; return; }
    resolve_path "$1"; local src="$RESOLVED" dst
    [[ -e "$src" || -L "$src" ]] || { warn "لم أجد: $src"; return; }
    guard_path "$src" || { warn "لن ألمس هذا المسار المحمي: $src"; return; }
    resolve_path "$2" "${3:-}"; dst="$RESOLVED"
    [[ -d "$dst" ]] && dst="${dst%/}/${src##*/}"         # an existing folder: move INTO it
    [[ -e "$dst" ]] && { warn "الوجهة موجودة بالفعل: $dst"; return; }
    if mv -n -- "$src" "$dst" 2>/dev/null; then show "➡️ $src → $dst"; say "تم"; else warn "تعذر التنفيذ (الصلاحيات؟)"; fi
}

u_copy() {
    [[ -n "${1// }" && -n "${2// }" ]] || { warn "لم أفهم المصدر أو الوجهة"; return; }
    resolve_path "$1"; local src="$RESOLVED" dst
    [[ -e "$src" ]] || { warn "لم أجد: $src"; return; }
    guard_path "$src" || { warn "لن ألمس هذا المسار المحمي: $src"; return; }
    resolve_path "$2"; dst="$RESOLVED"
    [[ -d "$dst" ]] && dst="${dst%/}/${src##*/}"
    [[ -e "$dst" ]] && { warn "الوجهة موجودة بالفعل: $dst"; return; }
    if cp -a -n -- "$src" "$dst" 2>/dev/null; then show "📋 $src → $dst"; say "تم النسخ"; else warn "تعذر النسخ (الصلاحيات؟)"; fi
}

u_remove() {                                             # always asks; goes to the Trash when it can
    [[ -n "${1// }" ]] || { warn "لم أفهم ماذا أحذف"; return; }
    resolve_path "$1"; local t="$RESOLVED" what="ملف"
    [[ -e "$t" || -L "$t" ]] || { warn "لم أجد: $t"; return; }
    guard_path "$t" || { warn "لن أحذف هذا المسار المحمي: $t"; return; }
    [[ -d "$t" && ! -L "$t" ]] && what="مجلد بكل ما بداخله"
    if confirm "🗑️ حذف $what · Delete: $t"; then
        if gio trash "$t" 2>/dev/null; then say "تم نقله إلى سلة المهملات"
        elif rm -rf -- "$t" 2>/dev/null; then say "تم الحذف نهائيا"
        else warn "تعذر الحذف (الصلاحيات؟)"; fi
    else
        say "تم إلغاء الحذف"
    fi
}

u_find() {                                               # u_find NAME_OR_PATTERN [FOLDER]
    [[ -n "${1// }" ]] || { warn "ماذا أبحث عنه؟"; return; }
    resolve_path "$2"; local root="$RESOLVED" pat="$1" res=() r
    [[ -d "$root" ]] || { warn "مجلد البحث غير موجود: $root"; return; }
    [[ "$pat" == *[\*\?]* ]] || pat="*$pat*"
    mapfile -t res < <(timeout 20 find "$root" -iname "$pat" -not -path '*/.git/*' 2>/dev/null | head -n 50)
    for r in "${res[@]}"; do [[ -d "$r" ]] && show "📁 $r" || show "📄 $r"; done
    if ((${#res[@]} >= 50)); then say "وجدت أكثر من 50 نتيجة، هذه أول 50"
    elif ((${#res[@]})); then say "وجدت ${#res[@]} نتيجة"
    else say "لم أجد شيئا في $root"; fi
}

u_read() {
    [[ -n "${1// }" ]] || { warn "لم أفهم اسم الملف"; return; }
    resolve_path "$1"; local f="$RESOLVED" l
    [[ -f "$f" ]] || { warn "لم أجد الملف: $f"; return; }
    [[ -s "$f" ]] || { say "الملف فارغ"; return; }
    grep -Iq . -- "$f" 2>/dev/null || { warn "هذا ليس ملفا نصيا"; return; }
    while IFS= read -r l; do show "${l:0:300}"; done < <(head -n 60 -- "$f")
    say "هذه بداية الملف ${f##*/}"
}

u_size() {
    resolve_path "$1"; local t="$RESOLVED" s
    [[ -e "$t" ]] || { warn "لم أجد: $t"; return; }
    s="$(timeout 30 du -sh -- "$t" 2>/dev/null | cut -f1)"
    [[ -n "$s" ]] || { warn "تعذر حساب الحجم"; return; }
    show "📦 $s  $t"; say "الحجم $s"
}

u_open_path() {
    resolve_path "$1"; local t="$RESOLVED"
    [[ -e "$t" ]] || { warn "لم أجد: $t"; return; }
    command -v xdg-open >/dev/null || { warn "xdg-open غير مثبت"; return; }
    setsid -f xdg-open "$t" >/dev/null 2>&1 </dev/null; say "تم الفتح"
}

u_run() {                                                # a shell command, in the current folder, only after a yes
    [[ -n "${1// }" ]] || { warn "لم أفهم الأمر"; return; }
    confirm "▶️ تنفيذ أمر · Run: $1" || { say "تم إلغاء التنفيذ"; return; }
    local out rc=0 n=0 l
    show "\$ $1"
    out="$(timeout 60 bash -c "$1" </dev/null 2>&1)" || rc=$?
    if [[ -n "$out" ]]; then
        while IFS= read -r l; do ((n++ < 80)) && show "${l:0:300}"; done <<< "$out"
        ((n > 80)) && show "… +$((n - 80))"
    fi
    if ((rc == 0)); then say "تم تنفيذ الأمر"
    elif ((rc == 124)); then warn "انتهت مهلة الأمر (60 ثانية)"
    else warn "انتهى الأمر بخطأ ($rc)"; fi
}

unrestricted_dispatch() {                                # returns 1 when the action is not one of ours
    case "$1" in
        cd)        u_cd "$2" ;;
        pwd)       u_pwd ;;
        ls)        u_ls "$2" ;;
        find)      u_find "$2" "$3" ;;
        move)      u_move "$2" "$3" ;;
        rename)    u_move "$2" "$3" new ;;
        copy)      u_copy "$2" "$3" ;;
        remove)    u_remove "$2" ;;
        mkdir)     u_mkdir "$2" ;;
        touch)     u_touch "$2" ;;
        read)      u_read "$2" ;;
        size)      u_size "$2" ;;
        open_path) u_open_path "$2" ;;
        run)       u_run "$3" ;;                         # the command is the LAST field, so it may contain |
        *)         return 1 ;;
    esac
    return 0
}

# ---------- think phase: the language model (persistent helper, talks over two named pipes) ----------
THINK_OK=0; THINK_READY=0; THINK_PID=""; THINK_DIR=""; THINK_IN=""; THINK_OUT=""; THINK_REPLY=""; THINK_WHY=""

init_think() {                                           # starts think.py in the background if it can work
    [[ -n "$LLM_MODEL" ]] || return 0                    # empty = the user chose "rules only"
    local why=""
    if   [[ ! -f "$LLM_MODEL" ]];  then why="نموذج اللغة غير موجود / Language model not found: $LLM_MODEL"
    elif [[ ! -f "$SYS_PROMPT" ]]; then why="ملف التعليمات غير موجود / System prompt not found: $SYS_PROMPT"
    elif ! "$PY" -c 'import importlib.util as u, sys; sys.exit(0 if u.find_spec("llama_cpp") else 1)' 2>/dev/null
                                   then why="llama-cpp-python غير مثبت / not installed: run ./install.sh"
    fi
    if [[ -z "$why" ]]; then
        THINK_DIR="$(mktemp -d)" && mkfifo "$THINK_DIR/in" "$THINK_DIR/out" || why="تعذر إنشاء قنوات الاتصال / Could not create pipes"
    fi
    if [[ -n "$why" ]]; then THINK_WHY="$why — سأستخدم القواعد / using the rule-based parser"; return 0; fi
    exec {THINK_IN}<>"$THINK_DIR/in" {THINK_OUT}<>"$THINK_DIR/out"      # read+write open never blocks on Linux
    "$PY" "$DIR/think.py" "$LLM_MODEL" "$SYS_PROMPT" <"$THINK_DIR/in" >"$THINK_DIR/out" 2>>"$LOG" \
        {THINK_IN}>&- {THINK_OUT}>&- &                   # the helper must not hold our ends: it ends when we do
    THINK_PID=$!; THINK_OK=1
}

think_fail() {                                           # the helper is gone or stuck: stop using it, rules take over
    THINK_OK=0
    [[ -n "$THINK_PID" ]] && kill "$THINK_PID" 2>/dev/null
    event NOTICE "$1 — سأستخدم القواعد / using the rule-based parser (see $LOG)"
}

think_read() {                                           # think_read SECONDS -> THINK_REPLY ; 1 = timeout or helper died
    local waited=0 line=""
    THINK_REPLY=""
    while ! IFS= read -r -t 1 -u "$THINK_OUT" line; do
        kill -0 "$THINK_PID" 2>/dev/null || return 1
        ((++waited >= $1)) && return 1
    done
    THINK_REPLY="$line"
}

think_ask() {                                            # think_ask SENTENCE -> THINK_REPLY ; 1 = use the rules instead
    ((THINK_OK)) || return 1
    if ((!THINK_READY)); then                            # first use: wait for the model to finish loading
        event STATE loadingllm
        if think_read 180 && [[ "$THINK_REPLY" == READY ]]; then THINK_READY=1
        else think_fail "تعذر تحميل نموذج اللغة / Language model failed to load"; return 1; fi
        event STATE thinking
    fi
    printf '%s\n' "$1" >&"$THINK_IN" 2>/dev/null || { think_fail "توقف نموذج اللغة / Language model stopped"; return 1; }
    think_read 90 || { think_fail "نموذج اللغة لا يرد أو توقف / Language model stopped or is not answering"; return 1; }
}

# ---------- one command (typed or heard) ----------   returns 99 when the user says goodbye
handle() {
    local ACTION A1 A2 out=""
    if think_ask "$1" && [[ -n "$THINK_REPLY" && "$THINK_REPLY" != unknown* ]]; then
        out="$THINK_REPLY"                               # the model chose an action (already checked by intent.from_llm)
    else
        out="$("$PY" "$DIR/intent.py" "$1")"             # model off / unsure / failed: the rule parser decides
    fi
    IFS='|' read -r ACTION A1 A2 <<< "$out"
    if ((UNRESTRICTED)) && unrestricted_dispatch "$ACTION" "$A1" "$A2"; then return 0; fi
    case "$ACTION" in
        list)          do_list ;;
        create_file)   do_create_file "$A1" ;;
        create_folder) do_create_folder "$A1" ;;
        rename)        do_rename "$A1" "$A2" ;;
        delete)        do_delete "$A1" ;;
        open)          do_open "$A1" "$A2" ;;
        close)         do_close "$A1" "$A2" ;;
        noclose)       warn "لن أغلق $A1 لأنها الشاشة التي أعمل بها" ;;
        missing)       warn "التطبيق $A1 غير مثبت" ;;
        processes)     do_processes ;;
        resources)     do_resources ;;
        quit)          say "إلى اللقاء"; return 99 ;;
        *)             warn "لم أفهم الأمر" ;;
    esac
    return 0
}

# ---------- listening ----------
VOICE_OK=0; VOICE_WHY=""; STT_READY=0; STT_PID=""
init_voice() {                                           # decides if voice can work, and why not
    if   ! command -v arecord >/dev/null;                then VOICE_WHY="arecord غير مثبت / arecord missing: sudo apt install alsa-utils"
    elif ! arecord -l 2>/dev/null | grep -q '^card';     then VOICE_WHY="لا يوجد ميكروفون / No microphone detected (arecord -l)"
    elif [[ -z "$MODEL" ]];                              then VOICE_WHY="لم تختر نموذج الاستماع بعد / No speech model chosen yet: Settings → Speech to text (STT)"
    elif [[ ! -d "$MODEL" ]];                            then VOICE_WHY="نموذج Whisper غير موجود / Whisper model not found: $MODEL"
    elif ! "$PY" -c 'import importlib.util as u, sys; sys.exit(0 if u.find_spec("faster_whisper") else 1)' 2>/dev/null
                                                         then VOICE_WHY="faster-whisper غير مثبت / not installed: run ./install.sh"
    else VOICE_OK=1; fi
}

stt_alive() { [[ -n "${STT_PID:-}" && -n "${STT[0]:-}" && -n "${STT[1]:-}" ]]; }   # bash unsets STT when the process dies

ensure_stt() {                                           # wait (once) until the model finished loading
    ((STT_READY)) && return 0
    stt_alive || return 1
    event STATE loading
    local ready=""
    IFS= read -r ready <&"${STT[0]}"
    [[ "$ready" == READY ]] && { STT_READY=1; return 0; }
    VOICE_OK=0; VOICE_WHY="تعذر تحميل نموذج الصوت / Speech model failed to load (see $LOG)"
    return 1
}

voice_fail() { VOICE_OK=0; VOICE_WHY="$1"; event VOICE "$1"; warn "$1"; return 1; }

listen_once() {                                          # 0 ok · 1 microphone/speech problem · 99 goodbye
    ((VOICE_OK)) || { event VOICE "$VOICE_WHY"; warn "$VOICE_WHY"; return 1; }
    stt_alive || { voice_fail "توقفت عملية التعرف على الصوت / Speech process is not running (see $LOG)"; return 1; }
    ensure_stt || { event VOICE "$VOICE_WHY"; warn "$VOICE_WHY"; return 1; }
    local text=""
    event REC "$REC_SECS"
    arecord -q -f S16_LE -c 1 -r 16000 -d "$REC_SECS" "$AUDIO" 2>>"$LOG" </dev/null \
        || { voice_fail "تعذر التسجيل من الميكروفون / Could not record from the microphone"; return 1; }
    event STATE thinking
    echo "$AUDIO" >&"${STT[1]}" 2>/dev/null || { voice_fail "توقفت عملية التعرف على الصوت / Speech process died (see $LOG)"; return 1; }
    IFS= read -r text <&"${STT[0]}" || { voice_fail "توقفت عملية التعرف على الصوت / Speech process died (see $LOG)"; return 1; }
    if [[ "$text" == "@SILENT" ]]; then
        event NOTICE "الميكروفون صامت · The microphone is silent. VirtualBox: Devices → Audio → Enable Audio Input; then check Settings → Sound → Input (not muted, level up). Test: arecord -d 3 t.wav && aplay t.wav"
        event NOHEAR ""; return 0
    fi
    if [[ -z "${text// }" ]]; then event NOHEAR ""; return 0; fi
    event HEARD "$text"
    handle "$text"
}

# ---------- window protocol loop ----------
gui_loop() {
    local line cmd arg rc
    while IFS= read -r line; do
        cmd=${line%% *}; arg=""; [[ "$line" == *" "* ]] && arg=${line#* }
        rc=0
        case "$cmd" in
            TEXT)   [[ -n "${arg// }" ]] && { handle "$arg"; rc=$?; } ;;
            LISTEN) listen_once; rc=$? ;;
            QUIT)   break ;;
        esac
        ((rc == 99)) && { event BYE ""; break; }
        event DONE ""
    done
}

# ---------- start-up ----------
cleanup() {
    rm -f "$AUDIO"
    [[ -n "${STT_PID:-}" ]] && kill "$STT_PID" 2>/dev/null
    [[ -n "$THINK_PID" ]] && kill "$THINK_PID" 2>/dev/null
    [[ -n "$THINK_DIR" ]] && rm -rf -- "$THINK_DIR"
    return 0
}
trap cleanup EXIT
trap 'exit 0' TERM INT HUP
trap ':' PIPE                                            # a dead speech process must not kill the backend
mkdir -p "$WORKDIR" && cd "$WORKDIR" || { echo "❌ Cannot open the work folder: $WORKDIR" >&2; exit 1; }
[[ $MODE == gui ]] && exec 2>>"$LOG"

init_think                                               # language model: loads in the background
if [[ $MODE != text ]]; then
    init_voice
    if ((VOICE_OK)); then coproc STT { "$PY" "$DIR/stt.py" "$MODEL" "$STT_LANG" 2>>"$LOG"; }; fi   # loads in the background
fi

case $MODE in
    gui)
        event HELLO "$WORKDIR"
        if ((VOICE_OK)); then event VOICE ok; else event VOICE "$VOICE_WHY"; fi
        [[ -n "$THINK_WHY" ]] && event NOTICE "$THINK_WHY"
        [[ -n "$TTS_WHY" ]] && event NOTICE "$TTS_WHY"
        ((UNRESTRICTED)) && event NOTICE "$UNRESTRICTED_NOTE"
        gui_loop ;;
    text)
        say "مرحبا، أنا جاهز. مجلد العمل هو $WORKDIR"
        [[ -n "$THINK_WHY" ]] && event NOTICE "$THINK_WHY"
        ((UNRESTRICTED)) && event NOTICE "$UNRESTRICTED_NOTE"
        while true; do
            read -r -p "⌨️  > " TEXT || break
            [[ -z "${TEXT// }" ]] && continue
            handle "$TEXT"; (($? == 99)) && break
        done ;;
    voice)
        ((VOICE_OK)) || { echo "❌ $VOICE_WHY"; exit 1; }
        echo "⏳ Loading speech model (once)..."
        ensure_stt || { echo "❌ $VOICE_WHY"; exit 1; }
        say "مرحبا، أنا جاهز. مجلد العمل هو $WORKDIR"
        [[ -n "$THINK_WHY" ]] && event NOTICE "$THINK_WHY"
        ((UNRESTRICTED)) && event NOTICE "$UNRESTRICTED_NOTE"
        while true; do
            listen_once; rc=$?
            ((rc == 99)) && break
            ((rc == 1)) && exit 1
        done ;;
esac
