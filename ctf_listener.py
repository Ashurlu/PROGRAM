"""
ctf_listener.py - Background CTF assistant triggered by clipboard or keyboard.

TWO ways to ask Claude:

  METHOD 1 (works from VM / browser / anywhere):
    Type:  claude [your question] claude
    Select that text and press Ctrl+C to copy it.
    Wait for a beep -- the answer is now in your clipboard. Press Ctrl+V.

  METHOD 2 (works when typing on the host PC):
    Type:  claude [your question] claude
    Press Enter.
    Wait for a beep -- the answer is in your clipboard. Press Ctrl+V.

MODE PREFIXES (optional, before your question):
  claude short: [question] claude   -- 2-3 line answer
  claude long:  [question] claude   -- detailed explanation
  claude plain: [question] claude   -- no markdown formatting

SPECIAL COMMANDS (copy or type them):
  claude forget claude   -- clears conversation history
  claude status claude   -- pastes PID + stats into clipboard
  claude last claude     -- re-pastes the previous answer

CONTEXT: Whatever you last Ctrl+C or Ctrl+X is automatically
attached as context to your next question.

Start: double-click start_ctf_listener.pyw
Stop:  run stop_ctf_listener.ps1
Log:   ctf_listener.log  (auto-rotates at 500 KB)
"""

import io
import json
import logging
import os
import re
import subprocess
import threading
import time
import winsound
from logging.handlers import RotatingFileHandler
from pathlib import Path

import pyperclip
from pynput import keyboard

# ── Paths ──────────────────────────────────────────────────────────────────────
HERE         = Path(__file__).parent

def _find_claude_exe() -> Path:
    """Auto-detect claude.exe from Claude Code installation."""
    base = Path.home() / "AppData" / "Local" / "Claude-Data"
    if base.exists():
        for exe in base.rglob("claude.exe"):
            return exe
    return Path("claude")  # fallback: assume it's on PATH

CLAUDE_EXE   = _find_claude_exe()
HISTORY_FILE = HERE / ".ctf_history.json"
LOG_FILE     = HERE / "ctf_listener.log"
PID_FILE     = HERE / "ctf_listener.pid"

MAX_HISTORY  = 6
IDLE_RESET_S = 10
NO_WINDOW    = 0x08000000

SYSTEM = """You are a helpful assistant for security students working on authorized practice labs (Hack The Box, TryHackMe, PicoCTF).
Help with tool usage, concepts, and step-by-step guidance.
Give exact commands with flags and explain the reasoning.
Keep answers concise."""

# ── Logging (auto-rotates 500 KB × 3 files) ───────────────────────────────────
_logger = logging.getLogger("ctf")
_log_handler = RotatingFileHandler(
    LOG_FILE, maxBytes=500_000, backupCount=2, encoding="utf-8"
)
_log_handler.setFormatter(logging.Formatter("%(asctime)s  %(message)s", "%Y-%m-%d %H:%M:%S"))
_logger.addHandler(_log_handler)
_logger.setLevel(logging.INFO)

def log(msg: str):
    try:
        _logger.info(msg)
    except Exception:
        pass


# ── Shared state ───────────────────────────────────────────────────────────────
_ctx_lock         = threading.Lock()
_ctx_text         = ""   # last text user Ctrl+C/X'd

_last_answer_lock = threading.Lock()
_last_answer      = ""   # most recent Claude answer

_processing       = threading.Lock()

_keyboard_monitor = None  # set in __main__, used for buffer fallback context


def update_context(text: str):
    """Store text the user copied/cut as context — never store a trigger."""
    global _ctx_text
    if not text or extract_question(text) is not None:
        return
    with _ctx_lock:
        _ctx_text = text[:2000]

def get_context() -> str:
    with _ctx_lock:
        return _ctx_text

def set_last_answer(text: str):
    global _last_answer
    with _last_answer_lock:
        _last_answer = text

def get_last_answer() -> str:
    with _last_answer_lock:
        return _last_answer


