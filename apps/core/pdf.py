"""PDF mínimo de texto para la cuenta: sin dependencias, una página larga tipo voucher."""


def esc(text):
    raw = str(text).encode('cp1252', 'replace')
    return b''.join(b'\\' + bytes([c]) if c in b'()\\' else bytes([c]) for c in raw)


WIDE, NARROW = set('mwMW@%'), set("iljtfrI.,:;'|()[] ")


def width(text, size, bold=False):
    units = sum(.89 if c in WIDE else .29 if c in NARROW else .68 if c.isupper() else .556 for c in text)
    return units * size * (1.05 if bold else 1)


def digits_width(text, size):
    """Ancho exacto Helvetica para montos ($, dígitos, punto, espacio, guion, %)."""
    return sum({'.': .278, ' ': .278, '-': .333, '%': .889}.get(c, .556) for c in text) * size


def receipt(rows, page_width=260):
    """`rows`: ('center'|'pair'|'text'|'rule'|'gap', izquierda, derecha, tamaño, negrita)."""
    margin, height = 22, 40
    for kind, _, _, size, _ in rows:
        height += size + (6 if kind != 'gap' else 0)
    y, out = height - 26, []
    for kind, left, right, size, bold in rows:
        y -= size + (6 if kind != 'gap' else 0)
        font = b'/F2' if bold else b'/F1'
        put = lambda x, text: out.append(b'BT %s %g Tf %.2f %.2f Td (%s) Tj ET' % (font, size, x, y, esc(text)))
        if kind == 'rule':
            out.append(b'0.85 G 0.8 w %d %.2f m %d %.2f l S 0 G' % (margin, y + size / 2, page_width - margin, y + size / 2))
        elif kind == 'center':
            put(max(margin, (page_width - width(left, size, bold)) / 2), left)
        elif kind in ('pair', 'text'):
            room = page_width - 2 * margin - (digits_width(right, size) + 8 if right else 0)
            while width(left, size, bold) > room and len(left) > 4:
                left = left[:-2].rstrip() + '…' if not left.endswith('…') else left[:-2] + '…'
            put(margin, left)
            if right:
                put(page_width - margin - digits_width(right, size), right)
    stream = b'\n'.join(out)
    fonts = [b'<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>' % n for n in (b'Helvetica', b'Helvetica-Bold')]
    objects = [
        b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
        b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>' % (page_width, height),
        b'<< /Length %d >>\nstream\n%s\nendstream' % (len(stream), stream), *fonts,
    ]
    body, offsets = b'%PDF-1.4\n', []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(body))
        body += b'%d 0 obj\n%s\nendobj\n' % (number, obj)
    xref = len(body)
    body += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offsets)
    return body + b'trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF' % (len(objects) + 1, xref)
