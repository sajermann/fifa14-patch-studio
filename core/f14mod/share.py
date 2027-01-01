"""The app's own share zip: any mix of countries, leagues, teams, players, stadiums, boards, boots, gloves and balls,
each with everything the project keeps of it, so a zip made by the app comes back exactly as it went.

Layout (flat names under `files/`):
    manifest.json      {"format": FORMAT, "format_version": VERSION, "tool", "created_at", "items": [Record]}
    files/<kind>-<id>-<n>.bin   the binary values (pictures, face files, pack files, stadium scenes; in the project
                                they are files of its folders, f14mod.filestore)

A Record is one entity: `kind`, `id` (in the project it came from), `created` (false = a change to one of the game's own
entities: every clean game has it under the same id), `names` ({key: {language: text}}), `fields`, `hidden`, `dates`,
`pictures` ({slot: file}), `tables` (the entity's rows of its own tables, see project.OWN_TABLES and EQUIPMENT_FILES,
binary columns as file names) and `links`: where the entity is listed on its parent's side when the parent is not in
the zip (`leagues` of a team, `teams` of a player: [{team, jersey, slot}]).

Importing: plan() gives every chosen record its id in the project (a created one keeps its id when it is free and in
the range the app gives created entities; otherwise it gets a new one, the reason shown), and apply() writes them in
one transaction, every reference rewritten (project.OWN_TABLES columns, fields of kinds nation/team/roster, the boot,
glove and ball codes, a face copied from a player, a kit copied from a team). A reference to an entity of the zip that
was left out is dropped, except a change to a game entity (that entity is in every game); a reference to something
that is not in the zip is kept as it is (it is the game's, unchanged). A package of the extractor
(f14mod.package) arrives as the same records with `origin` 'package': there a reference outside the package is
dropped (its ids are another database's).

Where a record comes from (`origin` {source, id}): 'pkg:<patch name>' (package_source) and its id in the package, or
'prj:<uid>' of the project that made it and its id there. A record that came into that project by an import keeps the
origin it came in with (the manifest's `origin`), so the same thing stays the same thing however it travels. The
project keeps the origin of what it imports (Project.origin); importing from the same origin again offers to update
the entity that came in before ('updates', see plan) instead of adding a copy.
"""
import contextlib
import datetime
import json
import os
import sqlite3
import threading
import unicodedata
import zipfile
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Protocol

from . import facefill, fields as fieldspecs, fontitems, genericparts
from .filestore import CHANTS, EQUIPMENT as EQUIPMENT_FOLDERS, EQUIPMENT_EXT, FACES, PICTURES, STADIUMS, FileStore, digest
from .project import EQUIPMENT_KINDS, KINDS, NAME_TABLES, OWN_TABLES, Project

FORMAT = 'fifa14-patch-studio'
VERSION = 1
MANIFEST = 'manifest.json'
FILES = 'files/'
MAX_MANIFEST = 256 * 1024 * 1024
MAX_FILE = 256 * 1024 * 1024
MAX_TOTAL = 256 * 1024 ** 3  # uncompressed bytes of an import (a whole game's package with stadiums passes 40 GB)

# binary columns of the entity tables: (table, column) -> the column that names the file
BLOB_COLUMNS = {'pictures': 'data', 'player_files': 'data', 'equipment_files': 'data', 'stadium_scene': 'data',
                'team_chants': 'data'}
EQUIPMENT_FILES = ('equipment_files', 'id')

# references held in the entity tables: table -> {column: kind}
TABLE_REFS = {
    'team_sources': {'template': 'team'},
    'team_rosters': {'player_id': 'player'},
    'team_stadiums': {'stadium_id': 'stadium'},
    'team_adboards': {'adboard_id': 'adboard'},
    'league_members': {'team_id': 'team'},
    'league_adboards': {'adboard_id': 'adboard'},
    'player_sources': {'template': 'player'},
    'stadium_sources': {'template': 'stadium', 'folder_stadium': 'stadium'},
}
# the fonts a kit's print points at (team_kits): (kind, key of the font, key of its color code)
KIT_FONT_REFS = (*((fontitems.NUMBER, font, color) for font, color in fontitems.NUMBER_KEYS),
                 (fontitems.NAME, fontitems.NAME_KEY, None))
FIELD_KIND_REFS = {'nation': 'country', 'nations': 'country', 'team': 'team', 'roster': 'player'}
CODE_REFS = {'shoetypecode': 'boot', 'gkglovetypecode': 'glove', 'balltype': 'ball'}
# what an entity takes along (the tree): kind -> [(child kind, how it is found)]
# a package's references to these, when the package leaves them out, stay on the game's of the same id (the
# game's stadium and equipment ids are the same in every patch of the game)
GAME_SHARED = ('stadium', 'ball', 'boot', 'glove')
TREE_ORDER = ('country', 'league', 'team', 'stadium', 'adboard', 'formation', 'ball', 'player', 'boot', 'glove', 'eyes', 'hair',
              'beard', *fontitems.KINDS)
PACKAGE_SOURCE, PROJECT_SOURCE = 'pkg:', 'prj:'
MAX_SOURCE = 512

# The parts of an entity an update may leave as the project has them (apply's `keep`), in the order the screen shows
# them: kind -> {group: (field groups of fields.SPECS, tables of project.OWN_TABLES, picture slots)}; a slot ending in
# '*' is every slot that starts with it. The kind's UPDATE_DEFAULT group also takes the names of NAME_TABLES, the
# hidden flag and whatever no group lists (a field, table or picture added later is never left without one).
UPDATE_GROUPS: dict[str, dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]]] = {
    'team': {
        'club': (('colors', 'club', 'equipment'), ('team_sources',), ()),
        'crest': (('crest',), (), ('crest',)),
        # the formation, the squad (its order, numbers and spots) and the captain / takers go together: a spot is one
        # of the formation's and a taker is one of the squad
        'lineup': (('lineup', 'takers'), ('team_rosters_set', 'team_rosters'), ()),
        'tactics': (('tactics',), (), ()),
        'kits': ((), ('team_kits',), ('kit*',)),
        'stadium': ((), ('team_stadiums',), ()),
        'adboard': ((), ('team_adboards',), ()),
        'crowd': ((), ('team_chants',), ('crowd_*',)),
    },
    'player': {
        'names': (('names',), (), ()),
        'data': (('info', 'career'), ('player_sources', 'player_suspects'), ()),
        'positions': (('positions',), (), ()),
        'ratings': (('pace', 'shooting', 'passing', 'dribbling', 'defending', 'physical', 'goalkeeping', 'style',
                     'traits'), (), ()),
        'look': (('look', 'body', 'accessories', 'face'), ('player_files',), ('photo',)),
        'animations': (('animations',), (), ()),
        'equipment': (('equipment',), (), ()),
    },
    'league': {
        'data': (('info', 'countries'), (), ()),
        'logo': ((), (), ('*',)),
        'teams': ((), ('league_members_set', 'league_members'), ()),
        'adboard': ((), ('league_adboards',), ()),
    },
}
UPDATE_DEFAULT = {'team': 'club', 'player': 'data', 'league': 'data'}


def package_source(patch_name) -> str | None:
    """The origin of a package's items: its patch name, the same however it was typed (case, accents, spaces);
    None without one (nothing tells two packages apart: they come in as new)."""
    if not isinstance(patch_name, str):
        return None
    text = unicodedata.normalize('NFKD', patch_name)
    text = ''.join(c for c in text if not unicodedata.combining(c))
    text = ' '.join(text.split()).casefold()
    return f'{PACKAGE_SOURCE}{text}'[:MAX_SOURCE] if text else None


def project_source(uid: str) -> str:
    return f'{PROJECT_SOURCE}{uid}'


def _origin(value) -> dict | None:
    """A record's `origin` as the manifest holds it, or None."""
    if not isinstance(value, dict):
        return None
    source, oid = value.get('source'), value.get('id')
    if not isinstance(source, str) or not source or len(source) > MAX_SOURCE or not _int(oid) or oid < 0:
        return None
    return {'source': source, 'id': oid}


class ShareError(ValueError):
    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}' if detail else code)
        self.code, self.detail = code, detail


@dataclass
class Bundle:
    """What a zip holds: records in order and where their binary values are."""
    records: list[dict]
    origin: str = 'own'  # own | package
    meta: dict = field(default_factory=dict)
    # file name -> bytes (records read from a package) or the path of the file on disk (a project's own, Writer)
    files: dict[str, bytes | str] = field(default_factory=dict)
    zip_path: str | None = None
    warnings: list[str] = field(default_factory=list)

    def key(self, r: dict) -> str:
        return f"{r['kind']}:{r['id']}"

    def by_key(self) -> dict[str, dict]:
        return {self.key(r): r for r in self.records}

    def __post_init__(self):
        self._zip: zipfile.ZipFile | None = None  # kept open by opened(): opening reads the whole index of the zip

    @contextlib.contextmanager
    def opened(self):
        """Keeps the zip open meanwhile (read_file of a big package is many times faster: opening a zip reads the
        entry of every file in it, tens of thousands in a package). Reading from several threads is safe."""
        if self._zip is not None or not self.zip_path:
            yield self
            return
        try:
            self._zip = zipfile.ZipFile(self.zip_path)
        except (zipfile.BadZipFile, OSError) as e:
            raise ShareError('not_a_zip', str(e)) from None
        try:
            yield self
        finally:
            self._zip.close()
            self._zip = None

    def read_file(self, name: str) -> bytes:
        if name in self.files:
            value = self.files[name]
            if isinstance(value, str):
                try:
                    with open(value, 'rb') as f:
                        return f.read()
                except OSError:
                    raise ShareError('missing_file', name) from None
            return value
        if not self.zip_path:
            raise ShareError('missing_file', name)
        if self._zip is not None:
            return self._read(self._zip, name)
        with zipfile.ZipFile(self.zip_path) as z:
            return self._read(z, name)

    def file_sizes(self) -> dict[str, int]:
        """Unpacked size of every file of the open zip (empty when none is open)."""
        if self._zip is None:
            return {}
        return {i.filename: i.file_size for i in self._zip.infolist()}

    @staticmethod
    def _read(z: zipfile.ZipFile, name: str) -> bytes:
        try:
            return z.read(name)
        except KeyError:
            raise ShareError('missing_file', name) from None


