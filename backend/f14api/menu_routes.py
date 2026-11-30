"""The game's menus (f14mod.menus): the main menu's tabs and items as the game has them and as the project changed them
(hide, order, place, size, names, pictures). Saved as one screen (Save / Discard / back to the game's). Registered by
main (imported before the interface's catch-all route)."""
import base64
import binascii
import concurrent.futures
import datetime
import functools
import io
import multiprocessing
import os
from typing import Optional

from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel

from f14mod import images, menus, t3db
from f14mod.project import MENU_ANIMATED, MENU_KIND, MENU_PAGE, MENU_PICTURE

from .main import ApiError, app, game, lang, project

MENU = menus.MAIN
TEXT_MAX = 40  # a name longer than this does not fit the tile


def _iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if t else None


def _files():
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    return game.files()


@functools.lru_cache(maxsize=4)
def _layout(files_id: int) -> str:  # noqa: ARG001 - the key: another game folder, another layout
    raw = game.files().read(menus.LAYOUTS[MENU])
    if raw is None:
        raise ApiError(404, 'menu_layout_missing')
    return raw.decode('ascii')


def layout() -> str:
    return _layout(id(_files()))


@functools.lru_cache(maxsize=8)
def _texts(files_id: int, language: str, keys: tuple[str, ...]) -> dict[str, str]:  # noqa: ARG001
    """{stringid: text} of the menu's names in the shown language (English for what it lacks). The layout does not
    keep the case of the language files (KickoffLocalMatch / KickOffLocalMatch): the game finds them either way."""
    of_lower = {k.lower(): k for k in keys}
    files = game.files()
    out: dict[str, str] = {}
    for code in dict.fromkeys(('eng_us', language)):  # the shown language wins
        for name in (code, f'{code}_upd'):
            raw = files.read(f'data/loc/{name}.db')
            if raw is None:
                continue
            for sid, text in t3db.read_strings(raw, lambda s: s.lower() in of_lower).items():
                if text:
                    out[of_lower[sid.lower()]] = ' '.join(text.replace('\\n', ' ').split())
    return out


def _languages() -> list[str]:
    """The game's languages (data/loc/<code>.db)."""
    return sorted(p.rsplit('/', 1)[-1][:-3] for p in _files().list('data/loc/')
                  if p.endswith('.db') and not p.endswith('_upd.db'))


@functools.lru_cache(maxsize=4)
def _all_texts(files_id: int, keys: tuple[str, ...]) -> dict[str, dict[str, str]]:  # noqa: ARG001
    """{stringid: {language: text}} of the menu's names in every language: one worker process per language (each
    database takes a moment to read)."""
    files = game.files()
    codes = _languages()
    jobs = [(files.read(f'data/loc/{c}.db'), files.read(f'data/loc/{c}_upd.db'), keys) for c in codes]
    out: dict[str, dict[str, str]] = {}
    try:
        with concurrent.futures.ProcessPoolExecutor(max_workers=max(1, min(len(codes), (os.cpu_count() or 2) - 1)),
                                                    mp_context=multiprocessing.get_context('spawn')) as pool:
            found = list(pool.map(menus.game_texts, *zip(*jobs)))
    except (OSError, RuntimeError, concurrent.futures.process.BrokenProcessPool):
        found = [menus.game_texts(*job) for job in jobs]  # no worker processes: one at a time here
    for code, texts in zip(codes, found):
        for key, text in texts.items():
            out.setdefault(key, {})[code] = text
    return out


@functools.lru_cache(maxsize=256)
def _picture_info(files_id: int, name: str) -> Optional[dict]:  # noqa: ARG001
    """Size and clearly seen columns of a game picture of the menu (None: not a picture of the folder, or an icon)."""
    raw = game.files().read(menus.TILE_FILE.format(name))
    if raw is None:
        return None
    try:
        img = images.decode_dds(raw)
    except Exception:  # noqa: BLE001 - a picture the decoder cannot read is left out
        return None
    if min(img.size) < menus.MIN_PICTURE_SIDE:
        return None
    return {'size': list(img.size), 'visible': list(menus.visible_range(img))}


