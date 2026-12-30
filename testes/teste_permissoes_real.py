"""Permissões no PC real, com roteiro fixo, sem IA e sem tocar nos seus dados.

  python -m testes.teste_permissoes_real

As respostas às perguntas são dadas pelo teste. O "navegador pessoal" é um Edge com perfil
temporário. Não use o mouse durante o teste.
"""
from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar
from agente.parada import ExecucaoParada
from agente.permissoes import Permissoes
from agente.sessao import Sessao
from testes.teste_geral import Pagina


class Roteiro(Cerebro):
    def __init__(self, sim: Pagina):
        self.sim, self.resultados, self.perguntas, self.respostas = sim, [], [], []

    def perguntar(self, texto, opcoes, continuar):
        self.perguntas.append(texto)
        return self.respostas.pop(0) if self.respostas else ""

    async def executar(self, tarefa, motor, contexto=""):
        await asyncio.to_thread(self._rodar, motor)
        return ResultadoTarefa(all(r[1] for r in self.resultados), "fim")

    def _rodar(self, m) -> None:
        base = RAIZ / "arquivos" / f"_teste_{int(time.time())}"
        edge = None

        def usar(ferramenta, erro=False, /, **a):
            r = m.executar(ferramenta, a)
            assert r.erro == erro, r.texto
            return r.texto

        def agir(*passos, erro=False):
            return usar("agir", erro, passos=[
                {k: v for k, v in zip(("acao", "alvo", "valor"), p) if v is not None} for p in passos])

        def arquivos():
            usar("organizar_arquivos", acao="criar_pasta", destino=str(base / "novo"))
            (base / f"{base.name}.txt").write_text("conteúdo de teste", "utf-8")
            usar("organizar_arquivos", acao="copiar", origem=str(base / f"{base.name}.txt"),
                 destino=str(base / "novo"))
            usar("abrir", arquivo=str(base / f"{base.name}.txt"))
            assert "conteúdo de teste" in usar("ver_elementos")
            agir(("teclas", None, "ctrl+w"))

        def aplicativo_novo():
            usar("abrir", True, aplicativo="Relógio")  # negado
            m._negadas.clear()
            self.respostas = ["Nesta conversa"]
            usar("abrir", aplicativo="Relógio")
            usar("ver_elementos")
            assert len(self.perguntas) == 2, self.perguntas
            usar("abrir", True, aplicativo="Prompt de Comando")
            usar("abrir", True, aplicativo="Configurações")
            assert len(self.perguntas) == 2, "perguntou sobre programa proibido"
            agir(("teclas", None, "alt+f4"))

        def navegador_pessoal():
            nonlocal edge
            exe = Path(os.environ["ProgramFiles(x86)"], r"Microsoft\Edge\Application\msedge.exe")
            perfil = tempfile.mkdtemp(prefix="agente_edge_")
            edge = subprocess.Popen([str(exe), f"--user-data-dir={perfil}", "--no-first-run",
                                     "--no-default-browser-check", "--new-window", self.sim.url])
            fim = time.monotonic() + 20
            while not (dele := [j for j in m.executor.listar_janelas() if j.processo == "msedge.exe"
                                and "Formulário" in j.titulo and not j.perfil_isolado]):
                assert time.monotonic() < fim, "o Edge não abriu"
                time.sleep(0.3)
            time.sleep(2)
            usar("focar_janela", True, janela=dele[0].id)       # ainda sem acesso
            self.respostas = ["Só esta janela", "Nesta conversa"]  # a janela e depois o site
            usar("pedir_acesso", janela=dele[0].id, motivo="teste")
            r = usar("focar_janela", janela=dele[0].id)
            assert "Novo cadastro" in r, r
            assert "127.0.0.1" in self.perguntas[-1], self.perguntas[-1]
            agir(("clicar", "Novo cadastro"), ("preencher", "Nome completo", "Teste pessoal"))
            # Outro endereço: o agente para até o usuário autorizar.
            agir(("teclas", None, "ctrl+l"))
            usar("digitar", texto=self.sim.url.replace("127.0.0.1", "localhost") + "segunda")
            m.executar("agir", {"passos": [{"acao": "teclas", "valor": "enter"}]})
            time.sleep(2)
            r = usar("ver_elementos", True)
            assert "localhost" in r and "não autorizou" in r, r

        def pausa():
            usar("abrir", aplicativo="bloco de notas")
            agir(("teclas", None, "ctrl+n"))
            threading.Timer(0.5, m.parada.pausar).start()
            threading.Timer(3.5, m.parada.continuar).start()
            r = usar("digitar", True, texto="abc " * 60)
            assert "pausa" in r, r
            agir(("teclas", None, "ctrl+a"), ("teclas", None, "delete"), ("teclas", None, "ctrl+w"))

        for nome, f in [("Organizar e abrir arquivo", arquivos), ("Aplicativo novo por autorização", aplicativo_novo),
                        ("Navegador já aberto, site a site", navegador_pessoal), ("Pausar no meio da digitação", pausa)]:
            inicio = time.monotonic()
            try:
                f()
                self.resultados.append((nome, True, time.monotonic() - inicio, ""))
            except ExecucaoParada:
                raise
            except Exception as e:
                self.resultados.append((nome, False, time.monotonic() - inicio, f"{type(e).__name__}: {str(e)[:700]}"))
        if edge:
            edge.terminate()
        import shutil
        shutil.rmtree(base, ignore_errors=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sim = Pagina()
    roteiro = Roteiro(sim)
    sessao = Sessao(carregar(), roteiro, permissoes=Permissoes(None))
    sessao.perguntar = roteiro.perguntar
    codigo = sessao.executar("Teste de permissões por roteiro")
    sessao.encerrar()
    sim.encerrar()
    for nome, ok, s, obs in roteiro.resultados:
        print(f"{'OK   ' if ok else 'FALHA'} {s:5.1f}s  {nome}" + (f"\n        {obs}" if obs else ""))
    print("TESTE APROVADO" if codigo == 0 else "TESTE REPROVADO")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
