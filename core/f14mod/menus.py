"""The game's menus (data/ui/layout/*hubcfg.xml): tabs and items shown, hidden, moved and renamed, and the pictures of
the items. For now the main menu (mainhubcfg.xml: the tabs Home, Play, Football Club, Customise and their sub menus).

The layout is ASCII text with CRLF. The patch reads the game's file, changes only what the user changed and writes it
whole (loose file, as every changed file). What the game does with each change was seen in the game:
  - a tab hidden: IS_TAB="FALSE" on its line of <panel_set>; the tabs' order: the order of those lines;
  - an item hidden: WIDTH="0" HEIGHT="0" X="1562" (off screen); its block stays in the file (the game swaps some items
    by itself: removing them can lock the menu);
  - an item moved or resized: X/Y/WIDTH/HEIGHT of its <settings>, on the grid of 4 x 3 places;
  - a name: a new language string (written in every language database) in NAME (tab) or the title's PARAM (item);
  - the panels the game fills by itself (4 live content, 6 continue, 7 recently played) put their items in the Home
    tab: an item of theirs at a place the user changed is hidden too, so nothing shows up under it;
  - the big top place of Home is the continue tile's (CONTINUE_PANEL: 19 tiles, one per mode, the game shows the
    one of the last mode played; seen in the game): the Home item there never shows. Without its tiles the game
    crashes, with them hidden the place stays empty, and a continue tile with a page hangs the game on loading when
    it is the one shown. So, while it is not better understood, any change of the menus turns the continue tile off:
    its 19 tiles = the one shown without a profile (CONTINUE_DEFAULT, Kick Off; seen in the game: it loads and shows
    Kick Off with and without a profile), and the Home item at its place keeps its place and gets no pages;
  - an item's picture: the DDS in data/ui/imgassets/tiles/mainhub/ (the game draws the whole texture, held to the
    right; the original's alpha hides the rest, so the user's picture takes the original's visible range and its fade,
    one alpha per column); an item with an animation (Ultimate Team) gets a picture of its own name and loses the
    animation line;
  - an item's pages (the dots under it, turned with RS): its <subtileN> blocks, shown in the order of N, as many as
    <number_of_subtiles LENGTH>. A page hidden: its block goes and LENGTH goes down (a commercial patch leaves the
    match tile with one page that way); every page hidden: the item becomes a simple TILE (seen in the game: a
    TILE_NESTED with LENGTH 0 shows as a grey box); a new order: the blocks renumbered; a page's own picture: a picture of its
    own name in its FG_PATH (pages share pictures; another patch names its pages' pictures that way). The item's
    first page (main_tile) always stays;
  - an item copied to another tab or sub menu (seen in the game: it does what the original does, its DESTINATION
    decides): its first tile's block copied into the panel with a new tileid (COPY_FIRST on, not used by the game) and
    the panel's numberoftiles + 1; the copy then moves, hides, gets a name, pages and a picture of its own like any
    item (its picture: ANIMATED_FILE, as an animated item's), and the original stays as it was. A copy of a page of
    the game (page_ref '<panel>:<tileid>.<n>', not tested in the game yet): a simple tile made of the page (its
    DESTINATION, FG_PATH, SUBPANEL_ID and ID in main_tile, its PARAM and NAME in the tileid line, its <data> lines),
    the size of the page's item;
  - a page added to an item (not tested in the game yet): a new <subtileN> block in every tile of the item that does
    what another item or page of the game does (that item's DESTINATION, FG_PATH, SUBPANEL_ID and ID, its tileid's
    PARAM and NAME and its own <data> lines: its title...; a page's own), as the game's own pages that open another
    mode; a simple item becomes
    TILE_NESTED. The user's pages are numbered from NEW_PAGE_FIRST until the pages are renumbered, and an item with
    pages added shows at most MAX_OPTIONS options (the item itself and its pages).

Tiles of the console layout the PC never draws (CONSOLE_ONLY: Customise's first row with Kinect, KINECT 1824 and
the small Settings 1808 beside it, in place of the wide Settings 272; seen in the game: 1808 moved to a free place of
the PC's grid does not show) are off the grid: no item of the screen, no source of a copy.

An item of a panel = the tiles at the same place in the game (the game swaps them by state: online / offline...);
they move, hide and get their name together. Its id is '<panel>:<first tileid>' (a tileid is not unique in the file).
"""
import io
import re

import numpy as np
from PIL import Image

from . import images, t3db

MAIN = 0  # the menus the app edits (Project.menu_edits id)
LAYOUTS = {MAIN: 'data/ui/layout/mainhubcfg.xml'}
TILES = 'data/ui/imgassets/tiles/mainhub/'
TILE_FILE = TILES + '{}.dds'

GRID_COLUMNS = 4
GRID_ROWS = 3
GRID_X = -6  # the first column
GRID_Y = 15  # the first row
CELL_W = 284  # one column (278 of tile + 6 of gap)
CELL_H = 142  # one row (136 + 6)
HIDDEN_X = 1562  # off screen
TAB_PANELS = (0, 1, 2, 3)  # the tabs of the game's bar (only these can be hidden or moved)
RESERVE_PANELS = (4, 6, 7)  # filled by the game itself; their items land in the Home tab
CONTINUE_PANEL = 6  # the last mode played, always on the big top place of Home
CONTINUE_DEFAULT = '10'  # the PARAM of the continue tile shown without a profile (Kick Off)
HOME = 0
SUB_PANELS = (5, 8, 9, 10, 11)  # opened from an item (+ More, edit teams, settings, online settings, profile)
MIN_PICTURE_SIDE = 64  # smaller pictures of the folder are icons, not items
ALL_LANGUAGES = '*'  # a name's text for every language that has none of its own
TAB_STRING = 'STUDIO_MENU_TAB_{}'
ITEM_STRING = 'STUDIO_MENU_{}_{}'
ANIMATED_FILE = 'studio_menu_{}_{}'  # the picture of an item that had an animation
PAGE_STRING = 'STUDIO_MENU_{}_{}_{}'  # a page's name (panel, tileid, page number in the game)
PAGE_FILE = 'studio_menu_{}_{}_{}'  # a page's own picture
CONSOLE_ONLY = {'1808', '1824'}  # tileids the PC never draws (see the module's doc)
COPY_FIRST = 9000  # the tileids of the copies (the game's go up to about 5000)
NEW_PAGE_FIRST = 50  # the block numbers of the pages the user adds (the game's go up to 4)
MAX_OPTIONS = 4  # an item with pages added: the item itself and its pages shown, at most
# the alpha of an animated item's new picture: a game picture of the same size
ANIMATED_TEMPLATE = {True: 'tile_1_kickoff_lrg', False: 'tile_3_kickoff_med'}  # key: two rows high

