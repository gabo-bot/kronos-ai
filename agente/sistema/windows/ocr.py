"""Leitura de texto em imagens com o reconhecedor que já vem no Windows (Windows.Media.Ocr).

Serve às janelas que não expõem os elementos, como navegadores abertos sem acessibilidade. Nada sai do
computador. As chamadas são feitas direto na interface binária (ABI) do Windows, sem dependências.
"""
from __future__ import annotations

import ctypes
import threading
import time
from ctypes import wintypes
from dataclasses import dataclass

from PIL import Image

_P = ctypes.c_void_p
_FUNCOES: dict[tuple, object] = {}


class _GUID(ctypes.Structure):
    _fields_ = [("a", wintypes.DWORD), ("b", wintypes.WORD), ("c", wintypes.WORD), ("d", ctypes.c_ubyte * 8)]


class _RECT(ctypes.Structure):
    _fields_ = [("x", ctypes.c_float), ("y", ctypes.c_float), ("w", ctypes.c_float), ("h", ctypes.c_float)]


@dataclass(frozen=True)
class Trecho:
    """Palavras próximas na mesma linha, em pixels da imagem lida."""
    texto: str
    caixa: tuple[int, int, int, int]


class OcrIndisponivel(Exception):
    """Windows sem um idioma com reconhecimento de texto instalado."""


def _chamar(obj: _P, posicao: int, *args, tipos: tuple = ()) -> None:
    """Método da tabela virtual; 0 a 5 são de IUnknown e IInspectable. Erros viram OSError."""
    chave = (posicao, tipos)
    if chave not in _FUNCOES:
        _FUNCOES[chave] = ctypes.WINFUNCTYPE(ctypes.HRESULT, _P, *tipos)
    tabela = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(_P)))[0]
    _FUNCOES[chave](tabela[posicao])(obj, *args)


def _obter(obj: _P, posicao: int, *args, tipos: tuple = ()) -> _P:
    saida = _P()
    _chamar(obj, posicao, *args, ctypes.byref(saida), tipos=(*tipos, _P))
    return saida


def _soltar(*objetos: _P | None) -> None:
    for o in objetos:
        if o:
            tabela = ctypes.cast(o, ctypes.POINTER(ctypes.POINTER(_P)))[0]
            ctypes.WINFUNCTYPE(ctypes.c_ulong, _P)(tabela[2])(o)


