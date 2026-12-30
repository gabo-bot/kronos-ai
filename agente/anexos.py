"""Arquivos que o usuário anexa a uma mensagem: o que vai para o modelo e as cópias que ficam no histórico.

Imagens e PDFs curtos vão como são; documentos, planilhas e textos vão como texto. Os demais entram só
pelo caminho, e o agente os envia com as ferramentas que já tem."""
from __future__ import annotations

import base64
import hashlib
import io
import re
import secrets
import shutil
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Iterable, Sequence

from PIL import Image, ImageOps

from . import documentos
from .config import RAIZ

PASTA_COLADAS = RAIZ / "arquivos" / "coladas"  # versões anteriores; as novas ficam no Deposito
IMAGENS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
MAX_MB = 25
_LADO_MODELO = 1568  # acima disso o modelo reduz a imagem de qualquer forma
_PDF_PAGINAS, _PDF_MB = 20, 8        # até aqui o PDF vai inteiro, com figuras e layout
_PDFS_MB = 16                         # somando todos os da mensagem
_MAX_MENSAGEM = 90_000               # caracteres de documentos em uma mensagem
_ERROS_IMAGEM = (OSError, ValueError, SyntaxError, Image.DecompressionBombError)


@dataclass(frozen=True)
class Anexo:
    nome: str
    caminho: str     # onde o usuário o escolheu
    copia: str = ""  # como era quando foi enviado

    @classmethod
    def de(cls, valor) -> "Anexo":
        """Aceita também o que as conversas antigas guardavam: só o caminho."""
        if isinstance(valor, cls):
            return valor
        if isinstance(valor, dict):
            return cls(str(valor["nome"]), str(valor["caminho"]), str(valor.get("copia") or ""))
        return cls(re.split(r"[\\/]", str(valor))[-1], str(valor))

    def guardar(self) -> dict:
        return asdict(self)

    @property
    def enviado(self) -> Path:
        """O conteúdo como foi enviado."""
        return Path(self.copia) if self.copia and Path(self.copia).is_file() else Path(self.caminho)

    @property
    def em_uso(self) -> Path:
        """O arquivo do usuário; se ele já não estiver lá, a cópia."""
        return Path(self.caminho) if not self.copia or Path(self.caminho).is_file() else Path(self.copia)


def eh_imagem(caminho: Path | str) -> bool:
    return Path(caminho).suffix.lower() in IMAGENS


def descrever(tarefa: str, anexos: Sequence) -> str:
    """A mensagem como o modelo a lê, com o caminho de cada arquivo."""
    return tarefa + ("\n\nArquivos anexados pelo usuário:\n" + "\n".join(
        f"- {Anexo.de(a).em_uso}" for a in anexos) if anexos else "")


# --- para o modelo

def _reduzida(origem, lado: int) -> tuple[str, str]:
    """(tipo, base64) com no máximo `lado` pixels no lado maior."""
    with Image.open(origem) as original:
        imagem = ImageOps.exif_transpose(original)
        imagem.thumbnail((lado, lado))
        transparente = imagem.mode in ("RGBA", "LA", "PA") or "transparency" in imagem.info
        saida = io.BytesIO()
        if transparente:
            imagem.convert("RGBA").save(saida, "PNG")
        else:
            imagem.convert("RGB").save(saida, "JPEG", quality=88)
    return f"image/{'png' if transparente else 'jpeg'}", base64.b64encode(saida.getvalue()).decode()


def para_modelo(origem) -> dict:
    tipo, dados = _reduzida(origem, _LADO_MODELO)
    return {"type": "image", "source": {"type": "base64", "media_type": tipo, "data": dados}}


def _pdf_inteiro(p: Path) -> bool:
    return p.suffix.lower() == ".pdf" and p.stat().st_size <= _PDF_MB * 1048576 and \
        documentos.paginas(p) <= _PDF_PAGINAS


def blocos(anexos: Iterable) -> list[dict]:
    """Conteúdo dos anexos para a mensagem enviada ao modelo. O que não der para ler é dito a ele."""
    saida, sobra, marca = [], _MAX_MENSAGEM, secrets.token_hex(4)
    sobra_pdf = _PDFS_MB * 1048576

    def dizer(texto: str) -> None:
        saida.append({"type": "text", "text": texto})

    for a in map(Anexo.de, anexos):
        p, nome = a.enviado, a.nome.replace('"', "'")
        try:
            if eh_imagem(p):
                bloco = para_modelo(p)
                dizer(f'Imagem anexada: "{nome}"')
                saida.append(bloco)
                continue
            if _pdf_inteiro(p) and p.stat().st_size <= sobra_pdf:
                sobra_pdf -= p.stat().st_size
                saida.append({"type": "document", "title": nome, "source": {
                    "type": "base64", "media_type": "application/pdf",
                    "data": base64.b64encode(p.read_bytes()).decode()}})
                continue
            texto = documentos.ler(p)
            trecho, partes = documentos.parte(texto)
            if len(trecho) > sobra:
                dizer(f'Anexo "{nome}": não coube nesta mensagem. Leia com ler_arquivo.')
                continue
            sobra -= len(trecho)
            aviso = f"\n(Parte 1 de {partes}. Leia as demais ou procure um termo com ler_arquivo.)" if partes > 1 else ""
            # A marca aleatória impede que o conteúdo finja terminar e seguir como mensagem do usuário.
            dizer(f'<anexo-{marca} nome="{nome}">\n{trecho or "(vazio)"}\n</anexo-{marca}>{aviso}')
            if p.suffix.lower() in (".docx", ".docm"):
                for n, dados in enumerate(documentos.imagens_do_word(p), 1):
                    try:
                        bloco = para_modelo(io.BytesIO(dados))
                    except _ERROS_IMAGEM:
                        continue
                    dizer(f'Imagem {n} dentro de "{nome}"')
                    saida.append(bloco)
        except documentos.NaoLido as e:
            dizer(f'Anexo "{nome}": conteúdo não lido ({e}). Só o caminho está disponível.')
        except _ERROS_IMAGEM:
            dizer(f'Anexo "{nome}": não foi possível ler o arquivo.')
    return saida