_ATTR = re.compile(r'([A-Za-z_][\w]*)="([^"]*)"')
_TILE = re.compile(r'<tile>.*?</tile>', re.S)


class MenuError(ValueError):
    pass


def _attrs(tag: str) -> dict[str, str]:
    return dict(_ATTR.findall(tag))


def _tag(block: str, name: str, start: int = 0) -> re.Match | None:
    return re.compile(rf'<{name}\b[^>]*>').search(block, start)


def size_of(cols: int, rows: int) -> tuple[int, int]:
    return 278 + CELL_W * (cols - 1), 136 + CELL_H * (rows - 1)


def place(col: int, row: int, cols: int, rows: int) -> dict[str, int]:
    w, h = size_of(cols, rows)
    return {'X': GRID_X + CELL_W * col, 'Y': GRID_Y + CELL_H * row, 'WIDTH': w, 'HEIGHT': h}


def cell_of(x: int, y: int, w: int, h: int) -> dict | None:
    """The grid place of a tile (None when it is off the grid)."""
    if w <= 0 or h <= 0:
        return None
    col, row = round((x - GRID_X) / CELL_W), round((y - GRID_Y) / CELL_H)
    cols, rows = max(1, round((w + 6) / CELL_W)), max(1, round((h + 6) / CELL_H))
    if not (0 <= col and col + cols <= GRID_COLUMNS and 0 <= row and row + rows <= GRID_ROWS):
        return None
    return {'col': col, 'row': row, 'cols': cols, 'rows': rows}


def file_name(fg_path: str) -> str:
    """The picture's name in the folder (the index keeps lower case)."""
    return fg_path.strip().lower()


# ---- reading ---------------------------------------------------------------------------------------------------------

def _panel_span(xml: str, pid: int) -> tuple[int, int]:
    start = xml.find(f'<panel_{pid} ')
    if start < 0:
        raise MenuError(f'panel {pid} not found')
    end = xml.find(f'</panel_{pid}>', start)
    if end < 0:
        raise MenuError(f'panel {pid} not closed')
    return start, end


def _tile_info(block: str) -> dict:
    tid = _attrs(_tag(block, 'tileid').group(0)) if _tag(block, 'tileid') else {}
    settings = _attrs(_tag(block, 'settings').group(0)) if _tag(block, 'settings') else {}
    main = _attrs(_tag(block, 'main_tile').group(0)) if _tag(block, 'main_tile') else {}
    first_sub = re.search(r'<subtile\d+\b', block)
    head = block[:first_sub.start()] if first_sub else block
    titles = [_attrs(m.group(0)) for m in re.finditer(r'<data\b[^>]*>', head)]
    title = next((a.get('PARAM', '') for a in titles if a.get('TYPE') == 'title' and 'LANG' not in a), None)
    animated = any(a.get('TYPE') == 'component' and a.get('ID', '').lower() == 'animation' for a in titles)
    pages = []
    for m in re.finditer(r'<subtile(\d+)\b[^>]*>', block):
        a = _attrs(m.group(0))
        end = block.find(f'</subtile{m.group(1)}>', m.end())
        inner = block[m.end():end] if end >= 0 else ''
        sub_title = next((d.get('PARAM', '') for d in (_attrs(x.group(0)) for x in re.finditer(r'<data\b[^>]*>', inner))
                          if d.get('TYPE') == 'title' and 'LANG' not in d), None)
        pages.append({'n': int(m.group(1)), 'fg': a.get('FG_PATH', ''), 'title': sub_title,
                      'destination': a.get('DESTINATION', '')})
    length = _tag(block, 'number_of_subtiles')

    def num(v):
        try:
            return int(float(v))
        except (TypeError, ValueError):
            return 0
    return {'tileid': tid.get('tileid', ''), 'name': tid.get('NAME', ''),
            'x': num(settings.get('X')), 'y': num(settings.get('Y')), 'w': num(settings.get('WIDTH')),
            'h': num(settings.get('HEIGHT')), 'fg': main.get('FG_PATH', ''), 'destination': main.get('DESTINATION', ''),
            'subpanel': main.get('SUBPANEL_ID'), 'title': title, 'animated': animated, 'pages': pages,
            'length': num(_attrs(length.group(0)).get('LENGTH')) if length else len(pages)}


def _tiles(xml: str, pid: int) -> list[tuple[int, int, dict]]:
    """(start, end, info) of every tile of a panel, in the file's order."""
    start, end = _panel_span(xml, pid)
    return [(start + m.start(), start + m.end(), _tile_info(m.group(0))) for m in _TILE.finditer(xml[start:end])]


def panels(xml: str) -> list[dict]:
    """The <panel_set> lines, in order: {panel, key, is_tab}."""
    m = re.search(r'<panel_set>(.*?)</panel_set>', xml, re.S)
    if not m:
        raise MenuError('panel_set not found')
    out = []
    for p in re.finditer(r'<panel\b[^>]*>', m.group(1)):
        a = _attrs(p.group(0))
        out.append({'panel': int(a.get('PANEL_ID', -1)), 'key': a.get('NAME', ''), 'is_tab': a.get('IS_TAB') == 'TRUE'})
    return out


