"""A second copy of the saved API keys, in Windows Credential Manager.

The keys live in data\\settings.json, which an update never touches. This copy
is for everything else: the app installed in another folder, a deleted data
folder, a damaged settings file. Windows encrypts it for the signed-in Windows
user. The monthly limits are kept too, so a key never comes back with a higher
limit than the person had set.

Nothing here may stop the app: any failure means "no copy".
"""

from __future__ import annotations

import ctypes
import json
import sys

TARGET = "KitabClipper"  # also deleted by kitab-setup.rs, with the data folder
KEYS = ("elevenlabs_api_key", "deepgram_api_key", "google_api_key", "openai_api_key")
FIELDS = (*KEYS, "elevenlabs_monthly_limit", "deepgram_monthly_limit", "imagegen_monthly_limit")

_GENERIC, _THIS_PC = 1, 2
_MOST = 2560  # bytes Windows keeps in one entry


class _Credential(ctypes.Structure):
    _fields_ = [
        ("Flags", ctypes.c_uint32), ("Type", ctypes.c_uint32), ("TargetName", ctypes.c_wchar_p),
        ("Comment", ctypes.c_wchar_p), ("LastWritten", ctypes.c_uint64), ("BlobSize", ctypes.c_uint32),
        ("Blob", ctypes.c_void_p), ("Persist", ctypes.c_uint32), ("AttributeCount", ctypes.c_uint32),
        ("Attributes", ctypes.c_void_p), ("TargetAlias", ctypes.c_wchar_p), ("UserName", ctypes.c_wchar_p),
    ]


def _windows():
    if sys.platform != "win32":
        return None
    api = ctypes.WinDLL("advapi32")
    api.CredReadW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32, ctypes.POINTER(ctypes.POINTER(_Credential))]
    api.CredWriteW.argtypes = [ctypes.POINTER(_Credential), ctypes.c_uint32]
    api.CredDeleteW.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32, ctypes.c_uint32]
    api.CredFree.argtypes = [ctypes.c_void_p]
    api.CredFree.restype = None
    return api


def read(target: str = TARGET) -> dict:
    try:
        api = _windows()
        found = ctypes.POINTER(_Credential)()
        if api is None or not api.CredReadW(target, _GENERIC, 0, ctypes.byref(found)):
            return {}
        try:
            text = ctypes.string_at(found.contents.Blob, found.contents.BlobSize).decode("utf-8")
        finally:
            api.CredFree(found)
        kept = json.loads(text)
        return {k: v for k, v in kept.items() if k in FIELDS} if isinstance(kept, dict) else {}
    except (OSError, ValueError, AttributeError):
        return {}


def write(settings: dict, target: str = TARGET) -> None:
    """Keep the keys and limits in `settings`; with no key left, keep nothing."""
    kept = {k: settings[k] for k in FIELDS if settings.get(k) not in (None, "")}
    try:
        api = _windows()
        if api is None:
            return
        if not any(k in kept for k in KEYS):
            api.CredDeleteW(target, _GENERIC, 0)
            return
        blob = json.dumps(kept).encode("utf-8")
        if len(blob) > _MOST:
            return
        buffer = ctypes.create_string_buffer(blob, len(blob))
        entry = _Credential(Type=_GENERIC, TargetName=target, Comment="API keys saved in Kitab Clipper", BlobSize=len(blob),
                            Blob=ctypes.cast(buffer, ctypes.c_void_p), Persist=_THIS_PC, UserName="Kitab Clipper")
        api.CredWriteW(ctypes.byref(entry), 0)
    except (OSError, ValueError, AttributeError, TypeError):
        pass
