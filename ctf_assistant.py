"""
CTF Assistant — powered by Claude Code (Pro plan, no API key needed).
Uses the already-authenticated claude.exe from your Claude Code installation.

Runs a local web server at http://localhost:7337
Start silently: double-click start_ctf_bg.pyw
Stop:           run stop_ctf.ps1
"""

import html as html_mod
import json
import logging
import subprocess
import sys
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

PORT = 7337
LOG_FILE = Path(__file__).parent / "ctf_assistant.log"

def _find_claude_exe() -> Path:
    base = Path.home() / "AppData" / "Local" / "Claude-Data"
    if base.exists():
        for exe in base.rglob("claude.exe"):
            return exe
    return Path("claude")

CLAUDE_EXE = _find_claude_exe()

CTF_SYSTEM_PROMPT = """You are an expert CTF (Capture The Flag) security analyst.
Help the user solve challenges on Hack The Box, TryHackMe, PicoCTF, and similar platforms.
Topics: enumeration, web exploitation (SQLi/XSS/LFI/SSRF/JWT), privilege escalation (Linux/Windows),
reverse engineering, binary exploitation (pwn), cryptography, forensics, steganography, OSINT.
Suggest tools (nmap, gobuster, ffuf, burp, pwndbg, ghidra, john, hashcat, etc.) with exact flags.
Always explain WHY a technique works — this is an educational lab environment.
Format code/commands in code blocks with the language tag."""

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("ctf")

# In-memory conversation history: list of {"role": "user"|"assistant", "content": "..."}
conversation_history: list[dict] = []


def ask_claude(question: str, context: str = "") -> str:
    """Call claude.exe --print with full conversation history for multi-turn context."""
    if not CLAUDE_EXE.exists():
        return f"Error: claude.exe not found at {CLAUDE_EXE}"

    user_message = question
    if context.strip():
        user_message = f"Tool output / context:\n```\n{context}\n```\n\nQuestion: {question}"

    conversation_history.append({"role": "user", "content": user_message})

    # Build a single prompt that includes the full conversation
    prompt_parts = []
    for msg in conversation_history:
        role_label = "User" if msg["role"] == "user" else "Assistant"
        prompt_parts.append(f"[{role_label}]: {msg['content']}")
    prompt_parts.append("[Assistant]:")
    full_prompt = "\n\n".join(prompt_parts)

    try:
        result = subprocess.run(
            [
                str(CLAUDE_EXE),
                "--print",
                "--append-system-prompt", CTF_SYSTEM_PROMPT,
                full_prompt,
            ],
            capture_output=True,
            text=True,
            timeout=180,
            encoding="utf-8",
            errors="replace",
        )
        output = result.stdout.strip()
        if not output and result.stderr:
            err = result.stderr.strip()
            conversation_history.pop()  # remove the failed user message
            return f"Error from claude: {err}"
        answer = output or "(No response)"
        conversation_history.append({"role": "assistant", "content": answer})
        return answer
    except subprocess.TimeoutExpired:
        conversation_history.pop()
        return "Timeout: Claude took too long to respond (>180s)."
    except Exception as exc:
        conversation_history.pop()
        log.error("subprocess error: %s", exc)
        return f"Error running claude: {exc}"


HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>CTF Assistant</title>
<script src="https://cdnjs.cloudflare.com/ajax/libs/marked/9.1.6/marked.min.js"></script>
<style>
  *{box-sizing:border-box;margin:0;padding:0;}
  body{font-family:'Cascadia Code',Consolas,monospace;background:#0d1117;color:#c9d1d9;
       display:flex;flex-direction:column;height:100vh;overflow:hidden;}
  #header{padding:14px 20px 10px;border-bottom:1px solid #21262d;flex-shrink:0;}
  #header h1{color:#58a6ff;font-size:18px;display:inline;}
  #header .sub{color:#8b949e;font-size:12px;margin-left:12px;}
  #history{flex:1;overflow-y:auto;padding:16px 20px;display:flex;flex-direction:column;gap:14px;}
  .msg{max-width:860px;width:100%;}
  .msg.user{align-self:flex-end;}
  .msg.assistant{align-self:flex-start;}
  .bubble{padding:12px 16px;border-radius:10px;font-size:14px;line-height:1.6;word-break:break-word;}
  .user .bubble{background:#1f4287;color:#e6edf3;border-bottom-right-radius:3px;}
  .assistant .bubble{background:#161b22;border:1px solid #30363d;border-bottom-left-radius:3px;}
  .assistant .bubble pre{background:#0d1117;border:1px solid #30363d;border-radius:6px;
      padding:12px;overflow-x:auto;margin:10px 0;}
  .assistant .bubble code{font-family:'Cascadia Code',Consolas,monospace;font-size:13px;}
  .assistant .bubble :not(pre)>code{background:#21262d;padding:2px 5px;border-radius:4px;}
  .assistant .bubble h1,.assistant .bubble h2,.assistant .bubble h3{
      color:#58a6ff;margin:14px 0 6px;}
  .assistant .bubble ul,.assistant .bubble ol{padding-left:20px;margin:6px 0;}
  .assistant .bubble p{margin:6px 0;}
  .assistant .bubble a{color:#58a6ff;}
  .ctx-block{background:#0d1117;border:1px solid #30363d;border-radius:6px;
      padding:8px 12px;font-size:12px;color:#8b949e;margin-top:6px;white-space:pre-wrap;
      max-height:80px;overflow:hidden;cursor:pointer;}
  .ctx-block.expanded{max-height:300px;overflow-y:auto;}
  #input-area{padding:14px 20px;border-top:1px solid #21262d;flex-shrink:0;}
  #ctx-row{display:flex;gap:8px;margin-bottom:8px;align-items:flex-start;}
  #ctx{flex:1;background:#161b22;color:#c9d1d9;border:1px solid #30363d;border-radius:6px;
       padding:8px;font-size:12px;font-family:inherit;resize:none;height:56px;}
  #ctx::placeholder{color:#484f58;}
  #q-row{display:flex;gap:8px;}
  #q{flex:1;background:#161b22;color:#c9d1d9;border:1px solid #30363d;border-radius:6px;
      padding:10px 14px;font-size:14px;font-family:inherit;resize:none;height:44px;
      overflow:hidden;}
  #q::placeholder{color:#484f58;}
  #send{background:#238636;color:#fff;border:none;padding:10px 22px;border-radius:6px;
        cursor:pointer;font-size:14px;white-space:nowrap;align-self:flex-end;}
  #send:hover{background:#2ea043;}
  #send:disabled{background:#21262d;color:#484f58;cursor:default;}
  #status{color:#8b949e;font-size:12px;margin-top:6px;height:16px;}
  #clear-btn{background:none;border:1px solid #30363d;color:#8b949e;padding:4px 10px;
              border-radius:6px;cursor:pointer;font-size:12px;margin-left:8px;}
  #clear-btn:hover{color:#c9d1d9;border-color:#8b949e;}
  .spinner{display:inline-block;width:12px;height:12px;border:2px solid #30363d;
            border-top-color:#58a6ff;border-radius:50%;animation:spin .7s linear infinite;
            margin-right:6px;vertical-align:middle;}
  @keyframes spin{to{transform:rotate(360deg)}}
  ::-webkit-scrollbar{width:6px;}
  ::-webkit-scrollbar-track{background:#0d1117;}
  ::-webkit-scrollbar-thumb{background:#30363d;border-radius:3px;}
</style>
</head>
<body>
<div id="header">
  <h1>🏴 CTF Assistant</h1>
  <span class="sub">Claude Pro · no API key · <a href="/health" style="color:#58a6ff">status</a></span>
  <button id="clear-btn" onclick="clearHistory()">Clear chat</button>
</div>

<div id="history"></div>

<div id="input-area">
  <div id="ctx-row">
    <textarea id="ctx" placeholder="Paste tool output / context here (nmap, gobuster, page source, encoded data…)"></textarea>
  </div>
  <div id="q-row">
    <textarea id="q" placeholder="Ask a CTF question…" onkeydown="handleKey(event)"></textarea>
    <button id="send" onclick="sendMsg()">Ask</button>
  </div>
  <div id="status"></div>
</div>

<script>
marked.setOptions({breaks: true, gfm: true});

const historyEl = document.getElementById('history');
const qEl = document.getElementById('q');
const ctxEl = document.getElementById('ctx');
const sendBtn = document.getElementById('send');
const statusEl = document.getElementById('status');

function handleKey(e) {
  if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); sendMsg(); }
}

function appendMsg(role, content, context) {
  const wrap = document.createElement('div');
  wrap.className = 'msg ' + role;
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  if (role === 'assistant') {
    bubble.innerHTML = marked.parse(content);
  } else {
    bubble.textContent = content;
    if (context && context.trim()) {
      const ctxDiv = document.createElement('div');
      ctxDiv.className = 'ctx-block';
      ctxDiv.textContent = context.trim();
      ctxDiv.title = 'Click to expand';
      ctxDiv.onclick = () => ctxDiv.classList.toggle('expanded');
      bubble.appendChild(ctxDiv);
    }
  }
  wrap.appendChild(bubble);
  historyEl.appendChild(wrap);
  historyEl.scrollTop = historyEl.scrollHeight;
}

function appendThinking() {
  const wrap = document.createElement('div');
  wrap.className = 'msg assistant';
  wrap.id = 'thinking';
  const bubble = document.createElement('div');
  bubble.className = 'bubble';
  bubble.innerHTML = '<span class="spinner"></span>Claude is thinking…';
  wrap.appendChild(bubble);
  historyEl.appendChild(wrap);
  historyEl.scrollTop = historyEl.scrollHeight;
}

async function sendMsg() {
  const q = qEl.value.trim();
  const ctx = ctxEl.value.trim();
  if (!q) return;

  appendMsg('user', q, ctx);
  qEl.value = '';
  ctxEl.value = '';
  sendBtn.disabled = true;
  statusEl.innerHTML = '<span class="spinner"></span>Waiting for Claude…';
  appendThinking();

  try {
    const r = await fetch('/ask', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({question: q, context: ctx})
    });
    const data = await r.json();
    document.getElementById('thinking')?.remove();
    appendMsg('assistant', data.answer || data.error || '(empty response)');
    statusEl.textContent = '';
  } catch(err) {
    document.getElementById('thinking')?.remove();
    appendMsg('assistant', 'Request failed: ' + err);
    statusEl.textContent = '';
  }
  sendBtn.disabled = false;
  qEl.focus();
}

