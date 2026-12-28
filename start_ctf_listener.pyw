"""
start_ctf_listener.pyw - Double-click to start the background keyboard listener.
No console window. Runs silently until stopped with stop_ctf_listener.ps1.
"""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
script = HERE / "ctf_listener.py"

PYTHON312 = Path(r"C:\Users\lenovo\AppData\Local\Programs\Python\Python312")
pythonw = PYTHON312 / "pythonw.exe"
if not pythonw.exists():
    pythonw = Path(sys.executable).parent / "pythonw.exe"
if not pythonw.exists():
    pythonw = Path(sys.executable)

subprocess.Popen(
    [str(pythonw), str(script)],
    cwd=str(HERE),
    creationflags=0x00000008,  # DETACHED_PROCESS
)
