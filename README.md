# CTF Listener

Background keyboard and clipboard monitor that sends questions to Claude and returns answers to clipboard.

## How to Use

### Start
Double-click `start_ctf_listener.pyw` (runs silently in background)

### Ask a Question
**Method 1 (works from VM/browser):**
1. Type: `claude [your question] claude`
2. Select the text and press `Ctrl+C`
3. Wait for beep → answer is in clipboard → `Ctrl+V`

**Method 2 (typing on host PC):**
1. Type: `claude [your question] claude`
2. Press `Enter`
3. Wait for beep → answer is in clipboard → `Ctrl+V`

### Mode Prefixes
- `claude short: [question] claude` — 2-3 line answer
- `claude long: [question] claude` — detailed explanation
- `claude plain: [question] claude` — no markdown

### Special Commands
- `claude forget claude` — clear conversation history
- `claude status claude` — show PID and stats
- `claude last claude` — re-paste previous answer

### Stop
Run `stop_ctf_listener.ps1`

## Requirements
- Python 3.x
- `pip install pynput pyperclip`
- Claude Code CLI installed
