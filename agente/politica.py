"""Regras aplicadas em código, fora do alcance do modelo."""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlsplit

from .config import RAIZ, Config
from .executores.base import Aplicativo, Elemento, Janela
from .permissoes import BLOQUEADO, PERMITIDO, Permissoes
from .sistema import regras

APP_PROIBIDO, EXTENSOES_EXECUTAVEIS = regras.APP_PROIBIDO, regras.EXTENSOES_EXECUTAVEIS
CLASSES_EXPLORADOR, MENUS_EXPLORADOR = regras.CLASSES_EXPLORADOR, regras.MENUS_EXPLORADOR
EXPLORADOR, NAVEGADORES = regras.EXPLORADOR, regras.NAVEGADORES
PROCESSOS_PROIBIDOS, TECLAS_PROIBIDAS = regras.PROCESSOS_PROIBIDOS, regras.TECLAS_PROIBIDAS

ESQUEMAS_PROIBIDOS = ("javascript:", "file:", "data:", "chrome:", "edge:", "about:", "view-source:")
PAGINAS_VAZIAS = ("chrome://newtab", "chrome://new-tab-page", "edge://newtab", "about:blank",
                  "about:newtab", "about:home")
EXTENSOES_ABRIVEIS = {".txt", ".md", ".csv", ".log", ".json", ".pdf", ".png", ".jpg", ".jpeg",
                      ".gif", ".bmp", ".webp", ".mp4", ".mov", ".mp3", ".wav", ".docx", ".xlsx",
                      ".pptx", ".odt", ".ods", ".rtf", ".zip"}


# Os termos destes sites restringem o acesso automatizado. Em qualquer navegador, o agente só os usa
# depois que o usuário, avisado disso, autoriza; a resposta vale para o domínio todo.
SITES_COM_AVISO = {"facebook.com": "Meta", "fb.com": "Meta", "instagram.com": "Meta", "meta.com": "Meta"}
# Nas páginas desses sites, quem decide é o endereço, e não o título.
_TITULOS_DE_SITE = {"gerenciador de anúncios", "ads manager", "business suite"}
# Neles, ligar uma campanha gasta dinheiro sem passar por um botão Publicar: costuma ser uma chave.
_ATIVACAO = re.compile(r"\b(des)?ativ(ar|ad[oa])\b|\bligar\b|\bon\s*/\s*off\b|\bturn (on|off)\b|\b(de)?activate\b", re.I)


def _site_com_aviso(host: str) -> str | None:
    return next((s for s in SITES_COM_AVISO if host == s or host.endswith("." + s)), None)


NA_CONVERSA, SEMPRE = "Nesta conversa", "Sempre"
SO_JANELA, SEMPRE_PERFIL, TODAS = "Só esta janela", "Sempre este perfil", "Todas do programa"


def nome_janela(j: Janela) -> str:
    """Como a janela é apresentada ao usuário e ao modelo."""
    perfil = f"perfil {j.nome_perfil}, " if j.nome_perfil else ""
    return f'"{j.titulo or "(sem título)"}" ({perfil}{j.processo}, PID {j.pid})'


def chave_da_janela(j: Janela) -> str:
    return f"{j.processo}|{j.pid}:{j.raiz}"


def chave_do_perfil(j: Janela) -> str | None:
    return f"{j.processo}|{j.perfil}" if j.perfil else None


class AcaoBloqueada(Exception):
    """A ação viola a política. O agente recebe o motivo e pode seguir outro caminho."""


class FaltaPermissao(AcaoBloqueada):
    """Bloqueada só porque o usuário ainda não autorizou; pode ser perguntado."""

    def __init__(self, tipo: str, chave: str, valor: str, pergunta: str,
                 opcoes: dict[str, tuple[str, str, str, bool]] | None = None):
        super().__init__(f"Sem autorização do usuário: {chave}")
        self.tipo, self.chave, self.valor, self.pergunta = tipo, chave, valor, pergunta
        # resposta -> o que ela libera: (tipo, chave, valor, sempre)
        self.opcoes = opcoes or {NA_CONVERSA: (tipo, chave, valor, False), SEMPRE: (tipo, chave, valor, True)}


