"""Windows user-bound credential protection using the OS Data Protection API.

Only encrypted bytes enter the configuration envelope. No custom cipher, machine
scope, UI prompt, token logging or separate credential-copy file is used.
"""
import base64
import ctypes
import json
import os
import re
import threading

_known = set()
_lock = threading.Lock()


def credential_values(config):
    values = [config.anilist_access_token, config.anilist_client_secret, config.tmdb_credential, config.extension_token,
              config.vlc_password]
    values.extend(config.anilist_sessions.values())
    for session in config.mal_sessions.values():
        if isinstance(session, dict):
            values.extend((session.get("access_token"), session.get("refresh_token")))
    values.extend(config.gemini_keys.values())
    values.extend(item.get("token") for item in config.companion_sessions.values() if isinstance(item, dict))
    return {value for value in values if isinstance(value, str) and value}


def remember_credentials(config):
    with _lock:
        _known.update(credential_values(config))


def redact_credentials(text, *, credentials=None):
    text = str(text)
    with _lock:
        values = sorted(_known if credentials is None else credentials, key=len, reverse=True)
    for value in values:
        text = text.replace(value, "[credential]")
    return re.sub(r"(?i)(Bearer\s+)[^\s\"'<>]+", r"\1[credential]", text)


SECRET_FIELDS = {
    "mal_sessions": {},
    "gemini_keys": {},
    "anilist_access_token": "", "anilist_client_secret": "", "anilist_sessions": {},
    "companion_sessions": {}, "tmdb_credential": "", "extension_token": "", "vlc_password": "",
}


class CredentialError(ValueError):
    pass


class WindowsProtector:
    format = "windows-dpapi-user-v1"

    @staticmethod
    def _transform(value, decrypt=False):
        from ctypes import wintypes

        class Blob(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_ubyte))]

        buffer = (ctypes.c_ubyte * len(value)).from_buffer_copy(value)
        source = Blob(len(value), buffer)
        result = Blob()
        crypt = ctypes.WinDLL("crypt32", use_last_error=True)
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.LocalFree.argtypes = [ctypes.c_void_p]
        kernel.LocalFree.restype = ctypes.c_void_p
        if decrypt:
            function = crypt.CryptUnprotectData
            function.argtypes = [ctypes.POINTER(Blob), ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
            args = (ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result))
        else:
            function = crypt.CryptProtectData
            function.argtypes = [ctypes.POINTER(Blob), wintypes.LPCWSTR, ctypes.c_void_p,
                                 ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(Blob)]
            args = (ctypes.byref(source), "AniPresence credentials", None, None, None, 1, ctypes.byref(result))
        function.restype = wintypes.BOOL
        if not function(*args):
            raise CredentialError("Windows could not unlock or protect this configuration's credentials.")
        try:
            return ctypes.string_at(result.data, result.size)
        finally:
            kernel.LocalFree(result.data)

    def protect(self, value):
        return self._transform(value)

    def unprotect(self, value):
        return self._transform(value, decrypt=True)


def system_protector():
    return WindowsProtector() if os.name == "nt" else None


def seal(values, protector):
    payload = json.dumps(values, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return {"format": protector.format, "data": base64.b64encode(protector.protect(payload)).decode("ascii")}


def unseal(envelope, protector):
    try:
        if not protector or envelope["format"] != protector.format or len(envelope["data"]) > 2_000_000:
            raise ValueError()
        payload = protector.unprotect(base64.b64decode(envelope["data"], validate=True))
        result = json.loads(payload)
        if not isinstance(result, dict) or set(result) - SECRET_FIELDS.keys():
            raise ValueError()
        for field, default in SECRET_FIELDS.items():
            if field in result and type(result[field]) is not type(default):
                raise ValueError()
        return result
    except Exception:
        raise CredentialError(
            "Credentials are locked. Open this configuration with its original Windows user profile. "
            "The protected data has been retained."
        ) from None
