"""Registro das ações: console, arquivo JSONL e capturas, em execucoes/<data>/."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable


class Registro:
    def __init__(self, pasta_base: Path):
        while True:
            self.pasta = pasta_base / datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
            try:
                self.pasta.mkdir(parents=True)
                break
            except FileExistsError:  # duas execuções no mesmo tique do relógio
                time.sleep(0.02)
        self._arquivo = open(self.pasta / "acoes.jsonl", "a", encoding="utf-8")
        self._trava = threading.Lock()
        self._capturas = 0
        self.guardar_capturas = True  # desligado, as capturas só vão ao modelo
        self.ultima_fala = ""  # última mensagem do agente, para não repetir no fim
        self.ouvinte: Callable[[str, str], None] | None = None  # painel e chat: (tipo, mensagem)

    def evento(self, tipo: str, mensagem: str, **dados) -> None:
        if tipo == "agente":
            self.ultima_fala = mensagem
        agora = datetime.now()
        linha = {"hora": agora.isoformat(timespec="milliseconds"),
                 "tipo": tipo, "mensagem": mensagem, **dados}
        with self._trava:
            if self._arquivo.closed:
                return
            self._arquivo.write(json.dumps(linha, ensure_ascii=False) + "\n")
            self._arquivo.flush()
            print(f"[{agora:%H:%M:%S}] {tipo.upper():<9} {mensagem}", flush=True)
        if self.ouvinte:
            self.ouvinte(tipo, mensagem)

    def parcial(self, texto: str) -> None:
        """Trecho da resposta ainda em escrita: só para a interface, não vai para o arquivo."""
        if self.ouvinte:
            self.ouvinte("parcial", texto)

    def captura(self, jpeg: bytes) -> str | None:
        if not self.guardar_capturas:
            return None
        with self._trava:
            self._capturas += 1
            nome = f"tela_{self._capturas:03}.jpg"
        (self.pasta / nome).write_bytes(jpeg)
        return nome

    def fechar(self) -> None:
        with self._trava:
            self._arquivo.close()
