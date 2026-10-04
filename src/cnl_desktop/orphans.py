"""Reap orphaned WebView2 processes left behind by a hard kill.

WebView2 holds an exclusive lock on its user-data folder for as long as any of
its processes live. Ending the app through Task Manager (or a crash) orphans the
msedgewebview2.exe children; the next launch then fails WebView2 init with
0x800700AA "resource is in use" and shows a permanently blank window.

This is called only for the profile this process will open, after we know
no living sibling owns that same folder. Extra windows use a different
profile, so reaping here cannot kill theirs. A process is reaped only when
its command line references our own profile directory, which keeps other
apps' WebView2 hosts untouched.
"""

from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes
from pathlib import Path

log = logging.getLogger("cnl_desktop.orphans")

TH32CS_SNAPPROCESS = 0x2
PROCESS_TERMINATE = 0x1
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PROCESS_COMMAND_LINE_INFORMATION = 60
TARGET_IMAGE = "msedgewebview2.exe"

kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
ntdll = ctypes.WinDLL("ntdll", use_last_error=True)
ntdll.NtQueryInformationProcess.restype = ctypes.c_long


class _PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def _process_ids_by_image(image: str) -> list[int]:
    snap = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if snap == wintypes.HANDLE(-1).value:
        return []
    pids = []
    try:
        entry = _PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
        if not kernel32.Process32FirstW(snap, ctypes.byref(entry)):
            return []
        while True:
            if entry.szExeFile.lower() == image:
                pids.append(entry.th32ProcessID)
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32W)
            if not kernel32.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        kernel32.CloseHandle(snap)
    return pids


def _command_line(pid: int) -> str | None:
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return None
    try:
        needed = wintypes.ULONG(0)
        ntdll.NtQueryInformationProcess(
            handle, PROCESS_COMMAND_LINE_INFORMATION, None, 0, ctypes.byref(needed)
        )
        if not needed.value:
            return None
        buf = (ctypes.c_char * needed.value)()
        status = ntdll.NtQueryInformationProcess(
            handle, PROCESS_COMMAND_LINE_INFORMATION, buf, needed, ctypes.byref(needed)
        )
        if status < 0:
            return None
        length = int.from_bytes(buf[0:2], "little")
        pointer = int.from_bytes(buf[8:16], "little")
        offset = pointer - ctypes.addressof(buf)
        if offset < 0 or offset + length > needed.value:
            return None
        return bytes(buf[offset:offset + length]).decode("utf-16-le", "replace")
    except OSError:
        return None
    finally:
        kernel32.CloseHandle(handle)


def reap_orphan_webview2(profile_dir: Path) -> int:
    needle = str(profile_dir).lower()
    reaped = 0
    for pid in _process_ids_by_image(TARGET_IMAGE):
        cmdline = _command_line(pid)
        if not cmdline or needle not in cmdline.lower():
            continue
        handle = kernel32.OpenProcess(PROCESS_TERMINATE, False, pid)
        if not handle:
            continue
        try:
            if kernel32.TerminateProcess(handle, 1):
                reaped += 1
                log.warning("reaped orphaned WebView2 process pid=%d", pid)
        finally:
            kernel32.CloseHandle(handle)
    if reaped:
        # Give the terminated processes a moment to drop the profile lock.
        time.sleep(1.5)
    return reaped
