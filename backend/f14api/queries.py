"""What the screens show, straight from SQLite: the originals cache (main database) with the user's project attached
as `p`. Filters, search, sorting and pages are SQL; only the page being shown is loaded."""
import json
import math
import re
import sqlite3

from f14mod import (catalog, dressing, facepack, fields, fifa14, formation, stadium3d, stadium_copies as copies,
                    stadium_files)
from f14mod.project import ADBOARD_PICTURE, EQUIPMENT_PICTURE, GAME_ADBOARD_MAX
from f14mod.teamkits import MASKS, MODEL_TEAM
from f14mod.tournament_files import DEFAULT_TROPHY, TROPHY
from f14mod.tournaments import GAME_YEAR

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
               COALESCE({_saved_sql('player', 'c', 'birthdate')}, CASE WHEN {BLANK_PLAYER} THEN '{fields.PLAYER_DEFAULTS['birthdate']}' ELSE t.birthdate END),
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


def _worn_sql(owner: str, alias: str, raw: str, kind: str, field: str) -> str:
    """SQL: the items of a kind the player or team `alias` wears, as the card on their screen shows them, as JSON: the
    one saved in `field`, then its database row's (`raw`; what "use the default" goes back to). For _worn."""
    codes = f"""SELECT code, MIN(ord) AS ord FROM (
        SELECT 0 AS ord, {_saved(owner, alias, field)} AS code UNION ALL SELECT 1, json_extract({raw}, '$.{field}'))
        WHERE code <> 0 GROUP BY code"""
    game_name = f"SELECT text FROM names WHERE kind = '{kind}' AND id = i.id AND key = 'full' AND lang"
    return f"""(SELECT json_group_array(json_object('code', w.id, 'is_new', w.is_new, 'name', COALESCE(w.name, ''),
            'game_name', w.game_name, 'credits', COALESCE(w.credits, ''), 'hidden', w.hidden, 'picture', w.picture,
            'version', COALESCE(w.version, 0), 'listed', w.listed)) FROM (
        SELECT i.id, c.id IS NOT NULL AS is_new,
               '{kind}' <> 'glove' OR g.id IS NOT NULL AS listed,
               c.id IS NOT NULL AND {_flag('hidden', kind, 'i')} AS hidden,
               {_saved(kind, 'i', 'name')} AS name, {_saved(kind, 'i', 'credits')} AS credits,
               CASE WHEN c.id IS NULL THEN COALESCE(({game_name} = :lang), ({game_name} = '{FALLBACK_LANG}')) END
                   AS game_name,
               (SELECT updated_at FROM p.pictures WHERE kind = '{kind}' AND id = i.id AND slot = '{EQUIPMENT_PICTURE}')
                   AS picture,
               (SELECT updated_at FROM p.dates WHERE kind = '{kind}' AND id = i.id) AS version
        FROM (SELECT code AS id, ord FROM ({codes})) i
        LEFT JOIN p.created c ON c.kind = '{kind}' AND c.id = i.id
        LEFT JOIN game_items g ON g.kind = '{kind}' AND g.id = i.id
        WHERE c.id IS NOT NULL OR g.id IS NOT NULL ORDER BY i.ord) w)"""


