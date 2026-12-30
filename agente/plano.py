"""Plano da tarefa: etapas, situação e evidência de conclusão."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path

SINAIS = {"pendente": "[ ]", "concluída": "[x]", "impedida": "[!]"}


@dataclass
class Etapa:
    descricao: str
    situacao: str = "pendente"
    evidencia: str = ""


class Plano:
    def __init__(self, arquivo: Path):
        self._arquivo = arquivo
        self.etapas: list[Etapa] = []

    def definir(self, descricoes: list[str]) -> None:
        """Redefinir preserva o andamento das etapas mantidas."""
        antigas = {e.descricao: e for e in self.etapas}
        self.etapas = [antigas.get(d) or Etapa(d) for d in descricoes]
        self._salvar()

    def marcar(self, numero: int, situacao: str, evidencia: str) -> None:
        if not 1 <= numero <= len(self.etapas):
            raise ValueError(f"Etapa {numero} não existe. O plano tem {len(self.etapas)}.")
        if not evidencia.strip():
            raise ValueError("Informe a evidência observada na tela (ou o impedimento).")
        e = self.etapas[numero - 1]
        e.situacao, e.evidencia = situacao, evidencia.strip()
        self._salvar()

    @property
    def pendentes(self) -> list[str]:
        return [e.descricao for e in self.etapas if e.situacao == "pendente"]

    def resumo(self) -> str:
        feitas = sum(e.situacao != "pendente" for e in self.etapas)
        proxima = next((f"{i}. {e.descricao}" for i, e in enumerate(self.etapas, 1)
                        if e.situacao == "pendente"), "nenhuma")
        return f"Plano {feitas}/{len(self.etapas)}. Próxima: {proxima}"

    def __str__(self) -> str:
        return "\n".join(f"{SINAIS[e.situacao]} {i}. {e.descricao}" for i, e in enumerate(self.etapas, 1))

    def _salvar(self) -> None:
        self._arquivo.write_text(json.dumps([asdict(e) for e in self.etapas], ensure_ascii=False,
                                            indent=1), encoding="utf-8")
