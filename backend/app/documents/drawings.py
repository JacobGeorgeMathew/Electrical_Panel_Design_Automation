"""Frozen, browser-independent DB schematic and PDM envelope drawings.

Renderer contract: docs/DRAWING_EXPORTS.md. Build before publication, store bytes
in the managed asset store, then download those exact bytes. Never regenerate a
historical download, query live catalogs, route wires or infer missing geometry.
"""
from dataclasses import dataclass, field
import math
from types import SimpleNamespace
from xml.sax.saxutils import escape, quoteattr

from app.documents.drawing_font import CHARACTERS, VERSION as FONT_VERSION, cells
from app.geometry.transforms import component_bounds, orthogonal_rotation
from app.models.identity import finite_tree
from app.persistence.assets import canonical_json, content_hash
from app.persistence.repositories import PersistenceError

VERSION = 'panelflow-drawings-1'
MAX_INPUT_BYTES = 16 * 1024 * 1024
MAX_ENTITIES = 20_000
MAX_OUTPUT_BYTES = 32 * 1024 * 1024
WIDTH, HEIGHT = 420, 297  # A3 landscape, paper millimetres
PT_PER_MM = 72 / 25.4
FORMATS = {
    'schematic.svg': ('SCHEMATIC_DRAWING', 'SVG'),
    'panel.svg': ('PANEL_DRAWING', 'SVG'),
    'panel-key.svg': ('PANEL_DRAWING_KEY', 'SVG'),
    'drawings.pdf': ('DRAWING_SET', 'PDF'),
}


def fail(code='DRAWING_GEOMETRY_UNAVAILABLE', message=None):
    raise PersistenceError(code, message or
        'Required saved drawing geometry is missing, invalid or unsupported.', 409)


def number(value, positive=False):
    if (type(value) not in (int, float) or not math.isfinite(value)
            or abs(value) > 100_000 or (positive and value <= 0)):
        fail()
    return value


def n(value):
    # Paper-space serialization error <= 0.0000005 mm; no source rounding.
    return f'{value:.6f}'.rstrip('0').rstrip('.') or '0'


def point(value):
    return tuple(number(value[k]) for k in ('x', 'y'))


def label(value):
    if not isinstance(value, str) or len(value) > 512:
        fail('DRAWING_LIMIT_EXCEEDED', 'Drawing labels exceed supported limits.')
    if any(c not in CHARACTERS for c in value):
        fail('DRAWING_GLYPH_UNAVAILABLE',
             'A saved drawing label contains characters unavailable in the bundled font.')
    return value


@dataclass
class Sheet:
    title: str
    scale: float
    metadata: dict
    shapes: list = field(default_factory=list)

    def line(self, points, *, owner='', white=False):
        self.shapes.append(dict(kind='line', points=points, owner=owner, white=white))

    def rect(self, x, y, w, h, *, owner='', fill=False, source=None):
        self.shapes.append(dict(kind='rect', x=x, y=y, w=w, h=h, owner=owner,
                                fill=fill, source=source))

    def text(self, x, y, text, size=2.5, owner='', anchor='start', rotation=0):
        text = label(text)
        width = len(text)*size*6/7
        if anchor == 'middle':
            x -= width/2
        co, si = {0: (1, 0), -90: (0, -1), 90: (0, 1)}[rotation]
        corners = [(x+co*u-si*v, y+si*u+co*v) for u in (0, width) for v in (0, size)]
        if any(px < 0 or py < 0 or px > WIDTH or py > HEIGHT for px, py in corners):
            fail('DRAWING_LABEL_OVERFLOW', 'A drawing label does not fit on the export sheet.')
        self.shapes.append(dict(kind='text', x=x, y=y, text=text, size=size, owner=owner,
                                rotation=rotation))


def scale_for(width, height, available_width=370, available_height=215):
    for denominator in (1, 2, 5, 10, 20, 50, 100, 200, 500):
        if width / denominator <= available_width and height / denominator <= available_height:
            return 1 / denominator
    fail('DRAWING_LIMIT_EXCEEDED', 'Saved geometry exceeds the supported drawing sheet size.')


