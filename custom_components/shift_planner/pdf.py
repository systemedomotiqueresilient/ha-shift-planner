"""Tiny PDF writer (text, lines, filled boxes) — no third-party dependency.

Uses the standard Helvetica fonts with WinAnsi encoding, which covers French
accents. Enough for a one or two page hours report.
"""

from __future__ import annotations

import zlib

A4 = (595.28, 841.89)


def _esc(text: str) -> bytes:
    raw = text.encode("cp1252", errors="replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def text_width(text: str, size: float, bold: bool = False) -> float:
    """Approximate width of a Helvetica string (good enough for alignment)."""
    narrow = set("iljtfI.,:;'| ")
    wide = set("mwMW@%")
    width = 0.0
    for char in text:
        if char in narrow:
            width += 0.28
        elif char in wide:
            width += 0.83
        elif char.isupper() or char.isdigit():
            width += 0.62 if not char.isdigit() else 0.556
        else:
            width += 0.52
    return width * size * (1.05 if bold else 1.0)


class SimplePdf:
    """Accumulate drawing operations page by page, then serialise."""

    def __init__(self, title: str = "") -> None:
        """Initialize."""
        self.title = title
        self.pages: list[list[bytes]] = []
        self.new_page()

    def new_page(self) -> None:
        """Start a new A4 page."""
        self.pages.append([])

    @property
    def _ops(self) -> list[bytes]:
        return self.pages[-1]

    def text(
        self,
        x: float,
        y: float,
        text: str,
        size: float = 9,
        bold: bool = False,
        align: str = "left",
        gray: float = 0.0,
    ) -> None:
        """Draw text; y is the baseline from the bottom of the page."""
        if align == "right":
            x -= text_width(text, size, bold)
        elif align == "center":
            x -= text_width(text, size, bold) / 2
        font = b"/F2" if bold else b"/F1"
        self._ops.append(
            b"BT %.2f g %s %.1f Tf %.2f %.2f Td (%s) Tj ET\n" % (gray, font, size, x, y, _esc(text))
        )

    def line(
        self, x1: float, y1: float, x2: float, y2: float, width: float = 0.5, gray: float = 0.6
    ) -> None:
        """Draw a line."""
        self._ops.append(
            b"%.2f G %.2f w %.2f %.2f m %.2f %.2f l S\n" % (gray, width, x1, y1, x2, y2)
        )

    def box(self, x: float, y: float, w: float, h: float, rgb: tuple[float, float, float]) -> None:
        """Draw a filled rectangle (x, y = bottom left)."""
        self._ops.append(b"%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f\n" % (*rgb, x, y, w, h))

    def output(self) -> bytes:
        """Return the PDF bytes."""
        objects: list[bytes] = []

        def add(body: bytes) -> int:
            objects.append(body)
            return len(objects)

        catalog = add(b"")  # placeholder, filled below
        pages_id = add(b"")
        font = add(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"
        )
        font_b = add(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
            b"/Encoding /WinAnsiEncoding >>"
        )
        kids = []
        for ops in self.pages:
            data = zlib.compress(b"".join(ops))
            content = add(
                b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(data), data)
            )
            kids.append(
                add(
                    b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 %.2f %.2f] "
                    b"/Resources << /Font << /F1 %d 0 R /F2 %d 0 R >> >> /Contents %d 0 R >>"
                    % (pages_id, A4[0], A4[1], font, font_b, content)
                )
            )
        objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_id
        objects[pages_id - 1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (
            b" ".join(b"%d 0 R" % k for k in kids),
            len(kids),
        )
        info = add(b"<< /Title (%s) /Producer (Shift Planner) >>" % _esc(self.title))

        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for offset in offsets:
            out += b"%010d 00000 n \n" % offset
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
            len(objects) + 1,
            catalog,
            info,
            xref,
        )
        return bytes(out)