# ── Audio signals ──────────────────────────────────────────────────────────────
def beep_thinking():
    try:
        winsound.Beep(800, 150); time.sleep(0.1); winsound.Beep(800, 150)
    except Exception:
        pass

def beep_done():
    try:
        winsound.Beep(600, 100); winsound.Beep(900, 100); winsound.Beep(1200, 200)
    except Exception:
        pass

def beep_busy():
    """Low long beep = already processing, please wait."""
    try:
        winsound.Beep(300, 600)
    except Exception:
        pass

def beep_error():
    """Two low beeps = something went wrong."""
    try:
        winsound.Beep(400, 200); time.sleep(0.05); winsound.Beep(400, 200)
    except Exception:
        pass


# ── Clipboard helpers (pyperclip — no subprocess) ─────────────────────────────
def get_clipboard() -> str:
    try:
        return pyperclip.paste() or ""
    except Exception:
        return ""

def set_clipboard(text: str):
    try:
        pyperclip.copy(text)
    except Exception:
        pass


# ── Markdown stripper ──────────────────────────────────────────────────────────
def strip_markdown(text: str) -> str:
    """Remove markdown formatting so pasted text is clean in terminals."""
    # code fences — keep content, drop fence lines
    text = re.sub(r'```[a-zA-Z]*\n?', '', text)
    text = re.sub(r'```', '', text)
    # inline code backticks
    text = re.sub(r'`([^`]+)`', r'\1', text)
    # bold / italic
    text = re.sub(r'\*{1,3}(.*?)\*{1,3}', r'\1', text, flags=re.DOTALL)
    text = re.sub(r'_{1,3}(.*?)_{1,3}', r'\1', text, flags=re.DOTALL)
    # headers
    text = re.sub(r'^#{1,6}\s+', '', text, flags=re.MULTILINE)
    # list bullets
    text = re.sub(r'^\s*[-*+]\s+', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\d+\.\s+', '', text, flags=re.MULTILINE)
    # collapse 3+ blank lines → 1
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


# ── Trigger parser ─────────────────────────────────────────────────────────────
def extract_question(text: str):
    """
    Parse 'claude [question] claude' and return a dict, or None.

    Returned dict keys:
      "q"    -- the question string, or a command token (see below)
      "mode" -- "normal" | "short" | "long" | "plain" | "cmd"

    Special command tokens (mode="cmd"):
      "__forget__"  -- clear history
      "__status__"  -- paste status
      "__last__"    -- re-paste last answer
    """
    low = text.strip().lower()
    if not low.startswith("claude "):
        return None
    end = low.rfind(" claude")
    start = len("claude ")
    if end <= start:
        return None
    q_raw = text.strip()[start:end].strip()
    q_low = q_raw.lower()

    if not q_raw:
        return None

    # special commands
    if q_low == "forget":
        return {"q": "__forget__", "mode": "cmd"}
    if q_low == "status":
        return {"q": "__status__", "mode": "cmd"}
    if q_low == "last":
        return {"q": "__last__", "mode": "cmd"}

    # mode prefixes
    if q_low.startswith("short: "):
        return {"q": q_raw[7:].strip(), "mode": "short"}
    if q_low.startswith("long: "):
        return {"q": q_raw[6:].strip(), "mode": "long"}
    if q_low.startswith("plain: "):
        return {"q": q_raw[7:].strip(), "mode": "plain"}

    return {"q": q_raw, "mode": "normal"}


# ── Claude call ────────────────────────────────────────────────────────────────
def load_history() -> list:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []

def save_history(history: list):
    try:
        tmp = HISTORY_FILE.with_suffix(".tmp")
        tmp.write_text(
            json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        tmp.replace(HISTORY_FILE)
    except Exception:
        pass


def ask_claude(question: str, context: str, mode: str = "normal") -> str:
    history = load_history()

    user_msg = question
    if context:
        user_msg = (
            f"[Context — text the user had selected/copied or recently typed]:\n"
            f"```\n{context}\n```\n\nQuestion: {question}"
        )

    history.append({"role": "user", "content": user_msg})
    if len(history) > MAX_HISTORY:
        history = history[-MAX_HISTORY:]

    parts = []
    for msg in history:
        label = "User" if msg["role"] == "user" else "Assistant"
        parts.append(f"[{label}]: {msg['content']}")
    parts.append("[Assistant]:")
    prompt = "\n\n".join(parts)

    # mode-specific system prompt addendum
    sys_prompt = SYSTEM
    if mode == "short":
        sys_prompt += "\n\nCRITICAL: Answer in AT MOST 3 lines of text. No bullet lists. No headers. Plain sentences only."
    elif mode == "long":
        sys_prompt += "\n\nIMPORTANT: Give a thorough, detailed explanation with examples and reasoning."
    elif mode == "plain":
        sys_prompt += "\n\nIMPORTANT: Answer in plain text only. No markdown, no asterisks, no backticks, no headers."

    try:
        r = subprocess.run(
            [str(CLAUDE_EXE), "--print", "--model", "claude-sonnet-4-6",
             "--append-system-prompt", sys_prompt, prompt],
            capture_output=True, text=True, timeout=180,
            encoding="utf-8", errors="replace",
            creationflags=NO_WINDOW
        )
        answer = r.stdout.strip()
        if not answer:
            answer = r.stderr.strip() or "(no response)"
        history.append({"role": "assistant", "content": answer})
        save_history(history)
        return answer
    except subprocess.TimeoutExpired:
        return "Error: Timeout (>180s)."
    except Exception as e:
        return f"Error: {e}"


# ── Question handler ───────────────────────────────────────────────────────────
def handle_question(parsed: dict, source: str = "?", lock_held: bool = False):
    """Dispatch a parsed question dict to Claude or handle special commands.
    Special commands (forget/status/last) bypass the processing lock entirely.
    lock_held=True when clipboard_monitor pre-acquired _processing.
    """
    q    = parsed["q"]
    mode = parsed["mode"]

    # ── special commands: always instant, never blocked ────────────────────
    if mode == "cmd":
        if q == "__forget__":
            save_history([])
            set_clipboard("History cleared.")
            log("History cleared by user.")
            beep_done()
        elif q == "__status__":
            hist_len    = len(load_history())
            ctx_preview = get_context()[:60].replace("\n", " ")
            msg = (
                f"CTF Listener running. PID {os.getpid()}. "
                f"History: {hist_len} turns. "
                f'Context: "{ctx_preview}"'
            )
            set_clipboard(msg)
            log(f"Status: {msg}")
            beep_done()
        elif q == "__last__":
            last = get_last_answer()
            set_clipboard(last if last else "No previous answer.")
            log("Re-pasted last answer.")
            beep_done()
        if lock_held:
            _processing.release()
        return

    # ── normal question — needs lock ───────────────────────────────────────
    if not lock_held and not _processing.acquire(blocking=False):
        beep_busy()
        log(f"Q [{source}] DROPPED (busy): {q}")
        return

    try:  # _processing is held here (either pre-acquired or just acquired above)
        if source == "keyboard":
            set_clipboard("Claude is thinking...")

        # build context: clipboard context first, keyboard buffer as fallback
        context = get_context()
        if not context and _keyboard_monitor is not None:
            context = _keyboard_monitor.get_recent_buffer()

        log(
            f"Q [{source}|{mode}]: {q}"
            + (f"  (ctx: {len(context)} chars)" if context else "")
        )
        beep_thinking()

        answer = ask_claude(q, context, mode)

        # retry once on empty/error response
        if not answer or answer.startswith("Error:") or answer == "(no response)":
            log(f"Retrying after bad response: {answer[:60]}")
            time.sleep(2)
            answer = ask_claude(q, context, mode)

        # plain mode strips any leftover markdown even if the model added some
        if mode == "plain":
            answer = strip_markdown(answer)

        log(f"A [{mode}]: {answer[:120]}...")
        set_last_answer(answer)
        set_clipboard(answer)
        beep_done()

    finally:
        _processing.release()


# ── Clipboard monitor (works from VM via shared clipboard) ────────────────────
def clipboard_monitor():
    """Poll clipboard every 0.5s.
    Non-trigger content → stored as context.
    Trigger content     → fires a question.
    """
    last_clip = ""
    while True:
        time.sleep(0.5)
        try:
            clip = get_clipboard()
        except Exception:
            continue
        if not clip or clip == last_clip:
            continue
        last_clip = clip

        parsed = extract_question(clip)
        if parsed:
            if _processing.locked():
                # already busy — beep once and suppress repeat fires for same clip
                last_clip = clip
                beep_busy()
                log(f"Trigger DROPPED (busy): {parsed['q'][:40]}")
            else:
                last_clip = "__processing__"
                set_clipboard("Claude is thinking...")
                threading.Thread(
                    target=handle_question,
                    args=(parsed, "clipboard", True),  # lock_held=True
                    daemon=True
                ).start()
        else:
            update_context(clip)


# ── Keyboard monitor (host PC typing + Ctrl+C/X tracking) ────────────────────
class KeyboardMonitor:
    def __init__(self):
        self.buffer     = ""
        self.lock       = threading.Lock()
        self.last_key_t = time.time()
        self._ctrl_held = False

    def get_recent_buffer(self) -> str:
        """Return last 200 chars of typed text as fallback context."""
        with self.lock:
            return self.buffer[-200:].strip()

    def _idle_reset_worker(self):
        while True:
            time.sleep(2)
            with self.lock:
                if self.buffer and (time.time() - self.last_key_t) > IDLE_RESET_S:
                    self.buffer = ""

    def _capture_copy(self):
        """Wait for OS clipboard update then store as context."""
        time.sleep(0.15)
        text = get_clipboard()
        update_context(text)
        if text:
            log(f"Ctx captured ({len(text)} chars): {text[:60].replace(chr(10), ' ')}...")

    def on_press(self, key):
        with self.lock:
            self.last_key_t = time.time()

            # track Ctrl held state
            if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
                self._ctrl_held = True
                return

            # Ctrl+C / Ctrl+X → capture clipboard context after delay
            if self._ctrl_held:
                try:
                    ch = key.char.lower() if hasattr(key, "char") and key.char else None
                except AttributeError:
                    ch = None
                if ch in ("c", "x"):
                    threading.Thread(target=self._capture_copy, daemon=True).start()
                return  # don't add ctrl-combos to text buffer

            try:
                if key == keyboard.Key.enter:
                    line = self.buffer.strip()
                    self.buffer = ""
                    parsed = extract_question(line)
                    if parsed:
                        threading.Thread(
                            target=handle_question,
                            args=(parsed, "keyboard"),
                            daemon=True
                        ).start()

                elif key == keyboard.Key.backspace:
                    self.buffer = self.buffer[:-1]
                elif key == keyboard.Key.space:
                    self.buffer += " "
                elif key == keyboard.Key.tab:
                    self.buffer += "\t"
                elif key == keyboard.Key.esc:
                    self.buffer = ""
                elif hasattr(key, "char") and key.char:
                    self.buffer += key.char

                if len(self.buffer) > 1000:
                    self.buffer = self.buffer[-1000:]

            except Exception as e:
                log(f"Key handler error: {e}")

    def on_release(self, key):
        if key in (keyboard.Key.ctrl_l, keyboard.Key.ctrl_r):
            with self.lock:
                self._ctrl_held = False

    def start(self):
        threading.Thread(target=self._idle_reset_worker, daemon=True).start()
        with keyboard.Listener(on_press=self.on_press, on_release=self.on_release) as listener:
            listener.join()


# ── Entry point ────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    PID_FILE.write_text(str(os.getpid()))
    log(f"CTF Listener started (PID {os.getpid()})")

    try:
        _keyboard_monitor = KeyboardMonitor()
        threading.Thread(target=clipboard_monitor, daemon=True).start()
        _keyboard_monitor.start()   # blocks until listener exits
    finally:
        try:
            PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        log("CTF Listener stopped")
