"""O núcleo não pode depender do Windows, e os dados têm de sobreviver à troca de computador.

A parte "em um Mac" é uma imitação: troca o nome do sistema e tira as funções do Windows. Ela pega dependências
esquecidas, mas não substitui um teste em um Mac de verdade.
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agente import historico, permissoes, sistema
from agente.anexos import Anexo, Deposito
from agente.config import RAIZ
from agente.permissoes import BLOQUEADO, PERMITIDO, Permissoes

NO_MAC = """
import asyncio, ctypes, os, platform, subprocess, sys, tkinter
import claude_agent_sdk, PIL.Image, PIL.ImageGrab
sys.platform = "darwin"
platform.machine = lambda: "arm64"
for m, n in ((ctypes, "WinDLL"), (ctypes, "OleDLL"), (ctypes, "windll"), (ctypes, "WINFUNCTYPE"), (os, "startfile"),
             (subprocess, "CREATE_NO_WINDOW")):
    delattr(m, n)
sys.modules["ctypes.wintypes"] = sys.modules["winreg"] = sys.modules["msvcrt"] = sys.modules["comtypes"] = None
"""


def no_mac(codigo: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-c", NO_MAC + codigo], cwd=RAIZ, capture_output=True, text=True,
                          encoding="utf-8", env={**__import__("os").environ, "PYTHONIOENCODING": "utf-8"})


class TestNucleo(unittest.TestCase):
    def test_so_a_pasta_do_sistema_conhece_o_windows(self):
        proibido = re.compile(r"WinDLL|wintypes|windll|startfile|comtypes|winreg|win32|\w\.exe\b|\.bat\b")
        for p in (RAIZ / "agente").rglob("*.py"):
            if "sistema" not in p.parts:
                for n, linha in enumerate(p.read_text("utf-8").splitlines(), 1):
                    if proibido.search(linha.split("  #")[0]):
                        self.fail(f"{p.relative_to(RAIZ)}:{n} depende do Windows: {linha.strip()}")

    def test_o_nucleo_carrega_sem_o_windows(self):
        r = no_mac("""
from agente import sistema, sessao, historico, documentos, anexos, politica
from agente.cerebros import claude_sdk
from agente.cerebros.base import instrucoes
from agente.config import carregar
from agente.permissoes import Permissoes
print(sistema.NOME, sistema.ARQUITETURA, claude_sdk.CLAUDE_EXE.name)
t = instrucoes(carregar(), Permissoes(None))
assert "Mac dele" in t and "Windows" not in t and "Bloco de Notas" not in t
assert "terminal" in politica.PROCESSOS_PROIBIDOS and "safari" in politica.NAVEGADORES
""")
        self.assertEqual((r.returncode, r.stdout.strip()), (0, "macos arm64 claude"), r.stderr)

    def test_o_que_falta_no_mac_e_dito_com_clareza(self):
        for codigo in ("import agente.kronos", "from agente.executores import criar_executor as c\n"
                       "from agente.config import carregar\nfrom agente.permissoes import Permissoes\nc(carregar(), Permissoes(None))"):
            r = no_mac(codigo)
            self.assertIn("ainda não tem esta parte para macOS (arm64)", r.stderr)

    def test_regras_dos_dois_sistemas_tem_os_mesmos_nomes(self):
        from agente.sistema.macos import regras as mac
        from agente.sistema.windows import regras as win
        nomes = lambda m: {n for n in vars(m) if n.isupper() or n == "pastas_proibidas"}
        self.assertEqual(nomes(mac), nomes(win))
        for m in (mac, win):
            self.assertFalse(m.PROCESSOS_PROIBIDOS & m.NAVEGADORES)
            self.assertTrue(all(n == n.lower() for n in m.PROCESSOS_PROIBIDOS | m.NAVEGADORES))

    def test_todos_os_modulos_existem_no_windows(self):
        for n in sistema.MODULOS:
            self.assertTrue(getattr(sistema, n).__name__.endswith(f"windows.{n}"))


class TestMudanca(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.velho, self.novo = Path(t.name, "velho"), Path(t.name, "novo")
        self.velho.mkdir()

    def test_conversa_e_anexo_seguem_para_outra_pasta(self):
        original = self.velho / "nota.txt"
        original.write_text("conteúdo", "utf-8")
        c = historico.Conversa(self.velho / "conversas")
        c.adicionar("usuario", "leia", [Deposito(self.velho / "conversas").guardar(original)])
        gravado = json.loads((self.velho / "conversas" / f"{c.id}.json").read_text("utf-8"))
        self.assertRegex(gravado["mensagens"][0]["anexos"][0]["copia"], r"^arquivos/anexos/\w+/nota\.txt$")
        shutil.move(self.velho, self.novo)
        aberta = historico.Conversa.abrir(c.id, self.novo / "conversas")
        a = Anexo.de(aberta.mensagens[0]["anexos"][0])
        self.assertEqual(a.em_uso.read_text("utf-8"), "conteúdo")
        self.assertTrue(a.em_uso.is_relative_to(self.novo))
        aberta.salvar()
        historico.excluir(c.id, self.novo / "conversas")
        self.assertFalse(a.em_uso.exists())

    def test_nome_de_arquivo_vindo_de_outro_sistema(self):
        self.assertEqual(Anexo.de("C:\\Pasta\\nota.txt").nome, "nota.txt")
        self.assertEqual(Anexo.de("/Users/a/nota.txt").nome, "nota.txt")

    def test_permissoes_do_mesmo_sistema_acompanham_a_pasta(self):
        arq = self.velho / "permissoes.json"
        p = Permissoes(arq)
        p.liberar("aplicativos", "winword.exe", "Word", sempre=True)
        self.assertNotIn(RAIZ.name, arq.read_text("utf-8"))
        with mock.patch.object(permissoes, "RAIZ", self.novo):
            outra = Permissoes(arq)
        self.assertTrue(outra.tem("pastas", str(self.novo / "arquivos")))
        self.assertTrue(outra.tem("aplicativos", "winword.exe"))

    def test_em_outro_sistema_so_valem_as_regras_gerais(self):
        arq = self.velho / "permissoes.json"
        p = Permissoes(arq)
        p.liberar("aplicativos", "winword.exe", "Word", sempre=True)
        p.liberar("botoes", "enviar @ outlook.exe", "Enviar", sempre=True)
        p.liberar("sites", "exemplo.com", PERMITIDO, sempre=True)
        p.definir("limites", "acoes", 123)
        with mock.patch.object(sistema, "NOME", "macos"):
            mac = Permissoes(arq)
        self.assertFalse(mac.tem("aplicativos", "winword.exe") or mac.tem("botoes", "enviar @ outlook.exe"))
        self.assertEqual((mac.site("exemplo.com"), mac.site("facebook.com"), mac.valor("limites", "acoes")),
                         (PERMITIDO, BLOQUEADO, 123))

    def test_arquivo_de_antes_desta_versao(self):
        arq = self.velho / "permissoes.json"
        arq.write_text(json.dumps({"aplicativos": {"winword.exe": "Word"}, "pastas": {str(RAIZ / "arquivos"): "A"}}), "utf-8")
        p = Permissoes(arq)
        self.assertTrue(p.tem("aplicativos", "winword.exe") and p.tem("pastas", str(RAIZ / "arquivos")))
        d = json.loads(arq.read_text("utf-8"))
        self.assertEqual((d["sistema"], d["pastas"]), ("windows", {"<projeto>/arquivos": "A"}))


if __name__ == "__main__":
    unittest.main()
