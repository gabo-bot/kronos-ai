"""Conversas gravadas em conversas/: o texto e onde está a cópia de cada anexo (as capturas do agente ficam
em execucoes/ e vencem). No arquivo, as cópias ficam com o caminho relativo: a pasta pode mudar de computador."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Callable, Sequence

from .anexos import PASTA_COLADAS, Anexo, Deposito, descrever
from .config import RAIZ
from .permissoes import gravar_json

PASTA = RAIZ / "conversas"
_ID = re.compile(r"^\d{8}-\d{6}-\d{6}$")
_MAX_CONTEXTO = 24000  # caracteres reenviados ao modelo ao reabrir uma conversa


class Conversa:
    def __init__(self, pasta: Path | None = PASTA):
        """pasta=None: não grava em disco."""
        self._pasta = pasta
        self.id = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        self.titulo = ""
        self.mensagens: list[dict] = []
        self.skills: list[str] = []  # ids das que o usuário escolheu para esta conversa

    def adicionar(self, de: str, texto: str, anexos: Sequence = (), skills: Sequence[str] = ()) -> None:
        """de: usuario, agente ou alerta. skills: nomes das usadas nesta mensagem."""
        self.mensagens.append({"de": de, "texto": texto, "hora": datetime.now().isoformat("T", "seconds"),
                               **({"anexos": [Anexo.de(a).guardar() for a in anexos]} if anexos else {}),
                               **({"skills": list(skills)} if skills else {})})
        if de == "usuario" and not self.titulo:
            self.titulo = " ".join(texto.split())[:60]
        self.salvar()

    def usou(self, skill: str) -> None:
        """O agente usou uma skill para responder à última mensagem do usuário."""
        m = next((m for m in reversed(self.mensagens) if m["de"] == "usuario"), None)
        if m and skill not in m.setdefault("skills", []):
            m["skills"].append(skill)
            self.salvar()

    def salvar(self) -> None:
        if self._pasta and self.titulo:
            self._pasta.mkdir(exist_ok=True)
            gravar_json(self._pasta / f"{self.id}.json",
                        {"titulo": self.titulo, "mensagens": self._com_copias(self._relativa),
                         **({"skills": self.skills} if self.skills else {})})

    def _com_copias(self, trocar: Callable[[str], str]) -> list[dict]:
        return [{**m, "anexos": [{**a, "copia": trocar(a["copia"])} if isinstance(a, dict) and a.get("copia") else a
                                 for a in m["anexos"]]} if m.get("anexos") else m for m in self.mensagens]

    def _relativa(self, copia: str) -> str:
        p, base = Path(copia), self._pasta.parent
        return p.relative_to(base).as_posix() if base in p.parents else copia

    def contexto(self) -> str:
        """Resumo textual para o modelo retomar a conversa. Mantém o mais recente."""
        nomes = {"usuario": "Usuário", "agente": "Você", "alerta": "Aplicativo"}
        blocos, total = [], 0
        for m in reversed(self.mensagens):
            bloco = f"{nomes[m['de']]}: {descrever(m['texto'][:6000], m.get('anexos', ()))}"
            total += len(bloco)
            if total > _MAX_CONTEXTO:
                blocos.append("(mensagens mais antigas omitidas)")
                break
            blocos.append(bloco)
        return "\n\n".join(reversed(blocos))

    @classmethod
    def abrir(cls, id: str, pasta: Path = PASTA) -> "Conversa":
        if not _ID.match(id):
            raise ValueError("Conversa inválida.")
        dados = json.loads((pasta / f"{id}.json").read_text(encoding="utf-8"))
        c = cls(pasta)
        c.id, c.titulo, c.mensagens = id, dados["titulo"], dados["mensagens"]
        c.skills = [str(i) for i in dados.get("skills", ())]
        c.mensagens = c._com_copias(lambda copia: str(pasta.parent / copia))  # se for absoluto, fica como está
        return c


def listar(pasta: Path = PASTA) -> list[tuple[str, str]]:
    """(id, título), da usada mais recentemente para a mais antiga. Ignora arquivos danificados."""
    achadas = []
    for a in pasta.glob("*.json") if pasta.is_dir() else []:
        if _ID.match(a.stem):
            try:
                achadas.append((a.stat().st_mtime, a.stem, json.loads(a.read_text("utf-8"))["titulo"]))
            except (OSError, ValueError, KeyError):
                continue
    return [(id, titulo) for _, id, titulo in sorted(achadas, reverse=True)]


def buscar(termo: str, pasta: Path = PASTA) -> list[tuple[str, str, str]]:
    """(id, título, trecho) das conversas que contêm o termo no título ou nas mensagens."""
    termo = " ".join(termo.split()).casefold()
    achadas = []
    for id, titulo in listar(pasta):
        trecho = ""
        for m in Conversa.abrir(id, pasta).mensagens:
            texto = " ".join(m["texto"].split())
            onde = texto.casefold().find(termo)
            if onde >= 0:
                trecho = ("…" if onde > 24 else "") + texto[max(0, onde - 24):onde + 60]
                break
        if trecho or termo in titulo.casefold():
            achadas.append((id, titulo, trecho))
    return achadas


def excluir(id: str, pasta: Path = PASTA) -> None:
    """Apaga a conversa e as cópias de anexos que só ela usava. Arquivos do usuário não são tocados."""
    if _ID.match(id):
        try:
            anexos = [Anexo.de(a) for m in Conversa.abrir(id, pasta).mensagens for a in m.get("anexos", ())]
        except (OSError, ValueError, KeyError):
            anexos = []
        (pasta / f"{id}.json").unlink(missing_ok=True)
        for a in anexos:
            if Path(a.caminho).parent == PASTA_COLADAS:
                Path(a.caminho).unlink(missing_ok=True)
        Deposito(pasta).soltar(a.copia for a in anexos)
