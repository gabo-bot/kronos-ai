"""A janela do Kronos no Windows (WebView2) e o que o usuário abre com um clique nela."""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes
from pathlib import Path

from ...config import RAIZ

MOTOR_WEB, ICONE = "edgechromium", "kronos.ico"

_u32 = ctypes.WinDLL("user32")
_u32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
_u32.IsIconic.argtypes = _u32.SetForegroundWindow.argtypes = [wintypes.HWND]
_u32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT]
_u32.FindWindowW.argtypes, _u32.FindWindowW.restype = [wintypes.LPCWSTR] * 2, wintypes.HWND
_u32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]


# --- pedidos do usuário

def abrir(alvo: Path | str) -> None:
    """Arquivo no programa padrão, pasta ou endereço. Quem chama já conferiu o tipo."""
    os.startfile(alvo)


def mostrar_na_pasta(p: Path) -> None:
    subprocess.Popen(f'explorer.exe /select,"{p}"')


def abrir_login() -> None:
    """O login oficial do Claude Code, em um terminal; quem entra é o usuário."""
    os.startfile(RAIZ / "agente.bat", arguments="login")


# --- programa

def identificar() -> None:
    """Ícone e agrupamento próprios na barra de tarefas."""
    ctypes.WinDLL("shell32").SetCurrentProcessExplicitAppUserModelID("Kronos.AI")


def area_util() -> tuple[float, float, float, float]:
    """(x, y, largura, altura) da tela sem a barra de tarefas, em unidades da interface."""
    r, escala = wintypes.RECT(), _u32.GetDpiForSystem() / 96
    _u32.SystemParametersInfoW(48, 0, ctypes.byref(r), 0)
    return r.left / escala, r.top / escala, (r.right - r.left) / escala, (r.bottom - r.top) / escala


def ja_aberto(titulo: str) -> bool:
    """Só uma janela por vez: duas dividiriam as conversas e os dados do WebView2, e a segunda abriria em
    branco. O Windows solta a marca sozinho quando o programa termina."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateMutexW(None, False, "KronosAI.Janela")
    existe = ctypes.get_last_error() == 183
    janela = _u32.FindWindowW(None, titulo)
    if existe and janela:
        if _u32.IsIconic(janela):
            _u32.ShowWindow(janela, 9)
        _u32.SetForegroundWindow(janela)
    elif janela:  # versões sem a marca seguem com regras antigas, e as duas juntas não funcionam
        _u32.MessageBoxW(None, "Há uma versão antiga do Kronos AI aberta. Feche-a e abra o programa de novo.",
                         titulo, 0x40)
    return existe or bool(janela)


def sem_terminais() -> None:
    """Sem isto, o processo do Claude Code abriria uma janela de terminal, pois a interface não tem uma."""
    original = subprocess.Popen.__init__

    def iniciar(self, *args, **kw):
        kw["creationflags"] = kw.get("creationflags", 0) | subprocess.CREATE_NO_WINDOW
        original(self, *args, **kw)

    subprocess.Popen.__init__ = iniciar


class JanelaNativa:
    """A parte da janela que o pywebview não cobre."""

    def __init__(self, janela):
        self._w = janela
        self._esteve_fora = False

    @property
    def id(self) -> int:
        return self._w.native.Handle.ToInt64()

    def estilizar(self) -> None:
        dwm = ctypes.WinDLL("dwmapi")
        for atributo, valor in ((20, 1), (35, 0x000000), (36, 0xF5F4F4), (34, 0x1C1A1A)):
            v = ctypes.c_int(valor)  # barra de título preta, texto claro e borda discreta
            dwm.DwmSetWindowAttribute(wintypes.HWND(self.id), atributo, ctypes.byref(v), 4)

    def minimizada(self) -> bool:
        return bool(_u32.IsIconic(self.id))

    def minimizar(self) -> None:
        _u32.ShowWindow(self.id, 6)

    def trazer(self, no_topo: bool = False) -> None:
        if self.minimizada():
            _u32.ShowWindow(self.id, 9)  # volta maximizada, se estava assim
        if no_topo:
            _u32.SetWindowPos(self.id, -1, 0, 0, 0, 0, 0x3)
        _u32.SetForegroundWindow(self.id)

    def soltar_topo(self) -> None:
        _u32.SetWindowPos(self.id, -2, 0, 0, 0, 0, 0x13)

    def economizar(self, fora: bool) -> None:
        """Minimizada: o WebView2 fica oculto, sem animar nem desenhar, e devolve memória. Na volta,
        ele é mostrado de novo; sem isso, às vezes a janela reaparecia toda preta."""
        self._esteve_fora |= fora
        from Microsoft.Web.WebView2.Core import CoreWebView2MemoryUsageTargetLevel as Nivel
        from System import Action

        web = self._w.native.webview

        def ajustar() -> None:
            agora = self.minimizada()  # o estado real: os avisos podem chegar fora de ordem
            if agora or self._esteve_fora:
                web.Visible = False
                web.Visible = not agora
                if not agora:
                    web.Focus()
            self._esteve_fora = agora
            web.CoreWebView2.MemoryUsageTargetLevel = Nivel.Low if agora else Nivel.Normal
        web.BeginInvoke(Action(ajustar))
