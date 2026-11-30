"""Windows 本地桌面驱动：用 Win32 直接完成窗口级动作。

微信 4.x 把小程序/网页版放在独立进程 WeChatAppEx.exe 里，窗口是 Chromium 内嵌浏览器。
UiPath 的 NApplicationCard 会把它识别成 Chromium 浏览器，卡片内的窗口级目标
（置前/截图/点击/输入）全部解析失败，因此这些动作改由本进程用 user32/gdi32 完成，
回包字段与 FileRobotTransport 的约定保持一致。
"""

from __future__ import annotations

import ctypes
import fnmatch
import logging
import re
import time
import unicodedata
import xml.etree.ElementTree as ET
from ctypes import wintypes
from pathlib import Path

logger = logging.getLogger(__name__)

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_CLOSE = 0x0010
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
PW_RENDERFULLCONTENT = 0x00000002
SRCCOPY = 0x00CC0020
SW_RESTORE = 9
SW_SHOW = 5
GW_ENABLEDPOPUP = 6
HWND_TOP = 0
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004
MOUSEEVENTF_RIGHTDOWN = 0x0008
MOUSEEVENTF_RIGHTUP = 0x0010
MOUSEEVENTF_WHEEL = 0x0800
GE_VK = 0x12
KEYEVENTF_KEYUP = 0x0002
CF_UNICODETEXT = 13
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79
GA_ROOT = 2
MONITOR_DEFAULTTONEAREST = 2
LOGPIXELSX = 88
# 右键菜单、工具提示这类系统弹窗也会被 GetWindow(GW_ENABLEDPOPUP) 命中，
# 但它们不是模态对话框，不能因此中止整店采集。
# Qt51514QWindowToolSaveBits 是微信 4.x 图片工具栏/气泡浮层的窗口类（实测 4 家连续命中），
# 同样属于瞬态浮层：直接关闭后继续，不要判定为模态占用。
_TRANSIENT_POPUP_CLASSES = frozenset({"#32768", "#32769", "tooltips_class32", "ComboLBox",
                                       "Qt51514QWindowToolSaveBits"})


class RECT(ctypes.Structure):
    _fields_ = [("left", ctypes.c_long), ("top", ctypes.c_long),
                ("right", ctypes.c_long), ("bottom", ctypes.c_long)]


class POINT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT),
                ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", ctypes.c_long), ("biHeight", ctypes.c_long),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", ctypes.c_long), ("biYPelsPerMeter", ctypes.c_long),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [("bmiHeader", BITMAPINFOHEADER), ("bmiColors", wintypes.DWORD * 3)]


def _declare() -> None:
    user32.EnumWindows.argtypes = [ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM),
                                   wintypes.LPARAM]
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.IsIconic.argtypes = [wintypes.HWND]
    # 64 位进程里 HWND 可能超过 32 位，未声明 argtypes/restype 会被截断成 c_int。
    user32.IsZoomed.argtypes = [wintypes.HWND]
    user32.IsWindowEnabled.argtypes = [wintypes.HWND]
    user32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetWindow.restype = wintypes.HWND
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
    user32.GetClientRect.restype = wintypes.BOOL
    user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(POINT)]
    user32.ClientToScreen.restype = wintypes.BOOL
    user32.MonitorFromWindow.argtypes = [wintypes.HWND, wintypes.DWORD]
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    user32.GetMonitorInfoW.restype = wintypes.BOOL
    try:
        user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
    except AttributeError:
        pass
    try:
        user32.GetDpiForWindow.argtypes = [wintypes.HWND]
        user32.GetDpiForWindow.restype = wintypes.UINT
    except AttributeError:
        pass
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    user32.BringWindowToTop.argtypes = [wintypes.HWND]
    user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
    user32.AttachThreadInput.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.BOOL]
    user32.IsWindow.argtypes = [wintypes.HWND]
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    # 落点命中校验：注入点击前必须确认该屏幕坐标仍属于目标顶层窗口。
    user32.WindowFromPoint.argtypes = [POINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.mouse_event.argtypes = [wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                                   ctypes.c_void_p]
    user32.keybd_event.argtypes = [wintypes.BYTE, wintypes.BYTE, wintypes.DWORD, ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.CloseClipboard.argtypes = []
    user32.EmptyClipboard.argtypes = []
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                                ctypes.c_void_p, ctypes.POINTER(BITMAPINFO), wintypes.UINT]
    gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.GetDeviceCaps.restype = ctypes.c_int
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                    ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]


