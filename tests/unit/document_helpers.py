"""PDF and Word files for the tests, made by hand from the text given to them, so that no other program is needed."""

from __future__ import annotations

import io
import zipfile
from xml.sax.saxutils import escape

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
PICTURE = b"<</Type/XObject/Subtype/Image/Width 1/Height 1/ColorSpace/DeviceGray/BitsPerComponent 8/Length 1>>stream\n0\nendstream"


def pdf(*pages: str, fields: dict | None = None, picture_on: tuple = (), attached: bool = False) -> bytes:
    """One page for each text. fields: answers in a form on the last page. picture_on: pages with a picture."""
    objects: list[bytes] = [
        b"",
        b"",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
        PICTURE,
    ]
    kids = []
    for n, text in enumerate(pages, 1):
        lines = [
            "({}) Tj T*".format(x.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)"))
            for x in text.splitlines()
        ]
        body = ("BT /F1 10 Tf 12 TL 40 800 Td " + "\n".join(lines) + " ET").encode("cp1252") if text else b""
        objects.append(b"<</Length %d>>stream\n%s\nendstream" % (len(body), body))
        content, annots = len(objects), b""
        if fields and n == len(pages):
            boxes = []
            for name, value in fields.items():
                objects.append(
                    f"<</Type/Annot/Subtype/Widget/FT/Tx/T({name})/V({value})/Rect[0 0 9 9]>>".encode("cp1252")
                )
                boxes.append(b"%d 0 R" % len(objects))
            annots = b"/Annots[" + b" ".join(boxes) + b"]"
        x = b"/XObject<</I 4 0 R>>" if n in picture_on else b""
        objects.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Resources<</Font<</F1 3 0 R>>%s>>/Contents %d 0 R%s>>"
            % (x, content, annots)
        )
        kids.append(b"%d 0 R" % len(objects))
    names = b"/Names<</EmbeddedFiles<</Names[]>>>>" if attached else b""
    objects[0] = b"<</Type/Catalog/Pages 2 0 R%s>>" % names
    objects[1] = b"<</Type/Pages/Count %d/Kids[%s]>>" % (len(kids), b" ".join(kids))
    out, at = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for n, o in enumerate(objects, 1):
        at.append(out.tell())
        out.write(b"%d 0 obj\n%s\nendobj\n" % (n, o))
    start = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    out.write(b"".join(b"%010d 00000 n \n" % x for x in at))
    out.write(b"trailer<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF" % (len(objects) + 1, start))
    return out.getvalue()


def locked_pdf(*pages: str) -> bytes:
    from pypdf import PdfReader, PdfWriter

    w, out = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf(*pages)))), io.BytesIO()
    w.encrypt("made-" + "up", algorithm="RC4-128")
    w.write(out)
    return out.getvalue()


def paragraph(text: str) -> str:
    return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'


def table(*rows: list[str]) -> str:
    cells = lambda r: "".join(f"<w:tc>{paragraph(c)}</w:tc>" for c in r)  # noqa: E731
    return "<w:tbl>" + "".join(f"<w:tr>{cells(r)}</w:tr>" for r in rows) + "</w:tbl>"


def part(body: str, name: str = "document") -> str:
    inner = f"<w:body>{body}</w:body>" if name == "document" else body
    return f'<?xml version="1.0" encoding="UTF-8"?><w:{name} xmlns:w="{W}">{inner}</w:{name}>'


def word(*blocks: str, parts: dict[str, str | bytes] | None = None, body: str | None = None) -> bytes:
    """A Word file. blocks: texts, or what table() and paragraph() give. parts: more files inside."""
    if body is None:
        body = part("".join(b if b.startswith("<w:") else paragraph(b) for b in blocks))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", body)
        for name, data in (parts or {}).items():
            z.writestr(name, data)
    return out.getvalue()
