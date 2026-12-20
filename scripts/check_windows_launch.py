"""Start the extracted app via its actual Windows launcher with no provider keys."""
import os
import subprocess
import sys
import time
from pathlib import Path
from ctypes import windll, c_void_p, byref, c_ulong, create_unicode_buffer
from ctypes.wintypes import RECT
from PIL import Image

user = windll.user32
user.FindWindowW.restype = c_void_p
user.SetProcessDPIAware()
title = "BookTr — Překlad knih"
root = Path(sys.argv[1]).resolve()
assert not any(os.environ.get(key) for key in ("OPENAI_API_KEY","GOOGLE_API_KEY","ELEVENLABS_API_KEY"))
assert not user.FindWindowW(None, title)
program = subprocess.Popen([str(root/"BookTr.exe")], cwd=root.parent)
try:
    for _ in range(120):
        assert program.poll() is None, "Windows launcher exited early"
        window = c_void_p(user.FindWindowW(None, title))
        if window.value and user.IsWindowVisible(window):
            break
        time.sleep(.5)
    else:
        raise RuntimeError("Czech main window did not appear")
    time.sleep(2)
    assert user.IsWindowVisible(window) and not user.IsHungAppWindow(window)
    pid = c_ulong()
    user.GetWindowThreadProcessId(window, byref(pid))
    kernel = windll.kernel32
    kernel.OpenProcess.restype = c_void_p
    process = c_void_p(kernel.OpenProcess(0x1000, False, pid.value))
    path = create_unicode_buffer(32768)
    length = c_ulong(len(path))
    assert kernel.QueryFullProcessImageNameW(process, 0, path, byref(length))
    kernel.CloseHandle(process)
    assert Path(path.value).samefile(root/"runtime/pythonw.exe")
    rect = RECT()
    assert user.GetWindowRect(window, byref(rect))
    size = rect.right-rect.left,rect.bottom-rect.top
    assert min(size) > 250
    print("Czech home window responding from bundled runtime", size,flush=True)
    gdi = windll.gdi32
    gdi.CreateCompatibleDC.restype = c_void_p
    gdi.CreateCompatibleBitmap.restype = c_void_p
    gdi.SelectObject.restype = c_void_p
    user.GetWindowDC.restype = c_void_p
    screen = c_void_p(user.GetWindowDC(window))
    dc = c_void_p(gdi.CreateCompatibleDC(screen))
    bitmap = c_void_p(gdi.CreateCompatibleBitmap(screen,*size))
    original = c_void_p(gdi.SelectObject(dc,bitmap))
    if user.PrintWindow(window,dc,2):
        # Save only this application's window.
        import ctypes
        class Info(ctypes.Structure):
            _fields_ = [('size',c_ulong),('width',ctypes.c_long),('height',ctypes.c_long),
                        ('planes',ctypes.c_ushort),('bits',ctypes.c_ushort),('rest',c_ulong*6)]
        info = Info(40,size[0],-size[1],1,32)
        pixels = ctypes.create_string_buffer(size[0]*size[1]*4)
        gdi.SelectObject(dc,original)
        if gdi.GetDIBits(dc,bitmap,0,size[1],pixels,byref(info),0):
            Image.frombytes("RGB",size,pixels.raw,"raw","BGRX").save('dist/window.png')
    gdi.DeleteObject(bitmap)
    gdi.DeleteDC(dc)
    user.ReleaseDC(window,screen)
    assert user.PostMessageW(window,0x10,0,0)
    assert program.wait(timeout=20)==0
    print("Normal shutdown verified")
finally:
    if program.poll() is None:
        subprocess.run(["taskkill","/PID",str(program.pid),"/T","/F"],check=False)
