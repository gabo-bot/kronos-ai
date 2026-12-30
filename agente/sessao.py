"""Uma conversa: cada mensagem do usuário vira uma execução, com parada, limites e
registro próprios; o cérebro guarda o contexto entre elas. Usada pelo chat e pelo terminal."""
from __future__ import annotations

import asyncio
import threading
import time
from pathlib import Path
from typing import Callable, Sequence

from .anexos import Anexo, descrever
from .cerebros import Cerebro
from .config import PASTA_EXECUCOES, Config
from .executores import criar_executor
from .executores.base import Executor
from .ferramentas import VISUAL
from .historico import Conversa
from .limpeza import aplicar, apagar_capturas
from .motor import Motor
from .parada import ExecucaoParada, Parada
from .permissoes import Permissoes
from .politica import AcaoBloqueada, checar_pasta_liberavel
from .registro import Registro
from .skills import Acervo, Selecao
from .velocidade import EQUILIBRADO

CONCLUIDA, FALHOU, INTERROMPIDA = 0, 1, 2


def resumir(a: dict | None) -> str:
    """Andamento em uma linha, para o painel e o chat."""
    if not a:
        return "Preparando"
    segundos = int(a["segundos"])
    partes = [f"Etapa {min(a['feitas'] + 1, a['total'])}/{a['total']}"] if a["total"] else []
    partes += [f"{a['acoes']} ações", f"{segundos // 60}:{segundos % 60:02d}"]
    return ("PAUSADO · " if a["pausada"] else "") + " · ".join(partes) + \
        (f" · {a['atual']}" if a["atual"] else "")