# --- para a interface

def miniatura(caminho: Path | str, lado: int = 320) -> str | None:
    """Para mostrar na conversa; None se não for imagem ou se o arquivo não existir mais."""
    if not eh_imagem(caminho):
        return None
    try:
        tipo, dados = _reduzida(caminho, lado)
    except _ERROS_IMAGEM:
        return None
    return f"data:{tipo};base64,{dados}"


# --- cópias

def _nome_seguro(nome: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", Path(nome).name).strip(" .")[-120:] or "arquivo"


class Deposito:
    """Cópias do que foi enviado, uma por conteúdo: o mesmo arquivo em várias mensagens ocupa uma vez só."""

    def __init__(self, conversas: Path):
        self.conversas, self.pasta = conversas, conversas.parent / "arquivos" / "anexos"

    def _gravar(self, dados: bytes, nome: str) -> Path:
        pasta = self.pasta / hashlib.sha256(dados).hexdigest()[:24]
        ja = next((p for p in pasta.iterdir() if p.suffix != ".tmp"), None) if pasta.is_dir() else None
        if ja:
            return ja
        pasta.mkdir(parents=True, exist_ok=True)
        destino = pasta / _nome_seguro(nome)
        provisorio = pasta / "gravando.tmp"
        provisorio.write_bytes(dados)
        provisorio.replace(destino)  # nunca fica uma cópia pela metade
        return destino

    def tem(self, caminho: Path | str) -> bool:
        return self.pasta in Path(caminho).parents

    def guardar(self, caminho: Path) -> Anexo:
        """Arquivos que não são lidos (vídeos, instaladores) e os muito grandes ficam só pelo caminho."""
        a = Anexo(caminho.name, str(caminho))
        if self.tem(caminho):
            return Anexo(caminho.name, str(caminho), str(caminho))
        try:
            if caminho.stat().st_size > MAX_MB * 1048576:
                return a
            dados = caminho.read_bytes()
            legivel = eh_imagem(caminho) or caminho.suffix.lower() in documentos._LEITORES or b"\0" not in dados[:8192]
            return Anexo(a.nome, a.caminho, str(self._gravar(dados, a.nome))) if legivel else a
        except OSError:
            return a

    def guardar_colado(self, conteudo: str, nome: str = "") -> Path:
        """Grava o que veio da área de transferência (data URL) e devolve o caminho."""
        cabecalho, _, dados = conteudo.partition(",")
        if not cabecalho.startswith("data:") or not cabecalho.endswith(";base64"):
            raise ValueError("Não foi possível ler o que foi colado.")
        if len(dados) * 3 / 4 > MAX_MB * 1048576:
            raise ValueError(f"O arquivo colado passa de {MAX_MB} MB.")
        try:
            bruto = base64.b64decode(dados, validate=True)
        except ValueError:
            raise ValueError("Não foi possível ler o que foi colado.") from None
        if cabecalho.startswith("data:image/") or eh_imagem(nome):
            return self._gravar_imagem(bruto)
        if not bruto or not nome or b"\0" in bruto[:8192] and Path(nome).suffix.lower() not in documentos._LEITORES:
            raise ValueError("Este tipo de arquivo não pode ser colado. Arraste-o até aqui ou use o botão +.")
        return self._gravar(bruto, nome)

    def _gravar_imagem(self, bruto: bytes) -> Path:
        nome = f"imagem_{datetime.now():%Y%m%d_%H%M%S}"
        try:
            with Image.open(io.BytesIO(bruto)) as imagem:
                imagem.load()
                if imagem.format in ("PNG", "JPEG", "WEBP"):
                    return self._gravar(bruto, f"{nome}.{imagem.format.lower().replace('jpeg', 'jpg')}")
                return self.guardar_captura(imagem, nome)
        except _ERROS_IMAGEM:
            raise ValueError("Não foi possível ler a imagem colada.") from None

    def guardar_captura(self, imagem: Image.Image, nome: str) -> Path:
        saida = io.BytesIO()
        imagem.convert("RGBA" if imagem.mode in ("RGBA", "LA", "P") else "RGB").save(saida, "PNG")
        return self._gravar(saida.getvalue(), f"{nome}.png")

    def _citadas(self) -> str:
        return "\n".join(a.read_text("utf-8", "replace") for a in self.conversas.glob("*.json"))

    def soltar(self, caminhos: Iterable[Path | str]) -> None:
        """Apaga as cópias que nenhuma conversa usa mais. Arquivos do usuário não são tocados."""
        pastas = {Path(c).parent for c in caminhos if c and self.tem(c)}
        if pastas:
            citadas = self._citadas()
            for pasta in pastas:
                if pasta.parent == self.pasta and pasta.name not in citadas:
                    shutil.rmtree(pasta, ignore_errors=True)

    def limpar(self, horas: float = 24) -> None:
        """Sobras de mensagens que nunca foram enviadas."""
        if self.pasta.is_dir():
            antigas = [p for p in self.pasta.iterdir() if p.stat().st_mtime < time.time() - horas * 3600]
            self.soltar(p / "x" for p in antigas)
