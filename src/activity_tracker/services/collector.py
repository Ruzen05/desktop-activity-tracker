"""Cross-platform active window, process, and idle-time collector."""

from __future__ import annotations

import ctypes
import re
import subprocess
import sys
from datetime import datetime

import psutil

from activity_tracker.models import WindowSample

REDACTED_TITLE = "[REDACTED]"
_SYSTEM_PROCESS_NAMES = frozenset(
    {
        "system idle process",
        "system",
        "registry",
        "idle",
        "kernel_task",
        "launchd",
        "systemd",
        "init",
    }
)


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", ctypes.c_uint),
        ("dwTime", ctypes.c_uint32),
    ]


def _get_process_name(pid: int | None) -> str:
    """Resolve process executable name safely via psutil."""
    if not pid or pid <= 0:
        return "unknown"
    try:
        name = psutil.Process(pid).name()
        return name.strip() or "unknown"
    except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
        return "unknown"


def _probe_windows() -> tuple[str, str, int | None] | None:
    """Probe the active foreground window on Windows using Win32 APIs."""
    if not hasattr(ctypes, "windll"):
        return None
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None

    length = user32.GetWindowTextLengthW(hwnd)
    title_buf = ctypes.create_unicode_buffer(max(length + 1, 1))
    if length > 0:
        user32.GetWindowTextW(hwnd, title_buf, length + 1)
    window_title = title_buf.value.strip()

    pid_val = ctypes.c_uint32(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid_val))
    pid = int(pid_val.value) if pid_val.value else None
    app_name = _get_process_name(pid)
    if app_name == "unknown" and not window_title:
        return None
    return app_name, window_title, pid


def _get_idle_seconds_windows() -> float:
    """Measure user idle time on Windows using GetLastInputInfo."""
    if not hasattr(ctypes, "windll"):
        return 0.0
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    lii = _LASTINPUTINFO()
    lii.cbSize = ctypes.sizeof(_LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(lii)):
        return 0.0

    # GetTickCount returns 32-bit ms matching LASTINPUTINFO.dwTime; handle wrap-around safely.
    tick_now = int(kernel32.GetTickCount()) & 0xFFFFFFFF
    last_input = int(lii.dwTime) & 0xFFFFFFFF
    elapsed_ms = (tick_now - last_input) & 0xFFFFFFFF
    return max(0.0, elapsed_ms / 1000.0)


