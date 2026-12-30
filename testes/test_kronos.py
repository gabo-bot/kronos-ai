"""Testes da interface e da sessão com computador, modelo e janela simulados.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_kronos
"""
import asyncio
import base64
import io
import json
import tempfile
import time
import unittest
from pathlib import Path

from PIL import Image

from agente import anexos
from agente.cerebros import Cerebro, ResultadoTarefa
from agente.config import RAIZ, carregar
from agente.historico import listar
from agente.kronos import Ponte, atividade
from agente.parada import ExecucaoParada
from agente.permissoes import Permissoes
from agente.sessao import CONCLUIDA, FALHOU, INTERROMPIDA, Sessao
from testes.test_motor import ExecutorFalso


class VigiaFalso:
    def __init__(self, parada, prazo, andamento): pass
    def iniciar(self): pass
    def encerrar(self): pass
    def mostrar(self, texto): pass
    def desviar(self): pass


class CerebroFalso(Cerebro):
    """Responde conforme a mensagem e guarda a conversa."""

    def __init__(self):
        self.conversa, self.motores = [], []

    async def executar(self, tarefa, motor, contexto="", anexos=()):
        self.contexto, self.anexos = contexto, list(anexos)
        self.conversa.append(tarefa)
        self.motores.append(motor)
        if tarefa == "erro":
            raise RuntimeError("falha de teste")
        if tarefa == "clicar":
            r = await asyncio.to_thread(motor.executar, "agir", {"passos": [
                {"acao": "clicar", "alvo": "Salvar"}]})
            assert not r.erro, r.texto
        if tarefa == "publicar":
            await asyncio.to_thread(motor.executar, "agir", {"passos": [{"acao": "clicar", "alvo": "Publicar"}]})
            motor.parada.conferir()
        if tarefa == "esperar":
            await asyncio.to_thread(motor.executar, "esperar", {"segundos": 10})
        for parte in ("**Mensagem ", "pronta**"):
            motor.registro.parcial(parte)
        fala = f"**Mensagem {len(self.conversa)}** pronta"
        motor.registro.evento("agente", fala)
        return ResultadoTarefa(True, fala)

    async def encerrar(self):
        self.conversa.clear()


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.config = carregar()
        self.config.pausa_apos_acao = 0
        self.cerebro, self.ex = CerebroFalso(), ExecutorFalso()
        self.sessao = Sessao(self.config, self.cerebro, self.ex, VigiaFalso, self.pasta / "execucoes",
                             Permissoes(self.pasta / "permissoes.json"), self.pasta / "conversas")


class TestSessao(Base):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.sessao.encerrar)

    def test_cada_mensagem_tem_registro_e_limites_proprios(self):
        self.assertEqual([self.sessao.executar(t) for t in ("clicar", "clicar")], [CONCLUIDA] * 2)
        self.assertEqual(self.cerebro.conversa, ["clicar", "clicar"])
        self.assertEqual([m.acoes for m in self.cerebro.motores], [1, 1])
        pastas = list((self.pasta / "execucoes").iterdir())
        self.assertEqual(len(pastas), 2)
        tipos = [json.loads(x)["tipo"] for x in (pastas[0] / "acoes.jsonl").read_text("utf-8").splitlines()]
        self.assertEqual((tipos[0], tipos[-1]), ("tarefa", "medidas"))

    def test_parada_nao_impede_a_proxima_mensagem(self):
        self.sessao.ao_controlar = lambda: self.sessao.parar("teste")
        self.assertEqual(self.sessao.executar("clicar"), INTERROMPIDA)
        self.assertEqual(self.ex.feito, [])  # parou antes do primeiro clique
        with self.assertRaises(ExecucaoParada):  # o motor antigo continua morto
            self.cerebro.motores[0].executar("ver_tela", {})
        self.sessao.ao_controlar = None
        self.assertEqual(self.sessao.executar("clicar"), CONCLUIDA)

    def test_erro_do_modelo_e_relatado(self):
        vistos = []
        self.sessao.ao_evento = lambda *e: vistos.append(e)
        self.assertEqual(self.sessao.executar("erro"), FALHOU)
        self.assertIn(("fim", "Erro: falha de teste"), vistos)

    def test_so_sai_da_frente_para_usar_a_tela(self):
        saidas = []
        self.sessao.ao_controlar = lambda: saidas.append(1)
        self.sessao.executar("oi")
        self.assertEqual(saidas, [])
        self.sessao.executar("clicar")
        self.assertEqual(saidas, [1])


