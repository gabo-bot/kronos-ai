"""Leitura do conteúdo de documentos, só como texto ou imagem. Nada é executado: macros, fórmulas e
scripts são apenas lidos."""
from __future__ import annotations

import io
import zipfile
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path
from xml.etree import ElementTree

MAX_MB = 50
PARTE = 24_000               # caracteres devolvidos por vez
_MAX_TEXTO = 3_000_000       # caracteres lidos de um arquivo
_MAX_ABERTO = 250 * 1048576  # bytes que um .docx ou .xlsx pode ocupar depois de descompactado
_ANTIGOS = {".doc": ".docx", ".xls": ".xlsx", ".ppt": ".pdf", ".xlsb": ".xlsx"}
_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


class NaoLido(ValueError):
    """O arquivo não pôde ser lido; a mensagem diz por quê."""


def _conferir_zip(caminho: Path) -> None:
    try:
        with zipfile.ZipFile(caminho) as z:
            if sum(i.file_size for i in z.infolist()) > _MAX_ABERTO:
                raise NaoLido("o conteúdo descompactado é grande demais")
    except zipfile.BadZipFile:
        raise NaoLido("arquivo danificado ou protegido por senha") from None


# --- Word

def _word(caminho: Path) -> str:
    _conferir_zip(caminho)
    with zipfile.ZipFile(caminho) as z:
        try:
            corpo = ElementTree.fromstring(z.read("word/document.xml")).find(f"{_W}body")
        except KeyError:
            raise NaoLido("não é um documento do Word válido") from None

    def texto(no) -> str:
        if no.tag.endswith("}Fallback"):  # repete o conteúdo das caixas de texto
            return ""
        if no.tag == f"{_W}t":
            return no.text or ""
        if no.tag in (f"{_W}tab", f"{_W}br", f"{_W}cr"):
            return "\t" if no.tag == f"{_W}tab" else "\n"
        if no.tag.endswith("}blip"):
            return "[imagem]"
        if no.tag == f"{_W}pPr":
            return ""
        return "".join(map(texto, no))

    def blocos(no):
        for f in no:
            if f.tag == f"{_W}p":
                estilo = f.find(f"{_W}pPr/{_W}pStyle")
                nome = (estilo.get(f"{_W}val") or "").lower() if estilo is not None else ""
                conteudo = texto(f).strip()
                if conteudo:
                    nivel = next((int(c) for c in nome if c.isdigit()), 1)
                    titulo = nome.startswith(("heading", "ttulo", "titulo", "title"))
                    item = f.find(f"{_W}pPr/{_W}numPr") is not None
                    yield ("#" * min(nivel, 6) + " " if titulo else "- " if item else "") + conteudo
            elif f.tag == f"{_W}tbl":
                for linha in f.iter(f"{_W}tr"):
                    yield " | ".join(" / ".join(blocos(c)) for c in linha.findall(f"{_W}tc"))
                yield ""
            elif f.tag in (f"{_W}sdt", f"{_W}sdtContent", f"{_W}ins", f"{_W}customXml"):
                yield from blocos(f)
    return "\n".join(blocos(corpo)) if corpo is not None else ""


def imagens_do_word(caminho: Path, maximo: int = 5) -> list[bytes]:
    with zipfile.ZipFile(caminho) as z:
        nomes = [n for n in z.namelist() if n.startswith("word/media/")
                 and n.lower().endswith((".png", ".jpg", ".jpeg", ".webp"))]
        return [z.read(n) for n in nomes[:maximo]]


# --- Excel

def _celula(c) -> str:
    v = c.value
    if v is None:
        return ""
    if isinstance(v, bool):
        return "VERDADEIRO" if v else "FALSO"
    if isinstance(v, datetime):
        return v.date().isoformat() if v.time() == time() else v.isoformat(" ", "minutes")
    if isinstance(v, (date, time)):
        return v.isoformat()
    if isinstance(v, (int, float)):
        if "%" in (c.number_format or ""):
            return f"{v * 100:.10g}%"
        return f"{v:.15g}" if isinstance(v, float) else str(v)
    return " ".join(str(v).split())