def frame(sheet, revision_id, status):
    sheet.rect(8, 8, 404, 281)
    sheet.line([(8, 259), (412, 259)])
    sheet.text(12, 263, sheet.title, 3)
    sheet.text(12, 269, 'Revision: ' + label(revision_id), 2.5)
    sheet.text(12, 275, f'Units: mm | Scale 1:{1/sheet.scale:g} at 100% | A3 landscape', 2.5)
    sheet.text(12, 281, 'Prototype DB | ' + status + ' | Engineering approval: NOT ESTABLISHED', 2)
    sheet.text(12, 12, 'Envelope/presentation drawing; no manufacturing or standards certification.', 2)


def dimension(sheet, a, b, value, owner):
    """Paper-space dimension line/ticks, numerical value in source millimetres."""
    sheet.line([a, b], owner=owner)
    for x, y in (a, b):
        sheet.line([(x-1, y+1), (x+1, y-1)], owner=owner)
    sheet.text((a[0]+b[0])/2+1, (a[1]+b[1])/2-4, f'{value:g} mm', 2.2,
               owner=owner)


def schematic_sheet(saved, revision_id, metadata, status):
    typed = saved.get('schema_version') == '1.0.0'
    if saved.get('schema_version') not in (None, '1.0.0'):
        fail()
    if saved.get('coordinate_system') != 'schematic-mm-top-left':
        fail()
    w = number(saved['width_mm' if typed else 'width'], True)
    h = number(saved['height_mm' if typed else 'height'], True)
    scale = scale_for(w, h)
    sheet = Sheet('Saved schematic: ' + label(saved.get('page_id', 'page-1')), scale, metadata)
    frame(sheet, revision_id, status)
    ox, oy = 25, 30
    def xy(p):
        x, y = point(p)
        if not (0 <= x <= w and 0 <= y <= h):
            fail()
        return ox+x*scale, oy+y*scale
    pins, symbols, wires = {}, saved['symbols'], saved['wires']
    seen = set()
    for symbol in symbols:
        identity = label(symbol['id'])
        if identity in seen:
            fail()
        seen.add(identity)
        angle = symbol.get('rotation_deg', 0)
        # The persisted operation contract currently supports translation only.
        # Reject unsupported symbol rotation rather than drawing a false port.
        if angle != 0:
            fail()
        pos = symbol['position'] if typed else symbol
        x, y = xy(pos)
        sw = number(symbol['width_mm' if typed else 'width'], True)*scale
        sh = number(symbol['height_mm' if typed else 'height'], True)*scale
        if x+sw > ox+w*scale or y+sh > oy+h*scale:
            fail()
        sheet.rect(x, y, sw, sh, owner=identity, source=dict(position=pos,
            width_mm=sw/scale, height_mm=sh/scale))
        text = symbol.get('label') or (symbol['component_id'] if typed else identity)
        rows = None
        for size in (2.5, 2, 1.5, 1):
            columns = max(1, int((sw-1)*7/(6*size)))
            wrapped = [line[i:i+columns] for line in text.split('\n')
                       for i in range(0, max(1, len(line)), columns)]
            if len(wrapped)*(size+.7)+1 <= sh:
                rows = wrapped
                break
        if rows is None:
            fail('DRAWING_LABEL_OVERFLOW', 'A saved symbol label cannot fit legibly.')
        for i, row in enumerate(rows):
            sheet.text(x+sw/2, y+(sh-len(rows)*(size+.7))/2+i*(size+.7),
                       row, size, identity, 'middle')
        symbol_pins = symbol['pins' if typed else 'terminals']
        for pin in symbol_pins:
            key = pin['id'] if typed else pin['port_id']
            if key in pins:
                fail()
            p = xy(pin['position'] if typed else pin)
            pins[key] = p
            sheet.rect(p[0]-.4, p[1]-.4, .8, .8, owner=key)
            # Pin label is saved presentation text, falling back to its exact
            # terminal identity. Never derive a pin number from its list index.
            text = pin.get('label') or pin['terminal_id' if typed else 'id']
            top = pin['direction'] == 'TOP'
            peers = [xy(q['position'] if typed else q)[0] for q in symbol_pins
                     if q['direction'] == pin['direction'] and q is not pin]
            crowded = peers and min(abs(p[0]-px) for px in peers) < len(text)*1.6*6/7+1
            if crowded and pin['direction'] in ('TOP', 'BOTTOM'):
                sheet.text(p[0]+1 if top else p[0]+2.6, p[1]-1 if top else p[1]+1,
                           text, 1.6, key, rotation=-90 if top else 90)
            else:
                sheet.text(p[0]+1, p[1]-3 if top else p[1]+1, text, 1.6, key)
    comparisons = 0
    for wire_index, wire in enumerate(wires):
        points = [xy(p) for p in wire['waypoints']]
        if len(points) < 2:
            fail()
        source = wire['source_pin_id' if typed else 'source_port_id']
        target = wire['target_pin_id' if typed else 'target_port_id']
        if source not in pins or target not in pins or points[0] != pins[source] or points[-1] != pins[target]:
            fail('DRAWING_PIN_MISMATCH', 'Saved wire endpoints do not match the saved schematic pins.')
        sheet.line(points, owner=wire['id'])
        # Draw a white gap and the later segment at proper orthogonal crossings.
        # This is presentation only: no net union and no rerouting.
        for previous in wires[:wire_index]:
            for a, b in zip(points, points[1:]):
                for c, d in zip(previous['waypoints'], previous['waypoints'][1:]):
                    comparisons += 1
                    if comparisons > 2_000_000:
                        fail('DRAWING_LIMIT_EXCEEDED', 'Schematic crossing analysis exceeds export limits.')
                    c, d = xy(c), xy(d)
                    if a[0] == b[0] and c[1] == d[1]:
                        cross = (a[0], c[1])
                    elif a[1] == b[1] and c[0] == d[0]:
                        cross = (c[0], a[1])
                    else:
                        continue
                    inside = lambda p, q: (min(p[0], q[0]) <= cross[0] <= max(p[0], q[0])
                                           and min(p[1], q[1]) <= cross[1] <= max(p[1], q[1]))
                    if inside(a, b) and inside(c, d) and cross not in (a, b, c, d):
                        sheet.line([(cross[0]-.7, cross[1]), (cross[0]+.7, cross[1])], white=True)
                        if a[0] == b[0]:
                            sheet.line([(cross[0], cross[1]-.7), (cross[0], cross[1]+.7)])
                        else:
                            sheet.line([(cross[0]-.7, cross[1]), (cross[0]+.7, cross[1])])
        if wire.get('label'):
            sheet.text(points[0][0]+1, points[0][1]+4, wire['label'], 1.6, wire['id'])
    junctions = ([pins[j['pin_id']] for j in saved.get('junctions', []) if j.get('visible', True)]
                 if typed else [xy(j) for wire in wires for j in wire.get('junctions', [])])
    for x, y in junctions:
        sheet.rect(x-.6, y-.6, 1.2, 1.2, fill=True)
    return sheet


