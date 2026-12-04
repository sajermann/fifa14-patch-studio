"""The patch's limits (f14mod.patchlimits) seen from the project's database: who wears each limited item (the game's
players and teams and the project's), the fit of each limited kind, the issue that stops the build and the build actions the
user may pick for it. Used by the screens of the limited kinds (equipment_routes), the issues and the build."""
import sqlite3

from f14mod import builder, fontitems, patchlimits

from . import kit_prints, queries

ACTION_SUFFIX = ':' + patchlimits.SUBSTITUTE  # a build action: '<kind>:substitute'


def wearer_code_sql(limit: patchlimits.Limit, alias: str = 'pl') -> str:
    """SQL: the code of `limit`'s kind a player wears in the game: a generic head its field (the project's value,
    else the game's), a real face the code its fill points at (a face that lacked the part, facefill), else NULL."""
    column = (f"COALESCE({queries._saved(limit.owner, alias, limit.column)}, "  # noqa: SLF001
              f"json_extract({alias}.raw, '$.{limit.column}'))")
    if not limit.fill_keys:
        return column
    picked = ', '.join(f"json_extract(value, '$.fill.{key}')" for key in limit.fill_keys)
    fill = (f"(SELECT {'COALESCE(' + picked + ')' if len(limit.fill_keys) > 1 else picked} FROM p.fields "
            f"WHERE kind = '{limit.owner}' AND id = {alias}.id AND field = 'face')")
    return f"(CASE WHEN {queries._real_face(alias)} = 1 THEN {fill} ELSE {column} END)"  # noqa: SLF001


def wearers_sql(limit: patchlimits.Limit) -> str:
    """SQL: id, name, is_new and code (wearer_code_sql) of every player, or team (the ball) (:lang = the names'
    language)."""
    if limit.owner == 'team':
        return (f"SELECT t.id, {queries._team_name('full')} AS name, t.is_new, "  # noqa: SLF001
                f"{wearer_code_sql(limit, 't')} AS code FROM v_teams t")
    return (f"SELECT pl.id, {queries._player_name('pl')} AS name, pl.is_new, "  # noqa: SLF001
            f"{wearer_code_sql(limit)} AS code FROM v_players pl")


def uses(con: sqlite3.Connection, lang: str, kinds=None) -> dict[str, dict[int, int]]:
    """{kind: {code: how many wear it}} of every limited kind (or only of `kinds`)."""
    out = {}
    for name, limit in patchlimits.LIMITS.items():
        if kinds is not None and name not in kinds:
            continue
        if limit.owner == patchlimits.KIT:
            out[name] = kit_prints.uses(con, name)
            continue
        rows = con.execute(f'SELECT code, COUNT(*) FROM ({wearers_sql(limit)}) WHERE code > 0 GROUP BY code',
                           {'lang': lang})
        out[name] = {int(code): n for code, n in rows}
    return out


def fits(con: sqlite3.Connection, lang: str, files, project, kinds=None) -> tuple[dict[str, patchlimits.Fit], dict]:
    """(the fit of each limited kind, or only of `kinds`; the uses it was made with)."""
    counted = uses(con, lang, kinds)
    return builder.limit_fits(files, project, counted, kinds), counted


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
