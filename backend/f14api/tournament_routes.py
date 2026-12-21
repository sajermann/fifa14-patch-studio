"""Tournaments of the Tournament Mode: the user's (create, copy, save, trophy, hide, delete), kept as rules, the game's
own (only hidden), the choices for all of them and what a tournament is today (f14api.tournament_data). Registered by
main (imported before the interface's catch-all route)."""
import base64
import binascii
from typing import Literal, Optional

from fastapi.responses import Response
from pydantic import BaseModel, Field

from f14mod import fifa14, images, tournaments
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

def _country_names(con) -> dict[int, str]:
    sql = f'SELECT n.id, {queries._country_name()} FROM v_nations n'  # noqa: SLF001
    return {r[0]: r[1] for r in con.execute(sql, {'lang': lang()})}


def _item(own: dict, names: dict, countries: dict, world: tuple, year: int) -> dict:
    """A tournament of the user, as the list shows it (`own` = what the project keeps of it, queries.kept)."""
    oid, spec = own['id'], own['fields']
    today = tournament_data.preview(oid, spec, year, *world)
    days = [d for phase in today['phases'] or [] for d in phase['dates']]
    return {'id': oid, 'is_new': True, 'name': tournament_data.shown_name(names, lang()), 'format': spec.get('format'),
            'country_id': spec.get('country'), 'country': countries.get(spec.get('country')),
            'teams': today['teams'], 'leagues': [x['id'] for x in today['leagues']], 'first': days[0] if days else None, 'last': days[-1] if days else None,
            'error': today['error'], 'hidden': own['hidden'], 'own_trophy': own['picture'],
            'trophy': spec.get('trophy_from') or DEFAULT_TROPHY,
            'created_at': own['created_at'], 'updated_at': own['updated_at']}


def _detail(con, oid: int) -> dict:
    """The tournament screen, whole: also its teams as their list shows them (`team_rows`), the tournament its trophy
    of the game is from and what a tournament can be made of (`options`)."""
    p = project()
    own = queries.kept(con, KIND, [oid], TROPHY)[oid]
    if not own['is_new']:
        raise ApiError(404, 'not_found')
    world, countries, names = tournament_data.world(con, p), _country_names(con), p.names(KIND, oid)
    year = tournaments.config(p)['year']
    item = _item(own, names, countries, world, year)
    picked = (own['fields'].get('teams') or {}).get('teams') or []
    return {**item, 'year': year, 'edited': False,
            'team_rows': queries.teams(con, lang(), ids=picked, size=queries.EVERY)['items'] if picked else [],
            'trophy_name': queries.trophy_name(con, lang(), item['trophy']),
            'options': _options(con, world, countries, year),
            'fields': [], 'values': EMPTY, 'saved': own['fields'], 'names': {}, 'original_names': {},
            'saved_names': names, 'name_keys': NAME_KEYS[KIND], 'languages': queries.languages(con)}


def _listing(size: Optional[int] = queries.EVERY, **asked) -> dict:
    """A page of the tournaments (queries.tournaments), with the choices for all of them, how many the patch will have
    and `countries`: the countries of every tournament, for the filter."""
    with db() as con:
        p = project()
        world, countries = tournament_data.world(con, p), _country_names(con)
        options = tournaments.config(p)
        ids, names = p.created(KIND), p.all_names(KIND)
        kept = queries.kept(con, KIND, ids, TROPHY)
        own = [_item(kept[oid], names.get(oid, {}), countries, world, options['year']) for oid in ids]
        out, stay = tournament_data.taken_out(game.files(), p, set(world[0]))
        found = queries.tournaments(con, lang(), own, out, size=size, **asked)
        found['countries'] = queries.tournament_countries(con, lang(), own)
    ready = sum(1 for x in own if not x['hidden'] and not x['error'])
    return {**found, 'settings': options, 'min_year': MIN_YEAR, 'max_year': MAX_YEAR, 'competitions': stay + ready,
            'max_competitions': MAX_COMPETITIONS}


@app.get('/api/tournaments')
def list_tournaments():
    """The user's tournaments, then the game's, with the choices for all of them and how many the patch will have."""
    whole = _listing()
    return {k: whole[k] for k in ('items', 'settings', 'min_year', 'max_year', 'competitions', 'max_competitions')}


@app.get('/api/picker/tournaments')
def pick_tournaments(q: str = '', country: Optional[str] = None, format: Optional[str] = None,  # noqa: A002
                     origin: Optional[str] = None, status: Optional[str] = None, sort: Optional[str] = None,
                     dir: Optional[str] = None, page: int = 1, size: int = paging.DEFAULT_PAGE_SIZE):  # noqa: A002
    """The tournaments, a page at a time (the Tournaments screen): the user's, then the game's, searched by name, ID or
    country; `country` = a country's id or `international`; `origin` = project or original; `status` = visible (in
    the patch), hidden (out of it) or problem (one of the user's that cannot be made). Also what the screen's header
    and settings show (as /api/tournaments) and `countries`: the countries of every tournament, for the filter."""
    return _listing(size, q=q, country=country, form=format, origin=origin, status=status, sort=sort, direction=dir,
                    page=page)


def _options(con, world: tuple, countries: dict, year: int) -> dict:
    """What a tournament can be made of: the countries the game will list and their leagues, with the teams of today."""
    leagues = world[0]
    names = {r[0]: r[1] for r in con.execute(
        f'SELECT l.id, {queries._league_name()} FROM v_leagues l', {'lang': lang()})}  # noqa: SLF001
    return {'countries': sorted(({'id': i, 'name': countries.get(i) or f'#{i}'} for i in tournament_data.listed(leagues)),
                                key=lambda c: c['name'].casefold()),
            'leagues': [{'id': x.id, 'name': names.get(x.id) or f'#{x.id}', 'level': x.level,
                         'countries': sorted(x.countries), 'teams': len(x.teams)}
                        for x in sorted(leagues.values(), key=lambda x: (x.level or 0, x.id))],
            'year': year, 'default_trophy': DEFAULT_TROPHY}


@app.get('/api/tournaments/options')
def tournament_options():
    """_options for the New tournament dialog (the tournament's own screen has them in its detail)."""
    with db() as con:
        p = project()
        return _options(con, tournament_data.world(con, p), _country_names(con), tournaments.config(p)['year'])


@app.get('/api/picker/trophies')
def pick_trophies(q: str = '', page: int = 1, size: int = paging.DEFAULT_PAGE_SIZE):
    """The game's trophies picker, a page at a time, by name or ID: one line per trophy (some tournaments of the game
    share theirs), the first tournament that has it naming it. Each line: {trophy, name, country}."""
    with db() as con:
        return queries.trophies(con, lang(), q, page, size)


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
        with db() as con:
            known = queries.is_game_tournament(con, oid)
        if not known:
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