def _excel(caminho: Path) -> str:
    from openpyxl import load_workbook
    from openpyxl.utils import get_column_letter

    _conferir_zip(caminho)
    saida, total = [], 0
    try:
        valores = load_workbook(caminho, read_only=True, data_only=True)
        formulas = load_workbook(caminho, read_only=True) if caminho.stat().st_size < 3 * 1048576 else None
    except Exception as e:
        raise NaoLido(f"não foi possível abrir a planilha ({type(e).__name__})") from None
    try:
        for aba in valores.worksheets:
            linhas, contas, largura, vazias = [], [], 0, 0
            outras = formulas[aba.title].iter_rows() if formulas else iter(())
            for linha in aba.iter_rows():
                originais = {c.coordinate: c.value for c in next(outras, ()) if c.value is not None
                             and isinstance(c.value, str) and c.value.startswith("=")}
                celulas = [_celula(c) for c in linha]
                for i, c in enumerate(linha):
                    if c.value is None and getattr(c, "coordinate", None) in originais:
                        celulas[i] = "(fórmula sem valor salvo)"
                contas += [f"{onde}: {f}" for onde, f in originais.items()]
                while celulas and not celulas[-1]:
                    celulas.pop()
                if not celulas:
                    vazias += 1
                    if vazias > 2000:  # planilha formatada até o fim, sem dados
                        break
                    continue
                vazias, largura = 0, max(largura, len(celulas))
                numero = next(c.row for c in linha if c.value is not None or hasattr(c, "row"))
                linhas.append(f"{numero} | " + " | ".join(celulas))
                total += len(linhas[-1])
                if total > _MAX_TEXTO:
                    linhas.append("(leitura interrompida: planilha grande demais)")
                    break
            oculta = "" if aba.sheet_state == "visible" else ", oculta"
            saida.append(f"## Planilha: {aba.title} ({len(linhas)} linhas com dados{oculta})")
            if linhas:
                saida.append("linha | " + " | ".join(get_column_letter(i + 1) for i in range(largura)))
                saida += linhas
            if contas:
                saida.append("Fórmulas: " + "; ".join(contas[:60]) + (f"; e mais {len(contas) - 60}" if len(contas) > 60 else ""))
            saida.append("")
            if total > _MAX_TEXTO:
                break
    finally:
        valores.close()
        if formulas:
            formulas.close()
    return "\n".join(saida)


# --- PDF

def _abrir_pdf(caminho: Path):
    import logging

    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    logging.getLogger("pypdf").setLevel(logging.ERROR)
    try:
        leitor = PdfReader(caminho)
        if leitor.is_encrypted and not leitor.decrypt(""):
            raise NaoLido("o PDF é protegido por senha")
        len(leitor.pages)
        return leitor
    except (PyPdfError, OSError, ValueError, KeyError, RecursionError) as e:
        raise e if isinstance(e, NaoLido) else NaoLido("o PDF está danificado") from None


def paginas(caminho: Path) -> int:
    return len(_abrir_pdf(caminho).pages)


def _texto_da_pagina(pagina) -> str:
    try:
        return (pagina.extract_text() or "").strip()
    except Exception:  # uma página com defeito não impede as demais
        return ""


def _pdf(caminho: Path) -> str:
    leitor, partes, total = _abrir_pdf(caminho), [], 0
    for n, pagina in enumerate(leitor.pages, 1):
        t = _texto_da_pagina(pagina) or "(sem texto: use ler_arquivo com pagina para ver a imagem)"
        partes.append(f"--- Página {n} de {len(leitor.pages)} ---\n{t}")
        total += len(t)
        if total > _MAX_TEXTO:
            break
    return "\n".join(partes)