_declare()

_MODIFIERS = {"ctrl": 0x11, "control": 0x11, "cmd": 0x11, "command": 0x11, "alt": 0x12, "shift": 0x10}
_KEYS = {
    "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
}
for _index in range(1, 25):
    _KEYS[f"f{_index}"] = 0x6F + _index
_SHORTCUT = re.compile(r"\[([a-z]+)\(([^)]*)\)\]")


def _enable_dpi_awareness() -> None:
    try:
        if user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
            return
    except Exception:
        pass
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        pass


def _process_name(pid: int) -> str:
    name = ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        try:
            buffer = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buffer))
            if kernel32.QueryFullProcessImageNameW(handle, 0, buffer, ctypes.byref(size)):
                name = Path(buffer.value).name
        finally:
            kernel32.CloseHandle(handle)
    return name


def _rect(hwnd) -> tuple[int, int, int, int]:
    rect = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _window_dpi_scale(hwnd) -> float:
    """读取窗口所在显示器的 DPI 缩放倍率（96 DPI = 1.0），适配多显示器与远程桌面。"""
    try:
        dpi = int(user32.GetDpiForWindow(hwnd))
        if 48 <= dpi <= 480:
            return round(dpi / 96.0, 4)
    except Exception:
        pass
    dc = user32.GetDC(None)
    if dc:
        try:
            dpi = int(gdi32.GetDeviceCaps(dc, LOGPIXELSX))
            if 48 <= dpi <= 480:
                return round(dpi / 96.0, 4)
        except Exception:
            pass
        finally:
            user32.ReleaseDC(None, dc)
    return 1.0


def _client_rect_in_window(hwnd) -> dict[str, int]:
    """返回客户区相对窗口左上角的物理像素矩形，用于统一窗口/客户区/截图坐标。"""
    win_left, win_top, win_width, win_height = _rect(hwnd)
    client = RECT()
    origin = POINT(0, 0)
    if (user32.GetClientRect(hwnd, ctypes.byref(client))
            and user32.ClientToScreen(hwnd, ctypes.byref(origin))):
        rel_x = max(0, origin.x - win_left)
        rel_y = max(0, origin.y - win_top)
        width = max(0, min(win_width - rel_x, client.right - client.left))
        height = max(0, min(win_height - rel_y, client.bottom - client.top))
        if width > 0 and height > 0:
            return {"x": rel_x, "y": rel_y, "width": width, "height": height}
    return {"x": 0, "y": 0, "width": max(0, win_width), "height": max(0, win_height)}


def _monitor_work_area(hwnd) -> dict[str, int]:
    """返回窗口所在显示器的可用工作区（排除任务栏），多显示器与 RDP 下均准确。"""
    try:
        monitor = user32.MonitorFromWindow(hwnd, MONITOR_DEFAULTTONEAREST)
        if monitor:
            info = MONITORINFO()
            info.cbSize = ctypes.sizeof(MONITORINFO)
            if user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
                work = info.rcWork
                width = work.right - work.left
                height = work.bottom - work.top
                if width > 0 and height > 0:
                    return {"x": work.left, "y": work.top, "width": width, "height": height}
    except Exception:
        pass
    return {
        "x": int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN)),
        "y": int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN)),
        "width": max(1, int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN))),
        "height": max(1, int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN))),
    }


def _ensure_hit_target(hwnd, x: float, y: float) -> None:
    """确认屏幕坐标的落点属于目标窗口顶层窗口，否则不执行注入点击。

    目标窗口可能被置顶的其它窗口（Agent 面板、输入法候选、残留弹窗）遮挡，
    注入的点击会打到遮挡窗口上：日志里动作“成功”，微信实际没收到，表现为
    “点了没反应”。这里按 GA_ROOT 取落点所属顶层窗口做严格比对。
    """
    hit = user32.WindowFromPoint(POINT(int(round(x)), int(round(y))))
    root = user32.GetAncestor(hit, GA_ROOT) if hit else 0
    if not root or int(root) != int(hwnd):
        raise RuntimeError("点击落点被其它窗口遮挡；未执行点击")


