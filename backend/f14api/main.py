"""HTTP API of the FIFA 14 Patch Studio (FastAPI). The interface is served from the same address (frontend/dist)."""
import json
import logging
import os
import sqlite3
import threading
import time
from contextlib import asynccontextmanager, contextmanager
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

from . import settings  # noqa: I001 - first: it puts the core folder on the path

from f14mod import (buildcache, builder, chants, crowd, fields, fifa14, flags, fontitems, genericparts, images, install_check, installer, kitprint, leaguepictures,  # noqa: E402
                    preview, rx3, stadium3d, stadium_files, teamkits, workers)

from f14mod.project import EQUIPMENT_KINDS  # noqa: E402

from . import chant_preview, diagnostics, dialogs, paging, patch_info, queries, tournament_data, validation  # noqa: E402
from . import limits as patch_limits  # noqa: E402
from . import state  # noqa: E402
from .state import Jobs, game, project  # noqa: E402

log = logging.getLogger('f14api')

jobs = Jobs()
build_progress: dict = {'running': False}  # last/current build, read by GET /api/patch/progress
build_cancel = threading.Event()  # set by POST /api/patch/build/cancel: the build stops at its next check
install_progress: dict = {'running': False}  # last/current install or uninstall, read by GET /api/patch/install/progress
BUILD_CACHE_DIR = os.path.join(settings.CACHE_DIR, 'build')  # f14mod.buildcache


class ApiError(HTTPException):
    """An error the interface translates: `code` names the message, `detail` adds context."""

    def __init__(self, status: int, code: str, detail: str = ''):
        super().__init__(status_code=status, detail={'code': code, 'detail': detail})


@contextmanager
def db():
    """The originals cache with the project attached; 409 while the game is not ready."""
    if game.state != 'ready' or not game.catalog_path:
        raise ApiError(409, 'game_not_ready')
    con = queries.connect(game.catalog_path, project().path)
    try:
        yield con
    finally:
        con.close()


def lang() -> str:
    return settings.load().shown_language()


@asynccontextmanager
async def lifespan(_: FastAPI):
    cfg = settings.load()
    if cfg.game_dir:
        game.open(cfg.game_dir)
    yield


app = FastAPI(title='FIFA 14 Patch Studio', version=settings.APP_VERSION, lifespan=lifespan)


def refresh_tournaments() -> None:
    """What the tournaments are today, stored again after a save (state.refresh_tournaments)."""
    if game.state == 'ready':
        state.refresh_tournaments(project())