class Destination(Protocol):
    """The project and game an import goes into (the backend's; tests use a fake)."""

    def in_game(self, kind: str, oid: int) -> bool: ...  # one of the game's own entities
    def used(self, kind: str, oid: int) -> bool: ...  # the game's or created by the project
    def in_range(self, kind: str, oid: int) -> bool: ...  # an id the app gives to the entities it creates
    def allocate(self, kind: str, reserved: set[int]) -> int | None: ...
    def league_members(self, league_id: int) -> list[int]: ...  # the league's teams now
    def team_roster(self, team_id: int) -> list[dict]: ...  # the team's squad now: [{player, jersey, slot}]
    # optional: the created entity that came in from (source, id) before (None = none), and whether the user changed
    # it since (without them nothing is ever an update)
    # def match(self, kind: str, source: str, source_id: int) -> int | None: ...
    # def changed_since_import(self, kind: str, oid: int) -> bool: ...
    # optional: the entity as the project has it now (current_record); without it an update has no groups to keep
    # def current(self, kind: str, oid: int) -> dict: ...
    # optional: a package's stadium that is the game's own of its id, untouched (f14mod.stadium_copies.of_package): what
    # still differs, or None when it is not (without it every stadium of a package comes in as a new one)
    # def untouched(self, bundle: Bundle, rec: dict) -> list[str] | None: ...


# ---------------------------------------------------------------- export

def _rows(con, table: str, column: str, oid: int, kind: str | None = None) -> list[dict]:
    extra, args = (' AND kind = ?', (oid, kind)) if kind else ('', (oid,))
    return [dict(r) for r in con.execute(f'SELECT * FROM {table} WHERE {column} = ?{extra}', args)]


class Writer:
    """Collects records and their files, then writes the zip."""

    def __init__(self):
        self.records: list[dict] = []
        self.files: dict[str, str] = {}  # file name in the zip -> the project's file on disk (read when written)
        self._seen: set[str] = set()
        self.project_uid: str | None = None

    def _file(self, kind: str, oid: int, path: str) -> str:
        name = f'{FILES}{kind}-{oid}-{len(self.files) + 1}.bin'
        self.files[name] = path
        return name

    def add(self, project: Project, kind: str, oid: int, links: dict | None = None) -> dict | None:
        """Adds one entity of the project (everything it keeps of it); None when it is already in."""
        key = f'{kind}:{oid}'
        if key in self._seen:
            return None
        self._seen.add(key)
        created_at, updated_at = project.dates(kind, oid)
        rec = {'kind': kind, 'id': oid, 'created': project.is_created(kind, oid),
               'names': project.names(kind, oid), 'fields': project.fields(kind, oid),
               'hidden': oid in project.hidden(kind), 'dates': {'created_at': created_at, 'updated_at': updated_at},
               'pictures': {}, 'tables': {}, 'links': links or {}}
        shape = project.formation(rec['fields'].get('formation')) if kind == 'team' and isinstance(
            rec['fields'].get('formation'), int) else None
        if shape:  # a formation of the project goes inside the team (absorbed again where it comes in)
            rec['fields'] = {**rec['fields'], 'formation': shape['base'], 'formation_shape': shape}
        # where it comes from: where it came in from, else this project
        self.project_uid = self.project_uid or project.uid()
        came = project.origin(kind, oid)
        rec['origin'] = ({'source': came[0], 'id': came[1]} if came
                         else {'source': project_source(self.project_uid), 'id': oid})
        con = project.connect()
        try:
            for r in _rows(con, 'pictures', 'id', oid, kind):
                rec['pictures'][r['slot']] = self._file(kind, oid, project.file_path(r['file']))
            tables = list(OWN_TABLES.get(kind, ()))
            if kind in EQUIPMENT_KINDS:
                tables.append(EQUIPMENT_FILES)
            for table, column in tables:
                rows = _rows(con, table, column, oid, kind if table == 'equipment_files' else None)
                for r in rows:
                    r.pop(column, None)
                    if table == 'equipment_files':
                        r.pop('kind', None)
                    if table in BLOB_COLUMNS:  # the file goes into the zip; its path, size and digest stay here
                        rel = r.pop('file', None)
                        r.pop('size', None)
                        r.pop('digest', None)
                        if rel:
                            r[BLOB_COLUMNS[table]] = self._file(kind, oid, project.file_path(rel))
                if rows:
                    rec['tables'][table] = rows
        finally:
            con.close()
        self.records.append(rec)
        return rec

    def manifest(self, tool: dict | None = None) -> dict:
        out = {'format': FORMAT, 'format_version': VERSION, 'tool': tool or {},
               'created_at': datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),
               'items': self.records}
        if self.project_uid:
            out['project'] = {'uid': self.project_uid}
        return out

    def write(self, path: str, tool: dict | None = None, keep: set[str] | None = None, is_created=None) -> None:
        """The zip; `keep` = the keys (kind:id) to write (None = all). `is_created(kind, id)`: a reference to an
        entity the project created that does not go is dropped (in another project that id is someone else)."""
        records = [r for r in self.records if keep is None or f"{r['kind']}:{r['id']}" in keep]
        if is_created is not None:
            kept = {f"{r['kind']}:{r['id']}" for r in records}

            def fix(kind, oid):
                if not _int(oid) or f'{kind}:{oid}' in kept or not is_created(kind, oid):
                    return oid
                return None
            records = [json.loads(json.dumps(r)) for r in records]
            for r in records:
                _walk(r, fix)
        used = {name for r in records for name in _record_files(r)}
        manifest = {**self.manifest(tool), 'items': records}
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED) as z:
            z.writestr(MANIFEST, json.dumps(manifest, ensure_ascii=False, indent=1))
            for name in sorted(used):
                z.write(self.files[name], name)  # streamed from disk: a stadium's files are hundreds of MB


def _record_files(rec: dict) -> list[str]:
    out = list(rec.get('pictures', {}).values())
    for table, rows in rec.get('tables', {}).items():
        col = BLOB_COLUMNS.get(table)
        if col:
            out += [r[col] for r in rows if isinstance(r.get(col), str)]
    for part in (rec.get('generic') or {}).values():  # generic eyes / hair of the package (_generic)
        out += [n for n in (part.get('files') or {}).values() if isinstance(n, str)]
    out += [f['file'] for f in rec.get('kit_fonts') or [] if isinstance(f.get('file'), str)]  # (_kit_fonts)
    return out


# ---------------------------------------------------------------- references

def refs(rec: dict) -> list[tuple[str, int]]:
    """Every (kind, id) the record points to."""
    out = []
    _walk(rec, lambda kind, oid: out.append((kind, oid)) or oid)
    return [(k, int(i)) for k, i in out if isinstance(i, int) and not isinstance(i, bool)]


def _kit_font_refs(rows: list[dict]) -> list[tuple[str, int]]:
    """(kind, font) of the fonts a team's kits show (team_kits rows)."""
    out = []
    for r in rows:
        shown = json.loads(r['config']).get('print') if isinstance(r.get('config'), str) else None
        for kind, key, _ in KIT_FONT_REFS:
            if isinstance(shown, dict) and _int(shown.get(key)):
                out.append((kind, shown[key]))
    return out


def _walk(rec: dict, fix) -> None:
    """Calls fix(kind, id) on every reference of the record and stores what it returns (None = dropped)."""
    kind = rec['kind']
    specs = fieldspecs.BY_NAME.get(kind, {})
    values = rec.get('fields') or {}
    for name in list(values):
        value, spec = values[name], specs.get(name)
        target = CODE_REFS.get(name) if kind in ('player', 'team') else None
        if target is None and spec is not None:
            target = FIELD_KIND_REFS.get(spec.kind)
        if target is None or value is None:
            if name == 'face' and isinstance(value, dict) and value.get('source') == 'player':
                new = fix('player', value.get('player'))
                if new is None:
                    del values[name]
                else:
                    values[name] = {**value, 'player': new}
            continue
        if name in CODE_REFS and not value:  # code 0 = none
            continue
        if isinstance(value, list):
            kept = [n for n in (fix(target, v) for v in value) if n is not None]
            if kept:
                values[name] = kept
            else:
                del values[name]
        else:
            new = fix(target, value)
            if new is None:
                del values[name]
            else:
                values[name] = new
    for table, rows in (rec.get('tables') or {}).items():
        columns = TABLE_REFS.get(table, {})
        kept = []
        for r in rows:
            drop = False
            for column, target in columns.items():
                if r.get(column) is None:
                    continue
                new = fix(target, r[column])
                if new is None:
                    if table in ('team_rosters', 'league_members'):
                        drop = True  # the row is the link itself
                    elif table in ('team_stadiums', 'team_adboards', 'league_adboards'):
                        drop = True
                    else:
                        r[column] = None
                else:
                    r[column] = new
            if table == 'team_kits' and isinstance(r.get('config'), str):
                config = json.loads(r['config'])
                if config.get('source') == 'game' and config.get('team') is not None:
                    new = fix('team', config['team'])
                    if new is None:
                        drop = True
                    else:
                        config = {**config, 'team': new}
                        r['config'] = json.dumps(config, ensure_ascii=False)
                shown = config.get('print')
                if isinstance(shown, dict) and any(_int(shown.get(key)) for _, key, _ in KIT_FONT_REFS):
                    shown = dict(shown)
                    for target, key, color in KIT_FONT_REFS:
                        if _int(shown.get(key)):
                            new = fix(target, shown[key])
                            if new is None:  # the kit's own font again, in its own color
                                shown.pop(key)
                                shown.pop(color, None)
                            else:
                                shown[key] = new
                    r['config'] = json.dumps({**config, 'print': shown}, ensure_ascii=False)
            if not drop:
                kept.append(r)
        rec['tables'][table] = kept
    links = rec.get('links') or {}
    if 'leagues' in links:
        links['leagues'] = [n for n in (fix('league', v) for v in links['leagues']) if n is not None]
    if 'teams' in links:
        links['teams'] = [{**t, 'team': n} for t in links['teams'] if (n := fix('team', t['team'])) is not None]