def items(xml: str, pid: int) -> list[dict]:
    """The items of a panel: the tiles at the same place grouped (the game swaps them by itself), in the file's order.
    {id, tiles, x, y, w, h, cell, title, destination, subpanel, files, animated, hidden_in_game, pages}
    pages: [{key '<tileid>.<n>', tile, n, title, destination, file, shown_in_game}] of every tile of the item."""
    out: dict[tuple, dict] = {}
    for _, _, t in _tiles(xml, pid):
        console = t['tileid'] in CONSOLE_ONLY
        if is_copy(t['tileid']):
            key = ('copy', t['tileid'])  # never one item with what is at its place
        elif t['w'] > 0 and t['h'] > 0 and not console:
            key = (t['x'], t['y'], t['w'], t['h'])
        else:
            key = ('off', t['tileid'])
        item = out.get(key)
        if item is None:
            item = out[key] = {'id': f'{pid}:{t["tileid"]}', 'tiles': [], 'x': t['x'], 'y': t['y'], 'w': t['w'],
                               'h': t['h'], 'cell': None if console else cell_of(t['x'], t['y'], t['w'], t['h']),
                               'title': t['title'],
                               'destination': t['destination'], 'subpanel': t['subpanel'], 'files': [],
                               'animated': False, 'names': [], 'titles': [], 'pages': []}
        item['tiles'].append(t['tileid'])
        item['names'].append(t['name'])
        if item['title'] is None:
            item['title'] = t['title']
        for k in [t['title']] + [p['title'] for p in t['pages']]:
            if k and k not in item['titles']:
                item['titles'].append(k)
        item['animated'] = item['animated'] or t['animated']
        for pg in t['pages']:
            item['pages'].append({'key': f'{t["tileid"]}.{pg["n"]}', 'tile': t['tileid'], 'n': pg['n'],
                                  'title': pg['title'], 'destination': pg['destination'],
                                  'file': file_name(pg['fg']) or None, 'shown_in_game': pg['n'] <= t['length']})
        for fg in [t['fg']] + [p['fg'] for p in t['pages']]:
            name = file_name(fg)
            if name and name not in item['files']:
                item['files'].append(name)
    for item in out.values():
        item['hidden_in_game'] = item['cell'] is None
    return list(out.values())


def continue_places(xml: str) -> set[tuple[int, int]]:
    """The places of Home the game's continue tile takes (x, y): an item of Home there never shows."""
    if f'<panel_{CONTINUE_PANEL} ' not in xml:
        return set()
    return {(t['x'], t['y']) for _, _, t in _tiles(xml, CONTINUE_PANEL) if t['w'] > 0}


def is_copy(tileid) -> bool:
    return str(tileid).isdigit() and int(tileid) >= COPY_FIRST


def tile_ids(xml: str) -> set[int]:
    return {int(v) for v in re.findall(r'<tileid tileid="(\d+)"', xml)}


def game_sources(xml: str) -> dict[str, dict]:
    """What a copy or a new page can do what does: {item id: item} of the game's items on the grid and {page_ref: item}
    of their pages (the game's, not the user's)."""
    out = {}
    for pid in TAB_PANELS + SUB_PANELS:
        if f'<panel_{pid} ' not in xml:
            continue
        for it in items(xml, pid):
            if is_copy(it['tiles'][0]) or it['cell'] is None:
                continue
            out[it['id']] = it
            for pg in it['pages']:
                if pg['n'] < NEW_PAGE_FIRST:
                    out[page_ref(it, pg)] = it
    return out


def _clean_copies(value, xml: str, known: dict) -> dict[str, str]:
    """{copy item id '<panel>:<tileid>': the original's item id or page_ref}: the original an item of the game on the
    grid or one of its pages, the tileid new (COPY_FIRST on, not in the game's file)."""
    if not isinstance(value, dict):
        return {}
    used = tile_ids(xml)
    out = {}
    for cid, source in value.items():
        pid, _, tid = str(cid).partition(':')
        if not (pid.lstrip('-').isdigit() and int(pid) in TAB_PANELS + SUB_PANELS and f'<panel_{pid} ' in xml):
            raise MenuError(f'copy {cid}: no such panel')
        if not is_copy(tid) or int(tid) in used:
            raise MenuError(f'copy {cid}: bad tileid')
        item = known.get(str(source))
        if item is None or item['cell'] is None:
            raise MenuError(f'copy {cid}: no such item or page {source}')
        out[f'{int(pid)}:{int(tid)}'] = str(source)
    return dict(sorted(out.items(), key=lambda kv: int(kv[0].split(':')[1])))


def _first_blocks(xml: str) -> dict[str, str]:
    """{item id: the block of its first tile, page_ref: the page as a simple tile (_page_tile)} of every item of the
    menu and the pages of its tiles."""
    blocks = {}
    for pid in TAB_PANELS + SUB_PANELS:
        if f'<panel_{pid} ' not in xml:
            continue
        tiles = _tiles(xml, pid)
        for it in items(xml, pid):
            first = it['tiles'][0]
            for s, e, t in tiles:
                if t['tileid'] == first and it['id'] not in blocks:
                    blocks[it['id']] = xml[s:e]
                if t['tileid'] in it['tiles']:
                    for pg in t['pages']:
                        blocks.setdefault(f'{pid}:{t["tileid"]}.{pg["n"]}', _page_tile(xml[s:e], pg['n']))
    return blocks


