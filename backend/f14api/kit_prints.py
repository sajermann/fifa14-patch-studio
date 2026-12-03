"""The name and numbers every kit shows (the project's, else the game's): which teams show each kit font
(f14mod.fontitems) and how many kits each font file draws."""
import json
import sqlite3

from f14mod import fontitems

from . import queries


def all_prints(con: sqlite3.Connection) -> dict[tuple[int, int], dict]:
    """{(team, kit type): its fonts and colors (teamkits.PRINT keys)} of every kit of the game and of the project's
    teams."""
    game: dict[int, dict[int, dict]] = {}
    for r in con.execute('SELECT team_id, kind, print FROM kit_print'):
        game.setdefault(r[0], {})[r[1]] = json.loads(r[2])
    out = {(team, kind): shown for team, kits in game.items() for kind, shown in kits.items()}
    for team, template in con.execute('SELECT c.id, s.template FROM p.created c LEFT JOIN p.team_sources s '
                                      "ON s.team_id = c.id WHERE c.kind = 'team'"):  # a created team: its model's
        model = game.get(template if template is not None else queries.MODEL_TEAM, {})
        for kind in (model if template is not None else (0, 1, 2)):
            out[team, kind] = model.get(kind) or model.get(0) or {}
    for team, kind, config in con.execute('SELECT team_id, kind, config FROM p.team_kits'):
        own = json.loads(config).get('print') or {}
        base = out.get((team, kind)) or out.get((team, 0)) or {}
        out[team, kind] = {**base, **{k: v for k, v in own.items() if v is not None}}
    return out


def _files(kind: str, shown: dict) -> set:
    """What a kit shows of a kind of font: number files (font, color code), or the name font."""
    if kind == fontitems.NAME:
        return {shown[fontitems.NAME_KEY]} if isinstance(shown.get(fontitems.NAME_KEY), int) else set()
    return {(shown[f], shown[c]) for f, c in fontitems.NUMBER_KEYS
            if isinstance(shown.get(f), int) and isinstance(shown.get(c), int)}


def uses(con: sqlite3.Connection, kind: str) -> dict:
    """{(font, color code) or name font: how many kits show it}."""
    out: dict = {}
    for shown in all_prints(con).values():
        for file in _files(kind, shown):
            out[file] = out.get(file, 0) + 1
    return out


def wearers(con: sqlite3.Connection, kind: str, lang: str, fonts: set[int] | None = None) -> dict[int, list[dict]]:
    """{font: [{id, name, is_new}]} of the teams with a kit that shows it (`fonts` = only these)."""
    teams: dict[int, set[int]] = {}
    for (team, _), shown in all_prints(con).items():
        for file in _files(kind, shown):
            font = file if kind == fontitems.NAME else file[0]
            if fonts is None or font in fonts:
                teams.setdefault(font, set()).add(team)
    wanted = set().union(*teams.values()) if teams else set()
    names = {}
    if wanted:
        sql = f'SELECT t.id, {queries._team_name("full")} AS name, t.is_new FROM v_teams t'  # noqa: SLF001
        names = {r['id']: {'id': r['id'], 'name': r['name'], 'is_new': bool(r['is_new'])}
                 for r in con.execute(sql, {'lang': lang}) if r['id'] in wanted}
    return {font: sorted((names[t] for t in ids if t in names), key=lambda w: (w['name'] or '', w['id']))
            for font, ids in teams.items()}
