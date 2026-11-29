import ctypes
import os
from ctypes import wintypes

OFN_FILEMUSTEXIST = 0x00001000
OFN_PATHMUSTEXIST = 0x00000800
OFN_EXPLORER = 0x00080000
OFN_NOCHANGEDIR = 0x00000008


class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


def _window_titled(title):
    user32 = ctypes.windll.user32
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _lparam):
        length = user32.GetWindowTextLengthW(hwnd)
        if length:
            buf = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, buf, length + 1)
            if buf.value == title and user32.IsWindowVisible(hwnd):
                found.append(hwnd)
                return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else None


OFN_ALLOWMULTISELECT = 0x00000200
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}


def paths_from_nulls(blob):
    parts = []
    cur = []
    for ch in blob:
        if ch == "\0":
            if cur:
                parts.append("".join(cur))
                cur = []
            else:
                break
        else:
            cur.append(ch)
    if not parts:
        return []
    if len(parts) == 1:
        return parts
    base = parts[0]
    return [os.path.join(base, name) for name in parts[1:] if name]


def list_videos(folder):
    if not folder or not os.path.isdir(folder):
        return []
    found = []
    for name in sorted(os.listdir(folder)):
        path = os.path.join(folder, name)
        if os.path.isfile(path) and os.path.splitext(name)[1].lower() in VIDEO_EXT:
            found.append(path)
    return found


def _multi_paths(buf):
    return paths_from_nulls(buf)


def pick_video():
    paths = _open_dialog("Open video", False)
    return paths[0] if paths else ""


def _open_dialog(title, multi):
    if os.name != "nt":
        return []
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.c_void_p]
    user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    kernel32.GetCurrentThreadId.restype = wintypes.DWORD
    owner = _window_titled("capburn")
    fore = user32.GetForegroundWindow()
    this_thread = kernel32.GetCurrentThreadId()
    fore_thread = user32.GetWindowThreadProcessId(fore, None)
    if fore_thread and fore_thread != this_thread:
        # otherwise the dialog opens behind the window
        user32.AttachThreadInput(this_thread, fore_thread, True)
    # the dialog is a different process from the window, so without this
    # the first one opens behind capburn
    user32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    user32.SetWindowPos.restype = wintypes.BOOL
    topmost = wintypes.HWND(-1)
    not_top = wintypes.HWND(-2)
    nosize = 0x0001 | 0x0002 | 0x0040
    if owner:
        user32.SetForegroundWindow(owner)
        user32.SetWindowPos(owner, topmost, 0, 0, 0, 0, nosize)
    buf = ctypes.create_unicode_buffer(32768)
    ofn = OPENFILENAMEW()
    ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
    ofn.hwndOwner = owner or 0
    ofn.lpstrFilter = "Video\0*.mp4;*.mov;*.mkv;*.webm;*.m4v;*.avi\0All files\0*.*\0"
    ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
    ofn.nMaxFile = len(buf)
    ofn.lpstrTitle = title
    flags = OFN_FILEMUSTEXIST | OFN_PATHMUSTEXIST | OFN_EXPLORER | OFN_NOCHANGEDIR
    if multi:
        flags |= OFN_ALLOWMULTISELECT
    ofn.Flags = flags
    try:
        ok = ctypes.windll.comdlg32.GetOpenFileNameW(ctypes.byref(ofn))
    finally:
        if owner:
            user32.SetWindowPos(owner, not_top, 0, 0, 0, 0, nosize)
        if fore_thread and fore_thread != this_thread:
            user32.AttachThreadInput(this_thread, fore_thread, False)
    if not ok:
        return []
    if multi:
        return _multi_paths(buf)
    return [buf.value] if buf.value else []


def pick_videos():
    return _open_dialog("Add videos", True)


class BROWSEINFO(ctypes.Structure):
    _fields_ = [
        ("hwndOwner", wintypes.HWND),
        ("pidlRoot", ctypes.c_void_p),
        ("pszDisplayName", wintypes.LPWSTR),
        ("lpszTitle", wintypes.LPCWSTR),
        ("ulFlags", wintypes.UINT),
        ("lpfn", ctypes.c_void_p),
        ("lParam", wintypes.LPARAM),
        ("iImage", ctypes.c_int),
    ]


def pick_folder():
    if os.name != "nt":
        return ""
    try:
        ctypes.windll.ole32.CoInitializeEx(None, 2)
    except OSError:
        pass
    owner = _window_titled("capburn")
    display = ctypes.create_unicode_buffer(520)
    bi = BROWSEINFO()
    bi.hwndOwner = owner or 0
    bi.pszDisplayName = ctypes.cast(display, wintypes.LPWSTR)
    bi.lpszTitle = "Folder of videos"
    bi.ulFlags = 0x00000001 | 0x00000040 | 0x00000010
    shell32 = ctypes.windll.shell32
    shell32.SHBrowseForFolderW.restype = ctypes.c_void_p
    pidl = shell32.SHBrowseForFolderW(ctypes.byref(bi))
    if not pidl:
        return ""
    path = ctypes.create_unicode_buffer(520)
    shell32.SHGetPathFromIDListW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR]
    shell32.SHGetPathFromIDListW.restype = wintypes.BOOL
    ok = shell32.SHGetPathFromIDListW(pidl, path)
    ctypes.windll.ole32.CoTaskMemFree(pidl)
    if not ok:
        return ""
    return path.value
