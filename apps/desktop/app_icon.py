"""Install the Cocoa Dock icon for the current Python application only."""

import ctypes as C
from pathlib import Path
import sys


def set_icon(root, logo):
    root.iconphoto(True, logo)
    if sys.platform != "darwin":
        return
    objc = C.CDLL("/usr/lib/libobjc.A.dylib")
    ptr = C.c_void_p
    objc.objc_getClass.argtypes = [C.c_char_p]
    objc.objc_getClass.restype = ptr
    objc.sel_registerName.argtypes = [C.c_char_p]
    objc.sel_registerName.restype = ptr

    def send(obj, method, result=ptr, args=(), values=()):
        fn = C.CFUNCTYPE(result, ptr, ptr, *args)(("objc_msgSend", objc))
        return fn(obj, objc.sel_registerName(method), *values)

    name = bytes(Path(__file__).with_name("assets") / "Concorde.icns")
    path = send(
        objc.objc_getClass(b"NSString"),
        b"stringWithUTF8String:",
        ptr,
        (C.c_char_p,),
        (name,),
    )
    icon = send(
        send(objc.objc_getClass(b"NSImage"), b"alloc"),
        b"initWithContentsOfFile:",
        ptr,
        (ptr,),
        (path,),
    )
    if icon:
        app = send(objc.objc_getClass(b"NSApplication"), b"sharedApplication")
        send(app, b"setApplicationIconImage:", None, (ptr,), (icon,))
        send(icon, b"release", None)
