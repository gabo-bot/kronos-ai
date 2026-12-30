"""Contrato entre o motor e a máquina controlada.

Para rodar em uma máquina na nuvem, implemente esta classe (por exemplo, um
cliente que fala com um serviço remoto) e registre-a em executores/__init__.py.
Motor, política, registro e cérebro continuam iguais.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from PIL.Image import Image

Continuar = Callable[[], None]


class ElementoSumiu(Exception):
    """O elemento não existe mais na janela."""


@dataclass(frozen=True)
class Janela:
    id: int
    titulo: str
    processo: str                 # nome do executável, em minúsculas, como em sistema/<nome>/regras.py
    perfil_isolado: bool = False  # navegador aberto com o perfil do agente
    classe: str = ""
    pid: int = 0
    dono: int = 0                 # janela principal a que um diálogo ou menu pertence
    perfil: str = ""              # identidade do perfil, em navegadores; não muda ao reabrir
    rotulo: str = field(default="", compare=False)  # nome ou número do perfil mostrado na janela
    minimizada: bool = field(default=False, compare=False)

    @property
    def raiz(self) -> int:
        return self.dono or self.id

    @property
    def nome_perfil(self) -> str:
        """O que a janela mostra ou, se ilegível, o fim da identidade dada pelo navegador."""
        return self.rotulo or self.perfil.removesuffix(".Default").split(".")[-1]


@dataclass(frozen=True)
class Aplicativo:
    id: str                       # identificador do programa no sistema
    nome: str
    executaveis: frozenset[str] = frozenset()  # vazio em apps da Store


@dataclass(frozen=True)
class Elemento:
    id: int                       # estável enquanto o elemento existir
    tipo: str                     # botão, campo, caixa, lista, aba...
    nome: str
    valor: str | None = None
    marcado: bool | None = None   # caixas, opções, abas e itens de lista
    aberto: bool | None = None    # listas e menus expansíveis
    habilitado: bool = True
    visivel: bool = True          # False: fora da área rolada
    foco: bool = False
    senha: bool = False
    caixa: tuple[int, int, int, int] = (0, 0, 0, 0)  # x, y, largura, altura (pixels reais)
    codigo: str = ""              # AutomationId

    @property
    def centro(self) -> tuple[int, int]:
        x, y, w, h = self.caixa
        return x + w // 2, y + h // 2


@dataclass(frozen=True)
class Tela:
    """Conteúdo de uma janela em forma de elementos."""
    elementos: list[Elemento]
    url: str = ""
    textos: str = ""      # tudo o que está escrito, inclusive o que não virou elemento
    imagem: bool = False  # a janela não expõe elementos: são textos reconhecidos na imagem (rótulos)


class Executor(ABC):
    """Coordenadas em pixels físicos, iguais às da captura (em telas Retina, o executor converte).
    "ctrl" é a tecla dos atalhos comuns, como ctrl+c: no macOS, o executor a envia como Command. `continuar` deve ser chamada durante ações
    longas; ela lança exceção quando a ação precisa ser abandonada."""

    # --- tela, mouse e teclado
    @abstractmethod
    def tamanho(self) -> tuple[int, int]: ...
    @abstractmethod
    def capturar(self) -> "Image": ...
    def bloqueado(self) -> bool:
        """O computador está na tela de bloqueio?"""
        return False

    def capturar_parte(self, caixa: tuple[int, int, int, int]) -> "Image":
        """Só essa região (x, y, x2, y2), que é bem mais rápida que a tela toda."""
        return self.capturar().crop(caixa)

    def miniatura(self) -> "Image | None":
        """Tela em tons de cinza e reduzida, rápida de obter, só para perceber mudanças."""
        return None

    def texto_em(self, caixa: tuple[int, int, int, int]) -> str:
        """Texto reconhecido na imagem desse trecho da tela; vazio se não houver."""
        return ""

    @abstractmethod
    def mover(self, x: int, y: int) -> None: ...
    @abstractmethod
    def clicar(self, x: int, y: int, botao: str, vezes: int) -> None: ...
    @abstractmethod
    def rolar(self, x: int, y: int, direcao: str, passos: int) -> None: ...
    @abstractmethod
    def digitar(self, texto: str, continuar: Continuar, pausa: float = 0.01, lote: int = 1) -> None:
        """Envia `lote` letras de cada vez; chama continuar() antes de cada lote."""
    @abstractmethod
    def pressionar(self, teclas: list[str]) -> None: ...
    @abstractmethod
    def soltar_tudo(self) -> None:
        """Solta teclas e botões que possam ter ficado pressionados."""

    # --- janelas e aplicativos
    @abstractmethod
    def aplicativos(self) -> list[Aplicativo]:
        """Programas instalados, como no menu Iniciar."""
    @abstractmethod
    def abrir_aplicativo(self, app: Aplicativo, continuar: Continuar) -> Janela:
        """Abre, ou traz a janela já aberta, e devolve uma janela comprovadamente do programa."""
    @abstractmethod
    def abrir_url(self, url: str, continuar: Continuar) -> None: ...
    @abstractmethod
    def abrir_pasta(self, pasta: str, continuar: Continuar) -> None: ...
    @abstractmethod
    def abrir_arquivo(self, arquivo: str, continuar: Continuar) -> Janela:
        """Abre no programa padrão e devolve a janela que veio para a frente."""
    @abstractmethod
    def janela_ativa(self) -> Janela | None: ...
    @abstractmethod
    def janela_em(self, x: int, y: int) -> Janela | None: ...
    @abstractmethod
    def listar_janelas(self) -> list[Janela]:
        """Todas as janelas abertas neste instante, uma a uma, inclusive minimizadas."""
    @abstractmethod
    def focar(self, janela: Janela) -> None:
        """Traz exatamente esta janela para a frente, ou lança OSError."""

    @abstractmethod
    def url(self, janela: Janela) -> str | None:
        """Endereço da página à mostra em um navegador; None se não der para confirmar."""

    # --- elementos da interface
    @abstractmethod
    def elementos(self, janela: Janela) -> Tela: ...
    @abstractmethod
    def abas(self, janela: Janela) -> list[Elemento]: ...
    @abstractmethod
    def atualizar(self, id: int) -> Elemento:
        """Estado atual do elemento. Lança ElementoSumiu."""
    @abstractmethod
    def trazer(self, id: int) -> None:
        """Rola até o elemento ficar visível."""
    @abstractmethod
    def abrir_lista(self, id: int) -> None: ...
    @abstractmethod
    def obstaculo(self, id: int, x: int, y: int) -> str | None:
        """Nome do que cobre o elemento nesse ponto, ou None se estiver livre."""
    @abstractmethod
    def elemento_em(self, x: int, y: int) -> Elemento | None: ...
    @abstractmethod
    def elemento_em_foco(self) -> Elemento | None: ...

    # --- arquivos e área de transferência
    @abstractmethod
    def dialogo_de_arquivo(self, janela: Janela) -> tuple[Elemento, bool] | None:
        """(campo do nome, é_salvar) se a janela for um diálogo Abrir/Salvar."""
    def dialogo_aceita_varios(self, janela: Janela) -> bool | None:
        """Se o diálogo Abrir permite selecionar vários arquivos. None: não foi possível saber."""
        return None
    def escrever_campo(self, id: int, texto: str) -> bool:
        """Põe o texto no campo de uma vez, sem digitar. False se não der; quem chamou digita."""
        return False
    @abstractmethod
    def explorador(self, janela: Janela) -> list[tuple[str, list[str]]]:
        """(pasta, itens selecionados) de cada aba da janela do Explorador."""
    @abstractmethod
    def ler_area(self) -> str | None: ...
    @abstractmethod
    def escrever_area(self, texto: str) -> None: ...
    @abstractmethod
    def versao_area(self) -> int:
        """Muda sempre que o conteúdo da área de transferência muda."""

    @abstractmethod
    def perguntar(self, texto: str, continuar: Continuar) -> bool:
        """Pergunta Sim/Não ao usuário. Sem resposta clara, devolve False."""
