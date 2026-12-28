"""
ctf.py -- CLI CTF assistant powered by Claude Pro (no API key needed).

Usage:
  py ctf.py              # interactive loop -- clipboard auto-read as context
  py ctf.py "question"   # one-shot question with clipboard as context
  py ctf.py -c           # clear conversation history and start fresh

Workflow:
  1. Copy any output (nmap, curl, page source, encoded text) to clipboard
  2. Run: py ctf.py
  3. Type your question -- Claude sees both your question AND clipboard content
"""

import json
import subprocess
import sys
import textwrap
from pathlib import Path

# Force UTF-8 output on Windows
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

def _find_claude_exe() -> Path:
    base = Path.home() / "AppData" / "Local" / "Claude-Data"
    if base.exists():
        for exe in base.rglob("claude.exe"):
            return exe
    return Path("claude")

CLAUDE_EXE = _find_claude_exe()
HISTORY_FILE = Path(__file__).parent / ".ctf_history.json"

SYSTEM = """You are an expert CTF security analyst helping solve Hack The Box, TryHackMe, PicoCTF challenges.
Topics: enumeration, web exploitation (SQLi/XSS/LFI/SSRF/JWT), privilege escalation (Linux/Windows),
reverse engineering, pwn, cryptography, forensics, steganography, OSINT.
Give exact tool commands with flags. Explain WHY each technique works.
Be concise in CLI context -- lead with the most important action."""


def get_clipboard() -> str:
    """Read Windows clipboard via PowerShell."""
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", "Get-Clipboard"],
            capture_output=True, text=True, timeout=5
        )
        return r.stdout.strip()
    except Exception:
        return ""


def load_history() -> list:
    if HISTORY_FILE.exists():
        try:
            return json.loads(HISTORY_FILE.read_text(encoding="utf-8"))
        except Exception:
            return []
    return []


def save_history(history: list):
    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=2), encoding="utf-8")


def ask_claude(question: str, context: str, history: list) -> str:
    user_msg = question
    if context:
        user_msg = f"[Clipboard/context]:\n```\n{context}\n```\n\nQuestion: {question}"

    history.append({"role": "user", "content": user_msg})

    parts = []
    for msg in history:
        label = "User" if msg["role"] == "user" else "Assistant"
        parts.append(f"[{label}]: {msg['content']}")
    parts.append("[Assistant]:")
    prompt = "\n\n".join(parts)

    try:
        r = subprocess.run(
            [str(CLAUDE_EXE), "--print", "--append-system-prompt", SYSTEM, prompt],
            capture_output=True, text=True, timeout=180,
            encoding="utf-8", errors="replace"
        )
        answer = r.stdout.strip()
        if not answer:
            answer = r.stderr.strip() or "(no response)"
        history.append({"role": "assistant", "content": answer})
        save_history(history)
        return answer
    except subprocess.TimeoutExpired:
        history.pop()
        return "Timeout (>180s)."
    except Exception as e:
        history.pop()
        return f"Error: {e}"


def print_answer(text: str):
    """Print Claude's answer with ASCII-safe terminal formatting."""
    width = 100
    print()
    print("=" * width)
    in_code = False
    for line in text.splitlines():
        if line.startswith("```"):
            in_code = not in_code
            print("-" * 40)
            continue
        if in_code:
            print(f"  {line}")
        elif line.startswith("## "):
            print(f"\n\033[1;34m{line[3:]}\033[0m")
        elif line.startswith("# "):
            print(f"\n\033[1;34m{line[2:]}\033[0m")
        elif line.startswith("- ") or line.startswith("* "):
            print(f"  * {line[2:]}")
        else:
            if len(line) > width:
                for wrapped in textwrap.wrap(line, width):
                    print(wrapped)
            else:
                print(line)
    print("=" * width)
    print()


def main():
    if not CLAUDE_EXE.exists():
        print(f"Error: claude.exe not found at {CLAUDE_EXE}")
        sys.exit(1)

    args = sys.argv[1:]

    if args and args[0] in ("-c", "--clear"):
        HISTORY_FILE.unlink(missing_ok=True)
        print("History cleared.")
        if len(args) == 1:
            return
        args = args[1:]

    history = load_history()
    turn = len([m for m in history if m["role"] == "user"])

    # One-shot mode
    if args:
        question = " ".join(args)
        ctx = get_clipboard()
        if ctx:
            print(f"[clipboard: {len(ctx)} chars]")
        print("Asking Claude...")
        answer = ask_claude(question, ctx, history)
        print_answer(answer)
        return

    # Interactive loop
    print(f"\033[1;32m[CTF Assistant]\033[0m  (claude.exe | Pro plan | history: {turn} turns)")
    print("Commands: 'clear' = new session | 'clip' = show clipboard | Ctrl-C = quit")
    print()

    while True:
        ctx = get_clipboard()
        ctx_preview = ""
        if ctx:
            first_line = ctx.splitlines()[0][:60]
            ctx_preview = f" [clip: {first_line}...]" if len(ctx) > 60 else f" [clip: {first_line}]"

        try:
            question = input(f"\033[1;32m>\033[0m{ctx_preview} ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nBye.")
            break

        if not question:
            continue
        if question.lower() == "clear":
            HISTORY_FILE.unlink(missing_ok=True)
            history.clear()
            print("History cleared.\n")
            continue
        if question.lower() == "clip":
            print(f"{ctx or '(clipboard empty)'}\n")
            continue

        ctx = get_clipboard()
        print("Asking Claude...")
        answer = ask_claude(question, ctx, history)
        print_answer(answer)


if __name__ == "__main__":
    main()