def panel_sheet(pdm, revision_id, metadata, status):
    w, h, d = (number(pdm['enclosure_'+k], True) for k in ('width', 'height', 'depth'))
    # Keep fixed paper margins/dimension lanes outside the scaled model extents.
    scale = scale_for(w+d, h+d, available_width=345, available_height=175)
    sheet = Sheet('Panel orthographic envelopes - open/internal arrangement', scale, metadata)
    frame(sheet, revision_id, status)
    views = [('FRONT (X,Y)', 0, 1, 30, 35, h),
             ('RIGHT (Z,Y)', 2, 1, 55+w*scale, 35, h),
             ('TOP (X,Z)', 0, 2, 30, 70+h*scale, d)]
    objects = []
    def box(identity, pos, dims, rotation=0):
        pos, dims = tuple(number(v) for v in pos), tuple(number(v, True) for v in dims)
        orthogonal_rotation(rotation)
        # Reuse the centre pivot shared by PDM and the native adapter.
        comp = SimpleNamespace(position=SimpleNamespace(**dict(zip('xyz', pos))),
            width=dims[0], height=dims[1], depth=dims[2], rotation_deg=rotation)
        lo, hi = component_bounds(comp)
        if any(lo[k] < -1e-6 or hi[k] > (w, h, d)[k]+1e-6 for k in range(3)):
            fail('DRAWING_GEOMETRY_OUTSIDE', 'Saved object envelopes lie outside the enclosure.')
        objects.append((label(identity), lo, hi))
    box(pdm['enclosure_id'], (0, 0, 0), (w, h, d))
    box('BACKPLATE', tuple(pdm['mounting_plate_'+k] for k in 'xyz'),
        (pdm['mounting_plate_width'], pdm['mounting_plate_height'], 3))
    for kind in ('components', 'accessories', 'ducts', 'busbars', 'rails'):
        for item in pdm[kind]:
            if kind == 'accessories' and (item['category'] in ('DOOR', 'GASKET', 'HANDLE')
                                          or item.get('parent_id') == 'DOOR'):
                continue  # Explicit open/internal drawing; never a closed-door overlay.
            pos = item.get('position', item)
            if kind == 'rails':
                if item['orientation'] not in ('HORIZONTAL', 'VERTICAL'):
                    fail()
                dims = (item['length'], item['profile_height'], item['profile_depth'])
                if item['orientation'] == 'VERTICAL':
                    dims = (dims[1], dims[0], dims[2])
            else:
                dims = tuple(item[k] for k in ('width', 'height', 'depth'))
            box(item['id'], tuple(pos[k] for k in 'xyz'), dims, item.get('rotation_deg', 0))
    if len({o[0] for o in objects}) != len(objects):
        fail()
    for title, ax, ay, ox, oy, extent in views:
        sheet.text(ox, oy-7, title, 2.5)
        for index, (identity, lo, hi) in enumerate(objects, 1):
            x, y = ox+lo[ax]*scale, oy+(extent-hi[ay])*scale
            ww, hh = (hi[ax]-lo[ax])*scale, (hi[ay]-lo[ay])*scale
            sheet.rect(x, y, ww, hh, owner=identity,
                source={'bounds_mm': [*lo, *hi], 'view': title, 'callout': index})
            if ax == 0 and ay == 1:
                text = str(index)
                size = min(1.8, max(1, (ww-.5)*7/(len(text)*6)))
                sheet.text(x+.3, y+.3, text, size, identity)
        ex, ey = (w, h, d)[ax]*scale, (w, h, d)[ay]*scale
        dimension(sheet, (ox, oy+ey+7), (ox+ex, oy+ey+7), (w, h, d)[ax], pdm['enclosure_id'])
        if ay == 1:
            dimension(sheet, (ox-8, oy), (ox-8, oy+ey), h, pdm['enclosure_id'])
    # Backplate offsets/dimensions are recorded numerically without applying the
    # offset a second time to component positions (already in enclosure mm).
    sheet.text(12, 246, f'Backplate: {pdm["mounting_plate_width"]:g} x {pdm["mounting_plate_height"]:g} x 3 mm', 2)
    sheet.text(12, 250, 'Plate origin mm: ' + ', '.join(f'{pdm["mounting_plate_"+k]:g}' for k in 'xyz'), 2)
    sheet.text(12, 254, 'Door/gasket/handle omitted; wires on schematic sheet.', 1.8)
    # Full identities/dimensions live on a separate key sheet so narrow devices
    # retain readable callouts instead of overlapping long engineering IDs.
    if len(objects) > 88:
        fail('DRAWING_LIMIT_EXCEEDED', 'Panel object key exceeds the supported 88-object sheet.')
    key = Sheet('Panel object key - saved enclosure-coordinate envelopes', 1, metadata)
    frame(key, revision_id, status)
    for col in range(2):
        key.text(12+col*200, 26, 'No. | Stable object ID | X x Y x Z envelope mm', 2)
    for row, (identity, lo, hi) in enumerate(objects):
        col, line = divmod(row, 44)
        dims = ' x '.join(n(hi[k]-lo[k]) for k in range(3))
        key.text(12+col*200, 33+line*5, f'{row+1}. {identity} | {dims}', 1.8, identity)
    return sheet, key


