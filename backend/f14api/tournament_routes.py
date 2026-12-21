"""Tournaments of the Tournament Mode: the user's (create, copy, save, trophy, hide, delete), kept as rules, the game's
own (only hidden), the choices for all of them and what a tournament is today (f14api.tournament_data). Registered by
main (imported before the interface's catch-all route)."""
import base64
import binascii
import datetime
from typing import Literal, Optional

from fastapi.responses import Response
from pydantic import BaseModel, Field

from f14mod import catalog, fifa14, images, tournaments
from f14mod.compdata import MAX_COMPETITIONS
from f14mod.tournament_files import DEFAULT_TROPHY, TROPHY, TROPHY_PICTURES
from f14mod.tournaments import KIND, MAX_YEAR, MIN_YEAR

from . import paging, queries, tournament_data
from .main import (NAME_KEYS, NAME_LIMITS, ApiError, HiddenBody, _clean_names, _picture, _required_name, app, db, game, lang,
                   project)

NAME_LIMITS[KIND] = {'full': 60, 'abbr15': 15}
NAME_KEYS[KIND] = list(fifa14.TOURNAMENT_NAME_STRINGS)
PICTURE = max(TROPHY_PICTURES, key=lambda p: TROPHY_PICTURES[p][0])  # the biggest one
Turns = Literal[1, 2]
Weekday = Literal[0, 1, 2, 3, 4, 5, 6]


# ---- the rules of a tournament (f14mod.tournaments) -------------------------------------------------------------------

class TeamsRule(BaseModel):
    mode: Literal['auto', 'leagues', 'teams'] = 'auto'
    leagues: Optional[list[int]] = None
    teams: Optional[list[int]] = None


class LeagueRule(BaseModel):
    turns: Turns = 2
    table: bool = True
    promoted: int = Field(0, ge=0, le=32)
    relegated: int = Field(0, ge=0, le=32)
    promotion: Optional[int] = None
    relegation: Optional[int] = None


class CupRule(BaseModel):
    legs: Turns = 2
    first_legs: Turns = 1
    final_legs: Turns = 1
    third_place: bool = False
    enter: Optional[dict[str, int]] = None


class StageRule(BaseModel):
    kind: Literal['groups', 'knockout']
    sizes: Optional[list[int]] = None
    turns: Optional[Turns] = None
    qualify: Optional[int] = None
    draw: Optional[bool] = None
    legs: Optional[Turns] = None
    final_legs: Optional[Turns] = None
    third_place: Optional[bool] = None


class CalendarRule(BaseModel):
    first: Optional[str] = None
    last: Optional[str] = None
    main: Weekday = tournaments.SUN
    mid: Optional[Weekday] = None
    spread: bool = False
    pauses: Optional[list[tuple[str, str]]] = None
    dates: Optional[list[str]] = None


class Rules(BaseModel):
    format: Literal['league', 'cup', 'stages'] = 'league'
    country: Optional[int] = None  # None = international
    teams: TeamsRule = TeamsRule()
    league: Optional[LeagueRule] = None
    cup: Optional[CupRule] = None
    stages: Optional[list[StageRule]] = None
    calendar: CalendarRule = CalendarRule()
    seed: Optional[int] = Field(None, ge=1, le=2 ** 31 - 1)
    trophy_from: Optional[int] = None

    def fields(self) -> dict:
        return self.model_dump(mode='json', exclude_none=True)


EMPTY = {name: None for name in Rules.model_fields}


# ---- what the screens get ---------------------------------------------------------------------------------------------

def _iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ') if t else None


def _country_names(con) -> dict[int, str]:
    sql = f'SELECT n.id, {queries._country_name()} FROM v_nations n'  # noqa: SLF001
    return {r[0]: r[1] for r in con.execute(sql, {'lang': lang()})}


def _item(p, oid: int, countries: dict, world: tuple, year: int) -> dict:
    """A tournament of the user, as the list shows it."""
    spec, names = p.fields(KIND, oid), p.names(KIND, oid)
    today = tournament_data.preview(oid, spec, year, *world)
    days = [d for phase in today['phases'] or [] for d in phase['dates']]
    created_at, updated_at = p.dates(KIND, oid)
    own = p.picture_dates(KIND, oid, (TROPHY,))
    return {'id': oid, 'is_new': True, 'name': tournament_data.shown_name(names, lang()), 'format': spec.get('format'),
            'country_id': spec.get('country'), 'country': countries.get(spec.get('country')),
            'teams': today['teams'], 'leagues': [x['id'] for x in today['leagues']], 'first': days[0] if days else None, 'last': days[-1] if days else None,
            'error': today['error'], 'hidden': oid in p.hidden(KIND), 'own_trophy': own.get(TROPHY),
            'trophy': spec.get('trophy_from') or DEFAULT_TROPHY,
            'created_at': _iso(created_at), 'updated_at': _iso(updated_at)}