def _windows() -> list[dict]:
    items: list[dict] = []
    process_names: dict[int, str] = {}
    proto = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def collect(hwnd, _):
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        pid_value = pid.value
        app = process_names.get(pid_value)
        if app is None:
            app = _process_name(pid_value)
            process_names[pid_value] = app
        if not app:
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        title = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, title, length + 1)
        name = ctypes.create_unicode_buffer(512)
        user32.GetClassNameW(hwnd, name, 512)
        left, top, width, height = _rect(hwnd)
        items.append({"hwnd": hwnd, "window_id": f"{pid.value}:{hwnd}",
                      "app": app, "title": title.value, "cls": name.value,
                      "visible": bool(user32.IsWindowVisible(hwnd)),
                      "rect": (left, top, width, height)})
        return True

    user32.EnumWindows(proto(collect), 0)
    return items


def _normalize(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


def _window_class(hwnd) -> str:
    name = ctypes.create_unicode_buffer(512)
    user32.GetClassNameW(hwnd, name, 512)
    return name.value


def _matches(window: dict, expected: dict) -> bool:
    app = expected.get("app")
    if app and _normalize(Path(app).name).removesuffix(".exe") != _normalize(window["app"]).removesuffix(".exe"):
        return False
    for key in ("title", "cls"):
        pattern = expected.get(key)
        if pattern and not fnmatch.fnmatchcase(window[key], pattern):
            return False
    return True


class WindowsDesktop:
    """实现 FileRobotTransport 会下发的窗口级动作；失败时回 ok=False 由上层转成命令错误。"""

    actions = frozenset({"screenshot", "screenshot_desktop", "scroll_capture", "click", "click_desktop_overlay",
                         "right_click", "double_click", "scroll", "type_text", "key", "resize", "discover", "noop",
                         "restore_window", "close_window"})

    def __init__(self) -> None:
        _enable_dpi_awareness()

    def execute(self, command: dict) -> dict:
        action = command["action"]
        if action == "noop":
            time.sleep(float(command.get("seconds") or 0))
            return {"ok": True, "action": "noop"}
        try:
            if action == "discover":
                return {"ok": True, "action": "discover", "windows": self._discover()}
            if action == "screenshot_desktop":
                # 整屏取图不激活任何窗口，否则弹出的右键菜单会被抢焦点收起。
                return self._capture_desktop(command)
            if action == "click_desktop_overlay":
                return self._click_desktop_overlay(command)
            if action in {"restore_window", "close_window"}:
                # 隐藏窗口没有可操作矩形，不能先走 _resolve；两种动作都按 selector 直接找候选。
                return self._restore_window(command) if action == "restore_window" else self._close_window(command)
            window = self._resolve(str(command.get("selector") or ""), command.get("expected_window_id"))
            if action == "resize":
                return self._resize(window, command)
            if action in {"screenshot", "scroll_capture"}:
                return self._capture_command(window, command)
            if action in {"click", "right_click", "double_click"}:
                return self._click(window, command)
            if action == "scroll":
                return self._scroll(window, command)
            if action == "type_text":
                return self._type_text(window, str(command.get("text") or ""))
            if action == "key":
                return self._key(window, str(command.get("key") or ""))
        except RuntimeError as exc:
            return {"ok": False, "action": action, "error": str(exc)[:300]}
        return {"ok": False, "action": action, "error": f"Windows 桌面驱动不支持 {action}"}

    def _discover(self) -> list[dict]:
        windows = []
        for item in _windows():
            if not item["visible"]:
                continue
            left, top, width, height = item["rect"]
            hwnd = item["hwnd"]
            windows.append({"app": item["app"], "title": item["title"], "cls": item["cls"], "role": "",
                            "window_id": item["window_id"],
                            "dpi_scale": _window_dpi_scale(hwnd),
                            "work_area": _monitor_work_area(hwnd),
                            "position": {"x": left, "y": top, "width": width, "height": height}})
        return windows

    def _resolve(self, selector: str, expected_window_id: str | None = None, *, restore_minimized: bool = True) -> dict:
        try:
            expected = ET.fromstring(selector).attrib
        except ET.ParseError:
            raise RuntimeError("目标窗口 selector 无法解析") from None
        def candidates_for_target():
            return [item for item in _windows() if _matches(item, expected)
                    and (not expected_window_id or item.get("window_id") == expected_window_id)]

        candidates = candidates_for_target()
        sized = [item for item in candidates
                 if item["visible"] and item["rect"][2] > 200 and item["rect"][3] > 200]
        if not sized and restore_minimized:
            # 目标窗口可能被最小化（矩形变成 -32000/160x28）。这里是唯一匹配的目标，
            # 还原一次再取矩形，避免整批因为窗口被最小化而阻塞。
            iconic = [item for item in candidates if user32.IsIconic(item["hwnd"])]
            for item in iconic[:1]:
                user32.ShowWindow(item["hwnd"], SW_RESTORE)
                time.sleep(0.2)
            if iconic:
                candidates = candidates_for_target()
                sized = [item for item in candidates
                         if item["visible"] and item["rect"][2] > 200 and item["rect"][3] > 200]
        if not sized:
            raise RuntimeError("未找到可操作的目标窗口")
        if len(sized) > 1:
            # 微信会额外浮出同名的辅助窗口（浮动面板、独立聊天窗），主窗口面积明显更大。
            # 面积主窗口占优时按最大面积取主窗口并留痕，避免整批被“不唯一”卡死；
            # 面积接近说明选择器确实有歧义，仍然报错，交给人工处理。
            ranked = sorted(sized, key=lambda item: item["rect"][2] * item["rect"][3], reverse=True)
            first, second = ranked[0], ranked[1]
            if (first["rect"][2] * first["rect"][3]) >= 1.5 * (second["rect"][2] * second["rect"][3]):
                logger.warning("目标窗口不唯一，按面积取主窗口：%s %s", first["title"], first["rect"])
                return first
            raise RuntimeError(f"目标窗口不唯一（{len(sized)} 个可见候选）")
        return sized[0]

    def _activate(self, hwnd) -> bool:
        # 只在真正要点击/输入时调用。窗口被隐藏、被禁用或被模态窗占用时必须中止：
        # 强行显示窗口会在小程序 WebView 初始化时让微信输入路由卡死。
        if not user32.IsWindowVisible(hwnd):
            raise RuntimeError("微信窗口当前不可见（被隐藏或最小化），已中止操作，请人工恢复窗口后重试")
        if not user32.IsWindowEnabled(hwnd):
            raise RuntimeError("微信窗口已被禁用（可能有未关闭的对话框），已中止操作")
        popup = user32.GetWindow(hwnd, GW_ENABLEDPOPUP)
        # 微信线程里常驻若干隐藏的 Qt 弹窗窗口（176×199、262×71 等），GW_ENABLEDPOPUP
        # 连不可见窗口也会返回；隐藏窗口不参与输入路由，不能当成模态框中止整店采集。
        if popup and user32.IsWindowVisible(popup):
            # 右键菜单/工具提示不是模态框：先收掉再继续，避免“点开右键菜单就整店失败”。
            if _window_class(popup) in _TRANSIENT_POPUP_CLASSES:
                user32.PostMessageW(popup, WM_CLOSE, 0, 0)
                time.sleep(.15)
            else:
                raise RuntimeError(f"微信窗口被模态窗口占用（{_window_class(popup) or '未知类'}），已中止操作")
        if user32.IsIconic(hwnd):
            user32.ShowWindow(hwnd, SW_RESTORE)
        if user32.GetForegroundWindow() == hwnd:
            return True
        current = kernel32.GetCurrentThreadId()
        foreground = user32.GetForegroundWindow()
        foreign = user32.GetWindowThreadProcessId(foreground, None) if foreground else 0
        attached = bool(foreign and foreign != current and user32.AttachThreadInput(current, foreign, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(current, foreign, False)
        if user32.GetForegroundWindow() != hwnd:
            # 允许前景切换需要一个“用户输入”信号。
            user32.keybd_event(GE_VK, 0, 0, None)
            user32.keybd_event(GE_VK, 0, KEYEVENTF_KEYUP, None)
            user32.SetForegroundWindow(hwnd)
        for _ in range(10):
            if user32.GetForegroundWindow() == hwnd:
                return True
            time.sleep(0.05)
        return False

    def _identity(self, window: dict, foreground: bool) -> dict:
        return {"app": window["app"], "title": window["title"], "class": window["cls"],
                "foreground": foreground, "capture_scope": "window"}

    def _geometry(self, window: dict) -> dict:
        left, top, width, height = window["rect"]
        result: dict = {"window_x": left, "window_y": top, "window_width": width, "window_height": height}
        hwnd = window.get("hwnd")
        if hwnd:
            result["dpi_scale"] = _window_dpi_scale(hwnd)
            result["client_rect"] = _client_rect_in_window(hwnd)
            result["work_area"] = _monitor_work_area(hwnd)
        return result

    def _visible_windows(self) -> list[dict]:
        """当前可见顶层窗口快照，随截图一起回传；Agent 靠它感知新窗口出现。"""
        foreground = user32.GetForegroundWindow()
        return [{"title": item["title"], "app": item["app"],
                 "width": item["rect"][2], "height": item["rect"][3],
                 "foreground": item["hwnd"] == foreground}
                for item in _windows() if item.get("visible") and item["title"]]

    def _resize(self, window: dict, command: dict) -> dict:
        """把窗口拉到目标尺寸与位置；按显示器工作区钳位，避免超屏或跨屏失位。"""
        hwnd = window["hwnd"]
        if user32.IsIconic(hwnd) or user32.IsZoomed(hwnd):
            # 最小化/最大化时 SetWindowPos 都改不了当前矩形（最大化只会改还原尺寸），
            # 采集会按全屏点位点空；先还原再按目标尺寸摆放。
            user32.ShowWindow(hwnd, SW_RESTORE)
            time.sleep(0.15)
        left, top, _, _ = _rect(hwnd)
        work = _monitor_work_area(hwnd)
        width = min(int(command["width"]), max(240, work["width"]))
        height = min(int(command["height"]), max(300, work["height"]))
        x = left if command.get("x") is None else int(command["x"])
        y = top if command.get("y") is None else int(command["y"])
        # 保证窗口左上角与右下角尽量留在所在显示器工作区内（多显示器/RDP 安全）。
        x = max(work["x"], min(x, work["x"] + max(0, work["width"] - width)))
        y = max(work["y"], min(y, work["y"] + max(0, work["height"] - height)))
        if not user32.SetWindowPos(hwnd, HWND_TOP, x, y, width, height, SWP_NOZORDER | SWP_NOACTIVATE):
            raise RuntimeError("调整窗口尺寸失败")
        time.sleep(0.2)
        left, top, width, height = _rect(hwnd)
        return {"ok": True, "action": "resize",
                **self._geometry({"hwnd": hwnd, "rect": (left, top, width, height)})}

    def _selector_attributes(self, command: dict) -> dict:
        try:
            return ET.fromstring(str(command.get("selector") or "")).attrib
        except ET.ParseError:
            raise RuntimeError("目标窗口 selector 无法解析") from None

    def _selector_candidates(self, expected: dict, expected_window_id: str | None) -> list[dict]:
        return [item for item in _windows() if _matches(item, expected)
                and (not expected_window_id or item.get("window_id") == expected_window_id)]

    def _restore_window(self, command: dict) -> dict:
        """只读检查目标窗口状态，不再主动显示或激活。

        强制 ShowWindow 恢复被隐藏的微信主窗口，会在小程序 WebView 初始化阶段把微信的
        输入路由卡死（实测：恢复后主窗口点击、输入框、会话列表全部无响应，且窗口本身
        仍是 enabled 状态）。所以这里只汇报真实状态，由上层决定报错或等待人工处理。
        """
        candidates = self._selector_candidates(self._selector_attributes(command),
                                               command.get("expected_window_id"))
        if not candidates:
            raise RuntimeError("未找到目标窗口（可能进程已退出）")
        window = max(candidates, key=lambda item: item["rect"][2] * item["rect"][3])
        hwnd = window["hwnd"]
        left, top, width, height = _rect(hwnd)
        return {"ok": True, "action": "restore_window", "window_id": window["window_id"],
                "visible": bool(user32.IsWindowVisible(hwnd)),
                "window_x": left, "window_y": top, "window_width": width, "window_height": height}

    def _close_window(self, command: dict) -> dict:
        """按 WM_CLOSE 关闭目标顶层窗口，并确认它真的从枚举里消失。

        实测微信“图片和视频”预览窗只认这一条：一次 WM_CLOSE 即关（3/3），
        窗口不置前也能关，不像键盘快捷键那样受焦点影响。
        """
        candidates = self._selector_candidates(self._selector_attributes(command),
                                               command.get("expected_window_id"))
        if not candidates:
            return {"ok": True, "action": "close_window", "closed": True, "already_closed": True}
        window = max(candidates, key=lambda item: item["rect"][2] * item["rect"][3])
        hwnd = window["hwnd"]
        if not user32.PostMessageW(hwnd, WM_CLOSE, 0, 0):
            raise RuntimeError("关闭指令投递失败")
        deadline = time.monotonic() + 2.0
        while time.monotonic() < deadline:
            if not user32.IsWindow(hwnd) or not any(item["hwnd"] == hwnd for item in _windows()):
                return {"ok": True, "action": "close_window", "closed": True, "window_id": window["window_id"]}
            time.sleep(0.1)
        raise RuntimeError("目标窗口未响应关闭指令")

    def _capture_command(self, window: dict, command: dict) -> dict:
        hwnd = window["hwnd"]
        foreground = self._activate(hwnd)
        if command["action"] == "scroll_capture":
            if not foreground:
                raise RuntimeError("目标窗口未置前；未执行滚动")
            self._point(window, float(command["x"]), float(command["y"]), command)
            self._wheel(window, float(command["x"]), float(command["y"]), command["direction"],
                        int(command["units"]))
            # 滚动后渲染等待由调用方指定：前几帧放慢以便核对弹窗，之后用快速节奏。
            settle = command.get("settle_seconds")
            settle = 0.12 if settle is None else max(0.0, min(float(settle), 5.0))
            time.sleep(settle)
        left, top, width, height = _rect(hwnd)
        image = self._print_window(hwnd, width, height)
        path = Path(command["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return {"ok": True, "action": command["action"], "path": str(path.resolve()),
                "width": image.width, "height": image.height,
                "window_id": window.get("window_id"),
                **self._geometry({"hwnd": hwnd, "rect": (left, top, width, height)}),
                "target_window": self._identity(window, foreground),
                "windows": self._visible_windows()}

    def _capture_desktop(self, command: dict) -> dict:
        """整屏取图：右键菜单等系统弹窗是独立窗口，只有屏幕内容才抓得到。"""
        left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        width = user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)
        height = user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)
        if width <= 0 or height <= 0:
            raise RuntimeError(f"桌面尺寸无效：{width}x{height}")
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        previous = gdi32.SelectObject(memory, bitmap)
        try:
            if not gdi32.BitBlt(memory, 0, 0, width, height, screen, left, top, SRCCOPY):
                raise RuntimeError("整屏截图失败")
            buffer = ctypes.create_string_buffer(width * height * 4)
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = width
            info.bmiHeader.biHeight = -height
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            if gdi32.GetDIBits(memory, bitmap, 0, height, buffer, ctypes.byref(info), 0) != height:
                raise RuntimeError("整屏截图失败：无法读取位图")
        finally:
            gdi32.SelectObject(memory, previous)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
        from PIL import Image

        image = Image.frombuffer("RGBA", (width, height), buffer.raw, "raw", "BGRA", 0, 1).convert("RGB")
        path = Path(command["path"])
        path.parent.mkdir(parents=True, exist_ok=True)
        image.save(path)
        return {"ok": True, "action": "screenshot_desktop", "path": str(path.resolve()),
                "width": image.width, "height": image.height, "window_x": left, "window_y": top,
                "target_window": {"app": "desktop", "title": "desktop", "class": "",
                                  "foreground": False, "capture_scope": "desktop"}}

    def diagnostic_screenshot(self, selector: str, path: Path) -> tuple[int, int]:
        """后台诊断只读目标窗口。无法取图时不抢焦点，不使用屏幕上覆盖它的其他内容。"""
        window = self._resolve(selector, restore_minimized=False)
        _, _, width, height = _rect(window["hwnd"])
        image = self._print_window(window["hwnd"], width, height, allow_screen_fallback=False)
        image.save(path)
        return image.size

    def _print_window(self, hwnd, width: int, height: int, *, allow_screen_fallback: bool = True):
        if width <= 0 or height <= 0:
            raise RuntimeError(f"目标窗口尺寸无效：{width}x{height}")
        screen = user32.GetDC(None)
        memory = gdi32.CreateCompatibleDC(screen)
        bitmap = gdi32.CreateCompatibleBitmap(screen, width, height)
        previous = gdi32.SelectObject(memory, bitmap)
        try:
            printed = bool(user32.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT))
            buffer = ctypes.create_string_buffer(width * height * 4)
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = width
            # 负高度表示自上而下扫描，省掉翻转。
            info.bmiHeader.biHeight = -height
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            rows = gdi32.GetDIBits(memory, bitmap, 0, height, buffer, ctypes.byref(info), 0)
            if not printed or rows != height or _is_blank(buffer.raw):
                if not allow_screen_fallback:
                    raise RuntimeError("无法读取窗口像素，请打开微信主窗口并保持桌面未锁定")
                # 被遮挡或 GPU 合成窗口拿不到内容时退回屏幕取图。
                gdi32.BitBlt(memory, 0, 0, width, height, screen,
                             _rect(hwnd)[0], _rect(hwnd)[1], SRCCOPY)
                rows = gdi32.GetDIBits(memory, bitmap, 0, height, buffer, ctypes.byref(info), 0)
                if rows != height:
                    raise RuntimeError("窗口截图失败：无法读取位图")
        finally:
            gdi32.SelectObject(memory, previous)
            gdi32.DeleteObject(bitmap)
            gdi32.DeleteDC(memory)
            user32.ReleaseDC(None, screen)
        from PIL import Image

        return Image.frombuffer("RGBA", (width, height), buffer.raw, "raw", "BGRA", 0, 1).convert("RGB")

    def _point(self, window: dict, x: float, y: float, command: dict) -> tuple[int, int, int, int]:
        left, top, width, height = _rect(window["hwnd"])
        if (command.get("expected_window_width", width), command.get("expected_window_height", height)) != (width, height):
            raise RuntimeError("窗口尺寸已变化；未执行坐标动作")
        if not (0 <= x < width and 0 <= y < height):
            raise RuntimeError(f"坐标超出窗口范围：{x:.0f},{y:.0f} 不在 {width}x{height} 内")
        return left, top, width, height

    def _click_desktop_overlay(self, command: dict) -> dict:
        """按整屏坐标点击系统弹窗；不激活任何窗口，否则弹窗会被收起。"""
        left = user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
        top = user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
        x = left + float(command["x"])
        y = top + float(command["y"])
        user32.SetCursorPos(int(round(x)), int(round(y)))
        time.sleep(0.05)
        user32.mouse_event(MOUSEEVENTF_LEFTDOWN, 0, 0, 0, None)
        time.sleep(0.02)
        user32.mouse_event(MOUSEEVENTF_LEFTUP, 0, 0, 0, None)
        return {"ok": True, "action": "click_desktop_overlay", "screen_points": {"x": x, "y": y}}

    def _click(self, window: dict, command: dict) -> dict:
        hwnd = window["hwnd"]
        x, y = float(command["x"]), float(command["y"])
        if not self._activate(hwnd):
            raise RuntimeError("目标窗口未置前；未执行点击")
        left, top, width, height = self._point(window, x, y, command)
        _ensure_hit_target(hwnd, left + x, top + y)
        user32.SetCursorPos(left + int(round(x)), top + int(round(y)))
        time.sleep(0.05)
        action = command["action"]
        down = MOUSEEVENTF_RIGHTDOWN if action == "right_click" else MOUSEEVENTF_LEFTDOWN
        up = MOUSEEVENTF_RIGHTUP if action == "right_click" else MOUSEEVENTF_LEFTUP
        for _ in range(2 if action == "double_click" else 1):
            user32.mouse_event(down, 0, 0, 0, None)
            time.sleep(0.02)
            user32.mouse_event(up, 0, 0, 0, None)
            if action == "double_click":
                time.sleep(0.06)
        return {"ok": True, "action": action, **self._geometry({"hwnd": hwnd, "rect": (left, top, width, height)})}

    def _scroll(self, window: dict, command: dict) -> dict:
        x, y = float(command["x"]), float(command["y"])
        if not self._activate(window["hwnd"]):
            raise RuntimeError("目标窗口未置前；未执行滚动")
        left, top, width, height = self._point(window, x, y, command)
        self._wheel(window, x, y, command["direction"], int(command["units"]))
        return {"ok": True, "action": "scroll", **self._geometry({"hwnd": window["hwnd"], "rect": (left, top, width, height)})}

    def _wheel(self, window: dict, x: float, y: float, direction: str, units: int) -> None:
        left, top, _, _ = _rect(window["hwnd"])
        user32.SetCursorPos(left + int(round(x)), top + int(round(y)))
        time.sleep(0.05)
        delta = -120 * max(1, min(100, units)) if direction == "Down" else 120 * max(1, min(100, units))
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, ctypes.c_ulong(delta & 0xFFFFFFFF).value, None)
        time.sleep(0.05)

    def _type_text(self, window: dict, text: str) -> dict:
        if not self._activate(window["hwnd"]):
            raise RuntimeError("目标窗口未置前；未执行输入")
        previous = _clipboard_text()
        _set_clipboard_text(text)
        _tap(_MODIFIERS["ctrl"], 0x56)
        time.sleep(0.2)
        if previous:
            _set_clipboard_text(previous)
        return {"ok": True, "action": "type_text", "target_window": self._identity(window, True)}

    def _key(self, window: dict, key: str) -> dict:
        if not self._activate(window["hwnd"]):
            raise RuntimeError("目标窗口未置前；未执行按键")
        # profile 里的快捷键来自 UiPath 语法（[d(ctrl)]v[u(ctrl)]），也兼容 ctrl+v 这种写法。
        steps = _shortcut_steps(key) if "[" in key else _hotkey_steps(key)
        for kind, code in steps:
            if kind == "down":
                user32.keybd_event(code, 0, 0, None)
            elif kind == "up":
                user32.keybd_event(code, 0, KEYEVENTF_KEYUP, None)
            else:
                user32.keybd_event(code, 0, 0, None)
                time.sleep(0.03)
                user32.keybd_event(code, 0, KEYEVENTF_KEYUP, None)
        return {"ok": True, "action": "key", "target_window": self._identity(window, True)}


