"""Conteúdo das janelas: pela UI Automation ou, quando ela nada informa, pelo texto da imagem."""
from __future__ import annotations

import ctypes
from ctypes import wintypes

from ...executores.base import Elemento, ElementoSumiu, Janela, Tela
from .api import u32
from .ocr import OcrIndisponivel, Trecho
from .regras import NAVEGADORES

ROTULO = 1_000_000  # os textos lidos da imagem têm números a partir deste


class Elementos:
    def url(self, janela: Janela) -> str | None:
        return self._arvore.url(janela.id)

    def elementos(self, janela: Janela) -> Tela:
        if not self._arvore.cega(janela.id):
            tela = self._arvore.ler(janela.id)
            if janela.perfil_isolado:  # o navegador do agente sempre expõe a página: vazia, só está carregando
                self._arvore.ve(janela.id)
                return tela
            if tela.elementos:
                return tela
        return self._ler_imagem(janela)

    # --- janelas que não expõem elementos: textos reconhecidos na imagem

    def _reconhecer(self, caixa: tuple[int, int, int, int], escala: int = 1) -> list[Trecho]:
        """Trechos de texto nessa região da tela (x, y, x2, y2), já em pixels da tela."""
        w, h = self.tamanho()
        x, y, x2, y2 = max(0, caixa[0]), max(0, caixa[1]), min(w, caixa[2]), min(h, caixa[3])
        if self._leitor is None or x2 - x < 8 or y2 - y < 8:
            return []
        imagem = self.capturar_parte((x, y, x2, y2))
        if escala > 1:
            imagem = imagem.resize((imagem.width * escala, imagem.height * escala))
        try:
            lidos = self._leitor.ler(imagem)
        except OcrIndisponivel:
            self._leitor = None
            return []
        return [Trecho(t.texto, (x + t.caixa[0] // escala, y + t.caixa[1] // escala, t.caixa[2] // escala,
                                 t.caixa[3] // escala)) for t in lidos]

    def texto_em(self, caixa: tuple[int, int, int, int]) -> str:
        return "\n".join(t.texto for t in self._reconhecer(caixa, 2))

    def _ler_imagem(self, janela: Janela) -> Tela:
        r = wintypes.RECT()
        u32.GetWindowRect(janela.id, ctypes.byref(r))
        lugar = (janela.id, r.left, r.top, r.right, r.bottom)
        if janela.processo in NAVEGADORES and lugar not in self._topos:
            # As abas e o endereço não são da página.
            fim = self._arvore.fim_da_barra(janela.id)
            self._topos = {lugar: fim + 6 if fim else r.top}
        antigos = {}
        for i, t in self._trechos.items():
            antigos.setdefault(t.texto, []).append((i, t.caixa))
        self._trechos = {}
        for t in self._reconhecer((r.left, self._topos.get(lugar, r.top), r.right, r.bottom)):
            # O mesmo texto, no mesmo lugar, mantém o número.
            igual = next((i for i, c in antigos.get(t.texto, ()) if i not in self._trechos
                          and abs(c[0] - t.caixa[0]) <= 8 and abs(c[1] - t.caixa[1]) <= 8), None)
            if igual is None:
                igual = self._proximo_rotulo = self._proximo_rotulo + 1
            self._trechos[igual] = t
        return Tela([self._rotulo(i, t) for i, t in self._trechos.items()], "",
                    "\n".join(t.texto for t in self._trechos.values()), True)

    @staticmethod
    def _rotulo(i: int, t: Trecho) -> Elemento:
        return Elemento(i, "rótulo", t.texto, caixa=t.caixa)

    def _rotulo_no_ponto(self, x: int, y: int) -> Elemento | None:
        """O que está escrito no botão sob o ponto: o texto tocado ou o mais próximo na mesma linha."""
        perto = []
        for t in self._reconhecer((x - 200, y - 26, x + 200, y + 26), 2):
            tx, ty, w, h = t.caixa
            dx, dy = max(tx - x, x - tx - w, 0), max(ty - y, y - ty - h, 0)
            if dx <= 90 and dy <= 14:
                perto.append((dx + 3 * dy, t))
        return self._rotulo(0, min(perto, key=lambda p: p[0])[1]) if perto else None

    def abas(self, janela: Janela) -> list[Elemento]:
        return self._arvore.abas(janela.id)

    def atualizar(self, id: int) -> Elemento:
        if id > ROTULO:
            t = self._trechos.get(id)
            if t is None:
                raise ElementoSumiu(id)
            x, y, w, h = t.caixa
            for novo in self._reconhecer((x - 40, y - 16, x + w + 40, y + h + 16), 2):
                if novo.texto == t.texto and abs(novo.caixa[0] - x) <= 12 and abs(novo.caixa[1] - y) <= 8:
                    return self._rotulo(id, t)
            raise ElementoSumiu(id)  # rolou, mudou ou foi coberto: quem chamou precisa procurar de novo
        return self._arvore.atualizar(id)

    def trazer(self, id: int) -> None:
        if id > ROTULO:
            return
        self._arvore.trazer(id)

    def abrir_lista(self, id: int) -> None:
        self._arvore.expandir(id)

    def obstaculo(self, id: int, x: int, y: int) -> str | None:
        if id > ROTULO:
            return None  # atualizar() acabou de ler o texto nesse lugar
        return self._arvore.obstaculo(id, x, y)

    def elemento_em(self, x: int, y: int) -> Elemento | None:
        e = self._arvore.em(x, y)
        if e is None or e.tipo in ("grupo", "documento") and not (e.nome and e.tipo == "grupo"):
            # A janela não diz o que há ali: lê o que está escrito, para as confirmações valerem também nela.
            return self._rotulo_no_ponto(x, y) or e
        return e

    def elemento_em_foco(self) -> Elemento | None:
        return self._arvore.em_foco()

    def dialogo_de_arquivo(self, janela: Janela) -> tuple[Elemento, bool] | None:
        return self._arvore.campo_de_arquivo(janela.id) if janela.classe == "#32770" else None

    def dialogo_aceita_varios(self, janela: Janela) -> bool | None:
        return self._arvore.aceita_varios(janela.id)

    def escrever_campo(self, id: int, texto: str) -> bool:
        return self._arvore.escrever(id, texto)

    def explorador(self, janela: Janela) -> list[tuple[str, list[str]]]:
        return self._arvore.explorador(janela.id)