class JanelaFalsa:
    def __init__(self):
        self.eventos, self.fora, self.historia, self.escolha = [], False, [], ()

    def entregar(self, lote): self.eventos += lote
    def minimizada(self): return self.fora
    def escolher_arquivos(self, so_imagens=False): return self.escolha
    def escolher_pasta(self): return self.escolha
    def soltar_topo(self): self.historia.append("soltar")

    def minimizar(self):
        self.fora = True
        self.historia.append("minimizar")

    def trazer(self, no_topo=False):
        self.fora = False
        self.historia.append("topo" if no_topo else "trazer")


class TestPonte(Base):
    def setUp(self):
        super().setUp()
        self.ponte = Ponte(self.sessao, self.config, conversas=self.pasta / "conversas",
                           preferencias=self.pasta / "interface.json", registros=self.pasta / "execucoes",
                           descanso=0.2)
        self.janela = JanelaFalsa()
        self.ponte._ligar(self.janela)
        self.p = self.sessao.permissoes
        self.addCleanup(self.ponte._encerrar)

    def ate(self, condicao, prazo=6):
        fim = time.monotonic() + prazo
        while not (achado := condicao()):
            self.assertLess(time.monotonic(), fim, "tempo esgotado")
            time.sleep(0.01)
        return achado

    def eventos(self, tipo):
        return [e["dados"] for e in self.janela.eventos if e["tipo"] == tipo]

    def mandar(self, texto, ids=()):
        antes = len(self.eventos("pronto"))
        self.ponte.enviar(texto, list(ids))
        return self.ate(lambda: len(self.eventos("pronto")) > antes and self.eventos("pronto")[-1])

    def test_conversa_ao_vivo_sai_da_frente_e_volta(self):
        pronto = self.mandar("clicar")
        self.assertEqual(pronto["situacao"], "Concluído")
        self.assertEqual(self.janela.historia, ["minimizar", "trazer"])
        self.assertEqual("".join(self.eventos("parcial")), "**Mensagem pronta**")
        self.assertEqual(self.eventos("agente"), ["**Mensagem 1** pronta"])
        self.assertIn("Clicar Salvar", [a["texto"] for a in self.eventos("atividade")])
        self.assertNotIn("parcial", (next((self.pasta / "execucoes").iterdir()) / "acoes.jsonl").read_text("utf-8"))

    def test_envio_bloqueado_e_interrupcao(self):
        self.ponte.enviar("esperar", [])
        self.ate(lambda: self.cerebro.motores)
        for tentativa in (lambda: self.ponte.enviar("outra", []), self.ponte.nova, lambda: self.ponte.abrir("x")):
            with self.assertRaises(ValueError):
                tentativa()
        inicio = time.monotonic()
        self.ponte.parar()
        self.assertEqual(self.ate(lambda: self.eventos("pronto"))[0]["situacao"], "Interrompido")
        self.assertLess(time.monotonic() - inicio, 1)
        self.assertEqual(self.cerebro.conversa, ["esperar"])

    def test_pausar_e_continuar(self):
        self.ponte.enviar("esperar", [])
        self.ate(lambda: self.sessao.andamento() and self.sessao.andamento()["acoes"])
        self.ponte.pausar()
        self.ate(lambda: self.eventos("andamento") and self.eventos("andamento")[-1]["pausada"])
        self.ponte.continuar()
        self.ate(lambda: not self.eventos("andamento")[-1]["pausada"])
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))

    def test_pergunta(self):
        self.ponte.enviar("publicar", [])
        p = self.ate(lambda: self.eventos("pergunta"))[0]
        self.assertEqual(p["opcoes"], ["Só desta vez"])
        self.assertIn("topo", self.janela.historia)
        self.ponte.responder("outra", "Só desta vez")  # resposta de uma pergunta antiga não vale
        time.sleep(0.2)
        self.assertEqual(self.eventos("pronto"), [])
        self.ponte.responder(p["id"], "Só desta vez")
        self.ate(lambda: self.eventos("pronto"))
        self.assertIn(("clicar", 240, 215, "esquerdo", 1), self.ex.feito)
        self.assertEqual(self.janela.historia, ["minimizar", "topo", "soltar", "minimizar", "trazer"])

    def test_opcao_inventada_vale_nao(self):
        self.ponte.enviar("publicar", [])
        self.ponte.responder(self.ate(lambda: self.eventos("pergunta"))[0]["id"], "Sempre")
        self.ate(lambda: self.eventos("pronto"))
        self.assertEqual([f for f in self.ex.feito if f[0] == "clicar"], [])

    def test_parar_fecha_a_pergunta(self):
        self.ponte.enviar("publicar", [])
        self.ate(lambda: self.eventos("pergunta"))
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))
        self.assertTrue(self.eventos("pergunta_fim"))
        self.assertEqual([f for f in self.ex.feito if f[0] == "clicar"], [])

    def test_historico_busca_e_contexto(self):
        self.mandar("meu nome é Ana")
        id = self.sessao.conversa.id
        self.ponte.nova()
        self.assertNotEqual(self.sessao.conversa.id, id)
        self.mandar("outro assunto")
        self.assertEqual(len(self.ponte.conversas()), 2)
        achada, = self.ponte.conversas("NOME É")
        self.assertEqual((achada["id"], achada["grupo"]), (id, "Hoje"))
        self.assertEqual(self.ponte.abrir(id)["mensagens"][0]["texto"], "meu nome é Ana")
        self.mandar("oi")
        self.assertIn("Usuário: meu nome é Ana", self.cerebro.contexto)
        self.assertNotIn("Usuário: oi", self.cerebro.contexto)
        self.assertTrue(self.ponte.excluir(id))  # era a aberta
        self.assertEqual([t for _, t in listar(self.pasta / "conversas")], ["outro assunto"])

    def test_colar_imagem(self):
        saida = io.BytesIO()
        Image.new("RGB", (2000, 1000), "red").save(saida, "PNG")
        r = self.ponte.colar("data:image/png;base64," + base64.b64encode(saida.getvalue()).decode())
        caminho = Path(r["novos"][0]["caminho"])
        self.addCleanup(caminho.unlink, missing_ok=True)
        self.assertTrue(r["novos"][0]["imagem"].startswith("data:image/jpeg"))
        self.mandar("o que é isto?", [r["novos"][0]["id"]])
        self.assertEqual([a.enviado for a in self.cerebro.anexos], [caminho])
        self.assertIn(str(caminho), self.cerebro.conversa[0])
        dados = anexos.para_modelo(caminho)["source"]["data"]
        self.assertEqual(Image.open(io.BytesIO(base64.b64decode(dados))).size, (1568, 784))
        self.assertTrue(self.ponte.iniciar()["atual"]["mensagens"][0]["anexos"][0]["imagem"])
        self.ponte.excluir(self.sessao.conversa.id)
        self.assertFalse(caminho.exists())  # a colada some com a conversa
        for ruim in ("data:text/html;base64,AAAA", "data:image/png;base64,AAAA", "x"):
            with self.assertRaises(ValueError):
                self.ponte.colar(ruim)

    def test_anexar_e_remover(self):
        arquivo = RAIZ / "arquivos" / "teste_kronos_anexo.txt"
        arquivo.write_text("x", "utf-8")
        self.addCleanup(arquivo.unlink)
        self.ponte._soltar({"dataTransfer": {"files": [{"name": "a", "pywebviewFullPath": str(arquivo)}, {"name": "b"},
                                                       {"name": "c", "pywebviewFullPath": str(RAIZ / "config.json")}]}})
        r = self.ate(lambda: self.eventos("anexados"))[0]
        self.assertEqual((len(r["novos"]), len(r["erros"])), (1, 2))
        self.assertTrue(self.p.tem("pastas", str(arquivo)))
        self.ponte.remover_anexo(r["novos"][0]["id"])
        self.assertFalse(self.p.tem("pastas", str(arquivo)))
        self.assertTrue(arquivo.exists())

    def test_modo_economico_fecha_o_claude_ocioso(self):
        self.ponte.preferir("economico", True)
        self.mandar("oi")
        self.ate(lambda: self.cerebro.conversa == [])  # o cérebro falso esquece ao encerrar
        self.mandar("de novo")
        self.assertIn("Usuário: oi", self.cerebro.contexto)
        self.assertTrue(json.loads((self.pasta / "interface.json").read_text("utf-8"))["economico"])

    def test_permissoes(self):
        self.ponte._opcoes_app = {"i1": ("Excel", {"excel": "Excel"}, {"excel.exe"}),
                                  "chrome.exe": ("Chrome", {}, {"chrome.exe"})}
        self.ponte.adicionar_aplicativo("i1", False)
        self.assertTrue(self.p.tem("atalhos", "excel") and self.p.tem("aplicativos", "excel.exe"))
        self.ponte.remover_aplicativo("Excel")
        self.assertFalse(self.p.tem("atalhos", "excel") or self.p.tem("aplicativos", "excel.exe"))
        self.assertIn("logins", self.ponte.adicionar_aplicativo("chrome.exe", False))
        self.assertFalse(self.p.tem("aplicativos", "chrome.exe"))
        self.ponte.definir_site("https://www.exemplo.com/x", True)
        self.assertEqual(self.p.site("exemplo.com"), "permitido")
        self.ponte.salvar_numeros("limites", {"minutos": "120", "acoes": "300"})
        self.assertEqual(Permissoes(self.pasta / "permissoes.json").valor("limites", "minutos"), 120)
        for grupo, valores in (("limites", {"minutos": "0"}), ("limites", {"minutos": "abc"}), ("meta", {"contas": "1"})):
            with self.assertRaises(ValueError):
                self.ponte.salvar_numeros(grupo, valores)
        self.ponte.adicionar_meta("contas", "act_123")
        self.assertEqual(self.p.valor("meta", "contas"), {"act_123": ""})
        self.janela.escolha = "C:\\Windows"
        with self.assertRaises(ValueError):
            self.ponte.adicionar_pasta()
        with self.assertRaises(ValueError):
            self.ponte.remover_permissao("meta", "contas")

    def test_janelas_uma_a_uma(self):
        from testes.test_janelas import DOC1, P62, P63
        self.ex.janelas = [P62, P63, DOC1]
        self.assertEqual(len(self.ponte.janelas()), 3)
        self.ponte.permitir_janela("j62:1062", True)
        acesso = {j["id"]: j["acesso"] for j in self.ponte.janelas()}
        self.assertEqual((acesso["j62:1062"], acesso["j63:1063"]), ("sempre", "nao"))
        self.ex.janelas = [P63]
        self.assertTrue(self.ponte.janelas()[-1]["fechada"])
        self.ponte.remover_janela("psunbrowser.exe|Sun.a62.Default")
        self.assertEqual(self.p.listar("janelas"), {})

    def test_conexao(self):
        self.ponte._login = lambda: {"loggedIn": False}
        self.ponte.verificar_conexao()
        self.ate(lambda: [c for c in self.eventos("conexao") if c["situacao"] == "sem_login"])
        self.ponte._login = lambda: {"loggedIn": True, "subscriptionType": "max"}
        self.ponte._listar_modelos = lambda: [
            {"value": "default", "resolvedModel": "m1", "displayName": "Padrão"},
            {"value": "m1", "resolvedModel": "m1", "displayName": "Um", "description": "d"}]
        self.ponte.verificar_conexao()
        self.assertEqual(self.ate(lambda: self.eventos("modelos"))[0], [{"id": "m1", "nome": "Um", "descricao": "d"}])

    def test_linhas_de_atividade(self):
        self.assertIsNone(atividade("ação", "agir (3 passos)"))
        self.assertIsNone(atividade("medidas", "1 s"))
        self.assertEqual(atividade("passo", "clicar Ok"), {"tipo": "acao", "texto": "Clicar Ok"})


if __name__ == "__main__":
    unittest.main()
