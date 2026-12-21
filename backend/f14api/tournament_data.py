"""What the tournament screens need to know without building the patch: the leagues and teams the patch will have, the
game's own tournaments, and what each of the user's tournaments is today (f14mod.tournaments)."""
import json
import os

from f14mod import compdata, fifa14, tournament_files, tournaments
from f14mod.project import put_tournaments
from f14mod.tournaments import KIND, League, TournamentError

from . import queries, validation


# ---- the project as the patch will have it ----------------------------------------------------------------------------

_last_world: tuple = (None, None)  # (what it was made from, the answer)


def world(con, project) -> tuple[dict[int, League], set[int]]:
    """The leagues the game will list and the teams of the database, as tournaments.read_leagues finds them in the patch.
    Kept until the project's file or the game changes: the preview asks for it at every change on the screen. Only to
    be read."""
    global _last_world
    st = os.stat(project.path)
    key = (*(r[2] for r in con.execute('PRAGMA database_list')), st.st_size, st.st_mtime_ns)
    known, answer = _last_world
    if known != key:
        answer = _read_world(con, project)
        _last_world = (key, answer)
    return answer


def _read_world(con, project) -> tuple[dict[int, League], set[int]]:
    """builder.write_visibility and Project.visible decide what stays out."""
    hidden = {(k, i) for k, i in con.execute('SELECT kind, id FROM p.hidden')}
    created = {(k, i) for k, i in con.execute('SELECT kind, id FROM p.created')}
    saved: dict[tuple[str, int], dict] = {}
    for kind, oid, name, value in con.execute("SELECT kind, id, field, value FROM p.fields WHERE kind = 'league'"):
        saved.setdefault((kind, oid), {})[name] = json.loads(value)
    states = validation.league_states(con, hidden, created, saved)
    own = {i for k, i in created if k == 'team'}
    hidden_teams = {i for k, i in hidden if k == 'team'}
    out = hidden_teams | project.incomplete_teams()
    out |= project.out_by_hidden_leagues(out & own)[0]
    members: dict[int, list[int]] = {}
    for lid, tid in con.execute('SELECT league_id, team_id FROM v_league_teams WHERE hidden = 0 ORDER BY ord, team_id'):
        if tid not in out:
            members.setdefault(lid, []).append(tid)
    changed = {r[0] for r in con.execute('SELECT league_id FROM p.league_members_set')}
    hidden_countries = {i for k, i in hidden if k == 'country'}
    leagues = {}
    for lid, level, country in con.execute('SELECT id, level, country_id FROM v_leagues'):
        if states[lid] != 'shown' or lid in changed and not members.get(lid):
            continue
        values = saved.get(('league', lid), {})
        countries = {country, *(values.get('extra_countries') or [])} - {0, None, *fifa14.UNLISTED_NATIONS}
        countries -= hidden_countries | set(values.get('hidden_in_countries') or [])
        leagues[lid] = League(lid, level, countries, members.get(lid, []))
    teams = {r[0] for r in con.execute('SELECT id FROM v_teams')}
    return leagues, teams - (out & own)


def listed(leagues: dict[int, League]) -> set[int]:
    """The countries the game will list."""
    return {c for x in leagues.values() for c in x.countries}


def preview(oid: int, spec: dict, year: int, leagues: dict[int, League], teams: set[int]) -> dict:
    """What a tournament is today: teams and phases with their dates, or `error` (and the teams, when they are known)."""
    out = {'teams': 0, 'leagues': [], 'phases': None, 'error': None, 'presets': {}}
    try:
        pools = tournaments.pools_of(spec, leagues, teams)
        out['teams'] = sum(len(p.teams) for p in pools)
        out['leagues'] = [{'id': p.league, 'teams': len(p.teams)} for p in pools if p.league is not None]
        out['presets'] = {name: tournaments.preset(name, out['teams']) for name in tournaments.PRESETS}
        if spec.get('country') and spec['country'] not in listed(leagues):
            raise TournamentError('country_not_listed', str(spec['country']))
        out['phases'] = tournaments.plan(oid, spec, leagues, teams, year).describe()['phases']
    except TournamentError as e:
        out['error'] = {'code': e.code, 'detail': e.detail}
    return out


def days_of(found: dict) -> tuple[str | None, str | None]:
    """The first and the last day of a tournament (`found` = preview's)."""
    days = [d for phase in found['phases'] or [] for d in phase['dates']]
    return (days[0], days[-1]) if days else (None, None)


# ---- what the list and the screen show, stored in the project (tournament_today, tournament_out, tournament_total) ------------------