def svg(sheet):
    """SVG vector paths and local uses; no system fonts/assets."""
    used = sorted({c for s in sheet.shapes if s['kind'] == 'text' for c in s['text']})
    result = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{WIDTH}mm" height="{HEIGHT}mm" '
              f'viewBox="0 0 {WIDTH} {HEIGHT}" role="img">',
              '<title>' + escape(sheet.title) + '</title>',
              '<metadata>' + escape(canonical_json(sheet.metadata | dict(
                  scale=sheet.scale, paper_mm=[WIDTH, HEIGHT], title=sheet.title)).decode()) + '</metadata>',
              '<defs>']
    for c in used:
        path = ' '.join(f'M{x} {y}h1v1h-1z' for x, y in cells(c))
        result.append(f'<path id="g{ord(c)}" d="{path}"/>')
    result.extend(['</defs>', '<rect width="420" height="297" fill="white"/>'])
    for s in sheet.shapes:
        attrs = ' data-object-id=' + quoteattr(s['owner'])
        if s['kind'] == 'text':
            result.append('<g' + attrs + ' aria-label=' + quoteattr(s['text']) +
                f' transform="translate({n(s["x"])} {n(s["y"])}) rotate({s["rotation"]}) scale({n(s["size"]/7)})">' +
                '<title>' + escape(s['text']) + '</title>')
            for i, c in enumerate(s['text']):
                result.append(f'<use href="#g{ord(c)}" x="{i*6}"/>')
            result.append('</g>')
        elif s['kind'] == 'rect':
            if s['source'] is not None:
                attrs += ' data-source=' + quoteattr(canonical_json(s['source']).decode())
            result.append(f'<rect{attrs} x="{n(s["x"])}" y="{n(s["y"])}" '
                f'width="{n(s["w"])}" height="{n(s["h"])}" '
                f'fill="{"#222" if s["fill"] else "none"}" stroke="#222" stroke-width="0.18"/>')
        else:
            path = 'M' + ' L'.join(f'{n(x)} {n(y)}' for x, y in s['points'])
            result.append(f'<path{attrs} d="{path}" fill="none" '
                f'stroke="{"white" if s["white"] else "#222"}" '
                f'stroke-width="{1.4 if s["white"] else .18}"/>')
    result.append('</svg>')
    return '\n'.join(result).encode('utf-8')


