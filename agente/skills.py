"""Skills: instruções do usuário para tipos de tarefa, em skills/<id>/SKILL.md, o formato do Claude Code.

Uma skill é só texto. Ela diz ao modelo como fazer; permissões, confirmações e limites ficam no motor, que não a lê.

Tudo sobre uma skill está no arquivo dela, em UTF-8 com quebras \\n e sem caminhos do computador: copiar a pasta, para
um Mac ou para uma nuvem no futuro, basta. O id é o nome da pasta e nunca muda. Só o Acervo toca no disco.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import textwrap
import time
import unicodedata
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Iterable, Sequence

from .config import RAIZ

PASTA = RAIZ / "skills"
ARQUIVO = "SKILL.md"
MAX = {"nome": 80, "categoria": 40, "descricao": 1024, "instrucoes": 50_000}
_MAX_LISTA = 8000  # caracteres da lista enviada ao modelo; com muitas skills, as descrições são encurtadas
_CHAVE = re.compile(r"^([\w-]+):(?=\s|$)(.*)$")
_RESERVADOS = {"con", "prn", "aux", "nul", *(f"{p}{n}" for p in ("com", "lpt") for n in range(1, 10))}


class SkillInvalida(ValueError):
    """A mensagem é para o usuário."""


@dataclass(frozen=True)
class Skill:
    nome: str
    descricao: str               # quando usar; é só isto que o modelo vê até precisar da skill
    instrucoes: str
    categoria: str = ""
    automatica: bool = True      # o agente pode escolhê-la sozinho
    ativa: bool = True
    id: str = ""
    extras: str = ""             # campos de outros programas no cabeçalho: preservados, sem efeito aqui
    extras_meta: str = ""


# --- formato SKILL.md ---------------------------------------------------------------


def _campos(linhas: Iterable[str]) -> list[tuple[str, list[str]]]:
    """Chaves do primeiro nível, cada uma com as suas linhas."""
    campos: list[tuple[str, list[str]]] = []
    for linha in linhas:
        if m := _CHAVE.match(linha):
            campos.append((m[1], [linha]))
        elif campos:
            campos[-1][1].append(linha)
    return campos


def _valor(linhas: list[str]) -> str:
    """Texto de um campo YAML: simples, entre aspas ou em bloco (| e >)."""
    primeira, resto = _CHAVE.match(linhas[0])[2].strip(), linhas[1:]
    if re.fullmatch(r"[|>][+-]?\d?", primeira):
        corpo = textwrap.dedent("\n".join(resto)).strip("\n")
        return corpo if primeira[0] == "|" else re.sub(r"(?<!\n)\n(?!\n)", " ", corpo)
    texto = " ".join([primeira, *(x.strip() for x in resto)]).strip()
    if m := re.match(r'"(?:[^"\\]|\\.)*"', texto):
        try:
            return str(json.loads(m[0]))
        except ValueError:
            return m[0][1:-1]
    if m := re.match(r"'((?:[^']|'')*)'", texto):
        return m[1].replace("''", "'")
    return re.sub(r"(^|\s)#.*$", "", texto).strip()


def ler(texto: str, id: str = "") -> Skill:
    """Aceita SKILL.md de qualquer origem. Sem cabeçalho, o texto inteiro são as instruções."""
    linhas = texto.removeprefix("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    campos: list[tuple[str, list[str]]] = []
    if linhas[0].strip() == "---":
        fim = next((i for i, l in enumerate(linhas[1:], 1) if l.strip() == "---"), 0)
        if fim:
            campos, linhas = _campos(linhas[1:fim]), linhas[fim + 1:]
    dados = {c: _valor(ls) for c, ls in campos if c != "metadata"}
    meta = _campos(textwrap.dedent("\n".join(next((ls[1:] for c, ls in campos if c == "metadata"), []))).split("\n"))
    nosso = {c: _valor(ls) for c, ls in meta if c.startswith("kronos-")}
    nome = nosso.get("kronos-nome") or re.sub(r"[-_]+", " ", dados.get("name") or id).strip().capitalize()
    return Skill(nome, " ".join(dados.get("description", "").split()), "\n".join(linhas).strip(),
                 nosso.get("kronos-categoria", ""), dados.get("disable-model-invocation", "").lower() != "true",
                 nosso.get("kronos-ativa", "").lower() != "false", id,
                 "\n".join("\n".join(ls) for c, ls in campos
                           if c not in ("name", "description", "metadata", "disable-model-invocation")).strip("\n"),
                 "\n".join("\n".join(ls) for c, ls in meta if c not in nosso).strip("\n"))


def escrever(s: Skill) -> str:
    aspas = lambda t: json.dumps(t, ensure_ascii=False)
    meta = [f"kronos-nome: {aspas(s.nome)}"]
    meta += [f"kronos-categoria: {aspas(s.categoria)}"] if s.categoria else []
    meta += ['kronos-ativa: "false"'] if not s.ativa else []
    meta += s.extras_meta.split("\n") if s.extras_meta else []
    cabeca = [f"name: {s.id or identificar(s.nome)}", f"description: {aspas(s.descricao)}"]
    cabeca += ["disable-model-invocation: true"] if not s.automatica else []
    cabeca += [s.extras] if s.extras else []
    return "\n".join(["---", *cabeca, "metadata:", *("  " + m for m in meta), "---", "", s.instrucoes, ""])


def identificar(nome: str) -> str:
    """Nome de pasta válido em qualquer sistema, como o formato pede: letras sem acento, números e hifens."""
    sem_acento = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode().lower()
    id = re.sub(r"[^a-z0-9]+", "-", sem_acento).strip("-")[:60].strip("-") or "skill"
    return f"{id}-skill" if id in _RESERVADOS else id


# --- disco -----------------------------------------------------------------------------


class Acervo:
    def __init__(self, pasta: Path = PASTA):
        self.pasta = pasta

    def listar(self) -> list[Skill]:
        achadas = []
        for arquivo in self.pasta.glob(f"*/{ARQUIVO}") if self.pasta.is_dir() else []:
            try:
                achadas.append(ler(arquivo.read_text("utf-8", errors="replace"), arquivo.parent.name))
            except OSError:
                continue
        return sorted(achadas, key=lambda s: (s.nome.casefold(), s.id))

    def abrir(self, id: str) -> Skill:
        for s in self.listar():  # só o que está na lista: um id nunca vira caminho
            if s.id == id:
                return s
        raise SkillInvalida("Esta skill não existe mais.")

    def salvar(self, s: Skill) -> Skill:
        """Sem id, cria. Com id, substitui a que existe."""
        s = replace(s, nome=" ".join(s.nome.split()), categoria=" ".join(s.categoria.split()),
                    descricao=" ".join(s.descricao.split()),
                    instrucoes=s.instrucoes.replace("\r\n", "\n").replace("\r", "\n").strip())
        for campo, rotulo in (("nome", "o nome"), ("descricao", "a descrição"), ("instrucoes", "as instruções")):
            if not getattr(s, campo):
                raise SkillInvalida(f"Preencha {rotulo}.")
        for campo, maximo in MAX.items():
            if (tamanho := len(getattr(s, campo))) > maximo:
                rotulo = {"descricao": "descrição", "instrucoes": "instruções"}.get(campo, campo)
                raise SkillInvalida(f"Texto longo demais em {rotulo}: {tamanho} caracteres. O limite é {maximo}.")
        if s.id:
            self.abrir(s.id)
        else:
            base = id = identificar(s.nome)
            n = 1
            while (self.pasta / id).exists():
                n += 1
                id = f"{base}-{n}"
            s = replace(s, id=id)
            (self.pasta / id).mkdir(parents=True)
        destino = self.pasta / s.id / ARQUIVO
        provisorio = destino.with_suffix(".tmp")
        provisorio.write_text(escrever(s), "utf-8", newline="\n")
        for tentativa in range(20):
            try:
                os.replace(provisorio, destino)
                break
            except PermissionError:  # o Windows recusa enquanto alguém lê o arquivo
                if tentativa == 19:
                    raise
                time.sleep(0.05)
        return s

    def ativar(self, id: str, ativa: bool) -> None:
        self.salvar(replace(self.abrir(id), ativa=ativa))

    def duplicar(self, id: str) -> Skill:
        s = self.abrir(id)
        nomes = {x.nome for x in self.listar()}
        copias = (f"{s.nome[:MAX['nome'] - 12]} (cópia{f' {n}' if n > 1 else ''})" for n in range(1, 1000))
        return self.salvar(replace(s, id="", nome=next(c for c in copias if c not in nomes)))

    def excluir(self, id: str) -> None:
        shutil.rmtree(self.pasta / self.abrir(id).id)


# --- na tarefa ----------------------------------------------------------------------------


class Selecao:
    """As skills ativas no início de uma mensagem e as que o usuário escolheu para a conversa."""

    def __init__(self, skills: Sequence[Skill] = (), escolhidas: Sequence[str] = ()):
        ativas = {s.id: s for s in skills if s.ativa}
        self.escolhidas = [ativas[i] for i in dict.fromkeys(escolhidas) if i in ativas]
        self.oferecidas = {i: s for i, s in ativas.items() if s.automatica and s.descricao and s not in self.escolhidas}

    def __bool__(self) -> bool:
        return bool(self.escolhidas or self.oferecidas)

    def carregar(self, nome: str) -> Skill:
        for s in [*self.oferecidas.values(), *self.escolhidas]:
            if nome.strip().casefold() in (s.id.casefold(), s.nome.casefold()):
                return s
        raise ValueError(f"não há skill {nome}. Disponíveis: {', '.join(self.oferecidas) or 'nenhuma'}")

    def mensagem(self, enviadas: dict[str, str]) -> str:
        """O que o modelo ainda não recebeu nesta conexão. `enviadas` é a memória dela, atualizada aqui."""
        partes = []
        agora = {s.id: s.instrucoes for s in self.escolhidas}
        for s in self.escolhidas:
            if enviadas.get(s.id) != s.instrucoes:
                partes.append(f'[Skill escolhida pelo usuário: "{s.nome}"]\n{s.instrucoes}\n[Fim da skill "{s.nome}"]')
        if saiu := [i for i in enviadas if i and i not in agora]:
            partes.append(f"[O usuário retirou da conversa as skills: {', '.join(saiu)}. Deixe de segui-las.]")
        maximo = max(80, _MAX_LISTA // max(1, len(self.oferecidas)))
        lista = "\n".join(f"- {i}: {s.descricao[:maximo]}" for i, s in self.oferecidas.items())
        if lista != enviadas.get("", ""):
            partes.append(f"[Skills disponíveis em usar_skill:\n{lista or 'nenhuma no momento'}]")
        enviadas.clear()
        enviadas.update(agora, **{"": lista})
        return "\n\n".join(partes)
