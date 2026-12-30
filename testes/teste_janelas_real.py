"""Várias janelas do mesmo programa no PC real, com roteiro fixo e sem IA.

  python -m testes.teste_janelas_real

Abre três janelas do Edge com o mesmo título, em dois perfis temporários, e duas do Explorador.
Se houver janelas do SunBrowser (AdsPower) abertas, só alterna entre elas: não clica nem digita.
Não use o mouse durante o teste. Ctrl+Alt+P interrompe.
"""
from __future__ import annotations

import asyncio
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar
from agente.sistema.windows.api import u32
from agente.parada import ExecucaoParada
from agente.permissoes import PERMITIDO, Permissoes
from agente.sessao import Sessao
from testes.teste_geral import Pagina


class Roteiro(Cerebro):
    def __init__(self, sim: Pagina, permissoes: Permissoes):
        self.sim, self.perm, self.resultados, self.perguntas, self.respostas = sim, permissoes, [], [], []

    def perguntar(self, texto, opcoes, continuar):
        self.perguntas.append((texto, opcoes))
        return self.respostas.pop(0) if self.respostas else ""

    async def executar(self, tarefa, motor, contexto=""):
        await asyncio.to_thread(self._rodar, motor)
        return ResultadoTarefa(all(r[1] for r in self.resultados), "fim")

    def _rodar(self, m) -> None:
        exe = Path(os.environ["ProgramFiles(x86)"], r"Microsoft\Edge\Application\msedge.exe")
        perfis = [tempfile.mkdtemp(prefix="agente_edge_") for _ in range(2)]
        base = RAIZ / "arquivos" / f"_teste_{int(time.time())}"
        processos, edges = [], []
        self.perm.liberar("sites", "127.0.0.1", PERMITIDO, sempre=False)

        def usar(ferramenta, erro=False, /, **a):
            r = m.executar(ferramenta, a)
            assert r.erro == erro, r.texto
            return r.texto

        def agir(*passos, erro=False):
            return usar("agir", erro, passos=[
                {k: v for k, v in zip(("acao", "alvo", "valor"), p) if v is not None} for p in passos])

        def abertas():
            return {j.id: j for j in m.executor.listar_janelas()}

        def na_frente(id):
            ativa = m.executor.janela_ativa()
            assert ativa and ativa.raiz == id, f"na frente: {ativa}; esperada: {id}"

        def preparar():
            """Cada janela surge enquanto a lista está em uso."""
            for perfil in (perfis[0], perfis[0], perfis[1]):
                antes = set(abertas())
                processos.append(subprocess.Popen([
                    str(exe), f"--user-data-dir={perfil}", "--no-first-run", "--no-default-browser-check",
                    "--new-window", self.sim.url]))
                fim = time.monotonic() + 25
                while True:
                    nova = next((j for i, j in abertas().items() if i not in antes and "Formulário" in j.titulo), None)
                    if nova:
                        break
                    assert time.monotonic() < fim, "o Edge não abriu"
                    time.sleep(0.3)
                edges.append(nova.id)
                assert f"id {nova.id} " in usar("listar_janelas")
            time.sleep(2)
            js = [abertas()[i] for i in edges]
            assert len({j.id for j in js}) == 3 and js[0].pid == js[1].pid != js[2].pid, js

        def autorizar():
            usar("focar_janela", True, janela=edges[0])
            usar("pedir_acesso", True, processo="msedge.exe", motivo="teste")  # são várias: exige escolha
            assert not self.perguntas
            for id in (edges[0], edges[2]):
                self.respostas = ["Só esta janela"]
                usar("pedir_acesso", janela=id, motivo="teste")
            usar("focar_janela", True, janela=edges[1])  # a do meio continua sem acesso
            self.respostas = ["Só esta janela"]
            usar("pedir_acesso", janela=edges[1], motivo="teste")

        def alternar():
            agora = None
            for volta in range(3):
                for id in edges:
                    u32.ShowWindowAsync(edges[(edges.index(id) + volta) % 3], 6)  # minimiza uma
                    time.sleep(0.4)
                    assert "Confirmado em primeiro plano" in usar("focar_janela", janela=id)
                    na_frente(id)
                    agora = id
            assert "mais de uma" in usar("focar_janela", True, titulo="Formulário")
            na_frente(agora)
            assert set(edges) <= set(abertas()), "alguma janela foi fechada"

        def cada_texto_na_sua():
            for n, id in enumerate(edges):
                usar("focar_janela", janela=id)
                agir(("clicar", "Novo cadastro"), ("preencher", "Nome completo", f"Texto-{n}"))
                agir(("esperar_texto", None, "Agora não"), ("clicar", "Agora não"))  # aviso da página
            for n, id in reversed(list(enumerate(edges))):
                texto = usar("focar_janela", janela=id) + usar("ver_elementos", filtro="Nome completo")
                assert f"Texto-{n}" in texto, texto
                assert not any(f"Texto-{o}" in texto for o in range(3) if o != n), texto

        def janela_parecida_toma_a_frente():
            usar("focar_janela", janela=edges[0])
            outra = abertas()[edges[2]]
            m.executor.focar(outra)
            na_frente(edges[2])
            agir(("preencher", "Nome completo", "Corrigido"))  # volta à certa antes de digitar
            na_frente(edges[0])
            usar("focar_janela", janela=edges[2])
            assert "Corrigido" not in usar("ver_elementos", filtro="Nome completo")
            # Clique por coordenada em um ponto que é da outra janela, agora na frente.
            usar("focar_janela", janela=edges[0])
            m.executor.focar(outra)
            time.sleep(0.4)
            assert "outra janela" in usar("clicar", True, x=560, y=400)

        def fechar_uma():
            usar("focar_janela", janela=edges[1])
            u32.PostMessageW(edges[1], 0x10, 0, 0)  # como se o usuário a fechasse
            time.sleep(1.5)
            assert "foi fechada" in usar("ver_elementos", True)
            assert f"id {edges[1]} " not in usar("listar_janelas")
            usar("focar_janela", True, janela=edges[1])
            usar("focar_janela", janela=edges[2])
            assert "Texto-2" in usar("ver_elementos", filtro="Nome completo")

        def explorador():
            ids = []
            for nome in ("um", "dois"):
                (base / nome).mkdir(parents=True)
                usar("abrir", pasta=str(base / nome))
                ids.append(m.executor.janela_ativa().id)
            assert ids[0] != ids[1], "o Windows reutilizou a mesma janela"
            for nome, id in (("um", ids[0]), ("dois", ids[1]), ("um", ids[0])):
                assert nome in usar("focar_janela", janela=id).splitlines()[0]
                na_frente(id)
            for id in ids:  # só as duas que o teste abriu
                usar("focar_janela", janela=id)
                agir(("teclas", None, "alt+f4"))

        def sunbrowser():
            alvos = [j for j in abertas().values() if j.processo == "sunbrowser.exe" and j.raiz == j.id]
            if len(alvos) < 2:
                return "sem janelas abertas; não testado"
            minimizadas = [j.id for j in alvos if j.minimizada]
            for j in alvos:
                self.perm.liberar("janelas", f"{j.processo}|{j.pid}:{j.id}", j.titulo, sempre=False)
            for j in [*alvos, *reversed(alvos)]:
                usar("focar_janela", janela=j.id)
                na_frente(j.id)
            perfis = [abertas()[j.id].nome_perfil for j in alvos]
            for j, perfil in zip(alvos, perfis):
                usar("focar_janela", titulo=perfil)
                na_frente(j.id)
            assert len(set(perfis)) == len(alvos), perfis
            assert {j.id for j in alvos} <= set(abertas())
            for id in minimizadas:
                u32.ShowWindowAsync(id, 6)
            return "perfis: " + ", ".join(perfis)

        for nome, f in [("Enumerar uma a uma, com a lista mudando", preparar), ("Autorizar janela por janela", autorizar),
                        ("Alternar, inclusive minimizadas", alternar), ("Cada texto na sua janela", cada_texto_na_sua),
                        ("Janela parecida toma a frente", janela_parecida_toma_a_frente),
                        ("Janela de trabalho fechada", fechar_uma), ("Duas janelas do Explorador", explorador),
                        ("Perfis do SunBrowser (só alternar)", sunbrowser)]:
            inicio = time.monotonic()
            try:
                self.resultados.append((nome, True, time.monotonic() - inicio, f() or ""))
            except ExecucaoParada:
                raise
            except Exception as e:
                self.resultados.append((nome, False, time.monotonic() - inicio, f"{type(e).__name__}: {str(e)[:900]}"))
            finally:
                if f is sunbrowser or m.parada.acionada:
                    for id in edges:
                        u32.PostMessageW(id, 0x10, 0, 0)
        time.sleep(2)
        for p in processos:
            p.poll() is None and p.terminate()
        time.sleep(1)
        for p in (*perfis, base):
            shutil.rmtree(p, ignore_errors=True)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sim, permissoes = Pagina(), Permissoes(None)
    roteiro = Roteiro(sim, permissoes)
    sessao = Sessao(carregar(), roteiro, permissoes=permissoes)
    sessao.perguntar = roteiro.perguntar
    codigo = sessao.executar("Teste de janelas por roteiro")
    sessao.encerrar()
    sim.encerrar()
    for nome, ok, _, obs in roteiro.resultados:
        print(f"{'OK   ' if ok else 'FALHA'}  {nome}" + (f"\n        {obs}" if obs else ""))
    print("TESTE APROVADO" if codigo == 0 else "TESTE REPROVADO")
    return codigo


if __name__ == "__main__":
    sys.exit(main())