def pdf(sheets):
    """Deterministic PDF 1.4; embedded Type 3 lettering and Unicode extraction.

    Only fixed vector drawing operators are emitted. No JS, forms, attachments,
    dates, random IDs, external font resolution or compressed opaque streams.
    """
    objects = []
    def obj(data):
        objects.append(data.encode('ascii') if isinstance(data, str) else data)
        return len(objects)
    def stream(data):
        return obj(f'<< /Length {len(data)} >>\nstream\n'.encode() + data + b'\nendstream')
    catalog, pages = obj(''), obj('')
    codes = {c: 32+i for i, c in enumerate(CHARACTERS)}
    glyphs = []
    for c in CHARACTERS:
        drawing = '600 0 0 0 600 700 d1\n' + '\n'.join(
            f'{x*100} {(6-y)*100} 100 100 re f' for x, y in cells(c))
        glyphs.append(stream(drawing.encode('ascii')))
    mappings = '\n'.join(f'<{code:02X}> <{ord(c):04X}>' for c, code in codes.items())
    # A CMap bfchar block may contain at most 100 entries.
    entries = mappings.splitlines()
    blocks = '\n'.join(f'{len(entries[i:i+100])} beginbfchar\n' +
        '\n'.join(entries[i:i+100]) + '\nendbfchar' for i in range(0, len(entries), 100))
    cmap = stream((' /CIDInit /ProcSet findresource begin 12 dict begin begincmap\n'
        '/CIDSystemInfo << /Registry (PanelFlow) /Ordering (Grid) /Supplement 0 >> def\n'
        '/CMapName /PanelFlowGrid def /CMapType 2 def\n'
        '1 begincodespacerange <00> <FF> endcodespacerange\n' + blocks +
        '\nendcmap CMapName currentdict /CMap defineresource pop end end').encode())
    font = obj('<< /Type /Font /Subtype /Type3 /Name /PanelFlowGrid1 '
        '/FontBBox [0 0 600 700] /FontMatrix [.001 0 0 .001 0 0] '
        '/CharProcs << ' + ' '.join(f'/g{code} {glyphs[i]} 0 R' for i, code in enumerate(codes.values())) +
        ' >> /Encoding << /Type /Encoding /Differences [32 ' +
        ' '.join(f'/g{code}' for code in codes.values()) + '] >> '
        f'/FirstChar 32 /LastChar {31+len(codes)} /Widths [' + '600 '*len(codes) +
        f'] /Resources << >> /ToUnicode {cmap} 0 R >>')
    page_ids = []
    for sheet in sheets:
        commands = [f'q {n(PT_PER_MM)} 0 0 -{n(PT_PER_MM)} 0 {n(HEIGHT*PT_PER_MM)} cm',
                    '0.133 g 0.133 G 0.18 w']
        for s in sheet.shapes:
            if s['kind'] == 'text':
                encoded = ''.join(f'{codes[c]:02X}' for c in s['text'])
                co, si = {0: (1, 0), -90: (0, -1), 90: (0, 1)}[s['rotation']]
                commands.append(f'BT /F1 {n(s["size"]/.7)} Tf {co} {si} {si} {-co} '
                    f'{n(s["x"]-si*s["size"])} {n(s["y"]+co*s["size"])} Tm <{encoded}> Tj ET')
            elif s['kind'] == 'rect':
                commands.append(' '.join(n(s[k]) for k in ('x', 'y', 'w', 'h')) +
                                ' re ' + ('B' if s['fill'] else 'S'))
            else:
                commands.append('1 G 1.4 w' if s['white'] else '0.133 G 0.18 w')
                commands.append(' '.join(f'{n(x)} {n(y)} {"m" if i == 0 else "l"}'
                                         for i, (x, y) in enumerate(s['points'])) + ' S')
                commands.append('0.133 G 0.18 w')
        commands.append('Q')
        content = stream('\n'.join(commands).encode())
        page_ids.append(obj(f'<< /Type /Page /Parent {pages} 0 R /MediaBox [0 0 '
            f'{n(WIDTH*PT_PER_MM)} {n(HEIGHT*PT_PER_MM)}] /Resources << /Font << /F1 {font} 0 R >> >> '
            f'/Contents {content} 0 R >>'))
    objects[catalog-1] = f'<< /Type /Catalog /Pages {pages} 0 R >>'.encode()
    objects[pages-1] = (f'<< /Type /Pages /Count {len(page_ids)} /Kids [' +
                       ' '.join(f'{i} 0 R' for i in page_ids) + '] >>').encode()
    subject = canonical_json(sheets[0].metadata).decode().encode('utf-16-be').hex()
    info = obj(f'<< /Producer ({VERSION}) /Subject <FEFF{subject}> >>')
    result = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    offsets = [0]
    for i, data in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f'{i} 0 obj\n'.encode() + data + b'\nendobj\n')
    start = len(result)
    result.extend(f'xref\n0 {len(objects)+1}\n0000000000 65535 f \n'.encode())
    for offset in offsets[1:]:
        result.extend(f'{offset:010d} 00000 n \n'.encode())
    result.extend(f'trailer\n<< /Size {len(objects)+1} /Root {catalog} 0 R /Info {info} 0 R >>\n'
                  f'startxref\n{start}\n%%EOF\n'.encode())
    return bytes(result)


