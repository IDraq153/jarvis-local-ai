"""Archivo (PDF, DOCX, TXT, MD) -> fragmentos de texto con el lugar de donde salen.

PDF: la página que muestra el visor. Los demás no tienen páginas fiables: se cita la sección
(título) o, si no hay títulos, las líneas o párrafos. Solo `pypdfium2` es externo.
"""
import io
import re
import threading
import zipfile
from dataclasses import dataclass
from xml.etree import ElementTree

EXTENSIONS = (".pdf", ".docx", ".txt", ".md")
CHUNK_CHARS = 900
OVERLAP_CHARS = 150
MAX_XML_BYTES = 30 * 1024 * 1024     # document.xml descomprimido (evita "bombas" zip)
_PDFIUM_LOCK = threading.Lock()      # PDFium no admite uso desde varios hilos


class DocumentError(ValueError):
    """No se puede usar el archivo; el mensaje se muestra tal cual en la web."""


@dataclass
class Limits:
    max_mb: float = 25
    max_pages: int = 300
    max_chars: int = 600_000
    max_docs: int = 10


@dataclass
class Chunk:
    label: str       # "p. 12", "sección «VLAN»", "líneas 3-20"
    text: str
    page: int | None = None


@dataclass
class Extracted:
    chunks: list
    pages: int | None      # solo PDF
    chars: int
    empty_pages: int = 0


def extension(name: str) -> str:
    dot = name.rfind(".")
    return name[dot:].lower() if dot >= 0 else ""


def _check_chars(total: int, limits: Limits) -> None:
    if total > limits.max_chars:
        raise DocumentError(f"Tiene demasiado texto (máximo {limits.max_chars:,} caracteres). Divídelo.".replace(",", " "))


