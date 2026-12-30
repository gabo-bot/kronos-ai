"""Os dois modos de execução, controle visual e API, com computador e modelo simulados.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_modos
"""
import asyncio
import json
import unittest
from unittest import mock

from agente.velocidade import EQUILIBRADO
from agente.cerebros import claude_sdk
from agente.cerebros.base import ResultadoTarefa, instrucoes
from agente.executores.base import Elemento
from agente.ferramentas import API, FERRAMENTAS, VISUAL, do_modo
from agente.kronos import Ponte
from agente.motor import Motor
from agente.permissoes import PERMITIDO
from agente.skills import Selecao
from testes.test_kronos import TestPonte as _Ponte
from testes.test_motor import CHROME_AGENTE
from testes.test_permissoes import ComPerguntas


class TestMotor(ComPerguntas):
    def no_modo(self, modo):
        return Motor(self.config, self.ex, self.registro, self.parada, self.perm, self.perguntar, modo)

    def test_conjuntos_separados(self):
        visual, api = do_modo(VISUAL), do_modo(API)
        self.assertEqual(set(visual) | set(api), set(FERRAMENTAS) - {"usar_skill"})
        self.assertEqual({*do_modo(VISUAL, True), *do_modo(API, True)}, set(FERRAMENTAS))
        self.assertNotIn("meta_ads", visual)
        self.assertFalse(set(api) & {"agir", "clicar", "digitar", "ver_tela", "ver_elementos", "abrir", "focar_janela"})

    def test_visual_e_o_padrao_e_nao_chega_a_api(self):
        with mock.patch("agente.motor.MetaAds", side_effect=AssertionError("usou a API")):
            r = self.motor.executar("meta_ads", {"acao": "situacao"})
        self.assertTrue(r.erro)
        self.assertIn("Controle visual", r.texto)

    def test_api_nao_toca_no_computador(self):
        motor = self.no_modo(API)
        motor.ao_controlar = lambda: self.fail("tirou a janela da frente")
        for nome, args in (("agir", {"passos": [{"acao": "clicar", "alvo": "Salvar"}]}), ("ver_tela", {}),
                           ("abrir", {"aplicativo": "Calculadora"}), ("digitar", {"texto": "x"})):
            self.assertTrue(motor.executar(nome, args).erro, nome)
        self.assertEqual(self.ex.feito, [])
        with mock.patch("agente.motor.MetaAds") as meta:
            meta.return_value.situacao.return_value = {"contas": {}}
            self.assertFalse(motor.executar("meta_ads", {"acao": "situacao"}).erro)

    def test_instrucoes_de_cada_modo(self):
        visual, api = (instrucoes(self.config, self.perm, m) for m in (VISUAL, API))
        self.assertNotIn("meta_ads", visual)
        self.assertIn("não peça token", visual)
        self.assertIn("meta_ads", api)
        self.assertNotIn("ver_elementos", api)

    def test_navegador_do_agente_tambem_pede_autorizacao_para_a_meta(self):
        self.ex.endereco = "https://www.facebook.com/"
        self.bloqueia("abrir", url="https://www.facebook.com/")
        self.assertNotIn(("url", "https://www.facebook.com/"), self.ex.feito)
        self.ex.ativa = self.ex.sob_mouse = CHROME_AGENTE  # chegou lá por um link
        self.motor = self.novo_motor()
        self.bloqueia("ver_elementos")
        self.assertEqual(len(self.feitas), 2)
        self.perm.liberar("sites", "facebook.com", PERMITIDO, sempre=False)
        self.ok("ver_elementos")


