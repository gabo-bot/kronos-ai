"""Abertura de programas, páginas, pastas e arquivos."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Callable

from ...config import PERFIL_NAVEGADOR
from ...executores.base import Aplicativo, Janela
from ...permissoes import BLOQUEADO, PERMITIDO
from .api import u32
from .janelas import fantasma, pacote, pid_da, processo_da_janela


class Aplicativos:
    @property
    def _regras(self) -> str:
        """Bloqueio de sites por DNS no navegador do agente."""
        sites = self._permissoes.listar("sites")
        regras = [f"MAP {h} ~NOTFOUND, MAP *.{h} ~NOTFOUND" for h, s in sites.items() if s == BLOQUEADO]
        # Um subdomínio permitido dentro de um site bloqueado.
        regras += [f"EXCLUDE {h}, EXCLUDE *.{h}" for h, s in sites.items() if s == PERMITIDO
                   and any(h.endswith("." + b) for b, t in sites.items() if t == BLOQUEADO)]
        return ", ".join(regras)

    def aplicativos(self) -> list[Aplicativo]:
        return self._arvore.aplicativos()

    @staticmethod
    def _pertence(janela: Janela, app: Aplicativo) -> bool:
        """Uma janela qualquer que surja na mesma hora não pode herdar a autorização."""
        if janela.perfil_isolado:
            return False
        return janela.processo in app.executaveis if app.executaveis else \
            pacote(janela.id).lower() == app.id.lower()

    def abrir_aplicativo(self, app: Aplicativo, continuar: Callable[[], None]) -> Janela:
        antes = {j.id for j in self._listar()}
        subprocess.Popen(["explorer.exe", f"shell:AppsFolder\\{app.id}"])
        inicio = time.monotonic()
        while time.monotonic() < inicio + 25:
            time.sleep(0.1)
            continuar()
            dele = [j for j in self._listar() if self._pertence(j, app)]
            # Programas de janela única só trazem a existente para a frente.
            novas = [j for j in dele if j.id not in antes]
            # Aplicativos da loja nascem numa janela provisória, trocada pela definitiva; na primeira abertura
            # isso pode passar de 4 s.
            alvo = next((j for j in novas if j.classe != "Windows.UI.Core.CoreWindow"
                         or time.monotonic() > inicio + 15), None)
            dele = [j for j in dele if j.id in antes and not fantasma(j.id)]
            if alvo is None and dele:
                frente = u32.GetForegroundWindow()
                na_frente = next((j for j in dele if j.id == frente), None)
                if na_frente and time.monotonic() > inicio + 1:
                    alvo = na_frente
                elif time.monotonic() > inicio + 4:
                    alvo = dele[0]
            if alvo:
                time.sleep(0.8 if alvo.id not in antes else 0.1)
                continuar()
                if not any(j.id == alvo.id for j in self._listar()):
                    continue
                self.focar(alvo)
                return alvo
        raise OSError(f"{app.nome} foi iniciado, mas nenhuma janela dele apareceu em 25 s.")

    def abrir_url(self, url: str, continuar: Callable[[], None]) -> None:
        bases = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
        opcoes = [Path(b, r) for r in (r"Google\Chrome\Application\chrome.exe",
                                       r"Microsoft\Edge\Application\msedge.exe") for b in bases if b]
        exe = next((p for p in opcoes if p.is_file()), None)
        if exe is None:
            raise OSError("Chrome ou Edge não encontrado.")
        isoladas, regras = [j for j in self._listar() if j.perfil_isolado], self._regras
        if any(f"--host-resolver-rules={regras} " not in processo_da_janela(j.id, pid_da(j.id))[1] for j in isoladas):
            # Aberto por uma execução com outros bloqueios: reabre com os atuais.
            for j in isoladas:
                u32.PostMessageW(j.id, 0x10, 0, 0)
            fim = time.monotonic() + 8
            while any(j.perfil_isolado for j in self._listar()) and time.monotonic() < fim:
                continuar()
                time.sleep(0.2)
            time.sleep(1)
            isoladas = []
        # Perfil separado: sem os logins, senhas e abas do usuário.
        subprocess.Popen([str(exe), f"--user-data-dir={PERFIL_NAVEGADOR}", "--no-first-run",
                          "--no-default-browser-check", "--start-maximized", "--hide-crash-restore-bubble",
                          "--force-renderer-accessibility", "--disk-cache-size=52428800",
                          f"--host-resolver-rules={regras} ", url])
        fim = time.monotonic() + 15
        titulos = {(j.id, j.titulo) for j in isoladas}
        while time.monotonic() < fim:
            time.sleep(0.2)
            continuar()
            atuais = [j for j in self._listar() if j.perfil_isolado]
            # Aba nova muda o título da janela existente; a mesma página pode não mudar.
            alvo = next((j for j in atuais if (j.id, j.titulo) not in titulos), None)
            if alvo is None and isoladas and atuais and time.monotonic() > fim - 12:
                alvo = atuais[0]
            if alvo:
                self.focar(alvo)
                return
        raise OSError("O navegador não abriu em 15 s.")

    def abrir_pasta(self, pasta: str, continuar: Callable[[], None]) -> None:
        subprocess.Popen(["explorer.exe", pasta])
        fim = time.monotonic() + 12
        while time.monotonic() < fim:
            time.sleep(0.3)
            continuar()
            for j in self._listar():
                if j.processo == "explorer.exe" and j.classe == "CabinetWClass" and any(
                        p.lower() == pasta.lower() for p, _ in self._arvore.explorador(j.id)):
                    self.focar(j)
                    return
        raise OSError("O Explorador não abriu a pasta em 12 s.")

    def abrir_arquivo(self, arquivo: str, continuar: Callable[[], None]) -> Janela:
        antes = {j.id: j.titulo for j in self._listar()}
        os.startfile(arquivo)
        fim = time.monotonic() + 20
        while time.monotonic() < fim:
            time.sleep(0.3)
            continuar()
            # Janela nova, ou existente que passou a mostrar o arquivo em outra aba.
            alvo = next((j for j in self._listar() if antes.get(j.id) != j.titulo
                         and (j.id not in antes or Path(arquivo).stem.lower() in j.titulo.lower())), None)
            if alvo:
                time.sleep(0.8)
                continuar()
                self.focar(alvo)
                return alvo
        raise OSError("O arquivo foi aberto, mas nenhuma janela nova apareceu em 20 s.")