def children(bundle: Bundle) -> dict[str, list[str]]:
    """The tree: key -> the keys of the zip it takes along (a league its teams and board, a team its stadium, ball,
    board and players, a player his boot and glove, a country its leagues)."""
    keys = bundle.by_key()
    out: dict[str, list[str]] = {k: [] for k in keys}

    def add(parent, kind, oid):
        k = f'{kind}:{oid}'
        if k in keys and k != parent and k not in out[parent]:
            out[parent].append(k)

    for k, r in keys.items():
        f, t = r.get('fields') or {}, r.get('tables') or {}
        if r['kind'] == 'league':
            for row in t.get('league_members', []):
                add(k, 'team', row['team_id'])
            for row in t.get('league_adboards', []):
                add(k, 'adboard', row['adboard_id'])
        elif r['kind'] == 'team':
            for row in t.get('team_stadiums', []):
                add(k, 'stadium', row['stadium_id'])
            if f.get('balltype'):
                add(k, 'ball', f['balltype'])
            for row in t.get('team_adboards', []):
                add(k, 'adboard', row['adboard_id'])
            for kind, font in _kit_font_refs(t.get('team_kits', [])):
                add(k, kind, font)
            for row in t.get('team_rosters', []):
                add(k, 'player', row['player_id'])
        elif r['kind'] == 'player':
            if f.get('shoetypecode'):
                add(k, 'boot', f['shoetypecode'])
            if f.get('gkglovetypecode'):
                add(k, 'glove', f['gkglovetypecode'])
        elif r['kind'] == 'country':
            # its own leagues and the ones added to it (the league's extra_countries)
            for other in bundle.records:
                of = other.get('fields') or {}
                if other['kind'] == 'league' and (of.get('countryid') == r['id']
                                                  or r['id'] in (of.get('extra_countries') or [])):
                    add(k, 'league', other['id'])
    # a team listed by a league of the zip through its links only (a package)
    for k, r in keys.items():
        if r['kind'] == 'team':
            for lid in (r.get('links') or {}).get('leagues', []):
                if f'league:{lid}' in out:
                    add(f'league:{lid}', 'team', r['id'])
        if r['kind'] == 'player':
            for t in (r.get('links') or {}).get('teams', []):
                if f"team:{t['team']}" in out:
                    add(f"team:{t['team']}", 'player', r['id'])
    return out


def roots(bundle: Bundle, tree: dict[str, list[str]]) -> list[str]:
    inside = {c for cs in tree.values() for c in cs}
    order = {kind: i for i, kind in enumerate(TREE_ORDER)}
    keys = [bundle.key(r) for r in bundle.records if bundle.key(r) not in inside]
    return sorted(keys, key=lambda k: order.get(k.split(':')[0], 99))


# ---------------------------------------------------------------- reading

def is_own(z: zipfile.ZipFile) -> bool:
    return MANIFEST in z.namelist()


def read(path: str, formations: dict[int, list[int]] | None = None) -> Bundle:
    """A zip of the app, or a package of the extractor (converted; formations: see package.convert); raises
    ShareError."""
    try:
        z = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as e:
        raise ShareError('not_a_zip', str(e)) from None
    with z:
        if sum(i.file_size for i in z.infolist()) > MAX_TOTAL:
            raise ShareError('zip_too_big')
        from . import package
        if package.is_package(z):
            bundle = package.convert(z, formations)
            bundle.zip_path = path
            return bundle
        if not is_own(z):
            raise ShareError('unknown_zip')
        info = z.getinfo(MANIFEST)
        if info.file_size > MAX_MANIFEST:
            raise ShareError('invalid_manifest', 'too big')
        try:
            manifest = json.loads(z.read(MANIFEST))
        except (ValueError, UnicodeDecodeError) as e:
            raise ShareError('invalid_manifest', str(e)) from None
        names = set(z.namelist())
    if not isinstance(manifest, dict) or manifest.get('format') != FORMAT:
        raise ShareError('unknown_zip')
    version = manifest.get('format_version')
    if not isinstance(version, int) or version < 1:
        raise ShareError('invalid_manifest', 'format_version')
    if version > VERSION:
        raise ShareError('zip_too_new', str(version))
    records, warnings = [], []
    seen = set()
    made_by = manifest.get('project') if isinstance(manifest.get('project'), dict) else {}
    uid = made_by.get('uid') if isinstance(made_by.get('uid'), str) and 0 < len(made_by['uid']) <= 64 else None
    for item in manifest.get('items') or []:
        rec = _checked(item)
        if rec is None:
            warnings.append('item_out_of_format')
            continue
        key = f"{rec['kind']}:{rec['id']}"
        if key in seen:
            continue
        seen.add(key)
        missing = [n for n in _record_files(rec) if n not in names]
        if missing:
            warnings.append(f'missing_file:{key}')
            _drop_files(rec, set(missing))
        if rec['origin'] is None and uid:  # an item of the project that made the zip
            rec['origin'] = {'source': project_source(uid), 'id': rec['id']}
        records.append(rec)
    return Bundle(records, 'own', {k: manifest.get(k) for k in ('tool', 'created_at')} | {'project_uid': uid},
                  zip_path=path, warnings=warnings)


def _drop_files(rec: dict, missing: set[str]) -> None:
    rec['pictures'] = {s: n for s, n in rec.get('pictures', {}).items() if n not in missing}
    for table, rows in rec.get('tables', {}).items():
        col = BLOB_COLUMNS.get(table)
        if col:
            rec['tables'][table] = [r for r in rows if r.get(col) not in missing]


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _checked(item) -> dict | None:
    """A record of the manifest with the shape apply() needs, or None."""
    if not isinstance(item, dict) or item.get('kind') not in KINDS or not _int(item.get('id')) or item['id'] < 0:
        return None
    names = item.get('names') or {}
    if not isinstance(names, dict) or not all(
            isinstance(v, dict) and all(isinstance(t, str) for t in v.values()) for v in names.values()):
        return None
    tables = item.get('tables') or {}
    allowed = {t for t, _ in OWN_TABLES.get(item['kind'], ())} | (
        {'equipment_files'} if item['kind'] in EQUIPMENT_KINDS else set())
    if not isinstance(tables, dict) or not all(
            t in allowed and isinstance(rows, list) and all(isinstance(r, dict) for r in rows)
            for t, rows in tables.items()):
        return None
    pictures = item.get('pictures') or {}
    if not isinstance(pictures, dict) or not all(isinstance(v, str) for v in pictures.values()):
        return None
    dates = item.get('dates') if isinstance(item.get('dates'), dict) else {}
    return {'kind': item['kind'], 'id': item['id'], 'created': bool(item.get('created')),
            'names': {k: dict(v) for k, v in names.items()} if item['kind'] in NAME_TABLES else {},
            'fields': dict(item.get('fields') or {}) if isinstance(item.get('fields'), dict) else {},
            'hidden': bool(item.get('hidden')),
            'dates': {k: dates.get(k) if _int(dates.get(k)) else None for k in ('created_at', 'updated_at')},
            'pictures': dict(pictures), 'tables': {t: [dict(r) for r in rows] for t, rows in tables.items()},
            'links': item.get('links') if isinstance(item.get('links'), dict) else {},
            'origin': _origin(item.get('origin'))}


# ---------------------------------------------------------------- the plan

def plan(bundle: Bundle, dest: Destination, progress=None) -> dict[str, dict]:
    """For every record: {'id': the id it gets, 'reason': None | 'taken' | 'range' | 'replaces' | 'updates',
    'default': picked at first, 'error': a record that cannot come in, 'game_has': a country of a package the game
    already has, or a stadium that is the game's own, untouched ('differs': what of it is not the game's, the
    stadium_copies.differences)}. 'updates': a created record whose origin came in before (Destination.match) takes the id of what came
    in then and replaces it; 'changed' = the user changed that entity since, 'alt' = {id, reason} it takes if it comes
    in as a new one instead (as_new), None when no id is left, 'groups' = the parts of a changed one that differ from
    the zip's (update_groups; Destination.current), the ones the user may keep as they are (apply's keep).
    progress(done, total): the records gone through (each is looked at in three passes)."""
    out: dict[str, dict] = {}
    total = 3 * len(bundle.records)
    seen = [0]

    def tick():
        seen[0] += 1
        if progress and seen[0] % 200 == 0:
            progress(seen[0], total)
    reserved: dict[str, set[int]] = {k: set() for k in KINDS}
    matched: dict[str, int] = {}  # key -> the entity of the project it updates
    match = getattr(dest, 'match', None)
    if match is not None:
        for r in bundle.records:
            origin = r.get('origin')
            if not r['created'] or not origin:
                continue
            found = match(r['kind'], origin['source'], origin['id'])
            if found is not None and found not in reserved[r['kind']]:
                matched[bundle.key(r)] = found
                reserved[r['kind']].add(found)
    untouched = _untouched(bundle, dest, matched)
    for r in bundle.records:  # first the ones that keep their id
        tick()
        key, kind, oid = bundle.key(r), r['kind'], r['id']
        if key in matched:
            continue
        default = True
        if bundle.origin == 'package' and kind == 'country' and dest.in_game(kind, oid):
            default = False  # the game has it: left out, whoever uses it keeps the game's
        if not r['created']:
            if not dest.in_game(kind, oid):
                out[key] = {'id': None, 'reason': None, 'default': False, 'error': 'not_in_game'}
            else:
                out[key] = {'id': oid, 'reason': 'replaces' if dest.used(kind, oid) and _changed(dest, kind, oid)
                            else None, 'default': default}
            continue
        if not dest.used(kind, oid) and dest.in_range(kind, oid) and oid not in reserved[kind]:
            out[key] = {'id': oid, 'reason': None, 'default': default}
            reserved[kind].add(oid)
    # a country of a package the game already has, or an untouched stadium of the game: left out at first (whoever uses
    # it keeps the game's), so it takes a new id only after everything else, and having none left is not an error (it
    # only cannot come in as a new one)
    def game_has(r):
        return bundle.key(r) in untouched or (
                bundle.origin == 'package' and r['kind'] == 'country' and dest.in_game('country', r['id'])
                and bundle.key(r) not in matched)  # brought in as a new country before: that one is updated
    for r in sorted(bundle.records, key=game_has):  # then the new ids
        tick()
        key, kind, oid = bundle.key(r), r['kind'], r['id']
        if key in out or key in matched:
            continue
        new = dest.allocate(kind, reserved[kind])
        if new is None:
            out[key] = ({'id': None, 'reason': None, 'default': False} if game_has(r)
                        else {'id': None, 'reason': None, 'default': False, 'error': 'limit'})
            continue
        reserved[kind].add(new)
        out[key] = {'id': new, 'reason': 'taken' if dest.used(kind, oid) else 'range', 'default': not game_has(r)}
    # last, the ids the updates would take as new items (reserved too: choosing one changes no other id)
    since = getattr(dest, 'changed_since_import', None)
    for r in bundle.records:
        tick()
        key, kind, oid = bundle.key(r), r['kind'], r['id']
        if key not in matched:
            continue
        if not dest.used(kind, oid) and dest.in_range(kind, oid) and oid not in reserved[kind]:
            alt = {'id': oid, 'reason': None}
        else:
            new = dest.allocate(kind, reserved[kind])
            alt = None if new is None else {'id': new, 'reason': 'taken' if dest.used(kind, oid) else 'range'}
        if alt is not None:
            reserved[kind].add(alt['id'])
        out[key] = {'id': matched[key], 'reason': 'updates', 'default': True,
                    'changed': bool(since(kind, matched[key])) if since else False, 'alt': alt, 'groups': []}
    for r in bundle.records:
        if game_has(r):
            out[bundle.key(r)]['game_has'] = True
            if bundle.key(r) in untouched:
                out[bundle.key(r)]['differs'] = untouched[bundle.key(r)]
    # what the user changed in an update since it came in. An entity whose parts were kept at its import
    # (Destination.imported_groups, remember_groups) is looked at when its parts are not the ones kept: an import that
    # left a part as the user had it (keep) also moved its dates. One without them: its dates (changed), and a league
    # anyway (an import before the parts were kept may have left its team lists as the user had them; few leagues).
    current = getattr(dest, 'current', None)
    imported = getattr(dest, 'imported_groups', None)
    updates = [r for r in bundle.records if out.get(bundle.key(r), {}).get('reason') == 'updates']
    if current is not None and updates:
        kept_before, now, looked = {}, {}, []
        for r in updates:
            key = bundle.key(r)
            if r['kind'] not in UPDATE_GROUPS:
                if out[key].get('changed'):  # updated whole: what the user did here wins, unless they tick it
                    out[key]['default'] = False
                continue
            kept_before[key] = imported(r['kind'], out[key]['id']) if imported else None
            if kept_before[key] is None:
                if out[key].get('changed') or r['kind'] == 'league':
                    looked.append(r)
                continue
            now[key] = current(r['kind'], out[key]['id'])
            mine = group_digests(r['kind'], now[key])
            if any(kept_before[key].get(g) != mine.get(g) for g in {*kept_before[key], *mine}):
                looked.append(r)
            else:
                out[key]['changed'] = False  # as it came in: a save that changed nothing loses nothing
        # as picked at first (a country the game already has stays the game's)
        fix = resolver(bundle, out, {k for k, v in out.items() if v.get('default') and v.get('id') is not None}, dest)
        with bundle.opened():
            for r in looked:
                key = bundle.key(r)
                mine = now.get(key) or current(r['kind'], out[key]['id'])
                groups = update_groups(bundle, r, mine, fix, kept_before[key])
                out[key]['groups'] = groups
                # changed = something of the user's would be lost: a part they changed (not a save that kept the same)
                out[key]['changed'] = any(g['edited'] for g in groups)
    if progress:
        progress(total, total)
    return out


