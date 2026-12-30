"""Capturas das execuções, limpeza e espaço usado, sem tocar nas conversas e nos anexos.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_armazenamento
"""
import asyncio
import json
import unittest
from datetime import datetime, timedelta

from agente.cerebros import ResultadoTarefa
from agente.kronos import Ponte
from agente.limpeza import apagar_tudo, aplicar, medir
from agente.permissoes import Permissoes
from agente.sessao import CONCLUIDA, FALHOU, INTERROMPIDA
from testes import test_kronos
from testes.test_kronos import Base, CerebroFalso


class CerebroQueOlha(CerebroFalso):
    """Tira uma captura e termina bem, mal ou parado, conforme a mensagem."""

    async def executar(self, tarefa, motor, contexto="", anexos=()):
        self.motores.append(motor)
        await asyncio.to_thread(motor.executar, "ver_tela", {})
        if tarefa == "parar":
            motor.parada.acionar("teste")
            motor.parada.conferir()
        return ResultadoTarefa(tarefa != "falhar", "pronto")


class TestCapturasDaSessao(Base):
    def setUp(self):
        super().setUp()
        self.sessao.cerebro = self.cerebro = CerebroQueOlha()
        self.addCleanup(self.sessao.encerrar)

    def rodar(self, modo, tarefa):
        self.sessao.permissoes.definir("limpeza", "capturas", modo)
        antes = set((self.pasta / "execucoes").glob("*"))
        situacao = self.sessao.executar(tarefa)
        pasta, = set((self.pasta / "execucoes").glob("*")) - antes
        linhas = [json.loads(x) for x in (pasta / "acoes.jsonl").read_text("utf-8").splitlines()]
        return situacao, sorted(p.name for p in pasta.glob("tela_*.jpg")), linhas

    def test_padrao_guarda_so_as_de_tarefas_com_problema(self):
        self.assertEqual(self.sessao.permissoes.valor("limpeza", "capturas"), "problemas")
        situacao, capturas, linhas = self.rodar("problemas", "ok")
        self.assertEqual((situacao, capturas), (CONCLUIDA, []))
        self.assertTrue(any(x.get("captura") for x in linhas), "o registro de texto continua dizendo que houve captura")
        self.assertEqual(self.rodar("problemas", "falhar")[:2], (FALHOU, ["tela_001.jpg"]))
        self.assertEqual(self.rodar("problemas", "parar")[:2], (INTERROMPIDA, ["tela_001.jpg"]))

    def test_todas(self):
        self.assertEqual(self.rodar("todas", "ok")[:2], (CONCLUIDA, ["tela_001.jpg"]))

    def test_nao_guardar_nem_com_problema(self):
        situacao, capturas, linhas = self.rodar("nao", "falhar")
        self.assertEqual((situacao, capturas), (FALHOU, []))
        self.assertFalse(any(x.get("captura") for x in linhas))
        self.assertEqual(self.cerebro.motores[-1].imagens, 1, "o modelo continua vendo a tela")


class TestPreferencias(Base):
    def test_opcoes_validas(self):
        p = self.sessao.permissoes
        for nome, ruim in (("capturas", "sempre"), ("dias_capturas", 3), ("dias_capturas", 0)):
            with self.assertRaises(ValueError):
                p.definir("limpeza", nome, ruim)
        p.definir("limpeza", "dias_capturas", 1)
        self.assertEqual(Permissoes(self.pasta / "permissoes.json").valor("limpeza", "dias_capturas"), 1)

    def test_arquivo_antigo_e_ajustado(self):
        arquivo = self.pasta / "antigo.json"
        for dias, esperado in ((3, 7), (1, 1), (0, 1), (90, 30), ("x", 30)):
            arquivo.write_text(json.dumps({"sistema": "windows", "limpeza": {"dias_capturas": dias, "dias_registros": 30, "max_mb": 200, "velho": 1}}), "utf-8")
            regras = Permissoes(arquivo).grupo("limpeza")
            self.assertEqual(regras, {"capturas": "problemas", "dias_capturas": esperado, "dias_registros": 30, "max_mb": 200})
            self.assertEqual(json.loads(arquivo.read_text("utf-8"))["limpeza"], regras, "gravado já ajustado")


