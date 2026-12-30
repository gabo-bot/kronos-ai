"""Arquivos de exemplo criados na hora, com dados inventados, para os testes de anexos."""
import io
import zipfile
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'


def imagem(caminho: Path, linhas, tamanho=(900, 420), fundo="white", tinta="black") -> Path:
    i = Image.new("RGB", tamanho, fundo)
    d, fonte = ImageDraw.Draw(i), ImageFont.truetype("segoeui.ttf", 40)
    for n, linha in enumerate(linhas):
        d.text((40, 36 + n * 62), linha, fill=tinta, font=fonte)
    i.save(caminho)
    return caminho


def pdf(caminho: Path, paginas) -> Path:
    """Cada página é uma lista de linhas, ou bytes JPEG (página digitalizada)."""
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
    w = PdfWriter()
    for conteudo in paginas:
        if isinstance(conteudo, bytes):
            from pypdf import PdfReader
            saida = io.BytesIO()
            Image.open(io.BytesIO(conteudo)).save(saida, "PDF")
            w.add_page(PdfReader(saida).pages[0])
            continue
        p = w.add_blank_page(595, 842)
        fonte = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"),
                                  NameObject("/BaseFont"): NameObject("/Helvetica"),
                                  NameObject("/Encoding"): NameObject("/WinAnsiEncoding")})
        p[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): fonte})})
        s = DecodedStreamObject()
        s.set_data(("BT /F1 14 Tf 50 780 Td 20 TL " + " ".join(
            f"({l.replace('(', '[').replace(')', ']')}) Tj T*" for l in conteudo) + " ET").encode("cp1252"))
        p[NameObject("/Contents")] = w._add_object(s)
    with open(caminho, "wb") as f:
        w.write(f)
    return caminho


def word(caminho: Path, titulo, paragrafos, tabela=(), figura: bytes | None = None) -> Path:
    p = lambda t, e="": f"<w:p>{e}<w:r><w:t>{t}</w:t></w:r></w:p>"
    corpo = p(titulo, '<w:pPr><w:pStyle w:val="Heading1"/></w:pPr>') + "".join(map(p, paragrafos))
    if tabela:
        corpo += "<w:tbl>" + "".join("<w:tr>" + "".join(f"<w:tc>{p(c)}</w:tc>" for c in l) + "</w:tr>" for l in tabela) + "</w:tbl>"
    with zipfile.ZipFile(caminho, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", f"<w:document {W}><w:body>{corpo}</w:body></w:document>")
        if figura:
            z.writestr("word/media/image1.png", figura)
    return caminho


def excel(caminho: Path) -> Path:
    from openpyxl import Workbook
    w = Workbook()
    a = w.active
    a.title = "Vendas"
    a.append(["Data", "Cliente", "Valor", "Desconto", "Pago", "Total"])
    for n, (cliente, valor, desconto, pago) in enumerate((("Ana", 1200.5, 0.1, True), ("Bruno", 800, 0, False),
                                                          ("Carla", 1999.99, 0.15, True)), 2):
        a.append([date(2026, 3, n), cliente, valor, desconto, pago, f"=C{n}*(1-D{n})"])
        a.cell(n, 4).number_format = "0%"
    b = w.create_sheet("Metas")
    b.append(["Mês", "Meta"])
    b.append(["Março", 5000])
    b.sheet_state = "hidden"
    w.save(caminho)
    return caminho
