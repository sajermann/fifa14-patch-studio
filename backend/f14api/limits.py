"""The patch's limits (f14mod.patchlimits) seen from the project's database: who wears each limited item (the game's
players and teams and the project's), the fit of each limited kind, the issue that stops the build and the build actions the
user may pick for it. Used by the screens of the limited kinds (equipment_routes), the issues and the build."""
import sqlite3

from f14mod import builder, fontitems, patchlimits
from f14mod.project import equipment_missing

from . import kit_prints, queries

ACTION_SUFFIX = ':' + patchlimits.SUBSTITUTE  # a build action: '<kind>:substitute'


def wearer_code_sql(limit: patchlimits.Limit, alias: str = 'pl') -> str:
    """SQL: the code of `limit`'s kind a player wears in the game: a generic head its field (the project's value,
    else the game's), a real face the code its fill points at (a face that lacked the part, facefill), else NULL."""
    game = f'{alias}.{limit.column}' if limit.owner == 'player' else f"json_extract({alias}.raw, '$.{limit.column}')"
    column = f'COALESCE({queries._saved(limit.owner, alias, limit.column)}, {game})'  # noqa: SLF001
    if not limit.fill_keys:
        return column
    picked = ', '.join(f"json_extract(value, '$.fill.{key}')" for key in limit.fill_keys)
    fill = (f"(SELECT {'COALESCE(' + picked + ')' if len(limit.fill_keys) > 1 else picked} FROM p.fields "
            f"WHERE kind = '{limit.owner}' AND id = {alias}.id AND field = 'face')")
    return f"(CASE WHEN {queries._real_face(alias)} = 1 THEN {fill} ELSE {column} END)"  # noqa: SLF001


def worn_tables(kinds) -> list[str]:
    """The common tables of who wears the items of one limited kind (or of both kinds of font): `worn` = kind, id (the
    player, or the team: of the ball, or with a kit in the font) and code; `counted` = kind, code and how many wear it;
    `used` = kind, code, color and n, how many use it as the limit counts it (a font: the kits that show each file; the
    color only of a number font)."""
    counted = 'counted AS MATERIALIZED (SELECT kind, code, COUNT(*) AS n FROM worn GROUP BY kind, code)'
    limit = patchlimits.LIMITS[kinds[0]]
    if limit.owner == patchlimits.KIT:
        return [*kit_prints.shown(kinds),
                """worn AS MATERIALIZED (SELECT DISTINCT kind, team AS id, code FROM shown WHERE team IN (
                    SELECT id FROM teams UNION ALL SELECT id FROM p.created WHERE kind = 'team'))""", counted,
                'used AS (SELECT kind, code, color, COUNT(*) AS n FROM shown GROUP BY kind, code, color)']
    codes = f"SELECT t.id, {wearer_code_sql(limit, 't')} AS code FROM v_teams t" if limit.owner == 'team' else \
        f'SELECT pl.id, {wearer_code_sql(limit)} AS code FROM v_player_codes pl'
    return [f"worn AS MATERIALIZED (SELECT '{limit.kind}' AS kind, id, code FROM ({codes}) WHERE code > 0)", counted,
            'used AS (SELECT kind, code, NULL AS color, n FROM counted)']


def uses(con: sqlite3.Connection, lang: str, kinds=None) -> dict[str, dict]:
    """{kind: {code: how many wear it}} of every limited kind (or only of `kinds`); a number font's: {(font, color
    code): how many kits show it}."""
    names = [k for k in patchlimits.LIMITS if kinds is None or k in kinds]
    fonts = [k for k in names if k in fontitems.KINDS]
    out: dict[str, dict] = {k: {} for k in names}
    for group in [*([k] for k in names if k not in fonts), *([fonts] if fonts else [])]:
        rows = con.execute(f"WITH {', '.join(worn_tables(group))} SELECT kind, code, color, n FROM used")
        for kind, found in queries.used(rows).items():
            out[kind] = found
    return out


def fits(con: sqlite3.Connection, lang: str, files, project, kinds=None) -> tuple[dict[str, patchlimits.Fit], dict]:
    """(the fit of each limited kind, or only of `kinds`; the uses it was made with)."""
    counted = uses(con, lang, kinds)
    return builder.limit_fits(files, project, counted, kinds), counted


def fits_of(con: sqlite3.Connection, files, project, kinds, game_codes, counted: dict[str, dict]) -> dict:
    """{kind: its fit} (builder.limit_fits') of the kinds of one screen, from their items alone, in one query.
    game_codes(kind) -> the game's codes; counted: {kind: how many use each} (uses)."""
    items: dict[str, list[dict]] = {k: [] for k in kinds}
    for item in queries.limited_items(con, kinds):
        items[item['kind']].append(item)
    return {k: _fit_of(files, project, k, found, game_codes, counted.get(k, {})) for k, found in items.items()}


def _fit_of(files, project, kind: str, items: list[dict], game_codes, counted: dict):
    """The game's closest item (a `nearest` limit) is only looked for, in the files, for the items the limit leaves out."""
    limit, known = patchlimits.LIMITS[kind], [i['id'] for i in items]
    visible = [i['id'] for i in items if not i['hidden'] and not equipment_missing(kind, i['files'])]
    if kind in fontitems.KINDS:
        return builder.font_fit(files, project, kind, {i['id']: i['files'] for i in items}, visible, known, counted)
    game_codes = game_codes(kind)
    found = patchlimits.fit(limit, game_codes, visible, counted, known)
    if found.over and limit.nearest:
        nearest, over = builder._nearest(files, project, kind, game_codes), set(found.over)  # noqa: SLF001
        found = patchlimits.fit(limit, game_codes, visible, counted, known, lambda c: nearest(c) if c in over else None)
    return found


def issues(found: dict[str, patchlimits.Fit], counted: dict) -> list[dict]:
    """The error of each limited kind with items over the limit: the build stops unless the user picks its action
    (the build dialog offers it: params.action)."""
    from .validation import _issue  # noqa: PLC0415 - validation imports the queries this module does
    out = []
    for name, f in found.items():
        if f.over:  # field = the limited kind (the issue is the project's, of no entity)
            params = {k: v for k, v in f.as_dict(counted.get(name)).items() if k != 'kind'}
            # a number font is a set of files, one per color: what is counted is the files (patchlimits.NumberFit)
            total, over = (f.total, len(f.over_files)) if name == fontitems.NUMBER else (
                len(f.codes) + len(f.over), len(f.over))
            out.append(_issue('patch_limit_over', 'error', None, None, name, **params, total=total, count=over,
                              action=name + ACTION_SUFFIX))
    return out


def check_actions(actions) -> list[str]:
    """The build actions the API takes (unknown ones dropped)."""
    allowed = {name + ACTION_SUFFIX for name in patchlimits.LIMITS}
    return [a for a in dict.fromkeys(actions or ()) if a in allowed]