def render_drawings(result, revision_id):
    """Render detached publication inputs. This never accepts workspace overlays.

    Both legacy frozen engine presentation and typed single-page schematic v1
    are supported explicitly. Absent data is never reconstructed or defaulted.
    """
    try:
        if result.get('schematic') is None or result.get('pdm') is None:
            fail('REVISION_OUTPUT_MISSING', 'Saved schematic and PDM are required for drawing export.')
        inputs = {k: result[k] for k in ('schematic', 'pdm', 'validation_errors')}
        if len(canonical_json(inputs)) > MAX_INPUT_BYTES:
            fail('DRAWING_LIMIT_EXCEEDED', 'Saved drawing inputs exceed export limits.')
        finite_tree(inputs)
        def count(value):
            if isinstance(value, dict):
                return 1 + sum(count(v) for v in value.values())
            if isinstance(value, list):
                return len(value) + sum(count(v) for v in value)
            return 0
        if count(inputs) > MAX_ENTITIES:
            fail('DRAWING_LIMIT_EXCEEDED', 'Saved drawing entities exceed export limits.')
        status = ('PHYSICAL VIOLATIONS RECORDED' if result['validation_errors'] or result['pdm']['validation_results']
                  else 'NO RECORDED PHYSICAL VIOLATIONS')
        metadata = dict(renderer=VERSION, font=FONT_VERSION, revision_id=label(revision_id), units='mm',
            schematic_sha256=content_hash(result['schematic']), pdm_sha256=content_hash(result['pdm']),
            physical_validation_status=status, engineering_approval='NOT_ESTABLISHED_BY_EXPORT')
        schematic = schematic_sheet(result['schematic'], revision_id, metadata, status)
        panel, key = panel_sheet(result['pdm'], revision_id, metadata, status)
        rendered = {'schematic.svg': svg(schematic), 'panel.svg': svg(panel),
                    'panel-key.svg': svg(key), 'drawings.pdf': pdf([schematic, panel, key])}
        if sum(map(len, rendered.values())) > MAX_OUTPUT_BYTES:
            fail('DRAWING_LIMIT_EXCEEDED', 'Rendered drawing bytes exceed export limits.')
        return rendered
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, RecursionError):
        fail()