def _is_blank(raw: bytes) -> bool:
    """GPU 合成窗口 PrintWindow 偶发返回全同色位图；抽样判断，避免把黑图当证据。"""
    if not raw:
        return True
    sample = raw[::97 * 4]
    return len(set(sample)) <= 1


def _tap(modifier: int, key: int) -> None:
    user32.keybd_event(modifier, 0, 0, None)
    user32.keybd_event(key, 0, 0, None)
    time.sleep(0.02)
    user32.keybd_event(key, 0, KEYEVENTF_KEYUP, None)
    user32.keybd_event(modifier, 0, KEYEVENTF_KEYUP, None)


def _key_code(name: str) -> int:
    name = name.strip().casefold()
    code = _MODIFIERS.get(name) or _KEYS.get(name)
    if code is None and len(name) == 1:
        code = ord(name.upper())
    if code is None:
        raise RuntimeError(f"不支持的按键：{name}")
    return code


def _hotkey_steps(text: str) -> list[tuple[str, int]]:
    parts = [part.strip().casefold() for part in text.replace("-", "+").split("+") if part.strip()]
    if not parts:
        raise RuntimeError("按键为空")
    codes = [_key_code(part) for part in parts]
    steps: list[tuple[str, int]] = [("down", code) for code in codes[:-1]]
    steps.append(("tap", codes[-1]))
    steps.extend(("up", code) for code in reversed(codes[:-1]))
    return steps


