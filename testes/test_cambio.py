"""Conversão entre real e dólar, sem usar a internet."""
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from agente.cambio import Cambio, SemCotacao
from agente.ferramentas import API, VISUAL, do_modo
from testes.test_motor import Base

HOJE = datetime(2026, 12, 13, 10, 0)


class Fontes:
    """Responde como o Banco Central e o Frankfurter."""

    def __init__(self):
        self.bc = {"value": [{"cotacaoCompra": "5.74010", "cotacaoVenda": "5.74070", "dataHoraCotacao": "2026-12-11 13:09:20.232493"}]}
        self.bce = {"date": "2026-12-11", "rates": {"BRL": "5.7373"}}
        self.pedidos = []

    def __call__(self, url):
        self.pedidos.append(url)
        r = self.bc if "bcb.gov.br" in url else self.bce
        if isinstance(r, Exception):
            raise r
        return r


class TestCambio(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.arquivo, self.fontes, self.agora = Path(t.name) / "cambio.json", Fontes(), HOJE
        self.cambio = self.novo()

    def novo(self):
        return Cambio(self.arquivo, self.fontes, lambda: self.agora)

    def test_converte_nos_dois_sentidos_com_fonte_e_data(self):
        texto = self.cambio.converter([100000, 3.6, 0], "BRL")
        self.assertIn("R$ 100.000,00 = US$ 17.419,48", texto)  # 17419.4785...
        self.assertIn("R$ 3,60 = US$ 0,63", texto)
        self.assertIn("US$ 1 = R$ 5,7407. Fonte: Banco Central do Brasil", texto)
        self.assertIn("11/12/2026 às 13:09", texto)
        self.assertIn("Consultada em 13/12/2026 às 10:00", texto)
        self.assertIn("US$ 17.419,48 = R$ 100.000,01", self.cambio.converter([17419.48], "USD"))

    def test_arredonda_centavos_como_dinheiro(self):
        self.fontes.bc["value"][0]["cotacaoVenda"] = "5.00000"
        self.assertIn("US$ 2,01 = R$ 10,05", self.cambio.converter([2.01], "USD"))
        self.assertIn("R$ 0,125 = US$ 0,03", self.cambio.converter([0.125], "BRL"))  # 0,025 sobe
        self.assertIn("US$ 1 = R$ 5,0000", self.cambio.converter([1], "BRL"))

    def test_guarda_e_atualiza_quando_envelhece(self):
        self.cambio.converter([1], "BRL")
        self.agora += timedelta(minutes=29)
        self.novo().converter([1], "USD")  # outra execução aproveita a guardada
        self.assertEqual(len(self.fontes.pedidos), 1)
        self.agora += timedelta(minutes=2)
        self.fontes.bc["value"][0]["cotacaoVenda"] = "6.00000"
        self.assertIn("R$ 6,0000", self.cambio.converter([1], "USD"))
        self.assertEqual(len(self.fontes.pedidos), 2)

    def test_segunda_fonte(self):
        for ruim in (OSError("fora"), {"value": []}, {"value": [{"cotacaoVenda": "0", "dataHoraCotacao": "2026-12-11 13:09:20"}]},
                     {"value": [{"cotacaoVenda": "5.1", "dataHoraCotacao": "2026-11-01 13:09:20"}]}, {}):
            self.arquivo.unlink(missing_ok=True)
            self.fontes.bc = ruim
            texto = self.cambio.converter([1], "USD")
            self.assertIn("R$ 5,7373. Fonte: Banco Central Europeu", texto)
            self.assertIn("não informa o horário", texto)

    def test_sem_resposta_usa_a_ultima_com_aviso_e_depois_recusa(self):
        self.cambio.converter([1], "USD")
        self.fontes.bc = self.fontes.bce = OSError("sem internet")
        self.agora += timedelta(hours=23)
        self.assertIn("ATENÇÃO", self.cambio.converter([1], "USD"))
        self.agora += timedelta(hours=2)
        with self.assertRaises(SemCotacao):
            self.cambio.converter([1], "USD")

    def test_arquivo_estragado_nao_vira_cotacao(self):
        self.fontes.bc = self.fontes.bce = OSError()
        for conteudo in ("x", "{}", "[]", json.dumps({"valor": "NaN", "fonte": "", "data": "", "consultada": HOJE.isoformat()}),
                         json.dumps({"valor": "5", "fonte": "", "data": "", "consultada": "2027-01-01T00:00:00"})):
            self.arquivo.write_text(conteudo)
            with self.assertRaises(SemCotacao):
                self.cambio.cotacao()


class TestNoMotor(Base):
    def test_ferramenta_nos_dois_modos_sem_tocar_na_tela(self):
        self.assertIn("converter_moeda", do_modo(VISUAL))
        self.assertIn("converter_moeda", do_modo(API))
        self.motor._cambio = Cambio(self.tmp / "c.json", Fontes(), lambda: HOJE)
        r = self.motor.executar("converter_moeda", {"valores": [100000], "de": "BRL"})
        self.assertIn("17.419,48", r.texto)
        self.assertEqual(self.ex.feito, [])
        self.assertTrue(self.motor.executar("converter_moeda", {"valores": [-1], "de": "BRL"}).erro)
        self.assertTrue(self.motor.executar("converter_moeda", {"valores": [1], "de": "EUR"}).erro)

    def test_falha_nao_inventa(self):
        self.motor._cambio = Cambio(self.tmp / "c.json", mock.Mock(side_effect=OSError), lambda: HOJE)
        r = self.motor.executar("converter_moeda", {"valores": [5], "de": "USD"})
        self.assertTrue(r.erro)
        self.assertNotRegex(r.texto, r"R\$ \d")


if __name__ == "__main__":
    unittest.main()
