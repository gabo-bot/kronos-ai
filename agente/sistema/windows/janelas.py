"""Janelas: listar, identificar e trazer para a frente."""
from __future__ import annotations

import ctypes
import time
from ctypes import wintypes
from dataclasses import replace
from pathlib import Path
from typing import Callable

from ...config import PERFIL_NAVEGADOR
from ...executores.base import Janela
from .api import ENUM, dwm, k32, ntdll, u32
from .entrada import enviar, tecla
from .regras import NAVEGADORES

_DO_AGENTE = {"chrome.exe", "msedge.exe"}  # podem estar com o perfil do agente


class _UNICODE_STRING(ctypes.Structure):
    _fields_ = [("Length", wintypes.USHORT), ("MaximumLength", wintypes.USHORT),
                ("Buffer", ctypes.c_void_p)]


def pid_da(hwnd: int) -> int:
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return pid.value


def _dados_processo(pid: int) -> tuple[str, str]:
    """(nome do executável, linha de comando)"""
    h = k32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not h:
        return "", ""
    try:
        buf, tam = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        nome = ""
        if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(tam)):
            nome = Path(buf.value).name.lower()
        linha = ""
        if nome in _DO_AGENTE:
            bruto, n = ctypes.create_string_buffer(65536), wintypes.ULONG()
            if ntdll.NtQueryInformationProcess(h, 60, bruto, 65536, ctypes.byref(n)) == 0:
                s = _UNICODE_STRING.from_buffer(bruto)
                linha = ctypes.wstring_at(s.Buffer, s.Length // 2)
        return nome, linha
    finally:
        k32.CloseHandle(h)


def pacote(hwnd: int) -> str:
    """Identificador (AppUserModelId) de um aplicativo da Store."""
    pids = {pid_da(hwnd)}

    def visitar(h, _):
        pids.add(pid_da(h))
        return True

    u32.EnumChildWindows(hwnd, ENUM(visitar), 0)
    for pid in pids:
        h = k32.OpenProcess(0x1000, False, pid)
        if h:
            try:
                buf, tam = ctypes.create_unicode_buffer(256), wintypes.DWORD(256)
                if k32.GetApplicationUserModelId(h, ctypes.byref(tam), buf) == 0:
                    return buf.value
            finally:
                k32.CloseHandle(h)
    return ""


_vistos: dict[tuple[int, int], tuple[str, str]] = {}


def processo_da_janela(hwnd: int, pid: int) -> tuple[str, str]:
    """Consulta o processo uma vez por janela: é chamada a cada tecla digitada."""
    if (hwnd, pid) not in _vistos:
        dados = _dados_processo(pid)
        if not dados[0]:
            return dados
        _vistos[hwnd, pid] = dados
    return _vistos[hwnd, pid]


def _descrever(hwnd: int | None) -> Janela | None:
    if not hwnd:
        return None
    hwnd = u32.GetAncestor(hwnd, 2) or hwnd
    texto = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(hwnd, texto, 512)
    classe = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(hwnd, classe, 256)
    pid = pid_da(hwnd)
    nome, linha = processo_da_janela(hwnd, pid)
    if nome == "applicationframehost.exe":
        # Moldura de apps da Store: o processo verdadeiro está na janela filha.
        filhos: list[int] = []

        def visitar(h, _):
            p = pid_da(h)
            if p != pid:
                filhos.append(p)
                return False
            return True

        u32.EnumChildWindows(hwnd, ENUM(visitar), 0)
        if filhos:
            nome, linha = _dados_processo(filhos[0])
    isolado = f"--user-data-dir={PERFIL_NAVEGADOR}".lower() in linha.lower().replace('"', "")
    return Janela(hwnd, texto.value, nome, isolado, classe.value, pid, u32.GetAncestor(hwnd, 3) or hwnd,
                  minimizada=bool(u32.IsIconic(hwnd)))


def fantasma(hwnd: int) -> bool:
    """Escondida pelo Windows embora conste como visível: sobra de um aplicativo da loja fechado ou suspenso."""
    v = wintypes.DWORD()
    return dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(v), 4) == 0 and v.value != 0