def _page_tile(block: str, n: int) -> str:
    """A page of a tile (<subtile n>) as a simple tile of the same size: its attributes in main_tile and in the
    tileid line, its <data> lines (CRLF, the game's indent)."""
    m = re.search(rf'<subtile{n}\b[^>]*>(.*?)</subtile{n}>', block, re.S)
    a = _attrs(re.match(r'<subtile\d+\b[^>]*>', m.group(0)).group(0))
    tid = _attrs(_tag(block, 'tileid').group(0)) if _tag(block, 'tileid') else {}
    size = _attrs(_tag(block, 'settings').group(0)) if _tag(block, 'settings') else {}
    main = {'FG_PATH': a.get('FG_PATH', ''), 'DESTINATION': a.get('DESTINATION', '')}
    if a.get('SUBPANEL_ID') is not None:
        main['SUBPANEL_ID'] = a['SUBPANEL_ID']
    main.update({'SUBTILE_TYPE': 'TILE', 'ID': a.get('ID', '')})
    lines = ['<tile>',
             f'      <tileid tileid="{tid.get("tileid", "")}" PARAM="{a.get("PARAM", "")}" NAME="{a.get("NAME", "")}" />',
             '      <settings FILE_PATH="TILE" ' + ' '.join(f'{k}="{size.get(k, "0")}"' for k in ('WIDTH', 'HEIGHT', 'X', 'Y'))
             + ' />',
             '      <main_tile ' + ' '.join(f'{k}="{v}"' for k, v in main.items()) + ' />',
             '      <number_of_subtiles LENGTH="0" />']
    lines += [f'      {d.group(0)}' for d in re.finditer(r'<data\b[^>]*/>', m.group(1))]
    return '\r\n'.join(lines + ['    </tile>'])


def _page_block(source: str, n: int) -> str:
    """A page (<subtile n>) that does what the item of this block does (CRLF, the game's indent)."""
    main = _attrs(_tag(source, 'main_tile').group(0)) if _tag(source, 'main_tile') else {}
    tid = _attrs(_tag(source, 'tileid').group(0)) if _tag(source, 'tileid') else {}
    first_sub = re.search(r'<subtile\d+\b', source)
    head = source[:first_sub.start()] if first_sub else source
    attrs = {'SUBTILE_TYPE': 'TILE', 'DESTINATION': main.get('DESTINATION', ''), 'FG_PATH': main.get('FG_PATH', ''),
             'PARAM': tid.get('PARAM', ''), 'NAME': tid.get('NAME', ''), 'ID': main.get('ID') or tid.get('tileid', '')}
    if main.get('SUBPANEL_ID') is not None:
        attrs['SUBPANEL_ID'] = main['SUBPANEL_ID']
    opening = f'<subtile{n} ' + ' '.join(f'{k}="{v}"' for k, v in attrs.items()) + '>'
    lines = [f'      {opening}'] + [f'        {m.group(0)}' for m in re.finditer(r'<data\b[^>]*/>', head)]
    return '\r\n'.join(lines + [f'      </subtile{n}>']) + '\r\n'


def _add_pages(block: str, pages: list[str]) -> str:
    """A tile with these page blocks at the end of its pages (a simple tile becomes TILE_NESTED)."""
    m = _tag(block, 'settings')
    if m and _attrs(m.group(0)).get('FILE_PATH') == 'TILE':
        block = block[:m.start()] + _set_attrs(m.group(0), {'FILE_PATH': 'TILE_NESTED'}) + block[m.end():]
    if not _tag(block, 'number_of_subtiles'):
        main = _tag(block, 'main_tile')
        at = block.find('\n', main.end()) + 1 if main else block.find('\n') + 1
        block = block[:at] + '      <number_of_subtiles LENGTH="0" />\r\n' + block[at:]
    end = block.rfind('</tile>')
    line = block.rfind('\n', 0, end) + 1  # the line of </tile>
    return block[:line] + ''.join(pages) + block[line:]


def with_copies(xml: str, edits: dict) -> str:
    """The layout with the copies of edits['copies'] (clean_edits) added at the end of their panels and the pages
    the user added (items.<id>.new_pages) at the end of the pages of their items (not shown until the pages are
    applied: apply puts them in the user's order)."""
    copies = edits.get('copies') or {}
    added = {iid: c['new_pages'] for iid, c in (edits.get('items') or {}).items()
             if isinstance(c, dict) and c.get('new_pages')}
    if not copies and not added:
        return xml
    blocks = _first_blocks(xml)
    out = xml
    for cid, source in copies.items():
        block = blocks.get(source)
        if block is None:
            continue
        pid, tid = cid.split(':')
        block = re.sub(r'(<tileid\b[^>]*\btileid=")\d+(")', rf'\g<1>{tid}\2', block, count=1)
        start, end = _panel_span(out, int(pid))
        line = out.rfind('\n', start, end) + 1  # the line of </panel_N>
        out = out[:line] + '    ' + block + '\r\n' + out[line:]
        m = re.compile(r'(numberoftiles=")(\d+)(")').search(out, start, line)
        if m:
            out = out[:m.start()] + f'{m.group(1)}{int(m.group(2)) + 1}{m.group(3)}' + out[m.end():]
    for iid, new in added.items():
        pid = int(iid.split(':', 1)[0])
        if f'<panel_{pid} ' not in out:
            continue
        item = next((it for it in items(out, pid) if it['id'] == iid), None)
        if item is None:
            continue
        pages = [_page_block(blocks[src], int(n)) for n, src in sorted(new.items(), key=lambda kv: int(kv[0]))
                 if src in blocks]
        for s, e, t in reversed(_tiles(out, pid)):
            if t['tileid'] in item['tiles']:
                out = out[:s] + _add_pages(out[s:e], pages) + out[e:]
    return out


def menu(xml: str) -> dict:
    """Everything the screen shows of a menu file: {tabs: [...], panels: {id: [items]}}."""
    shown = [p for p in panels(xml) if p['panel'] in TAB_PANELS or p['panel'] in SUB_PANELS]
    return {'tabs': panels(xml), 'panels': {p['panel']: items(xml, p['panel']) for p in shown}}


# ---- the user's changes ----------------------------------------------------------------------------------------------

