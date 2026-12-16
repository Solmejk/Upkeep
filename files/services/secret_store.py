"""Small secrets, kept safe for the current user.

Windows: the bytes go through DPAPI (CryptProtectData) into the file:
only the same Windows account on the same PC can read them back, so a
copied data folder, a backup or a shared screenshot of the file reveals
nothing. A file that can't be decrypted (another PC / account) reads as
missing.
macOS: the secret goes into your login Keychain (via the keyring
package); the file only says it's there ("KEYCHAIN1:"), so the data
folder holds no secret at all.
Elsewhere (Linux), or if the Keychain can't be used: the text is stored
as is, readable only by the current user's file permissions.
"""

import ctypes
import os
import sys
from pathlib import Path

_PREFIX_DPAPI = b"DPAPI1:"
_PREFIX_PLAIN = b"PLAIN1:"
_PREFIX_KEYCHAIN = b"KEYCHAIN1:"
_KEYCHAIN_SERVICE = "Upkeep"
_ENTROPY = b"Upkeep secret store"  # ties the data to this app, on top of the user


if sys.platform == "win32":
    from ctypes import wintypes

    class _Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    _crypt32 = ctypes.windll.crypt32
    _kernel32 = ctypes.windll.kernel32
    _CRYPTPROTECT_UI_FORBIDDEN = 0x1

    def _blob(data: bytes) -> _Blob:
        buffer = ctypes.create_string_buffer(data, len(data))
        return _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char)))

    def _call(func, data: bytes) -> bytes:
        out = _Blob()
        entropy = _blob(_ENTROPY)
        if not func(ctypes.byref(_blob(data)), None, ctypes.byref(entropy), None, None,
                    _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
            raise OSError(ctypes.get_last_error() or "DPAPI call failed")
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            _kernel32.LocalFree(out.pbData)

    def _protect(data: bytes) -> bytes:
        return _PREFIX_DPAPI + _call(_crypt32.CryptProtectData, data)

    def _unprotect(data: bytes) -> bytes:
        return _call(_crypt32.CryptUnprotectData, data)
else:
    def _protect(data: bytes) -> bytes:
        return _PREFIX_PLAIN + data

    def _unprotect(data: bytes) -> bytes:  # pragma: no cover - only DPAPI data reaches here on Windows
        raise OSError("DPAPI data can't be read on this system")


def _keyring():
    """The keyring package on macOS (the Keychain), else None."""
    if sys.platform != "darwin":
        return None
    try:
        import keyring
        return keyring
    except ImportError:
        return None


def _account(path: Path) -> str:
    """The Keychain entry's name: the file's full path, so the installed
    app and a copy run from source each keep their own."""
    return str(path.resolve())


def save(path: Path, text: str):
    """Saves `text` for `path`: encrypted into the file (Windows), into the
    Keychain with the file as a marker (macOS)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    content = None
    keyring = _keyring()
    if keyring is not None:
        try:
            keyring.set_password(_KEYCHAIN_SERVICE, _account(path), text)
            content = _PREFIX_KEYCHAIN
        except Exception:
            content = None  # no usable Keychain: fall back to the file
    tmp.write_bytes(content or _protect(text.encode("utf-8")))
    if sys.platform != "win32":
        os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def load(path: Path) -> str | None:
    """The text saved at `path`, or None if there's none or it can't be
    read here (another PC / Windows account, a damaged file)."""
    try:
        raw = path.read_bytes()
    except OSError:
        return None
    try:
        if raw.startswith(_PREFIX_KEYCHAIN):
            keyring = _keyring()
            return keyring.get_password(_KEYCHAIN_SERVICE, _account(path)) if keyring else None
        if raw.startswith(_PREFIX_DPAPI):
            return _unprotect(raw[len(_PREFIX_DPAPI):]).decode("utf-8")
        if raw.startswith(_PREFIX_PLAIN):
            return raw[len(_PREFIX_PLAIN):].decode("utf-8")
    except Exception:  # can't be read here: damaged, another PC / account, Keychain locked
        return None
    return None


def delete(path: Path):
    keyring = _keyring()
    if keyring is not None:
        try:
            keyring.delete_password(_KEYCHAIN_SERVICE, _account(path))
        except Exception:
            pass  # wasn't in the Keychain
    path.unlink(missing_ok=True)
