"""The interface's pictures (f14mod.interface): the game's backgrounds and menu items outside the main menu, each one
replaced or restored. Saved as one screen (Save / Discard / back to the game's). Registered by main (imported before
the interface's catch-all route)."""
import base64
import binascii
import functools
from typing import Optional

from fastapi.responses import Response
from PIL import Image
from pydantic import BaseModel

from f14mod import images, interface
from f14mod.project import UI_ID, UI_KIND

from .main import ApiError, app, game, project
from .menu_routes import _files, _iso

MAX_SIDE = interface.BACKGROUND_SIZE[0]  # a background keeps more pixels than the app's other pictures


@functools.lru_cache(maxsize=2)
def _catalog(files_id: int) -> tuple[interface.Picture, ...]:  # noqa: ARG001 - the key: another game folder
    return tuple(interface.catalog(game.files()))


def catalog() -> tuple[interface.Picture, ...]:
    return _catalog(id(_files()))


def detail() -> dict:
    pictures = catalog()
    saved = project().interface_pictures()
    groups = [{'id': g, 'pictures': [{'slot': p.slot, 'name': p.name, 'size': list(p.size),
                                     'preview': p.preview, 'version': saved.get(p.slot)}
                                     for p in pictures if p.group == g]} for g in interface.GROUPS]
    return {'groups': [g for g in groups if g['pictures']], 'edited': bool(saved),
            'updated_at': _iso(max(saved.values(), default=None))}


def _game_file(slot: str) -> bytes:
    if all(p.slot != slot for p in catalog()):
        raise ApiError(404, 'not_found')
    return _files().read(slot)


def _png(data: str) -> bytes:
    try:
        return images.normalize_picture(base64.b64decode(data, validate=True), MAX_SIDE)
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))


def _response(img: Image.Image) -> Response:
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})


@app.get('/api/interface')
def get_interface():
    return detail()


class InterfaceBody(BaseModel):
    pictures: dict[str, Optional[str]] = {}  # slot -> a new picture (base64), or None to restore the game's


@app.put('/api/interface')
def save_interface(body: InterfaceBody):
    known = {p.slot for p in catalog()}
    saved = project().interface_pictures()
    pictures = {}
    for slot, data in body.pictures.items():
        # a saved picture this game folder does not have can still be restored
        if slot not in known and not (data is None and slot in saved):
            raise ApiError(400, 'bad_picture', slot)
        pictures[slot] = None if data is None else _png(data)
    project().save_interface(pictures)  # after every picture was read: all or nothing
    return detail()


@app.delete('/api/interface')
def reset_interface():
    """Every picture of the interface as in the game again."""
    project().reset_interface()
    return detail()


@app.get('/api/interface/picture')
def interface_picture(slot: str, game_only: bool = False, v: Optional[int] = None):  # noqa: ARG001 - v: browser cache
    """A picture as the game will draw it: the user's or the game's own."""
    raw = _game_file(slot)
    own = None if game_only else project().picture(UI_KIND, UI_ID, slot)
    try:
        return _response(interface.shown_picture(raw, slot, own[0]) if own else interface.game_picture(raw, slot))
    except (KeyError, *images.UNREADABLE):
        raise ApiError(404, 'not_found')


class PreviewBody(BaseModel):
    slot: str
    picture: str  # base64


@app.post('/api/interface/preview')
def interface_preview(body: PreviewBody):
    """A picture not saved yet, as the game will draw it in that place."""
    raw = _game_file(body.slot)
    return _response(interface.shown_picture(raw, body.slot, _png(body.picture)))
