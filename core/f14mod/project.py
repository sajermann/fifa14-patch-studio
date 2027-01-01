"""The user's work: what was changed over the clean game, in a SQLite file, one entity at a time.

Every save writes one entity whole (its form, as the screen sends it); nothing is kept as a global draft. The file
holds only differences from the originals: deleting an entity's rows gives the original back.

Names of teams and leagues (language strings): one row per (entity, name key, language); language '*' is the value
for every language that has no value of its own.
Fields (database values, see f14mod.fields): one row per (kind, entity, field) with the value as JSON.

Schema 2 (adds league names and fields) opens schema 1 files as they are: the new tables start empty.
Schema 3 (17/11/2026) adds what the user creates (free countries and leagues; later teams and players) and the teams
of a league: `created` lists the new entities (their names and fields live in the same tables as the edits), and
`league_members` holds the whole team list of every league whose teams were changed (`league_members_set`), in order;
a league without a row there keeps the game's teams; `pictures` keeps the user's pictures (PNG) of an entity by
slot (a country's 'flag', a league's 'logo'), so the project stays one file. Older files open as they are (the new
tables start empty).
Schema 4 (17/11/2026) adds `hidden` (the Hide button, same rule as the Street Studio): a created entity that is
hidden is left out of the patch (kept in the project, nothing of it is built); an original one is hidden in the game by
the project (Kick-off and tournament lists; see builder.write_visibility). `visible()` is the project the builder
sees: without the hidden created entities, and with `hidden_in_game` = the hidden originals.
Schema 5 (19/11/2026) adds the team's own things (test TN1): `team_sources` (a created team: the game team it starts
from and whether its crest and kits are copied), `team_rosters` (the whole squad of a team whose squad was changed,
`team_rosters_set`: player, order, jersey number and lineup slot: a position code 0-27 for the 11 starters, 28 bench,
29 out of the squad) and `team_kits` (each kit of a team the user changed: where it comes from, as JSON; its pictures
live in `pictures`, slots `kit<type>_jersey`/`_shorts`/`_mini`). A team's crest picture is slot `crest`. Older files
open as they are.
Schema 6 (19/11/2026) adds the player's own things: `player_sources` (a created player: the game player whose row it
starts from), `player_files` (the files of the face picked from a pack, kept in the project so it stays one file:
name = the kind of fifa14.PLAYER_FACE_FILES) and `team_rosters.hidden` (a player left out of the patch in that team
only, kept in its squad on the screen: same rule as the Street Studio). A player's photo is picture slot `photo`.
Older files open as they are (the new column is added).
Schema 7 (19/11/2026) adds `league_members.hidden` (a team left out of the patch in that league only, kept in its list
on the screen). Older files open as they are (the new column is added).
Schema 8 (23/11/2026) adds `dates`: when each entity of the project was created and last changed (Unix time, UTC;
same rule as the Street Studio). A created entity is created when the user creates it; a game entity when it is first
changed. `updated_at` only moves when something of the entity really changed (saving the same form again keeps it);
an original whose changes are all undone leaves the project, and its dates with it. Older files get their dates from
what they had: a created entity's `created.created_at`, and the last save of `edited` (an original edited before
schema 8 has no creation date, as in the Street Studio).
Schema 9 (23/11/2026) adds the stadiums: `stadium` is a kind of entity (its names in `stadium_names`, its fields in
`fields`; only the game's stadiums, none created yet) and `team_stadiums` holds the stadium a team plays in when the
user changed it (one per team, as in the game's teamstadiumlinks). Older files open as they are (the new tables start
empty).
Schema 10 (23/11/2026): a game entity changed by the project only has `updated_at` (the project never created it, same
rule as the Street Studio); files of schemas 8 and 9 lose the creation date they gave the game's entities.
Schema 11 (24/11/2026) adds the advertising boards (tests PL1-PL5): `adboard` is a kind the user creates (its name in
`fields` as 'name', its picture in `pictures`, slot 'board'), and `team_adboards` / `league_adboards` link a team or a
league to one board (one each; a board may be linked to many). Older files open as they are (the new tables start
empty).
Schema 12 (24/11/2026): the game's boards are entities too (kind `adboard`, id = the game's board number, at most
GAME_ADBOARD_MAX; edited = its picture replaced, like any original) and the boards the user creates take ids from
FIRST_OWN_ADBOARD, so the two never meet; schema 11 files get their created boards (and their links) renumbered.
Schema 13 (24/11/2026) adds boots, goalkeeper gloves and balls (f14mod.equipment): kinds `boot`,
`glove` and `ball`, id = their code in the game (the game's own items are edited like any original; a new one takes a
free code when it is created); their name, credits and credits page are fields ('name', 'credits', 'credits_url'), the
files of the pack they come from are kept in `equipment_files` (name 'mesh' or 'texture') and their picture in
`pictures` (slot 'thumbnail'). A player wears one through his fields shoetypecode / gkglovetypecode and a team plays
with one through balltype. Older files open as they are (the new table starts empty).
Schema 14 (25/11/2026) adds the stadiums the user creates: kind `stadium` in `created` (ids from
FIRST_OWN_STADIUM, above the clean game's), `stadium_sources` (the game stadium whose database row it starts from and
whose scene and menu pictures it uses until it has its own) and `stadium_scene` (the scene files of a downloaded
stadium: name = the game path with STADIUM_ID_MARK for the stadium id, data, and a digest so a change is found
without reading the files). A stadium made from scratch has template NULL: blank (no scene, no pictures) until the
user gives it a folder and fills the fields the game needs (fields.STADIUM_REQUIRED); until then it stays out of the
patch (Project.incomplete_stadiums). `folder_stadium` = the game stadium the folder's files were made for (its row
fits the scene: the screen offers its values). A game stadium can take a folder too: its row in `stadium_sources` has
template NULL and the folder's stadium; its files go into the patch under its own id. The menu pictures the user gives a stadium (the game's or a created one) are picture
slots STADIUM_PICTURE, one per variant. Older files open as they are (the new
tables start empty).
Since 25/11/2026 a team made from scratch has `team_sources.template` NULL (no table changes): blank like a stadium from
scratch (fields.TEAM_REQUIRED, its stadium and squad empty, the tactics at fields.TEAM_DEFAULTS) and out of the patch
until it has them (Project.incomplete_teams). Teams made from scratch before keep the model team they started from.
Same for a player made from scratch since 25/11/2026: `player_sources.template` NULL, blank (fields.PLAYER_DEFAULTS,
fields.PLAYER_REQUIRED empty) and out of the patch until those are filled (Project.incomplete_players); the ones made
before keep the model player's values.
Schema 15 (26/11/2026): the files (pictures, face files, pack files, stadium scenes) leave the database: they live in
folders next to it, under `<name>_files/` (f14mod.filestore, as the Street Studio keeps its files beside
database.json), each named after its digest, and the rows of `pictures`, `player_files`, `equipment_files` and `stadium_scene` keep only `file` (the path
in the project folder), `size` and `digest`. Older files (the bytes inside the database) are not converted: they are
refused (ProjectError) and a new project starts.
Schema 16 (26/11/2026) adds `origins`: where an entity that came in by an import came from (`source` = 'pkg:<patch
name>' of an extractor's package or 'prj:<uid>' of a project, `source_id` = its id there, `imported_at`), so importing
from the same source again updates it instead of adding a copy (f14mod.share.plan). `meta` 'uid' = the project's own
id, made the first time it exports. Older files open as they are (the table starts empty).
Schema 18 (28/11/2026) adds `generic_files`: generic eyes and hair a package brought that the game does not have
(f14mod.genericparts: `part` 'eyes' or 'hair', the `code` they got in the project, `name` = the kind of file,
`digest` of the part's files together in `part_digest`, so the same part from another package is found). The patch
writes them at the game's generic paths. Older files open as they are (the table starts empty).
Since 29/11/2026 `generic_files` also keeps the kit number fonts a package brought (until schema 21: part
'kitnumbers', code = the font id, name = the color, part_digest = the font's source); no table changes.
Since 30/11/2026 the game's menus (f14mod.menus) are kept as kind MENU_KIND (id = the menu, menus.MAIN): what the user
changed in `fields` (field 'edits', as menus.clean_edits gives it) and the pictures of its items in `pictures` (slot
MENU_PICTURE + the picture's name, MENU_ANIMATED + the item id, or MENU_PAGE + a page of an item, menus.page_ref). It is not an entity of KINDS (no names, dates,
hide or export); no table changes.
Schema 19 (30/11/2026): the generic eyes become items of their own, like the boots, gloves and balls (kind 'eyes':
`created` + `equipment_files` name 'texture'; the screen Eyes lists, edits, hides and deletes them). The eyes an older
project kept in `generic_files` (part 'eyes') move there when it opens (the same files); hair and number fonts stay in
`generic_files`.
Schema 20 (01/12/2026): the generic hair becomes items of its own the same way (kind 'hair': `equipment_files` names
'mesh' = hair_<code>_1_0, 'texture' = hair_<code>_1_textures, 'lod' = hairlod_<code>_1_0, the last one optional; the
screen Hair lists, edits, hides and deletes them). The hair an older project kept in `generic_files` (part 'hair')
moves there when it opens (the same files); the number fonts stay in `generic_files`.
Schema 21 (03/12/2026): the kit fonts become items of their own too (f14mod.fontitems): kinds 'numberfont'
(`equipment_files` names '0'-'19' = the color codes it has) and 'namefont' (one file, 'font'); the screen Fonts lists,
edits, hides and deletes them. Their field 'marks' says where their files came from. The number fonts an older project
kept in `generic_files` (part 'kitnumbers') move there when it opens, under the same ids (the same files).
Schema 22 (04/12/2026) adds the tournaments of the Tournament Mode (f14mod.tournaments): kind 'tournament', created by the
user (rules in `fields`, names in `tournament_names`, the trophy in `pictures`) or one of the game's, only hidden. The
choices for all of them (first year, what happens to the game's own ones) are kind TOURNAMENTS_KIND (id 0), fields only,
not an entity of KINDS. Older files open as they are (the new table starts empty).
Since 10/12/2026 the generic beards are items of their own the same way (kind 'beard': `equipment_files` names =
the skin each file is, fifa14.BEARD_KEYS: faces/face_0_1_0_<key's codes, the beard's among them>_textures; the screen
Beards lists, hides and deletes them; f14mod.genericparts); no table changes.
The other pictures of the interface (f14mod.interface: backgrounds, menu items of the other screens) are kept the same
way, as kind UI_KIND (id UI_ID), pictures only, slot = the game path; no table changes.
Schema 23 (17/12/2026) adds `team_chants`: a team's crowd chant recordings (f14mod.chants, SPS files in chants/), from a
package or uploaded by the user, with the name, the sample id and the source's references (`meta`, JSON) they came
with. Older files open as they are (the new table starts empty). Since 18/12/2026 `meta` may also hold 'groups', the
sample groups the user picked for the recording (f14mod.chants.groups_of; without it, the groups of the source's
'uses'); no table changes.
Schema 24 (18/12/2026) adds `origin_groups`: for an entity that came in by an import, a digest of each of its parts
(f14mod.share.UPDATE_GROUPS) as it came in, and a row with `grp` '' that says they were kept; the next import from the
same source tells the parts the user changed since (f14mod.share.update_groups). Older files open as they are (the
table starts empty: every part that differs counts as changed by the user).
Schema 25 (21/12/2026) adds `player_overalls`: the overall the attributes of each edited or created player give
(f14mod.overall), written with every save and import. It goes over the game's rows, so `meta` 'overalls_of' says which
game it was worked out from; use_game fills it for older files and works it out again for another game.
Schema 26 (21/12/2026) adds what the tournaments are today, for the list: `tournament_today` (of each of the user's),
`tournament_out` (the game's that leave the patch) and `tournament_total` (one row: what they were worked out from).
They depend on the leagues, teams, squads, countries and rules, so triggers (TOURNAMENT_TRIGGERS) drop that row when one of
them changes, whoever writes it, and f14api.tournament_data works them out again after the save or import.
Schema 27 (21/12/2026) adds to them what the tournament's screen shows: `tournament_today.preview` (the phases with
their dates and the ready-made formats that fit) and `tournament_total.leagues` (the leagues the patch will have).
Schema 28 (01/01/2027) adds `player_suspects`: which values of an imported player its package says are placeholders of
the source patch (the same in nearly every player). Only a mark for the screens; a save with another value takes it
off. Older files open as they are (the new table starts empty).
"""
import hashlib
import json
import os
import sqlite3
import time

from . import fifa14, formation as formations, overall
from .fields import PLAYER_DEFAULTS
from .filestore import CHANTS, EQUIPMENT as EQUIPMENT_FOLDERS, EQUIPMENT_EXT, FACES, GENERIC, PICTURES, STADIUMS, FileStore, StoredFile

SCHEMA_VERSION = 28  # 25: player_overalls; 26: tournament_today; 27: its preview; 28: player_suspects
FILES_SUFFIX = '_files'  # project.sqlite keeps its files in project_files/ (f14mod.filestore)
DEFAULT_LANG = '*'
KINDS = ('team', 'league', 'player', 'country', 'stadium', 'adboard', 'boot', 'glove', 'ball', 'formation', 'eyes',
         'hair', 'numberfont', 'namefont', 'tournament', 'beard')
EQUIPMENT_KINDS = ('boot', 'glove', 'ball', 'eyes', 'hair', 'numberfont', 'namefont', 'beard')
# the pack files a created item needs before it enters the patch (every glove wears the game's one glove mesh)
EQUIPMENT_NEEDS = {'boot': ('mesh', 'texture'), 'glove': ('texture',), 'ball': ('mesh', 'texture'),
                   'eyes': ('texture',), 'hair': ('mesh', 'texture'),  # hair: its 'lod' is optional (bald from afar)
                   'numberfont': (), 'namefont': ('font',),  # number fonts: at least one color (equipment_missing)
                   'beard': ()}  # a beard: at least one of its skins (equipment_missing)
FONT_KINDS = ('numberfont', 'namefont')  # the kit fonts (f14mod.fontitems)
EYES = 'eyes'  # the generic eyes: an equipment kind (its file 'texture') and genericparts' part of the same name
HAIR = 'hair'  # the generic hair: an equipment kind (files 'mesh', 'texture', 'lod') and genericparts' part
BEARD = 'beard'  # the generic beard: an equipment kind (one file per skin, fifa14.BEARD_KEYS) and genericparts' part
# the generic parts kept as items of the equipment kind of the same name: {kind: {item's file: genericparts' kind}}
GENERIC_ITEMS = {EYES: {'texture': 'eyes'}, HAIR: {'mesh': 'hair', 'texture': 'hair_textures', 'lod': 'hairlod'},
                 BEARD: {key: key for key in fifa14.BEARD_KEYS}}