def _probe_macos() -> tuple[str, str, int | None] | None:
    """Probe frontmost application and window title on macOS via osascript."""
    script = (
        'tell application "System Events"\n'
        "  set frontApp to first application process whose frontmost is true\n"
        "  set appName to name of frontApp\n"
        "  set appPid to unix id of frontApp\n"
        '  set winTitle to ""\n'
        "  try\n"
        "    set winTitle to name of front window of frontApp\n"
        "  end try\n"
        '  return appName & "\\n" & (appPid as text) & "\\n" & winTitle\n'
        "end tell"
    )
    try:
        result = subprocess.run(
            ["osascript", "-e", script],
            shell=False,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if result.returncode != 0 or not result.stdout.strip():
        return None

    lines = result.stdout.splitlines()
    app_name = lines[0].strip() if len(lines) >= 1 else "unknown"
    pid: int | None = None
    if len(lines) >= 2:
        try:
            pid = int(lines[1].strip())
        except ValueError:
            pid = None
    window_title = lines[2].strip() if len(lines) >= 3 else ""
    return app_name or "unknown", window_title, pid


def _get_idle_seconds_macos() -> float:
    """Measure user idle time on macOS via IOHIDSystem HIDIdleTime."""
    try:
        result = subprocess.run(
            ["ioreg", "-c", "IOHIDSystem"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0

    if result.returncode != 0:
        return 0.0

    match = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', result.stdout)
    if not match:
        return 0.0
    nanoseconds = int(match.group(1))
    return max(0.0, nanoseconds / 1_000_000_000.0)


def _probe_linux() -> tuple[str, str, int | None] | None:
    """Probe active X11 window title and process via xdotool and xprop."""
    try:
        win_proc = subprocess.run(
            ["xdotool", "getactivewindow"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None

    if win_proc.returncode != 0 or not win_proc.stdout.strip():
        return None
    window_id = win_proc.stdout.strip()

    window_title = ""
    try:
        title_proc = subprocess.run(
            ["xdotool", "getwindowname", window_id],
            shell=False,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if title_proc.returncode == 0:
            window_title = title_proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        window_title = ""

    pid: int | None = None
    try:
        pid_proc = subprocess.run(
            ["xdotool", "getwindowpid", window_id],
            shell=False,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
        if pid_proc.returncode == 0 and pid_proc.stdout.strip():
            pid = int(pid_proc.stdout.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        pid = None

    if pid is None:
        try:
            xprop_proc = subprocess.run(
                ["xprop", "-id", window_id, "_NET_WM_PID"],
                shell=False,
                capture_output=True,
                text=True,
                timeout=2,
                check=False,
            )
            if xprop_proc.returncode == 0:
                match = re.search(r"_NET_WM_PID\(CARDINAL\)\s*=\s*(\d+)", xprop_proc.stdout)
                if match:
                    pid = int(match.group(1))
        except (OSError, ValueError, subprocess.SubprocessError):
            pid = None

    app_name = _get_process_name(pid)
    if app_name == "unknown" and not window_title:
        return None
    return app_name, window_title, pid


def _get_idle_seconds_linux() -> float:
    """Measure X11 user idle time via xprintidle when available."""
    try:
        result = subprocess.run(
            ["xprintidle"],
            shell=False,
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return 0.0

    if result.returncode != 0 or not result.stdout.strip():
        return 0.0
    try:
        return max(0.0, int(result.stdout.strip()) / 1000.0)
    except ValueError:
        return 0.0


def _probe_psutil_fallback() -> tuple[str, str, int | None]:
    """Select the highest-resource non-system user process as a headless fallback."""
    best_score = -1.0
    best_name = "unknown"
    best_pid: int | None = None

    for proc in psutil.process_iter(["pid", "name", "cpu_percent", "memory_info"]):
        try:
            info = proc.info
            name = (info.get("name") or "").strip()
            if not name or name.lower() in _SYSTEM_PROCESS_NAMES:
                continue
            cpu = float(info.get("cpu_percent") or 0.0)
            mem_info = info.get("memory_info")
            rss_mb = (float(mem_info.rss) / (1024.0 * 1024.0)) if mem_info else 0.0
            score = cpu * 100.0 + rss_mb
            if score > best_score:
                best_score = score
                best_name = name
                best_pid = info.get("pid")
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue

    return best_name, f"Process fallback ({best_name})", best_pid


def detect_idle_seconds(platform: str | None = None) -> float:
    """Return OS-reported user input idle duration in seconds."""
    target = platform or sys.platform
    if target == "win32":
        return _get_idle_seconds_windows()
    if target == "darwin":
        return _get_idle_seconds_macos()
    if target.startswith("linux"):
        return _get_idle_seconds_linux()
    return 0.0


def redact_window_title(window_title: str, *, redact: bool) -> str:
    """Mask window title when privacy redaction is enabled."""
    if not redact:
        return window_title
    return REDACTED_TITLE


def collect_active_window(
    *,
    idle_threshold_seconds: int = 300,
    redact_titles: bool = False,
    captured_at: datetime | None = None,
    platform: str | None = None,
) -> WindowSample:
    """Capture foreground application, title, PID, and idle state across platforms."""
    target = platform or sys.platform
    probed: tuple[str, str, int | None] | None = None

    if target == "win32":
        probed = _probe_windows()
    elif target == "darwin":
        probed = _probe_macos()
    elif target.startswith("linux"):
        probed = _probe_linux()

    if probed is None:
        probed = _probe_psutil_fallback()

    app_name, window_title, pid = probed
    idle_seconds = detect_idle_seconds(platform=target)
    is_idle = idle_seconds >= float(idle_threshold_seconds)
    timestamp = captured_at or datetime.now().astimezone()

    return WindowSample(
        app_name=app_name,
        window_title=redact_window_title(window_title, redact=redact_titles),
        pid=pid,
        idle_seconds=round(idle_seconds, 2),
        is_idle=is_idle,
        captured_at=timestamp,
    )