def _principal(hwnd: int) -> bool:
    """Janela de programa, e não peça interna, mesmo que esteja sem título."""
    estilo, extra = u32.GetWindowLongW(hwnd, -16), u32.GetWindowLongW(hwnd, -20)
    return estilo & 0xC00000 == 0xC00000 and not extra & 0x80 and u32.GetAncestor(hwnd, 3) == hwnd


class Janelas:
    def _lido(self, memoria: dict, j: Janela, ler: Callable[[int], str], prazo: float) -> str:
        """Consulta uma vez por janela; enquanto não houver resposta, tenta de novo após o prazo."""
        chave = (j.raiz, j.pid)
        valor, quando = memoria.get(chave, ("", -prazo))
        if not valor and time.monotonic() - quando >= prazo:
            try:
                valor = ler(j.raiz)
            except Exception:  # navegador ocupado: a janela segue identificada por HWND e PID
                valor = ""
            memoria[chave] = (valor, time.monotonic())
        return valor

    def _completar(self, j: Janela | None, ler_rotulo: bool = False) -> Janela | None:
        """Acrescenta o perfil: vários compartilham o mesmo executável."""
        if j is None or j.perfil_isolado or j.processo not in NAVEGADORES:
            return j
        perfil = self._lido(self._perfis, j, self._arvore.perfil, 2)
        rotulo = self._lido(self._rotulos, j, self._arvore.rotulo, 5) if ler_rotulo else \
            self._rotulos.get((j.raiz, j.pid), ("",))[0]
        return replace(j, perfil=perfil, rotulo=rotulo)

    def janela_ativa(self) -> Janela | None:
        return self._completar(_descrever(u32.GetForegroundWindow()))

    def janela_em(self, x: int, y: int) -> Janela | None:
        return self._completar(_descrever(u32.WindowFromPoint(wintypes.POINT(x, y))))

    def _listar(self, sem_titulo: bool = False) -> list[Janela]:
        ids: list[int] = []

        def visitar(h, _):
            if u32.IsWindowVisible(h):
                ids.append(h)
            return True

        u32.EnumWindows(ENUM(visitar), 0)
        return [j for j in map(_descrever, ids) if j and (
            j.titulo or sem_titulo and _principal(j.id))]

    def listar_janelas(self) -> list[Janela]:
        # A leitura do nome do perfil também serve às abas e caixas sem título ainda carregando.
        return [self._completar(j, ler_rotulo=j.raiz == j.id) for j in self._listar(sem_titulo=True)]

    @staticmethod
    def _ate(condicao: Callable[[], bool], prazo: float) -> None:
        fim = time.monotonic() + prazo
        while not condicao() and time.monotonic() < fim:
            time.sleep(0.01)

    def focar(self, janela: Janela) -> None:
        # O Windows reaproveita números de janela: o par com o PID é que identifica.
        if janela.pid and pid_da(janela.id) != janela.pid:
            raise OSError(f"A janela '{janela.titulo}' não existe mais.")
        if u32.IsIconic(janela.id):
            u32.ShowWindowAsync(janela.id, 9)
            self._ate(lambda: not u32.IsIconic(janela.id), 0.3)
        for _ in range(5):
            if u32.GetForegroundWindow() == janela.id:
                return
            # O Windows só aceita a troca de foco logo após uma entrada do processo.
            enviar(tecla(0x12), tecla(0x12, True))
            u32.SetForegroundWindow(janela.id)
            self._ate(lambda: u32.GetForegroundWindow() == janela.id, 0.2)
        ativa = u32.GetForegroundWindow()
        # Um diálogo aberto pela própria janela recebe o foco no lugar dela.
        if ativa != janela.id and (not ativa or u32.GetAncestor(ativa, 3) != janela.id):
            raise OSError(f"Não foi possível focar a janela '{janela.titulo}'.")