NAME_TABLES = {'team': ('team_names', 'team_id'), 'league': ('league_names', 'league_id'),
               'country': ('country_names', 'country_id'), 'stadium': ('stadium_names', 'stadium_id'),
               'tournament': ('tournament_names', 'tournament_id')}

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS edited (kind TEXT, id INTEGER, updated_at INTEGER, PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS team_names (team_id INTEGER, key TEXT, lang TEXT, text TEXT,
                                       PRIMARY KEY (team_id, key, lang));
CREATE TABLE IF NOT EXISTS league_names (league_id INTEGER, key TEXT, lang TEXT, text TEXT,
                                         PRIMARY KEY (league_id, key, lang));
CREATE TABLE IF NOT EXISTS fields (kind TEXT, id INTEGER, field TEXT, value TEXT, PRIMARY KEY (kind, id, field));
CREATE TABLE IF NOT EXISTS country_names (country_id INTEGER, key TEXT, lang TEXT, text TEXT,
                                          PRIMARY KEY (country_id, key, lang));
CREATE TABLE IF NOT EXISTS created (kind TEXT, id INTEGER, created_at INTEGER, PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS league_members_set (league_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS league_members (league_id INTEGER, team_id INTEGER, ord INTEGER, hidden INTEGER DEFAULT 0,
                                           PRIMARY KEY (league_id, team_id));
CREATE TABLE IF NOT EXISTS pictures (kind TEXT, id INTEGER, slot TEXT, file TEXT, size INTEGER, digest TEXT,
                                     updated_at INTEGER, PRIMARY KEY (kind, id, slot));
CREATE TABLE IF NOT EXISTS hidden (kind TEXT, id INTEGER, PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS team_sources (team_id INTEGER PRIMARY KEY, template INTEGER, copy INTEGER);
CREATE TABLE IF NOT EXISTS team_rosters_set (team_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS team_rosters (team_id INTEGER, player_id INTEGER, ord INTEGER, jersey INTEGER,
                                         slot INTEGER, PRIMARY KEY (team_id, player_id));
CREATE TABLE IF NOT EXISTS team_kits (team_id INTEGER, kind INTEGER, config TEXT, PRIMARY KEY (team_id, kind));
CREATE TABLE IF NOT EXISTS player_sources (player_id INTEGER PRIMARY KEY, template INTEGER);
CREATE TABLE IF NOT EXISTS player_overalls (player_id INTEGER PRIMARY KEY, overall INTEGER);
CREATE TABLE IF NOT EXISTS player_suspects (player_id INTEGER PRIMARY KEY, birthdate INTEGER, nationality INTEGER);
CREATE TABLE IF NOT EXISTS player_files (player_id INTEGER, name TEXT, file TEXT, size INTEGER, digest TEXT,
                                         PRIMARY KEY (player_id, name));
CREATE TABLE IF NOT EXISTS dates (kind TEXT, id INTEGER, created_at INTEGER, updated_at INTEGER,
                                  PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS stadium_names (stadium_id INTEGER, key TEXT, lang TEXT, text TEXT,
                                          PRIMARY KEY (stadium_id, key, lang));
CREATE TABLE IF NOT EXISTS tournament_names (tournament_id INTEGER, key TEXT, lang TEXT, text TEXT,
                                             PRIMARY KEY (tournament_id, key, lang));
CREATE TABLE IF NOT EXISTS tournament_today (tournament_id INTEGER PRIMARY KEY, teams INTEGER, leagues TEXT,
                                             first TEXT, last TEXT, error TEXT, preview TEXT);
CREATE TABLE IF NOT EXISTS tournament_out (tournament_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tournament_total (made_from TEXT, stay INTEGER, leagues TEXT);
CREATE TABLE IF NOT EXISTS team_stadiums (team_id INTEGER PRIMARY KEY, stadium_id INTEGER);
CREATE TABLE IF NOT EXISTS team_adboards (team_id INTEGER PRIMARY KEY, adboard_id INTEGER);
CREATE TABLE IF NOT EXISTS league_adboards (league_id INTEGER PRIMARY KEY, adboard_id INTEGER);
CREATE TABLE IF NOT EXISTS equipment_files (kind TEXT, id INTEGER, name TEXT, file TEXT, size INTEGER, digest TEXT,
                                            PRIMARY KEY (kind, id, name));
CREATE TABLE IF NOT EXISTS stadium_sources (stadium_id INTEGER PRIMARY KEY, template INTEGER, folder_stadium INTEGER);
CREATE TABLE IF NOT EXISTS stadium_scene (stadium_id INTEGER, name TEXT, file TEXT, size INTEGER, digest TEXT,
                                          PRIMARY KEY (stadium_id, name));
CREATE TABLE IF NOT EXISTS origins (kind TEXT, id INTEGER, source TEXT, source_id INTEGER, imported_at INTEGER,
                                    PRIMARY KEY (kind, id));
CREATE TABLE IF NOT EXISTS generic_files (part TEXT, code INTEGER, name TEXT, file TEXT, size INTEGER, digest TEXT,
                                          part_digest TEXT, PRIMARY KEY (part, code, name));
CREATE TABLE IF NOT EXISTS team_chants (team_id INTEGER, chant_id TEXT, ord INTEGER, name TEXT, sample_id INTEGER,
                                        meta TEXT, file TEXT, size INTEGER, digest TEXT, updated_at INTEGER,
                                        PRIMARY KEY (team_id, chant_id));
CREATE TABLE IF NOT EXISTS origin_groups (kind TEXT, id INTEGER, grp TEXT, digest TEXT, PRIMARY KEY (kind, id, grp));
CREATE INDEX IF NOT EXISTS origins_source ON origins (source, kind, source_id);
CREATE INDEX IF NOT EXISTS pictures_file ON pictures (file);
CREATE INDEX IF NOT EXISTS player_files_file ON player_files (file);
CREATE INDEX IF NOT EXISTS equipment_files_file ON equipment_files (file);
CREATE INDEX IF NOT EXISTS stadium_scene_file ON stadium_scene (file);
CREATE INDEX IF NOT EXISTS generic_files_file ON generic_files (file);
CREATE INDEX IF NOT EXISTS team_chants_file ON team_chants (file);
"""


def _tournament_triggers() -> str:
    """The triggers that drop `tournament_total` when something the tournaments depend on changes (f14api.tournament_data:
    the leagues and teams the patch will have, the rules). A team's or a player's own values only count for one made
    from scratch, which stays out of the patch while incomplete."""
    def scratch(owner: str, oid: str) -> str:
        return f'EXISTS (SELECT 1 FROM {owner}_sources s WHERE s.{owner}_id = {oid} AND s.template IS NULL)'
    listed = "{row}.kind IN ('team', 'league', 'player', 'country', 'tournament')"
    watched = {
        'created': listed, 'hidden': listed,
        'fields': "{row}.kind IN ('league', 'tournament', 'tournaments') OR "
                  f"{{row}}.kind = 'team' AND {scratch('team', '{row}.id')} OR "
                  f"{{row}}.kind = 'player' AND {scratch('player', '{row}.id')}",
        'team_rosters': scratch('team', '{row}.team_id'), 'team_stadiums': scratch('team', '{row}.team_id'),
        'league_members': '1', 'league_members_set': '1', 'team_sources': '1', 'player_sources': '1'}
    return '\n'.join(
        f'CREATE TRIGGER IF NOT EXISTS tournaments_{table}_{event.lower()} AFTER {event} ON {table} '
        # (once dropped, the other rows of an import have nothing else to check)
        f"WHEN EXISTS (SELECT 1 FROM tournament_total) AND ({when.format(row='OLD' if event == 'DELETE' else 'NEW')}) "
        'BEGIN DELETE FROM tournament_total; END;'
        for table, when in watched.items() for event in ('INSERT', 'UPDATE', 'DELETE'))


TOURNAMENT_TRIGGERS = _tournament_triggers()
ADBOARD_PICTURE = 'board'  # picture slot of an advertising board
MENU_KIND = 'menu'  # the game's menus (f14mod.menus): not an entity of KINDS
MENU_PICTURE = 'tile/'  # + the picture's name: the user's picture of a menu item (f14mod.menus.TILE_FILE)
MENU_ANIMATED = 'anim/'  # + the item id: the picture of an item the game draws with an animation
MENU_PAGE = 'page/'  # + menus.page_ref: the picture of one page of an item (menus.PAGE_FILE)
UI_KIND = 'ui'  # pictures of the interface (f14mod.interface), slot = the game path: not an entity of KINDS
UI_ID = 0
GAME_PATCH_KIND = 'game_patch'  # the game patches switched on (Patches screen): fields of id 0, not an entity
# every game patch the app knows (f14mod.overlays, closeup, crashlog); off by default
GAME_PATCHES = ('custom_scoreboard', 'close_up_heads', 'more_substitutions', 'bigger_bench', 'background_sound', 'crash_log')
TOURNAMENTS_KIND, TOURNAMENTS_ID = 'tournaments', 0  # the choices for every tournament (f14mod.tournaments.config)
EQUIPMENT_PICTURE = 'thumbnail'  # picture slot of a boot, glove or ball (the user's; none = drawn from its files)
GAME_ADBOARD_MAX = 999  # the game's boards are numbered below this (teams.adboardid: 8 bits in the game)
FIRST_OWN_ADBOARD = 1001  # the boards the user creates
FIRST_OWN_STADIUM = 266  # the stadiums the user creates (the clean game's go up to 265; stadiumid has 9 bits)
MAX_STADIUM_ID = 511
STADIUM_ID_MARK = '#'  # stands for the stadium id in the names of stadium_scene
STADIUM_SCENE_NAME = f'data/sceneassets/stadium/stadium_{STADIUM_ID_MARK}.rx3'  # the scene a stadium needs
STADIUM_PICTURE = 'menu_{}'  # picture slot of a stadium's menu picture, per variant (0 1 3 4)
BENCH, RESERVE = 28, 29  # team_rosters.slot of a substitute and of a player out of the squad

Names = dict[str, dict[str, str]]  # {name key: {language or '*': text}}


class ProjectError(ValueError):
    pass


# what the project keeps of each kind of entity besides its names, fields, pictures and hidden flag:
# (table, id column); a change in any of these rows changes the entity's `updated_at`
OWN_TABLES = {
    'league': (('league_members_set', 'league_id'), ('league_members', 'league_id'), ('league_adboards', 'league_id')),
    'team': (('team_sources', 'team_id'), ('team_rosters_set', 'team_id'), ('team_rosters', 'team_id'),
             ('team_kits', 'team_id'), ('team_stadiums', 'team_id'), ('team_adboards', 'team_id'),
             ('team_chants', 'team_id')),
    'player': (('player_sources', 'player_id'), ('player_files', 'player_id'), ('player_suspects', 'player_id')),
    'country': (),
    'stadium': (('stadium_sources', 'stadium_id'), ('stadium_scene', 'stadium_id')),
    'adboard': (),
    'boot': (),
    'glove': (),
    'ball': (),
    'formation': (),
    'tournament': (),
}
# where a team or a league keeps its board: (table, id column)
ADBOARD_LINKS = {'team': ('team_adboards', 'team_id'), 'league': ('league_adboards', 'league_id')}


def _renumber_boards(con: sqlite3.Connection) -> None:
    """Schema 11 -> 12: the boards the user created (numbered from 1) take ids from FIRST_OWN_ADBOARD."""
    old = [r[0] for r in con.execute("SELECT id FROM created WHERE kind = 'adboard' AND id < ? ORDER BY id",
                                     (FIRST_OWN_ADBOARD,))]
    for k, oid in enumerate(old):
        new = FIRST_OWN_ADBOARD + 1000 + k  # past any id a renumbered board could take before it moves
        for table in ('created', 'fields', 'pictures', 'hidden', 'dates', 'edited'):
            con.execute(f"UPDATE {table} SET id = ? WHERE kind = 'adboard' AND id = ?", (new, oid))
        for table in ('team_adboards', 'league_adboards'):
            con.execute(f'UPDATE {table} SET adboard_id = ? WHERE adboard_id = ?', (new, oid))
    for k in range(len(old)):  # then down to FIRST_OWN_ADBOARD, FIRST_OWN_ADBOARD + 1, ...
        for table in ('created', 'fields', 'pictures', 'hidden', 'dates', 'edited'):
            con.execute(f"UPDATE {table} SET id = ? WHERE kind = 'adboard' AND id = ?",
                        (FIRST_OWN_ADBOARD + k, FIRST_OWN_ADBOARD + 1000 + k))
        for table in ('team_adboards', 'league_adboards'):
            con.execute(f'UPDATE {table} SET adboard_id = ? WHERE adboard_id = ?',
                        (FIRST_OWN_ADBOARD + k, FIRST_OWN_ADBOARD + 1000 + k))


def _absorb_formation_shapes(con: sqlite3.Connection, now: float) -> int:
    """Every team's `formation_shape` (a drawing brought by a package or an exported team, f14mod.formation) becomes a
    formation of the project - the same drawing, the same one - and the team's `formation` points at it. Teams
    changed."""
    rows = con.execute("SELECT id, value FROM fields WHERE kind = 'team' AND field = 'formation_shape'").fetchall()
    if not rows:
        return 0
    known = {}
    for fid, in con.execute("SELECT id FROM created WHERE kind = 'formation'"):
        values = {r[0]: json.loads(r[1]) for r in con.execute(
            "SELECT field, value FROM fields WHERE kind = 'formation' AND id = ?", (fid,))}
        if values.get('columns'):
            known.setdefault(formations.key(values), fid)
    for tid, value in rows:
        shape = json.loads(value)
        k = formations.key(shape)
        if k not in known:
            fid = max(fifa14.FIRST_OWN_FORMATION, (con.execute(
                "SELECT MAX(id) FROM created WHERE kind = 'formation'").fetchone()[0] or 0) + 1)
            con.execute("INSERT INTO created VALUES ('formation', ?, ?)", (fid, now))
            con.execute("INSERT OR REPLACE INTO dates VALUES ('formation', ?, ?, ?)", (fid, now, now))
            con.executemany("INSERT INTO fields VALUES ('formation', ?, ?, ?)", [
                (fid, name, json.dumps(shape[name], ensure_ascii=False)) for name in ('name', 'base', 'columns')])
            known[k] = fid
        con.execute("DELETE FROM fields WHERE kind = 'team' AND id = ? AND field IN ('formation', 'formation_shape')",
                    (tid,))
        con.execute("INSERT INTO fields VALUES ('team', ?, 'formation', ?)", (tid, json.dumps(known[k])))
    return len(rows)


def _snapshot(con: sqlite3.Connection, kind: str, oid: int) -> list:
    """Everything the project keeps of one entity, to tell whether a change really changed it."""
    out = []
    tables = [(NAME_TABLES[kind][0], NAME_TABLES[kind][1], '')] if kind in NAME_TABLES else []
    tables += [('fields', 'id', ' AND kind = :kind'), ('pictures', 'id', ' AND kind = :kind'),
               ('hidden', 'id', ' AND kind = :kind')]
    if kind in EQUIPMENT_KINDS:
        tables.append(('equipment_files', 'id', ' AND kind = :kind'))
    tables += [(table, column, '') for table, column in OWN_TABLES.get(kind, ())]
    for table, column, extra in tables:
        skip = {'updated_at'} if table == 'pictures' else set()  # the picture's own save time is not its content
        rows = con.execute(f'SELECT * FROM {table} WHERE {column} = :id{extra}',  # files: their digest, not bytes
                           {'id': oid, 'kind': kind}).fetchall()
        out.append((table, sorted(tuple(v for k, v in zip(r.keys(), r) if k not in skip) for r in rows)))
    return out


def _dated(method):
    """Keeps the entity's dates (table `dates`) after a change made by `method(self, kind?, id, ...)`: every real change
    updates it now (a created entity got its creation date from create(); a game entity never has one); an original
    left with nothing of the project loses its dates (it is the game's again)."""
    import functools
    import inspect
    params = list(inspect.signature(method).parameters)
    fixed = {'set_members': 'league', 'set_team_source': 'team', 'set_roster': 'team', 'set_kit': 'team',
             'set_team_stadium': 'team', 'set_player_source': 'player',
             'set_player_files': 'player', 'set_stadium_source': 'stadium',
             'set_stadium_scene': 'stadium', 'add_team_chant': 'team',
             'set_team_chant_groups': 'team', 'remove_team_chant': 'team'}.get(method.__name__)

    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        bound = dict(zip(params[1:], args), **kwargs)
        kind = fixed or bound['kind']
        oid = bound[params[1]] if fixed else bound['oid']
        con = self.connect()
        try:
            before = _snapshot(con, kind, oid) if kind in KINDS else None
        finally:
            con.close()
        result = method(self, *args, **kwargs)
        if before is not None:
            self._stamp(kind, oid, before)
        return result
    return wrapper


def _absorb_generic(con: sqlite3.Connection, part: str, now: int) -> None:
    """Schemas 18 and 19 kept the generic eyes (18) and hair (18, 19) a package brought in generic_files: each becomes
    a created item of the kind of the same name with the same files (GENERIC_ITEMS)."""
    names = {kind: name for name, kind in GENERIC_ITEMS[part].items()}
    rows = con.execute('SELECT code, name, file, size, digest FROM generic_files WHERE part = ?', (part,)).fetchall()
    for code, kind, rel, size, dig in rows:
        if kind not in names:
            continue
        con.execute('INSERT OR IGNORE INTO created VALUES (?, ?, ?)', (part, code, now))
        con.execute('INSERT OR IGNORE INTO dates VALUES (?, ?, ?, ?)', (part, code, now, now))
        con.execute('INSERT OR REPLACE INTO equipment_files (kind, id, name, file, size, digest) '
                    'VALUES (?, ?, ?, ?, ?, ?)', (part, code, names[kind], rel, size, dig))
    con.execute('DELETE FROM generic_files WHERE part = ?', (part,))


def _absorb_number_fonts(con: sqlite3.Connection, now: int) -> None:
    """Schemas 18 to 20 kept the number fonts a package brought in generic_files (part 'kitnumbers', code = the font,
    name = the color code, part_digest = where it came from): each font becomes a created item with the same files."""
    marks: dict[int, list[str]] = {}
    for font, color, rel, size, dig, mark in con.execute(
            "SELECT code, name, file, size, digest, part_digest FROM generic_files WHERE part = 'kitnumbers' "
            'ORDER BY code, name').fetchall():
        con.execute("INSERT OR IGNORE INTO created VALUES ('numberfont', ?, ?)", (font, now))
        con.execute("INSERT OR IGNORE INTO dates VALUES ('numberfont', ?, ?, ?)", (font, now, now))
        con.execute("INSERT OR IGNORE INTO fields VALUES ('numberfont', ?, 'name', ?)", (font, json.dumps(str(font))))
        con.execute('INSERT OR REPLACE INTO equipment_files (kind, id, name, file, size, digest) '
                    "VALUES ('numberfont', ?, ?, ?, ?, ?)", (font, color, rel, size, dig))
        if mark and mark not in marks.setdefault(font, []):
            marks[font].append(mark)
    con.executemany("INSERT OR REPLACE INTO fields VALUES ('numberfont', ?, 'marks', ?)",
                    [(font, json.dumps(found, ensure_ascii=False)) for font, found in marks.items()])
    con.execute("DELETE FROM generic_files WHERE part = 'kitnumbers'")


def equipment_missing(kind: str, files) -> list[str]:
    """What a created item still needs to enter the patch, of the file names it has (a number font: any color)."""
    if kind in ('numberfont', BEARD):
        return [] if files else ['color' if kind == 'numberfont' else 'skin']
    return [n for n in EQUIPMENT_NEEDS[kind] if n not in files]


def put_tournaments(con: sqlite3.Connection, made_from: str, today, out, stay: int, leagues: str) -> None:
    """Writes the tables of store_tournaments."""
    for table, rows in (('tournament_today', today), ('tournament_out', [(oid,) for oid in sorted(out)]),
                        ('tournament_total', [(made_from, stay, leagues)])):
        con.execute(f'DELETE FROM {table}')
        if rows:
            con.executemany(f"INSERT INTO {table} VALUES ({', '.join('?' * len(rows[0]))})", rows)


class Project:
    def __init__(self, path: str):
        self.path = path
        self.catalog_path: str | None = None  # the game's originals cache (use_game)
        # the files live next to the database, in a folder of its own (two projects in one folder never share it)
        self.files = FileStore(os.path.splitext(os.path.abspath(path))[0] + FILES_SUFFIX)
        con = self.connect()
        try:
            found = con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone()
            row = None
            if found:
                row = con.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
                if row and int(row[0]) > SCHEMA_VERSION:
                    raise ProjectError('project made by a newer version of the app')
            if 'data' in {r[1] for r in con.execute('PRAGMA table_info(pictures)')}:  # schema 14 and older
                raise ProjectError('project made by an older version of the app (files inside the database): '
                                   'it is not converted, start a new project')
            had_dates = found and con.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'dates'").fetchone()
            con.executescript(SCHEMA + TOURNAMENT_TRIGGERS)
            if found and row and int(row[0]) == 11:  # created boards move out of the game's numbers
                _renumber_boards(con)
            if found and row and int(row[0]) < 10:  # a game entity was never created by the project
                con.execute('UPDATE dates SET created_at = NULL WHERE NOT EXISTS (SELECT 1 FROM created c '
                            'WHERE c.kind = dates.kind AND c.id = dates.id)')
            if found and not had_dates:  # schema 7 and older: the dates they had
                con.execute('INSERT OR IGNORE INTO dates SELECT kind, id, created_at, created_at FROM created')
                con.execute('INSERT OR IGNORE INTO dates SELECT kind, id, NULL, updated_at FROM edited')
                con.execute('UPDATE dates SET updated_at = (SELECT MAX(dates.updated_at, e.updated_at) FROM edited e '
                            'WHERE e.kind = dates.kind AND e.id = dates.id) WHERE EXISTS (SELECT 1 FROM edited e '
                            'WHERE e.kind = dates.kind AND e.id = dates.id)')
            if 'hidden' not in {r[1] for r in con.execute('PRAGMA table_info(team_rosters)')}:  # schema 5 and older
                con.execute('ALTER TABLE team_rosters ADD COLUMN hidden INTEGER DEFAULT 0')
            if 'hidden' not in {r[1] for r in con.execute('PRAGMA table_info(league_members)')}:  # schema 6 and older
                con.execute('ALTER TABLE league_members ADD COLUMN hidden INTEGER DEFAULT 0')
            if 'folder_stadium' not in {r[1] for r in con.execute('PRAGMA table_info(stadium_sources)')}:
                con.execute('ALTER TABLE stadium_sources ADD COLUMN folder_stadium INTEGER')
            for table, column in (('tournament_today', 'preview'), ('tournament_total', 'leagues')):  # schema 26
                if column not in {r[1] for r in con.execute(f'PRAGMA table_info({table})')}:
                    con.execute(f'ALTER TABLE {table} ADD COLUMN {column} TEXT')
                    con.execute('DELETE FROM tournament_total')  # worked out again when the project opens
            if found and row and int(row[0]) < 17:  # a formation drawing kept on a team becomes a formation
                _absorb_formation_shapes(con, int(time.time()))
            if found and row and int(row[0]) < 19:  # the generic eyes a package brought become items of their own
                _absorb_generic(con, EYES, int(time.time()))
            if found and row and int(row[0]) < 20:  # the generic hair too
                _absorb_generic(con, HAIR, int(time.time()))
            if found and row and int(row[0]) < 21:  # and the kit number fonts
                _absorb_number_fonts(con, int(time.time()))
            if not row or row[0] != str(SCHEMA_VERSION):  # opening an up-to-date project never writes to it (the
                # patch's "up to date" compares the file: f14api.patch_info)
                con.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(SCHEMA_VERSION),))
            con.commit()
        finally:
            con.close()

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.path)
        con.row_factory = sqlite3.Row
        return con

    # ---- overalls of the players (f14mod.overall) ----------------------------------------------------------------

    def use_game(self, catalog_path: str) -> None:
        """The game the project is over: every save works the players' overalls out from its rows. The ones worked out
        from another game (or an older file's, none) are written again."""
        name = os.path.splitext(os.path.basename(catalog_path))[0]
        con = self.connect()
        try:
            row = con.execute("SELECT value FROM meta WHERE key = 'overalls_of'").fetchone()
            if not row or row[0] != name:
                con.execute('BEGIN IMMEDIATE')
                overall.store(con, catalog_path)
                con.execute("INSERT OR REPLACE INTO meta VALUES ('overalls_of', ?)", (name,))
                con.commit()
        finally:
            con.close()
        self.catalog_path = catalog_path

    def store_overalls(self, con: sqlite3.Connection, ids) -> None:
        """The overalls of players just written, in the same transaction; without a game open, the next use_game works
        all of them out."""
        if self.catalog_path:
            overall.store(con, self.catalog_path, ids)
        else:
            con.execute("DELETE FROM meta WHERE key = 'overalls_of'")

    # ---- what the tournaments are today (f14api.tournament_data) -------------------------------------------------

    def tournaments_from(self) -> str | None:
        """What the stored tournaments (`tournament_today`) were worked out from; None = something changed since."""
        con = self.connect()
        try:
            row = con.execute('SELECT made_from FROM tournament_total').fetchone()
            return row[0] if row else None
        finally:
            con.close()

    def store_tournaments(self, made_from: str, work) -> None:
        """Stores what the tournaments are today. work() -> (the rows of tournament_today, the ids of tournament_out, how
        many competitions of the game stay, the leagues as JSON): it reads the project while nobody else can write to it."""
        con = self.connect()
        try:
            con.execute('BEGIN IMMEDIATE')
            put_tournaments(con, made_from, *work())
            con.commit()
        finally:
            con.close()

    # ---- any entity -------------------------------------------------------------------------------------------

    def names(self, kind: str, oid: int) -> Names:
        if kind not in NAME_TABLES:
            return {}
        table, column = NAME_TABLES[kind]
        con = self.connect()
        try:
            out: Names = {}
            for r in con.execute(f'SELECT key, lang, text FROM {table} WHERE {column} = ?', (oid,)):
                out.setdefault(r['key'], {})[r['lang']] = r['text']
            return out
        finally:
            con.close()

    def fields(self, kind: str, oid: int) -> dict:
        con = self.connect()
        try:
            return {r['field']: json.loads(r['value'])
                    for r in con.execute('SELECT field, value FROM fields WHERE kind = ? AND id = ?', (kind, oid))}
        finally:
            con.close()

    @_dated
    def save(self, kind: str, oid: int, names: Names | None = None, fields: dict | None = None) -> None:
        """Replaces everything saved for the entity; empty texts are dropped (= original)."""
        if kind not in KINDS:
            raise ProjectError(f'unknown kind {kind}')
        name_rows = [(oid, key, lang, text.strip()) for key, by_lang in (names or {}).items()
                     for lang, text in by_lang.items() if text and text.strip()]
        if name_rows and kind not in NAME_TABLES:
            raise ProjectError(f'{kind} has no language names')
        field_rows = [(kind, oid, name, json.dumps(value, ensure_ascii=False))
                      for name, value in (fields or {}).items() if value is not None]
        con = self.connect()
        try:
            if kind in NAME_TABLES:
                table, column = NAME_TABLES[kind]
                con.execute(f'DELETE FROM {table} WHERE {column} = ?', (oid,))
                con.executemany(f'INSERT INTO {table} VALUES (?,?,?,?)', name_rows)
            if kind == 'player':
                self._settle_suspects(con, oid, fields or {})
            con.execute('DELETE FROM fields WHERE kind = ? AND id = ?', (kind, oid))
            con.executemany('INSERT INTO fields VALUES (?,?,?,?)', field_rows)
            own = kind == 'team' and con.execute(  # a team's squad, kits, pictures, stadium, board or chants keep it edited
                'SELECT 1 FROM team_rosters_set WHERE team_id = ? UNION SELECT 1 FROM team_kits WHERE team_id = ? '
                "UNION SELECT 1 FROM pictures WHERE kind = 'team' AND id = ? "
                'UNION SELECT 1 FROM team_stadiums WHERE team_id = ? UNION SELECT 1 FROM team_adboards WHERE team_id = ? '
                'UNION SELECT 1 FROM team_chants WHERE team_id = ?',
                (oid, oid, oid, oid, oid, oid)).fetchone()
            own = own or kind == 'league' and con.execute(  # a league's board too
                'SELECT 1 FROM league_adboards WHERE league_id = ?', (oid,)).fetchone()
            own = own or kind == 'player' and con.execute(  # a player's photo or face files too
                "SELECT 1 FROM pictures WHERE kind = 'player' AND id = ? UNION "
                'SELECT 1 FROM player_files WHERE player_id = ?', (oid, oid)).fetchone()
            own = own or kind in EQUIPMENT_KINDS and con.execute(  # an item's files or picture too
                'SELECT 1 FROM equipment_files WHERE kind = ? AND id = ? UNION '
                'SELECT 1 FROM pictures WHERE kind = ? AND id = ?', (kind, oid, kind, oid)).fetchone()
            own = own or kind == 'stadium' and con.execute(  # a stadium's scene or menu picture too
                "SELECT 1 FROM stadium_scene WHERE stadium_id = ? UNION "
                "SELECT 1 FROM pictures WHERE kind = 'stadium' AND id = ?", (oid, oid)).fetchone()
            own = own or kind == 'tournament' and con.execute(  # its trophy too
                "SELECT 1 FROM pictures WHERE kind = 'tournament' AND id = ?", (oid,)).fetchone()
            if name_rows or field_rows or own:
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', (kind, oid, int(time.time())))
            else:
                con.execute('DELETE FROM edited WHERE kind = ? AND id = ?', (kind, oid))
            if kind == 'player':
                self.store_overalls(con, [oid])
            con.commit()
        finally:
            con.close()

    @staticmethod
    def _settle_suspects(con: sqlite3.Connection, player_id: int, values: dict) -> None:
        """Before a player's new values are written: one that changes is the user's, no longer suspect."""
        marked = con.execute('SELECT birthdate, nationality FROM player_suspects WHERE player_id = ?', (player_id,)).fetchone()
        if marked is None:
            return
        old = {r['field']: json.loads(r['value']) for r in con.execute(
            "SELECT field, value FROM fields WHERE kind = 'player' AND id = ? AND field IN ('birthdate', 'nationality')",
            (player_id,))}
        left = {}
        for name in ('birthdate', 'nationality'):  # a value the same as the blank player's is not kept: it is that one
            before, after = (v.get(name) or PLAYER_DEFAULTS.get(name) for v in (old, values))
            left[name] = int(bool(marked[name]) and before == after)
        if any(left.values()):
            con.execute('UPDATE player_suspects SET birthdate = ?, nationality = ? WHERE player_id = ?',
                        (left['birthdate'], left['nationality'], player_id))
        else:
            con.execute('DELETE FROM player_suspects WHERE player_id = ?', (player_id,))

    def suspects(self, player_id: int) -> set[str]:
        """The fields of a player that came in as placeholders of the source patch and nobody corrected."""
        con = self.connect()
        try:
            r = con.execute('SELECT birthdate, nationality FROM player_suspects WHERE player_id = ?', (player_id,)).fetchone()
            return {name for name in r.keys() if r[name]} if r else set()
        finally:
            con.close()

    @_dated
    def reset(self, kind: str, oid: int) -> None:
        con = self.connect()
        try:
            left = self._entity_files(con, kind, oid)
            con.execute('DELETE FROM pictures WHERE kind = ? AND id = ?', (kind, oid))
            if kind == 'team':
                for table in ('team_rosters', 'team_rosters_set', 'team_kits', 'team_stadiums', 'team_adboards',
                              'team_chants'):
                    con.execute(f'DELETE FROM {table} WHERE team_id = ?', (oid,))
            if kind == 'league':
                con.execute('DELETE FROM league_adboards WHERE league_id = ?', (oid,))
            if kind == 'player':
                con.execute('DELETE FROM player_files WHERE player_id = ?', (oid,))
                con.execute('DELETE FROM player_suspects WHERE player_id = ?', (oid,))
            if kind in EQUIPMENT_KINDS:
                con.execute('DELETE FROM equipment_files WHERE kind = ? AND id = ?', (kind, oid))
            if kind == 'stadium':
                con.execute('DELETE FROM stadium_scene WHERE stadium_id = ?', (oid,))
                if not con.execute("SELECT 1 FROM created WHERE kind = 'stadium' AND id = ?", (oid,)).fetchone():
                    con.execute('DELETE FROM stadium_sources WHERE stadium_id = ?', (oid,))  # a game stadium's folder
            con.execute('DELETE FROM origins WHERE kind = ? AND id = ?', (kind, oid))  # no longer what came in
            con.execute('DELETE FROM origin_groups WHERE kind = ? AND id = ?', (kind, oid))
            con.commit()
            self.files.release(con, left)
        finally:
            con.close()
        self.save(kind, oid)

    # ---- files (f14mod.filestore) ---------------------------------------------------------------------------

    @staticmethod
    def _entity_files(con: sqlite3.Connection, kind: str, oid: int) -> set[str]:
        """The files the entity's rows point to."""
        out = {r[0] for r in con.execute('SELECT file FROM pictures WHERE kind = ? AND id = ?', (kind, oid))}
        if kind == 'player':
            out.update(r[0] for r in con.execute('SELECT file FROM player_files WHERE player_id = ?', (oid,)))
        if kind in EQUIPMENT_KINDS:
            out.update(r[0] for r in con.execute('SELECT file FROM equipment_files WHERE kind = ? AND id = ?',
                                                 (kind, oid)))
        if kind == 'stadium':
            out.update(r[0] for r in con.execute('SELECT file FROM stadium_scene WHERE stadium_id = ?', (oid,)))
        if kind == 'team':
            out.update(r[0] for r in con.execute('SELECT file FROM team_chants WHERE team_id = ?', (oid,)))
        return out

    def file_bytes(self, rel: str | None) -> bytes | None:
        return self.files.read(rel) if rel else None

    def file_path(self, rel: str) -> str:
        """Where a file of the project is on disk."""
        return self.files.path(rel)

    def prune_files(self, min_age: float = 60.0) -> int:
        """Removes the files no row points to (a cancelled import leaves some); how many."""
        con = self.connect()
        try:
            return self.files.prune(con, min_age)
        finally:
            con.close()

    # ---- pictures -------------------------------------------------------------------------------------------

    @_dated
    def set_picture(self, kind: str, oid: int, slot: str, data: bytes | None) -> None:
        """Keeps (or, with None, removes) a picture of the entity; a picture marks the entity as edited."""
        con = self.connect()
        try:
            old = con.execute('SELECT file FROM pictures WHERE kind = ? AND id = ? AND slot = ?',
                              (kind, oid, slot)).fetchone()
            if data is None:
                con.execute('DELETE FROM pictures WHERE kind = ? AND id = ? AND slot = ?', (kind, oid, slot))
            else:
                rel, size, dig = self.files.put(PICTURES, data, '.png')
                con.execute('INSERT OR REPLACE INTO pictures (kind, id, slot, file, size, digest, updated_at) '
                            'VALUES (?, ?, ?, ?, ?, ?, ?)', (kind, oid, slot, rel, size, dig, int(time.time())))
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', (kind, oid, int(time.time())))
            if data is None and not con.execute(
                    'SELECT 1 FROM fields WHERE kind = ? AND id = ? UNION SELECT 1 FROM pictures '
                    'WHERE kind = ? AND id = ?', (kind, oid, kind, oid)).fetchone():
                table = NAME_TABLES.get(kind)
                if not table or not con.execute(f'SELECT 1 FROM {table[0]} WHERE {table[1]} = ?', (oid,)).fetchone():
                    con.execute('DELETE FROM edited WHERE kind = ? AND id = ?', (kind, oid))
            con.commit()
            if old:
                self.files.release(con, [old[0]])
        finally:
            con.close()

    def picture(self, kind: str, oid: int, slot: str) -> tuple[bytes, int] | None:
        """(PNG bytes, saved at) or None."""
        con = self.connect()
        try:
            r = con.execute('SELECT file, updated_at FROM pictures WHERE kind = ? AND id = ? AND slot = ?',
                            (kind, oid, slot)).fetchone()
        finally:
            con.close()
        data = self.file_bytes(r[0]) if r else None
        return (data, r[1]) if data is not None else None

    def picture_dates(self, kind: str, oid: int, slots) -> dict[str, int]:
        """{slot: saved at} of the entity's pictures among `slots`."""
        slots = list(slots)
        con = self.connect()
        try:
            return {slot: at for slot, at in con.execute(
                f'SELECT slot, updated_at FROM pictures WHERE kind = ? AND id = ? AND slot IN ({", ".join("?" * len(slots))})',
                (kind, oid, *slots))}
        finally:
            con.close()

    def with_picture(self, kind: str, slot: str) -> list[int]:
        con = self.connect()
        try:
            return [r[0] for r in con.execute('SELECT id FROM pictures WHERE kind = ? AND slot = ? ORDER BY id',
                                              (kind, slot))]
        finally:
            con.close()

    def all_names(self, kind: str) -> dict[int, Names]:
        table, column = NAME_TABLES[kind]
        con = self.connect()
        try:
            out: dict[int, Names] = {}
            for r in con.execute(f'SELECT {column} AS id, key, lang, text FROM {table}'):
                out.setdefault(r['id'], {}).setdefault(r['key'], {})[r['lang']] = r['text']
            return out
        finally:
            con.close()

    def all_fields(self, kind: str) -> dict[int, dict]:
        con = self.connect()
        try:
            out: dict[int, dict] = {}
            for r in con.execute('SELECT id, field, value FROM fields WHERE kind = ?', (kind,)):
                out.setdefault(r['id'], {})[r['field']] = json.loads(r['value'])
            return out
        finally:
            con.close()

    def clear(self) -> int:
        """Empties the project: every created entity leaves it, every edited one of the game is the game's again, and
        its files go. Only `meta` stays (the schema and the project's own id). How many files were removed."""
        con = self.connect()
        try:
            tables = [r[0] for r in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' AND name != 'meta'")]
            for table in tables:
                con.execute(f'DELETE FROM {table}')
            con.commit()
            removed = self.files.prune(con, min_age=0)
        finally:
            con.close()
        con = sqlite3.connect(self.path)  # gives the freed pages back to the disk
        try:
            con.execute('VACUUM')
        finally:
            con.close()
        return removed

    def counts(self) -> dict[str, int]:
        con = self.connect()
        try:
            out = {r['kind']: r['n'] for r in con.execute(
                'SELECT kind, COUNT(*) AS n FROM edited e WHERE NOT EXISTS '
                '(SELECT 1 FROM created c WHERE c.kind = e.kind AND c.id = e.id) GROUP BY kind')}  # a created one counts once
            for r in con.execute('SELECT kind, COUNT(*) AS n FROM created GROUP BY kind'):
                out[f'new_{r["kind"]}'] = r['n']
            patches = con.execute('SELECT COUNT(*) FROM fields WHERE kind = ?', (GAME_PATCH_KIND,)).fetchone()[0]
            if patches:  # the game patches switched on (the Patches screen's count)
                out[GAME_PATCH_KIND] = patches
            return out
        finally:
            con.close()

    # ---- dates ----------------------------------------------------------------------------------------------------

    def now(self) -> int:
        return int(time.time())

    def _stamp(self, kind: str, oid: int, before: list) -> None:
        con = self.connect()
        try:
            after = _snapshot(con, kind, oid)
            created = con.execute('SELECT 1 FROM created WHERE kind = ? AND id = ?', (kind, oid)).fetchone()
            if not created and not any(rows for _, rows in after):
                con.execute('DELETE FROM dates WHERE kind = ? AND id = ?', (kind, oid))
            elif after != before:
                now = self.now()
                # only an entity the user created has a creation date (create() sets it); an entity that already has
                # dates keeps its creation date, even none (edited before schema 8)
                con.execute('INSERT INTO dates VALUES (?, ?, ?, ?) ON CONFLICT (kind, id) DO UPDATE SET '
                            'updated_at = excluded.updated_at', (kind, oid, now if created else None, now))
            con.commit()
        finally:
            con.close()

    def dates(self, kind: str, oid: int) -> tuple[int | None, int | None]:
        """(created at, updated at) of the entity, Unix time; (None, None) for a game entity the project does not
        change."""
        con = self.connect()
        try:
            r = con.execute('SELECT created_at, updated_at FROM dates WHERE kind = ? AND id = ?', (kind, oid)).fetchone()
            return (r[0], r[1]) if r else (None, None)
        finally:
            con.close()

    def all_dates(self, kind: str) -> dict[int, tuple[int | None, int | None]]:
        """{id: (created at, updated at)} of every entity of a kind with dates (dates() of a whole list at once)."""
        con = self.connect()
        try:
            return {r[0]: (r[1], r[2]) for r in con.execute(
                'SELECT id, created_at, updated_at FROM dates WHERE kind = ?', (kind,))}
        finally:
            con.close()

    # ---- where imported entities came from (f14mod.share) ------------------------------------------------------

    def uid(self, create: bool = True) -> str | None:
        """The project's own id (made the first time it is asked for, unless `create` is false: then None until it
        has one): the source of what it exports."""
        con = self.connect()
        try:
            row = con.execute("SELECT value FROM meta WHERE key = 'uid'").fetchone()
            if row or not create:
                return row[0] if row else None
            import uuid
            value = uuid.uuid4().hex
            con.execute("INSERT INTO meta VALUES ('uid', ?)", (value,))
            con.commit()
            return value
        finally:
            con.close()

    def origin(self, kind: str, oid: int) -> tuple[str, int] | None:
        """(source, id it had there) of an entity that came in by an import; None for any other."""
        con = self.connect()
        try:
            r = con.execute('SELECT source, source_id FROM origins WHERE kind = ? AND id = ?', (kind, oid)).fetchone()
            return (r[0], r[1]) if r else None
        finally:
            con.close()

    def find_origin(self, kind: str, source: str, source_id: int) -> int | None:
        """The entity that came in from (source, source_id), when it is still in the project."""
        con = self.connect()
        try:
            r = con.execute('SELECT o.id FROM origins o WHERE o.kind = ? AND o.source = ? AND o.source_id = ? AND '
                            'EXISTS (SELECT 1 FROM created c WHERE c.kind = o.kind AND c.id = o.id) ORDER BY o.id',
                            (kind, source, source_id)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    def imported_groups(self, kind: str, oid: int) -> dict[str, str] | None:
        """{part: digest} of the entity's parts as they came in by its last import (f14mod.share.remember_groups); None
        when they were not kept (an import before schema 24)."""
        con = self.connect()
        try:
            rows = con.execute('SELECT g.grp, g.digest FROM origin_groups g WHERE g.kind = ? AND g.id = ? AND EXISTS '
                               '(SELECT 1 FROM origins o WHERE o.kind = g.kind AND o.id = g.id)', (kind, oid)).fetchall()
            return {r[0]: r[1] for r in rows if r[0]} if rows else None
        finally:
            con.close()

    def set_imported_groups(self, entries) -> None:
        """entries: [(kind, id, {part: digest} or None = none kept)], replacing what was kept of each."""
        con = self.connect()
        try:
            for kind, oid, digests in entries:
                con.execute('DELETE FROM origin_groups WHERE kind = ? AND id = ?', (kind, oid))
                if digests is None:
                    continue
                con.executemany('INSERT INTO origin_groups VALUES (?, ?, ?, ?)',
                                [(kind, oid, '', '')] + [(kind, oid, g, d) for g, d in digests.items()])
            con.commit()
        finally:
            con.close()

    def changed_since_import(self, kind: str, oid: int) -> bool:
        """The user changed the entity after it came in."""
        con = self.connect()
        try:
            r = con.execute('SELECT 1 FROM origins o JOIN dates d ON d.kind = o.kind AND d.id = o.id '
                            'WHERE o.kind = ? AND o.id = ? AND d.updated_at > o.imported_at', (kind, oid)).fetchone()
            return r is not None
        finally:
            con.close()

    # ---- created entities -------------------------------------------------------------------------------------

    def create(self, kind: str, oid: int, names: Names | None = None, fields: dict | None = None) -> None:
        if kind not in KINDS:
            raise ProjectError(f'unknown kind {kind}')
        con = self.connect()
        try:
            now = self.now()
            con.execute('INSERT INTO created VALUES (?, ?, ?)', (kind, oid, now))
            con.execute('INSERT OR REPLACE INTO dates VALUES (?, ?, ?, ?)', (kind, oid, now, now))
            con.commit()
        except sqlite3.IntegrityError:
            raise ProjectError(f'{kind} {oid} exists') from None
        finally:
            con.close()
        self.save(kind, oid, names, fields)

    def is_created(self, kind: str, oid: int) -> bool:
        con = self.connect()
        try:
            return con.execute('SELECT 1 FROM created WHERE kind = ? AND id = ?', (kind, oid)).fetchone() is not None
        finally:
            con.close()

    def created(self, kind: str) -> list[int]:
        con = self.connect()
        try:
            return [r[0] for r in con.execute('SELECT id FROM created WHERE kind = ? ORDER BY id', (kind,))]
        finally:
            con.close()

    def delete(self, kind: str, oid: int) -> None:
        """Removes a created entity and everything saved for it (a board leaves the teams and leagues it was on)."""
        if kind == 'adboard':
            users = self.adboard_users(oid)
            for user_kind, ids in users.items():
                for user in ids:
                    self.set_adboard_link(user_kind, user, None)
        self.reset(kind, oid)
        con = self.connect()
        try:
            con.execute('DELETE FROM created WHERE kind = ? AND id = ?', (kind, oid))
            con.execute('DELETE FROM hidden WHERE kind = ? AND id = ?', (kind, oid))
            con.execute('DELETE FROM dates WHERE kind = ? AND id = ?', (kind, oid))
            if kind == 'league':
                con.execute('DELETE FROM league_members WHERE league_id = ?', (oid,))
                con.execute('DELETE FROM league_members_set WHERE league_id = ?', (oid,))
                con.execute('DELETE FROM league_adboards WHERE league_id = ?', (oid,))
            if kind == 'team':
                con.execute('DELETE FROM league_members WHERE team_id = ?', (oid,))
                for table in ('team_sources', 'team_rosters', 'team_rosters_set', 'team_kits', 'team_stadiums',
                              'team_adboards', 'team_chants'):
                    con.execute(f'DELETE FROM {table} WHERE team_id = ?', (oid,))
            if kind == 'player':  # out of every squad the user set too
                con.execute('DELETE FROM player_sources WHERE player_id = ?', (oid,))
                con.execute('DELETE FROM player_overalls WHERE player_id = ?', (oid,))
                con.execute('DELETE FROM team_rosters WHERE player_id = ?', (oid,))
            if kind == 'stadium':  # its teams play in the game's stadium again
                con.execute('DELETE FROM stadium_sources WHERE stadium_id = ?', (oid,))
                con.execute('DELETE FROM team_stadiums WHERE stadium_id = ?', (oid,))
            con.commit()
        finally:
            con.close()

    # ---- left out of the patch ---------------------------------------------------------------------------------

    @_dated
    def set_hidden(self, kind: str, oid: int, hidden: bool) -> None:
        con = self.connect()
        try:
            if hidden:
                con.execute('INSERT OR IGNORE INTO hidden VALUES (?, ?)', (kind, oid))
            else:
                con.execute('DELETE FROM hidden WHERE kind = ? AND id = ?', (kind, oid))
            con.commit()
        finally:
            con.close()

    def hidden(self, kind: str) -> set[int]:
        con = self.connect()
        try:
            return {r[0] for r in con.execute('SELECT id FROM hidden WHERE kind = ?', (kind,))}
        finally:
            con.close()

    def hidden_in_game(self, kind: str) -> set[int]:
        """The hidden originals: the patch hides them in the game."""
        return self.hidden(kind) - set(self.created(kind))

    def visible(self) -> 'Project':
        """The project without the hidden created entities and the created stadiums that cannot enter the game yet
        (what the builder reads)."""
        out = {kind: self.hidden(kind) & set(self.created(kind)) for kind in KINDS}
        out['stadium'] |= self.incomplete_stadiums()
        out['team'] |= self.incomplete_teams()
        out['player'] |= self.incomplete_players()
        teams, players = self.out_by_hidden_leagues(out['team'], out['player'])
        out['team'] |= teams
        out['player'] |= players
        for kind in EQUIPMENT_KINDS:
            out[kind] |= self.incomplete_equipment(kind)
        return VisibleProject(self, out) if any(self.hidden(kind) for kind in KINDS) or any(out.values()) else self

    def out_by_hidden_leagues(self, teams_out: set[int] = frozenset(),
                              players_out: set[int] = frozenset()) -> tuple[set[int], set[int]]:
        """Created teams nobody can pick because every league they are in is hidden by the user (a team in no league
        stays), and the created players who only play for teams left out of the patch (teams_out and those; a player
        in no squad stays): left out of the patch like hidden ones, so a build of a project with leagues put aside
        is faster. (teams, players)."""
        hidden_leagues = self.hidden('league')
        if not hidden_leagues:
            return set(), set()
        con = self.connect()
        try:
            created_teams = {r[0] for r in con.execute("SELECT id FROM created WHERE kind = 'team'")}
            leagues_of: dict[int, set[int]] = {}
            for lid, tid in con.execute('SELECT league_id, team_id FROM league_members WHERE COALESCE(hidden, 0) = 0'):
                if tid in created_teams:
                    leagues_of.setdefault(tid, set()).add(lid)
            teams = {t for t, leagues in leagues_of.items() if leagues <= hidden_leagues} - set(teams_out)
            gone = teams | set(teams_out)
            if not gone:
                return teams, set()
            created_players = {r[0] for r in con.execute("SELECT id FROM created WHERE kind = 'player'")}
            teams_of: dict[int, set[int]] = {}
            for tid, pid in con.execute('SELECT team_id, player_id FROM team_rosters WHERE COALESCE(hidden, 0) = 0'):
                if pid in created_players:
                    teams_of.setdefault(pid, set()).add(tid)
        finally:
            con.close()
        players = {p for p, squads in teams_of.items() if squads <= gone} - set(players_out)
        return teams, players

    def incomplete_stadiums(self) -> set[int]:
        """Created stadiums made from scratch still without a 3D scene or a field the game needs: left out of the
        patch."""
        con = self.connect()
        try:
            scratch = [r[0] for r in con.execute(
                "SELECT c.id FROM created c LEFT JOIN stadium_sources s ON s.stadium_id = c.id "
                "WHERE c.kind = 'stadium' AND s.template IS NULL")]
            scenes = {r[0] for r in con.execute('SELECT stadium_id FROM stadium_scene WHERE name = ?',
                                                (STADIUM_SCENE_NAME,))}
        finally:
            con.close()
        from .fields import STADIUM_REQUIRED
        saved = self.all_fields('stadium') if scratch else {}
        return {sid for sid in scratch if sid not in scenes or any(
            saved.get(sid, {}).get(f) is None for f in STADIUM_REQUIRED)}

    def incomplete_teams(self) -> set[int]:
        """Created teams made from scratch (blank, no template) still missing something every team of the game has:
        left out of the patch until it is set (missing_team_parts)."""
        con = self.connect()
        try:
            scratch = [r[0] for r in con.execute(
                "SELECT c.id FROM created c JOIN team_sources s ON s.team_id = c.id "
                "WHERE c.kind = 'team' AND s.template IS NULL AND s.copy = 0")]
        finally:
            con.close()
        return {tid for tid, missing in self._missing_parts(scratch).items() if missing}

    def missing_team_parts(self, team_id: int) -> dict:
        """What a team made from scratch still needs: {'fields': fields.TEAM_REQUIRED not saved, 'stadium': no stadium
        chosen, 'players': players in its squad (fewer than a lineup)}; empty = complete."""
        return self._missing_parts([team_id])[team_id]

    def _missing_parts(self, team_ids: list[int]) -> dict[int, dict]:
        """missing_team_parts of many teams, in the same few queries whatever their number."""
        from .fields import TEAM_REQUIRED
        if not team_ids:
            return {}
        out_of_patch = self.incomplete_players()
        ids = json.dumps(team_ids)
        saved: dict[int, set[str]] = {}
        squads: dict[int, int] = {}
        con = self.connect()
        try:
            for tid, field, value in con.execute(
                    "SELECT id, field, value FROM fields WHERE kind = 'team' AND id IN (SELECT value FROM json_each(?)) "
                    'AND field IN (SELECT value FROM json_each(?))', (ids, json.dumps(list(TEAM_REQUIRED)))):
                if value is not None and json.loads(value) is not None:
                    saved.setdefault(tid, set()).add(field)
            with_stadium = {r[0] for r in con.execute(
                'SELECT team_id FROM team_stadiums WHERE stadium_id IS NOT NULL')}
            for tid, pid in con.execute(
                    "SELECT r.team_id, r.player_id FROM team_rosters r LEFT JOIN hidden h ON h.kind = 'player' "
                    'AND h.id = r.player_id WHERE r.team_id IN (SELECT value FROM json_each(?)) '
                    'AND COALESCE(r.hidden, 0) = 0 AND h.id IS NULL', (ids,)):
                if pid not in out_of_patch:
                    squads[tid] = squads.get(tid, 0) + 1
        finally:
            con.close()
        out: dict[int, dict] = {}
        for tid in team_ids:
            out[tid] = {}
            missing = [f for f in TEAM_REQUIRED if f not in saved.get(tid, ())]
            if missing:
                out[tid]['fields'] = missing
            if tid not in with_stadium:
                out[tid]['stadium'] = True
            if squads.get(tid, 0) < 11:
                out[tid]['players'] = squads.get(tid, 0)
        return out

    def incomplete_equipment(self, kind: str) -> set[int]:
        """Created boots, gloves or balls still without the files they need (EQUIPMENT_NEEDS): left out of the
        patch (no row in the game's lists, no files) until they have them."""
        have = self.equipment_names(kind)
        return {code for code in self.created(kind) if equipment_missing(kind, have.get(code, {}))}

    def blank_players(self) -> set[int]:
        """Created players made from scratch (no template): blank until the user fills fields.PLAYER_REQUIRED."""
        con = self.connect()
        try:
            return {r[0] for r in con.execute(
                "SELECT c.id FROM created c JOIN player_sources s ON s.player_id = c.id "
                "WHERE c.kind = 'player' AND s.template IS NULL")}
        finally:
            con.close()

    def missing_player_fields(self, player_id: int) -> list[str]:
        """The fields a player made from scratch still needs (fields.PLAYER_REQUIRED not saved yet)."""
        from .fields import PLAYER_REQUIRED
        saved = self.fields('player', player_id)
        return [f for f in PLAYER_REQUIRED if saved.get(f) is None]

    def incomplete_players(self) -> set[int]:
        """Players made from scratch still missing a required field: left out of the patch until it is saved.
        One query for all of them (a big import brings thousands)."""
        from .fields import PLAYER_REQUIRED
        blank = self.blank_players()
        if not blank:
            return set()
        con = self.connect()
        try:
            marks = ','.join('?' * len(PLAYER_REQUIRED))
            saved: dict[int, set[str]] = {}
            for pid, field, value in con.execute(
                    f"SELECT id, field, value FROM fields WHERE kind = 'player' AND field IN ({marks})",
                    tuple(PLAYER_REQUIRED)):
                if pid in blank and value is not None and json.loads(value) is not None:
                    saved.setdefault(pid, set()).add(field)
        finally:
            con.close()
        need = set(PLAYER_REQUIRED)
        return {pid for pid in blank if not need <= saved.get(pid, set())}

    def missing_stadium_fields(self, stadium_id: int) -> list[str]:
        """The fields a stadium made from scratch still needs (fields.STADIUM_REQUIRED not saved yet)."""
        from .fields import STADIUM_REQUIRED
        saved = self.fields('stadium', stadium_id)
        return [f for f in STADIUM_REQUIRED if saved.get(f) is None]

    # ---- teams of a league ------------------------------------------------------------------------------------

    @_dated
    def set_members(self, league_id: int, team_ids: list[int] | None, hidden=None) -> None:
        """The whole team list of a league, in order; None = the game's teams again. `hidden`: the teams left out of
        the patch in this league only (None = the ones that were hidden stay hidden)."""
        con = self.connect()
        try:
            if hidden is None:
                hidden = {r[0] for r in con.execute(
                    'SELECT team_id FROM league_members WHERE league_id = ? AND hidden = 1', (league_id,))}
            con.execute('DELETE FROM league_members WHERE league_id = ?', (league_id,))
            con.execute('DELETE FROM league_members_set WHERE league_id = ?', (league_id,))
            if team_ids is not None:
                con.execute('INSERT INTO league_members_set VALUES (?)', (league_id,))
                con.executemany('INSERT OR IGNORE INTO league_members VALUES (?, ?, ?, ?)',
                                [(league_id, tid, i, int(tid in hidden)) for i, tid in enumerate(team_ids)])
            con.commit()
        finally:
            con.close()

    def members(self, league_id: int) -> list[int] | None:
        con = self.connect()
        try:
            if not con.execute('SELECT 1 FROM league_members_set WHERE league_id = ?', (league_id,)).fetchone():
                return None
            return [r[0] for r in con.execute(
                'SELECT team_id FROM league_members WHERE league_id = ? ORDER BY ord', (league_id,))]
        finally:
            con.close()

    def all_hidden_members(self) -> dict[int, set[int]]:
        """The teams left out of the patch in a league only: {league: team ids}."""
        con = self.connect()
        try:
            out: dict[int, set[int]] = {}
            for r in con.execute('SELECT league_id, team_id FROM league_members WHERE hidden = 1'):
                out.setdefault(r[0], set()).add(r[1])
            return out
        finally:
            con.close()

    def all_members(self) -> dict[int, list[int]]:
        con = self.connect()
        try:
            out: dict[int, list[int]] = {r[0]: [] for r in con.execute('SELECT league_id FROM league_members_set')}
            for r in con.execute('SELECT league_id, team_id FROM league_members ORDER BY league_id, ord'):
                out.setdefault(r[0], []).append(r[1])
            return out
        finally:
            con.close()

    # ---- teams: source, squad, kits ---------------------------------------------------------------------------

    @_dated
    def set_team_source(self, team_id: int, template: int | None, copy: bool) -> None:
        """template None = made from scratch (blank: fields.TEAM_REQUIRED unset, out of the patch until filled)."""
        con = self.connect()
        try:
            con.execute('INSERT OR REPLACE INTO team_sources VALUES (?, ?, ?)', (team_id, template, int(copy)))
            con.commit()
        finally:
            con.close()

    def team_source(self, team_id: int) -> tuple[int | None, bool] | None:
        """(template team, crest and kits copied) of a created team; template None = made from scratch (blank)."""
        con = self.connect()
        try:
            r = con.execute('SELECT template, copy FROM team_sources WHERE team_id = ?', (team_id,)).fetchone()
            return (r[0], bool(r[1])) if r else None
        finally:
            con.close()

    @_dated
    def set_roster(self, team_id: int, rows: list[dict] | None) -> None:
        """The whole squad of a team, in order: [{'player', 'jersey', 'slot', 'hidden'}]; None = the game's squad
        again. `hidden` = out of the patch in this team only."""
        con = self.connect()
        try:
            con.execute('DELETE FROM team_rosters WHERE team_id = ?', (team_id,))
            con.execute('DELETE FROM team_rosters_set WHERE team_id = ?', (team_id,))
            if rows is not None:
                con.execute('INSERT INTO team_rosters_set VALUES (?)', (team_id,))
                con.executemany('INSERT OR IGNORE INTO team_rosters (team_id, player_id, ord, jersey, slot, hidden) '
                                'VALUES (?, ?, ?, ?, ?, ?)',
                                [(team_id, r['player'], i, r.get('jersey'), r.get('slot', RESERVE),
                                  int(bool(r.get('hidden')))) for i, r in enumerate(rows)])
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', ('team', team_id, int(time.time())))
            con.commit()
        finally:
            con.close()

    def roster(self, team_id: int) -> list[dict] | None:
        con = self.connect()
        try:
            if not con.execute('SELECT 1 FROM team_rosters_set WHERE team_id = ?', (team_id,)).fetchone():
                return None
            return [{'player': r[0], 'jersey': r[1], 'slot': r[2], 'hidden': bool(r[3])} for r in con.execute(
                'SELECT player_id, jersey, slot, hidden FROM team_rosters WHERE team_id = ? ORDER BY ord', (team_id,))]
        finally:
            con.close()

    def all_rosters(self) -> dict[int, list[dict]]:
        con = self.connect()
        try:
            out: dict[int, list[dict]] = {r[0]: [] for r in con.execute('SELECT team_id FROM team_rosters_set')}
            for r in con.execute('SELECT team_id, player_id, jersey, slot, hidden FROM team_rosters '
                                 'ORDER BY team_id, ord'):
                out.setdefault(r[0], []).append({'player': r[1], 'jersey': r[2], 'slot': r[3], 'hidden': bool(r[4])})
            return out
        finally:
            con.close()

    @_dated
    def set_kit(self, team_id: int, kind: int, config: dict | None) -> None:
        """Where one kit of the team comes from (see f14mod.teamkits); None = the game's (or the template's)."""
        con = self.connect()
        try:
            if config is None:
                con.execute('DELETE FROM team_kits WHERE team_id = ? AND kind = ?', (team_id, kind))
            else:
                con.execute('INSERT OR REPLACE INTO team_kits VALUES (?, ?, ?)',
                            (team_id, kind, json.dumps(config, ensure_ascii=False)))
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', ('team', team_id, int(time.time())))
            con.commit()
        finally:
            con.close()

    # ---- crowd chants (f14mod.chants) ----------------------------------------------------------------------------

    def team_chants(self, team_id: int) -> list[dict]:
        """The team's chant recordings in their order: {id, name, sample_id, meta, size, updated_at}."""
        con = self.connect()
        try:
            return [{'id': r['chant_id'], 'name': r['name'], 'sample_id': r['sample_id'],
                     'meta': json.loads(r['meta']) if r['meta'] else {}, 'size': r['size'],
                     'updated_at': r['updated_at']}
                    for r in con.execute('SELECT * FROM team_chants WHERE team_id = ? ORDER BY ord, rowid', (team_id,))]
        finally:
            con.close()

    def team_chant_file(self, team_id: int, chant_id: str) -> bytes | None:
        con = self.connect()
        try:
            r = con.execute('SELECT file FROM team_chants WHERE team_id = ? AND chant_id = ?',
                            (team_id, chant_id)).fetchone()
        finally:
            con.close()
        return self.file_bytes(r[0]) if r else None

    @_dated
    def add_team_chant(self, team_id: int, chant_id: str, data: bytes, name: str | None = None,
                       sample_id: int | None = None, meta: dict | None = None) -> None:
        """Keeps one more recording of the team (data: SPS, f14mod.chants.check); the same id replaces it."""
        con = self.connect()
        try:
            old = con.execute('SELECT file, ord FROM team_chants WHERE team_id = ? AND chant_id = ?',
                              (team_id, chant_id)).fetchone()
            order = old[1] if old else (con.execute('SELECT COALESCE(MAX(ord), -1) + 1 FROM team_chants '
                                                    'WHERE team_id = ?', (team_id,)).fetchone()[0])
            rel, size, dig = self.files.put(CHANTS, data, '.sps')
            con.execute('INSERT OR REPLACE INTO team_chants (team_id, chant_id, ord, name, sample_id, meta, file, size, '
                        'digest, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
                        (team_id, chant_id, order, name, sample_id, json.dumps(meta or {}, ensure_ascii=False), rel,
                         size, dig, int(time.time())))
            con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', ('team', team_id, int(time.time())))
            con.commit()
            if old and old[0] != rel:
                self.files.release(con, [old[0]])
        finally:
            con.close()

    @_dated
    def set_team_chant_groups(self, team_id: int, chant_id: str, groups: list[str]) -> None:
        """The sample groups the recording plays in (meta 'groups', f14mod.chants.groups_of; [] = none: it stays in
        the project and out of the game)."""
        from .chants import clean_groups
        con = self.connect()
        try:
            r = con.execute('SELECT meta FROM team_chants WHERE team_id = ? AND chant_id = ?',
                            (team_id, chant_id)).fetchone()
            if r is None:
                raise ProjectError('not_found')
            meta = json.loads(r[0]) if r[0] else {}
            meta['groups'] = clean_groups(groups)
            con.execute('UPDATE team_chants SET meta = ?, updated_at = ? WHERE team_id = ? AND chant_id = ?',
                        (json.dumps(meta, ensure_ascii=False), int(time.time()), team_id, chant_id))
            con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', ('team', team_id, int(time.time())))
            con.commit()
        finally:
            con.close()

    def all_team_chants(self) -> dict[int, list[dict]]:
        """{team id: its recordings in order, each {id, name, meta, file (stored path), digest}}."""
        con = self.connect()
        try:
            out: dict[int, list[dict]] = {}
            for r in con.execute('SELECT * FROM team_chants ORDER BY team_id, ord, rowid'):
                out.setdefault(r['team_id'], []).append(
                    {'id': r['chant_id'], 'name': r['name'], 'meta': json.loads(r['meta']) if r['meta'] else {},
                     'file': r['file'], 'digest': r['digest']})
            return out
        finally:
            con.close()

    @_dated
    def remove_team_chant(self, team_id: int, chant_id: str) -> None:
        con = self.connect()
        try:
            old = con.execute('SELECT file FROM team_chants WHERE team_id = ? AND chant_id = ?',
                              (team_id, chant_id)).fetchone()
            con.execute('DELETE FROM team_chants WHERE team_id = ? AND chant_id = ?', (team_id, chant_id))
            if not con.execute(  # nothing else of the team left: it is the game's again
                    "SELECT 1 FROM fields WHERE kind = 'team' AND id = ? UNION SELECT 1 FROM team_names WHERE team_id = ? "
                    "UNION SELECT 1 FROM pictures WHERE kind = 'team' AND id = ? UNION SELECT 1 FROM team_kits "
                    'WHERE team_id = ? UNION SELECT 1 FROM team_rosters_set WHERE team_id = ? '
                    'UNION SELECT 1 FROM team_adboards WHERE team_id = ? UNION SELECT 1 FROM team_stadiums '
                    'WHERE team_id = ? UNION SELECT 1 FROM team_chants WHERE team_id = ?',
                    (team_id,) * 8).fetchone():
                con.execute("DELETE FROM edited WHERE kind = 'team' AND id = ?", (team_id,))
            con.commit()
            if old:
                self.files.release(con, [old[0]])
        finally:
            con.close()

    def kits(self, team_id: int) -> dict[int, dict]:
        con = self.connect()
        try:
            return {r[0]: json.loads(r[1]) for r in con.execute(
                'SELECT kind, config FROM team_kits WHERE team_id = ? ORDER BY kind', (team_id,))}
        finally:
            con.close()

    def all_kits(self) -> dict[int, dict[int, dict]]:
        con = self.connect()
        try:
            out: dict[int, dict[int, dict]] = {}
            for r in con.execute('SELECT team_id, kind, config FROM team_kits ORDER BY team_id, kind'):
                out.setdefault(r[0], {})[r[1]] = json.loads(r[2])
            return out
        finally:
            con.close()

    @_dated
    def set_team_stadium(self, team_id: int, stadium_id: int | None) -> None:
        """The stadium the team plays in; None = the game's (or, for a created team, the one of the team it copies)."""
        con = self.connect()
        try:
            if stadium_id is None:
                con.execute('DELETE FROM team_stadiums WHERE team_id = ?', (team_id,))
            else:
                con.execute('INSERT OR REPLACE INTO team_stadiums VALUES (?, ?)', (team_id, stadium_id))
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', ('team', team_id, int(time.time())))
            if stadium_id is None and not con.execute(  # nothing else of the team left: it is the game's again
                    "SELECT 1 FROM fields WHERE kind = 'team' AND id = ? UNION SELECT 1 FROM team_names WHERE team_id = ? "
                    "UNION SELECT 1 FROM pictures WHERE kind = 'team' AND id = ? UNION SELECT 1 FROM team_kits "
                    'WHERE team_id = ? UNION SELECT 1 FROM team_rosters_set WHERE team_id = ? '
                    'UNION SELECT 1 FROM team_adboards WHERE team_id = ? UNION SELECT 1 FROM team_chants WHERE team_id = ?',
                    (team_id,) * 7).fetchone():
                con.execute("DELETE FROM edited WHERE kind = 'team' AND id = ?", (team_id,))
            con.commit()
        finally:
            con.close()

    def team_stadium(self, team_id: int) -> int | None:
        con = self.connect()
        try:
            r = con.execute('SELECT stadium_id FROM team_stadiums WHERE team_id = ?', (team_id,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    def all_team_stadiums(self) -> dict[int, int]:
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute('SELECT team_id, stadium_id FROM team_stadiums')}
        finally:
            con.close()

    # ---- advertising boards -------------------------------------------------------------------------------------

    @_dated
    def set_adboard_link(self, kind: str, oid: int, adboard_id: int | None) -> None:
        """The board of a team or a league (kind 'team' / 'league'); None = none (the game's own boards)."""
        table, column = ADBOARD_LINKS[kind]
        con = self.connect()
        try:
            if adboard_id is None:
                con.execute(f'DELETE FROM {table} WHERE {column} = ?', (oid,))
            else:
                con.execute(f'INSERT OR REPLACE INTO {table} VALUES (?, ?)', (oid, adboard_id))
            con.commit()
        finally:
            con.close()
        self.save(kind, oid, self.names(kind, oid), self.fields(kind, oid))  # keeps `edited` right

    def adboard_link(self, kind: str, oid: int) -> int | None:
        table, column = ADBOARD_LINKS[kind]
        con = self.connect()
        try:
            r = con.execute(f'SELECT adboard_id FROM {table} WHERE {column} = ?', (oid,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    def all_adboard_links(self, kind: str) -> dict[int, int]:
        """{team or league id: board id}."""
        table, column = ADBOARD_LINKS[kind]
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute(f'SELECT {column}, adboard_id FROM {table}')}
        finally:
            con.close()

    def adboard_users(self, adboard_id: int) -> dict[str, list[int]]:
        """The teams and leagues a board is on: {'team': [...], 'league': [...]}."""
        con = self.connect()
        try:
            return {kind: [r[0] for r in con.execute(
                f'SELECT {column} FROM {table} WHERE adboard_id = ? ORDER BY {column}', (adboard_id,))]
                for kind, (table, column) in ADBOARD_LINKS.items()}
        finally:
            con.close()

    def all_adboard_users(self) -> dict[int, dict[str, list[int]]]:
        """{board: adboard_users(board)} of every board in use (a whole list at once)."""
        con = self.connect()
        try:
            out: dict[int, dict[str, list[int]]] = {}
            for kind, (table, column) in ADBOARD_LINKS.items():
                for board, oid in con.execute(f'SELECT adboard_id, {column} FROM {table} ORDER BY {column}'):
                    out.setdefault(board, {k: [] for k in ADBOARD_LINKS})[kind].append(oid)
            return out
        finally:
            con.close()

    # ---- formations ----------------------------------------------------------------------------------------------

    def formation(self, fid: int) -> dict | None:
        """A formation of the project: {name, base, columns} (f14mod.formation), or None."""
        if not self.is_created('formation', fid):
            return None
        values = self.fields('formation', fid)
        return {k: values.get(k) for k in ('name', 'base', 'columns')}

    def formations(self) -> dict[int, dict]:
        """{id: formation} of every formation of the project."""
        return {fid: self.formation(fid) for fid in self.created('formation')}

    def next_formation_id(self) -> int | None:
        con = self.connect()
        try:
            r = con.execute("SELECT MAX(id) FROM created WHERE kind = 'formation'").fetchone()
        finally:
            con.close()
        fid = max(fifa14.FIRST_OWN_FORMATION, (r[0] or 0) + 1)
        return fid if fid <= fifa14.MAX_OWN_FORMATION else None

    def formation_users(self, fid: int) -> list[int]:
        """The teams whose saved formation is this one."""
        con = self.connect()
        try:
            return [r[0] for r in con.execute(
                "SELECT id FROM fields WHERE kind = 'team' AND field = 'formation' AND value = ? ORDER BY id",
                (json.dumps(fid),))]
        finally:
            con.close()

    def absorb_formation_shapes(self) -> int:
        """_absorb_formation_shapes on the project (after an import, or a team saved with a drawing)."""
        con = self.connect()
        try:
            changed = _absorb_formation_shapes(con, self.now())
            con.commit()
            return changed
        finally:
            con.close()

    def next_adboard_id(self) -> int:
        con = self.connect()
        try:
            r = con.execute("SELECT MAX(id) FROM created WHERE kind = 'adboard'").fetchone()
            return max(FIRST_OWN_ADBOARD, (r[0] or 0) + 1)
        finally:
            con.close()

    # ---- tournaments (f14mod.tournaments) -----------------------------------------------------------------------

    def next_tournament_id(self) -> int | None:
        """The first free number for a new tournament, None when there is none left."""
        taken = set(self.created('tournament'))
        return next((i for i in range(fifa14.FIRST_OWN_TOURNAMENT, fifa14.MAX_OWN_TOURNAMENT + 1) if i not in taken), None)

    def save_tournament_settings(self, values: dict | None) -> None:
        """Keeps the choices for every tournament (None or {} = the game's)."""
        rows = [(TOURNAMENTS_KIND, TOURNAMENTS_ID, name, json.dumps(value, ensure_ascii=False, sort_keys=True))
                for name, value in (values or {}).items() if value is not None]
        con = self.connect()
        try:
            con.execute('DELETE FROM fields WHERE kind = ? AND id = ?', (TOURNAMENTS_KIND, TOURNAMENTS_ID))
            con.execute('DELETE FROM edited WHERE kind = ? AND id = ?', (TOURNAMENTS_KIND, TOURNAMENTS_ID))
            con.executemany('INSERT INTO fields VALUES (?,?,?,?)', rows)
            if rows:
                con.execute('INSERT INTO edited VALUES (?, ?, ?)', (TOURNAMENTS_KIND, TOURNAMENTS_ID, int(time.time())))
            con.commit()
        finally:
            con.close()

    # ---- players: source and face files ------------------------------------------------------------------------

    @_dated
    def set_player_source(self, player_id: int, template: int | None) -> None:
        """template None = made from scratch (blank, see fields.PLAYER_DEFAULTS)."""
        con = self.connect()
        try:
            con.execute('INSERT OR REPLACE INTO player_sources VALUES (?, ?)', (player_id, template))
            self.store_overalls(con, [player_id])
            con.commit()
        finally:
            con.close()

    def player_sources(self) -> dict[int, int | None]:
        """{created player: the game player its row starts from} of all of them at once."""
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute('SELECT player_id, template FROM player_sources')}
        finally:
            con.close()

    def player_source(self, player_id: int) -> int | None:
        """The game player whose row a created player starts from."""
        con = self.connect()
        try:
            r = con.execute('SELECT template FROM player_sources WHERE player_id = ?', (player_id,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    @_dated
    def set_player_files(self, player_id: int, files: dict[str, bytes] | None) -> None:
        """The face files of a player (kind -> bytes, see fifa14.PLAYER_FACE_FILES); None or {} = none."""
        rows = [(player_id, name, *self.files.put(FACES, data, '.rx3')) for name, data in (files or {}).items()]
        con = self.connect()
        try:
            old = [r[0] for r in con.execute('SELECT file FROM player_files WHERE player_id = ?', (player_id,))]
            con.execute('DELETE FROM player_files WHERE player_id = ?', (player_id,))
            con.executemany('INSERT INTO player_files (player_id, name, file, size, digest) VALUES (?, ?, ?, ?, ?)',
                            rows)
            con.commit()
            self.files.release(con, old)
        finally:
            con.close()

    def player_files(self, player_id: int) -> dict[str, bytes]:
        con = self.connect()
        try:
            rows = con.execute('SELECT name, file FROM player_files WHERE player_id = ?', (player_id,)).fetchall()
        finally:
            con.close()
        out = {name: self.file_bytes(rel) for name, rel in rows}
        return {k: v for k, v in out.items() if v is not None}

    def player_stored_files(self, player_id: int) -> dict[str, StoredFile]:
        """As player_files, as StoredFile (the build links them into the patch without reading them)."""
        con = self.connect()
        try:
            rows = con.execute('SELECT name, file FROM player_files WHERE player_id = ?', (player_id,)).fetchall()
        finally:
            con.close()
        out = {name: self.files.stored(rel) for name, rel in rows if rel}
        return {k: v for k, v in out.items() if v is not None}

    # ---- stadiums the user creates -----------------------------------------------------------------------------

    @_dated
    def set_stadium_source(self, stadium_id: int, template: int | None) -> None:
        """The game stadium a created stadium starts from (its row; its scene and pictures until it has its own);
        None = from scratch (blank)."""
        con = self.connect()
        try:
            con.execute('INSERT INTO stadium_sources (stadium_id, template) VALUES (?, ?) '
                        'ON CONFLICT (stadium_id) DO UPDATE SET template = excluded.template', (stadium_id, template))
            con.commit()
        finally:
            con.close()

    def set_stadium_folder_source(self, stadium_id: int, folder_stadium: int | None) -> None:
        """The game stadium the files of the stadium's folder were made for."""
        con = self.connect()
        try:
            con.execute('INSERT INTO stadium_sources (stadium_id, folder_stadium) VALUES (?, ?) ON CONFLICT (stadium_id) '
                        'DO UPDATE SET folder_stadium = excluded.folder_stadium', (stadium_id, folder_stadium))
            con.commit()
        finally:
            con.close()

    def stadium_folder_source(self, stadium_id: int) -> int | None:
        con = self.connect()
        try:
            r = con.execute('SELECT folder_stadium FROM stadium_sources WHERE stadium_id = ?', (stadium_id,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    def copy_stadium(self, source: int, target: int) -> None:
        """Gives a new stadium everything of another one the user created: the game stadium it starts from, its scene
        files and menu pictures (the same files on disk, shared) and its saved fields. Not its names, home team (the
        copy has none) nor the Hide."""
        con = self.connect()
        try:
            con.execute('INSERT OR REPLACE INTO stadium_sources (stadium_id, template, folder_stadium) '
                        'SELECT ?, template, folder_stadium FROM stadium_sources WHERE stadium_id = ?', (target, source))
            con.execute('INSERT OR REPLACE INTO stadium_scene (stadium_id, name, file, size, digest) '
                        'SELECT ?, name, file, size, digest FROM stadium_scene WHERE stadium_id = ?', (target, source))
            con.execute('INSERT OR REPLACE INTO pictures (kind, id, slot, file, size, digest, updated_at) '
                        "SELECT kind, ?, slot, file, size, digest, ? FROM pictures WHERE kind = 'stadium' AND id = ?",
                        (target, int(time.time()), source))
            con.execute('INSERT OR REPLACE INTO fields (kind, id, field, value) '
                        "SELECT kind, ?, field, value FROM fields WHERE kind = 'stadium' AND id = ? "
                        "AND field NOT IN ('name', 'hometeamid')", (target, source))
            con.commit()
        finally:
            con.close()

    def stadium_source(self, stadium_id: int) -> int | None:
        con = self.connect()
        try:
            r = con.execute('SELECT template FROM stadium_sources WHERE stadium_id = ?', (stadium_id,)).fetchone()
            return r[0] if r else None
        finally:
            con.close()

    @_dated
    def set_stadium_scene(self, stadium_id: int, files: dict[str, bytes] | None) -> None:
        """Replaces the stadium's scene files ({name with STADIUM_ID_MARK: bytes}); None or {} = none (the
        template's)."""
        rows = [(stadium_id, name, *self.files.put(STADIUMS, data, os.path.splitext(name)[1]))
                for name, data in (files or {}).items()]
        con = self.connect()
        try:
            old = [r[0] for r in con.execute('SELECT file FROM stadium_scene WHERE stadium_id = ?', (stadium_id,))]
            con.execute('DELETE FROM stadium_scene WHERE stadium_id = ?', (stadium_id,))
            con.executemany('INSERT INTO stadium_scene (stadium_id, name, file, size, digest) VALUES (?, ?, ?, ?, ?)',
                            rows)
            con.commit()
            self.files.release(con, old)
        finally:
            con.close()
        self.save('stadium', stadium_id, self.names('stadium', stadium_id), self.fields('stadium', stadium_id))

    def with_stadium_scene(self) -> list[int]:
        """The stadiums (created or the game's) with scene files of their own."""
        con = self.connect()
        try:
            return [r[0] for r in con.execute('SELECT DISTINCT stadium_id FROM stadium_scene ORDER BY stadium_id')]
        finally:
            con.close()

    def stadium_scene_list(self, stadium_id: int) -> dict[str, int]:
        """{name: size} of the stadium's scene files (without reading them)."""
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute(
                'SELECT name, size FROM stadium_scene WHERE stadium_id = ? ORDER BY name', (stadium_id,))}
        finally:
            con.close()

    def stadium_scene_file(self, stadium_id: int, name: str) -> bytes | None:
        con = self.connect()
        try:
            r = con.execute('SELECT file FROM stadium_scene WHERE stadium_id = ? AND name = ?',
                            (stadium_id, name)).fetchone()
        finally:
            con.close()
        return self.file_bytes(r[0]) if r else None

    def stadium_scene_stored(self, stadium_id: int, name: str) -> StoredFile | None:
        """As stadium_scene_file, as a StoredFile (the build links it into the patch without reading it)."""
        con = self.connect()
        try:
            r = con.execute('SELECT file FROM stadium_scene WHERE stadium_id = ? AND name = ?',
                            (stadium_id, name)).fetchone()
        finally:
            con.close()
        return self.files.stored(r[0]) if r and r[0] else None

    def stadium_scene_digest(self, stadium_id: int) -> str:
        """One text that changes when any scene file of the stadium changes."""
        con = self.connect()
        try:
            return ';'.join(f'{r[0]}={r[1]}' for r in con.execute(
                'SELECT name, digest FROM stadium_scene WHERE stadium_id = ? ORDER BY name', (stadium_id,)))
        finally:
            con.close()

    # ---- boots, gloves and balls ------------------------------------------------------------------------------

    @_dated
    def set_equipment_files(self, kind: str, oid: int, files: dict[str, bytes | None]) -> None:
        """Sets the item's files by name ('mesh', 'texture'); None removes one, names not given are kept."""
        stored = {name: self.files.put(EQUIPMENT_FOLDERS[kind], data, EQUIPMENT_EXT.get(kind, '.rx3'))
                  for name, data in files.items() if data is not None}
        con = self.connect()
        try:
            old = []
            for name in files:
                r = con.execute('SELECT file FROM equipment_files WHERE kind = ? AND id = ? AND name = ?',
                                (kind, oid, name)).fetchone()
                if r:
                    old.append(r[0])
                con.execute('DELETE FROM equipment_files WHERE kind = ? AND id = ? AND name = ?', (kind, oid, name))
                if name in stored:
                    con.execute('INSERT INTO equipment_files (kind, id, name, file, size, digest) '
                                'VALUES (?, ?, ?, ?, ?, ?)', (kind, oid, name, *stored[name]))
            con.commit()
            self.files.release(con, old)
        finally:
            con.close()
        self.save(kind, oid, fields=self.fields(kind, oid))

    def equipment_files(self, kind: str, oid: int) -> dict[str, bytes]:
        con = self.connect()
        try:
            rows = con.execute('SELECT name, file FROM equipment_files WHERE kind = ? AND id = ?',
                               (kind, oid)).fetchall()
        finally:
            con.close()
        out = {name: self.file_bytes(rel) for name, rel in rows}
        return {k: v for k, v in out.items() if v is not None}

    # ---- generic eyes and hair a package brought (f14mod.genericparts) ----------------------------------------------

    def generic_kept(self, con: sqlite3.Connection | None = None) -> dict[str, dict[int, str]]:
        """{part: {code: digest of the part}} of the generic parts the project keeps (only the parts the game takes new
        codes of, f14mod.genericparts). Eyes and hair: the created items of their kind (GENERIC_ITEMS) that have the
        files the part needs (hidden ones too: the same part imported again finds them)."""
        from .genericparts import digest, whole
        own = con is None
        con = con or self.connect()
        try:
            out: dict[str, dict[int, str]] = {}
            for part, code, mark in con.execute('SELECT DISTINCT part, code, part_digest FROM generic_files'):
                if part not in GENERIC_ITEMS:
                    out.setdefault(part, {})[code] = mark
            for part, names in GENERIC_ITEMS.items():
                found: dict[int, dict[str, bytes]] = {}
                for code, name, rel in con.execute(
                        'SELECT f.id, f.name, f.file FROM equipment_files f JOIN created c ON c.kind = f.kind '
                        'AND c.id = f.id WHERE f.kind = ?', (part,)).fetchall():
                    data = self.file_bytes(rel) if name in names else None
                    if data is not None:
                        found.setdefault(code, {})[names[name]] = data
                for code, files in found.items():
                    if whole(part, files):
                        out.setdefault(part, {})[code] = digest(part, files)
            return out
        finally:
            if own:
                con.close()

    def keep_generic(self, con: sqlite3.Connection, part: str, code: int, files: dict[str, bytes], mark: str) -> None:
        """Keeps a generic part under a code (inside the caller's transaction: share.apply). Eyes and hair become a
        created item of their kind (GENERIC_ITEMS; named after its code, dated now)."""
        if part in GENERIC_ITEMS:
            old = [r[0] for r in con.execute('SELECT file FROM equipment_files WHERE kind = ? AND id = ?', (part, code))]
            now = self.now()
            con.execute('INSERT OR IGNORE INTO created VALUES (?, ?, ?)', (part, code, now))
            con.execute('INSERT OR REPLACE INTO dates VALUES (?, ?, ?, ?)', (part, code, now, now))
            con.execute('DELETE FROM equipment_files WHERE kind = ? AND id = ?', (part, code))
            for name, kind in GENERIC_ITEMS[part].items():
                if files.get(kind):
                    rel, size, dig = self.files.put(EQUIPMENT_FOLDERS[part], files[kind], '.rx3')
                    con.execute('INSERT INTO equipment_files (kind, id, name, file, size, digest) '
                                'VALUES (?, ?, ?, ?, ?, ?)', (part, code, name, rel, size, dig))
            self.files.release(con, old)
            return
        old = [r[0] for r in con.execute('SELECT file FROM generic_files WHERE part = ? AND code = ?', (part, code))]
        con.execute('DELETE FROM generic_files WHERE part = ? AND code = ?', (part, code))
        for name, data in files.items():
            rel, size, dig = self.files.put(GENERIC, data, '.rx3')
            con.execute('INSERT INTO generic_files (part, code, name, file, size, digest, part_digest) '
                        'VALUES (?, ?, ?, ?, ?, ?, ?)', (part, code, name, rel, size, dig, mark))
        self.files.release(con, old)

    def complete_generic(self, con: sqlite3.Connection, part: str, code: int, files: dict[str, bytes]) -> bool:
        """Adds to the project's item of a generic part (GENERIC_ITEMS) the files it lacks that an import brings (the
        hair seen from afar a first package lacked); the files it has stay. Inside the caller's transaction; whether
        something was added."""
        if part not in GENERIC_ITEMS:
            return False
        have = {r[0] for r in con.execute('SELECT name FROM equipment_files WHERE kind = ? AND id = ?', (part, code))}
        added = False
        for name, kind in GENERIC_ITEMS[part].items():
            if name not in have and files.get(kind):
                rel, size, dig = self.files.put(EQUIPMENT_FOLDERS[part], files[kind], '.rx3')
                con.execute('INSERT INTO equipment_files (kind, id, name, file, size, digest) VALUES (?, ?, ?, ?, ?, ?)',
                            (part, code, name, rel, size, dig))
                added = True
        if added:
            con.execute('UPDATE dates SET updated_at = ? WHERE kind = ? AND id = ?', (self.now(), part, code))
        return added

    # ---- kit fonts (f14mod.fontitems) -------------------------------------------------------------------------------

    def keep_font(self, con: sqlite3.Connection, kind: str, font: int, name: str, data: bytes, mark: str | None,
                  title: str | None) -> None:
        """Keeps a file of a font an import brings, under an item of the project (made now when it is not there:
        created, dated now, named `title`, else its id; inside the caller's transaction: share.apply). mark = where it came from."""
        now = self.now()
        old = [r[0] for r in con.execute('SELECT file FROM equipment_files WHERE kind = ? AND id = ? AND name = ?',
                                         (kind, font, name))]
        if not con.execute('SELECT 1 FROM created WHERE kind = ? AND id = ?', (kind, font)).fetchone():
            con.execute('INSERT INTO created VALUES (?, ?, ?)', (kind, font, now))
            con.execute("INSERT OR REPLACE INTO fields VALUES (?, ?, 'name', ?)",
                        (kind, font, json.dumps((title or str(font))[:60], ensure_ascii=False)))
        con.execute('INSERT INTO dates VALUES (?, ?, ?, ?) ON CONFLICT (kind, id) DO UPDATE SET updated_at = ?',
                    (kind, font, now, now, now))
        if mark:
            row = con.execute("SELECT value FROM fields WHERE kind = ? AND id = ? AND field = 'marks'",
                              (kind, font)).fetchone()
            marks = json.loads(row[0]) if row else []
            if mark not in marks:
                con.execute("INSERT OR REPLACE INTO fields VALUES (?, ?, 'marks', ?)",
                            (kind, font, json.dumps([*marks, mark], ensure_ascii=False)))
        rel, size, dig = self.files.put(EQUIPMENT_FOLDERS[kind], data, EQUIPMENT_EXT.get(kind, '.rx3'))
        con.execute('INSERT OR REPLACE INTO equipment_files (kind, id, name, file, size, digest) '
                    'VALUES (?, ?, ?, ?, ?, ?)', (kind, font, name, rel, size, dig))
        self.files.release(con, [f for f in old if f != rel])

    def equipment_paths(self, kind: str) -> dict[tuple[int, str], str]:
        """{(id, file name): its file} of every item of the kind (what file_bytes reads), in one query."""
        con = self.connect()
        try:
            return {(r[0], r[1]): r[2] for r in con.execute(
                'SELECT id, name, file FROM equipment_files WHERE kind = ?', (kind,))}
        finally:
            con.close()

    def equipment_names(self, kind: str) -> dict[int, dict[str, str]]:
        """{id: {file name: digest}} of every item of the kind with files (nothing is read from disk)."""
        con = self.connect()
        try:
            out: dict[int, dict[str, str]] = {}
            for oid, name, dig in con.execute('SELECT id, name, digest FROM equipment_files WHERE kind = ? '
                                              'ORDER BY id, name', (kind,)):
                out.setdefault(oid, {})[name] = dig
            return out
        finally:
            con.close()

    def equipment_file(self, kind: str, oid: int, name: str) -> bytes | None:
        """One file of an item, or None."""
        con = self.connect()
        try:
            row = con.execute('SELECT file FROM equipment_files WHERE kind = ? AND id = ? AND name = ?',
                              (kind, oid, name)).fetchone()
        finally:
            con.close()
        return self.file_bytes(row[0]) if row else None

    def font_stamp(self) -> str:
        """Changes when a file of the project's kit fonts changes (the screens' caches key on it)."""
        con = self.connect()
        try:
            h = hashlib.sha1()
            for row in con.execute('SELECT kind, id, name, digest FROM equipment_files WHERE kind IN (?, ?) '
                                   'ORDER BY kind, id, name', FONT_KINDS):
                h.update(repr(tuple(row)).encode())
            return h.hexdigest()
        finally:
            con.close()

    def generic_files(self, parts: tuple[str, ...] | None = None) -> dict[str, dict[int, dict[str, bytes]]]:
        """{part: {code: {kind: bytes}}} of the generic parts the project keeps (only `parts`, when given). Eyes and
        hair: the files of every item of their kind (GENERIC_ITEMS; created or one of the game's codes given new
        files)."""
        con = self.connect()
        try:
            rows = [tuple(r) for r in con.execute('SELECT part, code, name, file FROM generic_files' +
                                                  (f' WHERE part IN ({", ".join("?" * len(parts))})' if parts else ''),
                                                  tuple(parts or ())).fetchall() if r[0] not in GENERIC_ITEMS]
            for part, names in GENERIC_ITEMS.items():
                if not parts or part in parts:
                    found = con.execute('SELECT id, name, file FROM equipment_files WHERE kind = ?', (part,)).fetchall()
                    created = {r[0] for r in con.execute('SELECT id FROM created WHERE kind = ?', (part,))}
                    has: dict[int, set[str]] = {}
                    for oid, name, _ in found:
                        has.setdefault(oid, set()).add(name)
                    # a created item still without the files it needs stays out (a game's code: only what is new)
                    rows += [(part, oid, names[name], rel) for oid, name, rel in found if name in names and
                             (oid not in created or set(EQUIPMENT_NEEDS[part]) <= has[oid])]
        finally:
            con.close()
        out: dict[str, dict[int, dict[str, bytes]]] = {}
        for part, code, name, rel in rows:
            data = self.file_bytes(rel)
            if data is not None:
                out.setdefault(part, {}).setdefault(code, {})[name] = data
        return out

    def generic_stamp(self) -> str:
        """Changes when the project's generic parts change (the screens' caches key on it)."""
        con = self.connect()
        try:
            rows = con.execute('SELECT part, code, name, digest FROM generic_files' +
                               ' ORDER BY part, code, name').fetchall()
            rows += con.execute('SELECT kind, id, name, digest FROM equipment_files WHERE kind IN '
                                f"({', '.join('?' * len(GENERIC_ITEMS))}) ORDER BY kind, id, name",
                                tuple(GENERIC_ITEMS)).fetchall()
        finally:
            con.close()
        return '|'.join(f'{a}:{b}:{c}:{d}' for a, b, c, d in rows)

    def with_equipment_files(self, kind: str) -> list[int]:
        con = self.connect()
        try:
            return [r[0] for r in con.execute(
                'SELECT DISTINCT id FROM equipment_files WHERE kind = ? ORDER BY id', (kind,))]
        finally:
            con.close()

    def edited(self, kind: str) -> list[int]:
        """The game's entities of this kind the project changed (not the created ones)."""
        con = self.connect()
        try:
            return [r[0] for r in con.execute(
                'SELECT id FROM edited WHERE kind = ? AND id NOT IN (SELECT id FROM created WHERE kind = ?) '
                'ORDER BY id', (kind, kind))]
        finally:
            con.close()

    # ---- the game's menus (f14mod.menus) ----------------------------------------------------------------------

    def menu_edits(self, menu: int) -> dict:
        """What the user changed in a menu (menus.clean_edits), {} = the game's."""
        return self.fields(MENU_KIND, menu).get('edits') or {}

    def menu_pictures(self, menu: int) -> dict[str, int]:
        """{slot: saved at} of the pictures the user gave the menu's items."""
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute(
                'SELECT slot, updated_at FROM pictures WHERE kind = ? AND id = ? ORDER BY slot', (MENU_KIND, menu))}
        finally:
            con.close()

    def save_menu(self, menu: int, edits: dict | None, pictures: dict[str, bytes | None] | None = None) -> None:
        """Keeps the menu's changes (None or {} = the game's) and sets (bytes) or removes (None) item pictures."""
        for slot, data in (pictures or {}).items():
            if not slot.startswith((MENU_PICTURE, MENU_ANIMATED, MENU_PAGE)):
                raise ProjectError(f'bad menu picture slot {slot}')
            self.set_picture(MENU_KIND, menu, slot, data)
        con = self.connect()
        try:
            con.execute('DELETE FROM fields WHERE kind = ? AND id = ?', (MENU_KIND, menu))
            if edits:
                con.execute('INSERT INTO fields VALUES (?,?,?,?)',
                            (MENU_KIND, menu, 'edits', json.dumps(edits, ensure_ascii=False, sort_keys=True)))
            if edits or con.execute('SELECT 1 FROM pictures WHERE kind = ? AND id = ?', (MENU_KIND, menu)).fetchone():
                con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', (MENU_KIND, menu, int(time.time())))
            else:
                con.execute('DELETE FROM edited WHERE kind = ? AND id = ?', (MENU_KIND, menu))
            con.commit()
        finally:
            con.close()

    def reset_menu(self, menu: int) -> None:
        """The menu as in the game again (its changes and pictures go)."""
        self.save_menu(menu, None, {slot: None for slot in self.menu_pictures(menu)})

    # ---- the interface's pictures (f14mod.interface) ------------------------------------------------------------

    def interface_pictures(self) -> dict[str, int]:
        """{slot: saved at} of the pictures the user gave the interface."""
        con = self.connect()
        try:
            return {r[0]: r[1] for r in con.execute(
                'SELECT slot, updated_at FROM pictures WHERE kind = ? AND id = ? ORDER BY slot', (UI_KIND, UI_ID))}
        finally:
            con.close()

    def save_interface(self, pictures: dict[str, bytes | None]) -> None:
        """Sets (bytes) or removes (None: the game's again) pictures of the interface."""
        for slot, data in pictures.items():
            self.set_picture(UI_KIND, UI_ID, slot, data)

    def reset_interface(self) -> None:
        """Every picture of the interface is the game's again."""
        self.save_interface({slot: None for slot in self.interface_pictures()})

    # ---- game patches (the Patches screen) ------------------------------------------------------------------------

    def game_patches(self) -> dict[str, bool]:
        """{patch: on} of every game patch of GAME_PATCHES (one saved off, or never saved, is off)."""
        saved = self.fields(GAME_PATCH_KIND, 0)
        return {name: saved.get(name) is True for name in GAME_PATCHES}

    def save_game_patches(self, patches: dict[str, bool]) -> None:
        """Switches game patches on or off; only the ones switched on are kept."""
        unknown = set(patches) - set(GAME_PATCHES)
        if unknown:
            raise ProjectError(f'unknown game patch {sorted(unknown)[0]}')
        on = {**self.game_patches(), **patches}
        con = self.connect()
        try:
            con.execute('DELETE FROM fields WHERE kind = ? AND id = 0', (GAME_PATCH_KIND,))
            con.executemany('INSERT INTO fields VALUES (?, 0, ?, ?)',
                            [(GAME_PATCH_KIND, name, 'true') for name, value in on.items() if value])
            con.commit()
        finally:
            con.close()

    # ---- teams (names only; kept for the callers of schema 1) --------------------------------------------------

    def team_names(self, team_id: int) -> Names:
        return self.names('team', team_id)

    def save_team(self, team_id: int, names: Names, fields: dict | None = None) -> None:
        self.save('team', team_id, names, fields)

    def reset_team(self, team_id: int) -> None:
        self.reset('team', team_id)

    def all_team_names(self) -> dict[int, Names]:
        return self.all_names('team')


class VisibleProject:
    """A read view of a project without the entities left out of the patch (`hidden`: {kind: ids of hidden created
    entities})."""

    def __init__(self, project: Project, hidden: dict[str, set[int]]):
        self._project = project
        self._hidden = hidden

    def __getattr__(self, name):
        return getattr(self._project, name)

    def _out(self, kind: str, oid: int) -> bool:
        return oid in self._hidden.get(kind, ())

    def names(self, kind: str, oid: int) -> Names:
        return {} if self._out(kind, oid) else self._project.names(kind, oid)

    def fields(self, kind: str, oid: int) -> dict:
        return {} if self._out(kind, oid) else self._project.fields(kind, oid)

    def picture(self, kind: str, oid: int, slot: str):
        return None if self._out(kind, oid) else self._project.picture(kind, oid, slot)

    def with_picture(self, kind: str, slot: str) -> list[int]:
        return [i for i in self._project.with_picture(kind, slot) if not self._out(kind, i)]

    def all_names(self, kind: str) -> dict[int, Names]:
        return {i: v for i, v in self._project.all_names(kind).items() if not self._out(kind, i)}

    def all_fields(self, kind: str) -> dict[int, dict]:
        return {i: v for i, v in self._project.all_fields(kind).items() if not self._out(kind, i)}

    def created(self, kind: str) -> list[int]:
        return [i for i in self._project.created(kind) if not self._out(kind, i)]

    def generic_files(self, parts: tuple[str, ...] | None = None) -> dict[str, dict[int, dict[str, bytes]]]:
        out = self._project.generic_files(parts)
        for part in GENERIC_ITEMS:
            if part in out:
                out[part] = {c: v for c, v in out[part].items() if not self._out(part, c)}
        return out

    def formations(self) -> dict[int, dict]:
        return {i: v for i, v in self._project.formations().items() if not self._out('formation', i)}

    def is_created(self, kind: str, oid: int) -> bool:
        return not self._out(kind, oid) and self._project.is_created(kind, oid)

    def members(self, league_id: int) -> list[int] | None:
        return None if self._out('league', league_id) else self._project.members(league_id)

    def hidden_in_game(self, kind: str) -> set[int]:
        return self._project.hidden_in_game(kind)

    def all_members(self) -> dict[int, list[int]]:
        return {i: v for i, v in self._project.all_members().items() if not self._out('league', i)}

    def all_rosters(self) -> dict[int, list[dict]]:
        """Squads without the created players left out of the patch."""
        return {t: [r for r in rows if not self._out('player', r['player'])]
                for t, rows in self._project.all_rosters().items()}

    def player_files(self, player_id: int) -> dict[str, bytes]:
        return {} if self._out('player', player_id) else self._project.player_files(player_id)

    def player_stored_files(self, player_id: int) -> dict[str, StoredFile]:
        return {} if self._out('player', player_id) else self._project.player_stored_files(player_id)

    def all_team_chants(self) -> dict[int, list[dict]]:
        """Without the teams left out of the patch."""
        return {t: v for t, v in self._project.all_team_chants().items() if not self._out('team', t)}

    def all_adboard_links(self, kind: str) -> dict[int, int]:
        """Without the boards left out of the patch and the teams/leagues left out of it."""
        return {oid: board for oid, board in self._project.all_adboard_links(kind).items()
                if not self._out(kind, oid) and not self._out('adboard', board)}

    def all_team_names(self) -> dict[int, Names]:
        return self.all_names('team')

    def team_names(self, team_id: int) -> Names:
        return self.names('team', team_id)

    def visible(self) -> 'VisibleProject':
        return self
