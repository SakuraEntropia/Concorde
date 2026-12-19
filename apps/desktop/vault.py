"""Optional macOS login Keychain item. Never place a secret in argv or preferences."""

import ctypes as c
import sys
import json

SERVICE = b"org.sakuraentropia.concorde.model"
ACCOUNT = b"composer"
SUPPORTED = sys.platform == "darwin"


def access(action="load", client=None):
    if not SUPPORTED:
        return None
    from api_provider import Client

    sec = c.CDLL("/System/Library/Frameworks/Security.framework/Security")
    cf = c.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    attrs = (None, len(SERVICE), SERVICE, len(ACCOUNT), ACCOUNT)
    size = c.c_uint32()
    data = c.c_void_p()
    ref = c.c_void_p()
    status = sec.SecKeychainFindGenericPassword(
        *attrs,
        c.byref(size) if action == "load" else None,
        c.byref(data) if action == "load" else None,
        c.byref(ref)
    )
    try:
        if status not in (0, -25300):
            raise OSError("Keychain unavailable")
        if action == "save":
            raw = json.dumps([client.key, client.model]).encode()
            status = (
                sec.SecKeychainAddGenericPassword(*attrs, len(raw), raw, None)
                if status
                else sec.SecKeychainItemModifyAttributesAndData(
                    ref, None, len(raw), raw
                )
            )
            if status:
                raise OSError("Keychain write failure")
        elif action == "delete":
            if not status and sec.SecKeychainItemDelete(ref):
                raise OSError("Keychain removal failure")
        elif not status:
            return Client(*json.loads(c.string_at(data, size.value)))
    finally:
        if data:
            sec.SecKeychainItemFreeContent(None, data)
        if ref:
            cf.CFRelease(ref)