def clean_names(value, languages: set[str] | None = None) -> dict[str, str]:
    """A name as the project keeps it: {language or ALL_LANGUAGES: text}, empty texts dropped. A plain text (how the
    names were kept before 30/11/2026) is the text of every language. languages: the codes allowed (None = any)."""
    if isinstance(value, str):
        value = {ALL_LANGUAGES: value}
    if not isinstance(value, dict):
        return {}
    out = {}
    for code, text in value.items():
        text = str(text or '').strip()
        if not text:
            continue
        if code != ALL_LANGUAGES and languages is not None and code not in languages:
            raise MenuError(f'unknown language {code}')
        out[str(code)] = text
    return out


def clean_edits(edits: dict, xml: str, languages: set[str] | None = None) -> dict:
    """The edits as the project keeps them, checked against the game's file: only what changes something.
    {tab_order: [panel], tabs_hidden: [panel], tab_names: {panel: {language: text}},
     copies: {copy item id: original item id},
     items: {item id (a copy's too): {hidden?, col?, row?, cols?, rows?, title?: {language: text},
                       pages?: {tileid: [page n shown, in order]}, page_titles?: {page key: {language: text}},
                       new_pages?: {page n (NEW_PAGE_FIRST on): the item id it does what does}}}}
    A page added and not among the pages shown of the item's first tile is dropped (the user took it out)."""
    tabs = [p['panel'] for p in panels(xml) if p['panel'] in TAB_PANELS]
    game_hidden = {p['panel'] for p in panels(xml) if p['panel'] in TAB_PANELS and not p['is_tab']}
    out: dict = {}
    order = [int(p) for p in edits.get('tab_order') or [] if str(p).lstrip('-').isdigit()]
    if order and sorted(order) == sorted(tabs) and order != tabs:
        out['tab_order'] = order
    hidden = sorted({int(p) for p in edits.get('tabs_hidden') or [] if int(p) in tabs})
    if set(hidden) != game_hidden:
        if len(set(hidden)) >= len(tabs):
            raise MenuError('every tab hidden')
        out['tabs_hidden'] = hidden
    names = {str(int(p)): clean_names(v, languages) for p, v in (edits.get('tab_names') or {}).items()
             if int(p) in tabs}
    names = {p: v for p, v in names.items() if v}
    if names:
        out['tab_names'] = names
    known = {it['id']: it for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in xml for it in items(xml, pid)}
    continued = continue_places(xml)

    def locked(iid: str) -> bool:  # Home's item at the continue place: it never shows (see the module's doc)
        it = known.get(iid)
        return it is not None and iid.split(':', 1)[0] == str(HOME) and (it['x'], it['y']) in continued
    copies = _clean_copies(edits.get('copies'), xml, game_sources(xml))
    if copies:
        out['copies'] = copies
    game_items = game_sources(xml)
    if copies:
        copied = with_copies(xml, out)
        known = {it['id']: it for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in copied
                 for it in items(copied, pid)}
    added: dict = {}
    for iid, change in (edits.get('items') or {}).items():
        if not isinstance(change, dict) or not change.get('new_pages') or iid not in known or locked(iid):
            continue
        first = known[iid]['tiles'][0]
        shown = {str(n) for n in ((change.get('pages') or {}).get(first) or [])}
        new = {}
        for n, src in dict(change['new_pages']).items():
            if not str(n).isdigit() or int(n) < NEW_PAGE_FIRST or int(n) > NEW_PAGE_FIRST + 99:
                raise MenuError(f'bad new page {n!r} of {iid}')
            if str(src) not in game_items:
                raise MenuError(f'new page {n} of {iid}: no such item or page {src}')
            if str(int(n)) in shown:
                new[str(int(n))] = str(src)
        if new:
            added[iid] = new
    if added:
        layout = with_copies(xml, {'copies': copies, 'items': {k: {'new_pages': v} for k, v in added.items()}})
        known = {it['id']: it for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in layout
                 for it in items(layout, pid)}
    found: dict = {}
    for iid, change in (edits.get('items') or {}).items():
        item = known.get(iid)
        if item is None or not isinstance(change, dict):
            continue
        if locked(iid):  # only its name (its picture is a picture of the folder, apart)
            change = {'title': change.get('title')}
        c: dict = {}
        if change.get('hidden') and not item['hidden_in_game']:
            c['hidden'] = True
        cell = item['cell']
        if cell is not None and not c.get('hidden'):
            new = {k: int(change.get(k, cell[k])) for k in ('col', 'row', 'cols', 'rows')}
            if not (0 <= new['col'] and new['cols'] >= 1 and new['col'] + new['cols'] <= GRID_COLUMNS
                    and 0 <= new['row'] and new['rows'] >= 1 and new['row'] + new['rows'] <= GRID_ROWS):
                raise MenuError(f'item {iid} off the grid')
            if new != cell:
                c.update(new)
        title = clean_names(change.get('title'), languages)
        if title and item['title'] is not None:
            c['title'] = title
        pages = _clean_pages(item, change.get('pages'))
        if iid in added:
            new = sorted(int(n) for n in added[iid])
            game = game_pages(item)
            for tid in item['tiles']:
                if tid not in pages:  # the other versions of the item get the new pages at the end
                    pages[tid] = game.get(tid, []) + new
                if 1 + len(pages[tid]) > MAX_OPTIONS:
                    raise MenuError(f'item {iid}: more than {MAX_OPTIONS} options')
            c['new_pages'] = added[iid]
        if pages:
            c['pages'] = pages
        titled = {p['key'] for p in item['pages'] if p['title'] is not None}
        page_titles = {str(k): clean_names(v, languages) for k, v in (change.get('page_titles') or {}).items()
                       if str(k) in titled}
        page_titles = {k: v for k, v in page_titles.items() if v}
        if page_titles:
            c['page_titles'] = page_titles
        if c:
            found[iid] = c
    if found:
        out['items'] = found
    return out


