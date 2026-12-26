"""Run a program on a separate, invisible Windows desktop, so no window of it can reach the user's screen.

    python hidden.py [--seconds N] program arg ...

Everything the program starts goes to that desktop too, and ends with it. Prints what the program prints.
Do not send keys or mouse input from in there, and leave the clipboard alone: the user's desktop shares it.
"""
import ctypes as c, os, shutil, subprocess, sys
from ctypes import wintypes as w

k, u = c.WinDLL("kernel32", use_last_error=True), c.WinDLL("user32", use_last_error=True)

class Startup(c.Structure):
    _fields_ = [("cb", w.DWORD), ("a", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR)] + [
        (n, w.DWORD) for n in ("x", "y", "xs", "ys", "xc", "yc", "fill", "flags")] + [
        ("show", w.WORD), ("r2", w.WORD), ("r3", c.c_void_p), ("i", w.HANDLE), ("o", w.HANDLE), ("e", w.HANDLE)]

class Process(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

class Limits(c.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("t1", c.c_int64), ("t2", c.c_int64), ("flags", w.DWORD), ("min", c.c_size_t), ("max", c.c_size_t),
        ("n", w.DWORD), ("aff", c.c_size_t), ("prio", w.DWORD), ("cls", w.DWORD), ("io", c.c_uint64 * 6),
        ("m1", c.c_size_t), ("m2", c.c_size_t), ("m3", c.c_size_t), ("m4", c.c_size_t)]

u.CreateDesktopW.restype = w.HANDLE
u.CreateDesktopW.argtypes = [w.LPCWSTR, c.c_void_p, c.c_void_p, w.DWORD, w.DWORD, c.c_void_p]
k.CreateJobObjectW.restype = k.GetStdHandle.restype = w.HANDLE
k.CreateJobObjectW.argtypes = [c.c_void_p, w.LPCWSTR]
k.SetInformationJobObject.argtypes = [w.HANDLE, c.c_int, c.c_void_p, w.DWORD]
k.AssignProcessToJobObject.argtypes = [w.HANDLE, w.HANDLE]
k.TerminateJobObject.argtypes = [w.HANDLE, w.UINT]
k.ResumeThread.argtypes = [w.HANDLE]; k.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
k.GetExitCodeProcess.argtypes = [w.HANDLE, c.c_void_p]
k.SetHandleInformation.argtypes = [w.HANDLE, w.DWORD, w.DWORD]
k.CreateProcessW.argtypes = [w.LPCWSTR, w.LPWSTR, c.c_void_p, c.c_void_p, w.BOOL, w.DWORD, c.c_void_p, w.LPCWSTR, c.c_void_p, c.c_void_p]

def must(ok):
    if not ok: raise c.WinError(c.get_last_error())
    return ok

args, seconds = sys.argv[1:], 120
if args[0] == "--seconds": seconds, args = int(args[1]), args[2:]
program = must(shutil.which(args[0]))
name = f"rt-tests-{os.getpid()}"
desktop = must(u.CreateDesktopW(name, None, None, 0, 0x10000000, None))
job = must(k.CreateJobObjectW(None, None))
must(k.SetInformationJobObject(job, 9, c.byref(Limits(flags=0x2000)), c.sizeof(Limits)))  # Ends with this program.
start = Startup(cb=c.sizeof(Startup), desktop=f"winsta0\\{name}", flags=0x100 | 1, show=0)
for field, number in (("i", -10), ("o", -11), ("e", -12)):
    handle = k.GetStdHandle(w.DWORD(number & 0xFFFFFFFF)); k.SetHandleInformation(handle, 1, 1); setattr(start, field, handle)
made = Process()
line = c.create_unicode_buffer(subprocess.list2cmdline([program, *args[1:]]))
# Suspended until it is in the job, and without a console window.
must(k.CreateProcessW(program, line, None, None, True, 0x08000000 | 4, None, None, c.byref(start), c.byref(made)))
must(k.AssignProcessToJobObject(job, made.process)); k.ResumeThread(made.thread)
late = k.WaitForSingleObject(made.process, seconds * 1000) != 0
code = w.DWORD(); k.GetExitCodeProcess(made.process, c.byref(code))
k.TerminateJobObject(job, 1)
if late: print(f"hidden.py: ended after {seconds} seconds", file=sys.stderr)
sys.exit(124 if late else code.value)