def _untouched(bundle: Bundle, dest: Destination, matched: dict[str, int]) -> dict[str, list[str]]:
    """{key: what still differs} of the package's stadiums that are the game's own (Destination.untouched). One that
    came in before (`matched`) updates what came in then."""
    check = getattr(dest, 'untouched', None)
    if check is None or bundle.origin != 'package':
        return {}
    out = {}
    with bundle.opened():
        for r in bundle.records:
            key = bundle.key(r)
            if r['kind'] == 'stadium' and r['created'] and key not in matched and dest.in_game('stadium', r['id']):
                found = check(bundle, r)
                if found is not None:
                    out[key] = found
    return out


def as_new(ids: dict[str, dict], keys) -> dict[str, dict]:
    """The plan with these updates coming in as new items instead (their `alt` id); the rest as planned."""
    out = dict(ids)
    for key in keys:
        plan = ids.get(key) or {}
        if plan.get('reason') == 'updates' and plan.get('alt'):
            out[key] = {'id': plan['alt']['id'], 'reason': plan['alt']['reason'], 'default': True, 'as_new': True}
    return out


def _changed(dest, kind, oid) -> bool:
    check = getattr(dest, 'changed', None)
    return bool(check(kind, oid)) if check else False


# ---------------------------------------------------------------- the parts an update may leave as they are

def update_group(kind: str, what: str, name: str) -> str | None:
    """The UPDATE_GROUPS group of a field ('field', its name), table ('table') or picture slot ('picture') of an entity
    of this kind; None for a kind without groups (it is always updated whole)."""
    groups = UPDATE_GROUPS.get(kind)
    if not groups:
        return None
    if what == 'field':
        spec = fieldspecs.BY_NAME.get(kind, {}).get(name)
        found = next((g for g, (fs, _, _) in groups.items() if spec is not None and spec.group in fs), None)
    elif what == 'table':
        found = next((g for g, (_, ts, _) in groups.items() if name in ts), None)
    else:
        found = next((g for g, (_, _, ss) in groups.items()
                      if any(name == s or (s.endswith('*') and name.startswith(s[:-1])) for s in ss)), None)
    return found or UPDATE_DEFAULT[kind]


def kept_groups(kind: str, groups) -> set[str]:
    """The groups of `groups` this kind has (anything else is ignored)."""
    return set(groups or ()) & set(UPDATE_GROUPS.get(kind, {}))


def current_record(project: Project, kind: str, oid: int) -> dict:
    """The entity as the project has it now, in the shape of a record (Writer.add), its pictures and files by their
    digest instead of a file: what update_groups compares the zip's record with."""
    values = project.fields(kind, oid)
    shape = project.formation(values.get('formation')) if kind == 'team' and isinstance(
        values.get('formation'), int) else None
    if shape:  # as an export writes it
        values = {**values, 'formation': shape['base'], 'formation_shape': shape}
    rec = {'kind': kind, 'id': oid, 'created': project.is_created(kind, oid), 'names': project.names(kind, oid),
           'fields': values, 'hidden': oid in project.hidden(kind), 'pictures': {}, 'tables': {}}
    con = project.connect()
    try:
        for r in _rows(con, 'pictures', 'id', oid, kind):
            rec['pictures'][r['slot']] = r['digest']
        for table, column in OWN_TABLES.get(kind, ()):
            rows = _rows(con, table, column, oid)
            for r in rows:
                r.pop(column, None)
                if table in BLOB_COLUMNS:
                    r[BLOB_COLUMNS[table]] = r.get('digest')
            if rows:
                rec['tables'][table] = rows
    finally:
        con.close()
    return rec


_ROW_SKIP = ('file', 'size', 'digest', 'updated_at')  # where a file is kept and when: not what it is
_ROW_DEFAULTS = {'hidden': 0}


def _group_contents(kind: str, rec: dict) -> dict[str, str]:
    """{group: its content in the record, as comparable text}; pictures and files are digests (current_record, or
    update_groups for a zip's record). A group the record has nothing of is not in it."""
    out: dict[str, dict] = {}
    names = {k: {lang: text for lang, text in by.items() if isinstance(text, str) and text.strip()}
             for k, by in (rec.get('names') or {}).items() if isinstance(by, dict)}
    names = {k: by for k, by in names.items() if by}
    if names and kind in NAME_TABLES:
        out.setdefault(UPDATE_DEFAULT[kind], {})['names'] = names
    if rec.get('hidden'):
        out.setdefault(UPDATE_DEFAULT[kind], {})['hidden'] = True
    values = dict(rec.get('fields') or {})
    shape = values.pop('formation_shape', None)
    if isinstance(shape, dict):  # the drawing, whatever it is called here or there
        values['formation'] = {'base': shape.get('base'), 'columns': shape.get('columns')}
    for name, value in values.items():
        if value is not None:
            out.setdefault(update_group(kind, 'field', name), {}).setdefault('fields', {})[name] = value
    for slot, value in (rec.get('pictures') or {}).items():
        out.setdefault(update_group(kind, 'picture', slot), {}).setdefault('pictures', {})[slot] = value
    for table, rows in (rec.get('tables') or {}).items():
        if table.endswith('_set'):  # only says the list is the project's (a list of none is still a list)
            continue
        if table == 'player_suspects':  # a mark on values that are compared themselves
            continue
        kept = []
        for r in rows:
            row = {c: v for c, v in r.items()
                   if c not in _ROW_SKIP and v is not None and _ROW_DEFAULTS.get(c, object()) != v}
            kept.append(json.dumps(row, sort_keys=True, default=str))
        if kept:
            out.setdefault(update_group(kind, 'table', table), {}).setdefault('tables', {})[table] = sorted(kept)
    return {g: json.dumps(v, sort_keys=True, default=str) for g, v in out.items()}


def _with_original(rec: dict, original: dict) -> dict:
    """The record with the fields it does not have at their original value (Destination.current's 'original'): a
    save keeps only what differs from it, an import writes every value, and both mean the same."""
    values = {n: v for n, v in original.items() if v is not None and n != 'formation_shape'}
    values.update({n: v for n, v in (rec.get('fields') or {}).items() if v is not None})
    return {**rec, 'fields': values}


def _same_fonts(theirs: dict, current: dict) -> None:
    """The fonts a team's kits get from the zip's kit_fonts are only known when the import places them (_kit_fonts):
    the kits are compared with the project's fonts in their place."""
    mine = {r.get('kind'): r for r in (current.get('tables') or {}).get('team_kits') or []}
    rows = {r.get('kind'): r for r in (theirs.get('tables') or {}).get('team_kits') or [] if isinstance(r, dict)}
    for item in theirs.pop('kit_fonts', None) or []:
        row, have = rows.get(item.get('kind')), mine.get(item.get('kind'))
        if row is None or not isinstance(row.get('config'), str):
            continue
        try:
            config = json.loads(row['config'])
            shown = (json.loads(have['config']) if have and isinstance(have.get('config'), str) else {}).get('print') or {}
        except ValueError:
            continue
        key = item.get('key')
        keys = (key,) if key == fontitems.NAME_KEY else (key, dict(fontitems.NUMBER_KEYS).get(key))
        target = config.setdefault('print', {})
        for k in keys:
            if k is None:
                continue
            if k in shown:
                target[k] = shown[k]
            else:
                target.pop(k, None)
        row['config'] = json.dumps(config, ensure_ascii=False)


def _digest_text(text: str | None) -> str | None:
    return None if text is None else digest(text.encode('utf-8'))


def group_digests(kind: str, current: dict) -> dict[str, str]:
    """{group: digest} of the entity as the project has it (Destination.current, with its 'original'): what
    remember_groups keeps after an import and update_groups compares with on the next one."""
    contents = _group_contents(kind, _with_original(current, current.get('original') or {}))
    return {g: _digest_text(text) for g, text in contents.items()}