def _named_edits(edits: dict) -> dict:
    """The saved edits with every name as {language: text} (a name saved as one text is the text of every language)."""
    out = dict(edits)
    if out.get('tab_names'):
        out['tab_names'] = {p: menus.clean_names(v) for p, v in out['tab_names'].items()}
    if out.get('items'):
        out['items'] = {i: {**c, 'title': menus.clean_names(c['title'])} if c.get('title') else c
                        for i, c in out['items'].items()}
    return out


def _has_file(name: str) -> bool:
    return game.files().exists(menus.TILE_FILE.format(name))


def _page_texts(item: dict, texts: dict, by_destination: dict, pictures: dict) -> list[dict]:
    """The pages of an item for the screen (menus.items), each with its picture card."""
    pid = item['id'].split(':', 1)[0]
    files = _files()
    out = []
    for page in item['pages']:
        ref = menus.page_ref(item, page)
        slot = MENU_PAGE + ref
        template = _picture_info(id(files), menus.page_template(item, page, _has_file))
        own = page['file'] is not None and _has_file(page['file'])
        pic = None
        if template is not None:
            pic = {'slot': slot, 'name': menus.PAGE_FILE.format(pid, page['tile'], page['n']), **template,
                   'version': pictures.get(slot), 'animated': False, 'empty': not own}
        out.append({'key': page['key'], 'tile': page['tile'], 'n': page['n'], 'title_key': page['title'],
                    'text': (texts.get(page['title']) if page['title'] else None)
                    or by_destination.get(page['destination'].lower()) or page['destination'],
                    'destination': page['destination'], 'file': page['file'] if own else None,
                    'file_slot': MENU_PICTURE + page['file'] if own else None,
                    'shown_in_game': page['shown_in_game'], 'picture': pic})
    return out


def _item_pictures(it: dict, files, pictures: dict) -> list[dict]:
    """The picture cards of a game item: its game pictures and, for an animated one, its picture of its own."""
    pics = []
    for name in it['files']:
        info = _picture_info(id(files), name)
        if info is not None:
            slot = MENU_PICTURE + name
            pics.append({'slot': slot, 'name': name, **info, 'version': pictures.get(slot)})
    if it['animated']:
        slot = MENU_ANIMATED + it['id']
        template = _picture_info(id(files), menus.ANIMATED_TEMPLATE[it['h'] > 200])
        if template is not None:
            pics.insert(0, {'slot': slot, 'name': None, **template, 'version': pictures.get(slot), 'animated': True})
    return pics


def _copy_pictures(it: dict, source: Optional[dict], files, pictures: dict) -> list[dict]:
    """A copy's one picture card: its picture of its own (without one, the game shows its original's picture)."""
    template = _picture_info(id(files), menus.own_template(it, _has_file))
    if template is None:
        return []
    shared = _item_pictures(source, files, pictures) if source else []
    slot = MENU_ANIMATED + it['id']
    return [{'slot': slot, 'name': None, **template, 'version': pictures.get(slot), 'animated': it['animated'],
             'copy': True, 'fallback': shared[0] if shared else None}]


def saved_layout(edits: dict) -> str:
    """The game's layout with the project's copies and added pages (none when they no longer fit this game folder)."""
    xml = layout()
    try:
        return menus.with_copies(xml, menus.clean_edits(edits, xml))
    except (menus.MenuError, ValueError, TypeError):
        try:
            return menus.with_copies(xml, menus.clean_edits({'copies': edits.get('copies')}, xml))
        except (menus.MenuError, ValueError, TypeError):
            return xml


