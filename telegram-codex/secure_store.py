from __future__ import annotations

import base64
import ctypes
import os
from ctypes import wintypes
from pathlib import Path


CRYPTPROTECT_UI_FORBIDDEN = 0x01


class DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _windows_libraries():
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    blob_pointer = ctypes.POINTER(DataBlob)
    crypt32.CryptProtectData.argtypes = [
        blob_pointer,
        wintypes.LPCWSTR,
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        blob_pointer,
        ctypes.POINTER(wintypes.LPWSTR),
        blob_pointer,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        blob_pointer,
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def default_state_dir() -> Path:
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / "CodexTelegramBridge"
    return Path.home() / "AppData" / "Local" / "CodexTelegramBridge"


def _blob_from_bytes(value: bytes) -> tuple[DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(value)
    blob = DataBlob(len(value), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_byte)))
    return blob, buffer


def protect_text(value: str) -> bytes:
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required")

    source, source_buffer = _blob_from_bytes(value.encode("utf-8"))
    result = DataBlob()
    crypt32, kernel32 = _windows_libraries()

    ok = crypt32.CryptProtectData(
        ctypes.byref(source),
        "Codex Telegram Bridge",
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(result),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        encrypted = ctypes.string_at(result.pbData, result.cbData)
        return base64.b64encode(encrypted)
    finally:
        kernel32.LocalFree(result.pbData)
        del source_buffer


def unprotect_text(value: bytes) -> str:
    if os.name != "nt":
        raise RuntimeError("Windows DPAPI is required")

    encrypted = base64.b64decode(value, validate=True)
    source, source_buffer = _blob_from_bytes(encrypted)
    result = DataBlob()
    crypt32, kernel32 = _windows_libraries()

    ok = crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(result),
    )
    if not ok:
        raise ctypes.WinError()

    try:
        return ctypes.string_at(result.pbData, result.cbData).decode("utf-8")
    finally:
        kernel32.LocalFree(result.pbData)
        del source_buffer


def write_access_data(state_dir: Path, value: str) -> Path:
    state_dir.mkdir(parents=True, exist_ok=True)
    destination = state_dir / "access.dat"
    temporary = state_dir / "access.dat.tmp"
    temporary.write_bytes(protect_text(value))
    os.replace(temporary, destination)
    return destination


def read_access_data(state_dir: Path) -> str:
    return unprotect_text((state_dir / "access.dat").read_bytes())