def game_pages(item: dict) -> dict[str, list[int]]:
    """{tileid: [page n]} of the pages the game shows, in its order."""
    out: dict[str, list[int]] = {}
    for p in item['pages']:
        out.setdefault(p['tile'], [])
        if p['shown_in_game']:
            out[p['tile']].append(p['n'])
    return out


def _clean_pages(item: dict, value) -> dict[str, list[int]]:
    """The pages the user shows, per tile of the item: only the tiles that differ from the game."""
    if not isinstance(value, dict):
        return {}
    game = game_pages(item)
    out = {}
    for tid, shown in value.items():
        tid = str(tid)
        if tid not in game or not isinstance(shown, list):
            continue
        known = {p['n'] for p in item['pages'] if p['tile'] == tid}
        ns = []
        for n in shown:
            try:
                n = int(n)
            except (TypeError, ValueError):
                raise MenuError(f'bad page {n!r} of {item["id"]}') from None
            if n not in known:
                raise MenuError(f'page {n} not in {item["id"]}')
            if n not in ns:
                ns.append(n)
        if ns != game[tid]:
            out[tid] = ns
    return out


def page_ref(item: dict, page: dict) -> str:
    """A page across the menu: '<panel>:<tileid>.<n>' (its own picture's slot, after the prefix)."""
    return f'{item["id"].split(":", 1)[0]}:{page["key"]}'


def page_items(xml: str) -> dict[str, tuple[dict, dict]]:
    """{page_ref: (item, page)} of every page of the menu."""
    return {page_ref(it, p): (it, p) for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in xml
            for it in items(xml, pid) for p in it['pages']}


def page_template(item: dict, page: dict, has_file) -> str:
    """The game picture a page's own picture takes its size and fade from: the page's (when the folder has it), else
    a game picture of the item's size."""
    if page['file'] and has_file(page['file']):
        return page['file']
    return ANIMATED_TEMPLATE[item['h'] > 200]


def named(xml: str, edits: dict) -> dict[str, tuple[str, dict[str, str]]]:
    """{new stringid: (the game's stringid it replaces, {language: text})} of the names the user gave."""
    keys = {p['panel']: p['key'] for p in panels(xml)}
    xml = with_copies(xml, edits)
    out = {}
    for p, names in (edits.get('tab_names') or {}).items():
        out[TAB_STRING.format(p)] = (keys.get(int(p), ''), clean_names(names))
    known = {it['id']: it for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in xml for it in items(xml, pid)}
    for iid, change in (edits.get('items') or {}).items():
        item = known.get(iid) or {'title': None, 'pages': []}
        pid, tid = iid.split(':', 1)
        if change.get('title'):
            out[ITEM_STRING.format(pid, tid)] = (item['title'] or '', clean_names(change['title']))
        page_keys = {p['key']: p for p in item['pages']}
        for key, names in (change.get('page_titles') or {}).items():
            page = page_keys.get(key)
            if page is not None:
                out[PAGE_STRING.format(pid, page['tile'], page['n'])] = (page['title'] or '', clean_names(names))
    return out


def game_texts(base: bytes | None, upd: bytes | None, keys: tuple[str, ...]) -> dict[str, str]:
    """{stringid: text} of one language for these stringids, whatever their case (the layout keeps another case than
    the database), the _upd text first. Top level, plain arguments: runs in a worker process."""
    of_lower = {k.lower(): k for k in keys}
    out: dict[str, str] = {}
    for raw in (upd, base):
        if raw is None:
            continue
        for sid, text in t3db.read_strings(raw, lambda s: s.lower() in of_lower).items():
            if text:
                out.setdefault(of_lower[sid.lower()], ' '.join(text.replace('\n', ' ').split()))
    return out


def _set_attrs(tag: str, values: dict) -> str:
    for key, value in values.items():
        tag, n = re.subn(rf'\b{key}="[^"]*"', f'{key}="{value}"', tag, count=1)
        if not n:
            tag = re.sub(r'\s*/?>$', lambda m: f' {key}="{value}"{m.group(0)}', tag, count=1)
    return tag


def _edit_tile(block: str, settings: dict | None, title_key: str | None, picture: str | None) -> str:
    if settings:
        m = _tag(block, 'settings')
        block = block[:m.start()] + _set_attrs(m.group(0), settings) + block[m.end():]
    first_sub = re.search(r'<subtile\d+\b', block)
    cut = first_sub.start() if first_sub else len(block)
    head, rest = block[:cut], block[cut:]
    if title_key:
        def title(m):
            a = _attrs(m.group(0))
            if a.get('TYPE') != 'title':
                return m.group(0)
            values = {'PARAM': title_key}
            if a.get('TRANSLATE') == 'FALSE':
                values['TRANSLATE'] = 'TRUE'
            return _set_attrs(m.group(0), values)
        head = re.sub(r'<data\b[^>]*>', title, head)
    if picture:
        m = _tag(head, 'main_tile')
        head = head[:m.start()] + _set_attrs(m.group(0), {'FG_PATH': picture}) + head[m.end():]
        # the animation line goes (the game would draw it over the picture)
        head = re.sub(r'[ \t]*<data\b[^>]*\bTYPE="component"[^>]*\bID="animation"[^>]*>[ \t]*\r?\n', '', head, flags=re.I)
        head = re.sub(r'[ \t]*<data\b[^>]*\bID="animation"[^>]*\bTYPE="component"[^>]*>[ \t]*\r?\n', '', head, flags=re.I)
    return head + rest


_SUBTILE = re.compile(r'[ \t]*<subtile(\d+)\b[^>]*>.*?</subtile\1>[^\S\r\n]*(?:\r?\n)?', re.S)


