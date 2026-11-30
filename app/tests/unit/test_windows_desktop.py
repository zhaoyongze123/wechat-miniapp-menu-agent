"""Windows 本地桌面驱动进程名与窗口枚举单元测试。"""

from __future__ import annotations

import ctypes
import importlib.util
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock


_MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "menu_capture"
    / "capture"
    / "windows_desktop.py"
)


class _FakeWintypes:
    BOOL = ctypes.c_int
    BYTE = ctypes.c_uint8
    DWORD = ctypes.c_uint32
    HANDLE = ctypes.c_void_p
    HBITMAP = ctypes.c_void_p
    HDC = ctypes.c_void_p
    HGDIOBJ = ctypes.c_void_p
    HGLOBAL = ctypes.c_void_p
    HMONITOR = ctypes.c_void_p
    HWND = ctypes.c_void_p
    LPARAM = ctypes.c_ssize_t
    LPWSTR = ctypes.c_wchar_p
    UINT = ctypes.c_uint
    WORD = ctypes.c_uint16
    WPARAM = ctypes.c_ssize_t
    LONG = ctypes.c_long

    class RECT(ctypes.Structure):
        _fields_ = [
            ("left", ctypes.c_long),
            ("top", ctypes.c_long),
            ("right", ctypes.c_long),
            ("bottom", ctypes.c_long),
        ]

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def _load_windows_desktop(monkeypatch):
    """在非 Windows 平台用 stub 的 WinDLL/wintypes 加载 windows_desktop 模块。"""
    fake_user32 = MagicMock()
    fake_gdi32 = MagicMock()
    fake_kernel32 = MagicMock()
    dlls = {
        "user32": fake_user32,
        "gdi32": fake_gdi32,
        "kernel32": fake_kernel32,
    }
    monkeypatch.setattr(ctypes, "WinDLL", lambda name, **_: dlls[name], raising=False)
    monkeypatch.setattr(ctypes, "WINFUNCTYPE", lambda *_: (lambda fn: fn), raising=False)
    monkeypatch.setattr(ctypes, "wintypes", _FakeWintypes, raising=False)

    spec = importlib.util.spec_from_file_location("_test_windows_desktop_mod", _MODULE_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, SimpleNamespace(user32=fake_user32, gdi32=fake_gdi32, kernel32=fake_kernel32)


def _install_process_table(kernel32: MagicMock, table: dict[int, str], open_calls: list[int] | None = None):
    handles: dict[int, int] = {}
    next_handle = 100

    def open_process(_access, _inherit, pid):
        nonlocal next_handle
        if open_calls is not None:
            open_calls.append(pid)
        if pid not in table:
            return 0
        next_handle += 1
        handles[next_handle] = pid
        return next_handle

    def query_full_name(handle, _flags, buf, size_ptr):
        pid = handles.get(handle)
        if pid is None or pid not in table:
            return 0
        exe_path = table[pid]
        buf.value = exe_path
        size_ptr._obj.value = len(exe_path)
        return 1

    def close_handle(handle):
        handles.pop(handle, None)
        return 1

    kernel32.OpenProcess.side_effect = open_process
    kernel32.QueryFullProcessImageNameW.side_effect = query_full_name
    kernel32.CloseHandle.side_effect = close_handle


def test_process_name_reflects_pid_reuse(monkeypatch):
    """同一 PID 先后被不同进程占用时，不应继续返回旧进程名。"""
    mod, apis = _load_windows_desktop(monkeypatch)
    table = {13364: "C:/Program Files/Microsoft OneDrive/OneDrive.Sync.Service.exe"}
    _install_process_table(apis.kernel32, table)

    assert mod._process_name(13364) == "OneDrive.Sync.Service.exe"

    table[13364] = "C:/Users/tyrion/AppData/Roaming/Tencent/xwechat/WeChatAppEx.exe"
    assert mod._process_name(13364) == "WeChatAppEx.exe"


def test_process_name_does_not_cache_transient_open_failure(monkeypatch):
    """OpenProcess 短暂失败返回空串后，后续重新查询仍应恢复正常。"""
    mod, apis = _load_windows_desktop(monkeypatch)
    table: dict[int, str] = {}
    _install_process_table(apis.kernel32, table)

    assert mod._process_name(13364) == ""

    table[13364] = "C:/Users/tyrion/AppData/Roaming/Tencent/xwechat/WeChatAppEx.exe"
    assert mod._process_name(13364) == "WeChatAppEx.exe"


def test_windows_deduplicates_within_snapshot_and_updates_across_calls(monkeypatch):
    """单次 _windows() 快照内同 PID 只查询一次，跨次调用可感知 PID 复用。"""
    mod, apis = _load_windows_desktop(monkeypatch)
    table = {13364: "C:/Program Files/Microsoft OneDrive/OneDrive.Sync.Service.exe"}
    open_calls: list[int] = []
    _install_process_table(apis.kernel32, table, open_calls=open_calls)

    snapshot_hwnds = [1001, 1002]

    def get_pid(hwnd, pid_ptr):
        pid_ptr._obj.value = 13364
        return 1

    def get_text_len(hwnd):
        return len(f"win-{hwnd}")

    def get_text(hwnd, buf, _max_len):
        text = f"win-{hwnd}"
        buf.value = text
        return len(text)

    def get_class(_hwnd, buf, _max_len):
        buf.value = "Chrome_WidgetWin_0"
        return len("Chrome_WidgetWin_0")

    def get_rect(_hwnd, rect_ptr):
        rect_ptr._obj.left = 0
        rect_ptr._obj.top = 0
        rect_ptr._obj.right = 430
        rect_ptr._obj.bottom = 788
        return 1

    apis.user32.GetWindowThreadProcessId.side_effect = get_pid
    apis.user32.GetWindowTextLengthW.side_effect = get_text_len
    apis.user32.GetWindowTextW.side_effect = get_text
    apis.user32.GetClassNameW.side_effect = get_class
    apis.user32.GetWindowRect.side_effect = get_rect
    apis.user32.IsWindowVisible.return_value = 1
    apis.user32.EnumWindows.side_effect = lambda cb, lp: all(cb(h, lp) for h in snapshot_hwnds)

    first = mod._windows()
    assert [w["app"] for w in first] == ["OneDrive.Sync.Service.exe", "OneDrive.Sync.Service.exe"]
    assert open_calls == [13364]

    table[13364] = "C:/Users/tyrion/AppData/Roaming/Tencent/xwechat/WeChatAppEx.exe"
    second = mod._windows()
    assert [w["app"] for w in second] == ["WeChatAppEx.exe", "WeChatAppEx.exe"]
    assert open_calls == [13364, 13364]