def checar_pasta_liberavel(caminho: str | Path) -> Path:
    """Vale também para o que o usuário escolhe na interface."""
    p = Path(caminho)
    if not p.is_absolute() or str(p).startswith("\\\\"):
        raise AcaoBloqueada("Informe o caminho local completo.")
    p = p.resolve()
    proprios = p == RAIZ or RAIZ in p.parents
    if proprios and not (p == RAIZ / "arquivos" or RAIZ / "arquivos" in p.parents):
        raise AcaoBloqueada("A pasta do próprio agente não pode ser liberada.")
    if any(p == x or x in p.parents for x in regras.pastas_proibidas()):
        raise AcaoBloqueada("Pastas do sistema e de dados de programas não podem ser liberadas.")
    casa = Path.home()
    if casa in p.parents and p.relative_to(casa).parts[0].startswith("."):
        raise AcaoBloqueada("Pastas de credenciais e configurações não podem ser liberadas.")
    if p == casa or p in casa.parents or p.parent == p:
        raise AcaoBloqueada("Escolha uma pasta específica, não a unidade ou a pasta do usuário inteira.")
    return p


class Politica:
    def __init__(self, config: Config, permissoes: Permissoes):
        self.permissoes = permissoes
        self.titulos = [t.lower() for t in config.titulos_bloqueados]
        self._sensiveis = self._expressao(config.palavras_sensiveis)
        self._criticas = self._expressao(config.palavras_criticas)

    @staticmethod
    def _expressao(palavras: list[str]) -> re.Pattern:
        return re.compile(r"(?<!\w)(" + "|".join(map(re.escape, palavras)) + r")(?!\w)" if palavras
                          else r"(?!)", re.IGNORECASE)

    # --- aplicativos e janelas ---------------------------------------------------

    def janela_permitida(self, janela: Janela | None, trabalho: Janela | None = None) -> bool:
        try:
            self.checar_janela(janela, trabalho)
            return True
        except AcaoBloqueada:
            return False

    def autorizada(self, j: Janela) -> bool:
        """Pelo programa inteiro, pelo perfil ou só por esta janela."""
        return j.processo not in PROCESSOS_PROIBIDOS and (
            j.perfil_isolado or self.permissoes.tem("aplicativos", j.processo)
            or self.permissoes.tem("janelas", chave_da_janela(j))
            or bool(j.perfil) and self.permissoes.tem("janelas", chave_do_perfil(j)))

    def checar_janela(self, janela: Janela | None, trabalho: Janela | None = None) -> None:
        """Pode agir nela e ler o conteúdo? `trabalho` é a janela em uso: menus soltos do mesmo
        processo, que não têm título nem dono, seguem as regras dela."""
        self.checar_programa(janela, trabalho)
        self.checar_titulo(janela if janela.titulo or trabalho is None else trabalho)

    def checar_programa(self, janela: Janela | None, trabalho: Janela | None = None) -> None:
        """Pode ser trazida para a frente?"""
        nome = janela.processo if janela and janela.processo else "desconhecida"
        menu = bool(janela and trabalho and not janela.titulo and janela.processo == trabalho.processo
                    and janela.pid == trabalho.pid)
        if janela is None or not (self.autorizada(janela) or menu and self.autorizada(trabalho)):
            raise AcaoBloqueada(
                f"A janela alvo ({nome}) não está entre as autorizadas. Use abrir, focar_janela ou, para "
                "uma janela já aberta, pedir_acesso.")
        if nome == EXPLORADOR and janela.classe not in CLASSES_EXPLORADOR | MENUS_EXPLORADOR:
            raise AcaoBloqueada("Área de trabalho, menu Iniciar e barra de tarefas não são permitidos.")

    def checar_titulo(self, janela: Janela, sem_endereco: bool = False) -> None:
        titulo = janela.titulo.lower()
        for termo in self.titulos:
            if termo in titulo and (sem_endereco or janela.processo not in NAVEGADORES or termo not in _TITULOS_DE_SITE):
                raise AcaoBloqueada(f"Janela em área bloqueada (o título contém '{termo}').")

    @staticmethod
    def checar_pedido_proibido(processo: str) -> None:
        if processo in PROCESSOS_PROIBIDOS:
            raise AcaoBloqueada(f"{processo} não pode ser liberado para o agente.")

    def checar_pedido_de_acesso(self, processo: str) -> None:
        self.checar_pedido_proibido(processo)
        if not self.permissoes.tem("aplicativos", processo):
            extra = ("\n\nÉ o seu navegador pessoal, com os seus logins. Cada site ainda dependerá de "
                     "autorização própria.") if processo in NAVEGADORES else ""
            raise FaltaPermissao("aplicativos", processo, processo.removesuffix(".exe").capitalize(),
                                 f"Permitir que o agente controle {processo}?{extra}")

    def checar_acesso_a_janela(self, j: Janela) -> None:
        self.checar_pedido_proibido(j.processo)
        if self.autorizada(j):
            return
        extra = ("\n\nEla tem os seus logins. Cada site ainda dependerá de autorização própria.") \
            if j.processo in NAVEGADORES else ""
        chave, perfil = chave_da_janela(j), chave_do_perfil(j)
        nome = f"{j.nome_perfil or j.titulo[:60]} ({j.processo})"
        opcoes = {SO_JANELA: ("janelas", chave, nome, False)}
        if perfil:
            opcoes[SEMPRE_PERFIL] = ("janelas", perfil, nome, True)
        opcoes[TODAS] = ("aplicativos", j.processo, j.processo.removesuffix(".exe").capitalize(), False)
        raise FaltaPermissao("janelas", chave, nome, f"Permitir que o agente controle esta janela?\n"
                             f"{nome_janela(j)}\nAs autorizações sem \"Sempre\" valem nesta conversa.{extra}", opcoes)

    def achar_aplicativo(self, nome: str, instalados: list[Aplicativo]) -> Aplicativo:
        alvo = nome.strip().casefold()
        achados = [a for a in instalados if a.nome.casefold() == alvo] or \
                  [a for a in instalados if alvo in a.nome.casefold()]
        permitidos = [a for a in achados if not self.app_proibido(a)]
        if achados and not permitidos:
            raise AcaoBloqueada(f"{achados[0].nome} não pode ser aberto pelo agente.")
        if not permitidos:
            raise AcaoBloqueada(f"Nenhum aplicativo instalado se chama {nome}.")
        if len({a.nome for a in permitidos}) > 1:
            raise AcaoBloqueada("Mais de um aplicativo corresponde; informe o nome exato: "
                                + "; ".join(sorted({a.nome for a in permitidos})[:15]))
        return permitidos[0]

    @staticmethod
    def app_proibido(app: Aplicativo) -> bool:
        return bool(APP_PROIBIDO.search(app.id) or app.executaveis & PROCESSOS_PROIBIDOS)

    def checar_aplicativo(self, app: Aplicativo) -> None:
        if not self.permissoes.tem("atalhos", app.id):
            extra = "\n\nÉ o seu navegador pessoal, com os seus logins." \
                if app.executaveis & NAVEGADORES else ""
            raise FaltaPermissao("atalhos", app.id, app.nome,
                                 f"Permitir que o agente abra e controle {app.nome}?{extra}")

    # --- sites, navegação e teclado -------------------------------------------------

    @staticmethod
    def _host(url: str) -> str:
        try:
            partes = urlsplit(url)
            host = (partes.hostname or "").lower().rstrip(".")
        except ValueError:
            raise AcaoBloqueada("Endereço inválido.") from None
        if partes.scheme not in ("http", "https") or not host:
            raise AcaoBloqueada("Só são aceitos endereços http:// ou https:// completos.")
        if partes.username or partes.password:
            raise AcaoBloqueada("Endereços com usuário ou senha não são aceitos.")
        return host

    def _checar_com_aviso(self, host: str) -> bool:
        """True se é um SITES_COM_AVISO e está autorizado; se falta autorizar, lança a pergunta."""
        site = _site_com_aviso(host)
        if site is None:
            return False
        if self.permissoes.site(host) == PERMITIDO:
            return True
        raise FaltaPermissao("sites", site, PERMITIDO, (
            f"Permitir que o agente use {site}, com mouse e teclado?\n\nAtenção: os termos da "
            f"{SITES_COM_AVISO[site]} restringem o acesso automatizado sem autorização dela, e a conta pode ser "
            "limitada. Publicar, excluir e pagar continuam dependendo de você."))

    def checar_url(self, url: str) -> None:
        """No navegador do agente, tudo o que não estiver bloqueado é aceito."""
        host = self._host(url)
        if self._checar_com_aviso(host):
            return
        if self.permissoes.site(host) == BLOQUEADO:
            raise AcaoBloqueada(f"O site {host} está bloqueado pelo usuário.")

    def checar_url_pessoal(self, url: str | None) -> None:
        """No navegador pessoal há sessões abertas: só sites autorizados um a um."""
        if url and url.lower().startswith(PAGINAS_VAZIAS):
            return
        if not url:
            raise AcaoBloqueada("Não foi possível confirmar qual site está aberto nesta janela. Use "
                                "abrir com uma url, que vai para o navegador do agente.")
        host = self._host(url)
        if self._checar_com_aviso(host):
            return
        situacao = self.permissoes.site(host)
        if situacao == BLOQUEADO:
            raise AcaoBloqueada(f"O site {host} está bloqueado pelo usuário.")
        if situacao != PERMITIDO:
            chave = host.removeprefix("www.")
            raise FaltaPermissao("sites", chave, PERMITIDO, f"Permitir que o agente use {chave} no seu "
                                 "navegador pessoal, com a sua conta conectada?")

    def checar_teclas(self, teclas: list[str]) -> None:
        conjunto = set(teclas)
        if any(proibida <= conjunto for proibida in TECLAS_PROIBIDAS):
            raise AcaoBloqueada(f"Atalho não permitido: {'+'.join(teclas)}.")

    def checar_texto(self, texto: str, janela: Janela, campo: Elemento | None) -> None:
        if campo and campo.senha:
            raise AcaoBloqueada("Campos de senha são preenchidos somente pelo usuário.")
        if janela.processo in NAVEGADORES and texto.strip().lower().startswith(ESQUEMAS_PROIBIDOS):
            raise AcaoBloqueada("Esse tipo de endereço não é permitido no navegador.")
        if janela.processo == EXPLORADOR:
            # A barra de endereço do Explorador executa programas.
            raise AcaoBloqueada("Não é permitido digitar no Explorador. Use abrir com uma pasta ou "
                                "organizar_arquivos.")

    # --- ações sensíveis ---------------------------------------------------------

    def exige_autorizacao(self, elemento: Elemento | None, local: str) -> bool:
        """Botões como Publicar, Excluir ou Enviar dependem do usuário."""
        if elemento is not None and self._ativacao(elemento.nome, local):
            return True
        if elemento is None or not self._sensiveis.search(elemento.nome):
            return False
        # Um texto curto pode ser o próprio botão: há páginas que não dizem o tipo, e nas janelas lidas
        # pela imagem tudo é rótulo. Textos longos são explicações.
        if elemento.tipo not in ("botão", "link", "menu", "item") and not (
                elemento.tipo in ("rótulo", "texto", "grupo") and len(elemento.nome) <= 60):
            return False
        return self.critica(elemento.nome, local) or \
            not self.permissoes.tem("botoes", self.chave_botao(elemento, local))

    def critica(self, nome: str, local: str = "") -> bool:
        """Envolve dinheiro, publicação ou perda de dados: é perguntada todas as vezes."""
        return bool(self._criticas.search(nome)) or self._ativacao(nome, local)

    @staticmethod
    def _ativacao(nome: str, local: str) -> bool:
        return _site_com_aviso(local) is not None and bool(_ATIVACAO.search(nome))

    @staticmethod
    def chave_botao(elemento: Elemento, local: str) -> str:
        return f"{elemento.nome.strip().lower()[:80]} @ {local}"

    # --- arquivos ----------------------------------------------------------------

    def checar_caminho(self, caminho: str) -> Path:
        """Aceita só o que, resolvidos '..' e atalhos, está nas pastas autorizadas."""
        p = checar_pasta_liberavel(caminho)
        bases = [Path(b) for b in self.permissoes.listar("pastas")]
        if not any(p == b or b in p.parents for b in bases):
            pasta = p if p.is_dir() else p.parent
            checar_pasta_liberavel(pasta)
            raise FaltaPermissao("pastas", str(pasta), pasta.name,
                                 f"Permitir que o agente veja e use os arquivos desta pasta?\n{pasta}")
        return p

    def checar_abrir_item(self, p: Path) -> None:
        if not p.is_dir() and p.suffix.lower() not in EXTENSOES_ABRIVEIS:
            raise AcaoBloqueada(f"Arquivos {p.suffix or 'sem extensão'} não podem ser abertos.")

    def checar_salvar(self, p: Path) -> None:
        if p.suffix.lower() in EXTENSOES_EXECUTAVEIS:
            raise AcaoBloqueada("Não é permitido salvar, copiar ou mover arquivos executáveis.")