def detail() -> dict:
    files = _files()
    p = project()
    saved = p.menu_edits(MENU)
    xml = saved_layout(saved)
    game_items = {it['id']: it for pid in menus.TAB_PANELS + menus.SUB_PANELS if f'<panel_{pid} ' in layout()
                  for it in menus.items(layout(), pid)}
    copies = saved.get('copies') or {}
    data = menus.menu(xml)
    keys = {t['key'] for t in data['tabs']}
    for its in data['panels'].values():
        for it in its:
            keys.update(k for k in it['titles'] if k)
    texts = _texts(id(files), lang(), tuple(sorted(keys)))
    # an item without a title of its own (the game names it by itself): the name of another item that does the same
    by_destination = {}
    for its in data['panels'].values():
        for it in its:
            if it['title'] and texts.get(it['title']) and it['destination']:
                by_destination.setdefault(it['destination'].lower(), texts[it['title']])
    pictures = p.menu_pictures(MENU)
    tabs = []
    for t in data['tabs']:
        if t['panel'] not in menus.TAB_PANELS + menus.SUB_PANELS:
            continue
        tabs.append({'panel': t['panel'], 'key': t['key'], 'text': texts.get(t['key']) or t['key'],
                     'is_tab': t['is_tab'], 'sub': t['panel'] in menus.SUB_PANELS})
    panels = {}
    continued = menus.continue_places(layout())  # Home places the game's continue tile takes
    for pid, its in data['panels'].items():
        out = []
        for it in its:
            source = copies.get(it['id'])
            if source is not None:
                # a copy of a page: its own first tile shows the page's picture
                pics = _copy_pictures(it, game_items.get(source) or it, files, pictures)
            else:
                pics = _item_pictures(it, files, pictures)
            # the titles of the pages the user added are not the item's name
            added = {pg['title'] for pg in it['pages'] if pg['n'] >= menus.NEW_PAGE_FIRST}
            out.append({'id': it['id'], 'tiles': it['tiles'], 'cell': it['cell'],
                        'hidden_in_game': it['hidden_in_game'], 'title_key': it['title'],
                        'text': (texts.get(it['title']) if it['title'] else None)
                        or next((texts[k] for k in it['titles'] if k in texts and k not in added), None)
                        or by_destination.get(it['destination'].lower()) or it['names'][0] or it['id'],
                        'renamable': it['title'] is not None, 'destination': it['destination'],
                        'subpanel': it['subpanel'], 'pictures': pics, 'copy_of': source,
                        'continue_place': pid == menus.HOME and (it['x'], it['y']) in continued,
                        'pages': _page_texts(it, texts, by_destination, pictures)})
        panels[str(pid)] = out
    edits = _named_edits(saved)
    con = p.connect()
    try:
        row = con.execute('SELECT updated_at FROM edited WHERE kind = ? AND id = ?', (MENU_KIND, MENU)).fetchone()
    finally:
        con.close()
    return {'id': MENU, 'tabs': tabs, 'panels': panels, 'edits': edits, 'edited': row is not None,
            'languages': _languages(),
            'updated_at': _iso(row[0]) if row else None,
            'grid': {'columns': menus.GRID_COLUMNS, 'rows': menus.GRID_ROWS},
            'tab_panels': list(menus.TAB_PANELS), 'home': menus.HOME, 'copy_first': menus.COPY_FIRST,
            'game_tileids': sorted(menus.tile_ids(layout()))}


@app.get('/api/menus/main')
def get_menu():
    return detail()


@app.get('/api/menus/main/names')
def get_menu_names():
    """{game stringid: {language: text}} of the names of the menu's tabs and items in every language (the name tables
    of the screen; apart from the menu: reading every language takes a few seconds the first time)."""
    data = menus.menu(layout())
    keys = {t['key'] for t in data['tabs']}
    for its in data['panels'].values():
        keys.update(k for it in its for k in it['titles'] if k)
    return _all_texts(id(_files()), tuple(sorted(keys)))


class MenuBody(BaseModel):
    edits: dict = {}
    pictures: dict[str, Optional[str]] = {}  # slot -> a new picture (base64), or None to remove the user's


def _png(data: str) -> bytes:
    try:
        return images.normalize_picture(base64.b64decode(data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))


def _known_slots(xml: str) -> set[str]:
    slots = {MENU_ANIMATED + iid for iid in menus.animated_items(xml)}
    slots.update(MENU_PICTURE + name for name in menus.picture_list(game.files(), xml))
    slots.update(MENU_PAGE + ref for ref in menus.page_items(xml))
    return slots


