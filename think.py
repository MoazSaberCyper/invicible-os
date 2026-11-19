#!/usr/bin/env python3
"""Think server: loads a local GGUF model ONCE, then answers one sentence per line with `action|arg1|arg2`.

    think.py <model.gguf> <system-prompt-file>

The sentence is whatever Whisper heard (or you typed).  The model's job is only to *choose* one of the known
actions; it cannot run anything.  Two guards keep it harmless:
  1. decoding is constrained by a JSON schema, so the action can only be one of intent.allowed_actions();
  2. intent.from_llm() cleans every argument and resolves apps through the same table the rules use.
"quit" is additionally accepted only if the rule parser agrees, because a mis-heard word must not close the app.

The system prompt file is re-read whenever it changes, so you can edit sys_pro.txt while the app is running.
Anything that goes wrong answers `unknown||`, and the backend then falls back to the rule parser (intent.py).
"""
import json
import os
import sys
import traceback
import warnings

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import intent                                                    # noqa: E402  (after sys.path)

UNKNOWN = "unknown||"
SCHEMA = {
    "type": "object",
    "properties": {"action": {"type": "string", "enum": list(intent.allowed_actions())},
                   "arg1": {"type": "string"},
                   "arg2": {"type": "string"}},
    "required": ["action", "arg1", "arg2"],
}


class Prompt:
    """The system prompt, reloaded from disk when the file's modification time changes."""

    def __init__(self, path):
        self.path, self._mtime, self._text = path, None, ""

    def get(self):
        try:
            mtime = os.stat(self.path).st_mtime_ns
            if mtime != self._mtime:
                with open(self.path, encoding="utf-8") as fh:
                    self._text, self._mtime = fh.read().strip(), mtime
                log(f"system prompt loaded ({len(self._text)} chars)")
        except OSError:
            log("system prompt file unreadable - keeping the previous text")
        return self._text


def log(message):
    print(f"[think] {message}", file=sys.stderr, flush=True)    # goes to invincible.log


def decide(llm, system_prompt, sentence):
    """Ask the model; returns the 'action|arg1|arg2' line (never raises)."""
    try:
        result = llm.create_chat_completion(
            messages=[{"role": "system", "content": system_prompt}, {"role": "user", "content": sentence}],
            response_format={"type": "json_object", "schema": SCHEMA},
            temperature=0.0, max_tokens=200 if intent.UNRESTRICTED else 96)
        data = json.loads(result["choices"][0]["message"]["content"])
        action, a1, a2 = intent.from_llm(data.get("action"), data.get("arg1"), data.get("arg2"))
        if action == "quit" and intent.parse(sentence)[0] != "quit":
            return UNKNOWN
        return "|".join((action, a1 or "", a2 or ""))
    except Exception:                                            # bad JSON, model hiccup, ...: let the rules try
        traceback.print_exc(file=sys.stderr)
        return UNKNOWN


def main():
    model_path, prompt_path = sys.argv[1], sys.argv[2]
    from llama_cpp import Llama
    llm = Llama(model_path=model_path, n_ctx=2048, n_threads=max(1, (os.cpu_count() or 2) - 1), verbose=False)
    prompt = Prompt(prompt_path)
    prompt.get()
    extra = Prompt(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sys_pro_unrestricted.txt")) if intent.UNRESTRICTED else None
    print("READY", flush=True)
    for line in sys.stdin:
        sentence = line.strip()
        if not sentence:
            print(UNKNOWN, flush=True)
            continue
        system = prompt.get() + (("\n\n" + extra.get()) if extra else "")     # unrestricted mode adds its own instructions
        reply = decide(llm, system, sentence)
        log(f"{sentence!r} -> {reply}")
        print(reply, flush=True)


if __name__ == "__main__":
    main()