class AfterSave:
    """Every save changes what the tournaments are today before its answer goes out (nothing to do when it touched none of
    what they depend on). A job that is writing to the project does it at its end."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        async def answer(message):
            if message['type'] == 'http.response.start' and (jobs.view() or {}).get('state') != 'running':
                await run_in_threadpool(refresh_tournaments)
            await send(message)
        saves = scope['type'] == 'http' and scope['method'] not in ('GET', 'HEAD', 'OPTIONS')
        await self.inner(scope, receive, answer if saves else send)


app.add_middleware(AfterSave)


# ---- status, settings and the game --------------------------------------------------------------------------------

@app.get('/api/issues')
def get_issues():
    """The project's problems (errors stop the build, warnings do not; an error with `params.action` is one the
    build dialog can get past for one build: f14api.limits); empty while the game is not ready."""
    if game.state != 'ready' or not game.catalog_path:
        return {'issues': []}
    kept = project().generic_kept()
    generic = {part: genericparts.game_codes(game.files(), part) | set(kept.get(part, {}))
               for part in genericparts.FIELD}
    with db() as con:
        found = validation.issues(con, lang(), generic) + tournament_data.issues(con, lang(), project())
        return {'issues': patch_limits.issues(*patch_limits.fits(con, lang(), game.files(), project())) + found}


_last_counts: dict = {}


@app.get('/api/status')
def get_status():
    global _last_counts
    cfg = settings.load()
    job = jobs.view()
    built = os.path.isdir(settings.PATCH_DIR) and bool(os.listdir(settings.PATCH_DIR))
    importing = (job or {}).get('kind') == 'import' and job.get('state') == 'running'
    if not importing or not _last_counts:  # an import holds the project's write lock: the last counts meanwhile
        try:
            _last_counts = project().counts()
        except sqlite3.OperationalError:
            if not importing:
                raise
    # while an import writes, the project file changes all the time: hashing it (patch_info) would read it whole
    # on every poll; it is not up to date anyway
    patch = {'built': built, 'up_to_date': False} if importing and built else (
        patch_info.status(settings.PATCH_DIR, project().path, cfg.build_variant()))
    return {'version': settings.APP_VERSION, 'config': cfg.model_dump(), 'names_language': cfg.shown_language(),
            'game': game.status(), 'project': _last_counts, 'job': job, 'patch_built': built, 'patch': patch,
            'folders': _folders(cfg), 'setup': _setup_state(cfg), 'birthdate_years': fifa14.birthdate_years()}


def _setup_state(cfg: settings.Config) -> dict:
    """What the first-run screen needs (the Street Studio's): done when a usable game is chosen and the current
    notice was accepted; nothing else opens before it."""
    reasons = [r for r, bad in (('game_dir', not cfg.game_dir or game.state in ('empty', 'invalid')),
                                ('terms', cfg.terms_version != settings.TERMS_VERSION)) if bad]
    return {'required': bool(reasons), 'reasons': reasons, 'terms_version': settings.TERMS_VERSION}


def _folders(cfg: settings.Config) -> dict:
    """The app's folders the Settings show: the project (the user can change it), the install backups (inside the
    game folder: uninstalling puts them back), the built patch and the logs."""
    return {'project': cfg.project_folder(), 'default_project': settings.PROJECT_DIR,
            'backups': os.path.join(game.game_dir, installer.BACKUP_DIR) if game.game_dir else None,
            'patch': settings.PATCH_DIR, 'logs': settings.LOG_DIR}


@app.get('/api/machine')
def machine():
    """What the build may use on this machine (f14mod.workers.describe): cores and memory the system reports (None
    when it does not tell), the defaults and the worker processes the current settings give."""
    cfg = settings.load()
    return workers.describe(cfg.build_cores, cfg.build_memory_percent)


class SettingsBody(BaseModel):
    language: Optional[settings.Language] = None
    names_language: Optional[str] = None
    face_pack_dirs: Optional[list[str]] = None
    build_cores: Optional[int] = None  # null = the default
    build_memory_percent: Optional[int] = None
    adjust_birthdates: Optional[bool] = None  # null = the default (on)
    project_dir: Optional[str] = None  # null or empty = the default folder


@app.put('/api/settings')
def put_settings(body: SettingsBody):
    cfg = settings.load()
    if 'project_dir' in body.model_fields_set:
        folder = (body.project_dir or '').strip()
        body.project_dir = None if not folder or os.path.normcase(os.path.abspath(folder)) == os.path.normcase(
            os.path.abspath(settings.PROJECT_DIR)) else os.path.abspath(folder)
        if body.project_dir != cfg.project_dir:
            if (jobs.view() or {}).get('state') == 'running':
                raise ApiError(409, 'busy')
            try:  # a folder the app can write to (the project is created there on first use)
                os.makedirs(body.project_dir or settings.PROJECT_DIR, exist_ok=True)
            except OSError as e:
                raise ApiError(400, 'project_dir_invalid', str(e))
    # validated again: the build settings are brought into range (settings.Config)
    return settings.save(settings.Config.model_validate(
        {**cfg.model_dump(), **body.model_dump(exclude_unset=True)})).model_dump()


@app.post('/api/dialog/folder')
def pick_folder(body: dict):
    try:
        return {'path': dialogs.browse_folder(body.get('initial'), body.get('title') or 'Choose a folder')}
    except dialogs.DialogError as e:
        raise ApiError(500, 'dialog_failed', str(e))


class GameBody(BaseModel):
    path: str


@app.post('/api/game/check')
def check_game(body: GameBody):
    """Checks a folder without choosing it."""
    return install_check.check(body.path.strip().strip('"'))


@app.post('/api/game')
def choose_game(body: GameBody):
    path = body.path.strip().strip('"')
    result = install_check.check(path)
    if result['state'] not in ('clean', 'patched'):
        raise ApiError(400, 'game_not_usable', result['state'])
    cfg = settings.load()
    cfg.game_dir = result['game_dir']
    settings.save(cfg)
    try:
        game.open(cfg.game_dir)
    except RuntimeError:
        raise ApiError(409, 'busy')
    return game.status()


class SetupBody(BaseModel):
    game_dir: str
    face_pack_dirs: list[str] = []
    terms_version: int
    build_cores: Optional[int] = None  # brought into range by settings.Config
    build_memory_percent: Optional[int] = None


@app.post('/api/setup/apply')
def setup_apply(body: SetupBody):
    """Saves the first-run choices (the Street Studio's setup): the notice, a usable game, the face pack folders and
    the build settings; then the app starts reading the game."""
    if body.terms_version != settings.TERMS_VERSION:
        raise ApiError(409, 'terms_not_accepted')
    result = install_check.check(body.game_dir.strip().strip('"'))
    if result['state'] not in ('clean', 'patched'):
        raise ApiError(400, 'game_not_usable', result['state'])
    cfg = settings.load()
    changed = cfg.game_dir != result['game_dir'] or game.state not in ('ready', 'building')
    cfg = settings.save(settings.Config.model_validate({
        **cfg.model_dump(), 'game_dir': result['game_dir'],
        'face_pack_dirs': [f.strip() for f in body.face_pack_dirs if f.strip()],
        'terms_version': body.terms_version, 'build_cores': body.build_cores,
        'build_memory_percent': body.build_memory_percent}))
    if changed:
        try:
            game.open(cfg.game_dir)
        except RuntimeError:
            raise ApiError(409, 'busy')
    return {'game': game.status(), 'setup': _setup_state(cfg)}


@app.post('/api/game/recheck')
def recheck_game():
    cfg = settings.load()
    try:
        game.open(cfg.game_dir)
    except RuntimeError:
        raise ApiError(409, 'busy')
    return game.status()


# ---- lists --------------------------------------------------------------------------------------------------------

def _own_only(found: dict) -> dict:
    """The answer of a list asked with `own_ids`: no page, only the ids of the project's items on every page, with the
    same filters (what the header's checkbox picks)."""
    return {'own_ids': found['own_ids']}


def _yes_no(value: Optional[str]):
    return {'yes': True, 'no': False}.get(value or '')


@app.get('/api/leagues')
def list_leagues(q: str = '', country: Optional[int] = None, level: Optional[int] = None,
                 origin: Optional[str] = None, status: Optional[str] = None, sort: Optional[str] = None,
                 dir: Optional[str] = None, page: int = 1, size: int = queries.DEFAULT_PAGE_SIZE,
                 ids: Optional[str] = None, own_ids: bool = False):
    """`ids` (comma separated) = only these leagues (the list a page is editing)."""
    with db() as con:
        found = queries.leagues(con, lang(), q, sort, dir, page,
                                queries.OWN_IDS if own_ids else size, country=country, ids=_id_list(ids),
                               level=level, origin=origin, status=status)
    return _own_only(found) if own_ids else found


def _id_list(ids: Optional[str]) -> Optional[list[int]]:
    try:
        return [int(x) for x in ids.split(',') if x.strip()] if ids is not None else None
    except ValueError:
        raise ApiError(400, 'bad_request', 'ids')


@app.get('/api/teams')
def list_teams(q: str = '', league: Optional[int] = None, edited: Optional[str] = None, sort: Optional[str] = None,
               dir: Optional[str] = None, page: int = 1, size: int = queries.DEFAULT_PAGE_SIZE,
               ids: Optional[str] = None, origin: Optional[str] = None, own_ids: bool = False):
    """`ids` (comma separated) = only these teams (the list a page is editing)."""
    try:
        only_ids = [int(x) for x in ids.split(',') if x.strip()] if ids is not None else None
    except ValueError:
        raise ApiError(400, 'bad_request', 'ids')
    with db() as con:
        found = queries.teams(con, lang(), q, league, _yes_no(edited), sort, dir, page,
                              queries.OWN_IDS if own_ids else size, ids=only_ids,
                             origin=origin)
    return _own_only(found) if own_ids else found


@app.get('/api/players')
def list_players(q: str = '', team: Optional[int] = None, position: Optional[int] = None,
                 sort: Optional[str] = None, dir: Optional[str] = None, page: int = 1,
                 size: int = queries.DEFAULT_PAGE_SIZE, origin: Optional[str] = None, status: Optional[str] = None,
                 face: Optional[str] = None, own_ids: bool = False):
    with db() as con:
        found = queries.players(con, lang(), q, team, position, sort, dir, page,
                                queries.OWN_IDS if own_ids else size, origin, status, face)
    return _own_only(found) if own_ids else found


@app.get('/api/stadiums')
def list_stadiums(q: str = '', country: Optional[int] = None, home: Optional[str] = None,
                  origin: Optional[str] = None, sort: Optional[str] = None, dir: Optional[str] = None, page: int = 1,
                  size: int = queries.DEFAULT_PAGE_SIZE, ids: Optional[str] = None, own_ids: bool = False):
    """`home` = yes/no: with or without a home team; `origin` = project (edited) / original."""
    with db() as con:
        found = queries.stadiums(con, lang(), q, sort, dir, page,
                                 queries.OWN_IDS if own_ids else size, country=country, home=_yes_no(home),
                                origin=origin, ids=_id_list(ids))
    return _own_only(found) if own_ids else found


@app.get('/api/options')
def filter_options():
    """Small lists for the filter selects and the language fields."""
    with db() as con:
        return {
            # sorted outside: inside the select, fold(name) would sort by the table's own name column
            'leagues': [dict(r) for r in con.execute(
                f'SELECT * FROM (SELECT l.id, {queries._league_name()} AS name, l.is_new FROM v_leagues l) '  # noqa: SLF001
                'ORDER BY fold(name)', {'lang': lang()})],
            'positions': [{'id': i, 'name': n} for i, n in enumerate(fifa14.POSITIONS[:28])],
            'languages': queries.languages(con),
            'nations': [dict(r) for r in con.execute(
                f'SELECT * FROM (SELECT n.id, {queries._country_name()} AS name, n.is_new FROM v_nations n) '  # noqa: SLF001
                'ORDER BY fold(name)', {'lang': lang()})],
            'teams': [dict(r) for r in con.execute(
                f"SELECT * FROM (SELECT t.id, {queries._team_name('full')} AS name FROM v_teams t) ORDER BY fold(name)",  # noqa: SLF001
                {'lang': lang()})],
            'stadiums': [dict(r) for r in con.execute(
                f'SELECT * FROM (SELECT s.id, {queries._stadium_name()} AS name FROM v_stadiums s) ORDER BY fold(name)',  # noqa: SLF001
                {'lang': lang()})],
            # for the countries and leagues filters: the confederations in use, the division levels in use and the
            # countries that have a league (the league's main country)
            'confederations': [r[0] for r in con.execute(
                'SELECT DISTINCT confederation FROM v_nations WHERE confederation IS NOT NULL ORDER BY 1')],
            'levels': [r[0] for r in con.execute('SELECT DISTINCT level FROM v_leagues WHERE level IS NOT NULL ORDER BY 1')],
            'league_countries': [r[0] for r in con.execute(
                'SELECT DISTINCT country_id FROM v_leagues WHERE country_id IS NOT NULL ORDER BY 1')],
        }


# ---- details and saving -------------------------------------------------------------------------------------------

@app.get('/api/leagues/{lid}')
def league_detail(lid: int):
    with db() as con:
        out = _league_detail(con, lang(), lid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


@app.get('/api/teams/{tid}')
def team_detail(tid: int):
    with db() as con:
        return _team(con, tid)


class EntityBody(BaseModel):
    names: dict[str, dict[str, str]] = {}  # {name key: {language or '*': text}} (teams and leagues)
    fields: dict = {}  # {field: value} (see f14mod.fields)


NAME_LIMITS = {'team': {'abbr15': 15, 'abbr10': 10, 'abbr7': 7, 'abbr3': 3},
               'league': {'abbr15': 15, 'trophy_abbr15': 15},
               'country': {'full': 40, 'abbr3': 3},
               'stadium': {'full': 60}}
NAME_KEYS = {'team': queries.TEAM_NAME_KEYS, 'league': queries.LEAGUE_NAME_KEYS,
             'country': queries.COUNTRY_NAME_KEYS, 'stadium': queries.STADIUM_NAME_KEYS}


def _clean_names(kind: str, body: dict, original: dict, langs: set[str]) -> dict:
    """The names of the form that differ from the game, checked."""
    keys, limits = set(NAME_KEYS[kind]), NAME_LIMITS[kind]
    names: dict[str, dict[str, str]] = {}
    for key, by_lang in body.items():
        if key not in keys:
            raise ApiError(400, 'bad_request', key)
        for code, text in by_lang.items():
            if code != '*' and code not in langs:
                raise ApiError(400, 'bad_request', code)
            text = (text or '').strip()
            if not text:
                continue
            limit = limits.get(key)
            if limit and len(text) > limit:
                raise ApiError(400, 'name_too_long', f'{key}:{limit}')
            if code != '*' and text == original.get(key, {}).get(code):
                continue  # same as the game: nothing to keep
            names.setdefault(key, {})[code] = text
    return names


def _clean_fields(con, kind: str, oid: int, body: dict, detail: dict) -> dict:
    try:
        kept = fields.clean(kind, body, detail['values'])
    except fields.FieldError as e:
        raise ApiError(400, f'field_{e.code}', e.field)
    for name, value in kept.items():
        spec = fields.BY_NAME[kind][name]
        if spec.kind == 'nations' and any(
                not con.execute('SELECT 1 FROM v_nations WHERE id = ?', (v,)).fetchone() for v in value):
            raise ApiError(400, 'field_out_of_range', name)
        if spec.kind == 'nation' and not (spec.optional and value == 0) and                 not con.execute('SELECT 1 FROM v_nations WHERE id = ?', (value,)).fetchone():
            raise ApiError(400, 'field_out_of_range', name)
        if spec.kind == 'team' and not con.execute('SELECT 1 FROM v_teams WHERE id = ?', (value,)).fetchone():
            raise ApiError(400, 'field_out_of_range', name)
        if spec.kind == 'roster' and value not in {p['id'] for p in detail['roster']}:
            raise ApiError(400, 'field_out_of_range', name)
        if spec.kind == 'formation' and not (
                con.execute('SELECT 1 FROM formations WHERE generic = 1 AND formation_id = ?', (value,)).fetchone()
                or con.execute("SELECT 1 FROM p.created WHERE kind = 'formation' AND id = ?", (value,)).fetchone()):
            raise ApiError(400, 'field_out_of_range', name)
    return kept


def _stadium_detail(con, lang_code: str, sid: int) -> dict | None:
    """The stadium screen: the stadium with the project's changes and the teams that play in it."""
    out = queries.stadium(con, lang_code, sid, game.files(), project())
    if out is not None:
        out['teams'] = queries.stadium_teams(con, lang_code, sid)
    return out


def _team_detail(con, language: str, tid: int) -> dict | None:
    """The team screen: queries.team with its stadium, crowd, chants, advertising board and ball (every answer of a team
    carries them: the screen asks nothing else to draw itself)."""
    from . import equipment_routes  # noqa: PLC0415 - it registers its routes on this module's app
    out = queries.team(con, language, tid)
    if out is not None:
        files = game.files()
        out['stadiums'] = [s for s in (queries.stadium(con, language, sid, files, project())
                                       for sid in out['stadium_ids']) if s]
        out['crowd'] = _crowd_info(tid, out)
        out['chants'] = _chants_info(tid)
        out['adboard'] = _whole_board(con, out['adboard'])
        out['balls'] = equipment_routes.worn(con, 'ball', out)
    return out


def _whole_board(con, board: dict | None) -> dict | None:
    """The board a team or league is linked to, as its own screen gets it (where the game shows it too)."""
    from . import adboard_routes  # noqa: PLC0415 - it registers its routes on this module's app
    return adboard_routes.detail(con, board['id']) if board else None


def _league_detail(con, language: str, lid: int) -> dict | None:
    """The league screen: queries.league with its advertising board, the pictures the game has a file for and the
    user's tournament made of it (every answer of a league carries them)."""
    out = queries.league(con, language, lid)
    if out is not None:
        # the league pictures the game has a file for (the Images tab: the others are made from the user's pictures)
        files = game.files() if game.state == 'ready' else None
        out['game_pictures'] = [slot for slot, pattern in fifa14.LEAGUE_PICTURE_SLOTS.items()
                                if files is not None and files.exists(pattern.format(lid))]
        out['adboard'] = _whole_board(con, out['adboard'])
        out['tournament_id'] = tournament_data.of_league(con, project(), lid)
    return out


DETAILS = {'team': _team_detail, 'league': _league_detail, 'player': queries.player, 'country': queries.country,
           'stadium': _stadium_detail}


def _save(kind: str, oid: int, body: EntityBody):
    """Saves the whole form of one entity (only what differs from the game is kept)."""
    with db() as con:
        detail = DETAILS[kind](con, lang(), oid)
        if detail is None:
            raise ApiError(404, 'not_found')
        names = {}
        if kind in NAME_KEYS:
            names = _clean_names(kind, body.names, detail['original_names'], set(queries.languages(con)))
        elif body.names:
            raise ApiError(400, 'bad_request', 'names')
        kept = _clean_fields(con, kind, oid, body.fields, detail)
    project().save(kind, oid, names, kept)
    if kept.get('formation_shape'):  # a drawing: one of the project's formations (Project.absorb_formation_shapes)
        project().absorb_formation_shapes()
    with db() as con:
        return DETAILS[kind](con, lang(), oid)


def _reset(kind: str, oid: int):
    project().reset(kind, oid)
    with db() as con:
        return DETAILS[kind](con, lang(), oid)


@app.put('/api/teams/{tid}')
def save_team(tid: int, body: EntityBody):
    """Saves the team; one the user just made a national team (field national_of) takes its country from the team
    the user had marked for it, and plays only in the national teams' league (the only one the game takes as
    national teams)."""
    before = project().fields('team', tid).get('national_of')
    out = _save('team', tid, body)
    country = project().fields('team', tid).get('national_of')
    if not country or country == before:
        return out
    for other, values in project().all_fields('team').items():
        if other != tid and values.get('national_of') == country:
            project().save('team', other, project().names('team', other),
                           {k: v for k, v in values.items() if k != 'national_of'})
    with db() as con:
        has_league = con.execute('SELECT 1 FROM v_leagues WHERE id = ?', (fifa14.NATIONAL_LEAGUE,)).fetchone()
        current = {r[0] for r in con.execute('SELECT league_id FROM v_league_teams WHERE team_id = ?', (tid,))}
    if has_league and current != {fifa14.NATIONAL_LEAGUE}:
        save_team_leagues(tid, TeamLeaguesBody(league_ids=[fifa14.NATIONAL_LEAGUE]))
    with db() as con:
        return DETAILS['team'](con, lang(), tid)


@app.delete('/api/teams/{tid}/edits')
def reset_team(tid: int):
    return _reset('team', tid)


@app.get('/api/stadiums/{sid}')
def stadium_detail(sid: int):
    with db() as con:
        out = _stadium_detail(con, lang(), sid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


@app.put('/api/stadiums/{sid}')
def save_stadium(sid: int, body: EntityBody):
    return _save('stadium', sid, body)


@app.delete('/api/stadiums/{sid}/edits')
def reset_stadium(sid: int):
    return _reset('stadium', sid)


class TeamStadiumBody(BaseModel):
    stadium: Optional[int] = None  # None = the game's stadium again (a created team: the one of the team it copies)


@app.put('/api/teams/{tid}/stadium')
def set_team_stadium(tid: int, body: TeamStadiumBody):
    """The stadium the team plays in (one per team, as in the game)."""
    with db() as con:
        if not con.execute('SELECT 1 FROM v_teams WHERE id = ?', (tid,)).fetchone():
            raise ApiError(404, 'not_found')
        if body.stadium is not None and not con.execute('SELECT 1 FROM v_stadiums WHERE id = ?',
                                                        (body.stadium,)).fetchone():
            raise ApiError(400, 'field_out_of_range', 'stadium')
        game_stadium = con.execute('SELECT stadium_id FROM team_stadiums WHERE team_id = ?', (tid,)).fetchone()
    # the game's own stadium again: nothing to keep
    same = body.stadium is not None and game_stadium is not None and game_stadium[0] == body.stadium
    project().set_team_stadium(tid, None if same else body.stadium)
    return team_detail(tid)


@app.put('/api/leagues/{lid}')
def save_league(lid: int, body: EntityBody):
    if project().is_created('league', lid):
        _required_name('league', body.names)
        if not body.fields.get('countryid'):
            raise ApiError(400, 'field_out_of_range', 'countryid')
    return _save('league', lid, body)


@app.delete('/api/leagues/{lid}/edits')
def reset_league(lid: int):
    if project().is_created('league', lid):
        raise ApiError(400, 'created_has_no_original')
    return _reset('league', lid)


# ---- free countries and leagues (created by the user) --------------------------------------------------------------

@app.get('/api/countries')
def list_countries(q: str = '', origin: Optional[str] = None, status: Optional[str] = None,
                   confederation: Optional[int] = None, sort: Optional[str] = None, dir: Optional[str] = None, page: int = 1,
                   size: int = queries.DEFAULT_PAGE_SIZE, ids: Optional[str] = None, own_ids: bool = False):
    """`ids` (comma separated) = only these countries (the list a page is editing)."""
    with db() as con:
        found = queries.countries(con, lang(), q, sort, dir, page,
                                  queries.OWN_IDS if own_ids else size, origin=origin, status=status,
                                 ids=_id_list(ids), confederation=confederation)
    return _own_only(found) if own_ids else found


@app.get('/api/countries/{cid}')
def country_detail(cid: int):
    with db() as con:
        out = queries.country(con, lang(), cid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


class CreateBody(BaseModel):
    names: dict[str, dict[str, str]] = {}
    fields: dict = {}
    template: Optional[int] = None  # a copy of this country / league (None = from scratch, blank)
    copy_teams: bool = False  # a league copy: its teams too (they stay in both leagues)


def _game_picture_png(path: str) -> bytes | None:
    """A picture of the game (a league's logo) as PNG, to copy it into the project; None when there is none."""
    data = game.files().read(path)
    if data is None:
        return None
    try:
        return images.normalize_picture(images.png(images.decode_dds(data)))
    except (images.UNREADABLE, images.PictureError):
        return None


def _required_name(kind: str, names: dict):
    if not any((t or '').strip() for t in (names.get('full') or {}).values()):
        raise ApiError(400, 'name_required', 'full')


@app.post('/api/countries')
def create_country(body: CreateBody):
    """A new country: from scratch (just its name, no flag) or a copy of a country (its flag: the copied country's own
    picture, else the flag it shows; its database row, e.g. the confederation, and its sound row: field copy_of)."""
    _required_name('country', body.names)
    picture = None
    with db() as con:
        cid = queries.free_country_id(con)
        if cid is None:
            raise ApiError(409, 'limit_countries', str(fifa14.MAX_NATION_ID))
        names = _clean_names('country', body.names, {}, set(queries.languages(con)))
        wanted = dict(body.fields)
        if body.template is not None:
            if queries.country(con, lang(), body.template) is None:
                raise ApiError(400, 'unknown_country', str(body.template))
            own = project().picture('country', body.template, 'flag')
            if own:
                picture = own[0]
            else:  # the flag the copied country shows: the one it copies itself, else its own game flag
                source = project().fields('country', body.template).get('flag_from')
                wanted.setdefault('flag_from', source or body.template)
            # its database and sound rows: the game country's (a created one: the game country it was copied from)
            root = project().fields('country', body.template).get('copy_of')                 if project().is_created('country', body.template) else body.template
            if root:
                wanted.setdefault('copy_of', root)
        kept = _clean_fields(con, 'country', cid, wanted, {'values': fields.original_values('country', {})})
    project().create('country', cid, names, kept)
    if picture is not None:
        project().set_picture('country', cid, 'flag', picture)
    with db() as con:
        return queries.country(con, lang(), cid)


@app.put('/api/countries/{cid}')
def save_country(cid: int, body: EntityBody):
    """A created country or one of the game (its names by language and the flag copied from another country)."""
    if project().is_created('country', cid):
        _required_name('country', body.names)
    return _save('country', cid, body)


class LeaguesBody(BaseModel):
    league_ids: list[int]
    # leagues of league_ids left out of the patch in this country only (League.hidden_in_countries); None = unchanged
    hidden_league_ids: Optional[list[int]] = None


@app.put('/api/countries/{cid}/leagues')
def save_country_leagues(cid: int, body: LeaguesBody):
    """The whole list of leagues shown in a country. A league added gets the country as its own (when it has none)
    or as one more country; a league removed loses it (its next country becomes its own, or it is left without).
    `hidden_league_ids`: the leagues left out of the patch in this country only (they stay in it in the app)."""
    wanted = list(dict.fromkeys(body.league_ids))
    with db() as con:
        if queries.country(con, lang(), cid) is None:
            raise ApiError(404, 'not_found')
        now = {r[0] for r in con.execute(
            f"SELECT l.id FROM v_leagues l WHERE {queries._in_country('l', '?')}", (cid, cid))}  # noqa: SLF001
        hidden_now = {r[0] for r in con.execute(
            "SELECT f.id FROM p.fields f, json_each(f.value) j WHERE f.kind = 'league' "
            "AND f.field = 'hidden_in_countries' AND j.value = ?", (cid,))}
        hidden_wanted = hidden_now if body.hidden_league_ids is None else set(body.hidden_league_ids)
        hidden_wanted &= set(wanted)
        changes: dict[int, dict] = {}
        for lid in (set(wanted) ^ now) | (hidden_wanted ^ (hidden_now & set(wanted))):
            detail = queries.league(con, lang(), lid)
            if detail is None:
                raise ApiError(400, 'unknown_league', str(lid))
            values = {**detail['values'], **detail['saved']}
            own, extra = values.get('countryid') or 0, list(values.get('extra_countries') or [])
            hidden = [c for c in values.get('hidden_in_countries') or [] if c != cid]
            if lid not in wanted:  # removed
                if own == cid:
                    own, extra = (extra[0], extra[1:]) if extra else (0, extra)
                else:
                    extra = [c for c in extra if c != cid]
            elif lid in now:
                pass  # stays: only shown or hidden here
            elif not own:
                own = cid
            else:
                extra.append(cid)
            if lid in hidden_wanted:
                hidden.append(cid)
            form = {**detail['saved'], 'countryid': own, 'extra_countries': extra, 'hidden_in_countries': hidden}
            changes[lid] = _clean_fields(con, 'league', lid, form, detail)
    for lid, kept in changes.items():
        project().save('league', lid, project().names('league', lid), kept)
    with db() as con:
        return queries.country(con, lang(), cid)


@app.delete('/api/countries/{cid}/edits')
def reset_country(cid: int):
    if project().is_created('country', cid):
        raise ApiError(400, 'created_has_no_original')
    return _reset('country', cid)


@app.delete('/api/countries/{cid}')
def delete_country(cid: int):
    if not project().is_created('country', cid):
        raise ApiError(400, 'not_created')
    with db() as con:
        if con.execute(f"SELECT 1 FROM v_leagues l WHERE {queries._in_country('l', '?')}",  # noqa: SLF001
                       (cid, cid)).fetchone():
            raise ApiError(409, 'country_has_leagues')
    project().delete('country', cid)
    return {'deleted': cid}


@app.post('/api/leagues')
def create_league(body: CreateBody):
    _required_name('league', body.names)
    with db() as con:
        lid = queries.free_league_id(con)
        if lid is None:
            raise ApiError(409, 'limit_leagues', str(fifa14.MAX_LEAGUE_ID))
        names = _clean_names('league', body.names, {}, set(queries.languages(con)))
        values = {'leaguename': None, 'level': None, 'countryid': None}
        wanted, logo, teams, hidden = dict(body.fields), None, [], set()
        if body.template is not None:  # a copy: its level, countries and logo (and its teams when asked)
            source = queries.league(con, lang(), body.template)
            if source is None:
                raise ApiError(400, 'unknown_league', str(body.template))
            current = {**source['values'], **source['saved']}
            for name in ('level', 'countryid', 'extra_countries'):
                if current.get(name) is not None:
                    wanted.setdefault(name, current[name])
            # the template's own pictures (all of them), else the game's logo
            logo = leaguepictures.own_pictures(project(), body.template) or None
            if logo is None:
                game_logo = _game_picture_png(fifa14.LEAGUE_IMAGES['logo'].format(body.template))
                logo = {'logo': game_logo} if game_logo is not None else None
            if body.copy_teams:
                rows = con.execute('SELECT team_id, hidden FROM v_league_teams WHERE league_id = ? ORDER BY ord, '
                                   'team_id', (body.template,)).fetchall()
                teams = list(dict.fromkeys(r[0] for r in rows))
                hidden = {r[0] for r in rows if r[1]}
                links = con.execute('SELECT COUNT(*) FROM v_league_teams').fetchone()[0]
                if links + len(teams) > fifa14.MAX_LEAGUE_LINKS:
                    raise ApiError(409, 'limit_league_links', str(fifa14.MAX_LEAGUE_LINKS))
        kept = _clean_fields(con, 'league', lid, wanted, {'values': values})
        kept.setdefault('countryid', 0)  # no country yet: added to one in the country's page (hidden until then)
        kept.setdefault('level', 1)
        kept.setdefault('leaguename', _first_text(names.get('full', {}))[:60])
    project().create('league', lid, names, kept)
    # a value the new league's row already has is not kept (as on Save: else the screen opens with changes to save)
    with db() as con:
        shown = queries.league(con, lang(), lid)['values']
    same = [k for k in ('level', 'countryid', 'extra_countries') if k in kept and kept[k] == shown.get(k)]
    if same:
        project().save('league', lid, names, {k: v for k, v in kept.items() if k not in same})
    project().set_members(lid, teams, hidden)
    for slot, png in (logo or {}).items():
        project().set_picture('league', lid, slot, png)
    with db() as con:
        return _league_detail(con, lang(), lid)


def _first_text(by_lang: dict) -> str:
    return by_lang.get('*') or next(iter(by_lang.values()), '')


@app.delete('/api/leagues/{lid}')
def delete_league(lid: int):
    if not project().is_created('league', lid):
        raise ApiError(400, 'not_created')
    project().delete('league', lid)
    return {'deleted': lid}


class TeamsBody(BaseModel):
    team_ids: list[int]
    hidden_team_ids: list[int] = []  # out of the patch in this league only


@app.put('/api/leagues/{lid}/teams')
def save_league_teams(lid: int, body: TeamsBody):
    """The whole team list of a league (a team can be in several leagues)."""
    team_ids = list(dict.fromkeys(body.team_ids))
    with db() as con:
        if queries.league(con, lang(), lid) is None:
            raise ApiError(404, 'not_found')
        if team_ids:
            marks = ','.join('?' * len(team_ids))
            found = {r[0] for r in con.execute(f'SELECT id FROM v_teams WHERE id IN ({marks})', team_ids)}
            missing = [t for t in team_ids if t not in found]
            if missing:
                raise ApiError(400, 'unknown_team', str(missing[0]))
        others = con.execute('SELECT COUNT(*) FROM v_league_teams WHERE league_id != ?', (lid,)).fetchone()[0]
        if others + len(team_ids) > fifa14.MAX_LEAGUE_LINKS:
            raise ApiError(409, 'limit_league_links', str(fifa14.MAX_LEAGUE_LINKS))
    project().set_members(lid, team_ids, {t for t in body.hidden_team_ids if t in team_ids})
    with db() as con:
        return _league_detail(con, lang(), lid)


@app.delete('/api/leagues/{lid}/teams')
def reset_league_teams(lid: int):
    """The game's teams again (a created league: no teams)."""
    project().set_members(lid, [] if project().is_created('league', lid) else None)
    with db() as con:
        out = _league_detail(con, lang(), lid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


class TeamLeaguesBody(BaseModel):
    league_ids: list[int]
    hidden_league_ids: list[int] = []  # leagues where the team is out of the patch


@app.put('/api/teams/{tid}/leagues')
def save_team_leagues(tid: int, body: TeamLeaguesBody):
    """The leagues the team plays in, set from the team's screen: each league that gains or loses it keeps its own
    team list (the same one the league's screen edits; a league left with the game's teams follows the game again)."""
    wanted = list(dict.fromkeys(body.league_ids))
    with db() as con:
        if queries.team(con, lang(), tid) is None:
            raise ApiError(404, 'not_found')
        if wanted:
            marks = ','.join('?' * len(wanted))
            found = {r[0] for r in con.execute(f'SELECT id FROM v_leagues WHERE id IN ({marks})', wanted)}
            missing = [lid for lid in wanted if lid not in found]
            if missing:
                raise ApiError(400, 'unknown_league', str(missing[0]))
        current = {r[0] for r in con.execute('SELECT league_id FROM v_league_teams WHERE team_id = ?', (tid,))}
        now_hidden = {r[0] for r in con.execute(
            'SELECT league_id FROM v_league_teams WHERE team_id = ? AND hidden = 1', (tid,))}
        want_hidden = {lid for lid in body.hidden_league_ids if lid in wanted}
        changed = (current ^ set(wanted)) | (now_hidden ^ want_hidden)
        lists = {lid: [r[0] for r in con.execute('SELECT team_id FROM v_league_teams WHERE league_id = ? ORDER BY ord',
                                                 (lid,))] for lid in changed}
        hidden_in = {lid: {r[0] for r in con.execute(
            'SELECT team_id FROM v_league_teams WHERE league_id = ? AND hidden = 1', (lid,))} for lid in changed}
        game = {lid: [r[0] for r in con.execute('SELECT team_id FROM league_teams WHERE league_id = ?', (lid,))]
                for lid in changed}
        links = queries.league_link_count(con) + len(set(wanted) - current) - len(current - set(wanted))
        if links > fifa14.MAX_LEAGUE_LINKS:
            raise ApiError(409, 'limit_league_links', str(fifa14.MAX_LEAGUE_LINKS))
    for lid, ids in lists.items():
        team_ids = [*ids, tid] if lid in wanted else [x for x in ids if x != tid]
        hidden = (hidden_in[lid] - {tid}) | ({tid} if lid in want_hidden else set())
        follows_game = not hidden and not project().is_created('league', lid) and sorted(team_ids) == sorted(game[lid])
        project().set_members(lid, None if follows_game else team_ids, hidden)
    with db() as con:
        return _team(con, tid)


@app.get('/api/limits')
def limits():
    with db() as con:
        return {'countries_free': sum(1 for i in range(1, fifa14.MAX_NATION_ID + 1)
                                      if not con.execute('SELECT 1 FROM v_nations WHERE id = ?', (i,)).fetchone()),
                'league_links': queries.league_link_count(con), 'max_league_links': fifa14.MAX_LEAGUE_LINKS,
                'max_squad': fifa14.MAX_SQUAD}


# ---- pictures (cached on disk per game) ------------------------------------------------------------------------------

IMAGE_HEADERS = {'Cache-Control': 'max-age=86400'}


def _picture(kind: str, oid: int, path: Optional[str], size: Optional[int], decode=images.decode_dds):
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    size = min(max(size, 16), 512) if size else None
    cache = os.path.join(settings.CACHE_DIR, 'images', game.token, f'{kind}_{oid}_{size or 0}.png')
    if os.path.isfile(cache):
        return FileResponse(cache, media_type='image/png', headers=IMAGE_HEADERS)
    data = game.files().read(path) if path else None
    if data is None:
        raise ApiError(404, 'not_found')
    try:
        img = decode(data)
        if size:
            img = images.thumbnail(img, size)
        png = images.png(img)
    except images.UNREADABLE as e:
        raise ApiError(422, 'unreadable_file', str(e))
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    with open(cache, 'wb') as f:
        f.write(png)
    return Response(png, media_type='image/png', headers=IMAGE_HEADERS)


@app.get('/api/image/crest/{tid}')
def crest_image(tid: int, size: Optional[int] = None, game_only: bool = False, plain: Optional[bool] = None):
    """The team's crest: the user's picture, else the game's file (a created team: the one of the team it copies, or
    the plain crest with its short name). `game_only` skips the user's picture; `plain` = a copied team's choice not
    saved yet (true: the plain crest instead of the copied one)."""
    own = None if game_only else project().picture('team', tid, 'crest')
    if own:
        return _png_response(images.fit(images.decode_png(own[0]), (256, 256)), size)
    source = project().team_source(tid)
    if source and project().is_created('team', tid):
        template, copy = source
        if plain is None:
            plain = project().fields('team', tid).get('plain_crest') == 1
        if copy and not plain:
            return _picture('crest', template, fifa14.CREST.format(template), size)
        with db() as con:
            team = _team(con, tid)
        names = builder.with_derived_names('team', team['saved_names'])
        c1 = team['saved'].get('teamcolor1') or team['values'].get('teamcolor1') or [128, 128, 128]
        c2 = team['saved'].get('teamcolor2') or team['values'].get('teamcolor2') or [255, 255, 255]
        return _png_response(teamkits.plain_crest(builder._shown_name(names, 'abbr3'), c1, c2), size)  # noqa: SLF001
    return _picture('crest', tid, fifa14.CREST.format(tid), size)


@app.get('/api/image/stadium/{sid}/{variant}')
def stadium_image(sid: int, variant: int, size: Optional[int] = None):
    """A menu picture of the stadium: the user's picture of the variant, else the game's (an Apt archive, cut to what
    the screen draws; a created stadium: its folder's or the one of the stadium it starts from)."""
    own = stadium_routes.own_image(sid, variant, size)  # the user's picture of this variant (any stadium)
    if own is not None:
        return own
    if project().is_created('stadium', sid) or stadium_files.has_own_files(project(), sid):
        return stadium_routes.created_image(sid, variant, size)
    with db() as con:
        path = queries.stadium_picture_path(con, sid, variant)
    return _picture(f'stadium{variant}', sid, path, size, decode=images.apt_picture)


_stadium_models: dict = {}  # the last stadiums built in 3D ({(game token, id, time of day): GLB}); big, so few
STADIUM_MODELS_KEPT = 3


@app.get('/api/preview/stadium/{sid}.glb')
def preview_stadium(sid: int, tod: int = 1):
    """The stadium in 3D (stadium3d.glb); tod 1 = day textures, 3 = night."""
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    if tod not in stadium3d.TIMES:
        raise ApiError(404, 'not_found')
    files = game.files()
    key = (game.token, sid, tod)
    if project().is_created('stadium', sid) or stadium_files.has_own_files(project(), sid):
        # a created stadium: its own scene, else the one it starts from; a game stadium: the folder the user gave it
        files = stadium_files.CreatedStadiumFiles(files, project(), sid)
        key = (*key, project().stadium_source(sid), project().stadium_scene_digest(sid))
    if key not in _stadium_models:
        try:
            data = stadium3d.glb(files, sid, tod)
        except stadium3d.StadiumError as e:
            raise ApiError(404, 'not_found', str(e))
        while len(_stadium_models) >= STADIUM_MODELS_KEPT:
            _stadium_models.pop(next(iter(_stadium_models)))
        _stadium_models[key] = data
    return Response(_stadium_models[key], media_type='model/gltf-binary', headers={'Cache-Control': 'no-cache'})


@app.get('/api/image/flag/{cid}')
def flag_image(cid: int, size: Optional[int] = None, game_only: bool = False):
    """The flag of a country: its own picture drawn as the game will show it, else the game's file (a created country
    without a picture shows the flag it copies: see the list's flag_id). `game_only` skips the own picture."""
    own = None if game_only else project().picture('country', cid, 'flag')
    if own:
        if game.state != 'ready':
            raise ApiError(409, 'game_not_ready')
        try:
            img = flags.preview(game.files(), own[0])
        except flags.FlagError as e:
            raise ApiError(422, 'unreadable_file', str(e))
        if size:
            img = images.thumbnail(img, min(max(size, 16), 512))
        return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})
    return _picture('flag', cid, fifa14.FLAG_PICTURE.format(cid), size)


class PictureBody(BaseModel):
    data: str  # the picture's file, base64


@app.post('/api/flag-preview')
def flag_preview(body: PictureBody, size: Optional[int] = None):
    """A chosen picture drawn as the game will show the flag, without saving it (the page saves it with Save)."""
    import base64
    import binascii
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    try:
        img = flags.preview(game.files(), flags.normalize_picture(base64.b64decode(body.data, validate=True)))
    except (flags.FlagError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    if size:
        img = images.thumbnail(img, min(max(size, 16), 512))
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.post('/api/league-logo-preview')
def league_logo_preview(body: PictureBody, size: Optional[int] = None, slot: str = 'logo'):
    """A chosen picture as it goes to one of the league's pictures (f14mod.leaguepictures: as uploaded, fitted whole),
    without saving it (the page saves it with Save)."""
    if slot not in leaguepictures.SLOTS:
        raise ApiError(400, 'bad_slot', slot)
    import base64
    import binascii
    try:
        png = images.normalize_picture(base64.b64decode(body.data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    img = images.place(images.decode_png(png), leaguepictures.size(slot))
    if size:
        img = images.thumbnail(img, min(max(size, 16), 512))
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-store'})


@app.put('/api/countries/{cid}/flag')
def upload_flag(cid: int, body: PictureBody):
    import base64
    import binascii
    with db() as con:
        if queries.country(con, lang(), cid) is None:
            raise ApiError(404, 'not_found')
    try:
        png = flags.normalize_picture(base64.b64decode(body.data, validate=True))
    except (flags.FlagError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    project().set_picture('country', cid, 'flag', png)
    with db() as con:
        return queries.country(con, lang(), cid)


@app.delete('/api/countries/{cid}/flag')
def remove_flag(cid: int):
    project().set_picture('country', cid, 'flag', None)
    with db() as con:
        out = queries.country(con, lang(), cid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


@app.get('/api/image/league/{lid}')
def league_image(lid: int, size: Optional[int] = None, game_only: bool = False, slot: str = 'logo'):
    """One of the league's pictures (`slot`, f14mod.leaguepictures; the logo by default) as it goes to the game: made
    from the user's pictures, else a created league's plain tile, else the game's file. `game_only` skips the user's
    pictures."""
    if slot not in leaguepictures.SLOTS:
        raise ApiError(400, 'bad_slot', slot)
    if not game_only:
        p = project()
        img = leaguepictures.picture(slot, leaguepictures.own_pictures(p, lid))
        if img is None and p.is_created('league', lid):
            img = images.decode_dds(images.league_picture(leaguepictures.size(slot), leaguepictures.is_dark(slot),
                                                          builder.league_tile_text(p, lid)))
        if img is not None:
            if size:
                img = images.thumbnail(img, min(max(size, 16), 512))
            return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})
    return _picture(f'league_{slot}', lid, fifa14.LEAGUE_PICTURE_SLOTS[slot].format(lid), size)


@app.put('/api/leagues/{lid}/pictures/{slot}')
def upload_league_picture(lid: int, slot: str, body: PictureBody):
    """One of the league's own pictures (f14mod.leaguepictures): it goes to the game as uploaded; the ones the league
    has no picture for are made from the others."""
    import base64
    import binascii
    if slot not in leaguepictures.SLOTS:
        raise ApiError(400, 'bad_slot', slot)
    with db() as con:
        if queries.league(con, lang(), lid) is None:
            raise ApiError(404, 'not_found')
    try:
        png = images.normalize_picture(base64.b64decode(body.data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))
    project().set_picture('league', lid, slot, png)
    with db() as con:
        return _league_detail(con, lang(), lid)


@app.delete('/api/leagues/{lid}/pictures/{slot}')
def remove_league_picture(lid: int, slot: str):
    if slot not in leaguepictures.SLOTS:
        raise ApiError(400, 'bad_slot', slot)
    project().set_picture('league', lid, slot, None)
    with db() as con:
        out = _league_detail(con, lang(), lid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


@app.put('/api/leagues/{lid}/logo')
def upload_league_logo(lid: int, body: PictureBody):
    """The league's logo (upload_league_picture of 'logo')."""
    return upload_league_picture(lid, 'logo', body)


@app.delete('/api/leagues/{lid}/logo')
def remove_league_logo(lid: int):
    return remove_league_picture(lid, 'logo')


class HiddenBody(BaseModel):
    # the Hide button (same rule as the Street Studio): a created entity hidden is out of the patch, an original one
    # is hidden in the game by the project
    hidden: bool


def _set_hidden(kind: str, oid: int, body: HiddenBody):
    with db() as con:
        if DETAILS[kind](con, lang(), oid) is None:
            raise ApiError(404, 'not_found')
    project().set_hidden(kind, oid, body.hidden)
    with db() as con:
        return DETAILS[kind](con, lang(), oid)


@app.put('/api/leagues/{lid}/hidden')
def set_league_hidden(lid: int, body: HiddenBody):
    """Hide: a created league is left out of the patch; a league of the game is hidden in it (country 0)."""
    return _set_hidden('league', lid, body)


@app.put('/api/countries/{cid}/hidden')
def set_country_hidden(cid: int, body: HiddenBody):
    """Hide: a created country is left out of the patch; a country of the game is hidden in it (its leagues leave
    it; a league with no other country is hidden)."""
    return _set_hidden('country', cid, body)


@app.put('/api/teams/{tid}/hidden')
def set_team_hidden(tid: int, body: HiddenBody):
    """Hide: a team of the game is hidden in it (linked only to a hidden league)."""
    return _set_hidden('team', tid, body)


# ---- teams: create, delete, squad, crest, kits (test TN1) -------------------------------------------------------

class CreateTeamBody(BaseModel):
    names: dict[str, dict[str, str]] = {}
    fields: dict = {}  # values to start with (a team made from scratch starts blank)
    template: Optional[int] = None  # the team it starts from (its values; its crest and kits too when `copy`);
    #                                 None = from scratch: blank, out of the patch until complete
    copy: bool = False  # a copy of `template`: its crest, kits, formation (and squad with `copy_squad`)
    copy_squad: bool = False
    league_ids: list[int] = []


def _team(con, tid: int) -> dict:
    out = _team_detail(con, lang(), tid)
    if out is None:
        raise ApiError(404, 'not_found')
    return out


def _crowd_game_id(tid: int, team: dict) -> int | None:
    """The team whose crowd files of the game this one shows: its own (a game team), its model's (a copy), else
    None (made from scratch or imported: drawn flags, the game's generic banner)."""
    if not team.get('is_new'):
        return tid
    source = project().team_source(tid)
    return source[0] if source and source[1] else None


def _crowd_info(tid: int, team: dict) -> dict:
    """The team's crowd (f14mod.crowd): the user's pictures {slot: saved at}, whether the game files give it flags
    and a banner, and whether its flags are drawn from its crest and colors."""
    files = game.files() if game.state == 'ready' else None
    game_id = _crowd_game_id(tid, team)
    has = lambda path: bool(files is not None and game_id is not None and files.exists(path.format(game_id)))  # noqa: E731
    return {'own': project().picture_dates('team', tid, crowd.SLOTS), 'game_flags': has(crowd.FLAG),
            'game_banner': has(crowd.BANNER), 'drawn': game_id is None}


def _chants_info(tid: int) -> dict:
    """The team's crowd chants (f14mod.chants) and whether this machine can play them (f14api.chant_preview)."""
    items = [{'id': c['id'], 'name': c['name'], 'sample_id': c['sample_id'],
              'groups': chants.groups_of(c['meta']),
              'size': c['size'], 'updated_at': c['updated_at']} for c in project().team_chants(tid)]
    return {'items': items, 'playable': chant_preview.decoder() is not None}


class CrowdPictureBody(BaseModel):
    data: Optional[str] = None  # base64 picture; null = remove the user's


@app.put('/api/teams/{tid}/crowd/{slot}')
def set_team_crowd_picture(tid: int, slot: str, body: CrowdPictureBody):
    """One of the crowd's pictures of the team (f14mod.crowd.SLOTS): the user's, or (null) back to the game's / the
    drawn one."""
    if slot not in crowd.SLOTS:
        raise ApiError(404, 'not_found')
    with db() as con:
        _team(con, tid)
    project().set_picture('team', tid, slot, _png_of(body.data) if body.data else None)
    with db() as con:
        return _team(con, tid)


@app.get('/api/image/crowd/{tid}/{slot}')
def crowd_image(tid: int, slot: str, size: Optional[int] = None, game_only: bool = False,
                c1: Optional[str] = None, c2: Optional[str] = None):
    """A crowd picture of the team (f14mod.crowd.SLOTS): the user's, else the game's file (its own or its model's),
    else a drawn flag (c1 / c2 = colors not saved yet, hex RRGGBB). `game_only` skips the user's picture."""
    if slot not in crowd.SLOTS:
        raise ApiError(404, 'not_found')
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    own = None if game_only else project().picture('team', tid, slot)
    if own:
        return _png_response(images.decode_png(own[0]), size)
    with db() as con:
        team = _team(con, tid)
    game_id = _crowd_game_id(tid, team)
    files = game.files()
    if slot == crowd.BANNER_SLOT:
        found = crowd.textures(files.read(crowd.BANNER.format(game_id))) if game_id is not None else []
        if not found:
            raise ApiError(404, 'not_found')
        return _png_response(found[0], size)
    index = crowd.FLAG_SLOTS.index(slot)
    if game_id is not None:
        found = crowd.textures(files.read(crowd.FLAG.format(game_id)))
        if index >= len(found):
            raise ApiError(404, 'not_found')
        return _png_response(found[index], size)
    saved = team['saved']
    color1 = _hex(c1, saved.get('teamcolor1') or team['values'].get('teamcolor1') or [128, 128, 128])
    color2 = _hex(c2, saved.get('teamcolor2') or team['values'].get('teamcolor2') or [255, 255, 255])
    return _png_response(crowd.draw_flag(index, _crest_picture(tid, team), color1, color2), size)


def _crest_picture(tid: int, team: dict):
    """The crest a drawn flag of a team made from scratch or imported shows: the user's, else its plain crest."""
    own = project().picture('team', tid, 'crest')
    if own:
        return images.decode_png(own[0])
    names = builder.with_derived_names('team', team['saved_names'])
    c1 = team['saved'].get('teamcolor1') or team['values'].get('teamcolor1') or [128, 128, 128]
    c2 = team['saved'].get('teamcolor2') or team['values'].get('teamcolor2') or [255, 255, 255]
    return teamkits.plain_crest(builder._shown_name(names, 'abbr3'), c1, c2)  # noqa: SLF001


@app.post('/api/teams')
def create_team(body: CreateTeamBody):
    """A new team: made from scratch (blank like a stadium from scratch: the fields of fields.TEAM_REQUIRED, its
    stadium and squad empty, the tactics neutral; a plain crest with its short name and generic kits; it stays out of
    the patch until it has them all) or a copy of a team of the game (its values, crest, kits and formation; its squad
    when asked)."""
    _required_name('team', body.names)
    template = body.template
    if template is None and body.copy:
        raise ApiError(400, 'unknown_team', 'None')
    with db() as con:
        if template is not None and not con.execute('SELECT 1 FROM teams WHERE id = ?', (template,)).fetchone():
            raise ApiError(400, 'unknown_team', str(template))
        for lid in body.league_ids:
            if queries.league(con, lang(), lid) is None:
                raise ApiError(400, 'unknown_league', str(lid))
        tid = queries.free_team_id(con)
        if tid is None:
            raise ApiError(409, 'team_no_free_id')
        names = _clean_names('team', body.names, {}, set(queries.languages(con)))
        values = {} if template is None else fields.original_values('team', json.loads(
            con.execute('SELECT raw FROM teams WHERE id = ?', (template,)).fetchone()[0]))
        kept = _clean_fields(con, 'team', tid, body.fields, {'values': values, 'roster': []})
        # a copy also goes into the leagues of the team it copies; in a game league that already has as many teams
        # as in the game it is listed but left out of the patch there (the user decides)
        copied = [r[0] for r in con.execute(
            'SELECT league_id FROM v_league_teams WHERE team_id = ? AND hidden = 0 ORDER BY league_id',
            (template,))] if body.copy else []
        leagues = list(dict.fromkeys([*body.league_ids, *copied]))
        members = {lid: [r[0] for r in con.execute(
            'SELECT team_id FROM v_league_teams WHERE league_id = ? ORDER BY ord, team_id', (lid,))]
            for lid in leagues}
        full = set()
        for lid in copied:
            if lid in body.league_ids:
                continue
            game_count = con.execute('SELECT COUNT(*) FROM league_teams WHERE league_id = ?', (lid,)).fetchone()[0]
            shown = con.execute('SELECT COUNT(*) FROM v_league_teams WHERE league_id = ? AND hidden = 0',
                                (lid,)).fetchone()[0]
            if game_count and shown >= game_count:
                full.add(lid)
    project().create('team', tid, names, kept)
    project().set_team_source(tid, template, body.copy)
    if not (body.copy and body.copy_squad):
        project().set_roster(tid, [])
    for lid, team_ids in members.items():
        hidden = None
        if lid in full:  # the teams already out of the patch there, and the copy
            hidden = project().all_hidden_members().get(lid, set()) | {tid}
        project().set_members(lid, team_ids + [tid], hidden=hidden)
    with db() as con:
        return _team(con, tid)


@app.delete('/api/teams/{tid}')
def delete_team(tid: int):
    if not project().is_created('team', tid):
        raise ApiError(400, 'not_created')
    project().delete('team', tid)
    return {'deleted': tid}


class RosterRow(BaseModel):
    player: int
    jersey: Optional[int] = None
    slot: int = 29  # 0-27 = starter in that position, 28 = bench, 29 = out of the squad
    hidden: bool = False  # out of the patch in this team only (kept in the squad on the screen)


class RosterBody(BaseModel):
    rows: Optional[list[RosterRow]] = None  # None = the game's squad again


@app.put('/api/teams/{tid}/roster')
def save_team_roster(tid: int, body: RosterBody):
    """The whole squad of a team, in order (a player can be in several teams); more than the game shows (41) stay
    out of the patch."""
    rows = None
    with db() as con:
        _team(con, tid)
        if body.rows is not None:
            seen = set()
            for r in body.rows:
                if r.player in seen:
                    raise ApiError(400, 'duplicate_player', str(r.player))
                seen.add(r.player)
                if not 0 <= r.slot <= 29 or (r.jersey is not None and not 1 <= r.jersey <= 99):
                    raise ApiError(400, 'field_out_of_range', str(r.player))
                if not con.execute('SELECT 1 FROM v_players WHERE id = ?', (r.player,)).fetchone():
                    raise ApiError(400, 'unknown_player', str(r.player))
            rows = [r.model_dump() for r in body.rows]
    if rows is None and project().is_created('team', tid):
        rows = []  # a created team has no game squad to go back to
    project().set_roster(tid, rows)
    with db() as con:
        return _team(con, tid)


def _png_of(data: str) -> bytes:
    import base64
    import binascii
    try:
        return images.normalize_picture(base64.b64decode(data, validate=True))
    except (images.PictureError, binascii.Error) as e:
        raise ApiError(400, 'bad_picture', str(e))


@app.put('/api/teams/{tid}/crest')
def upload_team_crest(tid: int, body: PictureBody):
    """The team's crest picture: the patch draws every crest size from it."""
    with db() as con:
        _team(con, tid)
    project().set_picture('team', tid, 'crest', _png_of(body.data))
    with db() as con:
        return _team(con, tid)


@app.delete('/api/teams/{tid}/crest')
def remove_team_crest(tid: int):
    project().set_picture('team', tid, 'crest', None)
    with db() as con:
        return _team(con, tid)


class KitBody(BaseModel):
    config: Optional[dict] = None  # None = the game's kit (or the team it copies) again
    pictures: dict[str, Optional[str]] = {}  # jersey / shorts / mini / crest: base64 to set, null to remove, absent = kept


KIT_PARTS = ('jersey', 'shorts', 'mini', 'crest')


def _check_kit(con, config: dict) -> dict:
    source = config.get('source')
    out: dict = {'source': source}
    if source == 'game':
        team, kind = int(config.get('team', 0)), int(config.get('kind', 0))
        if not con.execute('SELECT 1 FROM team_kits WHERE team_id = ? AND kind = ?', (team, kind)).fetchone():
            raise ApiError(400, 'unknown_kit', f'{team}:{kind}')
        out.update(team=team, kind=kind)
    elif source == 'generic':
        model = int(config.get('model', 0))
        if model not in queries.kit_models(con):
            raise ApiError(400, 'unknown_kit', str(model))
        colors = config.get('colors') or []
        if len(colors) != 2 or any(len(c) != 3 or any(not 0 <= int(v) <= 255 for v in c) for c in colors):
            raise ApiError(400, 'field_bad_value', 'colors')
        out.update(model=model, colors=[[int(v) for v in c] for c in colors])
    elif source not in ('upload', 'keep'):
        raise ApiError(400, 'field_bad_value', 'source')
    if config.get('collar') is not None:
        collar = int(config['collar'])
        if collar not in teamkits.COLLARS:
            raise ApiError(400, 'field_out_of_range', 'collar')
        out['collar'] = collar
    if config.get('print'):
        out['print'] = _check_print(con, config['print'])
    if source == 'upload' and config.get('crest'):  # the game draws the crest (else it is painted on the pictures)
        out['crest'] = True
    if source == 'upload' and config.get('positions') is not None:  # an imported kit: where its print goes
        positions = teamkits.positions_of(config['positions'])
        if positions is None:
            raise ApiError(400, 'field_bad_value', 'positions')
        out['positions'] = positions
    return out


def _check_print(con, values: dict) -> dict:
    """Name and numbers of a kit (f14mod.teamkits.PRINT), checked against what the game has."""
    fonts = _kit_fonts(con)
    name_fonts = {f['id'] for f in fonts['name']}
    out: dict = {}
    for key, value in values.items():
        if value is None:
            continue
        if key not in teamkits.PRINT:
            raise ApiError(400, 'field_unknown_field', key)
        if key in teamkits.BOOL_PRINT:
            out[key] = bool(value)
        elif key == 'name_color':
            if len(value) != 3 or any(not 0 <= int(v) <= 255 for v in value):
                raise ApiError(400, 'field_bad_value', key)
            out[key] = [int(v) for v in value]
        else:
            v = int(value)
            ok = {'number_color': 0 <= v <= 19, 'shorts_number_color': 0 <= v <= 19, 'name_layout': v in (0, 1),
                  'name_font': v in name_fonts, 'number_font': v in fonts['number'],
                  'shorts_number_font': v in fonts['number']}[key]
            if not ok:
                raise ApiError(400, 'field_out_of_range', key)
            out[key] = v
    return out


@app.put('/api/teams/{tid}/kits/{kind}')
def save_team_kit(tid: int, kind: int, body: KitBody):
    """One kit of a team: a kit of the game, the user's pictures (FIFA 14-16 layout) or a generic kit (one of the
    game's mask kits painted with two colors)."""
    if kind not in queries.KIT_KINDS:
        raise ApiError(404, 'not_found')
    with db() as con:
        _team(con, tid)
        config = _check_kit(con, body.config) if body.config is not None else None
    for part, data in body.pictures.items():
        if part not in KIT_PARTS:
            raise ApiError(400, 'bad_request', part)
        project().set_picture('team', tid, f'kit{kind}_{part}', _png_of(data) if data else None)
    if config is None:
        for part in KIT_PARTS:
            project().set_picture('team', tid, f'kit{kind}_{part}', None)
    project().set_kit(tid, kind, config)
    with db() as con:
        return _team(con, tid)


@app.get('/api/kit-fonts')
def kit_fonts():
    with db() as con:
        return _kit_fonts(con)


def _kit_fonts(con) -> dict:
    """The kit fonts a kit may show: the game's (queries.kit_fonts) and the project's that have their files
    (f14mod.fontitems). name: [{id, name, is_new}]; number: {font: [color codes]}; number_names: {font: name} the user
    (or an import) gave; number_new: the project's own; inks: {font: {color code: [r, g, b]}} = the color the digits of each file really
    show; missing: {font: {color code: [digits]}} = the digits the game does not find in a file; stamp: changes with the
    project's font files (the pictures' address)."""
    out = queries.kit_fonts(con)
    p = project()
    for f in out['name']:
        f['is_new'] = False
    own = p.equipment_names(fontitems.NAME)
    saved = p.all_fields(fontitems.NAME)
    shown = {f['id']: f for f in out['name']}
    for font in p.created(fontitems.NAME):
        if own.get(font):
            out['name'].append({'id': font, 'name': saved.get(font, {}).get('name'), 'is_new': True})
    for font, values in saved.items():
        if font in shown and values.get('name'):  # one of the game's the user named
            shown[font]['name'] = values['name']
    out['stamp'] = int(p.font_stamp()[:8], 16)
    numbers = p.all_fields(fontitems.NUMBER)
    out['number_names'] = {i: v['name'] for i, v in numbers.items() if v.get('name')}
    out['number_new'] = p.created(fontitems.NUMBER)
    out['inks'], out['missing'] = ({font: dict(colors) for font, colors in found.items()}
                                   for found in number_files())
    paths = p.equipment_paths(fontitems.NUMBER)
    for font, names in p.equipment_names(fontitems.NUMBER).items():
        out['number'][font] = sorted(set(out['number'].get(font, [])) | {int(n) for n in names})
        for name, dig in names.items():
            found = own_ink(font, name, dig, paths)
            if found:
                out['inks'].setdefault(font, {})[int(name)] = found
            lost = own_missing(font, name, dig, paths)
            if lost or int(name) in out['missing'].get(font, {}):  # the project's file takes the place of the game's
                out['missing'].setdefault(font, {})[int(name)] = lost
    return out


SAME_COLOR = 60  # under it, the eye takes two colors for the same one


def _apart(a: list[int], b: list[int]) -> float:
    """How different two colors look ("redmean": close enough to the eye to tell which of a few is the closest)."""
    r = (a[0] + b[0]) / 2
    dr, dg, db_ = a[0] - b[0], a[1] - b[1], a[2] - b[2]
    return ((2 + r / 256) * dr * dr + 4 * dg * dg + (2 + (255 - r) / 256) * db_ * db_) ** 0.5


@app.get('/api/picker/kit-fonts')
def pick_kit_fonts(kind: str = fontitems.NUMBER, q: str = '', font: Optional[int] = None, color: Optional[int] = None,
                   page: int = 1, size: int = queries.DEFAULT_PAGE_SIZE):
    """The kit font picker, a page at a time: the project's fonts, then the game's, by name or ID. A number font keeps
    the kit's color (`font` and `color`: what the kit shows now): each line says its color code closest to it
    (`near`), and the ones that have the same color come first."""
    if kind not in (fontitems.NUMBER, fontitems.NAME):
        raise ApiError(400, 'bad_request', 'kind')
    with db() as con:
        fonts = _kit_fonts(con)
    number = kind == fontitems.NUMBER
    if number:
        known = [{'id': int(i), 'name': fonts['number_names'].get(int(i)), 'is_new': int(i) in fonts['number_new']}
                 for i in fonts['number']]
    else:
        known = list(fonts['name'])
    ink = None
    if number and font is not None and color is not None:
        ink = fonts['inks'].get(font, {}).get(color) or next(
            (c['rgb'] for c in fonts.get('colors', []) if c['id'] == color), None)

    def near(fid: int) -> Optional[dict]:
        best = None
        for c in fonts['number'].get(fid, []):
            rgb = fonts['inks'].get(fid, {}).get(c)
            far = _apart(rgb, ink) if rgb and ink else 0 if c == color else 1000
            if best is None or far < best['far']:
                best = {'color': c, 'far': far, 'rgb': rgb}
        return best

    wanted = paging.words(q)
    items = [{**f, 'near': near(f['id']) if number else None} for f in known if paging.found(wanted, f['name'], f['id'])]
    items.sort(key=lambda f: (not f['is_new'], (f['near'] or {}).get('far', 0) > SAME_COLOR, f['id']))
    return {**paging.page_of(items, page, size), 'stamp': fonts['stamp']}


def number_files() -> tuple[dict, dict]:
    """queries.number_files, read once per game."""
    files = game.files()
    cache = getattr(game, '_number_files', None)
    if cache is None or cache[0] is not files:
        with db() as con:
            cache = game._number_files = (files, queries.number_files(con))  # noqa: SLF001
    return cache[1]


def own_ink(font: int, name: str, dig: str, paths: dict[tuple[int, str], str]) -> Optional[list[int]]:
    """The color a number file of the project shows (read once per content). paths: Project.equipment_paths."""
    return fontitems.ink(lambda: _number_file(font, name, paths), dig)


def _number_file(font: int, name: str, paths: dict[tuple[int, str], str]) -> Optional[bytes]:
    return project().file_bytes(paths[font, name]) if (font, name) in paths else None


def own_missing(font: int, name: str, dig: str, paths: dict[tuple[int, str], str]) -> list[int]:
    """The digits the game does not find in a number file of the project. paths: Project.equipment_paths."""
    return fontitems.missing(lambda: _number_file(font, name, paths), dig)


@app.get('/api/kit-models')
def kit_models():
    with db() as con:
        return {'models': queries.kit_models(con)}


def _hex(value: Optional[str], default) -> list[int]:
    try:
        return [int(value[i:i + 2], 16) for i in (0, 2, 4)] if value and len(value) == 6 else list(default)
    except ValueError:
        return list(default)


def _png_response(img, size: Optional[int], cache: str = 'no-cache'):
    if size:
        img = images.thumbnail(img, min(max(size, 16), 1024))
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': cache})


@app.get('/api/image/kitmodel/{model}')
def kit_model_image(model: int, c1: Optional[str] = None, c2: Optional[str] = None, part: str = 'mini',
                    size: Optional[int] = None):
    """A generic mask kit painted with two colors (hex RRGGBB): its minikit, or the jersey/shorts texture."""
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    files = game.files()
    config = {'source': 'generic', 'model': model, 'colors': [_hex(c1, (255, 255, 255)), _hex(c2, (30, 30, 30))]}
    if part in ('jersey', 'shorts'):
        data = files.read(teamkits.KIT_FILE.format(model, 0))
        if data is None:
            raise ApiError(404, 'not_found')
        img = teamkits.paint_mask(teamkits.textures(data)[part], *config['colors'])
    else:
        img = images.decode_dds(teamkits.minikit(files, config, 0, teamkits.MODEL_TEAM, None))
    return _png_response(img, size, IMAGE_HEADERS['Cache-Control'])


def _saved_kit_config(team: dict, tid: int, kind: int) -> dict:
    """The kit as the patch makes it (the user's config, else the team's default); 404 when the team has none."""
    kit = next((k for k in team['kits'] if k['kind'] == kind), None)
    if kit is None:
        raise ApiError(404, 'not_found')
    template = team['template'] or tid
    config = kit['config']
    if config is None and kit['default'] == 'generic':
        color = lambda n, default: team['saved'].get(f'teamcolor{n}') or team['values'].get(f'teamcolor{n}') or default  # noqa: E731
        c1, c2 = color(1, [200, 200, 200]), color(2, [255, 255, 255])
        defaults = {0: {'source': 'generic', 'model': teamkits.DEFAULT_MASKS[0], 'colors': [c1, c2]},
                    1: {'source': 'generic', 'model': teamkits.DEFAULT_MASKS[1], 'colors': [c2, c1]},
                    2: {'source': 'game', 'team': teamkits.GENERIC_GOALKEEPER, 'kind': 2}}
        config = defaults[kind]
    elif config is None and kit['default'] == 'game':
        config = {'source': 'game', 'team': template if team['copied'] else tid, 'kind': kind}
    if config is None:
        raise ApiError(404, 'not_found')
    return config


def _team_crest(team: dict, tid: int, pending=None):
    """The crest the patch puts on a generic kit (same rule as the builder): the user's picture, a plain crest for a
    team made from scratch, else the game's crest of the team (or of its model). pending = a crest chosen on the page
    and not saved yet (a picture, or 'remove')."""
    if pending is not None and pending != 'remove':
        return pending
    found = project().picture('team', tid, 'crest') if pending is None else None
    if found:
        return images.decode_png(found[0])
    if team['is_new'] and (not team['copied'] or team['saved'].get('plain_crest') == 1):
        color = lambda n, default: team['saved'].get(f'teamcolor{n}') or team['values'].get(f'teamcolor{n}') or default  # noqa: E731
        return teamkits.plain_crest(team.get('abbr3') or '', color(1, [200, 200, 200]), color(2, [255, 255, 255]))
    data = game.files().read(teamkits.CREST_FILE.format('crest', team['template'] or tid))
    try:
        return images.decode_dds(data) if data is not None else None
    except images.UNREADABLE:
        return None


@app.get('/api/image/kit/{tid}/{kind}')
def team_kit_image(tid: int, kind: int, part: str = 'mini', size: Optional[int] = None):
    """A kit of a team as the patch makes it: the minikit (`part=mini`) or the jersey/shorts texture."""
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    with db() as con:
        team = _team(con, tid)
    files, p = game.files(), project()
    template = team['template'] or tid
    config = _saved_kit_config(team, tid, kind)
    pics = {}
    for name in KIT_PARTS:
        found = p.picture('team', tid, f'kit{kind}_{name}')
        if found:
            pics[name] = images.decode_png(found[0])
    try:
        if part == 'mini':
            tint = config if config.get('colors') or 'jersey' not in pics else \
                {**config, 'colors': [list(pics['jersey'].convert('RGB').resize((1, 1)).getpixel((0, 0)))]}
            img = images.decode_dds(teamkits.minikit(files, tint, kind, template, pics.get('mini')))
        elif config['source'] == 'upload':
            img = pics.get(part if part in ('jersey', 'shorts', 'crest') else 'jersey')
            if img is None:
                raise ApiError(404, 'not_found')
        elif config['source'] == 'generic':
            data = files.read(teamkits.KIT_FILE.format(config['model'], 0))
            img = teamkits.paint_mask(teamkits.textures(data)['jersey' if part != 'shorts' else 'shorts'],
                                      *config['colors'])
        else:
            data = files.read(teamkits.KIT_FILE.format(config['team'], config.get('kind', kind)))
            img = teamkits.textures(data)['jersey' if part != 'shorts' else 'shorts']
    except (FileNotFoundError, KeyError, TypeError, images.UNREADABLE) as e:
        raise ApiError(404, 'not_found', str(e))
    return _png_response(img, size)


# ---- 3D preview of a kit: game meshes (GLB) and textures (PNG) of the player that wears it -------------------------

class KitPrintBody(BaseModel):
    part: str = 'jersey'
    config: Optional[dict] = None
    values: dict = {}
    number: Optional[int] = None
    name: Optional[str] = None
    crest: Optional[str] = None  # the crest chosen on the page and not saved yet: base64 picture, or 'remove'
    kit_crest: Optional[str] = None  # the same for an uploaded kit's own crest


@app.get('/api/preview/kit-print/{tid}/{kind}.png')
def preview_kit_print(tid: int, kind: int, part: str = 'jersey', config: Optional[str] = None,
                      values: Optional[str] = None, number: Optional[int] = None, name: Optional[str] = None):
    """What the game draws over a kit's jersey or shorts texture (crest, name, numbers) as a transparent picture with
    the same UVs. config = the kit's config still being edited (JSON; none = the saved one); values = its name and
    numbers (JSON, teamkits.PRINT keys); number/name = the player who wears it."""
    import json as json_lib
    try:
        cfg = json_lib.loads(config) if config else None
        shown = json_lib.loads(values) if values else {}
    except ValueError:
        raise ApiError(400, 'bad_request')
    return _kit_print(tid, kind, part, cfg, shown, number, name, None)


@app.post('/api/preview/kit-print/{tid}/{kind}.png')
def preview_kit_print_pending(tid: int, kind: int, body: KitPrintBody):
    """The same layer with a crest not saved yet (too big for a query)."""
    import base64
    import binascii

    def pending(value):
        if not value or value == 'remove':
            return value or None
        try:
            return images.decode_png(images.normalize_picture(base64.b64decode(value, validate=True)))
        except (binascii.Error, *images.UNREADABLE) as e:
            raise ApiError(400, 'bad_picture', str(e))
    return _kit_print(tid, kind, body.part, body.config, body.values, body.number, body.name, pending(body.crest),
                      pending(body.kit_crest))


def _kit_print(tid: int, kind: int, part: str, cfg, shown, number, name, crest, kit_crest=None):
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    if part not in ('jersey', 'shorts'):
        raise ApiError(404, 'not_found')
    with db() as con:
        team = _team(con, tid)
    if not isinstance(cfg, dict) or cfg.get('source') in (None, 'keep'):
        cfg = _saved_kit_config(team, tid, kind)
    if not isinstance(shown, dict):
        shown = {}
    files, template = fontitems.Overlay(game.files(), project()), team['template'] or tid  # + the project's fonts
    crest_picture = None  # the kit file's own crest_cm
    if cfg['source'] == 'game':
        data = files.read(teamkits.KIT_FILE.format(cfg.get('team'), cfg.get('kind', kind)))
    elif cfg['source'] == 'generic':
        data = files.read(teamkits.KIT_FILE.format(cfg.get('model'), 0))
        crest_picture = _team_crest(team, tid, crest) or teamkits.EMPTY
    else:  # upload: the model kit's table (or the imported kit's own); the crest is drawn only when the kit says so
        data = next((d for t, k in ((template, kind), (template, 0), (teamkits.MODEL_TEAM, kind),
                                    (teamkits.MODEL_TEAM, 0)) if (d := files.read(teamkits.KIT_FILE.format(t, k)))),
                    None)
        if data is not None and (positions := teamkits.positions_of(cfg.get('positions'))):
            d = bytearray(rx3.unpack(data))
            data = bytes(d) if rx3.set_positions(d, positions) else data
        if cfg.get('crest') is True and kit_crest is None:
            found = project().picture('team', tid, f'kit{kind}_crest')
            kit_crest = images.decode_png(found[0]) if found else None
        own = None if kit_crest == 'remove' else kit_crest
        crest_picture = teamkits.uploaded_crest(cfg, own, _team_crest(team, tid, crest)) or teamkits.EMPTY
    size = (1024, 1024) if part == 'jersey' else (1024, 512)
    try:
        img = kitprint.decal(files, data, part, size, shown, number=number, name=name, crest_picture=crest_picture)
    except (ValueError, KeyError, TypeError, images.UNREADABLE) as e:
        raise ApiError(404, 'not_found', str(e))
    return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})


# ---- patch: build, install, uninstall -------------------------------------------------------------------------------

def _start(kind: str, work):
    try:
        return jobs.start(kind, work)
    except RuntimeError:
        raise ApiError(409, 'busy')


NAME_SQL = {'team': f'SELECT {queries._team_name("full")} FROM v_teams t WHERE t.id = :id',  # noqa: SLF001
            'league': f'SELECT {queries._league_name()} FROM v_leagues l WHERE l.id = :id',  # noqa: SLF001
            'player': f'SELECT {queries._player_name()} FROM v_players pl WHERE pl.id = :id',  # noqa: SLF001
            'country': f'SELECT {queries._country_name()} FROM v_nations n WHERE n.id = :id'}  # noqa: SLF001


def _name_lookup():
    """(kind, id) -> the shown name, for the build's progress (its own connection: the build runs in a thread)."""
    path, project_path, shown = game.catalog_path, project().path, lang()
    lock, con = threading.Lock(), [None]

    def name_of(kind: str, oid: int):
        if kind not in NAME_SQL:
            return None
        with lock:
            try:
                if con[0] is None:
                    con[0] = queries.connect(path, project_path)
                row = con[0].execute(NAME_SQL[kind], {'lang': shown, 'id': oid}).fetchone()
            except Exception:  # noqa: BLE001 - only the progress text: the id is shown instead
                log.debug('name of %s %s not found', kind, oid, exc_info=True)
                return None
        return row[0] if row else None

    def close():
        if con[0] is not None:
            con[0].close()
    return name_of, close


class BuildBody(BaseModel):
    # the build actions the user picked in the build dialog, for this build only ('eyes:substitute': the items over
    # the patch's limit become the game's most used one; f14mod.patchlimits, f14api.limits)
    actions: list[str] = []


@app.post('/api/patch/build')
def build_patch(body: Optional[BuildBody] = None):
    """Starts the build (a job); GET /api/patch/progress says where it is, POST /api/patch/build/cancel stops it.
    Texts and pictures go to the build cache (f14mod.buildcache): building again only makes what changed.
    Items over a limit of the patch without the action for them: 409 patch_limit_over (nothing starts)."""
    global build_progress
    if game.state != 'ready':
        raise ApiError(409, 'game_not_ready')
    files, proj, cfg = game.files(), project(), settings.load()
    actions = patch_limits.check_actions(body.actions if body else ())
    with db() as con:
        fits, _ = patch_limits.fits(con, lang(), files, proj)
    over = [name for name, f in fits.items() if f.over and name + patch_limits.ACTION_SUFFIX not in actions]
    if over:
        raise ApiError(409, 'patch_limit_over', ', '.join(over))
    cache = buildcache.BuildCache(BUILD_CACHE_DIR)
    prog = {'running': True, 'steps': list(builder.BUILD_STEPS), 'step': None, 'done': 0, 'total': 0, 'message': '',
            'started_at': time.time(), 'finished_at': None, 'error': None, 'item': None, 'stopping': False,
            'cancelled': False, 'cache': {'reused': 0, 'made': 0}}

    def work(job_progress):
        name_of, close = _name_lookup()
        # changes saved during the build leave it "not up to date"; so does building with other settings
        built_from = patch_info.build_key(proj.path, cfg.build_variant())
        steps = builder.BUILD_STEPS

        def progress(step, done, total, kind=None, name=None, count=None):
            # item: what the step is doing or waits for (count: [done, total] of that part, e.g. the players' faces);
            # cache: entries reused / made so far
            item = {'kind': kind, 'name': name, **({'count': list(count)} if count else {})} if kind else None
            prog.update(step=step, done=done, total=total, item=item,
                        cache={'reused': cache.hits, 'made': cache.misses})
            share = done / total if total else 0
            job_progress(step, (steps.index(step) + min(1, share)) / len(steps))

        def log_line(line):  # the log only: the dialog shows the step and what it waits for
            log.info('build: %s', line)
        try:
            summary = builder.build(files, proj, settings.PATCH_DIR, progress,
                                    worker_count=workers.plan(cfg.build_cores, cfg.build_memory_percent),
                                    cache=cache, cancel=build_cancel, log=log_line, name_of=name_of,
                                    fits=fits, actions=actions, birthdate_years=cfg.birthdate_years())
            patch_info.write(settings.PATCH_DIR, built_from, summary.pop('hashes', None))
        except builder.BuildCancelled:
            prog['cancelled'] = True
            raise
        except Exception as e:
            prog['error'] = str(e)
            raise
        finally:
            close()
            prog.update(running=False, finished_at=time.time())
        status = patch_info.status(settings.PATCH_DIR, proj.path, cfg.build_variant())
        # for "N files, X new and Y reused from the cache, in T"
        return {**summary, 'cache_reused_files': summary['reused_files'], 'files': len(status.get('files', [])),
                'duration_s': round(prog['finished_at'] - prog['started_at'], 1)}

    build_cancel.clear()
    job = _start('build', work)
    build_progress = prog
    return job


@app.post('/api/patch/build/cancel')
def cancel_build():
    """Asks the running build to stop. It stops at its next check, after the languages being made end (they go to
    the build cache, like everything made before: building again starts from there)."""
    if not build_progress.get('running'):
        return {'stopping': False}
    build_cancel.set()
    build_progress['stopping'] = True
    return {'stopping': True}


@app.get('/api/patch/progress')
def get_build_progress():
    """Where the current (or last) build is: step (builder.BUILD_STEPS), done/total of that step, last message."""
    prog = dict(build_progress)
    if prog.get('started_at'):
        prog['elapsed'] = round((prog['finished_at'] or time.time()) - prog['started_at'], 1)
    return prog


INSTALL_STEPS = {'install': ('checking', 'restoring', 'copying', 'verifying'), 'uninstall': ('restoring', 'verifying')}


def _tracked_game_job(action: str, run):
    """Starts an install / uninstall job with its progress in install_progress (the dialog polls it): phase (one of
    INSTALL_STEPS[action]), files done/total of the phase and the current one, bytes copied of all."""
    global install_progress
    steps = INSTALL_STEPS[action]
    prog = {'running': True, 'action': action, 'phase': None, 'done': 0, 'total': 0, 'name': None, 'kept': 0,
            'bytes_done': 0, 'bytes_total': 0, 'started_at': time.time(), 'finished_at': None, 'error': None}

    def work(job_progress):
        def progress(phase, done=0, total=0, name=None, bytes_done=0, bytes_total=0, kept=0):
            prog.update(phase=phase, done=done, total=total, name=name, bytes_done=bytes_done, bytes_total=bytes_total,
                        kept=kept)
            share = bytes_done / bytes_total if bytes_total else done / total if total else 0
            if phase in steps:
                job_progress(phase, (steps.index(phase) + min(1, share)) / len(steps))
        try:
            result = run(progress)
            progress('verifying')
            game.forget_files()
            game.recheck()
            return result
        except Exception as e:
            prog['error'] = str(e)
            raise
        finally:
            prog.update(running=False, finished_at=time.time())

    job = _start(action, work)
    install_progress = prog
    return job


@app.post('/api/patch/install')
def install_patch():
    if game.state != 'ready' or not game.game_dir:
        raise ApiError(409, 'game_not_ready')
    if not os.path.isdir(settings.PATCH_DIR) or not os.listdir(settings.PATCH_DIR):
        raise ApiError(400, 'no_patch')
    game_dir = game.game_dir

    def run(progress):
        manifest = installer.install(settings.PATCH_DIR, game_dir, settings.APP_VERSION, progress,
                                     known=patch_info.known_hashes(settings.PATCH_DIR))
        return {'files': len(manifest['added']) + len(manifest['replaced']), **manifest['summary']}
    return _tracked_game_job('install', run)


@app.post('/api/patch/uninstall')
def uninstall_patch():
    if not game.game_dir:
        raise ApiError(409, 'game_not_ready')
    game_dir = game.game_dir

    def run(progress):
        return {'removed': bool(installer.uninstall(game_dir, progress))}
    return _tracked_game_job('uninstall', run)


@app.get('/api/patch/install/progress')
def get_install_progress():
    """Where the current (or last) install / uninstall is: phase, files done/total and the current one, bytes copied."""
    prog = dict(install_progress)
    if prog.get('started_at'):
        prog['elapsed'] = round((prog['finished_at'] or time.time()) - prog['started_at'], 1)
    return prog


@app.get('/api/logs/report')
def logs_report():
    """Plain-text report for support: machine, settings, game, project, patch and the end of the log files."""
    def part(fn):
        try:
            return fn()
        except Exception as e:  # noqa: BLE001 - the report says what failed
            return [f'(failed: {type(e).__name__}: {e})']

    def game_lines():
        st = game.status()
        return [f'state: {st["state"]} | folder: {st["game_dir"]}', f'check: {st["check"]}', f'error: {st["error"]}']

    def project_lines():
        proj = project()
        return [f'file: {proj.path} ({os.path.getsize(proj.path)} bytes)', f'edited: {proj.counts()}']

    def patch_lines():
        last = {k: v for k, v in build_progress.items() if k != 'steps'}
        return [f'folder: {settings.PATCH_DIR}', f'status: {patch_info.status(settings.PATCH_DIR, project().path, settings.load().build_variant())}',
                f'last build: {last}', f'last job: {jobs.view()}']

    return Response(diagnostics.report({
        'settings': part(lambda: [f'{k}: {v}' for k, v in settings.load().model_dump().items()]),
        'game': part(game_lines), 'project': part(project_lines), 'patch': part(patch_lines)}),
        media_type='text/plain; charset=utf-8')


@app.post('/api/logs/open')
def logs_open():
    """Opens the log folder in the Windows Explorer (desktop app; development logs to the console)."""
    if not diagnostics.log_files():
        raise ApiError(404, 'logs_not_found')
    if hasattr(os, 'startfile'):
        os.startfile(settings.LOG_DIR)  # noqa: S606 - the app's own folder, opened in Explorer
    return {'folder': settings.LOG_DIR}


@app.post('/api/patch/open-folder')
def open_patch_folder():
    os.makedirs(settings.PATCH_DIR, exist_ok=True)
    if hasattr(os, 'startfile'):
        os.startfile(settings.PATCH_DIR)  # noqa: S606 - the app's own folder, opened in Explorer
    return {'path': settings.PATCH_DIR}


@app.get('/api/job')
def job_status():
    return jobs.view()


from . import player_routes  # noqa: E402,F401 - the player routes (before the interface's catch-all)
from . import adboard_routes  # noqa: E402,F401 - the advertising boards (before the interface's catch-all)
from . import chant_routes  # noqa: E402,F401 - a team's crowd chants
from . import formation_routes  # noqa: E402,F401 - the formations (before the interface's catch-all)
from . import equipment_routes  # noqa: E402,F401 - boots, gloves and balls (before the interface's catch-all)
from . import stadium_routes  # noqa: E402 - the stadiums the user creates (before the interface's catch-all)
from . import share_routes  # noqa: E402,F401 - import and export (before the interface's catch-all)
from . import cache_routes  # noqa: E402,F401 - the cache folder of the settings screen (before the catch-all)
from . import menu_routes  # noqa: E402,F401 - the game's menus (before the interface's catch-all)
from . import interface_routes  # noqa: E402,F401 - the interface's pictures (before the catch-all)
from . import game_patch_routes  # noqa: E402,F401 - the Patches screen (before the interface's catch-all)
from . import notification_routes  # noqa: E402,F401 - the notification center (before the interface's catch-all)
from . import tournament_data, tournament_routes  # noqa: E402 - the tournaments (before the catch-all)


# ---- bulk delete (the lists' checkboxes) ----------------------------------------------------------------------------

class BulkDeleteBody(BaseModel):
    kind: str
    ids: list[int]


# the current / last bulk delete, read by GET /api/bulk-delete/progress while the request runs (thousands of items take
# minutes, and the screen shows where it is); POST /api/bulk-delete/cancel stops it before the next item
bulk_progress: dict = {'running': False}
bulk_cancel = threading.Event()
_bulk_lock = threading.Lock()


@app.post('/api/bulk-delete')
def bulk_delete(body: BulkDeleteBody):
    """Delete what a list picked, like the Street Studio: a created item leaves the project, an edited one of the game
    goes back to the game's. One that cannot go (a country that still has leagues) is skipped with its error code.
    One at a time; stopped half way, what was already deleted stays deleted (`cancelled` in the answer)."""
    if not _bulk_lock.acquire(blocking=False):
        raise ApiError(409, 'busy')
    try:
        return _bulk_delete(body)
    finally:
        _bulk_lock.release()


@app.post('/api/bulk-delete/cancel')
def cancel_bulk_delete():
    if not bulk_progress.get('running'):
        return {'stopping': False}
    bulk_cancel.set()
    bulk_progress['stopping'] = True
    return {'stopping': True}


@app.get('/api/bulk-delete/progress')
def get_bulk_delete_progress():
    """Where the current (or last) bulk delete is: done/total and how many were deleted, restored and skipped."""
    prog = dict(bulk_progress)
    if prog.get('started_at'):
        prog['elapsed'] = round((prog['finished_at'] or time.time()) - prog['started_at'], 1)
    return prog


def _bulk_delete(body: BulkDeleteBody):
    global bulk_progress
    deletes = {'country': delete_country, 'league': delete_league, 'team': delete_team,
               'player': player_routes.delete_player, 'adboard': adboard_routes.delete_adboard,
               'stadium': stadium_routes.delete_stadium}
    resets = {'country': reset_country, 'league': reset_league, 'team': reset_team,
              'player': player_routes.reset_player, 'stadium': reset_stadium,
              'adboard': adboard_routes.reset_adboard}  # a game board: its own picture again
    deletes['tournament'] = resets['tournament'] = tournament_routes.delete_tournament  # the game's own ones are only hidden
    for gear in EQUIPMENT_KINDS:  # a created item leaves the project, a game item is restored
        deletes[gear] = resets[gear] = (lambda kind: lambda oid: equipment_routes.delete_equipment(kind, oid))(gear)
    if body.kind not in resets:
        raise ApiError(400, 'bad_request', 'kind')
    ids = list(dict.fromkeys(body.ids))
    deleted, reset, skipped = [], [], []
    prog = {'running': True, 'kind': body.kind, 'done': 0, 'total': len(ids), 'deleted': 0, 'reset': 0, 'skipped': 0,
            'started_at': time.time(), 'finished_at': None, 'stopping': False, 'cancelled': False}
    bulk_cancel.clear()
    bulk_progress = prog
    try:
        for oid in ids:
            if bulk_cancel.is_set():
                prog['cancelled'] = True
                break
            created = project().is_created(body.kind, oid)
            try:
                (deletes if created else resets)[body.kind](oid)
            except HTTPException as e:
                skipped.append({'id': oid, 'code': (e.detail or {}).get('code', 'error') if isinstance(e.detail, dict) else 'error'})
            else:
                (deleted if created else reset).append(oid)
            prog.update(done=prog['done'] + 1, deleted=len(deleted), reset=len(reset), skipped=len(skipped))
    finally:
        prog.update(running=False, finished_at=time.time())
    log.info('bulk delete of %s: %s deleted, %s restored, %s skipped in %.1f s%s', body.kind, len(deleted), len(reset),
             len(skipped), prog['finished_at'] - prog['started_at'], ' (stopped)' if prog['cancelled'] else '')
    return {'deleted': deleted, 'reset': reset, 'skipped': skipped, 'cancelled': prog['cancelled']}


# ---- errors and the interface ---------------------------------------------------------------------------------------

@app.exception_handler(ApiError)
def api_error(_: Request, exc: ApiError):
    return JSONResponse(status_code=exc.status_code, content={'detail': exc.detail})


if os.path.isdir(settings.FRONTEND_DIST):
    assets = os.path.join(settings.FRONTEND_DIST, 'assets')
    if os.path.isdir(assets):
        app.mount('/assets', StaticFiles(directory=assets), name='assets')

    @app.get('/{path:path}', include_in_schema=False)
    def spa(path: str):
        full = os.path.normpath(os.path.join(settings.FRONTEND_DIST, path))
        if path and full.startswith(os.path.normpath(settings.FRONTEND_DIST)) and os.path.isfile(full):
            return FileResponse(full)
        if path.startswith('api/'):
            raise ApiError(404, 'not_found')
        return FileResponse(os.path.join(settings.FRONTEND_DIST, 'index.html'), headers={'Cache-Control': 'no-cache'})
