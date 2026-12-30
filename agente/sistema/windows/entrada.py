"""Envio de eventos de mouse e teclado."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from .api import u32

_ULONG_PTR = ctypes.c_size_t


class _MOUSE(ctypes.Structure):
    _fields_ = [("dx", wintypes.LONG), ("dy", wintypes.LONG), ("dados", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("tempo", wintypes.DWORD), ("extra", _ULONG_PTR)]


class _TECLADO(ctypes.Structure):
    _fields_ = [("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
                ("tempo", wintypes.DWORD), ("extra", _ULONG_PTR)]


class _UNIAO(ctypes.Union):
    _fields_ = [("mi", _MOUSE), ("ki", _TECLADO)]


class _ENTRADA(ctypes.Structure):
    _fields_ = [("tipo", wintypes.DWORD), ("u", _UNIAO)]


u32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_ENTRADA), ctypes.c_int]
_ESTENDIDAS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E}


def enviar(*entradas: _ENTRADA) -> None:
    vetor = (_ENTRADA * len(entradas))(*entradas)
    if u32.SendInput(len(entradas), vetor, ctypes.sizeof(_ENTRADA)) != len(entradas):
        raise OSError("O Windows recusou a entrada (tela bloqueada ou janela de administrador?).")


def mouse(flags: int, dados: int = 0) -> _ENTRADA:
    return _ENTRADA(0, _UNIAO(mi=_MOUSE(0, 0, dados & 0xFFFFFFFF, flags, 0, 0)))


def tecla(vk: int, soltar: bool = False) -> _ENTRADA:
    flags = (0x2 if soltar else 0) | (0x1 if vk in _ESTENDIDAS else 0)
    return _ENTRADA(1, _UNIAO(ki=_TECLADO(vk, 0, flags, 0, 0)))


def unicode(unidade: int, soltar: bool = False) -> _ENTRADA:
    return _ENTRADA(1, _UNIAO(ki=_TECLADO(0, unidade, 0x4 | (0x2 if soltar else 0), 0, 0)))
