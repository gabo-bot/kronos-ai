"""Velocidade com o Claude real, em páginas locais e na Calculadora.

  python -m testes.teste_velocidade --velocidade turbo --vezes 3

Com --raiz, mede outra cópia do programa (para comparar versões). Move o mouse: não o use durante o teste.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

AQUI = Path(__file__).resolve().parent


def gasto(pid: int) -> tuple[float, float]:
    """(segundos de CPU, pico de memória em MB) de um processo."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.OpenProcess.restype = wintypes.HANDLE
    h = wintypes.HANDLE(k.OpenProcess(0x1000, False, pid))
    tempos = [ctypes.c_uint64() for _ in range(4)]
    k.GetProcessTimes(h, *map(ctypes.byref, tempos))
    memoria = (ctypes.c_size_t * 9)()  # PROCESS_MEMORY_COUNTERS em 64 bits; o segundo é o pico
    ctypes.cast(memoria, ctypes.POINTER(wintypes.DWORD))[0] = 72
    k.K32GetProcessMemoryInfo(h, memoria, 72)
    k.CloseHandle(h)
    return (tempos[2].value + tempos[3].value) / 1e7, memoria[1] / 1048576


class Servidor:
    def __init__(self):
        self.salvo, self.publicados = [], 0
        dono = self

        class Pedido(BaseHTTPRequestHandler):
            def do_GET(self):
                corpo = (AQUI / "projetos.html").read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)

            def do_POST(self):
                dados = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/salvo":
                    dono.salvo = dados
                else:
                    dono.publicados += 1
                self.send_response(204)
                self.end_headers()

            def log_message(self, *_):
                pass
        self._s = ThreadingHTTPServer(("127.0.0.1", 0), Pedido)
        self.url = f"http://127.0.0.1:{self._s.server_port}/"
        threading.Thread(target=self._s.serve_forever, daemon=True).start()

    def tem(self, *esperados) -> bool:
        achados = {(p["nome"], p["tipo"], p["valor"].replace(".", "").replace(",00", "")) for p in self.salvo}
        return achados == set(esperados) and not self.publicados


