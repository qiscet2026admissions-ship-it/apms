"""Turns Office files into PDFs with LibreOffice, one at a time. Runs as the APMS-Preview service (setup.ps1).

    python converter.py <exchange folder> <soffice.exe>

It uses only the standard library, because it runs on the Python inside LibreOffice, and knows nothing of APMS: the
files it opens come from students, so its Windows account can reach the exchange folder and nothing else.
"""

import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes
from pathlib import Path

SECONDS = 90
MEMORY = 2 * 1024 * 1024 * 1024
MAX_OUTPUT = 100 * 1024 * 1024

# Macros never run and documents never fetch linked content.
SETTINGS = """<?xml version="1.0" encoding="UTF-8"?>
<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema"
 xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="DisableMacrosExecution"
 oor:op="fuse"><value>true</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel"
 oor:op="fuse"><value>3</value></prop></item>
<item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="BlockUntrustedRefererLinks"
 oor:op="fuse"><value>true</value></prop></item>
</oor:items>
"""


def limit_memory():
    """Put this process in a Windows job. LibreOffice's processes are born into it and share the limit."""

    class Basic(ctypes.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        ]

    class Extended(ctypes.Structure):
        _fields_ = [
            ("Basic", Basic),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        ]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    limits = Extended()
    limits.Basic.LimitFlags = 0x200 | 0x2000  # JOB_MEMORY, KILL_ON_JOB_CLOSE
    limits.JobMemoryLimit = MEMORY
    job = kernel.CreateJobObjectW(None, None)
    if (
        not job
        or not kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        or not kernel.AssignProcessToJobObject(job, kernel.GetCurrentProcess())
    ):
        raise ctypes.WinError(ctypes.get_last_error())
    return job  # held open: closing it ends the job


class Converter:
    def __init__(self, exchange, soffice, seconds=SECONDS):
        self.inbox, self.work, self.outbox = (Path(exchange) / name for name in ("inbox", "work", "outbox"))
        self.soffice, self.seconds = soffice, seconds

    def start(self):
        """Drop what an earlier run was in the middle of; the next opening of that file queues it again."""
        for left in self.work.iterdir():
            shutil.rmtree(left) if left.is_dir() else left.unlink()
        self.beat()

    def beat(self):
        (self.outbox / "alive").touch()

    def run_once(self):
        """Convert the file that has waited longest; False when none is waiting."""
        self.beat()
        waiting = [path for path in self.inbox.iterdir() if path.suffix != ".part"]
        if not waiting:
            return False
        source = min(waiting, key=lambda path: path.stat().st_mtime)
        name = source.name
        held = self.work / name
        os.replace(source, held)
        room = self.work / "room"
        room.mkdir()
        try:
            made, error = self.convert(held, room)
            if made:
                os.replace(made, self.outbox / f"{name}.pdf")
            else:
                (self.outbox / f"{name}.error").write_text(error, encoding="ascii")
        finally:  # the answer is out before the work goes: APMS looks for them in the other order
            shutil.rmtree(room, ignore_errors=True)
            held.unlink(missing_ok=True)
        return True

    def convert(self, source, room):
        """(path of the PDF, "") or (None, "failed" | "timeout")."""
        profile, out = room / "profile", room / "out"
        (profile / "user").mkdir(parents=True)
        (profile / "user" / "registrymodifications.xcu").write_text(SETTINGS, encoding="utf-8")
        out.mkdir()
        command = [
            self.soffice,
            f"-env:UserInstallation={profile.resolve().as_uri()}",
            "--headless",
            "--norestore",
            "--nologo",
            "--nodefault",
            "--convert-to",
            "pdf",
            "--outdir",
            str(out),
            str(source),
        ]
        process = subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        deadline = time.monotonic() + self.seconds
        while process.poll() is None:
            if time.monotonic() > deadline:
                # soffice.exe starts soffice.bin, so the whole family has to go.
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], capture_output=True)
                process.wait()
                return None, "timeout"
            self.beat()
            time.sleep(0.5)
        made = next(out.glob("*.pdf"), None)
        if made is None or made.stat().st_size > MAX_OUTPUT:
            return None, "failed"
        return made, ""


def main():
    exchange, soffice = sys.argv[1:]
    job = limit_memory()  # noqa: F841 - the handle must outlive the loop
    converter = Converter(exchange, soffice)
    converter.start()
    while True:
        if not converter.run_once():
            time.sleep(0.5)


if __name__ == "__main__":
    main()
