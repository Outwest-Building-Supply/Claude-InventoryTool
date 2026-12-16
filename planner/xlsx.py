"""Minimal .xlsx writer, Python standard library only (zipfile + XML).

openpyxl is not installed and nothing is installed for this. The workbook
has the parts Excel needs and nothing more: [Content_Types].xml, the package
and workbook relationships, workbook.xml, styles.xml and one worksheet per
tab. Text cells are inline strings (no shared-strings part). Numbers are
numbers. Zip entries carry a fixed timestamp, so the same input gives the
same bytes (error 10).

write_workbook(path, tabs): tabs = [(name, rows, widths)], rows = [(style,
[cell, ...])]. style is one of STYLES; a cell is str, int, float or None.
"""
import re
import zipfile
from xml.sax.saxutils import escape

# style name -> cellXfs index in styles.xml below
STYLES = {'normal': 0, 'header': 1, 'vendor': 2, 'transfer': 3, 'check': 4, 'title': 5,
          'bold': 6, 'group': 7}

_STYLES_XML = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="4">'
    '<font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
    '<font><b/><sz val="14"/><name val="Calibri"/></font>'
    '</fonts>'
    '<fills count="7">'
    '<fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF1F3A5F"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F1"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFCE4D6"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFFFF2CC"/></patternFill></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE2EFDA"/></patternFill></fill>'
    '</fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="8">'
    '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
    '<xf numFmtId="0" fontId="2" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="3" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="4" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="5" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1"/>'
    '<xf numFmtId="0" fontId="1" fillId="6" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
    '</cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
    '</styleSheet>')

_BAD_NAME = re.compile(r'[\[\]:*?/\\]')
# Characters XML 1.0 does not allow (control characters other than tab/newline/return).
_BAD_XML = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
_FIXED_TIME = (1980, 1, 1, 0, 0, 0)


def col_letter(n):
    """1 -> A, 27 -> AA."""
    s = ''
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def sheet_names(names):
    """Valid, unique tab names (31 chars, no []:*?/\\), in the same order."""
    out, seen = [], set()
    for name in names:
        base = _BAD_NAME.sub('-', name).strip("'")[:31] or 'Sheet'
        cand, i = base, 2
        while cand.lower() in seen:
            suffix = f' ({i})'
            cand = base[:31 - len(suffix)] + suffix
            i += 1
        seen.add(cand.lower())
        out.append(cand)
    return out


def _cell(ref, value, style):
    s = f' s="{style}"' if style else ''
    if value is None or value == '':
        return f'<c r="{ref}"{s}/>' if style else ''
    if isinstance(value, bool):
        value = str(value)
    if isinstance(value, (int, float)):
        return f'<c r="{ref}"{s}><v>{value!r}</v></c>' if isinstance(value, float) \
            else f'<c r="{ref}"{s}><v>{value}</v></c>'
    text = escape(_BAD_XML.sub('', str(value)))
    return f'<c r="{ref}"{s} t="inlineStr"><is><t xml:space="preserve">{text}</t></is></c>'


def sheet_xml(rows, widths=None, freeze_header=True):
    parts = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']
    if freeze_header:
        parts.append('<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
                     'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
    else:
        parts.append('<sheetViews><sheetView workbookViewId="0"/></sheetViews>')
    if widths:
        parts.append('<cols>' + ''.join(
            f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>'
            for i, w in enumerate(widths, 1)) + '</cols>')
    parts.append('<sheetData>')
    for r, (style, cells) in enumerate(rows, 1):
        sid = STYLES[style]
        n = len(cells)
        if style in ('vendor', 'transfer', 'check', 'header', 'group') and widths:
            n = max(n, len(widths))   # fill the whole band
        xs = ''.join(_cell(f'{col_letter(c)}{r}', cells[c - 1] if c <= len(cells) else None, sid)
                     for c in range(1, n + 1))
        parts.append(f'<row r="{r}">{xs}</row>')
    parts.append('</sheetData></worksheet>')
    return ''.join(parts)


def _workbook_xml(names):
    sheets = ''.join(f'<sheet name="{escape(n, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>'
                     for i, n in enumerate(names, 1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{sheets}</sheets></workbook>')


def _workbook_rels(n):
    rels = ''.join(
        f'<Relationship Id="rId{i}" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        f'Target="worksheets/sheet{i}.xml"/>' for i in range(1, n + 1))
    rels += (f'<Relationship Id="rId{n + 1}" '
             'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
             'Target="styles.xml"/>')
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{rels}</Relationships>')


def _content_types(n):
    sheets = ''.join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, n + 1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f'{sheets}</Types>')


_ROOT_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
              '<Relationship Id="rId1" '
              'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
              'Target="xl/workbook.xml"/></Relationships>')


def write_workbook(path, tabs):
    """tabs: [(name, rows, widths)] in order. Writes one .xlsx at path."""
    if not tabs:
        raise ValueError('a workbook needs at least one tab')
    names = sheet_names([t[0] for t in tabs])
    parts = [('[Content_Types].xml', _content_types(len(tabs))),
             ('_rels/.rels', _ROOT_RELS),
             ('xl/workbook.xml', _workbook_xml(names)),
             ('xl/_rels/workbook.xml.rels', _workbook_rels(len(tabs))),
             ('xl/styles.xml', _STYLES_XML)]
    for i, (_name, rows, widths) in enumerate(tabs, 1):
        parts.append((f'xl/worksheets/sheet{i}.xml', sheet_xml(rows, widths, freeze_header=i > 1)))
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
        for name, text in parts:
            info = zipfile.ZipInfo(name, date_time=_FIXED_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, text.encode('utf-8'))
    return names