def remember_groups(project: Project, dest, records: list[tuple[int, dict]]) -> None:
    """Keeps the digests of the parts of each entity that came in with an origin (records: apply's (id, record)), so
    the next import tells the parts the user changed since. A part kept as it was (keep) keeps the digest it had: it
    is still the user's."""
    current = getattr(dest, 'current', None)
    if current is None:
        return
    entries = []
    for oid, rec in records:
        kind = rec['kind']
        if kind not in UPDATE_GROUPS:
            continue
        if not rec.get('origin'):  # a copy of its own: nothing to update it later
            entries.append((kind, oid, None))
            continue
        digests = group_digests(kind, current(kind, oid))
        kept = set(rec.get('keep') or ())
        if kept:
            before = project.imported_groups(kind, oid) or {}
            digests = {g: d for g, d in digests.items() if g not in kept}
            digests.update({g: d for g, d in before.items() if g in kept})
        entries.append((kind, oid, digests))
    project.set_imported_groups(entries)


def update_groups(bundle: Bundle, rec: dict, current: dict, fix, imported: dict[str, str] | None = None
                  ) -> list[dict]:
    """The groups of an update where the zip's record and the project's entity (current_record) differ, in the
    order of UPDATE_GROUPS: [{key, edited, outside?}]; edited = the user changed that part since it came in (its
    digest is not the one remember_groups kept; imported None = none kept: every part that differs); outside = how
    many players of the zip's squad are not in the project's (lineup), or teams of the zip's league are not in the
    project's (teams): left out of it when the group is kept.
    fix: the resolver of the import (the record's references as the project will have them)."""
    kind = rec['kind']
    if kind not in UPDATE_GROUPS:
        return []
    theirs = json.loads(json.dumps(rec))
    theirs.pop('generic', None)
    theirs.pop('fill', None)
    _walk(theirs, fix)
    _same_fonts(theirs, current)
    original = current.get('original') or {}
    current = _with_original(current, original)
    theirs = _with_original(theirs, original)
    theirs['pictures'] = {slot: digest(bundle.read_file(name)) for slot, name in (theirs.get('pictures') or {}).items()}
    for table, rows in (theirs.get('tables') or {}).items():
        col = BLOB_COLUMNS.get(table)
        if col:
            for r in rows:
                name, paint = r.get(col), r.pop('paint', None)
                if not isinstance(name, str):
                    r[col] = None
                    continue
                content = bundle.read_file(name)
                if table == 'player_files' and paint is not None:  # as _write keeps it
                    content = facefill.paint_hair(content, paint)
                r[col] = digest(content)
    mine, other = _group_contents(kind, current), _group_contents(kind, theirs)
    out = []
    for group in UPDATE_GROUPS[kind]:
        if mine.get(group) == other.get(group):
            continue
        item = {'key': group,
                'edited': imported is None or imported.get(group) != _digest_text(mine.get(group))}
        if (kind, group) in (('team', 'lineup'), ('league', 'teams')):
            table, column = ('team_rosters', 'player_id') if kind == 'team' else ('league_members', 'team_id')
            have = {r.get(column) for r in current['tables'].get(table, [])}
            item['outside'] = len({r.get(column) for r in theirs['tables'].get(table, [])} - have)
        out.append(item)
    return out


def resolver(bundle: Bundle, ids: dict[str, dict], chosen: set[str], dest: Destination | None = None):
    """fix(kind, id) for _walk: the id a reference takes in the project (None = dropped)."""
    keys = bundle.by_key()

    def in_game(kind, oid):
        return dest is not None and dest.in_game(kind, oid)

    def fix(kind, oid):
        if not _int(oid):
            return oid
        key = f'{kind}:{oid}'
        rec = keys.get(key)
        if rec is None:  # not in the zip: the game's (a package's ids are another database's)
            if bundle.origin != 'package':
                return oid
            return oid if kind in GAME_SHARED and in_game(kind, oid) else None
        plan = ids.get(key, {})
        if key in chosen and plan.get('id') is not None:
            return plan['id']
        if plan.get('reason') == 'updates' and plan.get('id') is not None and not plan.get('as_new'):
            return plan['id']  # left out of this import, but already in the project from an earlier one: that one
        if not rec['created']:
            return oid if ids.get(key, {}).get('error') is None else None  # the game's entity, unchanged here
        if bundle.origin == 'package' and kind in ('country', *GAME_SHARED) and in_game(kind, oid):
            return oid  # left out: the game's under the same id
        return None
    return fix


# ---------------------------------------------------------------- apply

APPLY_STEPS = ('prepare', 'write', 'links', 'save')  # the steps apply() reports, in order


class ImportCancelled(ShareError):
    def __init__(self):
        super().__init__('import_cancelled')


def label(rec: dict) -> str | None:
    """The name an import shows while it writes the record (any language), or None."""
    names, fields = rec.get('names') or {}, rec.get('fields') or {}

    def text(key):
        by = names.get(key) or {}
        found = next((t.strip() for t in by.values() if isinstance(t, str) and t.strip()), None)
        value = fields.get(f'name.{key}') if found is None else found  # players and equipment keep them as fields
        return value.strip() if isinstance(value, str) and value.strip() else None
    if rec.get('kind') == 'player':
        return text('common') or ' '.join(t for t in (text('first'), text('last')) if t) or None
    named = fields.get('name')
    if isinstance(named, str) and named.strip():
        return named.strip()
    return next((t for t in (text(k) for k in ('full', 'name', 'short', *names)) if t), None)


def _prefetched(bundle: Bundle, records: list, workers: int, budget: int):
    """((id, record), {file: bytes}) in order, the files read (and unpacked) ahead by `workers` threads while the
    caller writes; about `budget` bytes waiting at most (a package may hold tens of GB)."""
    def load(rec):
        return {n: bundle.read_file(n) for n in dict.fromkeys(_record_files(rec))}
    if workers <= 1:
        for item in records:
            yield item, load(item[1])
        return
    sizes = bundle.file_sizes()
    pending: deque = deque()
    waiting = 0
    it = iter(records)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        try:
            while True:
                while len(pending) < workers * 4 and (not pending or waiting < budget):
                    item = next(it, None)
                    if item is None:
                        break
                    size = sum(sizes.get(n, 0) for n in _record_files(item[1]))
                    pending.append((item, size, pool.submit(load, item[1])))
                    waiting += size
                if not pending:
                    return
                item, size, future = pending.popleft()
                waiting -= size
                yield item, future.result()
        finally:
            for _, _, future in pending:
                future.cancel()


def _fill(rec: dict, wanted: bool, game: dict[str, set[int]] | None) -> None:
    """A face of a package that lacks its eyes, hair or hair seen from afar (rec['fill'], package.fill): completed
    as the source game
    shows it when the user wants. With the generic files the package brings: they become the player's own (the hair
    painted with his hair color, as facefill does); without them: the game's generic part of the same code (the
    face's `fill`), when the game has it. Not wanted: the face goes as the package has it."""
    fill = rec.pop('fill', None)
    if not wanted or not fill or rec.get('kind') != 'player':
        return
    face = rec.get('fields', {}).get('face')
    if not isinstance(face, dict) or face.get('source') != 'pack':
        return
    rows = rec.setdefault('tables', {}).setdefault('player_files', [])
    codes = {}
    for key in facefill.GROUPS:
        part = fill.get(key)
        if not part:
            continue
        files = part.get('files') or {}
        if files:
            for kind in facefill.GROUPS[key]:
                rows[:] = [r for r in rows if r.get('name') != kind]
            for kind, name in files.items():
                row = {'name': kind, 'data': name}
                if kind == 'hair_textures':
                    row['paint'] = facefill.hair_rgb(part.get('hair_color'))
                rows.append(row)
        elif part.get('code') in (game or {}).get(key, ()):
            codes[key] = part['code']
    if codes:
        face['fill'] = {**(face.get('fill') or {}), **codes}


class GenericParts:
    """What an import does with the generic parts (eyes / hair) its players bring (package.generic), for the import
    (apply) and for its preview (generic_preview), so both always agree: the game's when the part looks the same as
    the game's of that code, else the project's same one, else a code of its own (genericparts.resolve).
    Read once per import: the project's parts (`kept`, updated as parts come in) and, per file of the package, its
    bytes and digest (a package has thousands of players sharing a few parts: each is read and compared once)."""

    def __init__(self, kept: dict[str, dict[int, str]], game_files, game: dict[str, set[int]]):
        self.kept = {p: dict(v) for p, v in kept.items()}
        self.game_files, self.game = game_files, game
        self._memo: dict[tuple, dict] = {}

    def _part(self, part: str, code: int, names: dict, read) -> dict:
        key = (part, code, tuple(sorted(names.items())))
        found = self._memo.get(key)
        if found is None:
            data = {k: read(n) for k, n in names.items()}
            data = {k: v for k, v in data.items() if v}
            whole = genericparts.whole(part, data)
            # the game's code: the game's file, unless the package's eyes look different (a patch that redrew them)
            same = not whole or genericparts.same_as_game(self.game_files, part, code, data)
            found = self._memo[key] = {'data': data, 'whole': whole, 'same': same,
                                       'mark': genericparts.digest(part, data) if whole else None}
        return found

    def outcome(self, part: str, item, values: dict, read) -> dict | None:
        """{'how', 'code', 'to', 'data', 'mark'} of one part a player brings (rec['generic'][part]): how = 'game' (the
        game's own of that code), 'same' (one the project keeps: code `to`), 'new' (kept in the project under `to`:
        call taken() once it is) or 'full' (no code left: the game's closest, `to`); None = nothing to do (no files,
        or not the player's code)."""
        field = genericparts.FIELD[part]
        if not isinstance(item, dict) or not isinstance(item.get('code'), int) or values.get(field) != item['code']:
            return None
        code = item['code']
        names = {k: n for k, n in (item.get('files') or {}).items() if isinstance(n, str)}
        got = self._part(part, code, names, read)
        if code in self.game[part] and got['same']:
            return {'how': 'game', 'code': code, 'to': code, **got}
        if not got['whole']:
            return None
        how, new = genericparts.resolve(part, code, got['data'], self.game[part], self.kept.get(part, {}),
                                        game_same=got['same'], mark=got['mark'])
        if how == 'full':
            new = genericparts.nearest(self.game_files, part, got['data'], self.game[part])
            if new is None:
                return None
        return {'how': how, 'code': code, 'to': new, **got}

    def taken(self, part: str, code: int, mark: str) -> None:
        """A part kept in the project under `code` (the next player's same part finds it)."""
        self.kept.setdefault(part, {})[code] = mark


# What a player or a team brings along and the user may leave out (the generic eyes and hair, the kit fonts): not
# records of the bundle, but picked like them. choices = {PART_KEY: {'kind', 'id' (the code it would get), 'marks'
# ((kind, digest) of what it is made of: the same whatever else comes in), 'refs' (who brings it)}}, as the previews
# fill it; apply() leaves out the ones that are not in `chosen`.
PART_KEY = 'part:{}:{}'