async function clearHistory() {
  await fetch('/clear', {method: 'POST'});
  historyEl.innerHTML = '';
  statusEl.textContent = 'Chat cleared.';
  setTimeout(() => statusEl.textContent = '', 2000);
}

// Welcome message
appendMsg('assistant', `## Ready to help with CTFs!

**What I can do:**
- Enumerate and attack web apps (SQLi, LFI, SSRF, XSS, JWT…)
- Guide Linux/Windows privilege escalation
- Help with crypto, forensics, steganography, OSINT
- Suggest exact tool commands (nmap, ffuf, gobuster, burp, john, hashcat…)

**Tips:**
- Paste **nmap/gobuster output** in the context box for targeted advice
- I remember previous messages — ask follow-up questions naturally
- Ask "what next?" after sharing findings and I'll guide you`);

qEl.focus();
</script>
</body>
</html>"""


class CTFHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        log.info(fmt, *args)

    def _html(self, body: str, code: int = 200):
        b = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _json(self, data: dict, code: int = 200):
        b = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path in ("/", ""):
            self._html(HTML)
        elif p.path == "/health":
            self._json({"status": "ok", "history_turns": len(conversation_history), "port": PORT})
        else:
            self._html("<h1>404</h1>", 404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        ct = self.headers.get("Content-Type", "")

        if self.path == "/clear":
            conversation_history.clear()
            self._json({"status": "cleared"})
            return

        if self.path != "/ask":
            self._html("<h1>404</h1>", 404)
            return

        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            self._json({"error": "Invalid JSON"}, 400)
            return

        question = data.get("question", "").strip()
        context = data.get("context", "").strip()

        if not question:
            self._json({"error": "Empty question"}, 400)
            return

        log.info("POST /ask  q=%s", question[:80])
        answer = ask_claude(question, context)
        self._json({"answer": answer})


if __name__ == "__main__":
    if not CLAUDE_EXE.exists():
        log.error("claude.exe not found at: %s", CLAUDE_EXE)
        sys.exit(1)

    server = HTTPServer(("127.0.0.1", PORT), CTFHandler)
    log.info("CTF Assistant running → http://localhost:%d", PORT)
    log.info("Log: %s", LOG_FILE)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopped.")
        server.server_close()
