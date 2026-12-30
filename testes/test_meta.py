"""Integração com a Marketing API: regras conferidas sem rede e sem conta.

Rodar: .venv\\Scripts\\python -m unittest -b testes.test_meta
"""
import io
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

from agente import credenciais, meta_ads
from agente.meta_ads import ErroMeta, MetaAds
from agente.permissoes import Permissoes

CONTA, TOKEN = "act_111", "TOKEN-SECRETO-123456789"


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.perm = Permissoes(None)
        self.perm.definir("meta", "contas", {CONTA: "Loja"})
        self.perm.definir("meta", "dominios", {"loja.com": ""})
        self.pedidos, self.autoriza, self.moeda = [], True, "BRL"
        self.campanha = {"account_id": "111", "status": "PAUSED"}
        self.conjuntos, self.status = [], "PAUSED"
        self.meta = MetaAds(self.perm, lambda: TOKEN, lambda c: self.autoriza, self.http,
                            Path(tmp.name) / "criados.json")

    def http(self, metodo, caminho, dados, token):
        self.pedidos.append((metodo, caminho, dados))
        if metodo == "POST":
            return {"id": "900"} if "execution_options" not in dados else {"success": True}
        return {CONTA: {"currency": self.moeda}, "500": self.campanha, "500/adsets": {"data": self.conjuntos},
                "600": {"account_id": "111", "campaign_id": "500"}, "900": {"status": self.status}}[caminho]

    @property
    def posts(self):
        return [p for p in self.pedidos if p[0] == "POST"]

    def recusa(self, trecho, *args, **kw):
        with self.assertRaises(ErroMeta) as e:
            self.meta.criar(*args, **kw)
        self.assertIn(trecho, str(e.exception))
        self.assertEqual(self.posts, [], "chegou a enviar à Meta")


CBO = {"name": "C", "objective": "OUTCOME_SALES", "special_ad_categories": []}


class TestCriacao(Base):
    def test_campanha_valida_antes_e_nasce_pausada(self):
        r = self.meta.criar("111", "campanha", {**CBO, "bid_strategy": "LOWEST_COST_WITH_BID_CAP"},
                            orcamento_diario=49.9)
        self.assertEqual(r, {"id": "900", "status": "PAUSED"})
        validar, criar = self.posts
        self.assertEqual(validar[2].pop("execution_options"), ["validate_only"])
        self.assertEqual(validar, criar)
        self.assertEqual((criar[1], criar[2]["status"], criar[2]["daily_budget"]),
                         (f"{CONTA}/campaigns", "PAUSED", 4990))

    def test_conjunto_abo_com_bid(self):
        self.meta.criar(CONTA, "conjunto", {"name": "J", "campaign_id": "500", "billing_event": "IMPRESSIONS",
                                            "bid_strategy": "COST_CAP"}, orcamento_diario=10, bid=7.35)
        d = self.posts[-1][2]
        self.assertEqual((d["daily_budget"], d["bid_amount"], d["status"]), (1000, 735, "PAUSED"))

    def test_anuncio_em_campanha_pausada(self):
        self.meta.criar(CONTA, "anuncio", {"name": "A", "adset_id": "600", "creative": {"creative_id": "1"}})
        self.assertEqual(self.posts[-1][2]["status"], "PAUSED")

    def test_moeda_sem_centavos(self):
        self.moeda = "JPY"
        self.meta.criar(CONTA, "campanha", dict(CBO), orcamento_diario=40)
        self.assertEqual(self.posts[-1][2]["daily_budget"], 40)

    def test_avisa_se_nao_ficou_pausado(self):
        self.status = "ACTIVE"
        with self.assertRaisesRegex(ErroMeta, "ATENÇÃO"):
            self.meta.criar(CONTA, "campanha", dict(CBO))