def pagina_pdf(caminho: Path, numero: int) -> tuple[str, bytes | None]:
    """Texto da página e, se ela for digitalizada, a maior imagem dela."""
    leitor = _abrir_pdf(caminho)
    if not 1 <= numero <= len(leitor.pages):
        raise NaoLido(f"o PDF tem {len(leitor.pages)} páginas")
    pagina = leitor.pages[numero - 1]
    t, imagem = _texto_da_pagina(pagina), None
    if len(t) < 40:
        try:
            imagem = max((i.data for i in pagina.images), key=len, default=None)
        except Exception:
            pass
    return f"Página {numero} de {len(leitor.pages)}\n{t or '(sem texto)'}", imagem


# --- texto

def _puro(caminho: Path) -> str:
    dados = caminho.read_bytes()
    if dados.startswith((b"\xff\xfe", b"\xfe\xff")):
        return dados.decode("utf-16", "replace")
    if b"\0" in dados[:8192]:
        raise NaoLido("formato que não é texto")
    try:
        return dados.decode("utf-8-sig")
    except UnicodeDecodeError:
        return dados.decode("cp1252", "replace")


_LEITORES = {".docx": _word, ".docm": _word, ".xlsx": _excel, ".xlsm": _excel, ".pdf": _pdf}


@lru_cache(maxsize=3)
def _lido(caminho: Path, _versao: tuple) -> str:
    return _LEITORES.get(caminho.suffix.lower(), _puro)(caminho)[:_MAX_TEXTO].replace("\r\n", "\n")


def ler(caminho: Path) -> str:
    """O conteúdo inteiro, em texto. Lança NaoLido."""
    if novo := _ANTIGOS.get(caminho.suffix.lower()):
        raise NaoLido(f"formato antigo; salve como {novo} para que eu possa ler")
    try:
        s = caminho.stat()
        if s.st_size > MAX_MB * 1048576:
            raise NaoLido(f"o arquivo passa de {MAX_MB} MB")
        return _lido(caminho, (s.st_mtime_ns, s.st_size))
    except OSError:
        raise NaoLido("o arquivo não existe mais ou está em uso") from None
    except (ElementTree.ParseError, zipfile.BadZipFile, RecursionError, NotImplementedError, RuntimeError):
        raise NaoLido("arquivo danificado ou protegido por senha") from None


def parte(texto: str, numero: int = 1) -> tuple[str, int]:
    """(parte pedida, total de partes), cortando em fim de linha sempre que der."""
    cortes = [0]
    while len(texto) - cortes[-1] > PARTE:
        fim = texto.rfind("\n", cortes[-1] + PARTE // 2, cortes[-1] + PARTE)
        cortes.append(fim + 1 if fim > 0 else cortes[-1] + PARTE)
    cortes.append(len(texto))
    if not 1 <= numero < len(cortes):
        raise NaoLido(f"o arquivo tem {len(cortes) - 1} partes")
    return texto[cortes[numero - 1]:cortes[numero]], len(cortes) - 1


def procurar(texto: str, termo: str, maximo: int = 60) -> str:
    alvo = termo.casefold()
    achadas = [f"{n}: {l[:400]}" for n, l in enumerate(texto.split("\n"), 1) if alvo in l.casefold()]
    resto = f"\n(mais {len(achadas) - maximo} linhas)" if len(achadas) > maximo else ""
    return "\n".join(achadas[:maximo]) + resto if achadas else f'"{termo}" não aparece no arquivo.'


def jpeg(dados: bytes, lado: int = 1568) -> bytes:
    from PIL import Image

    with Image.open(io.BytesIO(dados)) as original:
        original.thumbnail((lado, lado))
        rgba = original.convert("RGBA")
        fundo = Image.new("RGB", rgba.size, "white")
        fundo.paste(rgba, mask=rgba.getchannel("A"))
    saida = io.BytesIO()
    fundo.save(saida, "JPEG", quality=88)
    return saida.getvalue()
