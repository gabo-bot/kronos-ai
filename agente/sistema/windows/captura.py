"""Capturas pedidas pelo usuário no menu +. Não passam pelo motor: quem escolhe é ele, e o agente só
recebe a imagem que for enviada."""
from __future__ import annotations

import ctypes
import gc
import threading
import time
from ctypes import wintypes

from PIL import Image, ImageEnhance, ImageGrab

_u32, _gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
_dwm, _shcore = ctypes.WinDLL("dwmapi"), ctypes.WinDLL("shcore")
for _f, _args, _r in (
        (_u32.MonitorFromWindow, [wintypes.HWND, wintypes.DWORD], wintypes.HANDLE),
        (_u32.GetMonitorInfoW, [wintypes.HANDLE, ctypes.c_void_p], wintypes.BOOL),
        (_u32.GetWindowRect, [wintypes.HWND, ctypes.c_void_p], wintypes.BOOL),
        (_u32.GetWindowDC, [wintypes.HWND], wintypes.HDC),
        (_u32.ReleaseDC, [wintypes.HWND, wintypes.HDC], ctypes.c_int),
        (_u32.PrintWindow, [wintypes.HWND, wintypes.HDC, wintypes.UINT], wintypes.BOOL),
        (_u32.GetDpiForWindow, [wintypes.HWND], wintypes.UINT),
        (_u32.IsIconic, [wintypes.HWND], wintypes.BOOL),
        (_u32.IsWindow, [wintypes.HWND], wintypes.BOOL),
        (_u32.ShowWindow, [wintypes.HWND, ctypes.c_int], wintypes.BOOL),
        (_shcore.GetDpiForMonitor, [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p], ctypes.c_long),
        (_gdi.CreateCompatibleDC, [wintypes.HDC], wintypes.HDC),
        (_gdi.CreateCompatibleBitmap, [wintypes.HDC, ctypes.c_int, ctypes.c_int], wintypes.HBITMAP),
        (_gdi.SelectObject, [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ),
        (_gdi.GetDIBits, [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
                          ctypes.c_void_p, wintypes.UINT], ctypes.c_int),
        (_gdi.DeleteObject, [wintypes.HGDIOBJ], wintypes.BOOL),
        (_gdi.DeleteDC, [wintypes.HDC], wintypes.BOOL)):
    _f.argtypes, _f.restype = _args, _r

Area = tuple[int, int, int, int]


def monitor(hwnd: int) -> Area:
    """Limites do monitor em que a janela está. Deve ser chamado antes de minimizá-la."""
    class Info(ctypes.Structure):
        _fields_ = [("tamanho", wintypes.DWORD), ("tela", wintypes.RECT), ("util", wintypes.RECT),
                    ("marcas", wintypes.DWORD)]
    i = Info(tamanho=ctypes.sizeof(Info))
    _u32.GetMonitorInfoW(_u32.MonitorFromWindow(hwnd, 2), ctypes.byref(i))
    return i.tela.left, i.tela.top, i.tela.right, i.tela.bottom


def tela(area: Area) -> Image.Image:
    return ImageGrab.grab(area, all_screens=True).convert("RGB")


def janela(hwnd: int) -> Image.Image:
    """A janela inteira, mesmo atrás de outras. Se estiver minimizada, é mostrada só durante a captura."""
    if not _u32.IsWindow(hwnd):
        raise ValueError("Esta janela não está mais aberta.")
    minimizada = bool(_u32.IsIconic(hwnd))
    if minimizada:
        _u32.ShowWindow(hwnd, 4)  # sem tomar o foco
        time.sleep(0.7)
    try:
        imagem = _imprimir(hwnd)
        if imagem.convert("L").getextrema()[1] < 8:  # alguns programas só se desenham na tela
            raise ValueError("Esta janela não permite a captura. Deixe-a visível e use Capturar região da tela.")
        return imagem
    finally:
        if minimizada:
            _u32.ShowWindow(hwnd, 7)


def _imprimir(hwnd: int) -> Image.Image:
    r, v = wintypes.RECT(), wintypes.RECT()
    _u32.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.right - r.left, r.bottom - r.top
    if w < 8 or h < 8:
        raise ValueError("Esta janela não tem conteúdo para capturar.")
    origem = _u32.GetWindowDC(hwnd)
    memoria, mapa = _gdi.CreateCompatibleDC(origem), _gdi.CreateCompatibleBitmap(origem, w, h)
    antigo = _gdi.SelectObject(memoria, mapa)
    try:
        _u32.PrintWindow(hwnd, memoria, 2)  # inclui o que é desenhado pela placa de vídeo
        _gdi.SelectObject(memoria, antigo)
        cabecalho = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16)
        dados = ctypes.create_string_buffer(w * h * 4)
        if not _gdi.GetDIBits(origem, mapa, 0, h, dados, cabecalho, 0):
            raise ValueError("Não foi possível capturar esta janela.")
    finally:
        _gdi.DeleteObject(mapa)
        _gdi.DeleteDC(memoria)
        _u32.ReleaseDC(hwnd, origem)
    imagem, e = Image.frombuffer("RGB", (w, h), dados, "raw", "BGRX", 0, 1), _escala(hwnd)
    # Sem a borda invisível que o Windows põe em volta das janelas.
    if _dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(v), 16) == 0 and v.right > v.left:
        r.right, r.bottom = min(r.right, v.right), min(r.bottom, v.bottom)
    else:
        v = r
    return imagem.crop(tuple(round(max(0, n) * e) for n in (
        v.left - r.left, v.top - r.top, r.right - r.left, r.bottom - r.top)))