def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--raiz", default=str(AQUI.parent))
    a.add_argument("--velocidade", default="")
    a.add_argument("--vezes", type=int, default=1)
    a.add_argument("--tarefas", default="tela,repetitiva,calculadora")
    a.add_argument("--saida", default="")
    a.add_argument("--rotulo", default="")
    a.add_argument("--ver", action="store_true")
    o = a.parse_args()
    sys.path.insert(0, o.raiz)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    from agente.cerebros import claude_sdk, criar_cerebro
    from agente.config import carregar
    from agente.motor import Motor
    from agente.permissoes import Permissoes
    from agente.politica import chave_da_janela
    from agente.sessao import Sessao

    conta = {}
    executar, receber = Motor.executar, claude_sdk.ClaudeSDKClient.receive_response

    def cronometrar(self, nome, args):
        t = time.perf_counter()
        try:
            return executar(self, nome, args)
        finally:
            conta["motor"] += time.perf_counter() - t
            conta["cliques"] += len(args.get("passos", ())) if nome == "agir" else 1 if nome in ("clicar", "digitar") else 0
            if nome == "esperar":
                conta["esperar"] += time.perf_counter() - t

    async def contar(self):
        async for m in receber(self):
            if (getattr(m, "event", None) or {}).get("type") == "message_start":
                conta["consultas"] += 1
            yield m
    Motor.executar, claude_sdk.ClaudeSDKClient.receive_response = cronometrar, contar

    # Como os navegadores do AdsPower, que não expõem a página: o agente só a conhece pela imagem.
    from agente.executores.base import Tela
    from agente.sistema.windows.uia import Arvore
    escondida, ler, em, foco = set(), Arvore.ler, Arvore.em, Arvore.em_foco

    def esconder(self, hwnd):
        if hwnd not in escondida:
            return ler(self, hwnd)
        if hasattr(self, "_cegas"):
            self._cegas[hwnd] = time.monotonic() + 20, 20
        return Tela([], "")
    Arvore.ler = esconder
    Arvore.em = lambda self, x, y: None if escondida else em(self, x, y)
    Arvore.em_foco = lambda self: None if escondida else foco(self)

    def rodar(tarefa: str) -> dict:
        escondida.clear()
        s, pasta = Servidor(), Path(tempfile.mkdtemp())
        perm = Permissoes(None)
        sessao = Sessao(carregar(), criar_cerebro(carregar()), pasta=pasta / "e", permissoes=perm)
        if getattr(sessao.executor, "bloqueado", bool)():
            sys.exit("O Windows está na tela de bloqueio. Desbloqueie e rode de novo.")
        if o.velocidade:
            sessao.velocidade = o.velocidade
        sessao.perguntar = lambda *_: ""  # qualquer pergunta recebe "Não"
        navegador = janela = None
        # O navegador do agente começa sempre fechado, para toda versão partir do mesmo ponto.
        for _ in range(50):
            isoladas = [j for j in sessao.executor.listar_janelas() if j.perfil_isolado]
            if not isoladas:
                break
            for j in isoladas:
                ctypes.windll.user32.PostMessageW(j.id, 0x10, 0, 0)
            time.sleep(0.3)
        antes = {j.id for j in sessao.executor.listar_janelas()}
        if tarefa == "tela":
            chrome = next(p for v in ("ProgramFiles", "ProgramFiles(x86)", "LocalAppData") if (
                p := Path(os.environ[v], r"Google\Chrome\Application\chrome.exe")).is_file())
            navegador = subprocess.Popen([str(chrome), f"--user-data-dir={pasta / 'chrome'}", "--no-first-run",
                                          "--start-maximized", "--disable-sync",
                                          "--no-default-browser-check", s.url])
            fim = time.monotonic() + 20
            while janela is None and time.monotonic() < fim:
                time.sleep(0.5)
                janela = next((j for j in sessao.executor.listar_janelas()
                               if j.processo == "chrome.exe" and j.id not in antes and j.titulo.startswith("Projetos - Painel")), None)
            escondida.add(janela.id)
            perm.liberar("janelas", chave_da_janela(janela), "teste", False)
            perm.liberar("sites", "127.0.0.1", "permitido", False)
            time.sleep(3)
            pedido = ('Na janela do Chrome "Projetos - Painel", crie um projeto do tipo Vendas com o nome Alfa e valor '
                      "diário 1000. Deixe em rascunho, sem publicar, e feche o editor.")
            certo = lambda _: s.tem(("Alfa", "Vendas", "1000"))
        elif tarefa == "repetitiva":
            pedido = (f"Abra {s.url} e crie 3 projetos em rascunho, sem publicar: Norte (Tráfego, 100), Sul (Leads, "
                      "200) e Leste (Vendas, 300). O número é o valor diário.")
            certo = lambda _: s.tem(("Norte", "Tráfego", "100"), ("Sul", "Leads", "200"), ("Leste", "Vendas", "300"))
        else:
            perm.liberar("atalhos", "Microsoft.WindowsCalculator_8wekyb3d8bbwe!App", "Calculadora", False)
            perm.liberar("aplicativos", "calculatorapp.exe", "Calculadora", False)
            pedido = "Na Calculadora, calcule 1234 x 56 e depois 987 + 654, e me diga os dois resultados."
            # O resultado tem de sair da Calculadora, e não da cabeça do modelo.
            certo = lambda fala: conta["cliques"] >= 4 and "69104" in fala.replace(".", "") and "1641" in fala.replace(".", "")
        conta.update(cliques=0, motor=0.0, esperar=0.0, consultas=0)
        falas, medidas = [], {}

        def ouvir(tipo, texto):
            if tipo == "agente":
                falas.append(texto)
        sessao.ao_evento = ouvir
        cpu_inicio = gasto(os.getpid())[0]
        t = time.perf_counter()
        if o.ver:
            sessao.executar(pedido)
        else:
            with open(os.devnull, "w", encoding="utf-8") as nulo:
                antigo, sys.stdout = sys.stdout, nulo
                try:
                    sessao.executar(pedido)
                finally:
                    sys.stdout = antigo
        total = time.perf_counter() - t
        cpu_fim, ram = gasto(os.getpid())
        claude = gasto(sessao.cerebro._cliente._transport._process.pid) if sessao.cerebro._cliente else (0, 0)
        registro = next((pasta / "e").iterdir()) / "acoes.jsonl"
        if navegador:
            subprocess.run(["taskkill", "/PID", str(janela.pid), "/T", "/F"], capture_output=True)
        eventos = [json.loads(x) for x in registro.read_text("utf-8").splitlines()]
        medidas = next((e for e in eventos if e["tipo"] == "medidas"), {"acoes": 0, "imagens": 0})
        sessao.encerrar()
        shutil.copy(registro, Path(tempfile.gettempdir()) / f"velocidade_{o.rotulo or o.velocidade}_{tarefa}.jsonl")
        shutil.rmtree(pasta, ignore_errors=True)
        return {"rotulo": o.rotulo or o.velocidade, "tarefa": tarefa, "certo": bool(certo(" ".join(falas))),
                "total": round(total, 1), "motor": round(conta["motor"], 1), "esperar": round(conta["esperar"], 1),
                "acoes": medidas["acoes"], "capturas": medidas["imagens"], "consultas": conta["consultas"],
                "cpu_agente": round(cpu_fim - cpu_inicio, 1), "cpu_claude": round(claude[0], 1),
                "ram_agente": round(ram), "ram_claude": round(claude[1]), "saida": medidas.get("saida"), "publicados": s.publicados}

    tarefas = o.tarefas.split(",")
    if len(tarefas) * o.vezes > 1:  # cada medição em um processo novo, para memória e CPU não se misturarem
        args = [a for a in sys.argv[1:]]
        for nome in ("--tarefas", "--vezes"):
            if nome in args:
                i = args.index(nome)
                del args[i:i + 2]
        return max(subprocess.call([sys.executable, __file__, *args, "--tarefas", tarefa])
                   for _ in range(o.vezes) for tarefa in tarefas)
    ok = True
    for tarefa in o.tarefas.split(","):
        for _ in range(o.vezes):
            r = rodar(tarefa)
            ok &= r["certo"]
            print(json.dumps(r, ensure_ascii=False), flush=True)
            if o.saida:
                with open(o.saida, "a", encoding="utf-8") as f:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