def drawing_files(result, revision_id, assets):
    """Prepare immutable managed files before entering the revision writer."""
    rendered = render_drawings(result, revision_id)
    return [{**assets.put(data, FORMATS[name][1].lower()),
             'artifact_type': FORMATS[name][0], 'file_format': FORMATS[name][1],
             'generator_name': 'panelflow-drawings', 'generator_version': VERSION}
            for name, data in rendered.items()]


def saved_drawing(design, name, assets):
    """Resolve only the original manifest bytes, independent of renderer version.

    Older revisions without drawing artifacts require explicit new publication;
    a GET must never backfill history using a newly installed renderer.
    """
    kind = FORMATS.get(name)
    if kind is None:
        fail('DRAWING_NOT_FOUND', 'Drawing format was not found.')
    refs = [r for r in (design.get('output_manifest') or {}).get('artifacts', [])
            if (r['artifact_type'], r['file_format']) == kind]
    if len(refs) != 1:
        fail('REVISION_OUTPUT_MISSING',
             'This revision has no frozen drawing. Explicit new publication is required.')
    ref = refs[0]
    from app.persistence.assets import AssetUnavailable
    try:
        return assets.verified_path(ref['storage_key'], ref['sha256'], ref['byte_size']), ref
    except (AssetUnavailable, OSError):
        fail('DRAWING_ASSET_UNAVAILABLE', 'The frozen drawing asset is missing or corrupt.')
