"""
start_ctf_bg.pyw — double-click this to start the CTF assistant with NO console window.
The .pyw extension makes Windows run it with pythonw.exe (silent background process).

No API key needed — uses your existing Claude Pro plan via claude.exe.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
script = HERE / "ctf_assistant.py"

PYTHON312 = Path(r"C:\Users\lenovo\AppData\Local\Programs\Python\Python312")
pythonw = PYTHON312 / "pythonw.exe"
if not pythonw.exists():
    pythonw = Path(sys.executable).parent / "pythonw.exe"
if not pythonw.exists():
    pythonw = sys.executable

subprocess.Popen(
    [str(pythonw), str(script)],
    cwd=str(HERE),
    creationflags=0x00000008,  # DETACHED_PROCESS — survives when parent exits
)