class TestLimpezaManual(Base):
    ate, eventos, mandar = test_kronos.TestPonte.ate, test_kronos.TestPonte.eventos, test_kronos.TestPonte.mandar

    def setUp(self):
        super().setUp()
        self.ponte = Ponte(self.sessao, self.config, conversas=self.pasta / "conversas",
                           preferencias=self.pasta / "interface.json", registros=self.pasta / "execucoes", descanso=0.2)
        self.janela = test_kronos.JanelaFalsa()
        self.ponte._ligar(self.janela)
        self.p = self.sessao.permissoes
        self.addCleanup(self.ponte._encerrar)

    def execucao(self, horas, kb=10):
        p = self.ponte._registros / (datetime.now() - timedelta(hours=horas)).strftime("%Y-%m-%d_%H-%M-%S-%f")
        p.mkdir(parents=True)
        (p / "tela_001.jpg").write_bytes(b"0" * kb * 1024)
        (p / "acoes.jsonl").write_text("{}" * 100)
        return p

    def anexo(self):
        a = self.ponte._deposito.pasta / "foto_anexada.jpg"
        a.parent.mkdir(parents=True, exist_ok=True)
        a.write_bytes(b"1" * 2048)
        return a

    def test_espaco_separa_capturas_de_anexos(self):
        self.execucao(1, kb=1024)
        self.anexo()
        linhas = {e["id"]: e for e in self.ponte.espaco()}
        self.assertEqual(linhas["capturas"]["mb"], 1.0)
        self.assertIn("1 execução", linhas["registros"]["detalhe"])
        self.assertEqual(linhas["anexos"]["mb"], 0.0)
        self.assertEqual(medir(self.ponte._registros)[0], 1024 * 1024)

    def test_prazo_das_capturas(self):
        recente, ontem, semana = self.execucao(2), self.execucao(30), self.execucao(24 * 8)
        regras = {**self.p.grupo("limpeza"), "dias_capturas": 1}
        aplicar(self.ponte._registros, regras)
        self.assertTrue((recente / "tela_001.jpg").exists())
        self.assertFalse((ontem / "tela_001.jpg").exists())
        self.assertTrue((ontem / "acoes.jsonl").exists())
        self.assertFalse((semana / "tela_001.jpg").exists())

    def test_apagar_todos_os_registros_preserva_o_resto(self):
        pastas = [self.execucao(1, kb=300), self.execucao(50, kb=300)]
        alheia = self.ponte._registros / "minhas fotos"
        alheia.mkdir()
        (alheia / "tela_001.jpg").write_bytes(b"0")
        anexo = self.anexo()
        self.mandar("oi")
        self.assertGreater(self.ponte.apagar_registros(), 0)
        self.assertFalse(any(p.exists() for p in pastas))
        self.assertEqual(list(self.ponte._registros.glob("2*")), [])
        self.assertTrue(anexo.exists() and alheia.exists())
        self.assertTrue(any(self.pasta.joinpath("conversas").glob("*.json")), "a conversa continua")

    def test_nao_apaga_durante_a_tarefa(self):
        self.ponte.enviar("esperar", [])
        self.ate(lambda: self.cerebro.motores)
        for acao in (self.ponte.apagar_registros, self.ponte.limpar_agora):
            with self.assertRaises(ValueError):
                acao()
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))

    def test_definir_capturas_pela_interface(self):
        self.ponte.definir_capturas("nao", 30)
        self.assertEqual(self.ponte.permissoes()["limpeza"]["capturas"], "nao")
        with self.assertRaises(ValueError):
            self.ponte.definir_capturas("todas", 5)

    def test_apagar_tudo_poupa_a_execucao_atual(self):
        atual, velha = self.execucao(0), self.execucao(3)
        apagar_tudo(self.ponte._registros, exceto=atual)
        self.assertTrue(atual.exists())
        self.assertFalse(velha.exists())


if __name__ == "__main__":
    unittest.main()
