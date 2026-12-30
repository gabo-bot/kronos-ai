"""Leitura dos elementos das janelas pela UI Automation, nativa do Windows.

Todo o COM roda em uma única thread; os métodos públicos podem ser chamados de
qualquer outra.
"""
from __future__ import annotations

import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from functools import wraps

from ...executores.base import Aplicativo, Elemento, ElementoSumiu, Tela

TIPOS = {
    50000: "botão", 50002: "caixa", 50003: "lista", 50004: "campo", 50005: "link",
    50007: "item", 50011: "menu", 50013: "opção", 50015: "deslizante", 50016: "numérico",
    50019: "aba", 50020: "texto", 50024: "nó", 50029: "linha", 50030: "documento", 50031: "botão",
}
_DOCUMENTO, _ABA = 50030, 50019
_PROPS = dict(tipo=30003, nome=30005, caixa=30001, habilitado=30010, fora=30022, foco=30008,
              codigo=30011, senha=30019, valor=30045, tem_valor=30043, marca=30086, tem_marca=30041,
              sel=30079, tem_sel=30036, exp=30070, tem_exp=30028, classe=30012)
# Da janela até a barra de endereço. As partes com a página (ContentsWebView) ficam de fora.
_MOLDURA = re.compile(r"^(BrowserRootView|NonClientView|\w*FrameView\w*|BrowserView|TopContainerView"
                      r"|\w*ToolbarView|LocationBarView)$")
_LIMITE = 1500


def _na_thread(f):
    @wraps(f)
    def chamar(self, *args):
        return self._fila.submit(tentar, self, *args).result(timeout=20)

    def tentar(self, *args):
        """Ler enquanto a janela se redesenha às vezes falha; logo depois, funciona."""
        for espera in (0.05, 0.2):
            try:
                return f(self, *args)
            except self._ErroCom:
                time.sleep(espera)
        return f(self, *args)
    return chamar