def _edit_pages(block: str, shown: list[int] | None, titles: dict[int, str], pictures: dict[int, str]) -> str:
    """A tile's pages: names (title PARAM), own pictures (FG_PATH) and, when `shown` is given, only those pages, in
    that order (renumbered from 1, LENGTH = how many)."""
    found = list(_SUBTILE.finditer(block))
    if not found:
        return block
    texts = {}
    for m in found:
        n = int(m.group(1))
        text = m.group(0)
        if n in pictures:
            tag = re.search(rf'<subtile{n}\b[^>]*>', text)
            text = text[:tag.start()] + _set_attrs(tag.group(0), {'FG_PATH': pictures[n]}) + text[tag.end():]
        if n in titles:
            def title(t):
                a = _attrs(t.group(0))
                if a.get('TYPE') != 'title':
                    return t.group(0)
                values = {'PARAM': titles[n]}
                if a.get('TRANSLATE') == 'FALSE':
                    values['TRANSLATE'] = 'TRUE'
                return _set_attrs(t.group(0), values)
            text = re.sub(r'<data\b[^>]*>', title, text)
        texts[n] = text
    if shown is None:
        order = [int(m.group(1)) for m in found]
    else:
        order = shown
        for new, n in enumerate(order, 1):
            texts[n] = re.sub(rf'(</?subtile){n}\b', rf'\g<1>{new}', texts[n])
    start, end = found[0].start(), found[-1].end()
    # the text between the blocks (blank lines) stays; the blocks fill their slots in the new order
    out, last = '', start
    slots = iter(order)
    for m in found:
        out += block[last:m.start()]
        n = next(slots, None)
        out += texts[n] if n is not None else ''
        last = m.end()
    block = block[:start] + out + block[end:]
    if shown is not None:
        m = _tag(block, 'number_of_subtiles')
        if m:
            block = block[:m.start()] + _set_attrs(m.group(0), {'LENGTH': len(shown)}) + block[m.end():]
        m = _tag(block, 'settings')
        if not shown and m and _attrs(m.group(0)).get('FILE_PATH') == 'TILE_NESTED':
            block = block[:m.start()] + _set_attrs(m.group(0), {'FILE_PATH': 'TILE'}) + block[m.end():]
    return block


def apply(xml: str, edits: dict, animated_pictures: set[str] = frozenset(),
          page_pictures: set[str] = frozenset()) -> str:
    """The game's layout with the user's changes (clean_edits); animated_pictures = ids of the animated items that get
    a picture (ANIMATED_FILE); page_pictures = the pages (page_ref) that get a picture of their own (PAGE_FILE).
    Every line not changed stays as it was (CRLF kept)."""
    out = with_copies(xml, edits)
    # ---- tabs: hidden, names, order (the lines of <panel_set>)
    m = re.search(r'<panel_set>(.*?)</panel_set>', out, re.S)
    body = m.group(1)
    lines = list(re.finditer(r'[ \t]*<panel\b[^>]*>', body))
    hidden = {int(p) for p in edits.get('tabs_hidden') or []}
    names = {int(p): t for p, t in (edits.get('tab_names') or {}).items()}
    order = [int(p) for p in edits.get('tab_order') or []]
    texts = {}
    for line in lines:
        a = _attrs(line.group(0))
        pid = int(a.get('PANEL_ID', -1))
        text = line.group(0)
        if pid in TAB_PANELS and ('tabs_hidden' in edits):
            text = _set_attrs(text, {'IS_TAB': 'FALSE' if pid in hidden else 'TRUE'})
        if pid in names:
            text = _set_attrs(text, {'NAME': TAB_STRING.format(pid)})
        texts[pid] = text
    ids = [int(_attrs(line.group(0)).get('PANEL_ID', -1)) for line in lines]
    if order:
        slots = iter(order)
        ids = [next(slots) if pid in TAB_PANELS else pid for pid in ids]
    new_body, last = '', 0
    for line, pid in zip(lines, ids):
        new_body += body[last:line.start()] + texts[pid]
        last = line.end()
    new_body += body[last:]
    out = out[:m.start(1)] + new_body + out[m.end(1):]

    # ---- items
    changes = edits.get('items') or {}
    freed: set[tuple[int, int]] = set()  # Home places the user changed: the reserve panels' items there are hidden
    for pid in TAB_PANELS + SUB_PANELS:
        if f'<panel_{pid} ' not in out:
            continue
        mine = {it['id']: it for it in items(out, pid)}
        of_tile = {tid: it for it in mine.values() for tid in it['tiles']}
        pieces, last = [], 0
        for s, e, t in _tiles(out, pid):
            item = of_tile.get(t['tileid'])
            change = (changes.get(item['id']) if item else None) or {}
            tid = t['tileid']
            pics = {pg['n']: PAGE_FILE.format(pid, tid, pg['n']) for pg in t['pages']
                    if f'{pid}:{tid}.{pg["n"]}' in page_pictures}
            shown = (change.get('pages') or {}).get(tid)
            titles = {}
            for key in change.get('page_titles') or {}:
                k_tid, _, n = key.partition('.')
                if k_tid == tid and n.isdigit():
                    titles[int(n)] = PAGE_STRING.format(pid, tid, n)
            if pics or shown is not None or titles:
                block = _edit_pages(out[s:e], shown, titles, pics)
            else:
                block = None
            if not change:
                if block is not None:
                    pieces.append((s, e, block))
                continue
            settings = None
            if change.get('hidden'):
                settings = {'WIDTH': 0, 'HEIGHT': 0, 'X': HIDDEN_X}
            elif any(k in change for k in ('col', 'row', 'cols', 'rows')):
                cell = {**item['cell'], **{k: change[k] for k in ('col', 'row', 'cols', 'rows') if k in change}}
                settings = place(cell['col'], cell['row'], cell['cols'], cell['rows'])
                if pid == HOME:
                    freed.add((settings['X'], settings['Y']))
            if settings and pid == HOME and not is_copy(t['tileid']):
                freed.add((item['x'], item['y']))
            title = ITEM_STRING.format(*item['id'].split(':', 1)) if change.get('title') else None
            picture = ANIMATED_FILE.format(*item['id'].split(':', 1)) if item['id'] in animated_pictures else None
            pieces.append((s, e, _edit_tile(block if block is not None else out[s:e], settings, title, picture)))
        if not pieces:
            continue
        new, last = '', 0
        for s, e, text in pieces:
            new += out[last:s] + text
            last = e
        out = new + out[last:]
    # animated items with no other change
    for iid in animated_pictures:
        if iid in changes:
            continue
        pid = int(iid.split(':', 1)[0])
        mine = {it['id']: it for it in items(out, pid)}
        item = mine.get(iid)
        if item is None:
            continue
        for s, e, t in reversed(_tiles(out, pid)):
            if t['tileid'] in item['tiles']:
                out = out[:s] + _edit_tile(out[s:e], None, None, ANIMATED_FILE.format(*iid.split(':', 1))) + out[e:]
    # ---- the reserve panels' items at the Home places the user changed (never the continue tile: see the doc)
    for pid in RESERVE_PANELS:
        if not freed or pid == CONTINUE_PANEL or f'<panel_{pid} ' not in out:
            continue
        for s, e, t in reversed(_tiles(out, pid)):
            if (t['x'], t['y']) in freed and t['w'] > 0:
                out = out[:s] + _edit_tile(out[s:e], {'WIDTH': 0, 'HEIGHT': 0, 'X': HIDDEN_X}, None, None) + out[e:]
    return continue_off(out) if edits else out