def _escala(hwnd: int) -> float:
    """Programas antigos se desenham menores e o Windows os amplia depois, na tela."""
    x, y = wintypes.UINT(), wintypes.UINT()
    if _shcore.GetDpiForMonitor(_u32.MonitorFromWindow(hwnd, 2), 0, ctypes.byref(x), ctypes.byref(y)) or not x.value:
        return 1.0
    return min(1.0, _u32.GetDpiForWindow(hwnd) / x.value)


def regiao(area: Area, prazo: float = 120, ao_abrir=None) -> Image.Image | None:
    """Congela a tela e deixa o usuário marcar um retângulo. None se ele desistir."""
    foto, escolha = tela(area), []

    def rodar() -> None:
        try:
            _marcar(foto, area, prazo, escolha, ao_abrir)
        finally:  # o Tk exige que seus objetos sejam liberados na thread que os criou
            gc.collect()
            gc.enable()
    t = threading.Thread(target=rodar, daemon=True)
    t.start()
    t.join(prazo + 10)
    return foto.crop(escolha[0]) if escolha else None


def _marcar(foto: Image.Image, area: Area, prazo: float, escolha: list, ao_abrir) -> None:
    import tkinter as tk

    from PIL import ImageTk

    raiz = tk.Tk()
    raiz.withdraw()
    raiz.overrideredirect(True)
    w, h = foto.size
    raiz.geometry(f"{w}x{h}+{area[0]}+{area[1]}")
    raiz.attributes("-topmost", True)
    quadro = tk.Canvas(raiz, width=w, height=h, highlightthickness=0, cursor="crosshair", bg="black")
    quadro.pack()
    escura, clara = ImageTk.PhotoImage(ImageEnhance.Brightness(foto).enhance(0.45), master=raiz), [None]
    quadro.create_image(0, 0, image=escura, anchor="nw")
    recorte = quadro.create_image(0, 0, anchor="nw")
    borda = quadro.create_rectangle(0, 0, 0, 0, outline="white", width=1, state="hidden")
    aviso = quadro.create_text(w // 2, 44, text="Arraste para marcar a região. Esc cancela.", fill="white",
                               font=("Segoe UI", 13))
    inicio: list[tuple[int, int]] = []

    def caixa(e) -> Area:
        (x, y), x2, y2 = inicio[0], min(max(e.x, 0), w), min(max(e.y, 0), h)
        return min(x, x2), min(y, y2), max(x, x2), max(y, y2)

    def apertar(e) -> None:
        inicio[:] = [(e.x, e.y)]
        quadro.itemconfigure(aviso, state="hidden")

    def arrastar(e) -> None:
        if inicio and (c := caixa(e))[2] > c[0] and c[3] > c[1]:
            clara[0] = ImageTk.PhotoImage(foto.crop(c), master=raiz)
            quadro.itemconfigure(recorte, image=clara[0])
            quadro.coords(recorte, c[0], c[1])
            quadro.coords(borda, c[0], c[1], c[2] - 1, c[3] - 1)
            quadro.itemconfigure(borda, state="normal")

    def fechar(*_) -> None:
        gc.disable()  # até a coleta feita por regiao(), nesta mesma thread
        raiz.destroy()

    def soltar(e) -> None:
        if inicio:
            c = caixa(e)
            if c[2] - c[0] >= 8 and c[3] - c[1] >= 8:
                escolha.append(c)
                fechar()
            else:  # um clique sem arrastar: deixa tentar de novo
                inicio.clear()

    quadro.bind("<ButtonPress-1>", apertar)
    quadro.bind("<B1-Motion>", arrastar)
    quadro.bind("<ButtonRelease-1>", soltar)
    raiz.bind("<Escape>", fechar)
    quadro.bind("<ButtonPress-3>", fechar)
    raiz.after(int(prazo * 1000), fechar)
    raiz.deiconify()
    raiz.lift()
    raiz.focus_force()
    if ao_abrir:
        raiz.after(150, lambda: ao_abrir(raiz, quadro))
    raiz.mainloop()
