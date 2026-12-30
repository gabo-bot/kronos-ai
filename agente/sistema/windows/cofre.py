"""Segredos no Gerenciador de Credenciais do Windows, cifrados para a conta do usuário.

Nunca vão para arquivos do projeto, para o registro nem para o modelo.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

_adv = ctypes.WinDLL("advapi32", use_last_error=True)


class _CREDENCIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.c_void_p),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD),
                ("Attributes", ctypes.c_void_p), ("TargetAlias", wintypes.LPWSTR),
                ("UserName", wintypes.LPWSTR)]


_adv.CredWriteW.argtypes = [ctypes.POINTER(_CREDENCIAL), wintypes.DWORD]
_adv.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                           ctypes.POINTER(ctypes.POINTER(_CREDENCIAL))]
_adv.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_adv.CredFree.argtypes = [ctypes.c_void_p]


def guardar(nome: str, segredo: str) -> None:
    dados = segredo.encode("utf-8")
    buf = ctypes.create_string_buffer(dados, len(dados))
    c = _CREDENCIAL(Type=1, TargetName=nome, CredentialBlobSize=len(dados),
                    CredentialBlob=ctypes.cast(buf, ctypes.c_void_p), Persist=2, UserName="agente")
    if not _adv.CredWriteW(ctypes.byref(c), 0):
        raise OSError("O Windows não guardou a credencial.")


def ler(nome: str) -> str | None:
    p = ctypes.POINTER(_CREDENCIAL)()
    if not _adv.CredReadW(nome, 1, 0, ctypes.byref(p)):
        return None
    try:
        return ctypes.string_at(p.contents.CredentialBlob, p.contents.CredentialBlobSize).decode("utf-8")
    finally:
        _adv.CredFree(p)


def apagar(nome: str) -> None:
    _adv.CredDeleteW(nome, 1, 0)