def continue_off(xml: str) -> str:
    """The continue tile turned off: each of its tiles (its own <tileid> line kept) = the one shown without a profile
    (CONTINUE_DEFAULT)."""
    if f'<panel_{CONTINUE_PANEL} ' not in xml:
        return xml
    tiles = _tiles(xml, CONTINUE_PANEL)
    default = next(((s, e) for s, e, t in tiles if _tile_param(xml[s:e]) == CONTINUE_DEFAULT), None)
    if default is None:
        return xml
    block = xml[default[0]:default[1]]
    m = _tag(block, 'tileid')
    body = block[block.index('\n', m.end()) + 1:]  # the lines after the tileid line, up to </tile>
    out = xml
    for s, e, _ in reversed(tiles):
        own = out[s:e]
        m = _tag(own, 'tileid')
        out = out[:s] + own[:own.index('\n', m.end()) + 1] + body + out[e:]
    return out


def _tile_param(block: str) -> str:
    m = _tag(block, 'tileid')
    return _attrs(m.group(0)).get('PARAM', '') if m else ''


def animated_items(xml: str) -> dict[str, dict]:
    """{item id: item} of the items that get a picture of their own name (ANIMATED_FILE): the ones drawn by an
    animation (no picture of their own) and the copies (xml with_copies)."""
    return {it['id']: it for pid in TAB_PANELS + SUB_PANELS if f'<panel_{pid} ' in xml
            for it in items(xml, pid) if it['animated'] or is_copy(it['tiles'][0])}


def own_template(item: dict, has_file) -> str:
    """The game picture an item's picture of its own name takes its size and fade from: a copy's original picture
    (when the folder has it), else a game picture of the item's size."""
    if not item['animated'] and item['files'] and has_file(item['files'][0]):
        return item['files'][0]
    return ANIMATED_TEMPLATE[item['h'] > 200]


# ---- pictures --------------------------------------------------------------------------------------------------------

def tile_picture(original: Image.Image, picture: Image.Image) -> Image.Image:
    """The user's picture as the game draws it in place of `original`: fitted (cover) to the columns the original
    draws, at the original's size, with the original's fade (one alpha per column: the 90th percentile, so the
    cut-out of the game's photo does not count)."""
    original = original.convert('RGBA')
    alpha = np.array(original)[:, :, 3]
    cols = np.where(alpha.max(axis=0) > 8)[0]
    x0, x1 = (int(cols.min()), int(cols.max()) + 1) if len(cols) else (0, original.width)
    fade = np.percentile(alpha, 90, axis=0).astype(np.uint8)
    w, h = x1 - x0, original.height
    pic = picture.convert('RGBA')
    scale = max(w / pic.width, h / pic.height)
    size = (max(w, round(pic.width * scale)), max(h, round(pic.height * scale)))
    pic = pic.resize(size, Image.LANCZOS)
    left, top = (size[0] - w) // 2, (size[1] - h) // 2
    pic = pic.crop((left, top, left + w, top + h))
    out = Image.new('RGBA', original.size, (0, 0, 0, 255))
    out.paste(pic.convert('RGB'), (x0, 0))
    out.putalpha(Image.fromarray(np.tile(fade, (h, 1))))
    return out


def visible_range(original: Image.Image) -> tuple[int, int]:
    """The columns of the picture the game shows clearly (fade >= 160): where the user's picture is seen best."""
    alpha = np.array(original.convert('RGBA'))[:, :, 3]
    fade = np.percentile(alpha, 90, axis=0)
    strong = np.where(fade >= 160)[0]
    return (int(strong.min()), int(strong.max()) + 1) if len(strong) else (0, original.width)


def tile_file(original_dds: bytes, png: bytes) -> bytes:
    """The DDS the patch writes for a picture the user gave an item (DXT5, no mipmaps, as the game's)."""
    original = images.decode_dds(original_dds)
    return images.dds(tile_picture(original, Image.open(io.BytesIO(png))))


def picture_list(files, xml: str) -> list[str]:
    """The item pictures of the layout that the folder has (at least MIN_PICTURE_SIDE): their names."""
    out = []
    for pid in TAB_PANELS + SUB_PANELS:
        if f'<panel_{pid} ' not in xml:
            continue
        for it in items(xml, pid):
            for name in it['files']:
                if name not in out and files.exists(TILE_FILE.format(name)):
                    out.append(name)
    return out