class Sessao:
    """executar(), nova_conversa(), abrir_conversa() e encerrar() devem ser chamados sempre da
    mesma thread; parar(), pausar(), continuar() e andamento(), de qualquer uma."""

    def __init__(self, config: Config, cerebro: Cerebro, executor: Executor | None = None,
                 criar_vigia: Callable | None = None, pasta: Path = PASTA_EXECUCOES,
                 permissoes: Permissoes | None = None, conversas: Path | None = None, skills: Acervo | None = None):
        """skills: de onde vêm; None não usa nenhuma. conversas: pasta do histórico; None não grava. criar_vigia: None usa a deste sistema."""
        if criar_vigia is None:
            from .sistema import vigia

            criar_vigia = vigia.Vigia
        self.config, self.cerebro = config, cerebro
        self.permissoes = permissoes or Permissoes()
        self.executor = executor or criar_executor(config, self.permissoes)  # define a escala da tela
        self._criar_vigia, self._pasta, self._conversas = criar_vigia, pasta, conversas
        self.skills = skills
        self.conversa = Conversa(conversas)
        self.modo, self.velocidade = VISUAL, EQUILIBRADO  # valem a partir da próxima mensagem
        self._loop = asyncio.new_event_loop()
        self._trava = threading.Lock()
        self._parada: Parada | None = None
        self._motor: Motor | None = None
        self.ao_evento: Callable[[str, str], None] | None = None
        self.ao_controlar: Callable[[], None] | None = None  # o agente vai usar a tela
        self.perguntar: Callable[..., str] | None = None     # ver Motor

    # --- de qualquer thread

    def _com_parada(self, acao: Callable[[Parada], None]) -> None:
        with self._trava:
            parada = self._parada
        if parada:
            acao(parada)

    def parar(self, motivo: str) -> None:
        self._com_parada(lambda p: p.acionar(motivo))

    def pausar(self) -> None:
        self._com_parada(Parada.pausar)

    def continuar(self) -> None:
        self._com_parada(Parada.continuar)

    def andamento(self) -> dict | None:
        motor = self._motor
        return motor.andamento() if motor else None

    # --- da thread da sessão

    def executar(self, tarefa: str, anexos: Sequence = ()) -> int:
        """anexos: Anexo ou caminho, escolhidos pelo usuário. O conteúdo vai para o modelo."""
        anexos = [Anexo.de(a) for a in anexos]
        self._liberar_anexos(anexos)
        parada = Parada()
        with self._trava:
            self._parada = parada
        vigia = registro = motor = None
        concluida = False
        regras = self.permissoes.grupo("limpeza")
        uso: dict = {}
        inicio = time.monotonic()
        contexto = self.conversa.contexto()
        skills = Selecao(self.skills.listar() if self.skills else (), self.conversa.skills)
        self.conversa.adicionar("usuario", tarefa, anexos, [s.nome for s in skills.escolhidas])
        tarefa = descrever(tarefa, anexos)
        try:
            vigia = self._criar_vigia(parada, lambda: motor.prazo() if motor else float("inf"),
                                      lambda: resumir(self.andamento()))
            vigia.iniciar()
            liberado = aplicar(self._pasta, regras)
            registro = Registro(self._pasta)
            registro.guardar_capturas = regras["capturas"] != "nao"

            def ouvir(tipo: str, mensagem: str) -> None:
                if tipo != "parcial":
                    vigia.mostrar(mensagem)
                if tipo == "agente":
                    self.conversa.adicionar("agente", mensagem)
                elif tipo == "skill":
                    self.conversa.usou(mensagem)
                if self.ao_evento:
                    self.ao_evento(tipo, mensagem)

            registro.ouvinte = ouvir
            parada.ao_parar = lambda motivo: registro.evento("parada", f"EMERGÊNCIA: {motivo}")
            if liberado:
                registro.evento("limpeza", f"{liberado / 1048576:.1f} MB de execuções antigas apagados")
            registro.evento("tarefa", tarefa)
            self._motor = motor = Motor(self.config, self.executor, registro, parada, self.permissoes,
                                        self.perguntar, self.modo, self.velocidade, skills)
            motor.ao_controlar = self.ao_controlar
            for s in skills.escolhidas:
                registro.evento("skill", s.nome)

            def desobstruir() -> None:
                vigia.desviar()
                if self.ao_controlar:
                    self.ao_controlar()

            motor.ao_obstruir = desobstruir
            resultado = self._loop.run_until_complete(self.cerebro.executar(
                tarefa, motor, contexto, **({"anexos": anexos} if anexos else {})))
            uso = resultado.uso
            parada.conferir()
            repetido = resultado.relato.strip() == registro.ultima_fala
            registro.evento("fim", ("Encerrado pelo agente. " if resultado.sucesso else "Falhou. ")
                            + ("" if repetido else resultado.relato), sucesso=resultado.sucesso)
            concluida = resultado.sucesso
            return CONCLUIDA if resultado.sucesso else FALHOU
        except ExecucaoParada as e:
            registro.evento("fim", str(e), sucesso=False)
            self.conversa.adicionar("alerta", str(e))
            return INTERROMPIDA
        except KeyboardInterrupt:
            parada.acionar("Ctrl+C no terminal")
            return INTERROMPIDA
        except Exception as e:
            self.conversa.adicionar("alerta", f"Erro: {e}")
            if registro:
                registro.evento("fim", f"Erro: {e}", sucesso=False)
            elif self.ao_evento:
                self.ao_evento("fim", f"Erro: {e}")
            else:
                print(f"Erro: {e}")
            return FALHOU
        finally:
            with self._trava:
                self._parada = None
            self._motor = None
            self.executor.soltar_tudo()
            if motor:
                motor.encerrar()
                segundos = time.monotonic() - inicio
                registro.evento("medidas", f"{segundos:.0f} s, {motor.acoes} ações, "
                                f"{motor.imagens} imagens" + "".join(f", {k}: {v}" for k, v in uso.items()),
                                segundos=round(segundos, 1), acoes=motor.acoes, imagens=motor.imagens,
                                modelo=self.config.modelo, velocidade=self.velocidade, **uso)
            if vigia:
                vigia.encerrar()
            if registro:
                print(f"Registro: {registro.pasta}")
                registro.fechar()
                if concluida and regras["capturas"] == "problemas":  # o texto do registro fica
                    apagar_capturas(registro.pasta)

    def _trocar(self, conversa: Conversa) -> None:
        self._loop.run_until_complete(self.cerebro.encerrar())
        self.permissoes.esquecer_conversa()
        self.conversa = conversa

    def _liberar_anexos(self, anexos: Sequence[Anexo]) -> None:
        """Anexar autoriza o agente a ler aquele arquivo, e só ele, enquanto durar a conversa."""
        for a in anexos:
            for caminho in {a.caminho, a.copia} - {""}:
                try:
                    p = checar_pasta_liberavel(caminho)
                except AcaoBloqueada:
                    continue
                if not self.permissoes.tem("pastas", str(p)):
                    self.permissoes.liberar("pastas", str(p), a.nome, sempre=False)

    def nova_conversa(self) -> None:
        self._trocar(Conversa(self._conversas))

    def abrir_conversa(self, id: str) -> Conversa:
        self._trocar(Conversa.abrir(id, self._conversas))
        self._liberar_anexos([Anexo.de(a) for m in self.conversa.mensagens for a in m.get("anexos", ())])
        return self.conversa

    def descansar(self) -> None:
        """Fecha o processo do Claude, para liberar memória. A próxima mensagem abre outro e
        reenvia o texto da conversa."""
        self._loop.run_until_complete(self.cerebro.encerrar())

    def encerrar(self) -> None:
        if not self._loop.is_closed():
            self._loop.run_until_complete(self.cerebro.encerrar())
            self._loop.run_until_complete(self._loop.shutdown_default_executor())
            self._loop.close()