CHANT = 'chant'  # PART_KEY kind of a team's crowd chant (f14mod.chants): it comes in only with its team


def chant_preview(bundle: Bundle, choices: dict[str, dict] | None = None) -> dict[str, list[dict]]:
    """{team's record key: its crowd chants}, each {'part': 'chant', 'key' (PART_KEY, in `choices`), 'id', 'name',
    'code' (the sample id), 'groups'}: picked like the items, left out they stay out of the project."""
    choices = {} if choices is None else choices
    out: dict[str, list[dict]] = {}
    for rec in bundle.records:
        if rec.get('kind') != 'team':
            continue
        owner = bundle.key(rec)
        for row in (rec.get('tables') or {}).get('team_chants') or []:
            cid = row.get('chant_id')
            if not isinstance(cid, str):
                continue
            key = PART_KEY.format(CHANT, f'{owner}/{cid}')
            choices[key] = {'kind': CHANT, 'id': -1, 'marks': set(), 'refs': [(owner, cid)]}
            try:
                meta = json.loads(row.get('meta') or '{}')
            except ValueError:
                meta = {}
            uses = meta.get('uses') if isinstance(meta, dict) and isinstance(meta.get('uses'), list) else []
            groups = list(dict.fromkeys(u['group'] for u in uses if isinstance(u, dict) and isinstance(u.get('group'), str)))
            out.setdefault(owner, []).append({'part': CHANT, 'key': key, 'id': cid, 'name': row.get('name'),
                                              'code': row.get('sample_id'), 'groups': groups})
    return out


def _instead(state: GenericParts, part: str, got: dict, defaults: dict[str, int] | None) -> int | None:
    """The game's code in the place of a part left out: the kind's default (`defaults`), else the closest one."""
    code = (defaults or {}).get(part)
    return code if code is not None else genericparts.nearest(state.game_files, part, got['data'], state.game[part])


def generic_preview(bundle: Bundle, kept: dict[str, dict[int, str]], game_files, game: dict[str, set[int]],
                    parts=('eyes',), progress=None, choices: dict[str, dict] | None = None,
                    defaults: dict[str, int] | None = None) -> dict[str, list[dict]]:
    """{record key: [{'part', 'how', 'code', 'to', 'key', 'instead'}]}: what the import will do with the generic parts
    of each player (GenericParts), in the order the import goes. kept = Project.generic_kept(). progress(done, total):
    the players gone through. key = the part's own in `choices` (PART_KEY; None = the game's), instead = the
    game's code the player gets when the part is left out (_instead)."""
    state = GenericParts(kept, game_files, game)
    choices = {} if choices is None else choices
    instead: dict[str, int | None] = {}
    out: dict[str, list[dict]] = {}

    def read(name):
        try:
            return bundle.read_file(name)
        except ShareError:  # a file the package lacks: the part is left as the package has it
            return None
    players = [r for r in bundle.records if r.get('kind') == 'player' and isinstance(r.get('generic'), dict)]
    with bundle.opened():
        for i, rec in enumerate(players):
            if progress and i % 50 == 0:
                progress(i, len(players))
            for part in parts:
                got = state.outcome(part, rec['generic'].get(part), rec.get('fields') or {}, read)
                if got is None:
                    continue
                if got['how'] == 'new':
                    state.taken(part, got['to'], got['mark'])
                key = None
                if got['how'] in ('new', 'same'):  # the project's (from now on, or already): may be left out
                    key = PART_KEY.format(part, got['to'])
                    if key not in choices:
                        choices[key] = {'kind': part, 'id': got['to'], 'marks': set(), 'refs': []}
                        instead[key] = _instead(state, part, got, defaults)
                    choices[key]['marks'].add((part, got['mark']))
                    choices[key]['refs'].append((bundle.key(rec), part))
                out.setdefault(bundle.key(rec), []).append(
                    {'part': part, 'how': got['how'], 'code': got['code'], 'to': got['to'], 'key': key,
                     'instead': instead.get(key)})
    if progress:
        progress(len(players), len(players))
    return out


def _generic(con: sqlite3.Connection, project: Project, rec: dict, read, state: 'GenericParts | None',
             notes: list | None, oid: int, leave_out=frozenset(), defaults: dict[str, int] | None = None) -> None:
    """The generic eyes / hair of a player with a generic head that the package brings (rec['generic'],
    package.generic): the game's when it looks the same, else the project's same one, else kept in the project
    under a code of its own (GenericParts), the player's code rewritten to it. notes gets every code that changed.
    leave_out: the parts ((part, mark)) the user left out, the player gets the game's (_instead)."""
    given = rec.pop('generic', None)
    if not given or rec.get('kind') != 'player' or state is None:
        return
    values = rec.setdefault('fields', {})
    for part in genericparts.FIELD:
        got = state.outcome(part, given.get(part), values, read)
        if got is None or got['how'] == 'game':
            continue
        how, code, new = got['how'], got['code'], got['to']
        if (part, got['mark']) in leave_out:
            new = _instead(state, part, got, defaults)
            if new is not None:
                values[genericparts.FIELD[part]] = new
            continue
        if how == 'new':
            project.keep_generic(con, part, new, got['data'], got['mark'])
            state.taken(part, new, got['mark'])
        elif how == 'same':  # the project's same part: what it lacked and the package brings (the hair seen from afar)
            project.complete_generic(con, part, new, got['data'])
        values[genericparts.FIELD[part]] = new
        if notes is not None and (new != code or how == 'full'):
            notes.append({'part': part, 'from': code, 'to': new, 'how': how, 'player': oid, 'name': label(rec)})


NO_SOURCE = 'package'  # a package that does not say which patch it comes from


def _kit_fonts(rec: dict, read, fonts: 'fontitems.Incoming | None', source: str) -> None:
    """The fonts of a team's kits that the package brings (rec['kit_fonts'], package._Converter.kit_fonts): the game's
    when they look the same, else kept in the project as fonts of their own (fontitems.Incoming), else the game's
    closest color; written into each kit's print (font and color code)."""
    given = rec.pop('kit_fonts', None)
    if not given or rec.get('kind') != 'team' or fonts is None:
        return
    rows = {r.get('kind'): r for r in (rec.get('tables') or {}).get('team_kits') or [] if isinstance(r, dict)}
    for item in given:
        row, key = rows.get(item.get('kind')), item.get('key')
        if row is None:
            continue
        data = read(item['file']) if isinstance(item.get('file'), str) else None
        found = _place_font(rec, item, data, fonts, source)
        if found is None:
            continue
        config = json.loads(row['config'])
        shown = config.setdefault('print', {})
        if key == fontitems.NAME_KEY:
            shown[key] = found[0]
        else:
            shown[key], shown[dict(fontitems.NUMBER_KEYS)[key]] = found
        row['config'] = json.dumps(config, ensure_ascii=False)


def _place_font(rec: dict, item: dict, data: bytes | None, fonts: 'fontitems.Incoming', source: str
                ) -> tuple[int, int | None] | None:
    """(font, color code) a kit gets for a font of a team's rec['kit_fonts'] (a name font: no color); None = it keeps
    the one it has."""
    mark = f"{source}#{item.get('group')}"
    title = label(rec) if item.get('of_team') else item.get('name')
    if item.get('key') == fontitems.NAME_KEY:
        font = fonts.name(item.get('font'), data, mark, title)
        return None if font is None else (font, None)
    if not title and isinstance(item.get('font'), int):  # its id there: the game has no names for them
        title = f"{'' if source == NO_SOURCE else source} {item['font']}".strip()
    return fonts.number(item.get('font'), item.get('color'), data, mark, item.get('ink'), title)


def _font_source(bundle: Bundle) -> str:
    return str((bundle.meta or {}).get('patch_name') or bundle.origin or NO_SOURCE)


FONT_OUTCOMES = ('game', 'same', 'closest', 'color', 'new')  # font_preview: the last one that happens tells


def font_preview(bundle: Bundle, con: sqlite3.Connection, game_files, progress=None,
                 choices: dict[str, dict] | None = None, defaults: dict[str, int] | None = None
                 ) -> dict[str, list[dict]]:
    """{team's record key: its fonts}: what the import will do with the kit fonts of each team (_kit_fonts), in the
    order the import goes; nothing is written (con = the project, only read). One per font of the project or the game
    the team ends up with: {'part' (fontitems.KINDS), 'how', 'code' (its id in the package, None = made for a team),
    'to', 'name', 'uses' ('shirt', 'shorts'), 'colors' ([r, g, b] each number or name shows), 'file' (a file of it)}.
    how: 'game' = the game's (it looks the same), 'same' = one the project keeps, 'closest' = the package has no file,
    the game's closest, 'color' = new colors of a font the project keeps, 'new' = a new item.
    'key' = the font's own in `choices` (PART_KEY; None = the game's). When it is left out: 'instead' = the
    game's fonts the kits get, 'swaps' = for each of 'colors' {'to' ([r, g, b]), 'off' (the eye sees another color)}
    (a number font; the color of a name stays)."""
    fonts = fontitems.Incoming(con, None, game_files)
    choices = {} if choices is None else choices
    swaps: dict[tuple, dict] = {}

    def swap(color) -> dict:
        near = fontitems.closest(color, fonts.game_inks())
        if near is None:
            return {'to': None, 'off': False, 'font': None}
        return {'to': list(fonts.game_inks()[near[0]]), 'off': near[1] >= fontitems.COLOR_OFF, 'font': near[0][0]}
    source = _font_source(bundle)
    teams = [r for r in bundle.records if r.get('kind') == 'team' and r.get('kit_fonts')]
    out: dict[str, list[dict]] = {}
    with bundle.opened():
        for i, rec in enumerate(teams):
            if progress:
                progress(i, len(teams), label(rec))
            kits = {r.get('kind'): r for r in (rec.get('tables') or {}).get('team_kits') or [] if isinstance(r, dict)}
            rows: dict[tuple[str, int], dict] = {}
            for n, item in enumerate(rec['kit_fonts']):
                if item.get('kind') not in kits:
                    continue
                file = item['file'] if isinstance(item.get('file'), str) else None
                try:
                    data = bundle.read_file(file) if file else None
                except ShareError:
                    data = file = None
                before = len(fonts.kept)
                found = _place_font(rec, item, data, fonts, source)
                if found is None:
                    continue
                name = item.get('key') == fontitems.NAME_KEY
                part, to = fontitems.NAME if name else fontitems.NUMBER, found[0]
                if to in fonts.added[part]:
                    how = 'new'
                elif len(fonts.kept) > before:
                    how = 'color'
                elif to not in fonts.game[part]:
                    how = 'same'
                else:
                    how = 'game' if data or found == (item.get('font'), None if name else item.get('color')) \
                        else 'closest'
                row = rows.setdefault((part, to), {'part': part, 'how': how, 'code': item.get('font'), 'to': to,
                                                   'name': item.get('name'), 'uses': [], 'colors': [], 'file': file,
                                                   'key': None, 'instead': [], 'swaps': []})
                if data and to not in fonts.game[part]:  # the project's (from now on, or already): may be left out
                    row['key'] = key = PART_KEY.format(part, to)
                    choice = choices.setdefault(key, {'kind': part, 'id': to, 'marks': set(), 'refs': []})
                    choice['marks'].add((part, digest(fontitems.plain(data))))
                    choice['refs'].append((bundle.key(rec), n))
                row['how'] = max(row['how'], how, key=FONT_OUTCOMES.index)
                use = 'shorts' if item['key'].startswith('shorts') else 'shirt'
                if use not in row['uses']:
                    row['uses'].append(use)
                color = (json.loads(kits[item['kind']]['config']).get('print') or {}).get('name_color') if name \
                    else item.get('ink')
                if color and color not in row['colors']:
                    row['colors'].append(color)
                    if not name:
                        if tuple(color) not in swaps:
                            swaps[tuple(color)] = swap(color)
                        row['swaps'].append(swaps[tuple(color)])
            for row in rows.values():
                given = [(defaults or {}).get(fontitems.NAME)] if row['part'] == fontitems.NAME \
                    else [s['font'] for s in row['swaps']]
                row['instead'] = sorted({f for f in given if f is not None})
            if rows:
                out[bundle.key(rec)] = sorted(rows.values(), key=lambda r: fontitems.KINDS.index(r['part']))
    if progress:
        progress(len(teams), len(teams), None)
    return out