@app.put('/api/menus/main')
def save_menu(body: MenuBody):
    xml = layout()
    edits = dict(body.edits)
    names = [c.get('title') for c in (edits.get('items') or {}).values() if isinstance(c, dict)]
    names += list((edits.get('tab_names') or {}).values())
    names += [v for c in (edits.get('items') or {}).values() if isinstance(c, dict)
              for v in (c.get('page_titles') or {}).values()]
    for name in names:
        texts = name.values() if isinstance(name, dict) else [name]
        if any(len(str(v or '').strip()) > TEXT_MAX for v in texts):
            raise ApiError(400, 'field_too_long', 'name')
    try:
        clean = menus.clean_edits(edits, xml, set(_languages()))
    except (menus.MenuError, ValueError, TypeError) as e:
        raise ApiError(400, 'bad_menu', str(e))
    known = _known_slots(menus.with_copies(xml, clean))
    pictures = {}
    for slot, data in body.pictures.items():
        if slot not in known:
            raise ApiError(400, 'bad_menu', slot)
        pictures[slot] = None if data is None else _png(data)
    for slot in project().menu_pictures(MENU):  # a copy taken out: its pictures go with it
        if slot not in known and slot not in pictures and slot.startswith((MENU_ANIMATED, MENU_PAGE)):
            pictures[slot] = None
    project().save_menu(MENU, clean, pictures)
    return detail()


@app.delete('/api/menus/main')
def reset_menu():
    """The main menu as in the game again."""
    project().reset_menu(MENU)
    return detail()


def _template(slot: str, xml: str) -> Image.Image:
    """The game picture an item's picture takes its size and fade from (xml: the layout with the copies)."""
    files = _files()
    if slot.startswith(MENU_PAGE):
        found = menus.page_items(xml).get(slot[len(MENU_PAGE):])
        if found is None:
            raise ApiError(404, 'not_found')
        name = menus.page_template(*found, _has_file)
    elif slot.startswith(MENU_ANIMATED):
        item = menus.animated_items(xml).get(slot[len(MENU_ANIMATED):])
        if item is None:
            raise ApiError(404, 'not_found')
        name = menus.own_template(item, _has_file)
    elif slot.startswith(MENU_PICTURE):
        name = slot[len(MENU_PICTURE):]
    else:
        raise ApiError(404, 'not_found')
    raw = files.read(menus.TILE_FILE.format(name))
    if raw is None:
        raise ApiError(404, 'not_found')
    return images.decode_dds(raw)


def _png_response(img: Image.Image) -> Response:
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})


@app.get('/api/menus/main/picture')
def menu_picture(slot: str, game_only: bool = False, v: Optional[int] = None):  # noqa: ARG001 - v: the browser's cache
    """An item's picture as the game will draw it: the user's (fitted, with the game's fade) or the game's own (an
    animated item has none: 404). A page without a picture of its own shows its file's (the user's or the game's)."""
    xml = saved_layout(project().menu_edits(MENU))
    template = _template(slot, xml)
    own = None if game_only else project().picture(MENU_KIND, MENU, slot)
    if own:
        return _png_response(menus.tile_picture(template, Image.open(io.BytesIO(own[0]))))
    if slot.startswith(MENU_PAGE):
        _, page = menus.page_items(xml)[slot[len(MENU_PAGE):]]
        if not (page['file'] and _has_file(page['file'])):
            raise ApiError(404, 'not_found')
        return menu_picture(MENU_PICTURE + page['file'], game_only)
    if slot.startswith(MENU_ANIMATED):
        raise ApiError(404, 'not_found')
    return _png_response(template)


class PreviewBody(BaseModel):
    slot: str
    picture: str  # base64
    copies: dict[str, str] = {}  # the copies on screen (not saved yet): their pictures too
    edits: Optional[dict] = None  # the edits on screen (not saved yet): the copies' and added pages' pictures too


@app.post('/api/menus/main/preview')
def menu_preview(body: PreviewBody):
    """A picture not saved yet, as the game will draw it in that item."""
    xml = layout()
    try:
        xml = menus.with_copies(xml, menus.clean_edits(body.edits if body.edits is not None else {'copies': body.copies}, xml))
    except (menus.MenuError, ValueError, TypeError) as e:
        raise ApiError(400, 'bad_menu', str(e))
    template = _template(body.slot, xml)
    return _png_response(menus.tile_picture(template, Image.open(io.BytesIO(_png(body.picture)))))