def _shortcut_steps(text: str) -> list[tuple[str, int]]:
    """解析 UiPath 快捷键语法：[d(hk)][d(ctrl)]v[u(ctrl)][u(hk)]、[k(enter)]。"""
    steps: list[tuple[str, int]] = []
    index = 0
    for match in _SHORTCUT.finditer(text):
        for char in text[index:match.start()].strip():
            steps.append(("tap", _key_code(char)))
        index = match.end()
        kind = match.group(1).casefold()
        name = match.group(2)
        if name.strip().casefold() == "hk":
            continue  # 热键分组的起止标记，不对应实际按键
        code = _key_code(name)
        steps.append(("down" if kind == "d" else "up" if kind == "u" else "tap", code))
    for char in text[index:].strip():
        steps.append(("tap", _key_code(char)))
    if not steps:
        raise RuntimeError("按键为空")
    return steps


def _clipboard_text() -> str:
    if not user32.OpenClipboard(None):
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        pointer = kernel32.GlobalLock(handle)
        if not pointer:
            return ""
        try:
            return ctypes.wstring_at(pointer)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def _set_clipboard_text(text: str) -> None:
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        raise RuntimeError("无法打开剪贴板")
    try:
        user32.EmptyClipboard()
        data = ctypes.create_unicode_buffer(text)
        size = ctypes.sizeof(data)
        handle = kernel32.GlobalAlloc(0x0002, size)
        pointer = kernel32.GlobalLock(handle)
        ctypes.memmove(pointer, data, size)
        kernel32.GlobalUnlock(handle)
        if not user32.SetClipboardData(CF_UNICODETEXT, handle):
            raise RuntimeError("写入剪贴板失败")
    finally:
        user32.CloseClipboard()
