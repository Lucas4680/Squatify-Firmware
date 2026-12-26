"""Being on time, although Windows would rather save power."""

import ctypes
import gc
import logging
import sys
from ctypes import wintypes

log = logging.getLogger("punctual")

_kernel = ctypes.WinDLL("kernel32", use_last_error=True)
_kernel.GetCurrentProcess.restype = wintypes.HANDLE
_kernel.GetCurrentThread.restype = wintypes.HANDLE
_kernel.SetThreadPriority.argtypes = (wintypes.HANDLE, ctypes.c_int)
_kernel.SetPriorityClass.argtypes = (wintypes.HANDLE, wintypes.DWORD)
_kernel.SetProcessInformation.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)


class _PowerThrottling(ctypes.Structure):
    _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]


def stay_punctual():
    """Windows slows programs without a visible window down and wakes them up
    late. That would make the picture lag."""
    ctypes.WinDLL("winmm").timeBeginPeriod(1)
    me = _kernel.GetCurrentProcess()
    # 1: no slowing down, 4: keep the timer precise.
    state = _PowerThrottling(1, 1 | 4, 0)
    if not _kernel.SetProcessInformation(me, 4, ctypes.byref(state), ctypes.sizeof(state)):
        log.debug("Power throttling could not be switched off")
    _kernel.SetPriorityClass(me, 0x8000)        # above normal
    # Threads of Python take turns. Make the turns short.
    sys.setswitchinterval(0.0005)


def calm_down():
    """For work that nobody waits for: everything else goes first."""
    _kernel.SetPriorityClass(_kernel.GetCurrentProcess(), 0x4000)       # below normal


def first_in_line():
    """The thread that calls this goes before others that want to run. It is
    for those that do little work, which has to happen in time."""
    _kernel.SetThreadPriority(_kernel.GetCurrentThread(), 2)


def tidy_up():
    """Python looks for unused memory now and then, and everything stands
    still while it does. Leave out what is here to stay."""
    gc.collect()
    gc.freeze()