class LeitorDeTexto:
    def __init__(self) -> None:
        self._trava, self._pronto = threading.Lock(), False

    def _preparar(self) -> None:
        self._rt, ole = ctypes.OleDLL("combase"), ctypes.OleDLL("ole32")
        try:
            self._rt.RoInitialize(1)
        except OSError:
            pass  # a thread já usa COM
        self._texto = ctypes.WinDLL("combase").WindowsGetStringRawBuffer
        self._texto.restype, self._texto.argtypes = _P, [_P, ctypes.POINTER(wintypes.UINT)]
        self._rt.WindowsDeleteString.argtypes = [_P]
        self._guid = ole.CLSIDFromString
        motor = self._fabrica("Windows.Media.Ocr.OcrEngine", "{5BFFA85A-3384-3540-9940-699120D428A8}")
        self._motor = _obter(motor, 10)  # TryCreateFromUserProfileLanguages
        if not self._motor:
            raise OcrIndisponivel("O Windows não tem reconhecimento de texto para o idioma do usuário.")
        self._bitmaps = self._fabrica("Windows.Graphics.Imaging.SoftwareBitmap",
                                      "{DF0385DB-672F-4A9D-806E-C2442F343E86}")
        self._buffers = self._fabrica("Windows.Storage.Streams.Buffer", "{71AF914D-C10F-484B-BC50-14BC623B3A27}")
        self._iid_bytes = self._iid("{905A0FEF-BC53-11DF-8C49-001E4FC686DA}")   # IBufferByteAccess
        self._iid_async = self._iid("{00000036-0000-0000-C000-000000000046}")   # IAsyncInfo
        self._pronto = True

    def _iid(self, texto: str) -> _GUID:
        g = _GUID()
        self._guid(ctypes.c_wchar_p(texto), ctypes.byref(g))
        return g

    def _fabrica(self, classe: str, iid: str) -> _P:
        nome, saida = _P(), _P()
        self._rt.WindowsCreateString(ctypes.c_wchar_p(classe), len(classe), ctypes.byref(nome))
        try:
            self._rt.RoGetActivationFactory(nome, ctypes.byref(self._iid(iid)), ctypes.byref(saida))
        finally:
            self._rt.WindowsDeleteString(nome)
        return saida

    def _interface(self, obj: _P, iid: _GUID) -> _P:
        return _obter(obj, 0, ctypes.byref(iid), tipos=(_P,))

    def ler(self, imagem: Image.Image) -> list[Trecho]:
        with self._trava:
            if not self._pronto:
                self._preparar()
            return self._ler(imagem)

    def _ler(self, imagem: Image.Image) -> list[Trecho]:
        cinza = imagem.convert("L")
        w, h = cinza.size
        dados = cinza.tobytes()
        buffer = bytes_ = bitmap = operacao = info = resultado = linhas = None
        try:
            buffer = _obter(self._buffers, 6, len(dados), tipos=(wintypes.UINT,))
            _chamar(buffer, 8, len(dados), tipos=(wintypes.UINT,))
            bytes_ = self._interface(buffer, self._iid_bytes)
            destino = _P()
            _chamar(bytes_, 3, ctypes.byref(destino), tipos=(_P,))
            ctypes.memmove(destino, dados, len(dados))
            bitmap = _obter(self._bitmaps, 9, buffer, 62, w, h,  # 62: cinza, 8 bits
                            tipos=(_P, ctypes.c_int, ctypes.c_int, ctypes.c_int))
            operacao = _obter(self._motor, 6, bitmap, tipos=(_P,))
            info, estado = self._interface(operacao, self._iid_async), ctypes.c_int()
            fim = time.monotonic() + 5
            while True:
                _chamar(info, 7, ctypes.byref(estado), tipos=(_P,))
                if estado.value:
                    break
                if time.monotonic() > fim:
                    _chamar(info, 9)
                    raise OSError("A leitura de texto da tela demorou demais.")
                time.sleep(0.004)
            resultado = _obter(operacao, 8)
            linhas = _obter(resultado, 6)
            return [t for i in range(self._quantos(linhas)) for t in self._linha(linhas, i)]
        finally:
            _soltar(linhas, resultado, info, operacao, bitmap, bytes_, buffer)

    @staticmethod
    def _quantos(lista: _P) -> int:
        n = wintypes.UINT()
        _chamar(lista, 7, ctypes.byref(n), tipos=(_P,))
        return n.value

    def _linha(self, linhas: _P, i: int) -> list[Trecho]:
        """O Windows junta em uma linha tudo o que está na mesma altura; um espaço largo separa botões e colunas."""
        linha = _obter(linhas, 6, i, tipos=(wintypes.UINT,))
        palavras = _obter(linha, 6)
        grupos: list[list[tuple[str, float, float, float, float]]] = []
        try:
            for k in range(self._quantos(palavras)):
                p = _obter(palavras, 6, k, tipos=(wintypes.UINT,))
                try:
                    r = _RECT()
                    _chamar(p, 6, ctypes.byref(r), tipos=(_P,))
                    nome, n = _obter(p, 7), wintypes.UINT()
                    texto = ctypes.wstring_at(self._texto(nome, ctypes.byref(n)), n.value)
                    self._rt.WindowsDeleteString(nome)
                finally:
                    _soltar(p)
                if grupos:
                    _, x, _, largura, altura = grupos[-1][-1]
                    if r.x - (x + largura) <= 0.9 * max(altura, r.h):
                        grupos[-1].append((texto, r.x, r.y, r.w, r.h))
                        continue
                grupos.append([(texto, r.x, r.y, r.w, r.h)])
        finally:
            _soltar(palavras, linha)
        saida = []
        for g in grupos:
            x, y = min(p[1] for p in g), min(p[2] for p in g)
            saida.append(Trecho(" ".join(p[0] for p in g), (
                round(x), round(y), round(max(p[1] + p[3] for p in g) - x), round(max(p[2] + p[4] for p in g) - y))))
        return saida
