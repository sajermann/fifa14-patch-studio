"""What the tournament screens need to know without building the patch: the leagues and teams the patch will have, the
game's own tournaments, and what each of the user's tournaments is today (f14mod.tournaments)."""
import functools
import json
import os

from f14mod import catalog, compdata, fifa14, tournament_files, tournaments
from f14mod.tournaments import KIND, League, TournamentError

from . import queries, validation

TITLES = ('TrophyName_', 'MatchType')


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

@functools.lru_cache(maxsize=8)
def _texts(token: str, lang: str, files) -> dict[str, str]:  # noqa: ARG001 - the token: another game, other texts
    return {**catalog._language_strings(files, queries.FALLBACK_LANG, TITLES),  # noqa: SLF001
            **catalog._language_strings(files, lang, TITLES)}  # noqa: SLF001


def originals(files, token: str, lang: str, project, shown_leagues: set[int]) -> tuple[list[dict], int]:
    """The game's club tournaments with what the patch does to each, and how many of the game's competitions stay."""
    rows = compdata.read(files)
    if rows is None:
        return [], 0
    texts, hidden = _texts(token, lang, files), project.hidden_in_game(KIND)
    root, options = compdata.load(rows), tournaments.config(project)
    everything = compdata.competitions(root)
    items = []
    for comp, parent in everything:
        oid = tournament_files.original_id(comp)
        if oid is None or not compdata.for_clubs(comp):
            continue
        country = parent.setting('nation_id')
        kind = str(comp.setting('comp_type') or 'CUP').lower()
        trophy = str(comp.setting('asset_id') or oid)
        items.append({'id': oid, 'name': texts.get(f'TrophyName_{oid}') or texts.get(comp.name) or f'#{oid}',
                      'country_id': int(country) if country and country != '-1' else None,
                      'format': kind, 'trophy': int(trophy) if trophy.isdigit() else oid,
                      'hidden': oid in hidden, 'code': comp.code})
    own = set(project.created(KIND)) - set(project.hidden(KIND))
    mode = options['originals'] if own or options['originals'] == 'all' else 'keep'
    removed = {c.code for c in tournament_files.hide_originals(root, mode, hidden, shown_leagues)}
    for item in items:
        item['out'] = item.pop('code') in removed  # out of the patch: hidden, with no teams, or depending on one that is
    return items, len(everything) - len(removed)