def _detail(con, oid: int) -> dict:
    p = project()
    if not p.is_created(KIND, oid):
        raise ApiError(404, 'not_found')
    year = tournaments.config(p)['year']
    saved = p.fields(KIND, oid)
    return {**_item(p, oid, _country_names(con), tournament_data.world(con, p), year), 'year': year, 'edited': False,
            'fields': [], 'values': EMPTY, 'saved': saved, 'names': {}, 'original_names': {},
            'saved_names': p.names(KIND, oid), 'name_keys': NAME_KEYS[KIND], 'languages': queries.languages(con)}


@app.get('/api/tournaments')
def list_tournaments():
    """The user's tournaments, then the game's, with the choices for all of them and how many the patch will have."""
    with db() as con:
        p = project()
        world, countries = tournament_data.world(con, p), _country_names(con)
        options = tournaments.config(p)
        own = [_item(p, oid, countries, world, options['year']) for oid in p.created(KIND)]
        game_items, kept = tournament_data.originals(game.files(), game.token, lang(), p, set(world[0]))
    for item in game_items:
        item.update(is_new=False, country=countries.get(item['country_id']), teams=None, leagues=[], first=None, last=None, error=None,
                    own_trophy=None)
    ready = sum(1 for x in own if not x['hidden'] and not x['error'])
    return {'items': own + game_items, 'settings': options, 'min_year': MIN_YEAR, 'max_year': MAX_YEAR,
            'competitions': kept + ready, 'max_competitions': MAX_COMPETITIONS}


INTERNATIONAL = 'international'
TOURNAMENT_ORIGINS = ('project', 'original')
TOURNAMENT_STATUSES = ('visible', 'hidden', 'problem')


def _in_patch(r: dict) -> bool:
    """An original that stays, or one of the user's that can be made."""
    return not r['hidden'] and not r['error'] if r['is_new'] else not r.get('out')


@app.get('/api/picker/tournaments')
def pick_tournaments(q: str = '', country: Optional[str] = None, format: Optional[str] = None,  # noqa: A002
                     origin: Optional[str] = None, status: Optional[str] = None, sort: Optional[str] = None,
                     dir: Optional[str] = None, page: int = 1, size: int = paging.DEFAULT_PAGE_SIZE):  # noqa: A002
    """The tournaments, a page at a time (the Tournaments screen): the user's, then the game's, searched by name, ID or
    country; `country` = a country's id or `international`; `origin` = project or original; `status` = visible (in
    the patch), hidden (out of it) or problem (one of the user's that cannot be made). Also what the screen's header
    and settings show (as /api/tournaments) and `countries`: the countries of every tournament, for the filter."""
    whole = list_tournaments()
    wanted = paging.words(q)
    rows = [r for r in whole['items']
            if paging.found(wanted, r['name'], r['id'], r['country'])
            and (not country or (r['country_id'] is None if country == INTERNATIONAL else str(r['country_id']) == country))
            and (not format or r['format'] == format)
            and (origin not in TOURNAMENT_ORIGINS or r['is_new'] == (origin == 'project'))
            and (status not in TOURNAMENT_STATUSES
                 or (bool(r['error']) and not r['hidden'] if status == 'problem' else _in_patch(r) == (status == 'visible')))]
    sorts = {'name': lambda r: r['name'], 'country': lambda r: r['country'], 'format': lambda r: r['format'],
             'teams': lambda r: r['teams'], 'first': lambda r: r['first'], 'last': lambda r: r['last'],
             'id': lambda r: r['id'], 'created_at': lambda r: r['created_at'], 'updated_at': lambda r: r['updated_at']}
    out = paging.sorted_page(rows, sorts, sort, dir, page, size, own=lambda r: r['is_new'])
    countries = {r['country_id']: r['country'] or f"#{r['country_id']}" for r in whole['items'] if r['country_id'] is not None}
    return {**out, **{k: v for k, v in whole.items() if k != 'items'},
            'countries': [{'id': k, 'name': v} for k, v in sorted(countries.items(), key=lambda kv: catalog.fold(kv[1]))]}