VERSION = 2  # of the rules below: another one works every project out again


def made_from(catalog_path: str) -> str:
    """What the stored tables have to be made from to be of the game that is open."""
    return f'{os.path.splitext(os.path.basename(catalog_path))[0]} {VERSION}'


def league_rows(leagues: dict[int, League]) -> list[dict]:
    """The leagues a tournament can be made of, by level, as they are stored: {id, level, countries, teams (how many)}."""
    return [{'id': x.id, 'level': x.level, 'countries': sorted(x.countries), 'teams': len(x.teams)}
            for x in sorted(leagues.values(), key=lambda x: (x.level or 0, x.id))]


def _worked_out(con, project, files) -> tuple[list[tuple], set[int], int, str]:
    ids, specs, year = project.created(KIND), project.all_fields(KIND), tournaments.config(project)['year']
    leagues, teams = world(con, project) if ids else ({}, set())  # (without one of the user's no rule asks for them)
    rows = []
    for oid in ids:
        t = preview(oid, specs.get(oid, {}), year, leagues, teams)
        rows.append((oid, t['teams'], json.dumps([x['id'] for x in t['leagues']]), *days_of(t),
                     json.dumps(t['error']) if t['error'] else None, json.dumps(t)))
    return rows, *taken_out(files, project, set(leagues)), json.dumps(league_rows(leagues))


def store(project, catalog_path: str, files) -> None:
    """Works the tournaments out again and stores them, when something they depend on changed since (the project's
    triggers know): called after every save and import and when a project opens."""
    wanted = made_from(catalog_path)
    if project.tournaments_from() == wanted:
        return

    def work():
        con = queries.connect(catalog_path, project.path)
        try:
            return _worked_out(con, project, files)
        finally:
            con.close()
    project.store_tournaments(wanted, work)


def lend(con, project, catalog_path: str, files) -> None:
    """The same tables for this connection only (temporary ones, over the project's): what a read uses when the stored
    ones are not of today, as during an import; reading never writes to the project."""
    found = _worked_out(con, project, files)
    for table in ('tournament_today', 'tournament_out', 'tournament_total'):
        con.execute(f'CREATE TEMP TABLE {table} AS SELECT * FROM p.{table} WHERE 0')
    put_tournaments(con, made_from(catalog_path), *found)


def of_league(con, project, lid: int) -> int | None:
    """The user's league tournament with this league's teams only (the first one), or None."""
    specs = {i: spec for i, spec in project.all_fields(KIND).items() if spec.get('format') == 'league'}
    if not specs:
        return None
    leagues, teams = world(con, project)
    for oid in project.created(KIND):
        try:
            if oid in specs and [p.league for p in tournaments.pools_of(specs[oid], leagues, teams)
                                 if p.league is not None] == [lid]:
                return oid
        except TournamentError:  # it cannot be made today
            continue
    return None


def issues(con, lang: str, project) -> list[dict]:
    """The tournaments that would stay out of the patch, and why (codes tournament_*)."""
    ids = [i for i in project.created(KIND) if i not in project.hidden(KIND)]
    if not ids:
        return []
    leagues, teams = world(con, project)
    year, out = tournaments.config(project)['year'], []
    for oid in ids:
        error = preview(oid, project.fields(KIND, oid), year, leagues, teams)['error']
        if error:
            out.append({**validation._issue(f'tournament_{error["code"]}', 'warning', KIND, oid,  # noqa: SLF001
                                            detail=error['detail']), 'name': shown_name(project.names(KIND, oid), lang)})
    return out


def shown_name(names: dict, lang: str) -> str:
    """The full name of a tournament of the user in the names language."""
    full = names.get('full') or {}
    return full.get(lang) or full.get('*') or next(iter(full.values()), '')


# ---- the game's own tournaments ---------------------------------------------------------------------------------------

def taken_out(files, project, shown_leagues: set[int]) -> tuple[set[int], int]:
    """The game's club tournaments that leave the patch (hidden, with no teams, or depending on one that is), and how
    many of the game's competitions stay."""
    rows = compdata.read(files)
    if rows is None:
        return set(), 0
    root, options = compdata.load(rows), tournaments.config(project)
    everything = len(compdata.competitions(root))
    own = set(project.created(KIND)) - set(project.hidden(KIND))
    mode = options['originals'] if own or options['originals'] == 'all' else 'keep'
    removed = tournament_files.hide_originals(root, mode, project.hidden_in_game(KIND), shown_leagues)
    return {oid for c in removed if (oid := tournament_files.original_id(c)) is not None}, everything - len(removed)
