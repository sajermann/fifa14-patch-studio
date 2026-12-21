"""What the screens show, straight from SQLite: the originals cache (main database) with the user's project attached
as `p`. Filters, search, sorting and pages are SQL; only the page being shown is loaded."""
import json
import math
import re
import sqlite3

from f14mod import catalog, dressing, fields, fifa14, formation, stadium3d, stadium_files
from f14mod.project import ADBOARD_PICTURE, EQUIPMENT_PICTURE, GAME_ADBOARD_MAX
from f14mod.teamkits import MASKS, MODEL_TEAM
from f14mod.tournament_files import DEFAULT_TROPHY, TROPHY

from . import kit_prints

PAGE_SIZES = (25, 50, 100)
# a created team made from scratch, in the views (source `s` = p.team_sources): blank, no model values
BLANK = '(s.team_id IS NOT NULL AND s.template IS NULL AND s.copy = 0)'
DEFAULT_PAGE_SIZE = 50
OWN_IDS = 'own_ids'  # as the size of a list: no page, the ids of the project's items in it (see _page)
EVERY = None  # as the size of a list: all of it in one page (the rows a detail screen shows, never an API parameter)
FALLBACK_LANG = 'eng_us'


def _saved_sql(kind: str, alias: str, field: str) -> str:
    return (f"(SELECT json_extract(value, '$') FROM p.fields WHERE kind = '{kind}' AND id = {alias}.id "
            f"AND field = '{field}')")


def _national_of_sql() -> str:
    """The country a game team is the national team of: the user's mark, else the game's, unless the user marked
    another team for that country (builder.national_teams)."""
    return (f"COALESCE({_saved_sql('team', 'teams', 'national_of')}, CASE WHEN teams.national_of IN "
            "(SELECT json_extract(value, '$') FROM p.fields WHERE kind = 'team' AND field = 'national_of') THEN NULL ELSE teams.national_of END)")


def _team_colors_sql() -> str:
    """The three kit colors of a team (the project's value, else the game's), one JSON [r, g, b] column each."""
    return ', '.join(
        f"COALESCE({_saved_sql('team', 't', f'teamcolor{n}')}, json_array(json_extract(t.raw, '$.teamcolor{n}r'), "
        f"json_extract(t.raw, '$.teamcolor{n}g'), json_extract(t.raw, '$.teamcolor{n}b'))) AS color{n}"
        for n in (1, 2, 3))


def _blank_team_raw(raw: str) -> str:
    """The row a team made from scratch shows (the model team's, its values blank: fields.TEAM_REQUIRED and the
    captain and takers empty, the tactics at fields.TEAM_DEFAULTS)."""
    columns = [f'{f}{c}' if f.startswith('teamcolor') else f for f in fields.TEAM_REQUIRED if f != 'formation'
               for c in ('rgb' if f.startswith('teamcolor') else ('',))]
    columns += [f.name for f in fields.TEAM if f.kind == 'roster']
    pairs = [f"'$.{c}', NULL" for c in columns] + [f"'$.{c}', {v}" for c, v in fields.TEAM_DEFAULTS.items()]
    return f"json_set(COALESCE({raw}, '{{}}'), {', '.join(pairs)})"


def _blank_player_raw(raw: str) -> str:
    """The row a player made from scratch shows (the model player's with fields.player_blank_columns over it)."""
    pairs = [f"'$.{c}', {'NULL' if v is None else v}" for c, v in fields.player_blank_columns().items()]
    return f"json_set(COALESCE({raw}, '{{}}'), {', '.join(pairs)})"


# a created player made from scratch, in the views (source `s` = p.player_sources)
BLANK_PLAYER = '(s.player_id IS NOT NULL AND s.template IS NULL)'


def _created_codes() -> str:
    """catalog.PLAYER_CODES of a created player, as its row (`raw`) has them."""
    blank = fields.player_blank_columns()
    return ', '.join(f"CASE WHEN {BLANK_PLAYER} THEN {'NULL' if blank[c] is None else blank[c]} ELSE t.{c} END"
                     if c in blank else f't.{c}' for c in catalog.PLAYER_CODES)


# the originals and what the project created, as one table each (temporary views of this connection)
VIEWS = [
    f"""CREATE TEMP VIEW v_nations AS
        SELECT id, name, 0 AS is_new, has_flag, search, confederation FROM nations
        UNION ALL
        SELECT c.id, COALESCE(
            (SELECT text FROM p.country_names WHERE country_id = c.id AND key = 'full' AND lang = '*'),
            (SELECT text FROM p.country_names WHERE country_id = c.id AND key = 'full' ORDER BY lang LIMIT 1),
            'Country ' || c.id), 1, 1, '',
            COALESCE({_saved_sql('country', 'c', 'confederation')},
                     (SELECT confederation FROM nations WHERE id = {_saved_sql('country', 'c', 'copy_of')}),
                     (SELECT confederation FROM nations WHERE id = {fifa14.TEMPLATE_NATION}))
        FROM p.created c WHERE c.kind = 'country'""",
    f"""CREATE TEMP VIEW v_leagues AS
        SELECT l.id, l.db_name, COALESCE({_saved_sql('league', 'l', 'countryid')}, l.country_id) AS country_id,
               COALESCE({_saved_sql('league', 'l', 'level')}, l.level) AS level, l.has_logo, l.search, l.raw,
               0 AS is_new
        FROM leagues l
        UNION ALL
        SELECT c.id, {_saved_sql('league', 'c', 'leaguename')}, {_saved_sql('league', 'c', 'countryid')},
               COALESCE({_saved_sql('league', 'c', 'level')}, 1), 0, '', '{{}}', 1
        FROM p.created c WHERE c.kind = 'league'""",
    # a created team shows the values of the team it starts from (its row is a copy of that one in the patch); one
    # made from scratch (a source without template) shows its fields blank and no ratings until it has players
    f"""CREATE TEMP VIEW v_teams AS
        SELECT id, db_name, overall, attack, midfield, defense, color, {_national_of_sql()} AS national_of, has_crest,
               search, raw, 0 AS is_new FROM teams
        UNION ALL
        SELECT c.id, COALESCE(
                   (SELECT text FROM p.team_names WHERE team_id = c.id AND key = 'full' AND lang = '*'),
                   (SELECT text FROM p.team_names WHERE team_id = c.id AND key = 'full' ORDER BY lang LIMIT 1),
                   'Team ' || c.id),
               {', '.join(f"CASE WHEN {BLANK} THEN NULL ELSE t.{c} END" for c in ('overall', 'attack', 'midfield', 'defense'))},
               COALESCE({_saved_sql('team', 'c', 'teamcolor1')}, CASE WHEN {BLANK} THEN NULL ELSE t.color END),
               {_saved_sql('team', 'c', 'national_of')},
               1, '', CASE WHEN {BLANK} THEN {_blank_team_raw('t.raw')} ELSE t.raw END, 1
        FROM p.created c LEFT JOIN p.team_sources s ON s.team_id = c.id
             LEFT JOIN teams t ON t.id = COALESCE(s.template, {MODEL_TEAM})
        WHERE c.kind = 'team'""",
    # squads: the game's, a squad the user set (whole), and the model's squad of a created copy not changed yet
    # (`hidden` = the player is left out of the patch in that team only)
    """CREATE TEMP VIEW v_team_players AS
        SELECT team_id, player_id, jersey, position, 0 AS ord, 0 AS hidden FROM team_players
        WHERE team_id NOT IN (SELECT team_id FROM p.team_rosters_set)
        UNION ALL
        SELECT team_id, player_id, jersey, slot, ord, COALESCE(hidden, 0) FROM p.team_rosters
        UNION ALL
        SELECT s.team_id, tp.player_id, tp.jersey, tp.position, 0, 0 FROM p.team_sources s
            JOIN team_players tp ON tp.team_id = s.template
        WHERE s.copy = 1 AND s.team_id NOT IN (SELECT team_id FROM p.team_rosters_set)""",
    # a created player shows the values of the player it starts from (its row is a copy of that one in the patch)
    f"""CREATE TEMP VIEW v_players AS
        SELECT id, name, first, last, common, jersey_name,
               COALESCE((SELECT o.overall FROM p.player_overalls o WHERE o.player_id = players.id), overall) AS overall,
               potential, position, nationality, birthdate,
               height, has_photo OR EXISTS (SELECT 1 FROM p.pictures WHERE kind = 'player' AND id = players.id
                                            AND slot = 'photo') AS has_photo, search,
               {', '.join(catalog.PLAYER_CODES)}, raw, 0 AS is_new
        FROM players
        UNION ALL
        SELECT c.id, 'Player ' || c.id, NULL, NULL, NULL, NULL,
               (SELECT o.overall FROM p.player_overalls o WHERE o.player_id = c.id),
               CASE WHEN {BLANK_PLAYER} THEN {fields.PLAYER_DEFAULTS['potential']} ELSE t.potential END,
               COALESCE({_saved_sql('player', 'c', 'preferredposition1')}, CASE WHEN {BLANK_PLAYER} THEN NULL ELSE t.position END),
               COALESCE({_saved_sql('player', 'c', 'nationality')}, CASE WHEN {BLANK_PLAYER} THEN NULL ELSE t.nationality END),
               CASE WHEN {BLANK_PLAYER} THEN '{fields.PLAYER_DEFAULTS['birthdate']}' ELSE t.birthdate END,
               COALESCE({_saved_sql('player', 'c', 'height')}, CASE WHEN {BLANK_PLAYER} THEN {fields.PLAYER_DEFAULTS['height']} ELSE t.height END),
               EXISTS (SELECT 1 FROM p.pictures WHERE kind = 'player' AND id = c.id AND slot = 'photo'), CAST(c.id AS TEXT),
               {_created_codes()},
               CASE WHEN {BLANK_PLAYER} THEN {_blank_player_raw('t.raw')} ELSE t.raw END, 1
        FROM p.created c LEFT JOIN p.player_sources s ON s.player_id = c.id
             LEFT JOIN players t ON t.id = CASE WHEN {BLANK_PLAYER} THEN {fifa14.MODEL_PLAYER} ELSE s.template END
        WHERE c.kind = 'player'""",
    # what every player wears (catalog.PLAYER_CODES) and nothing else: read from an index, for counting
    f"""CREATE TEMP VIEW v_player_codes AS
        SELECT id, 0 AS is_new, {', '.join(catalog.PLAYER_CODES)} FROM players
        UNION ALL
        SELECT c.id, 1, {_created_codes()}
        FROM p.created c LEFT JOIN p.player_sources s ON s.player_id = c.id
             LEFT JOIN players t ON t.id = CASE WHEN {BLANK_PLAYER} THEN {fifa14.MODEL_PLAYER} ELSE s.template END
        WHERE c.kind = 'player'""",
    # the stadium each team plays in: the one the user chose, else the game's (a created team: the team it copies)
    f"""CREATE TEMP VIEW v_team_stadiums AS
        SELECT team_id, stadium_id, custom_name FROM team_stadiums
        WHERE team_id NOT IN (SELECT team_id FROM p.team_stadiums)
        UNION ALL
        SELECT c.id, g.stadium_id, NULL FROM p.created c LEFT JOIN p.team_sources s ON s.team_id = c.id
            JOIN team_stadiums g ON g.team_id = CASE WHEN {BLANK} THEN NULL ELSE COALESCE(s.template, {MODEL_TEAM}) END
        WHERE c.kind = 'team' AND c.id NOT IN (SELECT team_id FROM p.team_stadiums)
        UNION ALL
        SELECT t.team_id, t.stadium_id, g.custom_name FROM p.team_stadiums t
            LEFT JOIN team_stadiums g ON g.team_id = t.team_id AND g.stadium_id = t.stadium_id""",
    # the stadiums: the game's and the user's (a created one shows the row of the stadium it starts from, under its
    # own id and without a home team; `source` = the stadium whose files it uses until it has its own; one made from
    # scratch: NULL source and its fields blank until the user fills them)
    f"""CREATE TEMP VIEW v_stadiums AS
        SELECT id, name, raw, 0 AS is_new, id AS source FROM stadiums
        UNION ALL
        SELECT c.id, NULL, CASE WHEN s.template IS NULL
                   THEN json_set(COALESCE(t.raw, '{{}}'), '$.stadiumid', c.id, '$.hometeamid', 0,
                                 '$.countrycode', 0, {', '.join(f"'$.{f}', NULL" for f in fields.STADIUM_REQUIRED)})
                   ELSE json_set(COALESCE(t.raw, '{{}}'), '$.stadiumid', c.id, '$.hometeamid', 0) END, 1,
               s.template
        FROM p.created c LEFT JOIN p.stadium_sources s ON s.stadium_id = c.id
             LEFT JOIN stadiums t ON t.id = COALESCE(s.template, {fifa14.TEMPLATE_STADIUM})
        WHERE c.kind = 'stadium'""",
    """CREATE TEMP VIEW v_league_teams AS
        SELECT league_id, team_id, 0 AS ord, 0 AS hidden FROM league_teams
        WHERE league_id NOT IN (SELECT league_id FROM p.league_members_set)
        UNION ALL
        SELECT league_id, team_id, ord, COALESCE(hidden, 0) FROM p.league_members""",
    # the fonts and colors every kit shows
    kit_prints.view(),
]