@app.get('/api/tournaments/options')
def tournament_options():
    """What a tournament can be made of: the countries the game will list and their leagues, with the teams of today."""
    with db() as con:
        p = project()
        leagues, _ = tournament_data.world(con, p)
        countries = _country_names(con)
        names = {r[0]: r[1] for r in con.execute(
            f'SELECT l.id, {queries._league_name()} FROM v_leagues l', {'lang': lang()})}  # noqa: SLF001
    return {'countries': sorted(({'id': i, 'name': countries.get(i) or f'#{i}'} for i in tournament_data.listed(leagues)),
                                key=lambda c: c['name'].casefold()),
            'leagues': [{'id': x.id, 'name': names.get(x.id) or f'#{x.id}', 'level': x.level,
                         'countries': sorted(x.countries), 'teams': len(x.teams)}
                        for x in sorted(leagues.values(), key=lambda x: (x.level or 0, x.id))],
            'year': tournaments.config(p)['year'], 'default_trophy': DEFAULT_TROPHY}


@app.get('/api/picker/trophies')
def pick_trophies(q: str = '', page: int = 1, size: int = paging.DEFAULT_PAGE_SIZE):
    """The game's trophies picker, a page at a time, by name or ID: one line per trophy (some tournaments of the game
    share theirs), the first tournament that has it naming it. Each line: {trophy, name, country}."""
    with db() as con:
        p = project()
        world, countries = tournament_data.world(con, p), _country_names(con)
        game_items, _ = tournament_data.originals(game.files(), game.token, lang(), p, set(world[0]))
    wanted = paging.words(q)
    seen: dict[int, dict] = {}
    for item in game_items:
        if item['trophy'] not in seen:
            seen[item['trophy']] = {'trophy': item['trophy'], 'name': item['name'],
                                    'country': countries.get(item['country_id'])}
    items = [r for r in seen.values() if paging.found(wanted, r['name'], r['trophy'])]
    return paging.page_of(items, page, size)


@app.get('/api/picker/tournament-leagues')
def pick_tournament_leagues(q: str = '', country: Optional[int] = None, with_teams: bool = False, page: int = 1,
                            size: int = paging.DEFAULT_PAGE_SIZE):
    """The leagues a tournament can take, a page at a time, by name, ID or country: `country`'s own leagues first (the
    tournament's country), then the others by level; `with_teams` = only the ones with teams today. Each line:
    {id, name, level, countries (names), teams}."""
    with db() as con:
        leagues, _ = tournament_data.world(con, project())
        countries = _country_names(con)
        names = {r[0]: r[1] for r in con.execute(
            f'SELECT l.id, {queries._league_name()} FROM v_leagues l', {'lang': lang()})}  # noqa: SLF001
    wanted = paging.words(q)
    items = []
    for x in sorted(leagues.values(), key=lambda x: (country is None or country not in x.countries, x.level or 0, x.id)):
        if with_teams and not x.teams:
            continue
        name = names.get(x.id) or f'#{x.id}'
        where = [countries.get(i) or f'#{i}' for i in sorted(x.countries)]
        if paging.found(wanted, name, x.id, *where):
            items.append({'id': x.id, 'name': name, 'level': x.level, 'countries': where, 'teams': len(x.teams)})
    return paging.page_of(items, page, size)


class PreviewBody(BaseModel):
    id: int = 0
    rules: Rules


@app.post('/api/tournaments/preview')
def preview_tournament(body: PreviewBody):
    """What these rules (not saved) give today: teams, phases and dates, or why the tournament cannot be made."""
    with db() as con:
        p = project()
        return tournament_data.preview(body.id, body.rules.fields(), tournaments.config(p)['year'],
                                       *tournament_data.world(con, p))


class ChoicesBody(BaseModel):
    year: int = Field(ge=MIN_YEAR, le=MAX_YEAR)
    originals: Literal['auto', 'all', 'keep']
    international_name: dict[str, str] = {}