def _split_long(line: str) -> list[str]:
    parts = []
    while len(line) > CHUNK_CHARS:
        cut = line.rfind(" ", CHUNK_CHARS // 2, CHUNK_CHARS)
        cut = cut if cut > 0 else CHUNK_CHARS
        parts.append(line[:cut].strip())
        line = line[cut:].strip()
    return parts + [line] if line else parts


def _pack(lines: list[tuple[int, str]]) -> list[tuple[int, int, str]]:
    """[(número, línea)] -> [(primera, última, texto)] de ~CHUNK_CHARS, repitiendo un poco al cortar."""
    pieces = [(n, part) for n, line in lines for part in _split_long(" ".join(line.split()))]
    out, current, size, fresh = [], [], 0, False
    for n, part in pieces:
        if fresh and size + len(part) > CHUNK_CHARS:
            out.append((current[0][0], current[-1][0], "\n".join(p for _, p in current)))
            tail, size = [], 0
            for item in reversed(current):
                if size + len(item[1]) > OVERLAP_CHARS:
                    break
                tail.insert(0, item)
                size += len(item[1]) + 1
            current, fresh = tail, False
        current.append((n, part))
        size += len(part) + 1
        fresh = True
    if fresh:
        out.append((current[0][0], current[-1][0], "\n".join(p for _, p in current)))
    return out


def _by_section(units: list[tuple[int, str, bool]], unit_name: str) -> list[Chunk]:
    """units = [(número, texto, es_título)]. Nunca mezcla dos secciones en un fragmento."""
    sections, title, body = [], "", []
    for n, text, is_title in units:
        if is_title and text.strip():
            if body:
                sections.append((title, body))
            title, body = " ".join(text.split())[:80], []
        if text.strip():
            body.append((n, text))
    if body:
        sections.append((title, body))
    chunks = []
    for title, body in sections:
        for first, last, text in _pack(body):
            where = f"{unit_name} {first}" if first == last else f"{unit_name}s {first}-{last}"
            chunks.append(Chunk(f"sección «{title}»" if title else where, text))
    return chunks


def _pdf(data: bytes, limits: Limits) -> Extracted:
    try:
        import pypdfium2 as pdfium
    except ImportError as e:
        raise DocumentError("Falta la librería para leer PDF. Instálala con: pip install pypdfium2") from e
    chunks, total, empty = [], 0, 0
    with _PDFIUM_LOCK:
        try:
            pdf = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as e:
            why = "tiene contraseña" if "password" in str(e).lower() else "está dañado o no es un PDF"
            raise DocumentError(f"No pude abrir el PDF: {why}.") from e
        try:
            pages = len(pdf)
            if pages > limits.max_pages:
                raise DocumentError(f"Tiene {pages} páginas (máximo {limits.max_pages}). Divídelo.")
            for number in range(1, pages + 1):
                page = pdf[number - 1]
                textpage = page.get_textpage()
                text = textpage.get_text_bounded()
                textpage.close()
                page.close()
                text = text.replace("￾", "").replace("\x02", "").replace("\x00", "").replace("\r", "")
                length = len(text.strip())
                total += length
                _check_chars(total, limits)
                if length == 0:
                    empty += 1
                    continue
                for _, _, piece in _pack(list(enumerate(text.split("\n"), 1))):
                    chunks.append(Chunk(f"p. {number}", piece, number))
        finally:
            pdf.close()
    if total < max(20, 15 * pages):
        raise DocumentError("El PDF casi no tiene texto: parece escaneado (solo imágenes) y no hay OCR.")
    return Extracted(chunks, pages, total, empty)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _paragraph(node) -> tuple[str, bool]:
    parts = []
    for item in node.iter():
        if item.tag == f"{_W}t":
            parts.append(item.text or "")
        elif item.tag in (f"{_W}tab", f"{_W}br"):
            parts.append(" ")
    style = node.find(f"{_W}pPr/{_W}pStyle")
    name = (style.get(f"{_W}val") or "").lower() if style is not None else ""
    return "".join(parts), name.startswith(("heading", "ttulo", "titulo", "título", "title"))


def _blocks(parent):
    """Párrafos y tablas del cuerpo, en orden (cada fila de tabla cuenta como un párrafo)."""
    for node in parent:
        if node.tag == f"{_W}p":
            yield _paragraph(node)
        elif node.tag == f"{_W}tbl":
            for row in node.iter(f"{_W}tr"):
                cells = [" ".join(_paragraph(p)[0] for p in cell.iter(f"{_W}p")).strip()
                         for cell in row.findall(f"{_W}tc")]
                yield (" | ".join(cells) if any(cells) else ""), False
        elif node.tag in (f"{_W}sdt", f"{_W}sdtContent"):
            yield from _blocks(node)


def _docx(data: bytes, limits: Limits) -> Extracted:
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if z.getinfo("word/document.xml").file_size > MAX_XML_BYTES:
                raise DocumentError("El documento de Word es demasiado grande por dentro.")
            xml = z.read("word/document.xml")
        if b"<!DOCTYPE" in xml:
            raise DocumentError("El archivo Word no es válido.")
        body = ElementTree.fromstring(xml).find(f"{_W}body")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError) as e:
        raise DocumentError("No pude leer el Word: ¿es un .docx de verdad? (los .doc antiguos no sirven)") from e
    units = [(n, text, title) for n, (text, title) in enumerate(_blocks(body if body is not None else []), 1)]
    total = sum(len(t) for _, t, _ in units)
    _check_chars(total, limits)
    return Extracted(_by_section(units, "párrafo"), None, total)


def _plain(data: bytes, limits: Limits, markdown: bool) -> Extracted:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        if b"\x00" in data:
            raise DocumentError("El archivo no parece de texto.")
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")      # apuntes viejos de Windows
    _check_chars(len(text), limits)
    units, fenced = [], False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith("```"):
            fenced = not fenced
        title = markdown and not fenced and re.match(r"\s*#{1,6}\s+\S", line) is not None
        units.append((n, line.lstrip(" #") if title else line, title))
    return Extracted(_by_section(units, "línea"), None, len(text))


def extract(name: str, data: bytes, limits: Limits | None = None) -> Extracted:
    limits = limits or Limits()
    ext = extension(name)
    if ext not in EXTENSIONS:
        raise DocumentError("Formato no admitido. Sube PDF, DOCX, TXT o MD.")
    if len(data) > limits.max_mb * 1024 * 1024:
        raise DocumentError(f"El archivo pesa más de {limits.max_mb:g} MB.")
    if ext == ".pdf":
        out = _pdf(data, limits)
    elif ext == ".docx":
        out = _docx(data, limits)
    else:
        out = _plain(data, limits, markdown=ext == ".md")
    if not out.chunks:
        raise DocumentError("No encontré texto en el archivo.")
    return out