class TestLimites(Base):
    def test_nao_ativa_nem_aceita_valor_por_fora(self):
        for campo in ("status", "daily_budget", "lifetime_budget", "bid_amount", "spend_cap", "access_token",
                      "configured_status"):
            self.recusa("não aceitos", CONTA, "campanha", {**CBO, campo: "ACTIVE"})

    def test_conta(self):
        for conta in (None, "222", "act_222"):
            self.recusa("Conta não autorizada", conta, "campanha", dict(CBO))
        self.autoriza = False
        self.recusa("não autorizou", CONTA, "campanha", dict(CBO))

    def test_orcamento_e_bid(self):
        self.recusa("limite", CONTA, "campanha", dict(CBO), orcamento_diario=50.01)
        self.conjuntos = [{"daily_budget": "4500"}]
        j = {"name": "J", "campaign_id": "500"}
        self.recusa("limite", CONTA, "conjunto", j, orcamento_diario=10)  # soma dos conjuntos
        self.conjuntos = []
        self.recusa("bid", CONTA, "conjunto", j, orcamento_diario=10, bid=20.01)
        self.recusa("exige o valor do bid", CONTA, "conjunto", {**j, "bid_strategy": "COST_CAP"},
                    orcamento_diario=10)
        self.recusa("CBO", CONTA, "conjunto", j)  # nem na campanha nem no conjunto
        self.campanha["daily_budget"] = "5000"
        self.recusa("CBO", CONTA, "conjunto", j, orcamento_diario=10)  # nos dois

    def test_soma_do_dia(self):
        for _ in range(2):
            self.meta.criar(CONTA, "campanha", dict(CBO), orcamento_diario=50)
        self.pedidos.clear()
        self.recusa("hoje", CONTA, "campanha", dict(CBO), orcamento_diario=1)

    def test_so_em_campanha_pausada_e_da_conta(self):
        self.campanha["status"] = "ACTIVE"
        self.recusa("não está pausada", CONTA, "conjunto", {"name": "J", "campaign_id": "500"}, orcamento_diario=5)
        self.recusa("não está pausada", CONTA, "anuncio", {"name": "A", "adset_id": "600"})
        self.campanha.update(status="PAUSED", account_id="222")
        self.recusa("não é da conta", CONTA, "conjunto", {"name": "J", "campaign_id": "500"}, orcamento_diario=5)
        self.recusa("id numérico", CONTA, "conjunto", {"name": "J", "campaign_id": "500/../me"}, orcamento_diario=5)

    def test_destinos(self):
        def criativo(link):
            return {"name": "X", "object_story_spec": {"link_data": {"link": link}}}
        for link in ("https://outra.com/x", "https://loja.com.golpe.com", "http://x@golpe.com/loja.com"):
            self.recusa("destino", CONTA, "criativo", criativo(link))
        self.recusa("https://", CONTA, "criativo", criativo("golpe.com"))
        self.meta.criar(CONTA, "criativo", criativo("https://www.loja.com/p?utm=1"))

    def test_categoria_especial_e_obrigatoria(self):
        self.recusa("special_ad_categories", CONTA, "campanha", {"name": "C", "objective": "OUTCOME_SALES"})


class TestToken(Base):
    def test_sem_token(self):
        with self.assertRaisesRegex(ErroMeta, "não configurada"):
            MetaAds(self.perm, lambda: None, lambda c: True).situacao()

    def test_nao_aparece_em_endereco_erro_nem_resposta(self):
        pedidos = []

        def abrir(pedido, timeout):
            pedidos.append(pedido)
            if len(pedidos) == 1:
                return io.BytesIO(json.dumps({"data": [{"access_token": TOKEN, "name": "Página"}],
                                              "paging": {"next": f"https://x?access_token={TOKEN}"}}).encode())
            raise urllib.error.HTTPError(pedido.full_url, 400, "x", {}, io.BytesIO(
                b'{"error":{"message":"invalido","code":190}}'))

        meta = MetaAds(self.perm, lambda: TOKEN, lambda c: True)
        with mock.patch.object(meta_ads.urllib.request, "urlopen", abrir):
            r = meta.consultar(None, "paginas")
            with self.assertRaises(ErroMeta) as e:
                meta.consultar(CONTA, "campanhas")
        self.assertEqual(r, {"data": [{"name": "Página"}]})
        self.assertNotIn(TOKEN, str(e.exception) + "".join(p.full_url for p in pedidos))
        self.assertTrue(all(p.full_url.startswith("https://graph.facebook.com/") for p in pedidos))
        self.assertEqual(pedidos[0].get_header("Authorization"), f"Bearer {TOKEN}")

    def test_cofre_do_windows(self):
        nome = "AgenteIA/teste-unitario"
        self.addCleanup(credenciais.apagar, nome)
        credenciais.guardar(nome, "valor çã")
        self.assertEqual(credenciais.ler(nome), "valor çã")
        credenciais.apagar(nome)
        self.assertIsNone(credenciais.ler(nome))


if __name__ == "__main__":
    unittest.main()