class TestAtivacao(ComPerguntas):
    """Ligar uma campanha gasta dinheiro sem passar por um botão Publicar."""

    def test_chave_de_ativacao_e_perguntada_sempre_nos_sites_da_meta(self):
        meta = "adsmanager.facebook.com"
        for tipo, nome in (("caixa", "Ativar/desativar campanha"), ("botão", "Ativar"), ("caixa", "On/Off"),
                           ("botão", "Desativado"), ("caixa", "Turn on")):
            e = Elemento(1, tipo, nome)
            self.assertTrue(self.motor.politica.exige_autorizacao(e, meta), nome)
            self.assertTrue(self.motor.politica.critica(nome, meta), nome)
            self.assertFalse(self.motor.politica.exige_autorizacao(e, "example.com"), nome)
        for nome in ("Criar", "Avançar", "Vendas", "Orçamento da campanha Advantage+", "Campanhas ativas"):
            e = Elemento(1, "caixa", nome)
            self.assertFalse(self.motor.politica.exige_autorizacao(e, meta), nome)


class TestConexao(unittest.TestCase):
    def test_trocar_de_modo_abre_outra_conexao_com_o_contexto(self):
        criadas, enviadas = [], []

        class Cliente:
            def __init__(self, opcoes): criadas.append(opcoes)
            async def connect(self): pass
            async def disconnect(self): pass
            async def get_server_info(self): return {}

        async def conversar(cerebro, tarefa, motor, anexos):
            enviadas.append(tarefa)
            return ResultadoTarefa(True, "ok")

        from agente.config import carregar
        from agente.permissoes import Permissoes
        cerebro = claude_sdk.CerebroClaude(carregar())

        def mandar(modo):
            motor = mock.Mock(modo=modo, velocidade=EQUILIBRADO, permissoes=Permissoes(None), skills=Selecao())
            motor.parada.acionada = False
            asyncio.run(cerebro.executar("faça", motor, "Usuário: crie a campanha tste"))
        with mock.patch.object(claude_sdk, "ClaudeSDKClient", Cliente), \
                mock.patch.object(claude_sdk, "verificar_credencial", lambda c: "claude.ai"), \
                mock.patch.object(claude_sdk.CerebroClaude, "_conversar", conversar):
            for modo in (VISUAL, VISUAL, API):
                mandar(modo)
        self.assertEqual(len(criadas), 2)
        self.assertNotIn("mcp__pc__meta_ads", criadas[0].allowed_tools)
        self.assertNotIn("mcp__pc__agir", criadas[1].allowed_tools)
        self.assertIn("tste", enviadas[2])
        self.assertEqual(enviadas[1], "faça")


class TestInterface(_Ponte):
    """Herda a preparação; os testes da interface rodam em test_kronos."""

    def test_escolha_vale_na_proxima_mensagem_e_fica_guardada(self):
        self.assertEqual(self.ponte.iniciar()["execucao"], VISUAL)
        self.mandar("oi")
        self.ponte.escolher_execucao(API)
        self.mandar("oi")
        self.assertEqual([m.modo for m in self.cerebro.motores], [VISUAL, API])
        self.ponte.preferir("painel", True)
        self.assertEqual(json.loads((self.pasta / "interface.json").read_text("utf-8"))["execucao"], API)
        self.sessao.modo = VISUAL
        outra = Ponte(self.sessao, self.config, conversas=self.pasta / "conversas",
                      preferencias=self.pasta / "interface.json")
        self.assertEqual(outra.iniciar()["execucao"], API)
        with self.assertRaises(ValueError):
            self.ponte.escolher_execucao("outro")

    def test_programa_atualizado_com_a_janela_aberta_nao_segue_com_o_codigo_antigo(self):
        with mock.patch("agente.kronos._versao", lambda: -1):
            with self.assertRaisesRegex(ValueError, "atualizado"):
                self.ponte.enviar("oi", [])
        self.assertFalse(self.ponte._ocupado)
        self.mandar("oi")

    def test_nao_troca_durante_a_tarefa(self):
        self.ponte.enviar("esperar", [])
        with self.assertRaises(ValueError):
            self.ponte.escolher_execucao(API)
        self.ponte.parar()
        self.ate(lambda: self.eventos("pronto"))


for _n in [n for n in dir(_Ponte) if n.startswith("test_")]:
    setattr(TestInterface, _n, None)
del _Ponte


if __name__ == "__main__":
    unittest.main()