def _worn(found: str) -> list[dict]:
    return [{**r, 'is_new': bool(r['is_new']), 'hidden': bool(r['hidden']), 'listed': bool(r['listed'])}
            for r in json.loads(found)]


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
    `uses` (used) = how many use each item of those whole kinds. only: one item of one kind (no `items` = there is
    no such item)."""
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
        items = f"""(SELECT * FROM (SELECT {listed} AS kind, :only AS code,
                                   EXISTS (SELECT 1 FROM p.created WHERE kind = {listed} AND id = :only) AS is_new)
                     WHERE is_new OR EXISTS (SELECT 1 FROM game_items WHERE kind = {listed} AND id = :only)) e"""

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
    if worn and size is not OWN_IDS and (only is None or out['items']):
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


def _board_lines(boards: str) -> tuple[str, str]:
    """SQL: the advertising boards as their list has them (BOARD_LINE), before _board_line; boards: the table of them, as
    `b` (id, is_new). First only what filters and sorts, then the whole line, only worked out for the page's; `:shown` =
    {board: the competitions the game itself shows it in}."""
    def users(kind: str, view: str, name: str) -> str:
        return (f"(SELECT json_group_array(json_object('id', id, 'name', name, 'is_new', is_new)) FROM ("
                f'SELECT x.id, {name} AS name, x.is_new FROM p.{kind}_adboards a JOIN {view} x ON x.id = a.{kind}_id '
                'WHERE a.adboard_id = b.id ORDER BY x.id))')
    light = f"""SELECT b.id, b.is_new, b.is_new = 0 AND {_board_picture('b')} IS NOT NULL AS edited,
                COALESCE(CASE WHEN b.is_new THEN {_saved('adboard', 'b', 'name')} END, '') AS name, {_dates('adboard', 'b')},
                (SELECT COUNT(*) FROM p.team_adboards WHERE adboard_id = b.id) AS team_count,
                (SELECT COUNT(*) FROM p.league_adboards WHERE adboard_id = b.id) AS league_count"""
    return f'SELECT * FROM ({light} FROM {boards})', f"""{light}, b.is_new AND {_flag('hidden', 'adboard', 'b')} AS hidden, {_board_picture('b')} AS picture,
                {users('team', 'v_teams', _team_name('full', 'x'))} AS teams,
                {users('league', 'v_leagues', _league_name('x'))} AS leagues,
                (SELECT json_group_array(json_object('id', c.value, 'name', CASE WHEN x.id IS NOT NULL
                                                     THEN {_league_name('x')} END, 'is_new', COALESCE(x.is_new, 0)))
                 FROM json_each(:shown, '$."' || b.id || '"') c LEFT JOIN v_leagues x ON x.id = c.value) AS competitions
                FROM {boards}"""


BOARD_LINE = ('id', 'is_new', 'edited', 'name', 'created_at', 'updated_at', 'hidden', 'picture', 'teams', 'leagues',
              'competitions')


def _linked_board(kind: str, alias: str) -> str:
    """SQL: the board linked to the team or league `alias`, as its own screen has it: a list of one BOARD_LINE or none."""
    return _json_rows(_board_lines(f"""(SELECT a.adboard_id AS id, EXISTS (SELECT 1 FROM p.created WHERE kind = 'adboard'
        AND id = a.adboard_id) AS is_new FROM p.{kind}_adboards a WHERE a.{kind}_id = {alias}.id) b""")[1], BOARD_LINE, 'id')


def _board_line(r: dict) -> dict:
    for key in ('team_count', 'league_count'):
        r.pop(key, None)
    for key in ('is_new', 'edited', 'hidden'):
        r[key] = bool(r[key])
    for key in ('teams', 'leagues', 'competitions'):
        r[key] = [{**x, 'is_new': bool(x['is_new'])} for x in _parsed(r[key])]
    return r


def adboards(con, lang: str, shown: dict[int, list[int]], q='', origin: str | None = None, sort=None, direction=None,
             page=1, size=DEFAULT_PAGE_SIZE, only: int | None = None) -> dict:
    """A page of the advertising boards: the user's and the game's (the originals cache's) as one table, each with the
    teams and leagues it is on. shown: {board: the competitions the game itself shows it in}; only: this board alone
    (its screen). The filters are the route's (adboard_routes.pick_adboards)."""
    boards = f"""(SELECT id, 0 AS is_new FROM game_items WHERE kind = 'adboard' AND id <= {GAME_ADBOARD_MAX}
                  UNION ALL SELECT id, 1 FROM p.created WHERE kind = 'adboard') b"""
    if only is not None:
        boards = f'(SELECT * FROM {boards} WHERE id = :only) b'
    light, whole = _board_lines(boards)
    params: dict = {'lang': lang, 'shown': json.dumps(shown)}
    where = _found("name || ' ' || id", q, params)
    if origin in ITEM_ORIGINS:
        where.append(ITEM_ORIGINS[origin])
    if only is not None:
        params['only'] = only
    # a game board has no name: the screen names it by its number
    sorts = {'name': "natural(COALESCE(NULLIF(name, ''), id))", 'teams': 'team_count', 'leagues': 'league_count',
             'created_at': 'created_at', 'updated_at': 'updated_at'}
    out = _page_of_items(con, light, where, params, sorts, sort, direction, page,
                         size, ('name',), whole=whole)
    for r in out['items']:
        _board_line(r)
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


def tournament(con, lang: str, oid: int) -> dict | None:
    """The screen of one of the user's tournaments, in one query: its line of the list, its rules (`saved`) and names,
    the teams chosen one by one, the tournament of the game its trophy is from, what the rules give today (`preview`)
    and the leagues a tournament can be made of (`leagues_today`), both stored (tournament_data.store), with the names
    of their countries and of the leagues. `made_from`: what the stored ones are of."""
    first_with = (f'SELECT {_tournament_name()} FROM game_tournaments g WHERE g.trophy = c.trophy ORDER BY g.ord LIMIT 1')
    chosen = f"""{_team_lines()} WHERE t.id IN (
        SELECT i.value FROM p.fields f, json_each(f.value, '$.teams') i
        WHERE f.kind = 'tournament' AND f.id = :oid AND f.field = 'teams')"""
    row = con.execute(f"""
        SELECT c.*, {_country_of('c.country_id')} AS country, ({first_with}) AS trophy_name,
               {_json_rows(chosen, TEAM_LINE)} AS team_rows, {LANGUAGES_JSON} AS languages,
               (SELECT json_extract(value, '$') FROM p.fields WHERE kind = 'tournaments' AND id = 0 AND field = 'year') AS year,
               w.made_from, w.leagues AS leagues_today,
               (SELECT json_group_array(json_array(n.id, {_country_name()})) FROM v_nations n WHERE n.id IN (
                   SELECT i.value FROM json_each(w.leagues) x, json_each(x.value, '$.countries') i)) AS country_names,
               (SELECT json_group_array(json_array(l.id, {_league_name()})) FROM v_leagues l WHERE l.id IN (
                   SELECT json_extract(value, '$.id') FROM json_each(w.leagues))) AS league_names
        FROM (SELECT c.id, {_saved('tournament', 'c', 'format')} AS format, {_saved('tournament', 'c', 'country')} AS country_id,
                     COALESCE(NULLIF({_saved('tournament', 'c', 'trophy_from')}, 0), {DEFAULT_TROPHY}) AS trophy,
                     {_flag('hidden', 'tournament', 'c')} AS hidden, {_dates('tournament', 'c')},
                     (SELECT updated_at FROM p.pictures WHERE kind = 'tournament' AND id = c.id AND slot = '{TROPHY}')
                         AS own_trophy,
                     (SELECT json_group_object(field, json(value)) FROM p.fields WHERE kind = 'tournament' AND id = c.id)
                         AS saved,
                     {_own_names_json('tournament', 'c')} AS saved_names,
                     d.teams, d.leagues, d.first, d.last, d.error, d.preview
              FROM p.created c LEFT JOIN tournament_today d ON d.tournament_id = c.id
              WHERE c.kind = 'tournament' AND c.id = :oid) c
        LEFT JOIN tournament_total w""", {'lang': lang, 'oid': oid}).fetchone()
    if row is None:
        return None
    out = dict(row)
    return {**out, 'is_new': True, 'hidden': bool(out['hidden']), 'saved_names': _name_table(out['saved_names']),
            'team_rows': [_team_line(r) for r in json.loads(out['team_rows'])],
            'year': out['year'] or GAME_YEAR,
            **{k: json.loads(out[k] or 'null') for k in ('saved', 'leagues', 'error', 'preview', 'languages')},
            'leagues_today': json.loads(out['leagues_today'] or '[]'),
            **{k: dict(json.loads(out[k])) for k in ('country_names', 'league_names')}}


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


def _board_json(kind: str, alias: str) -> str:
    """SQL: the board linked to the entity `alias`, as its row shows it, as JSON {id, is_new, name, picture, hidden} (NULL = no board).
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


def _board(found) -> dict | None:
    if not found:
        return None
    out = _parsed(found)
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


# ---- a detail screen in one query: its parts as JSON columns ----------------------------------------------------------

BY_NAME = 'is_new DESC, edited DESC, fold(name) IS NULL, fold(name), id'  # the order of a list nobody sorted (_page)


def _json_rows(select: str, columns: tuple[str, ...], order: str = BY_NAME) -> str:
    """SQL: the lines of a list (`select`, with these columns) as one JSON column, for the screen of what has them."""
    line = ', '.join(f"'{c}', x.{c}" for c in columns)
    return f'(SELECT json_group_array(json_object({line})) FROM (SELECT * FROM ({select}) ORDER BY {order}) x)'


def _parsed(value):
    """A value that is JSON in the database: its text, or already read when it came inside a line of _json_rows."""
    return json.loads(value) if isinstance(value, str) else value


def _names_json(kind: str, alias: str) -> str:
    """SQL: the game's names of the entity `alias`, for _name_table."""
    return (f"(SELECT json_group_array(json_array(key, lang, text)) FROM names WHERE kind = '{kind}' "
            f'AND id = {alias}.id)')


def _own_names_json(kind: str, alias: str) -> str:
    """SQL: the names the project gives the entity `alias`, for _name_table."""
    return f'(SELECT json_group_array(json_array(key, lang, text)) FROM p.{kind}_names WHERE {kind}_id = {alias}.id)'


def _name_table(text: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for key, lang, name in _parsed(text):
        out.setdefault(key, {})[lang] = name
    return out


LANGUAGES_JSON = '(SELECT json_group_array(code) FROM (SELECT code FROM languages ORDER BY code))'


def _form_sql(kind: str, alias: str, raw: str) -> str:
    """The columns _form_of reads: what the project keeps of the entity `alias`, whether it is edited and the names of
    the countries and teams its fields point at. raw: SQL of its database row."""
    def names(*kinds: str) -> str:
        wanted = [spec.name for spec in fields.SPECS[kind] if spec.kind in kinds]
        if not wanted:
            return "'{}'"
        view, name = ('v_teams', _team_name('full', 'x')) if 'team' in kinds else ('v_nations', _country_name('x'))
        listed = ', '.join(f"'{f}'" for f in wanted)
        in_row = ' '.join(f"UNION ALL SELECT json_extract({raw}, '$.{spec.name}')" for spec in fields.SPECS[kind]
                          if spec.kind in kinds and spec.kind != 'nations')
        return f"""(SELECT json_group_object(CAST(x.id AS TEXT), {name}) FROM {view} x WHERE x.id IN (
            SELECT j.value FROM p.fields f, json_each(f.value) j WHERE f.kind = '{kind}' AND f.id = {alias}.id
            AND f.field IN ({listed}) {in_row}))"""
    return f"""(SELECT json_group_object(field, json(value)) FROM p.fields WHERE kind = '{kind}' AND id = {alias}.id)
                   AS form_saved,
               {_edited(kind, alias)} AS form_edited, {names('nation', 'nations')} AS form_nations,
               {names('team')} AS form_teams"""


def _form_of(row: dict, kind: str, raw: dict, names: dict | None = None) -> dict:
    """_form, from the columns of _form_sql (taken out of `row`)."""
    refs = {ref: {int(k): v for k, v in _parsed(row.pop(column)).items()}
            for ref, column in (('nation', 'form_nations'), ('team', 'form_teams'))}
    return {'fields': fields.specs(kind), 'values': fields.original_values(kind, raw, names),
            'saved': _parsed(row.pop('form_saved')), 'refs': refs, 'edited': bool(row.pop('form_edited'))}


# ---- lists ----------------------------------------------------------------------------------------------------------

def _league_lines() -> str:
    """SQL: the leagues as their list has them (LEAGUE_LINE), before _league_line."""
    return f"""SELECT l.id, {_league_name()} AS name, l.db_name, l.level, l.country_id,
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


LEAGUE_LINE = ('id', 'name', 'db_name', 'level', 'country_id', 'country', 'has_logo', 'is_new', 'team_count', 'edited',
               'created_at', 'updated_at', 'hidden', 'game_hidden', 'extra_countries', 'hidden_in_countries', 'own_logo',
               'adboard', 'hidden_by_countries')


def _league_line(r: dict) -> dict:
    r.pop('search', None)
    for key in ('edited', 'is_new', 'hidden', 'hidden_by_countries',
                'game_hidden'):  # the game itself never lists it
        r[key] = bool(r[key])
    r['extra_countries'] = _parsed(r['extra_countries']) or []
    r['hidden_in_countries'] = _parsed(r['hidden_in_countries']) or []
    r['has_logo'] = bool(r['has_logo'] or r['own_logo'])
    r['adboard'] = _board(r['adboard'])  # the league's board (None = the game's boards)
    return r


def leagues(con, lang: str, q='', sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
            country: int | None = None, ids: list[int] | None = None, level: int | None = None,
            origin: str | None = None, status: str | None = None) -> dict:
    params: dict = {'lang': lang}
    select = _league_lines()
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
        _league_line(r)
    return out


def _origin_group(origin: str | None, where: list[str]) -> bool:
    """One group of an "add" dialog: `new` = the created items, `game` = the game's (edited or not). True = it is one,
    so the list has no created items to put first nor own ids to give."""
    if origin not in ('new', 'game'):
        return False
    where.append('is_new = 1' if origin == 'new' else 'is_new = 0')
    return True


def _kit_count_sql(alias: str = 't') -> str:
    """How many kits the team has, by the rule of _team_kits(): the kits the user set, the game's kit files of the
    team (or of the team a created copy starts from), and the three generic kits of a team made from scratch."""
    copy_of = f'(SELECT s.template FROM p.team_sources s WHERE s.team_id = {alias}.id AND s.copy = 1)'
    return f"""(SELECT COUNT(*) FROM (
        SELECT kind FROM p.team_kits WHERE team_id = {alias}.id
        UNION SELECT kind FROM team_kits
              WHERE team_id = (CASE WHEN {alias}.is_new THEN {copy_of} ELSE {alias}.id END)
        UNION SELECT value FROM json_each('[0, 1, 2]') WHERE {alias}.is_new AND {copy_of} IS NULL))"""


def _team_lines() -> str:
    """SQL: the teams as their list has them (TEAM_LINE), before _team_line."""
    return f"""SELECT t.id, {_team_name('full')} AS name, {_team_name('abbr15')} AS abbr15,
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


TEAM_LINE = ('id', 'name', 'abbr15', 'abbr3', 'overall', 'attack', 'midfield', 'defense', 'color', 'has_crest', 'color1',
             'color2', 'color3', 'national_of', 'league_id', 'league', 'player_count', 'kit_count', 'edited', 'created_at',
             'updated_at', 'hidden', 'is_new', 'own_crest')


def _team_line(r: dict) -> dict:
    r.pop('search', None)
    r['color'] = _parsed(r['color']) or None
    r['colors'] = [c for c in (_parsed(r.pop(f'color{n}')) for n in (1, 2, 3)) if c and None not in c]
    for key in ('has_crest', 'edited', 'hidden', 'is_new'):
        r[key] = bool(r[key])
    return r


def teams(con, lang: str, q='', league: int | None = None, edited: bool | None = None, sort=None, direction=None,
          page=1, size=DEFAULT_PAGE_SIZE, only: int | None = None, ids: list[int] | None = None,
          origin: str | None = None) -> dict:
    params: dict = {'lang': lang}
    select = _team_lines()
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
        _team_line(r)
    return out


def _suspect(name: str) -> str:
    """Whether the player's value came in as a placeholder of the source patch (project.py, schema 28)."""
    return f'COALESCE((SELECT x.{name} FROM p.player_suspects x WHERE x.player_id = pl.id), 0)'


def players(con, lang: str, q='', team: int | None = None, position: int | None = None, sort=None, direction=None,
            page=1, size=DEFAULT_PAGE_SIZE, origin: str | None = None, status: str | None = None,
            face: str | None = None) -> dict:
    params: dict = {'lang': lang}
    columns = {
        'id': 'pl.id', 'name': _player_name(), 'overall': 'pl.overall',
        'potential': 'pl.potential', 'position': 'pl.position', 'birthdate': 'pl.birthdate', 'height': 'pl.height',
        'nationality': 'pl.nationality',
        'nationality_name': f'(SELECT {_country_name()} FROM v_nations n WHERE n.id = pl.nationality)',
        'birthdate_suspect': _suspect('birthdate'), 'nationality_suspect': _suspect('nationality'),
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
        for key in ('has_photo', 'has_face', 'edited', 'is_new', 'hidden', 'birthdate_suspect', 'nationality_suspect'):
            r[key] = bool(r[key])
        r['position_name'] = fifa14.position_name(r['position'])
    return out


# ---- details --------------------------------------------------------------------------------------------------------

def languages(con) -> list[str]:
    return [r[0] for r in con.execute('SELECT code FROM languages ORDER BY code')]


ROSTER_LINE = ('id', 'name', 'overall', 'position', 'jersey', 'link_position', 'back_name', 'has_photo', 'is_new', 'edited',
               'ord', 'hidden', 'has_face', 'player_hidden')


def _roster_lines() -> str:
    """SQL: the squad of a team (ROSTER_LINE), before _roster_line; `squad` = its rows of v_team_players, a common table."""
    return f"""SELECT pl.id, {_player_name()} AS name, pl.overall, pl.position, tp.jersey, tp.position AS link_position,
                      COALESCE({_saved('player', 'pl', 'name.jersey')}, pl.jersey_name,
                               {_saved('player', 'pl', 'name.last')}, pl.last, pl.name) AS back_name,
                      pl.has_photo, pl.is_new, {_edited('player', 'pl')} AS edited, tp.ord, tp.hidden,
                      -- a real face: the one the project gave him (a pack's or another player's), else the game's own
                      {_real_face('pl')} AS has_face,
                      -- the player is out of the patch everywhere (hidden: in this team only)
                      {_flag('hidden', 'player', 'pl')} AS player_hidden
               FROM squad tp JOIN v_players pl ON pl.id = tp.player_id
               -- (joined alone, the database would work out every player there is before looking for these)
               WHERE pl.id IN (SELECT player_id FROM squad)"""


def _roster_line(r: dict) -> dict:
    for key in ('has_photo', 'has_face', 'is_new', 'edited', 'hidden', 'player_hidden'):
        r[key] = bool(r[key])
    r['position_name'] = fifa14.position_name(r['position'])
    r['link_position_name'] = fifa14.position_name(r['link_position'])
    return r


def is_team(con, tid: int) -> bool:
    return con.execute('SELECT 1 FROM v_teams WHERE id = ?', (tid,)).fetchone() is not None


def team(con, lang: str, tid: int, files, shown: dict[int, list[int]]) -> dict | None:
    """The team screen, in one query: its line of the list, its squad, leagues, stadium, formations, kits, chants,
    advertising board and ball as their own lists and screens have them (files: as _stadium_detail's; shown: as
    adboards'), and the form. `look_from`: the team its crest, kits and crowd come from when the user set none (None =
    from scratch); `pictures`: {slot: when the user's picture was saved}."""
    leagues_of = f"{_league_lines()} WHERE l.id IN (SELECT league_id FROM v_league_teams WHERE team_id = tm.id)"
    stadiums_of = f"{_stadium_details()} WHERE s.id IN (SELECT stadium_id FROM v_team_stadiums WHERE team_id = tm.id)"
    row = con.execute(f"""
        WITH tm AS MATERIALIZED (
            SELECT x.*, v.raw, v.db_name, s.team_id IS NOT NULL AS has_source,
                   -- the team it starts from (NULL = from scratch) and whether it copies its look too
                   CASE WHEN s.team_id IS NOT NULL THEN s.template WHEN x.is_new THEN {MODEL_TEAM} ELSE x.id END AS template,
                   CASE WHEN s.team_id IS NOT NULL THEN s.copy ELSE NOT x.is_new END AS copied
            FROM ({_team_lines()} WHERE t.id = :tid) x JOIN v_teams v ON v.id = x.id
            LEFT JOIN p.team_sources s ON s.team_id = x.id),
        squad AS MATERIALIZED (SELECT * FROM v_team_players WHERE team_id = :tid)
        SELECT tm.*,
               {_json_rows(_roster_lines(), ROSTER_LINE, 'ord, link_position, overall DESC')} AS roster,
               EXISTS (SELECT 1 FROM p.team_rosters_set WHERE team_id = tm.id) AS roster_changed,
               {_json_rows(leagues_of, LEAGUE_LINE, 'id')} AS leagues,
               (SELECT json_group_object(league_id, hidden) FROM v_league_teams WHERE team_id = tm.id) AS hidden_here,
               {_json_rows(stadiums_of, STADIUM_DETAIL, 'id')} AS stadiums,
               (SELECT json_group_array(json_array(stadium_id, custom_name)) FROM (
                   SELECT stadium_id, custom_name FROM v_team_stadiums WHERE team_id = tm.id ORDER BY stadium_id))
                   AS stadium_links,
               EXISTS (SELECT 1 FROM p.team_stadiums WHERE team_id = tm.id) AS stadium_changed,
               -- the game's stadium of the team (a created team: the one of the team it starts from): "back to the game's"
               (SELECT MIN(stadium_id) FROM team_stadiums WHERE team_id = CASE WHEN tm.is_new THEN tm.template ELSE tm.id END)
                   AS game_stadium_id,
               (SELECT base FROM formations WHERE team_id = tm.template AND generic = 0) AS formation,
               {_json_rows(_formation_lines(lang), FORMATION_LINE, 'is_new DESC, id')} AS formations,
               (SELECT national_of FROM teams WHERE id = tm.id) AS game_national,
               (SELECT json_group_object(kind, json(config)) FROM p.team_kits WHERE team_id = tm.id) AS own_kits,
               (SELECT json_group_array(kind) FROM team_kits
                WHERE team_id = CASE WHEN tm.copied THEN COALESCE(tm.template, tm.id) WHEN NOT tm.is_new THEN tm.id END)
                   AS game_kits,
               -- the name and numbers its kits have now: its teamkits row (a created team's are its model's)
               (SELECT json_group_object(kind, json(print)) FROM kit_print
                WHERE team_id = CASE WHEN tm.is_new THEN tm.template ELSE tm.id END) AS kit_prints,
               (SELECT json_group_object(slot, updated_at) FROM p.pictures WHERE kind = 'team' AND id = tm.id) AS pictures,
               (SELECT json_group_array(json_object('id', chant_id, 'name', name, 'sample_id', sample_id, 'meta',
                                                    json(COALESCE(NULLIF(meta, ''), '{{}}')), 'size', size,
                                                    'updated_at', updated_at))
                FROM (SELECT * FROM p.team_chants WHERE team_id = tm.id ORDER BY ord, rowid)) AS chants,
               {_worn_sql('team', 'tm', 'tm.raw', 'ball', 'balltype')} AS balls, {_linked_board('team', 'tm')} AS adboard,
               {LANGUAGES_JSON} AS languages, {_names_json('team', 'tm')} AS original_names,
               {_own_names_json('team', 'tm')} AS saved_names, {_form_sql('team', 'tm', 'tm.raw')}
        FROM tm""", {'lang': lang, 'tid': tid, 'shown': json.dumps(shown)}).fetchone()
    if row is None:
        return None
    out = _team_line(dict(row))
    is_new, template, copied, has_source = out['is_new'], out['template'], bool(out['copied']), out.pop('has_source')
    raw, codes = json.loads(out['raw'] or '{}'), json.loads(out['languages'])
    form = _form_of(out, 'team', raw)
    form['values'].update(formation=out.pop('formation'), national_of=out.pop('game_national'))  # (nations.teamid)
    hidden_here, links = json.loads(out.pop('hidden_here')), json.loads(out.pop('stadium_links'))
    boards, pictures, look_from = json.loads(out['adboard']), json.loads(out['pictures']), template if copied else None
    own_kits, prints = ({int(kind): v for kind, v in json.loads(out.pop(k)).items()} for k in ('own_kits', 'kit_prints'))
    kits = _team_kits(own_kits, json.loads(out.pop('game_kits')), prints, pictures, generic=is_new and not look_from)
    return {**out, 'name_keys': TEAM_NAME_KEYS, 'languages': codes,
            'stadium_ids': [sid for sid, _ in links], 'stadium_changed': bool(out['stadium_changed']),
            'stadium_custom_name': next((name for _, name in links if name), None),
            'stadiums': [_stadium_detail(r, lang, codes, files) for r in json.loads(out['stadiums'])],
            # a team made from scratch: what it still needs to enter the patch (Project.missing_team_parts)
            'blank': bool(is_new and has_source and template is None and not copied),
            'original_names': {} if is_new else _name_table(out['original_names']),
            'saved_names': _name_table(out['saved_names']),
            'roster': [_roster_line(r) for r in json.loads(out['roster'])], 'roster_changed': bool(out['roster_changed']),
            # its leagues, whole as in their list, and whether the team is out of the patch in each (`hidden_here`)
            'leagues': [{**_league_line(r), 'hidden_here': bool(hidden_here[str(r['id'])])}
                        for r in json.loads(out['leagues'])],
            'template': template if is_new else None, 'copied': copied, 'look_from': look_from, 'pictures': pictures,
            'formations': _formation_choices([_formation_line(r) for r in json.loads(out['formations'])]), 'kits': kits,
            'chants': json.loads(out['chants']), 'balls': _worn(out['balls']),
            'adboard': _board_line(boards[0]) if boards else None, 'max_squad': fifa14.MAX_SQUAD, **form, 'raw': raw}


def _team_slots_sql(alias: str) -> str:
    """SQL: the 11 lineup positions of the formation of the team `alias` (the one saved for it, else its own) as JSON:
    {columns (one the user drew), positions (one of the game)}, for _team_slots."""
    return f"""(SELECT json_object(
            'columns', (SELECT json(value) FROM p.fields WHERE kind = 'formation' AND id = f.id AND field = 'columns'),
            'positions', (SELECT json(positions) FROM formations WHERE generic = 1 AND formation_id = f.id))
        FROM (SELECT COALESCE({_saved('team', alias, 'formation')}, (
                  SELECT o.base FROM formations o LEFT JOIN p.team_sources s ON s.team_id = {alias}.id
                  WHERE o.generic = 0 AND o.team_id = CASE WHEN s.team_id IS NOT NULL THEN s.template
                                                           WHEN {alias}.is_new THEN {MODEL_TEAM} ELSE {alias}.id END
              )) AS id) f)"""


def _team_slots(found) -> list[int]:
    found = _parsed(found)
    return formation.positions_of(found['columns']) if found['columns'] else found['positions'] or []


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


def _formation_lines(lang: str | None) -> str:
    """SQL: the formations as their list has them (FORMATION_LINE), before _formation_line."""
    # what a drawing leaves out is its base's (`row`); json_extract of a text is the text, of an object its JSON
    drawn = ', '.join(f"json_extract(d.value, '$.position{i}')" for i in range(formation.STARTERS))
    return f"""SELECT * FROM (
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


FORMATION_LINE = ('id', 'is_new', 'hidden', 'name', 'positions', 'row', 'columns', 'teams')


def _formation_line(r: dict) -> dict:
    row, columns = _parsed(r.pop('row')) or {}, _parsed(r.pop('columns')) or {}
    r.update(positions=_parsed(r['positions']), spots=_spots({**row, **columns}), is_new=bool(r['is_new']),
             hidden=bool(r['hidden']))
    return r


def formation_page(con, lang: str | None, q='', origin: str | None = None, sort=None, direction=None, page=1,
                   size=DEFAULT_PAGE_SIZE) -> dict:
    """A page of the formations: the user's (f14mod.formation, the Formations screen) and the game's 33 as one table.
    Each: id, name (as the game shows it), positions (11 position codes), spots (_spots), is_new, hidden, teams (how
    many the user gave it to). The filters are the route's (formation_routes.pick_formations)."""
    params: dict = {'lang': lang}
    if q.strip():
        params['codes'] = json.dumps(fifa14.POSITIONS)
    where = _found("name || ' ' || id || ' ' || (SELECT group_concat(json_extract(:codes, '$[' || value || ']'), ' ') "
                   'FROM json_each(positions) WHERE key > 0)', q, params)  # (the first is always the goalkeeper)
    if origin in ITEM_ORIGINS and origin != 'edited':
        where.append(ITEM_ORIGINS[origin])
    sorts = {'name': 'natural(name)', 'id': 'id', 'teams': 'teams'}
    out = _page_of_items(con, _formation_lines(lang), where, params, sorts, sort, direction, page, size, ('name',))
    for r in out['items']:
        _formation_line(r)
    return out


def _formation_choices(every: list[dict]) -> list[dict]:
    """The formations a team may take: the game's 33 by name, then the ones the user created."""
    game = [{k: v for k, v in f.items() if k not in ('is_new', 'hidden')} for f in every if not f['is_new']]
    return sorted(game, key=lambda f: (f['name'], f['id'])) + [f for f in every if f['is_new']]


def formations(con, lang: str | None = None) -> list[dict]:
    """The game's 33 formations by name (formation_page's lines)."""
    return [f for f in _formation_choices(formation_page(con, lang, size=EVERY)['items']) if 'is_new' not in f]


FORMATION_TEAM = ('id', 'name', 'is_new', 'has_crest', 'own_crest')


def formation_detail(con, lang: str, fid: int) -> dict | None:
    """The formation screen, in one query: one of the game's 33 or one the user drew ({id, is_new, name, base, hidden,
    created_at, updated_at, columns (f14mod.formation.COLUMNS)}) and the teams whose saved formation it is."""
    teams_of = f"""SELECT t.id, {_team_name('full')} AS name, t.is_new, t.has_crest,
                          (SELECT updated_at FROM p.pictures WHERE kind = 'team' AND id = t.id AND slot = 'crest') AS own_crest
                   FROM v_teams t WHERE t.id IN (SELECT id FROM p.fields WHERE kind = 'team' AND field = 'formation'
                                                 AND json_extract(value, '$') = :fid)"""
    row = con.execute(f"""
        SELECT x.id, x.is_new, CASE WHEN x.is_new THEN {_saved('formation', 'x', 'name')} ELSE {_formation_name(lang)} END AS name,
               x.base, x.is_new AND {_flag('hidden', 'formation', 'x')} AS hidden, {_dates('formation', 'x')}, f.row,
               CASE WHEN x.is_new THEN {_saved('formation', 'x', 'columns')} END AS columns,
               {_json_rows(teams_of, FORMATION_TEAM, 'id')} AS teams
        FROM (SELECT n.id, c.id IS NOT NULL AS is_new,
                     CASE WHEN c.id IS NULL THEN n.id ELSE {_saved('formation', 'n', 'base')} END AS base
              FROM (SELECT :fid AS id) n LEFT JOIN p.created c ON c.kind = 'formation' AND c.id = n.id) x
        LEFT JOIN formations f ON f.generic = 1 AND f.formation_id = x.base
        WHERE x.is_new OR f.formation_id IS NOT NULL""", {'lang': lang, 'fid': fid}).fetchone()
    if row is None:
        return None
    out = dict(row)
    # what the drawing leaves out is its base's
    columns = {**json.loads(out.pop('row') or '{}'), **json.loads(out['columns'] or '{}')}
    return {**out, 'is_new': bool(out['is_new']), 'hidden': bool(out['hidden']),
            'columns': {c: columns[c] for c in formation.COLUMNS if c in columns},
            'teams': [{**t, 'is_new': bool(t['is_new']), 'has_crest': bool(t['has_crest'])}
                      for t in json.loads(out['teams'])]}


def _team_kits(saved: dict[int, dict], game_kinds: list[int], prints: dict[int, dict], pictures: dict[str, int],
               generic: bool) -> list[dict]:
    """Each kit type of a team: the user's choice (`config`, with which pictures it has) or where it comes from
    without one: the game's file of the team (or of the team it copies), or, for a team made from scratch (generic),
    the default generic kit. `print`: the name and numbers it has now (a kit type the team lacks starts from its home
    kit's)."""
    out = []
    for kind in KIT_KINDS:
        own = {part: pictures.get(f'kit{kind}_{part}') for part in ('jersey', 'shorts', 'mini', 'crest')}
        current = prints.get(kind) or prints.get(0) or {}
        if kind in saved:
            out.append({'kind': kind, 'config': saved[kind], 'pictures': own, 'default': None, 'print': current})
        elif kind in game_kinds:
            out.append({'kind': kind, 'config': None, 'pictures': own, 'default': 'game', 'print': current})
        elif generic and kind in (0, 1, 2):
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


def league(con, lang: str, lid: int, shown: dict[int, list[int]] | None = None, made_from: str = '') -> dict | None:
    """The league screen, in one query: its teams, countries and advertising board as their lists have them (shown: as
    adboards'), the user's tournament made of it and the form. `tournaments_old`: the stored tournaments are not of
    `made_from` (f14api.tournament_data), so `tournament_id` may not be of today."""
    of_game = 'SELECT team_id FROM league_teams WHERE league_id = l.id AND NOT l.is_new'
    teams_of = f"""{_team_lines()} WHERE t.id IN (SELECT team_id FROM v_league_teams WHERE league_id = l.id
                   UNION ALL {of_game})"""
    # its own country, then the ones it also shows in
    shows_in = f"""SELECT l.country_id UNION ALL SELECT j.value FROM p.fields f, json_each(f.value) j
                   WHERE f.kind = 'league' AND f.id = l.id AND f.field = 'extra_countries'"""
    row = con.execute(f"""
        WITH l AS MATERIALIZED (
            SELECT l.id, {_league_name()} AS name, l.db_name, l.level, l.country_id, l.has_logo, l.is_new,
                   (SELECT {_country_name()} FROM v_nations n WHERE n.id = l.country_id) AS country,
                   -- a created league: the row the patch makes its own of, the model league's (a game without it:
                   -- another of its leagues, as the patch does)
                   COALESCE(CASE WHEN l.is_new THEN (SELECT raw FROM leagues ORDER BY id = {fifa14.TEMPLATE_LEAGUE} DESC, id
                                                     LIMIT 1) END, l.raw) AS raw,
                   {_hidden_by_countries('l')} AS hidden_by_countries
            FROM v_leagues l WHERE l.id = :lid)
        SELECT l.*, {_dates('league', 'l')}, {_flag('hidden', 'league', 'l')} AS hidden,
               (SELECT country_id FROM leagues WHERE id = l.id) AS game_country,
               (SELECT json_group_array(json_array(team_id, hidden)) FROM (
                   SELECT team_id, hidden FROM v_league_teams WHERE league_id = l.id ORDER BY ord, team_id)) AS members,
               EXISTS (SELECT 1 FROM p.league_members_set WHERE league_id = l.id) AS teams_changed,
               (SELECT json_group_array(team_id) FROM ({of_game} ORDER BY team_id)) AS game_team_ids,
               {_json_rows(teams_of, TEAM_LINE)} AS teams,
               {_json_rows(f"{_country_lines()} WHERE n.id <> 0 AND n.id IN ({shows_in})", COUNTRY_LINE)}
                   AS countries,
               {_linked_board('league', 'l')} AS adboard,
               (SELECT json_group_object(slot, updated_at) FROM p.pictures WHERE kind = 'league' AND id = l.id)
                   AS own_pictures,
               (SELECT t.tournament_id FROM tournament_today t WHERE t.leagues = '[' || l.id || ']' AND EXISTS (
                    SELECT 1 FROM p.fields WHERE kind = 'tournament' AND id = t.tournament_id AND field = 'format'
                    AND json_extract(value, '$') = 'league') ORDER BY 1 LIMIT 1) AS tournament_id,
               EXISTS (SELECT 1 FROM p.created WHERE kind = 'tournament')
                   AND COALESCE((SELECT made_from FROM tournament_total), '') <> :made_from AS tournaments_old,
               {LANGUAGES_JSON} AS languages, {_names_json('league', 'l')} AS names,
               {_own_names_json('league', 'l')} AS saved_names, {_form_sql('league', 'l', 'l.raw')}
        FROM l""", {'lang': lang, 'lid': lid, 'shown': json.dumps(shown or {}), 'made_from': made_from}).fetchone()
    if row is None:
        return None
    out = dict(row)
    raw = json.loads(out['raw'])
    if out['is_new']:  # the row the patch writes: the model's with the new league's values
        raw.update({k: v for k, v in fifa14.new_league_values(lid).items() if k in raw})
    members, own_pictures = json.loads(out.pop('members')), json.loads(out['own_pictures'])
    in_league = {tid for tid, _ in members}
    team_rows = [_team_line(r) for r in json.loads(out['teams'])]
    boards, names = json.loads(out['adboard']), _name_table(out['names'])
    game_country = out.pop('game_country')
    form = _form_of(out, 'league', raw)
    return {**out, **{k: bool(out[k]) for k in ('is_new', 'hidden', 'hidden_by_countries', 'teams_changed',
                                                'tournaments_old')},
            'has_logo': bool(out['has_logo']) or 'logo' in own_pictures, 'game_has_logo': bool(out['has_logo']),
            'own_logo': own_pictures.get('logo'), 'own_pictures': own_pictures,
            'game_hidden': game_country in (0, *fifa14.UNLISTED_NATIONS),
            'names': names, 'original_names': names, 'saved_names': _name_table(out['saved_names']),
            'name_keys': LEAGUE_NAME_KEYS, 'languages': json.loads(out['languages']),
            'team_ids': [tid for tid, _ in members], 'hidden_team_ids': [tid for tid, hidden in members if hidden == 1],
            'teams': [r for r in team_rows if r['id'] in in_league],
            # the game's teams of the league the user took out of it ("the game's teams again" shows them before Save)
            'game_team_ids': json.loads(out['game_team_ids']),
            'game_teams': [r for r in team_rows if r['id'] not in in_league],
            'countries': [_country_line(r) for r in json.loads(out['countries'])],
            'adboard': _board_line(boards[0]) if boards else None, **form, 'raw': raw}


def game_stadium_values(con, sid: int) -> dict:
    """The editor's values of one of the game's stadiums, as the game has them (not the project's changes)."""
    row = con.execute('SELECT name, raw FROM stadiums WHERE id = ?', (sid,)).fetchone()
    if row is None:
        return {}
    return {'name': row['name'], **fields.original_values('stadium', json.loads(row['raw'] or '{}'))}


def stadium_copies(con, lang: str) -> list:
    """Every stadium a package brought, with what the window of the copies shows and what tells a copy of the game's
    (f14mod.stadium_copies.PACKAGE_STADIUMS), in one query."""
    return con.execute(f"""SELECT x.id, x.source_id, x.changed, x.dressing, x.scene, x.size,
                       {_stadium_name()} AS name,
                       (SELECT {_stadium_name('g')} FROM v_stadiums g WHERE g.id = x.source_id) AS game_name,
                       (SELECT COUNT(*) FROM v_team_stadiums t WHERE t.stadium_id = x.id) AS teams
                       FROM ({copies.PACKAGE_STADIUMS.format(p='p.')}) x JOIN v_stadiums s ON s.id = x.id
                       ORDER BY fold(name), x.id""", {'lang': lang, **copies.PARAMS}).fetchall()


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


PLAYER_TEAM = ('id', 'name', 'jersey', 'position', 'hidden', 'national_of', 'is_new', 'team_hidden', 'squad_size', 'slots',
               'ord')


def _player_team(r: dict) -> dict:
    del r['ord']
    for key in ('hidden', 'team_hidden', 'is_new'):  # (team_hidden: the team is out of the patch everywhere)
        r[key] = bool(r[key])
    r['position_name'] = fifa14.position_name(r['position'])
    r['slots'] = _team_slots(r['slots'])
    return r


def player(con, lang: str, pid: int) -> dict | None:
    """The player screen, in one query: the player with the project's changes, his teams, the boots and gloves he wears
    and the form."""
    # (its teams by their ids first, as _roster_lines)
    teams_of = f"""SELECT t.id, {_team_name('abbr15')} AS name, tp.jersey, tp.position, tp.hidden, t.national_of, t.is_new,
                          {_flag('hidden', 'team', 't')} AS team_hidden, tp.ord, {_team_slots_sql('t')} AS slots,
                          COALESCE(q.players, 0) AS squad_size
                   FROM places tp JOIN v_teams t ON t.id = tp.team_id
                   -- (his teams' squads counted at once: team by team, the database would go through every squad)
                   LEFT JOIN (SELECT team_id, COUNT(*) AS players FROM v_team_players WHERE hidden = 0
                              AND team_id IN (SELECT team_id FROM places) GROUP BY team_id) q ON q.team_id = t.id
                   WHERE t.id IN (SELECT team_id FROM places)"""
    row = con.execute(f"""
        WITH pl AS MATERIALIZED (SELECT * FROM v_players WHERE id = :pid),
             places AS MATERIALIZED (SELECT * FROM v_team_players WHERE player_id = :pid)
        SELECT pl.id, {_player_name()} AS name, pl.first, pl.last, pl.common, pl.jersey_name, pl.is_new, pl.overall,
               pl.potential, pl.position, pl.birthdate, pl.height, pl.nationality, pl.has_photo, pl.raw,
               {_dates('player', 'pl')}, {_flag('hidden', 'player', 'pl')} AS hidden,
               {_suspect('birthdate')} AS birthdate_suspect, {_suspect('nationality')} AS nationality_suspect,
               (SELECT template FROM p.player_sources WHERE player_id = pl.id) AS template,
               (SELECT updated_at FROM p.pictures WHERE kind = 'player' AND id = pl.id AND slot = 'photo') AS own_photo,
               (SELECT json_group_array(name) FROM p.player_files WHERE player_id = pl.id) AS face_files,
               {_json_rows(teams_of, PLAYER_TEAM, 'national_of IS NOT NULL, ord, id')} AS teams,
               {_worn_sql('player', 'pl', 'pl.raw', 'boot', 'shoetypecode')} AS boots,
               {_worn_sql('player', 'pl', 'pl.raw', 'glove', 'gkglovetypecode')} AS gloves,
               {_form_sql('player', 'pl', 'pl.raw')}
        FROM pl""", {'lang': lang, 'pid': pid}).fetchone()
    if row is None:
        return None
    out = dict(row)
    raw, is_new = json.loads(out['raw'] or '{}'), bool(out['is_new'])
    names = {k: v for k in ('first', 'last', 'common', 'jersey_name') if (v := out.pop(k))}
    form = _form_of(out, 'player', raw, names)
    if is_new:  # a created player starts empty: his names are his own
        form['values'].update({k: '' for k in fields.NAME_FIELDS})
        form['values']['face'] = None
    face_files, face = json.loads(out.pop('face_files')), form['saved'].get('face')
    if face and face.get('source') == 'pack':
        out['face_stored'] = bool(face_files)
        if face_files:  # what the saved face does not bring (the screen lists it every time it is opened)
            hair = form['saved'].get('hairtypecode', form['values'].get('hairtypecode'))
            out['face_missing'] = facepack.missing_parts(face_files, bald=hair == 0)
    return {
        **out, 'names': names, 'is_new': is_new, 'hidden': bool(out['hidden']),
        'birthdate_suspect': bool(out['birthdate_suspect']), 'nationality_suspect': bool(out['nationality_suspect']),
        'position_name': fifa14.position_name(out['position']), 'weight': raw.get('weight'),
        'nationality_name': form['refs']['nation'].get(out['nationality']), 'has_photo': bool(out['has_photo']),
        'game_face': bool(raw.get('headclasscode') == 0) and not is_new,
        'attributes': {name: raw[col] for col, name in fifa14.ATTRIBUTES.items() if col in raw},
        'trait_keys': list(fifa14.TRAITS),
        'teams': [_player_team(r) for r in json.loads(out['teams'])], 'max_squad': fifa14.MAX_SQUAD,
        'boots': _worn(out['boots']), 'gloves': _worn(out['gloves']), **form, 'raw': raw,
    }


def player_codes(con) -> dict[str, list[int]]:
    """{field: every value the game's players have} of the codes the database can store many values of."""
    wide = [spec.name for spec in fields.PLAYER if spec.kind == 'code' and spec.max - spec.min > 15]
    values = ', '.join(f"json_group_array(DISTINCT {n if n in catalog.PLAYER_CODES else f"json_extract(raw, '$.{n}')"})"
                       for n in wide)
    return {n: sorted(v for v in json.loads(found) if v is not None)
            for n, found in zip(wide, con.execute(f'SELECT {values} FROM players').fetchone())}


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


def _stadium_details() -> str:
    """SQL: the stadiums as their screen has them (STADIUM_DETAIL), before _stadium_detail; `s` = v_stadiums."""
    def named(column: str) -> str:
        return f'(SELECT {_stadium_name("x")} FROM v_stadiums x WHERE x.id = {column})'
    of_folder = '(SELECT folder_stadium FROM p.stadium_sources WHERE stadium_id = s.id)'
    return f"""SELECT s.id, {_stadium_name()} AS name, s.raw, s.is_new, {_dates('stadium', 's')},
                      -- a created stadium left out of the patch (Hide; the game's stadiums are not hidden)
                      {_flag('hidden', 'stadium', 's')} AS hidden,
                      (SELECT COUNT(*) FROM v_team_stadiums WHERE stadium_id = s.id) AS team_count,
                      -- a created stadium: the game stadium it starts from
                      s.source AS template, CASE WHEN s.is_new THEN {named('s.source')} END AS template_name,
                      -- the game stadium the files of the stadium's folder were made for (its data fit them)
                      {of_folder} AS folder_stadium, {named(of_folder)} AS folder_stadium_name,
                      (SELECT json_group_array(json_array(kind, variant, path)) FROM (
                          SELECT * FROM stadium_files WHERE stadium_id = s.source ORDER BY path)) AS game_files,
                      (SELECT json_group_object(name, size) FROM p.stadium_scene WHERE stadium_id = s.id) AS scene,
                      (SELECT json_group_array(slot) FROM p.pictures WHERE kind = 'stadium' AND id = s.id) AS slots,
                      {_names_json('stadium', 's')} AS original_names, {_own_names_json('stadium', 's')} AS saved_names,
                      {_form_sql('stadium', 's', 's.raw')}
               FROM v_stadiums s"""


STADIUM_DETAIL = ('id', 'name', 'raw', 'is_new', 'created_at', 'updated_at', 'hidden', 'team_count', 'template',
                  'template_name', 'folder_stadium', 'folder_stadium_name', 'game_files', 'scene', 'slots',
                  'original_names', 'saved_names', 'form_saved', 'form_edited', 'form_nations', 'form_teams')


def _stadium_detail(r: dict, lang: str, languages: list[str], files) -> dict:
    """One stadium (the game's or one the user created) with the project's changes over it: names, capacity, year,
    country, home team, the times of day and weather it allows, its menu pictures and scene files (`files` = the
    game's files, to say where each one is and which times of day the 3D preview can show), and the edit form
    (`values` = the game's; a created stadium: the row of the stadium it starts from)."""
    sid, is_new, game_raw = r['id'], bool(r['is_new']), _parsed(r['raw']) or {}
    form = _form_of(r, 'stadium', game_raw)
    raw = {**game_raw, **fields.to_columns('stadium', form['saved'])}
    game_names, own_names = _name_table(r.pop('original_names')), _name_table(r.pop('saved_names'))
    # a created stadium's database name is its full name (builder.add_created), unless the user set one
    names = {'database': raw.get('name') or '' if not is_new or form['saved'].get('name') else ''}
    own, of_game = own_names.get('full') or {}, game_names.get('full') or {}
    names['full'] = own.get(lang) or own.get('*') or of_game.get(lang, of_game.get(FALLBACK_LANG))
    if names['full'] and is_new and not names['database']:
        names['database'] = names['full'][:60]
    country_id, home_id = raw.get('countrycode'), raw.get('hometeamid')
    home = form['refs']['team'].get(home_id) if isinstance(home_id, int) and home_id > 0 else None
    scene, slots, source = _parsed(r.pop('scene')), _parsed(r.pop('slots')), r['template']
    pictures: dict[str, list[int]] = {}
    file_rows = []
    for kind, variant, path in _parsed(r.pop('game_files')):
        if kind != 'scene':
            pictures.setdefault(kind, []).append(variant)
        elif not scene:
            file_rows.append({'path': path, 'where': files.where(path)})
    if scene:
        own_files = {stadium_files.own_name(n, sid): size for n, size in scene.items() if n not in stadium_files.SETTINGS}
        file_rows = [{'path': p, 'where': 'project', 'size': size} for p, size in sorted(own_files.items())
                     if not p.startswith('data/ui/')]
        for p in own_files:
            for kind, regex in fifa14.STADIUM_PICTURES.items():
                m = regex.match(p)
                if m:
                    pictures.setdefault(kind, []).append(int(m.group(2)))
    own_pictures = [v for v in stadium_files.PICTURE_VARIANTS if stadium_files.picture_slot(v) in slots]
    return {
        **r,
        'names': {k: v for k, v in names.items() if v},
        'hidden': bool(r['hidden']),
        'capacity': raw.get('capacity'),
        'year_built': raw.get('yearbuilt'),
        'country_id': country_id,
        'country': form['refs']['nation'].get(country_id) if country_id else None,
        'home_team': {'id': home_id, 'name': home} if home is not None else None,
        'conditions': fifa14.stadium_conditions(raw),
        'pictures': sorted(set(pictures.get('large') or pictures.get('small') or [])
                           | (set(own_pictures) if is_new else set())),
        'files': file_rows,
        # 3D preview: 1 = day, 3 = night
        'times': stadium3d.available(stadium_files.SceneList(files, sid, scene, source), sid),
        'is_new': is_new, 'template': source if is_new else None,
        # whether the scene is its own (a stadium's folder) and the menu pictures (variants) the user replaced
        'own_scene': bool(scene), 'own_pictures': own_pictures,
        # the picture of the stadium's "tournament" part the user gave it (f14mod.dressing)
        'own_dressing': dressing.SLOT in slots,
        'name_keys': STADIUM_NAME_KEYS, 'languages': languages,
        # a created stadium: the game's leftover StadiumName_<id> texts (some free ids have them) are not its own
        'original_names': {} if is_new else game_names, 'saved_names': own_names,
        **form,
        'raw': raw,
    }


STADIUM_TEAM = ('id', 'name', 'has_crest', 'is_new', 'stadium_custom_name', 'league', 'edited')


def stadium(con, lang: str, sid: int, files) -> dict | None:
    """The stadium screen, in one query: the stadium (_stadium_detail) and the teams that play in it (the user's choices
    included), with the name each gives it."""
    teams_in = f"""SELECT t.id, {_team_name('full')} AS name, t.has_crest, t.is_new, x.custom_name AS stadium_custom_name,
                          (SELECT {_league_name('l')} FROM v_leagues l WHERE l.id = {_first_league()}) AS league,
                          {_edited('team', 't')} AS edited
                   FROM v_team_stadiums x JOIN v_teams t ON t.id = x.team_id WHERE x.stadium_id = st.id"""
    row = con.execute(f"""
        WITH st AS MATERIALIZED ({_stadium_details()} WHERE s.id = :sid)
        SELECT st.*, {_json_rows(teams_in, STADIUM_TEAM, 'fold(name)')} AS teams, {LANGUAGES_JSON} AS languages
        FROM st""", {'lang': lang, 'sid': sid}).fetchone()
    if row is None:
        return None
    out = dict(row)
    teams_of, codes = json.loads(out.pop('teams')), json.loads(out.pop('languages'))
    return {**_stadium_detail(out, lang, codes, files),
            'teams': [{**t, **{k: bool(t[k]) for k in ('has_crest', 'is_new', 'edited')}} for t in teams_of]}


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


def _country_lines() -> str:
    """SQL: the countries as their list has them (COUNTRY_LINE), before _country_line."""
    # the game's players are counted by their index, the project's (their nationality is worked out) all at once
    return f"""SELECT n.id, {_country_name()} AS name, n.is_new, n.has_flag,
                 COALESCE({_saved('country', 'n', 'flag_from')}, n.id) AS flag_id,
                 (SELECT updated_at FROM p.pictures WHERE kind = 'country' AND id = n.id AND slot = 'flag')
                     AS own_flag,
                 (SELECT COUNT(*) FROM v_leagues l WHERE {_in_country('l', 'n.id')}) AS league_count,
                 (SELECT COUNT(*) FROM players WHERE nationality = n.id) + COALESCE(pc.player_count, 0)
                     AS player_count, n.confederation,
                 {_flag('hidden', 'country', 'n')} AS hidden,
                 n.id IN ({', '.join(map(str, fifa14.UNLISTED_NATIONS))}) AS game_hidden,
                 {_edited('country', 'n')} AS edited, {_dates('country', 'n')}, n.search AS search
                 FROM v_nations n
                 LEFT JOIN (SELECT nationality, COUNT(*) AS player_count FROM v_players WHERE is_new = 1
                            GROUP BY nationality) pc ON pc.nationality = n.id"""


COUNTRY_LINE = ('id', 'name', 'is_new', 'has_flag', 'flag_id', 'own_flag', 'league_count', 'player_count', 'confederation',
                'hidden', 'game_hidden', 'edited', 'created_at', 'updated_at')


def _country_line(r: dict) -> dict:
    r.pop('search', None)
    for key in ('is_new', 'edited', 'hidden', 'game_hidden', 'has_flag'):
        r[key] = bool(r[key])
    base = r['flag_id']
    if r['is_new'] and base == r['id']:
        base = fifa14.TEMPLATE_NATION
    r['base_flag_id'] = base  # the flag shown when the country has no picture of its own
    if r['own_flag']:
        r['flag_id'] = r['id']  # its own picture: /api/image/flag/<id> draws it
    elif r['is_new'] and r['flag_id'] == r['id']:
        r['flag_id'] = fifa14.TEMPLATE_NATION  # a created country without a choice: Rest of World's flag
    return r


def countries(con, lang: str, q='', sort=None, direction=None, page=1, size=DEFAULT_PAGE_SIZE,
              only: int | None = None, origin: str | None = None, status: str | None = None,
              ids: list[int] | None = None, confederation: int | None = None) -> dict:
    params: dict = {'lang': lang}
    select = _country_lines()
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
        _country_line(r)
    return out


def country(con, lang: str, cid: int) -> dict | None:
    """The country screen, in one query: its line of the list, its leagues as theirs, its row of the game's tables (read-only
    for now) and the form."""
    leagues_in = f"{_league_lines()} WHERE {_in_country('l', 'c.id')}"
    row = con.execute(f"""
        WITH c AS MATERIALIZED (SELECT * FROM ({_country_lines()} WHERE n.id = :cid))
        SELECT c.*, {_json_rows(leagues_in, LEAGUE_LINE)} AS leagues, r.raw, r.audio,
               (SELECT json_object('id', t.id, 'name', {_team_name('full')}) FROM v_teams t
                WHERE NOT c.is_new AND t.id >= 0 AND t.id = json_extract(r.raw, '$.teamid')) AS national_team,
               {LANGUAGES_JSON} AS languages, {_names_json('country', 'c')} AS original_names,
               {_own_names_json('country', 'c')} AS saved_names, {_form_sql('country', 'c', "'{}'")}
        FROM c
        -- a created country: the row the patch makes its own of, the copied country's or the model's
        LEFT JOIN nations r ON r.rowid = CASE WHEN c.is_new THEN
            (SELECT row FROM (SELECT rowid AS row, id = {_saved('country', 'c', 'copy_of')} AS copied,
                                     id = {fifa14.TEMPLATE_NATION} AS model FROM nations)
             ORDER BY copied DESC, model DESC, row LIMIT 1)
            ELSE (SELECT rowid FROM nations WHERE id = c.id) END""", {'lang': lang, 'cid': cid}).fetchone()
    if row is None:
        return None
    out = _country_line(dict(row))
    form = _form_of(out, 'country', {})
    raw, audio = json.loads(out['raw'] or '{}'), _parsed(out['audio'])
    names = _name_table(out['saved_names'])
    if out['is_new']:  # the row the patch writes for it (builder.add_created): that one with its own id
        # (its sound row: only a copied country's)
        audio = {**audio, 'nationid': cid} if form['saved'].get('copy_of') and audio else None
        full = names.get('full') or {}
        name = full.get('*') or full.get('eng_us') or next(iter(full.values()), '') or f'Country {cid}'
        raw = {**raw, 'nationid': cid, 'nationname': name[:44], 'top_tier': 0, 'teamid': -1} if out['raw'] else {}
    return {**out, 'national_team': _parsed(out['national_team']), 'top_tier': raw.get('top_tier'), 'raw': raw,
            'audio': audio, 'name_keys': COUNTRY_NAME_KEYS, 'languages': json.loads(out['languages']),
            'original_names': {} if out['is_new'] else _name_table(out['original_names']), 'saved_names': names,
            'leagues': [_league_line(r) for r in json.loads(out['leagues'])], **form}


def free_country_id(con) -> int | None:
    used = {r[0] for r in con.execute('SELECT id FROM v_nations')}
    return next((i for i in range(1, fifa14.MAX_NATION_ID + 1) if i not in used), None)


def free_league_id(con) -> int | None:
    used = {r[0] for r in con.execute('SELECT id FROM v_leagues')} | set(fifa14.RESERVED_LEAGUES)
    return next((i for i in range(fifa14.FIRST_FREE_LEAGUE, fifa14.MAX_LEAGUE_ID + 1) if i not in used), None)


def league_link_count(con) -> int:
    return con.execute('SELECT COUNT(*) FROM v_league_teams').fetchone()[0]