class Arvore:
    def __init__(self) -> None:
        self._fila = ThreadPoolExecutor(1, thread_name_prefix="uia")
        self._numeros: dict[tuple, int] = {}
        self._vivos: dict[int, object] = {}
        self._apps: list[Aplicativo] = []
        self._cegas: dict[int, tuple[float, float]] = {}  # janela ilegível -> (até quando supor isso, duração)
        self._enderecos: dict[int, object] = {}  # e a barra de endereço já localizada nele
        self._fila.submit(self._preparar).result()

    def _preparar(self) -> None:
        sys.coinit_flags = 0  # COM multithread, recomendado para clientes UIA
        import comtypes
        import comtypes.client

        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U

        self._U, self._ErroCom = U, comtypes.COMError
        self._uia = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
        self._uia.ConnectionTimeout = self._uia.TransactionTimeout = 5000
        self._cache = self._uia.CreateCacheRequest()
        for p in _PROPS.values():
            self._cache.AddProperty(p)
        self._tipos_uteis = self._uia.CreateOrConditionFromArray(
            [self._uia.CreatePropertyCondition(30003, t) for t in TIPOS])
        self._shell = comtypes.client.CreateObject("Shell.Application", dynamic=True)
        self._preparar_perfis(comtypes)

    def _preparar_perfis(self, comtypes) -> None:
        import ctypes
        from ctypes import wintypes

        class Chave(ctypes.Structure):
            _fields_ = [("grupo", comtypes.GUID), ("id", wintypes.DWORD)]

        class Valor(ctypes.Structure):  # PROPVARIANT
            _fields_ = [("tipo", ctypes.c_ushort), ("_r", ctypes.c_ushort * 3), ("valor", ctypes.c_void_p),
                        ("_r2", ctypes.c_void_p)]

        class Loja(comtypes.IUnknown):  # IPropertyStore
            _iid_ = comtypes.GUID("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
            _methods_ = [
                comtypes.COMMETHOD([], ctypes.HRESULT, "GetCount", (["out"], ctypes.POINTER(wintypes.DWORD))),
                comtypes.COMMETHOD([], ctypes.HRESULT, "GetAt", (["in"], wintypes.DWORD),
                                   (["out"], ctypes.POINTER(Chave))),
                comtypes.COMMETHOD([], ctypes.HRESULT, "GetValue", (["in"], ctypes.POINTER(Chave)),
                                   (["out"], ctypes.POINTER(Valor)))]

        self._ctypes, self._Loja = ctypes, Loja
        self._chave_id = Chave(comtypes.GUID("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"), 5)
        self._shell32, self._ole32 = ctypes.OleDLL("shell32"), ctypes.OleDLL("ole32")
        self._shell32.SHGetPropertyStoreForWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, ctypes.c_void_p]
        self._ole32.PropVariantClear.argtypes = [ctypes.c_void_p]

    # --- internos (já na thread COM) ------------------------------------------

    def _ler(self, e) -> Elemento:
        p = {n: e.GetCachedPropertyValue(c) for n, c in _PROPS.items()}
        chave = tuple(e.GetRuntimeId())
        numero = self._numeros.setdefault(chave, len(self._numeros) + 1)
        self._vivos[numero] = e
        marcado = None
        if p["tem_marca"]:
            marcado = p["marca"] == 1
        elif p["tem_sel"]:
            marcado = bool(p["sel"])
        senha = bool(p["senha"])
        return Elemento(
            id=numero, tipo=TIPOS.get(p["tipo"], "grupo"), nome=" ".join((p["nome"] or "").split()),
            valor=None if senha or not p["tem_valor"] else (p["valor"] or ""),
            marcado=marcado, aberto=(p["exp"] == 1) if p["tem_exp"] and p["exp"] != 3 else None,
            habilitado=bool(p["habilitado"]), visivel=not p["fora"], foco=bool(p["foco"]),
            senha=senha, caixa=tuple(int(v) for v in (p["caixa"] or (0, 0, 0, 0))),
            codigo=p["codigo"] or "")

    def _ler_solto(self, e) -> Elemento:
        """Lê sem registrar o elemento como alvo de ações."""
        vivos, self._vivos = self._vivos, {}
        try:
            return self._ler(e)
        finally:
            self._vivos = vivos

    def _achar(self, raiz, condicao) -> list:
        lista = raiz.FindAllBuildCache(4, condicao, self._cache)
        return [lista.GetElement(i) for i in range(min(lista.Length, _LIMITE))]

    def _tipo(self, tipo: int):
        return self._uia.CreatePropertyCondition(30003, tipo)

    def _pagina(self, raiz):
        """Documento web visível de um navegador, se houver."""
        for d in self._achar(raiz, self._tipo(_DOCUMENTO)):
            caixa = d.GetCachedPropertyValue(30001)
            if d.GetCachedPropertyValue(30011) == "RootWebArea" and caixa and caixa[2] > 0 \
                    and not d.GetCachedPropertyValue(30022):
                return d
        return None

    def _barra(self, raiz) -> tuple[list, list]:
        """(campo de endereço, textos antes dele) da barra de um navegador Chromium.

        A busca direta falha em algumas janelas e, em outras, traz campos da página, que poderia se
        passar pelo endereço. Aqui só se desce pelas partes do próprio navegador."""
        nav, campos, textos = self._uia.RawViewWalker, [], []

        def descer(e) -> None:
            try:
                f = nav.GetFirstChildElementBuildCache(e, self._cache)
                while f and not campos:
                    tipo, caixa = f.GetCachedPropertyValue(30003), f.GetCachedPropertyValue(30001)
                    classe = f.GetCachedPropertyValue(_PROPS["classe"]) or ""
                    if _MOLDURA.search(classe):
                        descer(f)
                    elif tipo in (50004, 50020) and caixa and caixa[2] > 0:
                        (campos if tipo == 50004 else textos).append(f)
                    f = nav.GetNextSiblingElementBuildCache(f, self._cache)
            except (self._ErroCom, ValueError):  # um item sumiu durante a leitura
                pass

        descer(raiz)
        return campos, textos

    def _vivo(self, numero: int):
        e = self._vivos.get(numero)
        if e is None:
            raise ElementoSumiu(numero)
        return e

    def _padrao(self, e, codigo: int, interface):
        p = e.GetCurrentPattern(codigo)
        return p.QueryInterface(interface) if p else None

    # --- públicos ---------------------------------------------------------------

    def cega(self, hwnd: int) -> bool:
        """A última leitura mostrou que esta janela não expõe nada. Vale por pouco tempo."""
        return time.monotonic() < self._cegas.get(hwnd, (0, 0))[0]

    def ve(self, hwnd: int) -> None:
        self._cegas.pop(hwnd, None)

    @_na_thread
    def ler(self, hwnd: int) -> Tela:
        raiz = self._uia.ElementFromHandle(hwnd)
        pagina = self._pagina(raiz)
        url = (pagina.GetCachedPropertyValue(30045) or "") if pagina is not None else ""
        self._vivos.clear()
        brutos = self._achar(raiz if pagina is None else pagina, self._tipos_uteis)
        todos = [self._ler(e) for e in brutos]
        ativos = [e for e in todos if e.tipo != "texto"
                  and (e.nome or e.valor is not None) and e.caixa[2] > 0 and e.caixa[3] > 0]
        nomes = {e.nome for e in ativos}
        blocos = [e.caixa for e in ativos if e.tipo not in ("documento",)]

        def redundante(t: Elemento) -> bool:
            cx, cy = t.centro
            return (not t.nome or t.nome in nomes or t.caixa[2] <= 0 or
                    any(x <= cx <= x + w and y <= cy <= y + h for x, y, w, h in blocos))

        uteis = {e.id for e in ativos} | {e.id for e in todos if e.tipo == "texto" and not redundante(e)}
        achados = [e for e in todos if e.id in uteis]
        if achados:
            self._cegas.pop(hwnd, None)
        else:  # pode ser só uma página carregando: supõe por pouco tempo, e por mais se repetir
            duracao = min(20, 2 * self._cegas.get(hwnd, (0, 1.5))[1])
            self._cegas[hwnd] = time.monotonic() + duracao, duracao
        return Tela(achados, url, "\n".join(f"{e.nome} {e.valor or ''}" for e in todos if e.visivel))

    @_na_thread
    def abas(self, hwnd: int) -> list[Elemento]:
        raiz = self._uia.ElementFromHandle(hwnd)
        pagina = self._pagina(raiz)
        topo = pagina.GetCachedPropertyValue(30001)[1] if pagina is not None else float("inf")
        return [e for e in map(self._ler, self._achar(raiz, self._tipo(_ABA))) if e.caixa[1] < topo]

    @_na_thread
    def atualizar(self, numero: int) -> Elemento:
        try:
            novo = self._vivo(numero).BuildUpdatedCache(self._cache)
            lido = self._ler(novo)
        except self._ErroCom:
            raise ElementoSumiu(numero) from None
        if lido.id != numero or (lido.caixa[2] <= 0 and lido.visivel):
            raise ElementoSumiu(numero)
        return lido

    @_na_thread
    def trazer(self, numero: int) -> None:
        p = self._padrao(self._vivo(numero), 10017, self._U.IUIAutomationScrollItemPattern)
        if p:
            try:
                p.ScrollIntoView()
            except self._ErroCom:
                pass  # quem chamou confere se o elemento ficou visível

    @_na_thread
    def expandir(self, numero: int) -> None:
        p = self._padrao(self._vivo(numero), 10005, self._U.IUIAutomationExpandCollapsePattern)
        if p:
            p.Expand()

    def _parentes(self, e, limite: int) -> list:
        caminho, nav = [], self._uia.ControlViewWalker
        while e and len(caminho) < limite:
            caminho.append(e)
            e = nav.GetParentElementBuildCache(e, self._cache)
        return caminho

    def _no_ponto(self, x: int, y: int):
        return self._uia.ElementFromPointBuildCache(self._U.tagPOINT(x, y), self._cache)

    @_na_thread
    def obstaculo(self, numero: int, x: int, y: int) -> str | None:
        alvo = self._vivo(numero)
        try:
            achado = self._no_ponto(x, y)
            acima = self._parentes(achado, 12)
            if any(self._uia.CompareElements(p, alvo) for p in acima):
                return None
            if any(self._uia.CompareElements(p, achado) for p in self._parentes(alvo, 12)):
                return None
        except self._ErroCom:
            return None
        nomes = [p.GetCachedPropertyValue(30005) for p in acima]
        return next((n for n in nomes if n), "outro elemento")[:80]

    @_na_thread
    def em(self, x: int, y: int) -> Elemento | None:
        """Elemento acionável sob o ponto (sobe do texto interno até o botão)."""
        try:
            caminho = [self._ler(e) for e in self._parentes(self._no_ponto(x, y), 5)]
        except self._ErroCom:
            return None
        return next((e for e in caminho if e.tipo not in ("texto", "grupo", "documento")),
                    caminho[0] if caminho else None)

    @_na_thread
    def em_foco(self) -> Elemento | None:
        try:
            return self._ler(self._uia.GetFocusedElementBuildCache(self._cache))
        except (self._ErroCom, ValueError):
            return None

    @_na_thread
    def url(self, hwnd: int) -> str | None:
        campos = self._endereco_conhecido(hwnd) if self.cega(hwnd) else []
        if not campos:
            raiz = self._uia.ElementFromHandle(hwnd)
            pagina = None if self.cega(hwnd) else self._pagina(raiz)
            if pagina is not None and pagina.GetCachedPropertyValue(30045):
                return pagina.GetCachedPropertyValue(30045)
            campos = self._barra(raiz)[0]
            if campos and pagina is None:
                self._enderecos[hwnd] = campos[0]
            campos = campos or self._achar(raiz, self._tipo(50004))
        # Sem acesso ao documento: usa a barra de endereço, desde que ninguém esteja digitando nela.
        for e in map(self._ler, campos):
            if e.senha or e.foco or not e.valor:
                return None
            v = e.valor.strip()
            if re.match(r"^[a-z-]+:", v, re.I) and not re.match(r"^[\w.-]+:\d+", v):
                return v
            return f"https://{v}" if re.match(r"^([\w-]+(\.[\w-]+)+|localhost)([:/?#]|$)", v) else None
        return None

    def _endereco_conhecido(self, hwnd: int) -> list:
        """A barra já localizada, com o valor lido agora: percorrer o navegador todo leva centenas de ms."""
        try:
            e = self._enderecos[hwnd].BuildUpdatedCache(self._cache) if hwnd in self._enderecos else None
            caixa = e and e.GetCachedPropertyValue(30001)
            if caixa and caixa[2] > 0 and not e.GetCachedPropertyValue(30022):
                return [e]
        except self._ErroCom:
            pass
        self._enderecos.pop(hwnd, None)
        return []

    @_na_thread
    def fim_da_barra(self, hwnd: int) -> int:
        """Altura, na tela, onde termina a barra de endereço; 0 se não houver."""
        campos = self._endereco_conhecido(hwnd) or self._barra(self._uia.ElementFromHandle(hwnd))[0]
        caixa = campos[0].GetCachedPropertyValue(30001) if campos else None
        return int(caixa[1] + caixa[3]) if caixa else 0

    @_na_thread
    def perfil(self, hwnd: int) -> str:
        """Identidade que o navegador dá às janelas de cada perfil (AppUserModelID da janela)."""
        p = self._ctypes.POINTER(self._Loja)()
        try:
            self._shell32.SHGetPropertyStoreForWindow(hwnd, self._ctypes.byref(self._Loja._iid_),
                                                      self._ctypes.byref(p))
            v = p.GetValue(self._ctypes.byref(self._chave_id))
            try:
                return self._ctypes.wstring_at(v.valor) if v.tipo == 31 and v.valor else ""
            finally:
                self._ole32.PropVariantClear(self._ctypes.byref(v))
        except (OSError, self._ErroCom):
            return ""

    @_na_thread
    def rotulo(self, hwnd: int) -> str:
        """Nome do perfil escrito na barra do navegador, antes do endereço. Nada da página serve."""
        try:
            raiz = self._uia.ElementFromHandle(hwnd)
            campos, textos = self._barra(raiz)
            barra = next((e.caixa for e in map(self._ler_solto, campos) if e.caixa[2] > 0), None)
            if barra is None:
                return ""
            x, y, _, h = barra
            for e in map(self._ler_solto, textos):
                if e.nome and e.caixa[2] > 0 and e.caixa[0] + e.caixa[2] <= x and y <= e.centro[1] <= y + h:
                    return e.nome[:40]
        except (self._ErroCom, ValueError):
            pass
        return ""

    @_na_thread
    def aplicativos(self) -> list[Aplicativo]:
        if not self._apps:
            itens = self._shell.NameSpace("shell:AppsFolder").Items()
            for k in range(itens.Count):
                i = itens.Item(k)
                alvo = str(i.ExtendedProperty("System.Link.TargetParsingPath") or "")
                args = str(i.ExtendedProperty("System.Link.Arguments") or "")
                exes = {a.lower().strip() for a in re.findall(r"([^\\/\"=]+\.exe)", f"{alvo} {args}", re.I)}
                self._apps.append(Aplicativo(str(i.Path), str(i.Name), frozenset(exes)))
        return self._apps

    @_na_thread
    def campo_de_arquivo(self, hwnd: int) -> tuple[Elemento, bool] | None:
        raiz = self._uia.ElementFromHandle(hwnd)
        for e in map(self._ler, self._achar(raiz, self._tipo(50004))):
            if e.codigo in ("1148", "1001"):
                return e, e.codigo == "1001"
        return None

    @_na_thread
    def aceita_varios(self, hwnd: int) -> bool | None:
        raiz = self._uia.ElementFromHandle(hwnd)
        lista = raiz.FindFirst(4, self._uia.CreateAndCondition(
            self._tipo(50008), self._uia.CreatePropertyCondition(30012, "UIItemsView")))
        return bool(lista.GetCurrentPropertyValue(30060)) if lista else None

    @_na_thread
    def escrever(self, numero: int, texto: str) -> bool:
        p = self._padrao(self._vivo(numero), 10002, self._U.IUIAutomationValuePattern)
        if not p or p.CurrentIsReadOnly:
            return False
        p.SetValue(texto)
        return True

    @_na_thread
    def explorador(self, hwnd: int) -> list[tuple[str, list[str]]]:
        abas, janelas = [], self._shell.Windows()
        for i in range(janelas.Count):
            try:
                j = janelas.Item(i)
                if j is None or int(j.HWND) != hwnd:
                    continue
                itens = j.Document.SelectedItems()
                abas.append((str(j.Document.Folder.Self.Path),
                             [str(itens.Item(k).Path) for k in range(itens.Count)]))
            except (self._ErroCom, AttributeError, TypeError):
                abas.append(("", []))  # sem leitura, a política recusa
        return abas