@app.put('/api/tournaments/settings')
def save_tournament_settings(body: ChoicesBody):
    """The choices for every tournament: the calendar's first year, what happens to the game's own ones and the name of
    the country the international ones are in. A new year moves the dates of the user's tournaments with it."""
    given = {k: v.strip() for k, v in body.international_name.items() if v.strip()}
    if any(len(v) > 40 for v in given.values()):
        raise ApiError(400, 'name_too_long', 'full:40')
    values = {'year': body.year, 'originals': body.originals, 'international_name': given or None}
    if values['year'] == tournaments.GAME_YEAR:
        values['year'] = None
    if values['originals'] == 'auto':
        values['originals'] = None
    p = project()
    before = tournaments.config(p)['year']
    p.save_tournament_settings({k: v for k, v in values.items() if v is not None})
    for oid in p.created(KIND) if body.year != before else ():
        spec = p.fields(KIND, oid)
        spec['calendar'] = tournaments.move_calendar(spec.get('calendar') or {}, before, body.year)
        p.save(KIND, oid, p.names(KIND, oid), spec)
    return list_tournaments()


@app.get('/api/tournaments/{oid}')
def tournament_detail(oid: int):
    with db() as con:
        return _detail(con, oid)


class TournamentBody(BaseModel):
    names: dict[str, dict[str, str]] = {}
    rules: Rules = Rules()
    copy_of: Optional[int] = None  # create: the rules and the trophy of this tournament of the user
    picture: Optional[str] = None  # save: a new trophy picture (base64); None = keep the one it has
    remove_picture: bool = False


def _names(con, body: TournamentBody) -> dict:
    _required_name(KIND, body.names)
    return _clean_names(KIND, body.names, {}, set(queries.languages(con)))


@app.post('/api/tournaments')
def create_tournament(body: TournamentBody):
    p = project()
    with db() as con:
        names = _names(con, body)
    rules, trophy = body.rules.fields(), None
    if body.copy_of is not None:
        if not p.is_created(KIND, body.copy_of):
            raise ApiError(404, 'not_found')
        rules, trophy = p.fields(KIND, body.copy_of), p.picture(KIND, body.copy_of, TROPHY)
    oid = p.next_tournament_id()
    if oid is None:
        raise ApiError(409, 'limit_tournaments')
    p.create(KIND, oid, names, rules)
    if trophy:
        p.set_picture(KIND, oid, TROPHY, trophy[0])
    with db() as con:
        return _detail(con, oid)


def _own(oid: int):
    if not project().is_created(KIND, oid):
        raise ApiError(404, 'not_found')


@app.put('/api/tournaments/{oid}')
def save_tournament(oid: int, body: TournamentBody):
    _own(oid)
    with db() as con:
        names = _names(con, body)
    png = None
    if body.picture:
        try:
            png = images.normalize_picture(base64.b64decode(body.picture, validate=True))
        except (images.PictureError, binascii.Error) as e:
            raise ApiError(400, 'bad_picture', str(e))
    p = project()
    p.save(KIND, oid, names, body.rules.fields())
    if png or body.remove_picture:
        p.set_picture(KIND, oid, TROPHY, png)
    with db() as con:
        return _detail(con, oid)


@app.put('/api/tournaments/{oid}/hidden')
def hide_tournament(oid: int, body: HiddenBody):
    """Hide: one of the user stays out of the patch, one of the game leaves the game's list."""
    if not project().is_created(KIND, oid):
        items, _ = tournament_data.originals(game.files(), game.token, lang(), project(), set()) \
            if game.state == 'ready' else ([], 0)
        if oid not in {x['id'] for x in items}:
            raise ApiError(404, 'not_found')
    project().set_hidden(KIND, oid, body.hidden)
    return {'id': oid, 'hidden': body.hidden}


@app.delete('/api/tournaments/{oid}')
def delete_tournament(oid: int):
    _own(oid)
    project().delete(KIND, oid)
    return {'deleted': oid}


@app.get('/api/image/trophy/{oid}')
def trophy_image(oid: int, size: Optional[int] = None, game_only: bool = False):
    """The picture of a trophy: the user's (a tournament of theirs), else the game's with this number (the default one
    when it has none)."""
    own = None if game_only else project().picture(KIND, oid, TROPHY)
    if own:
        img = images.fit(images.decode_png(own[0]), TROPHY_PICTURES[PICTURE])
        if size:
            img = images.thumbnail(img, min(max(size, 16), 512))
        return Response(images.png(img), media_type='image/png', headers={'Cache-Control': 'no-cache'})
    if project().is_created(KIND, oid):
        oid = project().fields(KIND, oid).get('trophy_from') or DEFAULT_TROPHY
    if game.state == 'ready' and game.files().read(PICTURE.format(oid)) is None:
        oid = DEFAULT_TROPHY
    return _picture('trophy', oid, PICTURE.format(oid), size)