TEAM_NAME_KEYS = list(fifa14.TEAM_NAME_STRINGS)
# 0 home, 1 away, 2 goalkeeper, 3 third; 4, 5, 7, 8 = more outfield kits, named "Alternate" in the kit selection
# (tests GK1/GK2); type 6 shows "undefined" (the game has no name for it), 9 and 10 were not tested
KIT_KINDS = (0, 1, 2, 3, 4, 5, 7, 8)
MAIN_KITS = (0, 1, 2, 3)  # always listed; the others only when the team has them  # full, abbr15, abbr10, abbr7, abbr3, commentary
LEAGUE_NAME_KEYS = list(fifa14.LEAGUE_NAME_STRINGS)


def _natural(text) -> str | None:
    """What sorts a text in the order people read it ("n.2" before "n.10"), any case and accent; None for an empty one
    (the lists put those last)."""
    return re.sub(r'\d+', lambda m: f'\x01{int(m.group()):020d}', catalog.fold(text)) or None


def connect(catalog_path: str, project_path: str) -> sqlite3.Connection:
    con = sqlite3.connect(f'file:{catalog_path}?mode=ro', uri=True, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.create_function('fold', 1, catalog.fold, deterministic=True)
    con.create_function('natural', 1, _natural, deterministic=True)
    con.execute('ATTACH DATABASE ? AS p', (project_path,))
    for view in VIEWS:
        con.execute(view)
    return con


def _team_name(key: str, alias: str = 't') -> str:
    """SQL for a team's shown name: the project's (language, then '*'), then the game's (language, then English),
    then the database name."""
    return f"""COALESCE(
        (SELECT text FROM p.team_names WHERE team_id = {alias}.id AND key = '{key}' AND lang = :lang),
        (SELECT text FROM p.team_names WHERE team_id = {alias}.id AND key = '{key}' AND lang = '*'),
        (SELECT text FROM names WHERE kind = 'team' AND id = {alias}.id AND key = '{key}' AND lang = :lang),
        (SELECT text FROM names WHERE kind = 'team' AND id = {alias}.id AND key = '{key}' AND lang = '{FALLBACK_LANG}'),
        {alias}.db_name)"""


def _league_name(alias: str = 'l', key: str = 'full') -> str:
    return f"""COALESCE(
        (SELECT text FROM p.league_names WHERE league_id = {alias}.id AND key = '{key}' AND lang = :lang),
        (SELECT text FROM p.league_names WHERE league_id = {alias}.id AND key = '{key}' AND lang = '*'),
        (SELECT text FROM names WHERE kind = 'league' AND id = {alias}.id AND key = '{key}' AND lang = :lang),
        (SELECT text FROM names WHERE kind = 'league' AND id = {alias}.id AND key = '{key}' AND lang = '{FALLBACK_LANG}'),
        {_saved('league', alias, 'leaguename')}, {alias}.db_name)"""


def _saved(kind: str, alias: str, field: str) -> str:
    """SQL for one saved field of the project (the value as SQL text/number)."""
    return f"(SELECT json_extract(value, '$') FROM p.fields WHERE kind = '{kind}' AND id = {alias}.id "            f"AND field = '{field}')"


def _real_face(alias: str) -> str:
    """SQL, 1 when the player has a real face: the one the project gave him (a pack's or another player's), else the
    game's own one (a generic face = 0)."""
    return (f"CASE (SELECT json_extract(value, '$.source') FROM p.fields WHERE kind = 'player' AND id = {alias}.id "
            f"AND field = 'face') WHEN 'pack' THEN 1 WHEN 'player' THEN 1 WHEN 'generic' THEN 0 "
            f"ELSE ({alias}.is_new = 0 AND {alias}.headclasscode = 0) END")


def _edited(kind: str, alias: str) -> str:
    return f"EXISTS (SELECT 1 FROM p.edited WHERE kind = '{kind}' AND id = {alias}.id)"


def _date(kind: str, alias: str, column: str) -> str:
    return (f"(SELECT strftime('%Y-%m-%dT%H:%M:%SZ', {column}, 'unixepoch') FROM p.dates WHERE kind = '{kind}' "
            f"AND id = {alias}.id)")


def _dates(kind: str, alias: str) -> str:
    """The `created_at` and `updated_at` columns of an entity (ISO 8601, UTC, as the Street Studio sends them; NULL for
    a game entity the project does not change)."""
    return ', '.join(f'{_date(kind, alias, col)} AS {col}' for col in ('created_at', 'updated_at'))


def _flag(table: str, kind: str, alias: str) -> str:
    """1 when the entity is hidden by the project (`hidden`: a created one is out of the patch, an original one is
    hidden in the game)."""
    return f"EXISTS (SELECT 1 FROM p.{table} WHERE kind = '{kind}' AND id = {alias}.id)"


def _in_country(alias: str, country: str) -> str:
    """The league `alias` shows in `country`: its own country or one of the extra countries saved for it."""
    return (f"({alias}.country_id = {country} OR EXISTS (SELECT 1 FROM p.fields f, json_each(f.value) j "
            f"WHERE f.kind = 'league' AND f.id = {alias}.id AND f.field = 'extra_countries' AND j.value = {country}))")


def _hidden_by_countries(alias: str) -> str:
    """1 when every country the league `alias` shows in (its own, the extra ones) is hidden in the game, or hides this
    league: the league is out of the patch too."""
    def countries(field: str) -> str:
        return (f"SELECT j.value AS id FROM p.fields f, json_each(f.value) j WHERE f.kind = 'league' "
                f"AND f.id = {alias}.id AND f.field = '{field}'")
    shown = f"SELECT id FROM (SELECT {alias}.country_id AS id UNION ALL {countries('extra_countries')}) WHERE id > 0"
    return (f"(EXISTS ({shown}) AND NOT EXISTS (SELECT 1 FROM ({shown}) WHERE id NOT IN ("
            f"SELECT id FROM p.hidden WHERE kind = 'country' UNION ALL {countries('hidden_in_countries')})))")


def _player_name(alias: str = 'pl') -> str:
    """The shown name: the common name (saved, then the game's), else first + last (saved or the game's)."""
    first, last = _saved('player', alias, 'name.first'), _saved('player', alias, 'name.last')
    return f"""COALESCE({_saved('player', alias, 'name.common')},
        CASE WHEN {alias}.common IS NULL AND ({first} IS NOT NULL OR {last} IS NOT NULL)
             THEN TRIM(COALESCE({first}, {alias}.first, '') || ' ' || COALESCE({last}, {alias}.last, '')) END,
        {alias}.name)"""


def _first_league(team_alias: str = 't') -> str:
    return f'(SELECT MIN(league_id) FROM v_league_teams WHERE team_id = {team_alias}.id)'


def _iso_sql(column: str) -> str:
    return f"strftime('%Y-%m-%dT%H:%M:%SZ', {column}, 'unixepoch')"


def kept(con, kind: str, ids, picture: str) -> dict[int, dict]:
    """What the project keeps of these items of a kind (boards, equipment, fonts), in one query whatever their number:
    {id: {is_new, hidden, created_at, updated_at (ISO 8601), changed (updated_at, Unix time), picture (when the
    `picture` slot was saved, None = none), fields, files ({file name: digest})}}; an id the project knows nothing of
    has everything empty."""
    rows = con.execute(f"""
        SELECT i.value AS id, c.id IS NOT NULL AS is_new, h.id IS NOT NULL AS hidden,
               {_iso_sql('d.created_at')} AS created_at, {_iso_sql('d.updated_at')} AS updated_at,
               d.updated_at AS changed, i2.updated_at AS picture,
               (SELECT json_group_object(field, json(value)) FROM p.fields WHERE kind = :kind AND id = i.value) AS fields,
               (SELECT json_group_object(name, digest) FROM p.equipment_files WHERE kind = :kind AND id = i.value) AS files
        FROM json_each(:ids) i
        LEFT JOIN p.created c ON c.kind = :kind AND c.id = i.value
        LEFT JOIN p.hidden h ON h.kind = :kind AND h.id = i.value
        LEFT JOIN p.dates d ON d.kind = :kind AND d.id = i.value
        LEFT JOIN p.pictures i2 ON i2.kind = :kind AND i2.id = i.value AND i2.slot = :slot""",
        {'kind': kind, 'ids': json.dumps(list(ids)), 'slot': picture})
    out = {}
    for r in rows:
        out[r['id']] = {**dict(r), 'is_new': bool(r['is_new']), 'hidden': bool(r['is_new'] and r['hidden']),
                        'fields': json.loads(r['fields']), 'files': json.loads(r['files'])}
    return out


NAMES_FROM = 10000  # a name font's `id` in a list of both kinds of font (each has its own codes, 0 to 9999)


def _item_id(alias: str) -> str:
    """The `id` of an item in a list, of its kind and code (SQL)."""
    return f"({alias}.code + ({alias}.kind = 'namefont') * {NAMES_FROM})"


def _found(texts: str, q: str, params: dict) -> list[str]:
    """The conditions of a search: every word (no case, no accents) is in the texts (SQL)."""
    out = []
    for i, word in enumerate(catalog.fold(q).split()[:8]):
        params[f'w{i}'] = word
        out.append(f'instr(fold({texts}), :w{i}) > 0')
    return out


def _page_of_items(con, select: str, where: list[str], params: dict, sorts: dict[str, str], sort, direction, page, size,
                   texts: tuple[str, ...] = (), tie: str = 'id', whole: str | None = None, tables=(),
                   page_tables=()) -> dict:
    """_page with the project's items first; no `sort` (or one the list does not have) = as they come (`tie`). texts:
    the sorts that are ascending at first."""
    if sort not in sorts:
        out = _page(con, select, where, params, {'': tie}, '', 'asc', ('', 'asc'), page, size, True, tie,
                    whole, tables, page_tables)
        return out if size is OWN_IDS else {**out, 'dir': ''}
    direction = direction or ('asc' if sort in texts else 'desc')
    return _page(con, select, where, params, sorts, sort, direction, (sort, direction), page, size, True, tie, whole,
                 tables, page_tables)


def equipment(con, lang: str, kinds: list[str], q='', visible=False, origin: str | None = None,
              status: str | None = None, sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
              worn: tuple[str, list[str]] | None = None, only: int | None = None) -> dict:
    """A page of the equipment of these kinds: the user's and the game's (the originals cache's) as one table, each
    with what the project keeps of it. The filters are the route's (equipment_routes.pick_equipment).
    worn: ('player' or 'team', the tables of who wears the screen's kinds, limits.worn_tables): each line gets its
    `wearer_count` and its first `wearers` by name (NAMED; all of them with `only`, one item alone), and the answer
    `uses` (used) = how many use each item of those whole kinds. only: one item of one kind."""
    def saved(field: str) -> str:
        return (f"(SELECT json_extract(value, '$') FROM p.fields WHERE kind = e.kind AND id = e.code "
                f"AND field = '{field}')")

    def named(language: str) -> str:
        return f"(SELECT text FROM names WHERE kind = e.kind AND id = e.code AND key = 'full' AND lang = {language})"
    changed = ' OR '.join(
        f'EXISTS (SELECT 1 FROM p.{table} WHERE kind = e.kind AND id = e.code{more})' for table, more in (
            ('fields', ''), ('equipment_files', ''), ('pictures', f" AND slot = '{EQUIPMENT_PICTURE}'")))
    dates = ', '.join(f'(SELECT {_iso_sql(col)} FROM p.dates WHERE kind = e.kind AND id = e.code) AS {col}'
                      for col in ('created_at', 'updated_at'))
    listed = ', '.join(f"'{k}'" for k in kinds)
    tables, params = [], {'lang': lang}
    if worn:
        owner, tables = worn
        view, name = ('v_teams', _team_name('full', 'o')) if owner == 'team' else ('v_players', _player_name('o'))
        params['most'] = NAMED if only is None else -1
        uses = 'SELECT json_group_array(json_array(kind, code, color, n)) FROM used'
        count = 'COALESCE((SELECT n FROM counted u WHERE u.kind = e.kind AND u.code = e.code), 0)'
        # everyone who wears an item of the page, by name, in one go
        people = f"""people AS MATERIALIZED (
            SELECT *, ROW_NUMBER() OVER (PARTITION BY item ORDER BY name, id) AS place FROM (
                SELECT {_item_id('w')} AS item, o.id, {name} AS name, o.is_new FROM worn w JOIN {view} o ON o.id = w.id
                WHERE {_item_id('w')} IN ({PAGE_IDS})))"""
        wearing = f"""(SELECT json_group_array(json_object('id', id, 'name', name, 'is_new', is_new))
                      FROM (SELECT * FROM people WHERE item = {_item_id('e')} AND (:most < 0 OR place <= :most) ORDER BY place))
                          AS wearers, ({uses}) AS _uses,"""
    else:
        count, people, wearing = '0', '', ''
    if only is None:
        items = f"""(SELECT kind, id AS code, 0 AS is_new FROM game_items WHERE kind IN ({listed})
                     UNION ALL SELECT kind, id, 1 FROM p.created WHERE kind IN ({listed})) e"""
    else:
        params['only'] = only
        items = f"""(SELECT {listed} AS kind, :only AS code,
                            EXISTS (SELECT 1 FROM p.created WHERE kind = {listed} AND id = :only) AS is_new) e"""

    def lines(more: str) -> str:
        return f"""SELECT * FROM (
        SELECT *, COALESCE(NULLIF(TRIM(own_name), ''), CASE WHEN is_new THEN NULL
                           ELSE COALESCE(game_name, 'Original ' || code) END) AS name,
               COALESCE(NULLIF(own_credits, ''), CASE WHEN is_new THEN NULL ELSE 'EA' END) AS credits
        FROM (SELECT e.kind, e.code, {_item_id('e')} AS id, e.is_new,
                     e.is_new = 0 AND ({changed}) AS edited,
                     e.is_new AND EXISTS (SELECT 1 FROM p.hidden WHERE kind = e.kind AND id = e.code) AS hidden,
                     {dates}, {saved('name')} AS own_name, {saved('credits')} AS own_credits,
                     CASE WHEN e.is_new THEN NULL ELSE COALESCE({named(':lang')}, {named(f"'{FALLBACK_LANG}'")}) END
                         AS game_name, {more}
                     {count} AS wearer_count
              FROM {items}))"""
    # where the files are: the colors of a number font are read from them
    paths = '''(SELECT json_group_object(name, file) FROM p.equipment_files WHERE kind = e.kind AND id = e.code
                AND kind = 'numberfont') AS paths,''' if 'numberfont' in kinds else ''
    whole = lines(f"""{wearing}
                     (SELECT json_group_object(field, json(value)) FROM p.fields WHERE kind = e.kind AND id = e.code)
                         AS fields,
                     (SELECT json_group_object(name, digest) FROM p.equipment_files WHERE kind = e.kind AND id = e.code)
                         AS files,{paths}
                     (SELECT updated_at FROM p.pictures WHERE kind = e.kind AND id = e.code
                      AND slot = '{EQUIPMENT_PICTURE}') AS picture,
                     (SELECT updated_at FROM p.dates WHERE kind = e.kind AND id = e.code) AS changed,""")
    where = _found("COALESCE(own_name, '') || ' ' || COALESCE(game_name, '') || ' ' || COALESCE(credits, '') || ' ' "
                   '|| code', q, params)
    if visible or status == 'in':
        where.append('NOT hidden')
    if status == 'hidden':
        where.append('hidden')
    if origin in ITEM_ORIGINS:
        where.append(ITEM_ORIGINS[origin])
    sorts = {'name': 'natural(name)', 'type': "kind = 'namefont'", 'credits': 'natural(credits)',
             'wearers': 'wearer_count', 'id': 'code', 'created_at': 'created_at', 'updated_at': 'updated_at'}
    out = _page_of_items(con, lines(''), where, params, sorts, sort, direction, page, size,
                         ('name', 'type', 'credits'), whole=whole, tables=tables, page_tables=[people] if people else [])
    for r in out['items']:
        r.update(is_new=bool(r['is_new']), hidden=bool(r['hidden']), fields=json.loads(r['fields']),
                 files=json.loads(r['files']), paths=json.loads(r.get('paths') or '{}'))
        if worn:
            r['wearers'] = [{**w, 'is_new': bool(w['is_new'])} for w in json.loads(r['wearers'])]
            out['uses'] = r.pop('_uses')
    if worn and size is not OWN_IDS:
        found = out.get('uses') or con.execute(  # (a page without lines says nothing: counted on its own)
            f"WITH {', '.join(tables)} {uses}", params).fetchone()[0]
        out['uses'] = used(json.loads(found))
    return out


def used(rows) -> dict[str, dict]:
    """{kind: {code, or (font, color code) of a number font: how many use it}} of limits.worn_tables' `used`."""
    out: dict[str, dict] = {}
    for kind, code, color, n in rows:
        out.setdefault(kind, {})[code if color is None else (code, color)] = n
    return out


NAMED = 30  # how many of an item's wearers a list line names (the tooltip of its count)


def limited_items(con, kinds) -> list[dict]:
    """The user's items of these kinds, for the patch's limit: {kind, id, hidden, files ({name: digest})}."""
    return [{**dict(r), 'hidden': bool(r['hidden']), 'files': json.loads(r['files'])} for r in con.execute("""
        SELECT c.kind, c.id, EXISTS (SELECT 1 FROM p.hidden WHERE kind = c.kind AND id = c.id) AS hidden,
               (SELECT json_group_object(name, digest) FROM p.equipment_files WHERE kind = c.kind AND id = c.id) AS files
        FROM p.created c WHERE c.kind IN (SELECT value FROM json_each(?)) ORDER BY c.kind, c.id""",
        (json.dumps(list(kinds)),))]


ITEM_ORIGINS = {'project': 'is_new', 'original': 'NOT is_new', 'edited': 'edited'}


def adboards(con, lang: str, shown: dict[int, list[int]], q='', origin: str | None = None, sort=None, direction=None,
             page=1, size=DEFAULT_PAGE_SIZE, only: int | None = None) -> dict:
    """A page of the advertising boards: the user's and the game's (the originals cache's) as one table, each with the
    teams and leagues it is on. shown: {board: the competitions the game itself shows it in}; only: this board alone
    (its screen). The filters are the route's (adboard_routes.pick_adboards)."""
    def users(kind: str, view: str, name: str) -> str:
        return (f"(SELECT json_group_array(json_object('id', id, 'name', name, 'is_new', is_new)) FROM ("
                f'SELECT x.id, {name} AS name, x.is_new FROM p.{kind}_adboards a JOIN {view} x ON x.id = a.{kind}_id '
                'WHERE a.adboard_id = b.id ORDER BY x.id))')
    # what filters and sorts; the whole line is only worked out for the page's
    light = f"""SELECT b.id, b.is_new, b.is_new = 0 AND {_board_picture('b')} IS NOT NULL AS edited,
                COALESCE(CASE WHEN b.is_new THEN {_saved('adboard', 'b', 'name')} END, '') AS name, {_dates('adboard', 'b')},
                (SELECT COUNT(*) FROM p.team_adboards WHERE adboard_id = b.id) AS team_count,
                (SELECT COUNT(*) FROM p.league_adboards WHERE adboard_id = b.id) AS league_count"""
    boards = f"""(SELECT id, 0 AS is_new FROM game_items WHERE kind = 'adboard' AND id <= {GAME_ADBOARD_MAX}
                  UNION ALL SELECT id, 1 FROM p.created WHERE kind = 'adboard') b"""
    if only is not None:  # (a team may keep a board another game had and this one lacks)
        boards = "(SELECT :only AS id, EXISTS (SELECT 1 FROM p.created WHERE kind = 'adboard' AND id = :only) AS is_new) b"
    whole = f"""{light}, b.is_new AND {_flag('hidden', 'adboard', 'b')} AS hidden, {_board_picture('b')} AS picture,
                {users('team', 'v_teams', _team_name('full', 'x'))} AS teams,
                {users('league', 'v_leagues', _league_name('x'))} AS leagues,
                (SELECT json_group_array(json_object('id', c.value, 'name', CASE WHEN x.id IS NOT NULL
                                                     THEN {_league_name('x')} END, 'is_new', COALESCE(x.is_new, 0)))
                 FROM json_each(:shown, '$."' || b.id || '"') c LEFT JOIN v_leagues x ON x.id = c.value) AS competitions
                FROM {boards}"""
    params: dict = {'lang': lang, 'shown': json.dumps(shown)}
    where = _found("name || ' ' || id", q, params)
    if origin in ITEM_ORIGINS:
        where.append(ITEM_ORIGINS[origin])
    if only is not None:
        params['only'] = only
    # a game board has no name: the screen names it by its number
    sorts = {'name': "natural(COALESCE(NULLIF(name, ''), id))", 'teams': 'team_count', 'leagues': 'league_count',
             'created_at': 'created_at', 'updated_at': 'updated_at'}
    out = _page_of_items(con, f'SELECT * FROM ({light} FROM {boards})', where, params, sorts, sort, direction, page,
                         size, ('name',), whole=whole)
    for r in out['items']:
        del r['team_count'], r['league_count']
        for key in ('is_new', 'edited', 'hidden'):
            r[key] = bool(r[key])
        for key in ('teams', 'leagues', 'competitions'):
            r[key] = [{**x, 'is_new': bool(x['is_new'])} for x in json.loads(r[key])]
    return out


def _board_picture(alias: str) -> str:
    """When the user's picture of the board `alias` was saved (NULL = none)."""
    return (f"(SELECT updated_at FROM p.pictures WHERE kind = 'adboard' AND id = {alias}.id "
            f"AND slot = '{ADBOARD_PICTURE}')")


def _tournament_name() -> str:
    """SQL for the name of a tournament of the game (`g`, game_tournaments): its trophy's, else its own title."""
    def text(key: str, language: str) -> str:
        return (f"(SELECT text FROM names WHERE kind = 'tournament' AND id = g.id AND key = '{key}' "
                f'AND lang = {language})')
    return ('COALESCE(' + ', '.join(text(key, language) for key in ('full', 'title')
                                    for language in (':lang', f"'{FALLBACK_LANG}'")) + ", '#' || g.id)")


def _country_of(column: str) -> str:
    return f'(SELECT {_country_name()} FROM v_nations n WHERE n.id = {column})'


def tournaments(con, lang: str, q='', country: str | None = None, form: str | None = None, origin: str | None = None,
                status: str | None = None, sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE) -> dict:
    """A page of the tournaments: the user's and the game's as one table, with what the user's are today (stored:
    tournament_data.store) and, of the whole list, the choices saved for them all (`settings`), how many the patch will
    have (`competitions`), the `countries` with one ({id, name}, by name) and `made_from`. The filters are the route's
    (tournament_routes.pick_tournaments)."""
    def text(language: str) -> str:
        return ("(SELECT text FROM p.tournament_names WHERE tournament_id = c.id AND key = 'full' "
                f'AND {language} LIMIT 1)')
    saved = {name: _saved_sql('tournament', 'c', name) for name in ('country', 'format', 'trophy_from')}
    hidden = "EXISTS (SELECT 1 FROM p.hidden WHERE kind = 'tournament' AND id = {}.id)"

    def lines(more: str) -> str:
        return f"""SELECT *{more} FROM (
        SELECT t.*, {_country_of('t.country_id')} AS country, hidden OR error IS NOT NULL OR taken AS out FROM (
            SELECT c.id, 1 AS is_new, c.id AS ord,
                   COALESCE({text('lang = :lang')}, {text("lang = '*'")}, {text('1 ORDER BY rowid')}, '') AS name,
                   {saved['country']} AS country_id, {saved['format']} AS format,
                   COALESCE(NULLIF({saved['trophy_from']}, 0), {DEFAULT_TROPHY}) AS trophy, {hidden.format('c')} AS hidden,
                   0 AS taken, d.teams, d.leagues, d.first, d.last, d.error,
                   {_date('tournament', 'c', 'created_at')} AS created_at, {_date('tournament', 'c', 'updated_at')} AS updated_at,
                   (SELECT updated_at FROM p.pictures WHERE kind = 'tournament' AND id = c.id AND slot = '{TROPHY}')
                       AS own_trophy
            FROM p.created c LEFT JOIN tournament_today d ON d.tournament_id = c.id WHERE c.kind = 'tournament'
            UNION ALL
            SELECT g.id, 0, g.ord, {_tournament_name()}, g.country_id, g.format, g.trophy, {hidden.format('g')},
                   g.id IN (SELECT tournament_id FROM tournament_out), NULL, '[]', NULL, NULL, NULL, NULL, NULL, NULL
            FROM game_tournaments g) t)"""
    whole = f"""SELECT json_object(
        'made_from', (SELECT made_from FROM tournament_total),
        'settings', (SELECT json_group_object(field, json(value)) FROM p.fields WHERE kind = 'tournaments' AND id = 0),
        'competitions', (SELECT stay FROM tournament_total) + (
            SELECT COUNT(*) FROM p.created c JOIN tournament_today d ON d.tournament_id = c.id
            WHERE c.kind = 'tournament' AND d.error IS NULL AND NOT {hidden.format('c')}),
        'countries', (SELECT json_group_array(json_object('id', id, 'name', name)) FROM (
            SELECT c.id, COALESCE({_country_of('c.id')}, '#' || c.id) AS name FROM (
                SELECT country_id AS id FROM game_tournaments
                UNION SELECT {saved['country']} FROM p.created c WHERE c.kind = 'tournament') c
            WHERE c.id IS NOT NULL ORDER BY fold(name))))"""
    params: dict = {'lang': lang}
    where = _found("COALESCE(name, '') || ' ' || id || ' ' || COALESCE(country, '')", q, params)
    if country == INTERNATIONAL:
        where.append('country_id IS NULL')
    elif country:
        params['country'] = country
        where.append('CAST(country_id AS TEXT) = :country')
    if form:
        params['format'] = form
        where.append('format = :format')
    if origin in ('project', 'original'):
        where.append(ITEM_ORIGINS[origin])
    if status in ('visible', 'hidden', 'problem'):
        where.append({'visible': 'NOT out', 'hidden': 'out', 'problem': 'error IS NOT NULL AND NOT hidden'}[status])
    sorts = {'name': 'natural(name)', 'country': 'natural(country)', 'format': 'natural(format)',
             **{k: k for k in ('teams', 'first', 'last', 'id', 'created_at', 'updated_at')}}
    found = _page_of_items(con, lines(''), where, params, sorts, sort, direction, page, size,
                           ('name', 'country', 'format'), 'ord', whole=lines(f', ({whole}) AS _whole'))
    if size is OWN_IDS:
        row = con.execute('SELECT made_from FROM tournament_total').fetchone()
        return {**found, 'made_from': row[0] if row else None}
    # a page without lines says nothing of the whole list: asked on its own
    said = found['items'][0]['_whole'] if found['items'] else con.execute(whole, {'lang': lang}).fetchone()[0]
    for r in found['items']:
        for key in ('_whole', 'ord', 'taken'):
            del r[key]
        r.update(is_new=bool(r['is_new']), hidden=bool(r['hidden']), out=bool(r['out']), leagues=json.loads(r['leagues'] or '[]'),
                 error=json.loads(r['error']) if r['error'] else None)
        for key in ('out',) if r['is_new'] else ('created_at', 'updated_at'):
            del r[key]
    return {**found, **json.loads(said)}


INTERNATIONAL = 'international'  # the country filter of the tournaments: the ones of no country


def trophies(con, lang: str, q='', page=1, size=DEFAULT_PAGE_SIZE) -> dict:
    """A page of the game's trophies ({trophy, name, country}): one line each, named by the first tournament with it."""
    select = f"""SELECT * FROM (SELECT g.trophy AS id, g.trophy, g.ord, {_tournament_name()} AS name,
                                       {_country_of('g.country_id')} AS country FROM game_tournaments g
                                WHERE g.ord = (SELECT MIN(ord) FROM game_tournaments WHERE trophy = g.trophy))"""
    params: dict = {'lang': lang}
    where = _found("name || ' ' || trophy", q, params)
    out = _page(con, select, where, params, {'': 'ord'}, '', 'asc', ('', 'asc'), page, size)
    return {**{k: out[k] for k in ('total', 'page', 'size', 'pages')},
            'items': [{k: r[k] for k in ('trophy', 'name', 'country')} for r in out['items']]}


def trophy_name(con, lang: str, trophy: int) -> str | None:
    """The first tournament of the game with this trophy."""
    row = con.execute(f'SELECT {_tournament_name()} FROM game_tournaments g WHERE g.trophy = :trophy '
                      'ORDER BY g.ord LIMIT 1', {'lang': lang, 'trophy': trophy}).fetchone()
    return row[0] if row else None


def is_game_tournament(con, oid: int) -> bool:
    return con.execute('SELECT 1 FROM game_tournaments WHERE id = ?', (oid,)).fetchone() is not None


def game_items(con, kind: str) -> list[int]:
    """The codes of the game's own items of a kind of equipment (or its boards: 'adboard')."""
    return [r[0] for r in con.execute('SELECT id FROM game_items WHERE kind = ? ORDER BY id', (kind,))]


def number_files(con) -> tuple[dict, dict]:
    """What the game's number files show: {font: {color code: [r, g, b]}} and, of the ones that lack some, {font:
    {color code: the digits the game does not find}}."""
    inks: dict[int, dict[int, list[int]]] = {}
    missing: dict[int, dict[int, list[int]]] = {}
    for font, color, shown, lost in con.execute(
            "SELECT font, color, shown, missing FROM kit_fonts WHERE kind = 'number' ORDER BY font, color"):
        if shown:
            inks.setdefault(font, {})[color] = json.loads(shown)
        if lost:
            missing.setdefault(font, {})[color] = json.loads(lost)
    return inks, missing


def equipment_names(con, lang: str, kind: str) -> dict[int, str]:
    """{code: the game's own name}, in the language asked, else in English."""
    return {r[0]: r[1] for r in con.execute(
        "SELECT id, text FROM names WHERE kind = ? AND key = 'full' AND lang IN (?, ?) ORDER BY lang = ?",
        (kind, FALLBACK_LANG, lang, lang))}


def linked_board(con, kind: str, oid: int) -> dict | None:
    """The advertising board linked to a team or a league, as its row shows it (_board_json), or None."""
    row = con.execute(f'SELECT {_board_json(kind, "x")} FROM (SELECT ? AS id) x', (oid,)).fetchone()
    return _board(row[0])


def _board_json(kind: str, alias: str) -> str:
    """SQL: the board linked to the entity `alias` as JSON {id, is_new, name, picture, hidden} (NULL = no board).
    `picture`: when the user's picture was saved, 0 = the game's own one, null = a created board without one."""
    return f"""(SELECT json_object('id', a.adboard_id, 'is_new', c.id IS NOT NULL,
                      'name', COALESCE(json_extract(f.value, '$'), ''),
                      'picture', COALESCE(g.updated_at, CASE WHEN c.id IS NULL THEN 0 END),
                      'hidden', c.id IS NOT NULL AND h.id IS NOT NULL)
               FROM p.{kind}_adboards a
               LEFT JOIN p.created c ON c.kind = 'adboard' AND c.id = a.adboard_id
               LEFT JOIN p.hidden h ON h.kind = 'adboard' AND h.id = a.adboard_id
               LEFT JOIN p.fields f ON f.kind = 'adboard' AND f.id = c.id AND f.field = 'name'
               LEFT JOIN p.pictures g ON g.kind = 'adboard' AND g.id = a.adboard_id AND g.slot = '{ADBOARD_PICTURE}'
               WHERE a.{kind}_id = {alias}.id)"""


def _board(text: str | None) -> dict | None:
    if not text:
        return None
    out = json.loads(text)
    return {**out, 'is_new': bool(out['is_new']), 'hidden': bool(out['hidden'])}


def _search(column: str, q: str, params: dict) -> str:
    words = catalog.fold(q).split()
    parts = []
    for i, w in enumerate(words[:8]):
        params[f'w{i}'] = f'%{w}%'
        parts.append(f'{column} LIKE :w{i}')
    return ' AND '.join(parts)


PAGE_IDS = 'SELECT id FROM page_ids'  # the ids of the page being read (_page), for its `whole`


def _page(con, select: str, where: list[str], params: dict, sorts: dict[str, str], sort: str | None,
          direction: str | None, default: tuple[str, str], page_no: int, size, new_first: bool = False,
          tie: str = 'id', whole: str | None = None, tables=(), page_tables=()) -> dict:
    """One page of `select`, filtered, ordered, counted and cut by the database in one query. With `new_first` (the select has an
    `is_new` column) the user's created items come before the game's, and the game's edited ones (with an `edited`
    column) before the untouched, whatever the sort, and `own_count` says how many lines, across every page, are of the
    project (created, or edited when the select has an `edited` column): what the list's checkboxes can pick. Their
    ids only come when asked for: size OWN_IDS = no page, just `own_ids`. tie: the order of equal ones. whole: the
    select of the page's lines (every column, the ones the order uses among them), when `select` has only what the
    filters and the order need. tables: the common tables (`name AS (select)`) both read; page_tables: the ones only
    `whole` does, made of the page's ids."""
    key, default_dir = default
    if sort in sorts:
        key = sort
        default_dir = 'asc' if sort in ('name', 'league', 'team', 'nationality', 'country') else 'desc'
    desc = (direction or default_dir) == 'desc'
    clause = f"WHERE {' AND '.join(where)}" if where else ''
    edited = ' AS edited' in select
    mine = ('is_new OR edited' if edited else 'is_new') if new_first else '0'
    if size is OWN_IDS:
        return {'items': [], 'own_ids': [r[0] for r in con.execute(
            f'SELECT id FROM ({select} {clause}) WHERE {mine}', params)]}
    size = size if size in PAGE_SIZES or size is EVERY else DEFAULT_PAGE_SIZE
    # created first, then the game's the project edited ("was original"), then the untouched ones
    first = ('is_new DESC, edited DESC, ' if edited else 'is_new DESC, ') if new_first else ''
    order = f'{first}({sorts[key]}) IS NULL, {sorts[key]} {"DESC" if desc else "ASC"}, {tie}'

    def read(number: int) -> list[dict]:
        # the database orders and cuts the ids first, so it works out the whole line only of the page's; the counts
        # are of every line the filters let through, before the cut
        return [dict(r) for r in con.execute(f"""
            WITH {''.join(f'{table}, ' for table in tables)}page_ids AS MATERIALIZED (
                SELECT id, COUNT(*) OVER () AS total, SUM({mine}) OVER () AS own FROM ({select} {clause})
                ORDER BY {order} LIMIT :limit OFFSET :offset){''.join(f', {table}' for table in page_tables)}
            SELECT *, (SELECT total FROM page_ids) AS _total, (SELECT own FROM page_ids) AS _own
            FROM ({whole or select}) WHERE id IN ({PAGE_IDS}) ORDER BY {order}""",
            {**params, 'limit': size or -1, 'offset': (number - 1) * (size or 0)})]
    page_no = max(1, page_no)
    rows = read(page_no)
    if not rows and page_no > 1:  # past the end (the list got shorter): its last page
        total = con.execute(
            f"{'WITH ' + ', '.join(tables) if tables else ''} SELECT COUNT(*) FROM ({select} {clause})",
            params).fetchone()[0]
        page_no = max(1, math.ceil(total / size)) if size else 1
        rows = read(page_no)
    total, own = (rows[0]['_total'], rows[0]['_own']) if rows else (0, 0)
    pages = max(1, math.ceil(total / size)) if size else 1
    items = [{k: v for k, v in r.items() if k not in ('_total', '_own')} for r in rows]
    out = {'items': items, 'total': total, 'page': page_no, 'size': size, 'pages': pages,
           'sort': key, 'dir': 'desc' if desc else 'asc'}
    if new_first:
        out['own_count'] = own
    return out


# ---- lists ----------------------------------------------------------------------------------------------------------

def leagues(con, lang: str, q='', sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
            country: int | None = None, ids: list[int] | None = None, level: int | None = None,
            origin: str | None = None, status: str | None = None) -> dict:
    params: dict = {'lang': lang}
    select = f"""SELECT l.id, {_league_name()} AS name, l.db_name, l.level, l.country_id,
                 (SELECT {_country_name()} FROM v_nations n WHERE n.id = l.country_id) AS country, l.has_logo, l.is_new,
                 (SELECT COUNT(*) FROM v_league_teams WHERE league_id = l.id) AS team_count,
                 {_edited('league', 'l')} AS edited, {_dates('league', 'l')}, l.search AS search,
                 {_flag('hidden', 'league', 'l')} AS hidden,
                 COALESCE((SELECT g.country_id FROM leagues g WHERE g.id = l.id) IN (0, {', '.join(map(str, fifa14.UNLISTED_NATIONS))}), 0) AS game_hidden,
                 (SELECT value FROM p.fields WHERE kind = 'league' AND id = l.id AND field = 'extra_countries')
                     AS extra_countries,
                 (SELECT value FROM p.fields WHERE kind = 'league' AND id = l.id AND field = 'hidden_in_countries')
                     AS hidden_in_countries,
                 (SELECT updated_at FROM p.pictures WHERE kind = 'league' AND id = l.id AND slot = 'logo') AS own_logo,
                 {_board_json('league', 'l')} AS adboard, {_hidden_by_countries('l')} AS hidden_by_countries
                 FROM v_leagues l"""
    where = []
    if country is not None:
        params['country'] = country
        where.append(_in_country('l', ':country'))
    if ids is not None:  # these leagues only (a list the page is editing)
        listed = ','.join(str(int(i)) for i in ids) or 'NULL'
        where.append(f'l.id IN ({listed})')
    if q.strip():
        where.append(_search('fold(name) || \' \' || search', q, params))
    if level is not None:
        params['level'] = level
        where.append('level = :level')
    # the same origin and status filters as the countries list
    if origin == 'project':
        where.append('(is_new = 1 OR edited)')
    elif origin == 'original':
        where.append('is_new = 0')
    if status == 'visible':
        where.append('NOT (hidden OR game_hidden)')
    elif status == 'hidden':
        where.append('(hidden OR game_hidden)')
    elif status == 'listed':  # the ones the game lists, hidden by the user or not (a country's Add league dialog)
        where.append('NOT game_hidden')
    group = _origin_group(origin, where)
    sorts = {'name': 'fold(name)', 'id': 'id', 'level': 'level', 'country': 'fold(country)',
             'team_count': 'team_count', 'created_at': 'created_at',
             'updated_at': 'updated_at'}
    out = _page(con, select, where, params, sorts, sort, direction, ('name', 'asc'), page, size, new_first=not group)
    for r in out['items']:
        r.pop('search', None)
        r['edited'] = bool(r['edited'])
        r['is_new'] = bool(r['is_new'])
        r['hidden'] = bool(r['hidden'])
        r['game_hidden'] = bool(r['game_hidden'])  # the game itself never lists it
        r['extra_countries'] = json.loads(r['extra_countries']) if r['extra_countries'] else []
        r['hidden_in_countries'] = json.loads(r['hidden_in_countries']) if r['hidden_in_countries'] else []
        r['has_logo'] = bool(r['has_logo'] or r['own_logo'])
        r['hidden_by_countries'] = bool(r['hidden_by_countries'])
        r['adboard'] = _board(r['adboard'])  # the league's board (None = the game's boards)
    return out


def _origin_group(origin: str | None, where: list[str]) -> bool:
    """One group of an "add" dialog: `new` = the created items, `game` = the game's (edited or not). True = it is one,
    so the list has no created items to put first nor own ids to give."""
    if origin not in ('new', 'game'):
        return False
    where.append('is_new = 1' if origin == 'new' else 'is_new = 0')
    return True


def _kit_count_sql(alias: str = 't') -> str:
    """How many kits the team has, by the rule of team_kits(): the kits the user set, the game's kit files of the
    team (or of the team a created copy starts from), and the three generic kits of a team made from scratch."""
    copy_of = f'(SELECT s.template FROM p.team_sources s WHERE s.team_id = {alias}.id AND s.copy = 1)'
    return f"""(SELECT COUNT(*) FROM (
        SELECT kind FROM p.team_kits WHERE team_id = {alias}.id
        UNION SELECT kind FROM team_kits
              WHERE team_id = (CASE WHEN {alias}.is_new THEN {copy_of} ELSE {alias}.id END)
        UNION SELECT value FROM json_each('[0, 1, 2]') WHERE {alias}.is_new AND {copy_of} IS NULL))"""


def teams(con, lang: str, q='', league: int | None = None, edited: bool | None = None, sort=None, direction=None,
          page=1, size=DEFAULT_PAGE_SIZE, only: int | None = None, ids: list[int] | None = None,
          origin: str | None = None) -> dict:
    params: dict = {'lang': lang}
    select = f"""SELECT t.id, {_team_name('full')} AS name, {_team_name('abbr15')} AS abbr15,
                 {_team_name('abbr3')} AS abbr3, t.overall, t.attack, t.midfield, t.defense, t.color, t.has_crest,
                 {_team_colors_sql()},
                 t.national_of, {_first_league()} AS league_id,
                 (SELECT {_league_name('l')} FROM v_leagues l WHERE l.id = {_first_league()}) AS league,
                 (SELECT COUNT(*) FROM v_team_players WHERE team_id = t.id) AS player_count,
                 {_kit_count_sql()} AS kit_count,
                 {_edited('team', 't')} AS edited, {_dates('team', 't')},
                 {_flag('hidden', 'team', 't')} AS hidden, t.is_new,
                 (SELECT updated_at FROM p.pictures WHERE kind = 'team' AND id = t.id AND slot = 'crest') AS own_crest,
                 t.search AS search
                 FROM v_teams t"""
    where = []
    if only is not None:
        params['only'] = only
        where.append('id = :only')
    if ids is not None:  # these teams only (a list the page is editing)
        listed = ','.join(str(int(i)) for i in ids) or 'NULL'
        where.append(f'id IN ({listed})')
    if league is not None:
        params['league'] = league
        where.append('id IN (SELECT team_id FROM v_league_teams WHERE league_id = :league)')
    if edited is not None:
        where.append('edited = 1' if edited else 'edited = 0')
    if q.strip():
        where.append(_search("fold(name) || ' ' || fold(abbr15) || ' ' || search", q, params))
    group = _origin_group(origin, where)
    sorts = {'name': 'fold(name)', 'id': 'id', 'overall': 'overall', 'league': 'fold(league)',
             'player_count': 'player_count', 'kit_count': 'kit_count', 'created_at': 'created_at',
             'updated_at': 'updated_at'}
    out = _page(con, select, where, params, sorts, sort, direction, ('name', 'asc'), page, size, new_first=not group)
    for r in out['items']:
        r.pop('search', None)
        r['color'] = json.loads(r['color']) if r['color'] else None
        r['colors'] = [c for c in (json.loads(r.pop(f'color{n}') or 'null') for n in (1, 2, 3))
                       if c and None not in c]
        r['has_crest'] = bool(r['has_crest'])
        r['edited'] = bool(r['edited'])
        r['hidden'] = bool(r['hidden'])
        r['is_new'] = bool(r['is_new'])
    return out


def players(con, lang: str, q='', team: int | None = None, position: int | None = None, sort=None, direction=None,
            page=1, size=DEFAULT_PAGE_SIZE, origin: str | None = None, status: str | None = None,
            face: str | None = None) -> dict:
    params: dict = {'lang': lang}
    columns = {
        'id': 'pl.id', 'name': _player_name(), 'overall': 'pl.overall',
        'potential': 'pl.potential', 'position': 'pl.position', 'birthdate': 'pl.birthdate', 'height': 'pl.height',
        'nationality': 'pl.nationality',
        'nationality_name': f'(SELECT {_country_name()} FROM v_nations n WHERE n.id = pl.nationality)',
        'has_photo': 'pl.has_photo', 'has_face': _real_face('pl'), 'team_id': 'cl.team_id',
        'team': f"(SELECT {_team_name('abbr15')} FROM v_teams t WHERE t.id = cl.team_id)",
        'edited': _edited('player', 'pl'), 'created_at': _date('player', 'pl', 'created_at'),
        'updated_at': _date('player', 'pl', 'updated_at'), 'is_new': 'pl.is_new',
        'hidden': _flag('hidden', 'player', 'pl'), 'search_all': f"pl.search || ' ' || fold({_player_name()})"}

    def rows(names, only: str = '') -> str:
        """The select of these columns; only: an SQL list of ids, to look up nothing of the other players."""
        club = f"""LEFT JOIN (SELECT tp.player_id, MIN(tp.team_id) AS team_id FROM v_team_players tp
                              WHERE {f'tp.player_id IN ({only}) AND' if only else ''}
                                    tp.team_id IN (SELECT id FROM v_teams WHERE national_of IS NULL)
                              GROUP BY tp.player_id) cl ON cl.player_id = pl.id""" if 'team' in names else ''
        return (f"SELECT {', '.join(f'{columns[n]} AS {n}' for n in names)} FROM v_players pl {club} "
                f"{f'WHERE pl.id IN ({only})' if only else ''}")
    where = []
    if team is not None:
        params['team'] = team
        where.append('id IN (SELECT player_id FROM v_team_players WHERE team_id = :team)')
    if position is not None:
        params['position'] = position
        where.append('position = :position')
    if origin == 'project':
        where.append('is_new = 1')
    elif origin == 'original':
        where.append('is_new = 0')
    if status == 'edited':
        where.append('edited = 1')
    if face in ('yes', 'no'):  # with / without a real face (the game's, a pack's or another player's)
        where.append(f"has_face = {1 if face == 'yes' else 0}")
    if q.strip():
        where.append(_search('search_all', q, params))
    group = _origin_group(origin, where)
    sorts = {'name': 'fold(name)', 'id': 'id', 'overall': 'overall', 'potential': 'potential',
             'position': 'position', 'team': 'fold(team)', 'height': 'height', 'birthdate': 'birthdate',
             'created_at': 'created_at', 'updated_at': 'updated_at'}
    # what the filters and the order read of every player; the rest only of the page's
    asked = set(re.findall(r'\w+', ' '.join([*where, sorts.get(sort) or sorts['overall']])))
    light = rows([n for n in columns if n in asked or n in ('id', 'is_new', 'edited')])
    whole = rows([n for n in columns if n != 'search_all'], PAGE_IDS)
    out = _page(con, light, where, params, sorts, sort, direction, ('overall', 'desc'), page, size,
                new_first=not group, whole=whole)
    for r in out['items']:
        for key in ('has_photo', 'has_face', 'edited', 'is_new', 'hidden'):
            r[key] = bool(r[key])
        r['position_name'] = fifa14.position_name(r['position'])
    return out


# ---- details --------------------------------------------------------------------------------------------------------

def languages(con) -> list[str]:
    return [r[0] for r in con.execute('SELECT code FROM languages ORDER BY code')]


def _names(con, kind: str, oid: int) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for r in con.execute('SELECT key, lang, text FROM names WHERE kind = ? AND id = ?', (kind, oid)):
        out.setdefault(r['key'], {})[r['lang']] = r['text']
    return out


def _project_fields(con, kind: str, oid: int) -> dict:
    return {r['field']: json.loads(r['value'])
            for r in con.execute('SELECT field, value FROM p.fields WHERE kind = ? AND id = ?', (kind, oid))}


def _project_names(con, kind: str, oid: int) -> dict[str, dict[str, str]]:
    table, column = {'team': ('team_names', 'team_id'), 'league': ('league_names', 'league_id'),
                     'country': ('country_names', 'country_id'), 'stadium': ('stadium_names', 'stadium_id')}[kind]
    out: dict[str, dict[str, str]] = {}
    for r in con.execute(f'SELECT key, lang, text FROM p.{table} WHERE {column} = ?', (oid,)):
        out.setdefault(r['key'], {})[r['lang']] = r['text']
    return out


def _refs(con, lang: str, kind: str, *forms: dict) -> dict[str, dict[int, str]]:
    """The names of the countries and teams the form's fields point at: {'nation': {id: name}, 'team': {id: name}}."""
    wanted: dict[str, set[int]] = {'nation': set(), 'team': set()}
    for spec in fields.SPECS[kind]:
        found = wanted.get('nation' if spec.kind == 'nations' else spec.kind)
        if found is None:
            continue
        for form in forms:
            value = form.get(spec.name)
            found.update(v for v in (value if isinstance(value, list) else [value]) if isinstance(v, int))
    out = {}
    for ref, view, name in (('nation', 'v_nations', _country_name('x')), ('team', 'v_teams', _team_name('full', 'x'))):
        out[ref] = {r[0]: r[1] for r in con.execute(
            f'SELECT x.id, {name} FROM {view} x WHERE x.id IN (SELECT value FROM json_each(:ids))',
            {'lang': lang, 'ids': json.dumps(sorted(wanted[ref]))})} if wanted[ref] else {}
    return out


def _form(con, lang: str, kind: str, oid: int, raw: dict, names: dict | None = None) -> dict:
    """What an edit screen needs: the field specs, the game's values and the project's, and the names of what they point
    at (`refs`)."""
    values, saved = fields.original_values(kind, raw, names), _project_fields(con, kind, oid)
    return {'fields': fields.specs(kind), 'values': values, 'saved': saved,
            'refs': _refs(con, lang, kind, values, saved),
            'edited': bool(con.execute('SELECT 1 FROM p.edited WHERE kind = ? AND id = ?', (kind, oid)).fetchone())}


def team(con, lang: str, tid: int) -> dict | None:
    row = con.execute('SELECT * FROM v_teams WHERE id = ?', (tid,)).fetchone()
    if not row:
        return None
    head = teams(con, lang, only=tid)['items'][0]
    saved = _project_names(con, 'team', tid)
    raw = json.loads(row['raw'] or '{}')
    roster = [dict(r) for r in con.execute(
        f"""SELECT pl.id, {_player_name()} AS name, pl.overall, pl.position, tp.jersey, tp.position AS link_position,
                  COALESCE({_saved('player', 'pl', 'name.jersey')}, pl.jersey_name, {_saved('player', 'pl', 'name.last')},
                           pl.last, pl.name) AS back_name,
                  pl.has_photo, pl.is_new, {_edited('player', 'pl')} AS edited, tp.ord, tp.hidden,
                  {_real_face('pl')} AS has_face,
                  {_flag('hidden', 'player', 'pl')} AS player_hidden
           FROM v_team_players tp JOIN v_players pl ON pl.id = tp.player_id WHERE tp.team_id = ?
           ORDER BY tp.ord, tp.position, pl.overall DESC""", (tid,))]
    for r in roster:
        r['position_name'] = fifa14.position_name(r['position'])
        r['link_position_name'] = fifa14.position_name(r['link_position'])
        r['has_photo'] = bool(r['has_photo'])
        # a real face: the one the project gave him (a pack's or another player's), else the game's own one
        r['has_face'] = bool(r['has_face'])
        r['is_new'] = bool(r['is_new'])
        r['edited'] = bool(r['edited'])
        r['hidden'] = bool(r['hidden'])
        r['player_hidden'] = bool(r['player_hidden'])  # the player is out of the patch everywhere
    # its leagues, whole as in their list, and whether the team is out of the patch in each (`hidden_here`)
    hidden_here = dict(con.execute('SELECT league_id, hidden FROM v_league_teams WHERE team_id = ?', (tid,)).fetchall())
    leagues_of = leagues(con, lang, ids=list(hidden_here), sort='id', direction='asc', size=EVERY)['items'] \
        if hidden_here else []
    for r in leagues_of:
        r['hidden_here'] = bool(hidden_here[r['id']])
    leagues_of.sort(key=lambda r: r['id'])
    source = con.execute('SELECT template, copy FROM p.team_sources WHERE team_id = ?', (tid,)).fetchone()
    template = source['template'] if source else (MODEL_TEAM if head['is_new'] else tid)  # None: from scratch
    copied = bool(source['copy']) if source else not head['is_new']
    look_from = template if copied else None  # where the crest and kits come from when the user set none
    form = _form(con, lang, 'team', tid, raw)
    # the stadium: the one the user chose, else the game's (a created team: the one of the team it starts from)
    stadium_links = [dict(r) for r in con.execute(
        'SELECT stadium_id, custom_name FROM v_team_stadiums WHERE team_id = ? ORDER BY stadium_id', (tid,))]
    own = con.execute('SELECT base FROM formations WHERE team_id = ? AND generic = 0', (template,)).fetchone()
    form['values']['formation'] = own['base'] if own else None
    game_national = con.execute('SELECT national_of FROM teams WHERE id = ?', (tid,)).fetchone()
    form['values']['national_of'] = game_national[0] if game_national else None  # the game's (nations.teamid)
    return {**head, 'db_name': row['db_name'], 'name_keys': TEAM_NAME_KEYS, 'languages': languages(con),
            'stadium_ids': [r['stadium_id'] for r in stadium_links],
            'stadium_changed': con.execute('SELECT 1 FROM p.team_stadiums WHERE team_id = ?', (tid,)).fetchone() is not None,
            # the game's stadium of the team (a created team: the one of the team it starts from): "back to the game's"
            'game_stadium_id': (con.execute('SELECT MIN(stadium_id) FROM team_stadiums WHERE team_id = ?',
                                            (template if head['is_new'] else tid,)).fetchone() or [None])[0],
            'stadium_custom_name': next((r['custom_name'] for r in stadium_links if r['custom_name']), None),
            # a team made from scratch: what it still needs to enter the patch (Project.missing_team_parts)
            'blank': bool(head['is_new'] and source and source['template'] is None and not copied),
            'original_names': {} if head['is_new'] else _names(con, 'team', tid), 'saved_names': saved,
            'roster': roster, 'roster_changed': con.execute(
                'SELECT 1 FROM p.team_rosters_set WHERE team_id = ?', (tid,)).fetchone() is not None,
            'leagues': leagues_of, 'template': template if head['is_new'] else None, 'copied': copied,
            'formations': formations(con, lang, own=True), 'kits': team_kits(con, tid, look_from, bool(head['is_new'])),
            'adboard': linked_board(con, 'team', tid),
            'max_squad': fifa14.MAX_SQUAD, **form, 'raw': raw}


def team_slots(con, team_ids: list[int]) -> dict[int, list[int]]:
    """{team: the 11 lineup positions of its formation (the one saved for it, else its own)}, in one query."""
    out = {}
    for r in con.execute(f"""
            SELECT chosen.team_id, d.value AS columns, g.positions FROM (
                SELECT i.value AS team_id, COALESCE(json_extract(f.value, '$'), o.base) AS formation
                FROM json_each(:ids) i
                LEFT JOIN p.fields f ON f.kind = 'team' AND f.id = i.value AND f.field = 'formation'
                LEFT JOIN p.created c ON c.kind = 'team' AND c.id = i.value
                LEFT JOIN p.team_sources s ON s.team_id = i.value
                LEFT JOIN formations o ON o.generic = 0 AND o.team_id = CASE
                    WHEN s.team_id IS NOT NULL THEN s.template WHEN c.id IS NOT NULL THEN {MODEL_TEAM} ELSE i.value END
            ) chosen
            LEFT JOIN formations g ON g.generic = 1 AND g.formation_id = chosen.formation
            LEFT JOIN p.fields d ON d.kind = 'formation' AND d.id = chosen.formation AND d.field = 'columns'""",
            {'ids': json.dumps(list(team_ids))}):
        # a formation of the project has a drawing (`columns`), one of the game its positions
        out.setdefault(r['team_id'], formation.positions_of(json.loads(r['columns'])) if r['columns'] else
                       json.loads(r['positions']) if r['positions'] else [])
    return out


def _formation_name(lang: str | None) -> str:
    """SQL of the name the game shows for a generic formation (alias f): its full name in the language ("4-3-3
    Attack"), else in English, else its formationname ("4-3-3")."""
    return f"""COALESCE(
        (SELECT text FROM names WHERE kind = 'formation' AND id = f.formation_id AND key = 'full' AND lang = :lang),
        (SELECT text FROM names WHERE kind = 'formation' AND id = f.formation_id AND key = 'full'
         AND lang = '{FALLBACK_LANG}'),
        f.name)"""


def _spots(columns: dict) -> list[list[float]]:
    """Where each of the 11 slots stands on the pitch, as the Formations screen draws it: [depth, side] (offset<i>y,
    offset<i>x, 0-1; own goal at depth 0)."""
    return [[columns.get(f'offset{i}y', 0.5), columns.get(f'offset{i}x', 0.5)] for i in range(formation.STARTERS)]


def formation_page(con, lang: str | None, q='', origin: str | None = None, sort=None, direction=None, page=1,
                   size=DEFAULT_PAGE_SIZE) -> dict:
    """A page of the formations: the user's (f14mod.formation, the Formations screen) and the game's 33 as one table.
    Each: id, name (as the game shows it), positions (11 position codes), spots (_spots), is_new, hidden, teams (how
    many the user gave it to). The filters are the route's (formation_routes.pick_formations)."""
    # what a drawing leaves out is its base's (`row`); json_extract of a text is the text, of an object its JSON
    drawn = ', '.join(f"json_extract(d.value, '$.position{i}')" for i in range(formation.STARTERS))
    select = f"""SELECT * FROM (
        SELECT a.*, COALESCE(t.teams, 0) AS teams FROM (
            SELECT f.formation_id AS id, 0 AS is_new, 0 AS hidden, {_formation_name(lang)} AS name, f.positions,
                   f.row, NULL AS columns FROM formations f WHERE f.generic = 1
            UNION ALL
            SELECT c.id, 1, {_flag('hidden', 'formation', 'c')}, COALESCE({_saved('formation', 'c', 'name')}, ''),
                   json_array({drawn}), g.row, d.value
            FROM p.created c
            JOIN p.fields d ON d.kind = 'formation' AND d.id = c.id AND d.field = 'columns'
                 AND d.value NOT IN ('{{}}', 'null')
            LEFT JOIN formations g ON g.generic = 1 AND g.formation_id = {_saved('formation', 'c', 'base')}
            WHERE c.kind = 'formation') a
        LEFT JOIN (SELECT json_extract(value, '$') AS formation, COUNT(*) AS teams FROM p.fields
                   WHERE kind = 'team' AND field = 'formation' GROUP BY 1) t ON t.formation = a.id)"""
    params: dict = {'lang': lang}
    if q.strip():
        params['codes'] = json.dumps(fifa14.POSITIONS)
    where = _found("name || ' ' || id || ' ' || (SELECT group_concat(json_extract(:codes, '$[' || value || ']'), ' ') "
                   'FROM json_each(positions) WHERE key > 0)', q, params)  # (the first is always the goalkeeper)
    if origin in ITEM_ORIGINS and origin != 'edited':
        where.append(ITEM_ORIGINS[origin])
    sorts = {'name': 'natural(name)', 'id': 'id', 'teams': 'teams'}
    out = _page_of_items(con, select, where, params, sorts, sort, direction, page, size, ('name',))
    for r in out['items']:
        row, columns = json.loads(r.pop('row') or '{}'), json.loads(r.pop('columns') or '{}')
        r.update(positions=json.loads(r['positions']), spots=_spots({**row, **columns}), is_new=bool(r['is_new']),
                 hidden=bool(r['hidden']))
    return out


def formations(con, lang: str | None = None, own: bool = False) -> list[dict]:
    """The game's 33 formations by name (formation_page's lines); own: after the ones the user created (any team may
    take one)."""
    every = formation_page(con, lang, size=EVERY)['items']
    game = [{k: v for k, v in f.items() if k not in ('is_new', 'hidden')} for f in every if not f['is_new']]
    return sorted(game, key=lambda f: (f['name'], f['id'])) + ([f for f in every if f['is_new']] if own else [])


def formation_row(con, fid: int, lang: str | None = None) -> dict | None:
    """One of the game's 33 formations whole: {id, name, positions, columns (f14mod.formation.COLUMNS)}."""
    r = con.execute(f'SELECT f.*, {_formation_name(lang)} AS shown FROM formations f '
                    'WHERE generic = 1 AND formation_id = :fid', {'lang': lang, 'fid': fid}).fetchone()
    if r is None:
        return None
    return {'id': fid, 'name': r['shown'], 'positions': json.loads(r['positions']),
            'columns': json.loads(r['row'] or '{}')}


def team_kits(con, tid: int, look_from: int | None, is_new: bool) -> list[dict]:
    """Each kit type of a team: the user's choice (`config`, with which pictures it has) or where it comes from
    without one: the game's file of the team (or of the team it copies), or, for a team made from scratch, the
    default generic kit."""
    saved = {r['kind']: json.loads(r['config']) for r in con.execute(
        'SELECT kind, config FROM p.team_kits WHERE team_id = ?', (tid,))}
    pictures = {r['slot']: r['updated_at'] for r in con.execute(
        "SELECT slot, updated_at FROM p.pictures WHERE kind = 'team' AND id = ? AND slot LIKE 'kit%'", (tid,))}
    game_kinds = {r[0] for r in con.execute('SELECT kind FROM team_kits WHERE team_id = ?', (look_from or tid,))} \
        if look_from or not is_new else set()
    # the name and numbers the kit has now: its teamkits row (a created team's are its model's; a kit type the team
    # lacks starts from its home kit's)
    source = con.execute('SELECT template FROM p.team_sources WHERE team_id = ?', (tid,)).fetchone()
    row_of = tid if not is_new else (source[0] if source else MODEL_TEAM)
    prints = {r['kind']: json.loads(r['print']) for r in con.execute(
        'SELECT kind, print FROM kit_print WHERE team_id = ?', (row_of,))}
    out = []
    for kind in KIT_KINDS:
        own = {part: pictures.get(f'kit{kind}_{part}') for part in ('jersey', 'shorts', 'mini', 'crest')}
        current = prints.get(kind) or prints.get(0) or {}
        if kind in saved:
            out.append({'kind': kind, 'config': saved[kind], 'pictures': own, 'default': None, 'print': current})
        elif kind in game_kinds:
            out.append({'kind': kind, 'config': None, 'pictures': own, 'default': 'game', 'print': current})
        elif is_new and not look_from and kind in (0, 1, 2):
            out.append({'kind': kind, 'config': None, 'pictures': own, 'default': 'generic', 'print': current})
        elif kind in MAIN_KITS:
            out.append({'kind': kind, 'config': None, 'pictures': own, 'default': None, 'print': current})
    return out


def kit_fonts(con) -> dict:
    """The game's name fonts ({id, name}), number fonts ({font: [colors]}) and the color each number color shows."""
    out: dict = {'name': [], 'number': {}, 'colors': []}
    for r in con.execute('SELECT * FROM kit_fonts ORDER BY kind, font, color'):
        if r['kind'] == 'name':
            out['name'].append({'id': r['font'], 'name': r['name']})
        else:
            out['number'].setdefault(r['font'], []).append(r['color'])
            if r['font'] == 1 and r['ink']:
                out['colors'].append({'id': r['color'], 'rgb': json.loads(r['ink'])})
    return out


def kit_models(con) -> list[int]:
    """The game's generic mask kits (red = color 1, green = color 2)."""
    return [r[0] for r in con.execute('SELECT team_id FROM team_kits WHERE kind = 0 AND team_id BETWEEN ? AND ? '
                                      'ORDER BY team_id', (MASKS.start, MASKS.stop - 1))]


def free_team_id(con, first: int = fifa14.FIRST_FREE_TEAM) -> int | None:
    """The first team id the game and the project do not use (nor any file named after it), up to the highest id the
    game takes (fifa14.MAX_TEAM_ID); None when none is left."""
    used = {r[0] for r in con.execute('SELECT id FROM v_teams')} | {r[0] for r in con.execute(
        'SELECT team_id FROM team_kits WHERE team_id >= ?', (first,))}
    return next((tid for tid in range(first, fifa14.MAX_TEAM_ID + 1) if tid not in used), None)


def league(con, lang: str, lid: int) -> dict | None:
    row = con.execute('SELECT * FROM v_leagues WHERE id = ?', (lid,)).fetchone()
    if not row:
        return None
    head = con.execute(f"""SELECT l.id, {_league_name()} AS name, l.level, l.country_id,
                           (SELECT {_country_name()} FROM v_nations n WHERE n.id = l.country_id) AS country, l.has_logo, l.is_new,
                           {_dates('league', 'l')}
                           FROM v_leagues l WHERE l.id = :lid""", {'lang': lang, 'lid': lid}).fetchone()
    raw = json.loads(row['raw'])
    if head['is_new']:  # the row the patch writes: a copy of the model league's row with the new league's values
        # (a game without the model league: another of its leagues, as the patch does)
        model = con.execute('SELECT raw FROM leagues ORDER BY id = ? DESC, id LIMIT 1',
                            (fifa14.TEMPLATE_LEAGUE,)).fetchone()
        if model and model['raw']:
            raw = json.loads(model['raw'])
            raw.update({k: v for k, v in fifa14.new_league_values(lid).items() if k in raw})
    original = _names(con, 'league', lid)
    team_ids = [r[0] for r in con.execute(
        'SELECT team_id FROM v_league_teams WHERE league_id = ? ORDER BY ord, team_id', (lid,))]
    hidden_team_ids = [r[0] for r in con.execute(
        'SELECT team_id FROM v_league_teams WHERE league_id = ? AND hidden = 1 ORDER BY ord, team_id', (lid,))]
    custom = con.execute('SELECT 1 FROM p.league_members_set WHERE league_id = ?', (lid,)).fetchone() is not None
    game_team_ids = [] if head['is_new'] else [r[0] for r in con.execute(
        'SELECT team_id FROM league_teams WHERE league_id = ? ORDER BY team_id', (lid,))]
    in_league = set(team_ids)
    team_rows = teams(con, lang, ids=list(in_league | set(game_team_ids)), size=EVERY)['items']
    own_pictures = {r[0]: r[1] for r in con.execute(
        "SELECT slot, updated_at FROM p.pictures WHERE kind = 'league' AND id = ?", (lid,))}
    own_logo = (own_pictures['logo'],) if 'logo' in own_pictures else None
    hidden = con.execute("SELECT 1 FROM p.hidden WHERE kind = 'league' AND id = ?", (lid,)).fetchone() is not None
    extra = con.execute("SELECT value FROM p.fields WHERE kind = 'league' AND id = ? AND field = 'extra_countries'",
                        (lid,)).fetchone()
    shown_in = [c for c in dict.fromkeys([head['country_id'], *(json.loads(extra[0]) if extra else [])]) if c]
    countries_hidden = {r[0] for r in con.execute("SELECT id FROM p.hidden WHERE kind = 'country'")}
    hidden_here = con.execute("SELECT value FROM p.fields WHERE kind = 'league' AND id = ? "
                              "AND field = 'hidden_in_countries'", (lid,)).fetchone()
    countries_hidden |= set(json.loads(hidden_here[0])) if hidden_here else set()  # left out of the patch there
    game_country = con.execute('SELECT country_id FROM leagues WHERE id = ?', (lid,)).fetchone()
    return {**dict(head), 'db_name': row['db_name'], 'is_new': bool(head['is_new']),
            'has_logo': bool(row['has_logo']) or own_logo is not None, 'game_has_logo': bool(row['has_logo']),
            'own_logo': own_logo[0] if own_logo else None, 'own_pictures': own_pictures, 'hidden': hidden, 'game_team_ids': game_team_ids,
            'game_hidden': game_country is not None and game_country[0] in (0, *fifa14.UNLISTED_NATIONS),
            # every country the league shows in is hidden in the game (or the league is hidden in it): the league is
            # hidden too
            'hidden_by_countries': bool(shown_in) and all(c in countries_hidden for c in shown_in),
            'names': original, 'original_names': original, 'saved_names': _project_names(con, 'league', lid),
            'name_keys': LEAGUE_NAME_KEYS, 'languages': languages(con), 'team_ids': team_ids,
            'hidden_team_ids': hidden_team_ids,
            'teams_changed': custom, 'teams': [r for r in team_rows if r['id'] in in_league],
            # the game's teams of the league the user took out of it ("the game's teams again" shows them before Save)
            'game_teams': [r for r in team_rows if r['id'] not in in_league],
            # the countries it shows in, whole as in their list
            'countries': countries(con, lang, ids=shown_in, size=EVERY)['items'] if shown_in else [],
            'adboard': linked_board(con, 'league', lid),
            **_form(con, lang, 'league', lid, raw), 'raw': raw}


def original_values(con, kind: str, oid: int) -> dict:
    """The `values` of the team, league or player screen (what a save leaves out when equal), without the rest of the
    screen: an import compares thousands of them. {} for another kind or an id the game and project lack."""
    view = {'team': 'v_teams', 'league': 'v_leagues', 'player': 'v_players'}.get(kind)
    row = con.execute(f'SELECT * FROM {view} WHERE id = ?', (oid,)).fetchone() if view else None
    if not row:
        return {}
    raw = json.loads(row['raw'] or '{}')
    if kind == 'player':
        names = {k: row[k] for k in ('first', 'last', 'common', 'jersey_name') if row[k]}
        out = fields.original_values('player', raw, names)
        if row['is_new']:  # as player()
            out.update({k: '' for k in fields.NAME_FIELDS})
            out['face'] = None
        return out
    if kind == 'league':
        if row['is_new']:  # as league()
            model = con.execute('SELECT raw FROM leagues ORDER BY id = ? DESC, id LIMIT 1',
                                (fifa14.TEMPLATE_LEAGUE,)).fetchone()
            if model and model['raw']:
                raw = json.loads(model['raw'])
                raw.update({k: v for k, v in fifa14.new_league_values(oid).items() if k in raw})
        return fields.original_values('league', raw)
    out = fields.original_values('team', raw)  # as team()
    source = con.execute('SELECT template FROM p.team_sources WHERE team_id = ?', (oid,)).fetchone()
    template = source['template'] if source else (MODEL_TEAM if row['is_new'] else oid)
    own = con.execute('SELECT base FROM formations WHERE team_id = ? AND generic = 0', (template,)).fetchone()
    out['formation'] = own['base'] if own else None
    game_national = con.execute('SELECT national_of FROM teams WHERE id = ?', (oid,)).fetchone()
    out['national_of'] = game_national[0] if game_national else None
    return out


def player(con, lang: str, pid: int) -> dict | None:
    row = con.execute(f'SELECT pl.*, {_player_name()} AS shown FROM v_players pl WHERE pl.id = :pid',
                      {'pid': pid}).fetchone()
    if not row:
        return None
    raw = json.loads(row['raw'] or '{}')
    names = {k: row[k] for k in ('first', 'last', 'common', 'jersey_name') if row[k]}
    links = [dict(r) for r in con.execute(
        f"""SELECT t.id, {_team_name('abbr15')} AS name, tp.jersey, tp.position, tp.hidden, t.national_of, t.is_new,
                   {_flag('hidden', 'team', 't')} AS team_hidden,
                   (SELECT COUNT(*) FROM v_team_players x WHERE x.team_id = t.id AND x.hidden = 0) AS squad_size
            FROM v_team_players tp JOIN v_teams t ON t.id = tp.team_id WHERE tp.player_id = :pid
            ORDER BY t.national_of IS NOT NULL, tp.ord, t.id""",
        {'lang': lang, 'pid': pid})]
    slots = team_slots(con, [r['id'] for r in links])
    for r in links:
        r['position_name'] = fifa14.position_name(r['position'])
        r['hidden'] = bool(r['hidden'])
        r['team_hidden'] = bool(r['team_hidden'])  # the team is out of the patch everywhere
        r['is_new'] = bool(r['is_new'])
        r['slots'] = slots.get(r['id'], [])
    source = con.execute('SELECT template FROM p.player_sources WHERE player_id = ?', (pid,)).fetchone()
    form = _form(con, lang, 'player', pid, raw, names)
    is_new = bool(row['is_new'])
    if is_new:  # a created player starts empty: his names are his own
        form['values'].update({k: '' for k in fields.NAME_FIELDS})
        form['values']['face'] = None
    photo = con.execute("SELECT updated_at FROM p.pictures WHERE kind = 'player' AND id = ? AND slot = 'photo'",
                        (pid,)).fetchone()
    return {
        'id': pid, 'name': row['shown'], 'names': names, 'is_new': is_new,
        **dict(con.execute(f"SELECT {_dates('player', 'x')} FROM (SELECT :pid AS id) x", {'pid': pid}).fetchone()),
        'template': source['template'] if source else None,
        'hidden': bool(con.execute("SELECT 1 FROM p.hidden WHERE kind = 'player' AND id = ?", (pid,)).fetchone()),
        'overall': row['overall'], 'potential': row['potential'], 'position': row['position'],
        'position_name': fifa14.position_name(row['position']), 'birthdate': row['birthdate'],
        'height': row['height'], 'weight': raw.get('weight'), 'nationality': row['nationality'],
        'nationality_name': (con.execute(f'SELECT {_country_name()} FROM v_nations n WHERE n.id = :id',
                                         {'lang': lang, 'id': row['nationality']}).fetchone() or [None])[0],
        'has_photo': bool(row['has_photo']), 'own_photo': photo[0] if photo else None,
        'game_face': bool(raw.get('headclasscode') == 0) and not is_new,
        'attributes': {name: raw[col] for col, name in fifa14.ATTRIBUTES.items() if col in raw},
        'teams': links, 'max_squad': fifa14.MAX_SQUAD, **form, 'raw': raw,
    }


STADIUM_NAME_KEYS = list(fifa14.STADIUM_NAME_STRINGS)


def _stadium_language_name(alias: str = 's') -> str:
    """A stadium's text in the names language (StadiumName_<id>): the project's (language, then "All"), then the
    game's (language, then English)."""
    return f"""COALESCE(
        (SELECT text FROM p.stadium_names WHERE stadium_id = {alias}.id AND key = 'full' AND lang = :lang),
        (SELECT text FROM p.stadium_names WHERE stadium_id = {alias}.id AND key = 'full' AND lang = '*'),
        (SELECT text FROM names WHERE kind = 'stadium' AND id = {alias}.id AND key = 'full' AND lang = :lang),
        (SELECT text FROM names WHERE kind = 'stadium' AND id = {alias}.id AND key = 'full' AND lang = '{FALLBACK_LANG}'))"""


def _stadium_name(alias: str = 's') -> str:
    """A stadium's shown name: the database name first (the saved one, then the game's), as the extractor: it is the
    one the game shows (patches leave the StadiumName_ texts behind); then the language text."""
    return f"COALESCE(NULLIF({_saved('stadium', alias, 'name')}, ''), NULLIF({alias}.name, ''), {_stadium_language_name(alias)}, '#' || {alias}.id)"


def _stadium_value(alias: str, column: str) -> str:
    """One column of a stadium: the project's value, else the game's."""
    return f"COALESCE({_saved('stadium', alias, column)}, json_extract({alias}.raw, '$.{column}'))"


def stadiums(con, lang: str, q='', sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
             country: int | None = None, home: bool | None = None, origin: str | None = None,
             ids: list[int] | None = None) -> dict:
    params: dict = {'lang': lang}
    country_sql = _stadium_value('s', 'countrycode')
    home_sql = _stadium_value('s', 'hometeamid')
    select = f"""SELECT s.id, {_stadium_name()} AS name, {_stadium_language_name()} AS language_name,
                 {country_sql} AS country_id,
                 (SELECT {_country_name()} FROM v_nations n WHERE n.id = {country_sql}) AS country,
                 {home_sql} AS home_team_id,
                 (SELECT {_team_name('full')} FROM v_teams t WHERE t.id = {home_sql}) AS home_team,
                 {_stadium_value('s', 'capacity')} AS capacity,
                 (SELECT COUNT(*) FROM v_team_stadiums x WHERE x.stadium_id = s.id) AS team_count,
                 COALESCE((SELECT MIN(variant) FROM stadium_files f WHERE f.stadium_id = s.source
                           AND f.kind IN ('large', 'small')),
                          CASE WHEN s.is_new AND (EXISTS (SELECT 1 FROM p.pictures WHERE kind = 'stadium' AND id = s.id)
                               OR EXISTS (SELECT 1 FROM p.stadium_scene WHERE stadium_id = s.id
                                          AND name LIKE 'data/ui/%')) THEN 1 END) AS picture,
                 (EXISTS (SELECT 1 FROM p.stadium_scene WHERE stadium_id = s.id) OR EXISTS (
                     SELECT 1 FROM stadium_files f WHERE f.stadium_id = s.source AND f.kind = 'scene')) AS has_3d,
                 {_edited('stadium', 's')} AS edited, s.is_new, {_dates('stadium', 's')},
                 {_flag('hidden', 'stadium', 's')} AS hidden,
                 fold(COALESCE(s.name, '')) AS search,
                 (SELECT GROUP_CONCAT(text, ' ') FROM (
                     SELECT text FROM p.stadium_names WHERE stadium_id = s.id
                     UNION SELECT text FROM names WHERE kind = 'stadium' AND id = s.id)) AS all_names
                 FROM v_stadiums s"""
    where = []
    if ids is not None:
        where.append(f"id IN ({','.join(str(int(i)) for i in ids) or 'NULL'})")
    if q.strip():
        # every language's text, not only the shown one: a patch may rename the stadium in one language only
        where.append(_search("fold(name) || ' ' || fold(COALESCE(language_name, '')) || ' ' "
                             "|| fold(COALESCE(all_names, '')) || ' ' || id", q, params))
    if country is not None:
        params['country'] = country
        where.append('country_id = :country')
    if home is not None:
        where.append('home_team_id > 0' if home else 'COALESCE(home_team_id, 0) <= 0')
    if origin == 'project':
        where.append('(edited OR is_new)')
    elif origin == 'original':
        where.append('NOT edited AND NOT is_new')
    group = _origin_group(origin, where)
    sorts = {'name': 'fold(name)', 'id': 'id', 'country': 'fold(country)', 'capacity': 'capacity',
             'team_count': 'team_count', 'created_at': 'created_at',
             'updated_at': 'updated_at'}
    out = _page(con, select, where, params, sorts, sort, direction, ('name', 'asc'), page, size, new_first=not group)
    for r in out['items']:
        r.pop('search', None)
        r.pop('all_names', None)
        r['is_new'] = bool(r['is_new'])
        r['edited'] = bool(r['edited']) and not r['is_new']
        r['has_3d'] = bool(r['has_3d'])
        r['hidden'] = bool(r['hidden'])  # a created stadium left out of the patch (Hide)
    return out


def stadium(con, lang: str, sid: int, files, project=None) -> dict | None:
    """One stadium (the game's or one the user created) with the project's changes over it: names, capacity, year,
    country, home team, the times of day and weather it allows, its menu pictures and scene files (`files` = the
    game's files, to say where each one is and which times of day the 3D preview can show), and the edit form
    (`values` = the game's; a created stadium: the row of the stadium it starts from). `project` (a created stadium's
    own files) is needed for created stadiums."""
    row = con.execute('SELECT id, name, raw, is_new, source FROM v_stadiums WHERE id = ?', (sid,)).fetchone()
    if row is None:
        return None
    is_new = bool(row['is_new'])
    game_raw = json.loads(row['raw'] or '{}')
    saved = _project_fields(con, 'stadium', sid)
    raw = {**game_raw, **fields.to_columns('stadium', saved)}
    shown = con.execute(f'SELECT {_stadium_name()} FROM v_stadiums s WHERE s.id = :id',
                        {'lang': lang, 'id': sid}).fetchone()[0]
    # a created stadium's database name is its full name (builder.add_created), unless the user set one
    names = {'database': raw.get('name') or '' if not is_new or saved.get('name') else ''}
    full = con.execute("SELECT text FROM names WHERE kind = 'stadium' AND id = ? AND key = 'full' AND lang IN (?, ?) "
                       'ORDER BY lang = ? DESC LIMIT 1', (sid, lang, FALLBACK_LANG, lang)).fetchone()
    own = _project_names(con, 'stadium', sid).get('full') or {}
    full_text = own.get(lang) or own.get('*') or (full[0] if full else None)
    if full_text:
        names['full'] = full_text
        if is_new and not names['database']:
            names['database'] = full_text[:60]
    names = {k: v for k, v in names.items() if v}
    country_id = raw.get('countrycode')
    country = con.execute(f'SELECT {_country_name()} FROM v_nations n WHERE n.id = :id',
                          {'lang': lang, 'id': country_id}).fetchone() if country_id else None
    home_id = raw.get('hometeamid')
    home = con.execute(f'SELECT t.id, {_team_name("full")} AS name FROM v_teams t WHERE t.id = :id',
                       {'lang': lang, 'id': home_id}).fetchone() if isinstance(home_id, int) and home_id > 0 else None
    pictures: dict[str, list[int]] = {}
    scene = []
    source = row['source']
    for r in con.execute('SELECT kind, variant, path FROM stadium_files WHERE stadium_id = ? ORDER BY path', (source,)):
        if r['kind'] == 'scene':
            scene.append(r['path'])
        else:
            pictures.setdefault(r['kind'], []).append(r['variant'])
    file_rows = [{'path': p, 'where': files.where(p)} for p in scene]
    times = stadium3d.available(files, sid) if not is_new else []
    own_scene = project.stadium_scene_list(sid) if project is not None else {}
    own_pictures = stadium_files.own_pictures(project, sid) if project is not None else []
    folder_stadium = project.stadium_folder_source(sid) if project is not None else None
    if (is_new or own_scene) and project is not None:
        own_files = {stadium_files.own_name(n, sid): size for n, size in own_scene.items()
                     if n != stadium_files.LIGHTING}
        if own_scene:
            file_rows = [{'path': p, 'where': 'project', 'size': size} for p, size in sorted(own_files.items())
                         if not p.startswith('data/ui/')]
            for p in own_files:
                for kind, regex in fifa14.STADIUM_PICTURES.items():
                    m = regex.match(p)
                    if m:
                        pictures.setdefault(kind, []).append(int(m.group(2)))
        times = stadium3d.available(stadium_files.CreatedStadiumFiles(files, project, sid), sid)
    dates = con.execute(f"SELECT {_dates('stadium', 'x')} FROM (SELECT :id AS id) x", {'id': sid}).fetchone()
    return {
        'id': sid,
        'name': shown,
        'names': names,
        # a created stadium left out of the patch (Hide; the game's stadiums are not hidden)
        'hidden': bool(con.execute("SELECT 1 FROM p.hidden WHERE kind = 'stadium' AND id = ?", (sid,)).fetchone()),
        'capacity': raw.get('capacity'),
        'year_built': raw.get('yearbuilt'),
        'country_id': country_id,
        'country': country[0] if country else None,
        'home_team': dict(home) if home else None,
        'team_count': con.execute('SELECT COUNT(*) FROM v_team_stadiums WHERE stadium_id = ?', (sid,)).fetchone()[0],
        'conditions': fifa14.stadium_conditions(raw),
        'pictures': sorted(set(pictures.get('large') or pictures.get('small') or [])
                           | (set(own_pictures) if is_new else set())),
        'files': file_rows,
        'times': times,  # 3D preview: 1 = day, 3 = night
        'is_new': is_new, **dict(dates),
        # a created stadium: the game stadium it starts from; any stadium: whether the scene is its own (a stadium's
        # folder) and the menu pictures (variants) the user replaced
        'template': source if is_new else None,
        'template_name': (con.execute(f'SELECT {_stadium_name()} FROM v_stadiums s WHERE s.id = :id',
                                      {'lang': lang, 'id': source}).fetchone() or [None])[0] if is_new else None,
        'own_scene': bool(own_scene), 'own_pictures': own_pictures,
        # the picture of the stadium's "tournament" part the user gave it (f14mod.dressing)
        'own_dressing': project is not None and project.picture('stadium', sid, dressing.SLOT) is not None,
        # the game stadium the files of the stadium's folder were made for (its data fit them)
        'folder_stadium': folder_stadium,
        'folder_stadium_name': (con.execute(f'SELECT {_stadium_name()} FROM v_stadiums s WHERE s.id = :id',
                                            {'lang': lang, 'id': folder_stadium}).fetchone() or [None])[0]
        if folder_stadium is not None else None,
        'name_keys': STADIUM_NAME_KEYS, 'languages': languages(con),
        # a created stadium: the game's leftover StadiumName_<id> texts (some free ids have them) are not its own
        'original_names': {} if is_new else _names(con, 'stadium', sid),
        'saved_names': _project_names(con, 'stadium', sid),
        **_form(con, lang, 'stadium', sid, game_raw),
        'raw': raw,
    }


def stadium_teams(con, lang: str, sid: int) -> list[dict]:
    """The teams that play in the stadium (the user's choices included), with the name each gives it."""
    rows = [dict(r) for r in con.execute(
        f"""SELECT t.id, {_team_name('full')} AS name, t.has_crest, t.is_new, x.custom_name AS stadium_custom_name,
                   (SELECT {_league_name('l')} FROM v_leagues l WHERE l.id = {_first_league()}) AS league,
                   {_edited('team', 't')} AS edited
            FROM v_team_stadiums x JOIN v_teams t ON t.id = x.team_id WHERE x.stadium_id = :sid
            ORDER BY fold(name)""", {'lang': lang, 'sid': sid})]
    for r in rows:
        for key in ('has_crest', 'is_new', 'edited'):
            r[key] = bool(r[key])
    return rows


def free_stadium_id(con) -> int | None:
    """The first stadium id the game and the project do not use (created ones: FIRST_OWN_STADIUM to MAX_STADIUM_ID)."""
    from f14mod.project import FIRST_OWN_STADIUM, MAX_STADIUM_ID
    used = {r[0] for r in con.execute('SELECT id FROM v_stadiums')}
    return next((i for i in range(FIRST_OWN_STADIUM, MAX_STADIUM_ID + 1) if i not in used), None)


def stadium_picture_path(con, sid: int, variant: int) -> str | None:
    """The menu picture file of the stadium's variant (the large one when the game has it)."""
    found = con.execute("SELECT path FROM stadium_files WHERE stadium_id = ? AND variant = ? AND kind IN ('large', 'small') "
                        "ORDER BY kind = 'large' DESC LIMIT 1", (sid, variant)).fetchone()
    return found[0] if found else None


def free_player_id(con, taken=frozenset()) -> int:
    """The first player id from fifa14.FIRST_FREE_PLAYER the game and the project do not use (`taken`: ids that have
    files in the game, e.g. a face or a photo)."""
    used = {r[0] for r in con.execute('SELECT id FROM v_players WHERE id >= ?', (fifa14.FIRST_FREE_PLAYER,))}
    pid = fifa14.FIRST_FREE_PLAYER
    while pid in used or pid in taken:
        pid += 1
    return pid


# ---- countries ------------------------------------------------------------------------------------------------------

COUNTRY_NAME_KEYS = list(fifa14.COUNTRY_NAME_STRINGS)


def _country_name(alias: str = 'n') -> str:
    """A country's name in the names language (`:lang`): the project's text in it, then its "All" text, then the
    game's text in it, then the game's English one. Every place that shows a country name uses it (the screen's title,
    the selects, the lists), so they all agree."""
    return f"""COALESCE(
        (SELECT text FROM p.country_names WHERE country_id = {alias}.id AND key = 'full' AND lang = :lang),
        (SELECT text FROM p.country_names WHERE country_id = {alias}.id AND key = 'full' AND lang = '*'),
        (SELECT text FROM names WHERE kind = 'country' AND id = {alias}.id AND key = 'full' AND lang = :lang),
        (SELECT text FROM names WHERE kind = 'country' AND id = {alias}.id AND key = 'full' AND lang = '{FALLBACK_LANG}'),
        {alias}.name)"""


def countries(con, lang: str, q='', sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
              only: int | None = None, origin: str | None = None, status: str | None = None,
              ids: list[int] | None = None, confederation: int | None = None) -> dict:
    params: dict = {'lang': lang}
    select = f"""SELECT n.id, {_country_name()} AS name, n.is_new, n.has_flag,
                 COALESCE({_saved('country', 'n', 'flag_from')}, n.id) AS flag_id,
                 (SELECT updated_at FROM p.pictures WHERE kind = 'country' AND id = n.id AND slot = 'flag')
                     AS own_flag,
                 (SELECT COUNT(*) FROM v_leagues l WHERE {_in_country('l', 'n.id')}) AS league_count,
                 COALESCE(pc.player_count, 0) AS player_count, n.confederation,
                 {_flag('hidden', 'country', 'n')} AS hidden,
                 n.id IN ({', '.join(map(str, fifa14.UNLISTED_NATIONS))}) AS game_hidden,
                 {_edited('country', 'n')} AS edited, {_dates('country', 'n')}, n.search AS search
                 FROM v_nations n
                 LEFT JOIN (SELECT nationality, COUNT(*) AS player_count FROM v_players GROUP BY nationality) pc
                     ON pc.nationality = n.id"""
    where = []
    if only is not None:
        params['only'] = only
        where.append('id = :only')
    if ids is not None:  # these countries only (a list the page is editing)
        listed = ','.join(str(int(i)) for i in ids) or 'NULL'
        where.append(f'id IN ({listed})')
    if q.strip():
        where.append(_search("fold(name) || ' ' || id || ' ' || search", q, params))
    if confederation is not None:
        params['confederation'] = confederation
        where.append('n.confederation = :confederation')
    if origin == 'project':
        where.append(f'(n.is_new = 1 OR {_edited("country", "n")})')
    elif origin == 'original':
        where.append('n.is_new = 0')
    hidden_sql = f'({_flag("hidden", "country", "n")} OR n.id IN ({", ".join(map(str, fifa14.UNLISTED_NATIONS))}))'
    if status == 'visible':
        where.append(f'NOT {hidden_sql}')
    elif status == 'hidden':
        where.append(hidden_sql)
    sorts = {'name': 'fold(name)', 'id': 'id', 'league_count': 'league_count', 'player_count': 'player_count',
             'confederation': 'confederation', 'created_at': 'created_at',
             'updated_at': 'updated_at'}
    out = _page(con, select, where, params, sorts, sort, direction, ('name', 'asc'), page, size, new_first=True)
    for r in out['items']:
        r.pop('search', None)
        r['is_new'] = bool(r['is_new'])
        r['edited'] = bool(r['edited'])
        r['hidden'] = bool(r['hidden'])
        r['game_hidden'] = bool(r['game_hidden'])
        base = r['flag_id']
        if r['is_new'] and base == r['id']:
            base = fifa14.TEMPLATE_NATION
        r['base_flag_id'] = base  # the flag shown when the country has no picture of its own
        if r['own_flag']:
            r['flag_id'] = r['id']  # its own picture: /api/image/flag/<id> draws it
        elif r['is_new'] and r['flag_id'] == r['id']:
            r['flag_id'] = fifa14.TEMPLATE_NATION  # a created country without a choice: Rest of World's flag
        r['has_flag'] = bool(r['has_flag'])
    return out


def country(con, lang: str, cid: int) -> dict | None:
    found = countries(con, lang, only=cid)['items']
    if not found:
        return None
    head = found[0]
    leagues_in = leagues(con, lang, country=cid, size=EVERY)['items']
    # the game's row and sound row (read-only for now; a created country has the game's model row only in the patch)
    stored = con.execute('SELECT raw, audio FROM nations WHERE id = ?', (cid,)).fetchone()
    raw = json.loads(stored['raw'] or '{}') if stored else {}
    audio = json.loads(stored['audio']) if stored and stored['audio'] else None
    if head['is_new']:  # the row the patch writes for it (builder.add_created): the model country's (or the copied
        # country's, with its sound row), with its own id
        copy_of = _project_fields(con, 'country', cid).get('copy_of')
        model = con.execute('SELECT raw, audio FROM nations ORDER BY id = ? DESC, id = ? DESC, rowid LIMIT 1',
                            (copy_of or -1, fifa14.TEMPLATE_NATION)).fetchone()
        audio = {**json.loads(model['audio']), 'nationid': cid} if copy_of and model and model['audio'] else None
        full = _project_names(con, 'country', cid).get('full') or {}
        name = full.get('*') or full.get('eng_us') or next(iter(full.values()), '') or f'Country {cid}'
        raw = {**json.loads(model['raw'] or '{}'), 'nationid': cid, 'nationname': name[:44], 'top_tier': 0,
               'teamid': -1} if model else {}
    team_id = raw.get('teamid')
    team = con.execute(f'SELECT t.id, {_team_name("full")} AS name FROM v_teams t WHERE t.id = :id',
                       {'lang': lang, 'id': team_id}).fetchone() if isinstance(team_id, int) and team_id >= 0 else None
    head = {**head, 'national_team': dict(team) if team else None, 'top_tier': raw.get('top_tier'), 'raw': raw,
            'audio': audio}
    return {**head, 'name_keys': COUNTRY_NAME_KEYS, 'languages': languages(con),
            'original_names': {} if head['is_new'] else _names(con, 'country', cid),
            'saved_names': _project_names(con, 'country', cid), 'leagues': leagues_in,
            **_form(con, lang, 'country', cid, {})}


def free_country_id(con) -> int | None:
    used = {r[0] for r in con.execute('SELECT id FROM v_nations')}
    return next((i for i in range(1, fifa14.MAX_NATION_ID + 1) if i not in used), None)


def free_league_id(con) -> int | None:
    used = {r[0] for r in con.execute('SELECT id FROM v_leagues')} | set(fifa14.RESERVED_LEAGUES)
    return next((i for i in range(fifa14.FIRST_FREE_LEAGUE, fifa14.MAX_LEAGUE_ID + 1) if i not in used), None)


def league_link_count(con) -> int:
    return con.execute('SELECT COUNT(*) FROM v_league_teams').fetchone()[0]