def _parts_alone(con: sqlite3.Connection, project: Project, bundle: Bundle, choices: dict[str, dict], chosen: set[str],
                 state: GenericParts, fonts: 'fontitems.Incoming', source: str) -> dict[str, set[int]]:
    """The chosen parts (choices) that somebody who does not come in brings: they come in on their own. {'eyes' /
    'hair': codes made} (the fonts' are in fonts.added)."""
    made: dict[str, set[int]] = {}
    records = bundle.by_key()
    seen = set()
    for key, choice in choices.items():
        if key not in chosen:
            continue
        for owner, ref in choice['refs']:
            if owner in chosen:
                continue
            rec = records[owner]
            if choice['kind'] == CHANT:  # a chant comes in only with its team
                continue
            if choice['kind'] in fontitems.KINDS:
                item = rec['kit_fonts'][ref]
                if item['file'] not in seen:
                    seen.add(item['file'])
                    _place_font(rec, item, bundle.read_file(item['file']), fonts, source)
            elif key not in seen:  # every player who has it brings the same files
                seen.add(key)
                got = state.outcome(ref, rec['generic'][ref], rec.get('fields') or {}, bundle.read_file)
                if got is not None and got['how'] == 'new':
                    project.keep_generic(con, ref, got['to'], got['data'], got['mark'])
                    state.taken(ref, got['to'], got['mark'])
                    made.setdefault(ref, set()).add(got['to'])
    return made


def apply(project: Project, bundle: Bundle, ids: dict[str, dict], chosen: set[str], dest: Destination,
          progress=None, cancel: threading.Event | None = None, workers: int = 1,
          memory_budget: int = 512 * 2 ** 20, fill_missing: bool = False,
          generic: dict[str, set[int]] | None = None, game_files=None, notes: list | None = None,
          choices: dict[str, dict] | None = None, defaults: dict[str, int] | None = None,
          keep: dict[str, set[str]] | None = None) -> dict:
    """Writes the chosen records into the project, in one transaction; {kind: [ids]} of what came in.
    progress(step, done, total, item): step of APPLY_STEPS, item = {'kind', 'name', 'id'} of the record being
    written. cancel: set it to stop (ImportCancelled; the transaction is rolled back, nothing changes). workers:
    threads that read the files of the next records ahead (unpacking the zip entries is the slow part).
    fill_missing: complete the faces of a package that lack their eyes or hair (_fill; generic = the codes of the
    game's generic eyes and hair, {'eyes': {...}, 'hair': {...}}). game_files: the game's files, to keep the generic
    eyes / hair and the kit fonts of a package the game lacks (_generic, _kit_fonts; None = not kept); notes gets the
    generic parts' codes that changed. choices: the parts the user could leave out (PART_KEY, as the previews gave
    them): the ones not in `chosen` stay out and who had them gets the game's (defaults = {kind: the game's code}, else
    the closest one); a chosen one comes in even when nobody who has it does. keep: {record key: UPDATE_GROUPS groups}
    of the updates (reason 'updates', not as_new) whose groups stay as the project has them; the rest of the entity
    is updated."""
    def report(step, done=0, total=0, item=None):
        if progress:
            progress(step, done, total, item)

    def check():
        if cancel is not None and cancel.is_set():
            raise ImportCancelled()

    fix = resolver(bundle, ids, chosen, dest)
    own_codes = {p: genericparts.game_codes(game_files, p) for p in genericparts.FIELD} if game_files else {}
    font_source = _font_source(bundle)
    picked = [r for r in bundle.records
              if bundle.key(r) in chosen and ids.get(bundle.key(r), {}).get('id') is not None]
    records = []
    for i, r in enumerate(picked):
        if i % 200 == 0:
            report('prepare', i, len(picked))
            check()
        rec = json.loads(json.dumps(r))  # a copy: the bundle stays as read
        plan = ids[bundle.key(r)]
        if plan.get('as_new'):
            rec['origin'] = None  # a copy of its own: the next import from that origin updates the other one
        kept = kept_groups(r['kind'], (keep or {}).get(bundle.key(r))) if plan.get('reason') == 'updates' else set()
        if kept:
            _leave_out(rec, kept)
            rec['keep'] = sorted(kept)
        _fill(rec, fill_missing, generic)
        _walk(rec, fix)
        if plan.get('reason') == 'updates':
            # already in the project: the leagues and squads it is in are theirs (their lists), not the zip's links
            rec.pop('links', None)
        records.append((plan['id'], rec))
    done: dict[str, list[int]] = {}
    imported = {(rec['kind'], new) for new, rec in records}
    # the lists the links join, read before writing: the destination reads them through a connection of its own,
    # which a long write transaction locks out ("database is locked")
    members: dict[int, list[int]] = {}
    rosters: dict[int, list[dict]] = {}
    for _, rec in records:
        links = rec.get('links') or {}
        if rec['kind'] == 'team':
            for lid in links.get('leagues', []):
                if ('league', lid) not in imported and lid not in members:
                    members[lid] = dest.league_members(lid)
            for lid in links.get('game_leagues', []):
                if dest.in_game('league', lid) and lid not in members:
                    members[lid] = dest.league_members(lid)
        if rec['kind'] == 'player':
            for t in links.get('teams', []):
                if ('team', t['team']) not in imported and t['team'] not in rosters:
                    rosters[t['team']] = dest.team_roster(t['team'])
    con = project.connect()
    columns: dict[str, list[str]] = {}
    try:
        con.execute('BEGIN')
        # the project's generic parts read once (each import compares many players' parts with them)
        leave_out = {m for k, c in (choices or {}).items() if k not in chosen for m in c['marks']}
        # the crowd chants left out: {(team's record key, chant id)}
        no_chants = {ref for k, c in (choices or {}).items() if c['kind'] == CHANT and k not in chosen for ref in c['refs']}
        generic_state = GenericParts(project.generic_kept(con), game_files, own_codes) if game_files else None
        fonts = fontitems.Incoming(con, project, game_files, leave_out, (defaults or {}).get(fontitems.NAME)) \
            if game_files else None
        with bundle.opened():
            report('write', 0, len(records))
            for i, ((new, rec), data) in enumerate(_prefetched(bundle, records, workers, memory_budget)):
                check()
                report('write', i, len(records), {'kind': rec['kind'], 'name': label(rec), 'id': new})
                read = (lambda n, d=data: d[n] if d is not None and n in d else bundle.read_file(n))
                _generic(con, project, rec, read, generic_state, notes, new, leave_out, defaults)
                _kit_fonts(rec, read, fonts, font_source)
                _write(con, bundle, rec, new, data, columns, project.files, no_chants)
                done.setdefault(rec['kind'], []).append(new)
            if fonts is not None:
                alone = _parts_alone(con, project, bundle, choices or {}, chosen, generic_state, fonts, font_source)
                for kind, made in alone.items():
                    done[kind] = sorted({*done.get(kind, []), *made})
                # the fonts the kits brought are items of their own
                for kind, made in fonts.added.items():
                    if made:
                        done[kind] = sorted({*done.get(kind, []), *made})
            report('write', len(records), len(records))
        # links on the parent's side when the parent did not come in
        for i, (new, rec) in enumerate(records):
            if i % 200 == 0:
                report('links', i, len(records))
                check()
            links = rec.get('links') or {}
            if rec['kind'] == 'team':
                for lid in links.get('leagues', []):
                    if ('league', lid) not in imported:
                        _join_league(con, members[lid], lid, new)
                for lid in links.get('game_leagues', []):  # a package's national team: the game's league of them
                    if dest.in_game('league', lid):
                        _join_league(con, members[lid], lid, new)
            if rec['kind'] == 'player':
                for t in links.get('teams', []):
                    if ('team', t['team']) not in imported:
                        _join_team(con, rosters[t['team']], t, new)
        check()
        report('save')
        if done.get('player'):
            project.store_overalls(con, done['player'])
        con.commit()
        project.absorb_formation_shapes()  # a formation a team brought becomes one of the project's
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
        # the files of the entities it replaced, and of a cancelled import, are not used any more (a file a screen is
        # saving right now was just written or touched by its put: younger than min_age, it stays)
        try:
            project.prune_files(min_age=30)
        except OSError:
            pass
    remember_groups(project, dest, records)  # the parts as they came in: the next import tells what the user changed
    return done


def _write(con: sqlite3.Connection, bundle: Bundle, rec: dict, oid: int, data: dict[str, bytes] | None = None,
           columns: dict[str, list[str]] | None = None, store: FileStore | None = None,
           no_chants: set[tuple[str, str]] = frozenset()) -> None:
    """data: the record's files already read (the rest is read here); columns: a cache of the tables' columns;
    store: the project's files (where the record's files are kept); no_chants: the crowd chants left out ((record
    key, chant id), chant_preview)."""
    def read(name):
        return data[name] if data is not None and name in data else bundle.read_file(name)

    def folder(table):
        if table == 'player_files':
            return FACES, '.rx3'
        if table == 'equipment_files':
            return EQUIPMENT_FOLDERS[kind], EQUIPMENT_EXT.get(kind, '.rx3')
        if table == 'team_chants':
            return CHANTS, '.sps'
        return STADIUMS, None

    def known(table):
        if columns is not None and table in columns:
            return columns[table]
        found = [c[1] for c in con.execute(f'PRAGMA table_info({table})')]
        if columns is not None:
            columns[table] = found
        return found
    kind = rec['kind']
    kept = set(rec.get('keep') or ())
    # an update keeps the date the entity was first created in this project
    before = con.execute('SELECT COALESCE(d.created_at, c.created_at) FROM created c LEFT JOIN dates d '
                         'ON d.kind = c.kind AND d.id = c.id WHERE c.kind = ? AND c.id = ?', (kind, oid)).fetchone()
    _clear(con, kind, oid, kept)
    dates = rec.get('dates') or {}
    now = int(datetime.datetime.now().timestamp())
    updated = dates.get('updated_at') or now
    if before is not None and before[0] is not None and rec['created']:
        dates = {**dates, 'created_at': before[0]}
    origin = rec.get('origin')
    if origin:
        con.execute('INSERT INTO origins VALUES (?, ?, ?, ?, ?)',
                    (kind, oid, origin['source'], origin['id'], max(now, updated)))
    if rec['created']:
        created = dates.get('created_at') or now
        con.execute('INSERT INTO created VALUES (?, ?, ?)', (kind, oid, created))
    if kind in NAME_TABLES:
        table, _ = NAME_TABLES[kind]
        con.executemany(f'INSERT INTO {table} VALUES (?, ?, ?, ?)',
                        [(oid, key, lang, text) for key, by in rec['names'].items() for lang, text in by.items()
                         if isinstance(text, str) and text.strip()])
    con.executemany('INSERT INTO fields VALUES (?, ?, ?, ?)',
                    [(kind, oid, n, json.dumps(v, ensure_ascii=False)) for n, v in rec['fields'].items()
                     if v is not None])
    for slot, name in rec['pictures'].items():
        rel, size, dig = store.put(PICTURES, read(name), '.png')
        con.execute('INSERT INTO pictures (kind, id, slot, file, size, digest, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)',
                    (kind, oid, slot, rel, size, dig, updated))
    if rec['hidden']:
        con.execute('INSERT OR IGNORE INTO hidden VALUES (?, ?)', (kind, oid))
    tables = dict(OWN_TABLES.get(kind, ()))
    if kind in EQUIPMENT_KINDS:
        tables['equipment_files'] = 'id'
    for table, rows in rec['tables'].items():
        column = tables.get(table)
        if column is None:
            continue
        if table in ('team_rosters_set', 'league_members_set'):
            con.execute(f'INSERT OR IGNORE INTO {table} VALUES (?)', (oid,))
            continue
        for r in rows:
            if table == 'team_chants' and (bundle.key(rec), r.get('chant_id')) in no_chants:
                continue
            row = dict(r)
            col = BLOB_COLUMNS.get(table)
            if col:
                name = row.pop(col, None)
                row.pop('file', None)  # never a path of another project
                if not isinstance(name, str):
                    continue
                content = read(name)
                if table == 'player_files' and row.get('paint') is not None:  # a generic hair of the package (_fill)
                    content = facefill.paint_hair(content, row.pop('paint'))
                where, ext = folder(table)
                if ext is None:  # a stadium file: the extension of its game path
                    ext = os.path.splitext(str(row.get('name', '')))[1]
                row['file'], row['size'], row['digest'] = store.put(where, content, ext)
            if table == 'equipment_files':
                row['kind'] = kind
            if table == 'team_chants':
                row['updated_at'] = updated
            row[column] = oid
            cols = known(table)
            row = {c: v for c, v in row.items() if c in cols}
            con.execute(f'INSERT OR REPLACE INTO {table} ({", ".join(row)}) VALUES ({", ".join("?" * len(row))})',
                        list(row.values()))
    # a squad / team list given without its "set" row (a zip of another tool): it is set
    if kind == 'team' and 'team_rosters' in rec['tables'] and 'team_rosters_set' not in rec['tables']:
        con.execute('INSERT OR IGNORE INTO team_rosters_set VALUES (?)', (oid,))
    if kind == 'league' and 'league_members' in rec['tables'] and 'league_members_set' not in rec['tables']:
        con.execute('INSERT OR IGNORE INTO league_members_set VALUES (?)', (oid,))
    con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', (kind, oid, updated))
    con.execute('INSERT OR REPLACE INTO dates VALUES (?, ?, ?, ?)',
                (kind, oid, (dates.get('created_at') or now) if rec['created'] else None, updated))


def _leave_out(rec: dict, kept: set[str]) -> None:
    """Takes out of the record what is in the groups that stay as the project has them (apply's keep)."""
    kind = rec['kind']
    if UPDATE_DEFAULT[kind] in kept:
        rec['names'] = {} if kind in NAME_TABLES else rec.get('names') or {}
        rec['hidden'] = False
    rec['fields'] = {n: v for n, v in (rec.get('fields') or {}).items() if update_group(kind, 'field', n) not in kept}
    rec['pictures'] = {s: f for s, f in (rec.get('pictures') or {}).items()
                       if update_group(kind, 'picture', s) not in kept}
    rec['tables'] = {t: rows for t, rows in (rec.get('tables') or {}).items()
                     if update_group(kind, 'table', t) not in kept}
    if 'look' in kept:  # the face stays: nothing of the package's comes to complete it
        rec.pop('generic', None)
        rec.pop('fill', None)
    if 'kits' in kept:  # the kits stay: the fonts they would print come only with them
        rec.pop('kit_fonts', None)


def _clear(con: sqlite3.Connection, kind: str, oid: int, kept: set[str] = frozenset()) -> None:
    """Everything the project had of the entity (an import replaces it whole), except the groups kept as they are
    (UPDATE_GROUPS, apply's keep)."""
    whole = UPDATE_DEFAULT.get(kind) in kept
    if kind in NAME_TABLES and not whole:
        table, column = NAME_TABLES[kind]
        con.execute(f'DELETE FROM {table} WHERE {column} = ?', (oid,))
    for table in ('fields', 'pictures', 'hidden', 'created', 'edited', 'dates', 'origins'):
        if kept and table in ('fields', 'pictures'):
            what, column = ('field', 'field') if table == 'fields' else ('picture', 'slot')
            gone = [r[0] for r in con.execute(f'SELECT {column} FROM {table} WHERE kind = ? AND id = ?', (kind, oid))
                    if update_group(kind, what, r[0]) not in kept]
            con.executemany(f'DELETE FROM {table} WHERE kind = ? AND id = ? AND {column} = ?',
                            [(kind, oid, name) for name in gone])
            continue
        if table == 'hidden' and whole:
            continue
        con.execute(f'DELETE FROM {table} WHERE kind = ? AND id = ?', (kind, oid))
    for table, column in OWN_TABLES.get(kind, ()):
        if kept and update_group(kind, 'table', table) in kept:
            continue
        con.execute(f'DELETE FROM {table} WHERE {column} = ?', (oid,))
    if kind in EQUIPMENT_KINDS:
        con.execute('DELETE FROM equipment_files WHERE kind = ? AND id = ?', (kind, oid))


def _join_league(con, now: list[int], league_id: int, team_id: int) -> None:
    """now: the league's teams before the import (Destination.league_members)."""
    if con.execute('SELECT 1 FROM league_members_set WHERE league_id = ?', (league_id,)).fetchone():
        if con.execute('SELECT 1 FROM league_members WHERE league_id = ? AND team_id = ?',
                       (league_id, team_id)).fetchone():
            return
        last = con.execute('SELECT COALESCE(MAX(ord), -1) FROM league_members WHERE league_id = ?',
                           (league_id,)).fetchone()[0]
        con.execute('INSERT INTO league_members (league_id, team_id, ord, hidden) VALUES (?, ?, ?, 0)',
                    (league_id, team_id, last + 1))
    else:
        teams = [t for t in now if t != team_id] + [team_id]
        con.execute('INSERT INTO league_members_set VALUES (?)', (league_id,))
        con.executemany('INSERT OR IGNORE INTO league_members (league_id, team_id, ord, hidden) VALUES (?, ?, ?, 0)',
                        [(league_id, t, i) for i, t in enumerate(teams)])
    _touch(con, 'league', league_id)


def _join_team(con, now: list[dict], link: dict, player_id: int) -> None:
    """now: the team's squad before the import (Destination.team_roster)."""
    team_id = link['team']
    row = (link.get('jersey'), link.get('slot') if _int(link.get('slot')) else 29)
    if con.execute('SELECT 1 FROM team_rosters_set WHERE team_id = ?', (team_id,)).fetchone():
        if con.execute('SELECT 1 FROM team_rosters WHERE team_id = ? AND player_id = ?',
                       (team_id, player_id)).fetchone():
            return
        last = con.execute('SELECT COALESCE(MAX(ord), -1) FROM team_rosters WHERE team_id = ?',
                           (team_id,)).fetchone()[0]
        con.execute('INSERT INTO team_rosters (team_id, player_id, ord, jersey, slot, hidden) VALUES (?, ?, ?, ?, ?, 0)',
                    (team_id, player_id, last + 1, *row))
    else:
        squad = [r for r in now if r['player'] != player_id]
        squad.append({'player': player_id, 'jersey': row[0], 'slot': row[1]})
        con.execute('INSERT INTO team_rosters_set VALUES (?)', (team_id,))
        con.executemany('INSERT OR IGNORE INTO team_rosters (team_id, player_id, ord, jersey, slot, hidden) '
                        'VALUES (?, ?, ?, ?, ?, 0)',
                        [(team_id, r['player'], i, r.get('jersey'), r.get('slot', 29)) for i, r in enumerate(squad)])
    _touch(con, 'team', team_id)


def _touch(con, kind: str, oid: int) -> None:
    now = int(datetime.datetime.now().timestamp())
    con.execute('INSERT OR REPLACE INTO edited VALUES (?, ?, ?)', (kind, oid, now))
    created = con.execute('SELECT 1 FROM created WHERE kind = ? AND id = ?', (kind, oid)).fetchone()
    con.execute('INSERT INTO dates VALUES (?, ?, ?, ?) ON CONFLICT (kind, id) DO UPDATE SET updated_at = '
                'excluded.updated_at', (kind, oid, now if created else None, now))
