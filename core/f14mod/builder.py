"""Builds the patch: the changed game files, laid out like the game folder, ready to be installed.

How each changed file reaches the game:
  - an entry of an archive with a .bh index (data0..7.big, patch.big): written loose at its game path, and every .bh
    whose archive lists it gets that record's hash words zeroed, so the game opens the loose file;
  - an entry of data/loc/locale.big (no .bh): the whole archive is written again with the new entry;
  - an entry removed (PatchBuilder.remove: a part a chosen face does not bring): its .bh record is zeroed and no loose
    file is written, so the game finds it nowhere (tested in the game: a missing hair model or LOD is not drawn, a
    missing eyes texture shows the game's checkered texture).
The patch never holds the big archives themselves.

The build goes in BUILD_STEPS, like the Street Studio's: the language texts start first in worker processes
(f14mod.workers: pure Python, the slow part), the database is edited meanwhile, the pictures (kits, crests, photos,
league pictures, flags: Pillow) and the pack faces in a newer FIFA format (converted into FIFA 14's by
f14mod.faceconv, a few seconds each) are made in a thread pool, then everything is written. Texts, pictures and
converted faces are kept in the build cache (f14mod.buildcache): building again only makes what changed. The other
faces are copied as they are.
"""
import functools
import hashlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import wait as wait_futures

import re
from xml.etree import ElementTree

from PIL import Image

from . import (adboards, bench_seats, bh, broadcast, buildcache, cards, chantbank, chants, closeup, comparisons, compdata, crashlog, crowd, dressing, equipment, facefill, faceconv, fields, fifa14, flags, fontitems, genericparts, images,
               interface, leaguepictures, menus, name_bars, overlays, patchlimits, player_highlight, rendercdb, rx3, stadium_files, substitution, technical_areas,
               t3db, teamkits, tournament_files, tournaments, workers)
from .big import BigArchive, normalize, rebuild
from .dbedit import Database, LanguageStrings, Table
from .filestore import StoredFile
from .gamefs import DATABASE, GameFiles
from .project import (ADBOARD_PICTURE, DEFAULT_LANG, EQUIPMENT_KINDS, EQUIPMENT_PICTURE, GENERIC_ITEMS, MENU_ANIMATED,
                      MENU_KIND, MENU_PAGE, MENU_PICTURE, UI_ID, UI_KIND, Project)

LOCALE = 'data/loc/locale.big'


BUILD_STEPS = ('database', 'images', 'texts', 'files')
PROGRESS_EVERY = 0.25  # seconds between two progress calls of a step that moves many files
# what the 'database' step is doing, in order (progress kind 'part'; the dialog names each one), with its share of
# the step (from a project of thousands of players: going through their faces is most of it)
DATABASE_PARTS = {'check': 1, 'read': 1, 'created': 1, 'fields': 2, 'rosters': 2, 'kits': 4, 'faces': 50, 'links': 3,
                  'save': 2, 'adboards': 1, 'equipment': 1, 'interface': 1,
                  'stadiums': 2, 'tournaments': 1}
DATABASE_SCALE = 1000  # the step's done / total (the bar): parts before the current one + its own share


class BuildCancelled(Exception):
    """The user stopped the build (build(cancel=...)). What was made so far stays in the cache."""
    code = 'build_cancelled'  # what the interface shows (f14api Jobs: job code)


class PatchBuilder:
    """The files of the patch being built. Their bytes go to a staging folder as soon as they are made, never kept in
    memory: a patch with stadiums is tens of GB, more than the machine's memory (the whole patch in memory made the
    build page to disk and even fail with MemoryError). write() moves that folder to the patch's place."""

    def __init__(self, files: GameFiles, pool: ThreadPoolExecutor | None = None,
                 cache: buildcache.BuildCache | None = None, name_of=None, staging: str | None = None):
        self.files = files
        self.entries: dict[str, str] = {}  # game path -> SHA-1 of its new bytes (the bytes: under staging/files)
        self.removed: set[str] = set()  # game paths the game must no longer find (no loose file, record zeroed)
        self.pool = pool  # threads for the pictures (None = made at once)
        self.cache = cache
        self.game_key = ''  # buildcache.game_fingerprint of files (set by build when there is a cache)
        self.name_of = name_of  # (kind, id) -> shown name, for the progress
        # pictures being made: (future of ({path: SHA-1}, cached, job folder), kind, name)
        self.jobs: list[tuple[Future, str, str]] = []
        self.from_cache: set[str] = set()  # game paths whose bytes the build cache gave
        # staging: a folder of its own, emptied first (None = a temporary folder); on the patch's disk, write() only
        # renames it
        if staging is None:
            staging = tempfile.mkdtemp(prefix='f14-build-')
        elif os.path.isdir(staging):
            shutil.rmtree(staging)
        self.staging = staging
        self._files_dir = os.path.join(staging, 'files')  # laid out like the patch
        self._jobs_dir = os.path.join(staging, 'jobs')  # each picture job's files, until collect() takes them
        self._job_count = 0
        self._lock = threading.Lock()
        self._dirs: set[str] = set()  # staging folders already made

    def put_all(self, files: dict[str, bytes], cached: bool) -> None:
        for path, data in files.items():
            self.put(path, data)
            if cached:
                self.from_cache.add(normalize(path))
            else:
                self.from_cache.discard(normalize(path))

    def put(self, game_path: str, data: bytes) -> None:
        key = normalize(game_path)
        self.entries[key] = _store(self._files_dir, key, data, self._dirs)
        self.removed.discard(key)

    def read(self, game_path: str) -> bytes | None:
        """The new bytes put for a game path (None when the patch does not bring it)."""
        key = normalize(game_path)
        if key not in self.entries:
            return None
        with open(_staged(self._files_dir, key), 'rb') as f:
            return f.read()

    def remove(self, game_path: str) -> None:
        """The game no longer finds this archive entry (nothing happens to a path no indexed archive has)."""
        key = normalize(game_path)
        if self.entries.pop(key, None) is not None:
            _unstage(self._files_dir, key)
        self.removed.add(key)

    def name(self, kind: str, oid: int, project: 'Project | None' = None) -> str:
        """What the progress says about an entity: its shown name, else the project's name, else its id."""
        shown = self.name_of(kind, oid) if self.name_of else None
        if not shown and project is not None:
            shown = _shown_name(project.names(kind, oid))
        return shown or str(oid)

    def key(self, kind: str, modules: tuple, *parts) -> str | None:
        """Cache key of a picture job (None when there is no cache)."""
        if self.cache is None or not self.cache.folder:
            return None
        return buildcache.key(kind, buildcache.code_version(*modules), self.game_key, *parts)

    def later(self, kind: str, name: str, key: str | None, make) -> None:
        """make() -> {game path: bytes}, run in the thread pool (Pillow releases the GIL) or reused from the cache
        under key; its files go to a staging folder of the job as soon as it ends (not kept in memory) and collect()
        puts them in once they are all made. kind / name: what the progress says while the build waits for it (kit,
        crest, photo, league, flag)."""
        with self._lock:
            self._job_count += 1
            folder = os.path.join(self._jobs_dir, str(self._job_count))

        def run():
            made = None
            if key is not None:
                made = self.cache.get(key)
            cached = made is not None
            if not cached:
                made = make()
                if key is not None:
                    self.cache.put(key, made)
            return {normalize(p): _store(folder, normalize(p), data, self._dirs) for p, data in made.items()}, cached, folder
        if self.pool is None:
            future: Future = Future()
            future.set_result(run())
        else:
            future = self.pool.submit(run)
        self.jobs.append((future, kind, name))

    def value(self, key: str | None, make) -> Future:
        """make() -> JSON-able value the database step needs, made in the thread pool or reused from the cache."""
        def run():
            if key is not None and (made := self.cache.get(key, patch_files=False)) is not None:
                return json.loads(made['value.json'])
            value = make()
            if key is not None:
                self.cache.put(key, {'value.json': json.dumps(value).encode()})
            return value
        if self.pool is not None:
            return self.pool.submit(run)
        future: Future = Future()
        future.set_result(run())
        return future

    def collect(self, progress=None, check=None) -> None:
        """Waits for the pictures (progress('images', done, total, kind=..., name=...) while waiting; check() may
        stop the build) and puts their files in, in the order they were asked. The count also moves while the files
        of the pictures already made are put in (most are made during the database step: then there is nothing to
        wait for, only files to move)."""
        total = len(self.jobs)
        told = time.monotonic()
        for k, (future, kind, name) in enumerate(self.jobs):
            while not future.done():
                if check:
                    check()
                if progress:
                    done = k + sum(1 for f, _, _ in self.jobs[k:] if f.done())
                    progress('images', done, total, kind=kind, name=name)
                wait_futures([future], timeout=0.5)
            made, cached, folder = future.result()
            for path, sha in made.items():
                target = _staged(self._files_dir, path)
                if os.path.dirname(target) not in self._dirs:
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    self._dirs.add(os.path.dirname(target))
                os.replace(_staged(folder, path), target)
                self.entries[path] = sha
                self.removed.discard(path)
                if cached:
                    self.from_cache.add(path)
                else:
                    self.from_cache.discard(path)
            if time.monotonic() - told >= PROGRESS_EVERY:
                told = time.monotonic()
                if check:
                    check()
                if progress:
                    progress('images', k + 1, total, kind=kind, name=name)
        self.jobs = []

    def discard(self) -> None:
        """Deletes the staging folder (a build that failed or was stopped; write() moved what it needed)."""
        shutil.rmtree(self.staging, ignore_errors=True)

    def write(self, out_dir: str, progress=None) -> dict:
        """Writes the patch into out_dir (emptied first); returns a summary. progress('files', done, total)."""
        locale_path = self.files._loose.get(LOCALE)  # noqa: SLF001 - the archive file (or its backup)
        locale_entries = BigArchive(locale_path).entries if locale_path else {}
        to_locale = {}
        for k in [k for k in self.entries if k in locale_entries]:  # they go into locale.big, never loose
            to_locale[k] = self.read(k)
            _unstage(self._files_dir, k)
            del self.entries[k]
        loose = dict(self.entries)
        total = len(loose) + 1
        if progress:
            progress('files', 0, total)
        old = None
        if os.path.isdir(out_dir):  # out of the way at once; deleted in the background (tens of thousands of files)
            old = f'{os.path.abspath(out_dir)}{OLD_PATCH}{uuid.uuid4().hex[:8]}'
            os.replace(out_dir, old)
        os.makedirs(os.path.dirname(os.path.abspath(out_dir)), exist_ok=True)
        os.makedirs(self._files_dir, exist_ok=True)
        try:  # the staging folder becomes the patch: a rename on the same disk
            os.replace(self._files_dir, out_dir)
        except OSError:  # another disk
            shutil.move(self._files_dir, out_dir)
        os.makedirs(out_dir, exist_ok=True)
        if progress:  # the files are in place; what is left is the archives' indexes and the texts
            progress('files', len(loose), total)
        hashes: dict[str, str] = dict(loose)  # {patch path: SHA-1}: the install copies only what differs
        indexes = self._zero_indexes(set(loose) | self.removed, out_dir, hashes)
        if to_locale:
            _write_hashed(out_dir, LOCALE, rebuild(locale_path, to_locale), hashes)
        self.discard()
        if old is not None:
            _delete_later(old)
        if progress:
            progress('files', total, total)
        # files of the patch the build cache gave whole: "N files, X new and Y reused from the cache"
        reused = sum(1 for k in loose if k in self.from_cache)
        if to_locale and all(k in self.from_cache for k in to_locale):
            reused += 1
        return {'reused_files': reused, 'loose': sorted(loose), 'locale': sorted(to_locale), 'indexes': indexes,
                'removed': sorted(self.removed), 'hashes': hashes}

    def _zero_indexes(self, paths: set[str], out_dir: str, hashes: dict[str, str]) -> dict[str, int]:
        """Writes each .bh that lists one of the paths, with those records zeroed; {bh name: records zeroed}."""
        out = {}
        for archive in self.files.archives:
            if os.path.dirname(os.path.abspath(archive.path)) != os.path.abspath(self.files.root):
                continue  # archives under data/ have no .bh
            hits = [i for i, name in enumerate(archive.order) if name in paths]
            if not hits:
                continue
            bh_name = archive.name[:-4] + '.bh'
            source = self.files._loose.get(bh_name) or os.path.join(self.files.root, bh_name)  # noqa: SLF001
            with open(self._original(bh_name, source), 'rb') as f:
                data = f.read()
            if not bh.entry_count_matches(data, len(archive.order)):
                raise ValueError(f'{bh_name} does not match {archive.name}')
            _write_hashed(out_dir, bh_name, bh.zero(data, hits), hashes)
            out[bh_name] = len(hits)
        return out

    def _original(self, rel: str, default: str) -> str:
        """The clean copy of a file of the game folder (its backup when a patch of this app replaced it)."""
        return self.files._substitutes.get(normalize(rel), default)  # noqa: SLF001


def _staged(folder: str, rel: str) -> str:
    return os.path.join(folder, *rel.split('/'))


def _bytes(data: 'bytes | StoredFile') -> bytes:
    return data.read() if isinstance(data, StoredFile) else data


def _store(folder: str, rel: str, data: 'bytes | StoredFile', made_dirs: set[str]) -> str:
    """Puts one staged file (rel: its game path) and returns its SHA-1. A StoredFile (a project file going as it
    is: faces, stadium scenes) is hard linked, neither read nor written (the patch's tens of GB were read and written
    again on every build); copied when the disk cannot link it. A staged file is never written through: it may be a
    link to the project's file. made_dirs: the folders already made (os.makedirs on every file was a good part of
    the build)."""
    target = _staged(folder, rel)
    parent = os.path.dirname(target)
    if parent not in made_dirs:
        os.makedirs(parent, exist_ok=True)
        made_dirs.add(parent)
    if os.path.lexists(target):
        os.remove(target)
    if isinstance(data, StoredFile):
        try:
            os.link(data.path, target)
        except OSError:  # another disk, a file system without links, a file with too many links
            shutil.copyfile(data.path, target)
        return data.digest
    with open(target, 'wb') as f:
        f.write(data)
    return hashlib.sha1(data).hexdigest()


def _unstage(folder: str, rel: str) -> None:
    """Removes a staged file and the folders it leaves empty (up to folder)."""
    target = _staged(folder, rel)
    os.remove(target)
    parent, root = os.path.dirname(target), os.path.abspath(folder)
    while os.path.abspath(parent) != root and not os.listdir(parent):
        os.rmdir(parent)
        parent = os.path.dirname(parent)


OLD_PATCH = '.old-'  # a replaced patch, until it is deleted: <patch folder>.old-<random>


def _delete_later(folder: str) -> None:
    """Deletes a folder in the background (the build does not wait for it)."""
    threading.Thread(target=shutil.rmtree, args=(folder,), kwargs={'ignore_errors': True}, daemon=True).start()


def _delete_old_patches(out_dir: str) -> None:
    """The replaced patches an earlier build did not get to delete (the app was closed meanwhile)."""
    parent, name = os.path.split(os.path.abspath(out_dir))
    if os.path.isdir(parent):
        for entry in os.listdir(parent):
            if entry.startswith(name + OLD_PATCH):
                _delete_later(os.path.join(parent, entry))


def _write_hashed(out_dir: str, rel: str, data: bytes, hashes: dict[str, str]) -> None:
    """Writes one file of the patch (rel: its game path) and records its SHA-1."""
    target = os.path.join(out_dir, *rel.split('/'))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, 'wb') as f:
        f.write(data)
    hashes[rel] = hashlib.sha1(data).hexdigest()


NAME_STRINGS = {'team': fifa14.TEAM_NAME_STRINGS, 'league': fifa14.LEAGUE_NAME_STRINGS,
                'country': fifa14.COUNTRY_NAME_STRINGS, 'stadium': fifa14.STADIUM_NAME_STRINGS,
                'tournament': fifa14.TOURNAMENT_NAME_STRINGS}
ID_COLUMNS = {'player': ('players', 'playerid'), 'team': ('teams', 'teamid'), 'league': ('leagues', 'leagueid'),
              'stadium': ('stadiums', 'stadiumid')}
MAX_NAME_ID = (1 << 15) - 1  # playernames.nameid has 15 bits


def _initials(text: str, size: int) -> str:
    words = [w for w in text.split() if w[:1].isalnum()]
    letters = ''.join(w[0] for w in words) if len(words) > 1 else text
    return letters[:size].upper()


# a created league, country or tournament needs every name the game shows: the missing ones come from its full name
DERIVED_NAMES = {
    'league': {'abbr15': lambda t: t[:15].strip(), 'abbr': lambda t: _initials(t, 4), 'trophy': lambda t: t,
               'trophy_abbr15': lambda t: t[:15].strip()},
    'tournament': {'abbr15': lambda t: t[:15].strip()},
    'country': {'abbr3': lambda t: _initials(t, 3) if len(t.split()) > 2 else t[:3].upper()},
    'team': {'abbr15': lambda t: t[:15].strip(), 'abbr10': lambda t: t[:10].strip(), 'abbr7': lambda t: t[:7].strip(),
             'abbr3': lambda t: _initials(t, 3) if len(t.split()) > 1 else t[:3].upper(), 'commentary': lambda t: t},
}


def with_derived_names(kind: str, names: dict) -> dict:
    """The names of a created entity with the missing ones filled from the full name (per language)."""
    rules = DERIVED_NAMES.get(kind)
    full = names.get('full') or {}
    if not rules or not full:
        return names
    out = {k: dict(v) for k, v in names.items()}
    for key, rule in rules.items():
        user = names.get(key) or {}  # what the user wrote wins: a value for every language covers them all
        have = out.setdefault(key, {})
        for lang, text in full.items():
            if text and not user.get(lang) and not (lang != DEFAULT_LANG and user.get(DEFAULT_LANG)):
                have[lang] = rule(text)
    return out


FILL_ONLY = '*fill'  # key of language_edits: "every language" values that only fill the texts the game lacks
# names edited in a grid where the game's text of each language is a value of its own (the "All" row of an original
# country or league only fills the languages without a text; a created one has none, so it goes everywhere)
FILL_ONLY_KINDS = ('country', 'league', 'stadium')


def language_edits(project: Project) -> dict[str, dict[str, str]]:
    """{language, '*' or FILL_ONLY: {stringid: text}} of every team, league and country name saved in the project."""
    out: dict[str, dict[str, str]] = {}
    for kind, prefixes in NAME_STRINGS.items():
        created = set(project.created(kind)) if kind in DERIVED_NAMES or kind in FILL_ONLY_KINDS else set()
        for oid, names in project.all_names(kind).items():
            if oid in created and kind in DERIVED_NAMES:
                names = with_derived_names(kind, names)
            for key, by_lang in names.items():
                prefix = prefixes.get(key)
                if not prefix:
                    continue
                for lang, text in by_lang.items():
                    if lang == DEFAULT_LANG and kind in FILL_ONLY_KINDS and oid not in created:
                        lang = FILL_ONLY
                    out.setdefault(lang, {})[f'{prefix}{oid}'] = text
    for kind in EQUIPMENT_KINDS:  # the names of boots, gloves and balls: one text for every language
        if kind not in equipment.NAME_STRING:  # the generic eyes have no name in the game
            continue
        for oid in set(project.created(kind)) | set(project.edited(kind)):
            name = (project.fields(kind, oid).get('name') or '').strip()
            if name:
                out.setdefault(DEFAULT_LANG, {}).update(equipment.name_strings(kind, oid, name))
    return out


def menu_names(files: GameFiles, project: Project) -> tuple:
    """((new stringid, the game's stringid it replaces, ((language, text), ...)), ...) of the names the user gave the
    menus' tabs and items (f14mod.menus.named); language_files gives every language its text."""
    edits = project.menu_edits(menus.MAIN)
    if not edits.get('tab_names') and not any(c.get('title') or c.get('page_titles')
                                              for c in (edits.get('items') or {}).values()):
        return ()
    raw = files.read(menus.LAYOUTS[menus.MAIN])
    if raw is None:
        return ()
    named = menus.named(raw.decode('ascii'), edits)
    return tuple((sid, old, tuple(sorted(names.items()))) for sid, (old, names) in sorted(named.items()))


def team_language_edits(project: Project) -> dict[str, dict[str, str]]:
    """Kept for older callers: the language edits of teams and leagues."""
    return language_edits(project)


class PlayerNameTable:
    """playernames: the id of a text (an existing row with the same text, else a new row after the last id)."""

    def __init__(self, table: Table):
        self.table = table
        self.ids: dict[str, int] = {}
        for row in table.records:
            text = table.get(row, 'name')
            if text and text not in self.ids:
                self.ids[text] = table.get(row, 'nameid')
        self.next_id = max((table.get(r, 'nameid') for r in table.records), default=0) + 1

    def id_for(self, text: str) -> int:
        if text in self.ids:
            return self.ids[text]
        if self.next_id > MAX_NAME_ID:
            raise ValueError('the name table is full')
        row = list(self.table.records[-1])
        self.table.set(row, 'nameid', self.next_id)
        if any(f.name == 'commentaryid' for f in self.table.fields):
            self.table.set(row, 'commentaryid', 900000)  # the clean game's "no commentary name"
        self.table.set(row, 'name', text)
        self.table.records.append(row)
        self.ids[text] = self.next_id
        self.next_id += 1
        return self.ids[text]


def apply_database(db: Database, project: Project) -> dict:
    """Writes every saved field into the database; returns what changed and what could not be written."""
    changed: dict[str, int] = {}
    skipped: list[str] = []
    names_table = None
    created_players = set(project.created('player'))
    for kind, (table_name, id_column) in ID_COLUMNS.items():
        saved = project.all_fields(kind)
        if not saved:
            continue
        table = db.table(table_name)
        rows = {table.get(r, id_column): r for r in table.records}
        columns = {f.name for f in table.fields}
        for oid, values in saved.items():
            row = rows.get(oid)
            if row is None:
                skipped.append(f'{kind} {oid}')
                continue
            columns_values = fields.to_columns(kind, values)
            if kind == 'player' and values.get('traits') is not None and {'trait1', 'trait2'} <= columns:
                current = {c: table.get(row, c) for c in ('trait1', 'trait2')}
                columns_values.update(fields.trait_columns(current, values['traits']))
            for column, value in columns_values.items():
                if column not in columns:
                    skipped.append(f'{kind} {oid}: {column}')
                    continue
                table.set(row, column, value)
            if kind == 'player':
                names = {field: values.get(field) for field in fields.NAME_FIELDS}
                if not names['name.jersey'] and oid in created_players:
                    # a created player's row has no names of its own (add_created_players): the shirt shows his
                    # common name, else his last name, as the game's players have it
                    names['name.jersey'] = names['name.common'] or names['name.last'] or names['name.first']
                for field, column in fields.NAME_FIELDS.items():
                    text = names[field]
                    if text:
                        if names_table is None:
                            names_table = PlayerNameTable(db.table('playernames'))
                        table.set(row, column, names_table.id_for(text))
            changed[kind] = changed.get(kind, 0) + 1
    return {'changed': changed, 'skipped': skipped}


class BuildError(ValueError):
    """The project cannot become a patch (a limit of the game); `code` names the message."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code}: {detail}')
        self.code, self.detail = code, detail


def _table(db: Database, name: str):
    try:
        return db.table(name)
    except KeyError:
        return None


def _has(table, column: str) -> bool:
    try:  # remembered lookup (the build asks this millions of times); by name only, never by short name
        return table.field(column).name == column or any(f.name == column for f in table.fields)
    except KeyError:
        return False


def _model_row(table, column: str, preferred: int) -> list:
    rows = table.find(**{column: preferred})
    return list(rows[0] if rows else table.records[0])


def _shown_name(names: dict, key: str = 'full') -> str:
    by_lang = names.get(key) or {}
    return by_lang.get(DEFAULT_LANG) or by_lang.get('eng_us') or next(iter(by_lang.values()), '')


def add_created(db: Database, project: Project) -> dict:
    """Rows of the countries and leagues the user created (before the saved fields are written over them)."""
    added = {}
    nations, audio = _table(db, 'nations'), _table(db, 'audionation')
    for nid in project.created('country'):
        if nations is None or nations.find(nationid=nid):
            raise BuildError('country_id_taken', str(nid))
        # a copy of a game country starts from its row and its sound row; one from scratch from the model country's
        copy_of = project.fields('country', nid).get('copy_of')
        row = _model_row(nations, 'nationid', copy_of or fifa14.TEMPLATE_NATION)
        name = _shown_name(project.names('country', nid)) or f'Country {nid}'
        for column, value in (('nationid', nid), ('nationname', name[:44]), ('top_tier', 0), ('teamid', -1)):
            if _has(nations, column):
                nations.set(row, column, value)
        nations.records.append(row)
        if copy_of and audio is not None and audio.find(nationid=copy_of) and not audio.find(nationid=nid):
            _clone(audio, audio.find(nationid=copy_of)[0], nationid=nid)
        added['country'] = added.get('country', 0) + 1
    leagues = db.table('leagues')
    refs = _table(db, 'leaguerefereelinks')
    for lid in project.created('league'):
        if leagues.find(leagueid=lid):
            raise BuildError('league_id_taken', str(lid))
        row = _model_row(leagues, 'leagueid', fifa14.TEMPLATE_LEAGUE)
        for column, value in fifa14.new_league_values(lid).items():
            if _has(leagues, column):
                leagues.set(row, column, value)
        leagues.records.append(row)
        if refs is not None:
            for r in list(refs.find(leagueid=fifa14.TEMPLATE_LEAGUE)):
                new = list(r)
                refs.set(new, 'leagueid', lid)
                refs.records.append(new)
        added['league'] = added.get('league', 0) + 1
    stadiums = _table(db, 'stadiums')
    for sid in project.created('stadium'):
        if stadiums is None or stadiums.find(stadiumid=sid):
            raise BuildError('stadium_id_taken', str(sid))
        source = project.stadium_source(sid)
        template = source or fifa14.TEMPLATE_STADIUM
        row = _model_row(stadiums, 'stadiumid', template)
        name = _shown_name(project.names('stadium', sid)) or f'Stadium {sid}'
        # a new stadium has no home team of its own (its teams come from teamstadiumlinks, checked in the game); one
        # from scratch enters only with every field the game needs saved (Project.incomplete_stadiums): those are
        # written after; the generic row keeps the columns the screen does not edit (the same in every game stadium)
        blank = [] if source is not None else [('countrycode', 0)]
        for column, value in (('stadiumid', sid), ('name', name[:60]), ('hometeamid', 0), *blank):
            if _has(stadiums, column):
                stadiums.set(row, column, value)
        stadiums.records.append(row)
        # audiostadium.stadiumid has 8 bits: a stadium above 255 has no row (as the patches' stadiums)
        audio = _table(db, 'audiostadium')
        if audio is not None and sid <= 255 and audio.find(stadiumid=template):
            new = list(audio.find(stadiumid=template)[0])
            audio.set(new, 'stadiumid', sid)
            audio.records.append(new)
        added['stadium'] = added.get('stadium', 0) + 1
    return added


def write_members(db: Database, project: Project) -> int:
    """The team list of every league whose teams the user changed (the league's links replaced, in order)."""
    members = project.all_members()
    if not members:
        return 0
    out = project.all_hidden_members()  # a team left out of the patch in a league has no link to it
    teams = db.table('teams')
    present = {teams.get(r, 'teamid') for r in teams.records}  # a created team left out of the patch has no row
    members = {lid: [tid for tid in team_ids if tid not in out.get(lid, ()) and tid in present]
               for lid, team_ids in members.items()}
    links = db.table('leagueteamlinks')
    keep = [i for i, r in enumerate(links.records) if links.get(r, 'leagueid') not in members]
    if len(keep) + sum(len(v) for v in members.values()) > fifa14.MAX_LEAGUE_LINKS:
        raise BuildError('too_many_league_links', str(fifa14.MAX_LEAGUE_LINKS))
    model = {}
    for r in links.records:
        model.setdefault(links.get(r, 'leagueid'), r)
    template = model.get(fifa14.TEMPLATE_LEAGUE) or links.records[0]
    raws = links.raw_records + [bytes(links.rec_size)] * (len(links.records) - len(links.raw_records))
    records = [links.records[i] for i in keep]
    raw_records = [raws[i] for i in keep]
    for lid, team_ids in members.items():
        base = model.get(lid, template)
        for pos, tid in enumerate(team_ids):
            row = list(base)
            for f in links.fields:  # the table's counters start at zero for a new link
                if f.type == 3 and f.name not in ('teamid', 'leagueid', 'prevleagueid', 'artificialkey'):
                    links.set(row, f.name, max(0, f.rangelow))
            for column, value in (('teamid', tid), ('leagueid', lid), ('prevleagueid', lid),
                                  ('currenttableposition', pos % fifa14.TABLE_POSITIONS + 1)):
                if _has(links, column):
                    links.set(row, column, value)
            records.append(row)
            raw_records.append(bytes(links.rec_size))
    if _has(links, 'artificialkey'):
        for i, row in enumerate(records):  # the key stays unique: every link numbered again
            links.set(row, 'artificialkey', i)
    links.records, links.raw_records = records, raw_records
    return sum(len(v) for v in members.values())


def _renumber_links(links) -> None:
    if _has(links, 'artificialkey'):
        for i, row in enumerate(links.records):  # the key stays unique: every link numbered again
            links.set(row, 'artificialkey', i)


INTERNATIONALS = compdata.FOLDER + 'internationals.txt'  # [TIER_AND_OBJECTIVES]: tier,country,national team,...


def national_teams(game: dict[int, int], marked: dict[int, int]) -> dict[int, int]:
    """{country: its national team} in the patch. game = {team: country} of the game's national teams (nations.teamid),
    marked = {team: country} the user set (field national_of): a marked team takes its country from the team it had
    (two marked for one country: the lowest id); a game team the user marked for another country leaves its own."""
    out = {nid: tid for tid, nid in game.items() if tid not in marked}
    for tid, nid in sorted(marked.items(), reverse=True):
        out[nid] = tid
    return out


def _drop_rows(table, gone) -> int:
    raws = table.raw_records + [bytes(table.rec_size)] * (len(table.records) - len(table.raw_records))
    kept = [(r, raw) for r, raw in zip(table.records, raws) if not gone(r)]
    dropped = len(table.records) - len(kept)
    if dropped:
        table.records, table.raw_records = [r for r, _ in kept], [raw for _, raw in kept]
    return dropped


def write_national_teams(files: GameFiles, db: Database, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The national teams the user marked (team field national_of): each country points at its team
    (nations.teamid), and so does the national teams' tier list (internationals.txt); a national team plays only in
    the national teams' league (fifa14.NATIONAL_LEAGUE), and a game team that stopped being one leaves it. Returns the
    summary, with `lost`: those game teams (write_visibility hides them, as the game had them only there)."""
    marked = {tid: v['national_of'] for tid, v in project.all_fields('team').items() if v.get('national_of')}
    if not marked:
        return None
    nations, teams, links = db.table('nations'), db.table('teams'), db.table('leagueteamlinks')
    present = {teams.get(r, 'teamid') for r in teams.records}
    marked = {tid: nid for tid, nid in marked.items() if tid in present}
    game = {nations.get(r, 'teamid'): nations.get(r, 'nationid') for r in nations.records
            if nations.get(r, 'teamid') >= 0}
    claims = national_teams(game, marked)
    countries = 0
    for r in nations.records:
        team = claims.get(nations.get(r, 'nationid'), -1)
        if nations.get(r, 'teamid') != team:
            nations.set(r, 'teamid', team)
            countries += 1
    national = set(claims.values())
    lost = set(game) - national
    raws = links.raw_records + [bytes(links.rec_size)] * (len(links.records) - len(links.raw_records))
    kept, kept_raw, placed = [], [], set()
    for row, raw in zip(links.records, raws):
        tid, lid = links.get(row, 'teamid'), links.get(row, 'leagueid')
        if (tid in national and lid != fifa14.NATIONAL_LEAGUE) or (tid in lost and lid == fifa14.NATIONAL_LEAGUE):
            continue
        placed.update({tid} if lid == fifa14.NATIONAL_LEAGUE else ())
        kept.append(row)
        kept_raw.append(raw)
    model = next((r for r in links.records if links.get(r, 'leagueid') == fifa14.NATIONAL_LEAGUE), links.records[0])
    for tid in sorted(national - placed):
        row = list(model)
        for f in links.fields:  # the table's counters start at zero for a new link
            if f.type == 3 and f.name not in ('teamid', 'leagueid', 'prevleagueid', 'artificialkey'):
                links.set(row, f.name, max(0, f.rangelow))
        for column, value in (('teamid', tid), ('leagueid', fifa14.NATIONAL_LEAGUE),
                              ('prevleagueid', fifa14.NATIONAL_LEAGUE)):
            if _has(links, column):
                links.set(row, column, value)
        kept.append(row)
        kept_raw.append(bytes(links.rec_size))
    links.records, links.raw_records = kept, kept_raw
    _renumber_links(links)
    row_links = _table(db, 'rowteamnationlinks')  # a national team is not a Rest of World club
    if row_links is not None:
        _drop_rows(row_links, lambda r: row_links.get(r, 'teamid') in national)
    tiers = 0
    raw_file = files.read(INTERNATIONALS)
    if raw_file is not None:
        lines, section, out = raw_file.decode('latin1').split('\r\n'), None, []
        for line in lines:
            if line.startswith('['):
                section = line
            cells = line.split(',')
            if section == '[TIER_AND_OBJECTIVES]' and len(cells) > 2 and cells[1].isdigit():
                team = claims.get(int(cells[1]))
                if team is None:  # the country has no national team any more
                    tiers += 1
                    continue
                if cells[2] != str(team):
                    cells[2] = str(team)
                    tiers += 1
                line = ','.join(cells)
            out.append(line)
        if tiers:
            builder.put(INTERNATIONALS, '\r\n'.join(out).encode('latin1'))
    return {'marked': len(marked), 'countries': countries, 'tiers': tiers, 'lost': sorted(lost)}


def write_visibility(db: Database, project: Project, lost: set[int] = frozenset()) -> dict:
    """Countries, leagues and teams hidden in the game, and leagues shown in several countries (tests OC1/OC2/LC1):
    - a league is listed under its country: one `leagues` row per country, all with the league's id (the team links
      stay once), none for a country where the user hid it (`hidden_in_countries`); a league hidden in the game, or
      whose countries are all hidden, gets one row with country 0;
    - a team hidden in the game keeps only its links to hidden leagues (or gets one to HIDDEN_LEAGUE);
    - a league the user changed or created that is left without any team is hidden too (the game would fill an empty
      list with a random team).
    lost: game national teams another team took the place of (write_national_teams): hidden like the user's."""
    hidden_countries = project.hidden_in_game('country')
    hidden_leagues = project.hidden_in_game('league')
    hidden_teams = project.hidden_in_game('team') | set(lost)
    league_fields = project.all_fields('league')
    if not (hidden_countries or hidden_leagues or hidden_teams
            or any(f.get('extra_countries') or f.get('hidden_in_countries') for f in league_fields.values()))             and not project.all_members():
        return {}
    leagues = db.table('leagues')
    rows: dict[int, list] = {}
    for r in leagues.records:
        rows.setdefault(leagues.get(r, 'leagueid'), []).append(r)
    countries = {lid: list(dict.fromkeys(
        [leagues.get(rs[0], 'countryid'), *league_fields.get(lid, {}).get('extra_countries', [])]))
        for lid, rs in rows.items()}
    # a league hidden in one of its countries (hidden_in_countries) is not listed there; hidden in all of them, it is
    # hidden in the game
    shown = {lid: [c for c in cs if c != fifa14.HIDDEN_COUNTRY and c not in hidden_countries
                   and c not in league_fields.get(lid, {}).get('hidden_in_countries', [])]
             for lid, cs in countries.items()}
    out_leagues = {lid for lid, cs in shown.items() if lid in hidden_leagues or not cs}
    # teams hidden in the game: only their links to hidden leagues stay
    links = db.table('leagueteamlinks')
    moved = 0
    if hidden_teams:
        kept, raws = [], links.raw_records + [bytes(links.rec_size)] * (len(links.records) - len(links.raw_records))
        kept_raw, linked = [], set()
        for row, raw in zip(links.records, raws):
            tid, lid = links.get(row, 'teamid'), links.get(row, 'leagueid')
            if tid in hidden_teams and lid not in out_leagues:
                moved += 1
                continue
            kept.append(row)
            kept_raw.append(raw)
            linked.add(tid)
        template = next((r for r in links.records if links.get(r, 'leagueid') == fifa14.HIDDEN_LEAGUE), None)
        if fifa14.HIDDEN_LEAGUE in rows:  # without that league the team stays with no league (also hidden: OC2)
            for tid in sorted(hidden_teams - linked):
                row = list(template or links.records[0])
                for column, value in (('teamid', tid), ('leagueid', fifa14.HIDDEN_LEAGUE),
                                      ('prevleagueid', fifa14.HIDDEN_LEAGUE)):
                    if _has(links, column):
                        links.set(row, column, value)
                kept.append(row)
                kept_raw.append(bytes(links.rec_size))
        links.records, links.raw_records = kept, kept_raw
        _renumber_links(links)
    # a changed or created league left without a visible team is hidden too
    teams_in = {}
    for r in links.records:
        teams_in.setdefault(links.get(r, 'leagueid'), set()).add(links.get(r, 'teamid'))
    empty = {lid for lid in project.all_members() if lid in rows and not (teams_in.get(lid, set()) - hidden_teams)}
    out_leagues |= empty
    records, raw_records = [], []
    raws = leagues.raw_records + [bytes(leagues.rec_size)] * (len(leagues.records) - len(leagues.raw_records))
    extra_rows = 0
    for r, raw in zip(leagues.records, raws):
        lid = leagues.get(r, 'leagueid')
        if r is not rows[lid][0]:
            continue  # a league with more rows already: written again below from its first row
        if lid in out_leagues:
            leagues.set(r, 'countryid', fifa14.HIDDEN_COUNTRY)
            records.append(r)
            raw_records.append(raw)
            continue
        for i, country in enumerate(shown[lid]):
            row = r if i == 0 else list(r)
            leagues.set(row, 'countryid', country)
            records.append(row)
            raw_records.append(raw)  # the same bits outside the fields as the league's row
            extra_rows += i > 0
    leagues.records, leagues.raw_records = records, raw_records
    already = {lid for lid, cs in countries.items() if cs[0] == fifa14.HIDDEN_COUNTRY}  # the game hides them itself
    return {'hidden_leagues': sorted((out_leagues & set(rows)) - already), 'extra_country_rows': extra_rows,
            'team_links_removed': moved}


def created_pictures(files: GameFiles, project: Project, builder: 'PatchBuilder') -> int:
    """Pictures of leagues (from the user's picture, else, for a created league, a plain tile with the short name)
    and the flags the user chose: a created country copies the flag of the country chosen (Rest of World by default),
    a country of the game can take another one's flag too."""
    count = 0
    created = set(project.created('league'))
    for lid in sorted(leaguepictures.with_pictures(project) | created):
        # the user's pictures (each as uploaded, the missing ones made from them: f14mod.leaguepictures); a created
        # league fills what is left with a plain tile of its short name
        own = leaguepictures.own_pictures(project, lid)
        text = league_tile_text(project, lid) if lid in created else None
        builder.later('league', builder.name('league', lid, project),
                      builder.key('league_pictures', ('leaguepictures', 'images'), lid, text or '',
                                  *[x for slot in sorted(own) for x in (slot, own[slot])]),
                      functools.partial(leaguepictures.files, lid, own, text))
        count += sum(1 for slot in leaguepictures.SLOTS
                     if text is not None or leaguepictures.source(slot, own) is not None)
    drawn = project.with_picture('country', 'flag')
    for nid in drawn:  # the user's picture: the four flag files drawn from it
        png_data = project.picture('country', nid, 'flag')[0]
        builder.later('flag', builder.name('country', nid, project),
                      builder.key('flag', ('flags',), nid, png_data),
                      functools.partial(_flag_files, files, nid, png_data))
        count += len(fifa14.FLAG_FILES)
    countries = set(project.created('country')) | {nid for nid, f in project.all_fields('country').items()
                                                       if f.get('flag_from')}
    for nid in sorted(countries - set(drawn)):
        source = project.fields('country', nid).get('flag_from') or fifa14.TEMPLATE_NATION
        if source == nid:
            continue
        for pattern in fifa14.FLAG_FILES:
            data = files.read(pattern.format(source))
            if data is not None:
                builder.put(pattern.format(nid), data)
                count += 1
    return count


def league_tile_text(project: Project, lid: int) -> str:
    """The text of a created league's plain tile (images.league_picture): its shortest name."""
    names = project.names('league', lid)
    return _shown_name(names, 'abbr') or _shown_name(names, 'abbr15') or _shown_name(names) or str(lid)


def _flag_files(files: GameFiles, nid: int, png_data: bytes) -> dict[str, bytes]:
    return {pattern.format(nid): data for pattern, data in flags.flag_files(files, png_data).items()}


# ---- teams (test TN1) ----------------------------------------------------------------------------------------------

TEAM_COPIED_FILES = re.compile(r'data/sceneassets/(?:warmup|warmup/tra|adboard|banner|flag)/')  # copied from the model
# the crowd's flags and banners (and any board) of the model show the model's own crest and colors: only a copy of a
# team keeps them; a team made from scratch or imported gets its own (f14mod.crowd: flags drawn from its crest and
# colors, the game shows checkered flags without a file; no banner = the game's generic one)
TEAM_CROWD_FILES = re.compile(r'data/sceneassets/(?:adboard|banner|flag)/')
TEAM_LOOKS = re.compile(r'data/(?:sceneassets/kit/|ui/imgassets/(?:crest|crest16x16|crest32x32|crest50x50|kits)/)')
STARTERS = 11
BENCH, RESERVE = 28, 29  # teamplayerlinks.position of a substitute and of a player out of the squad


def _team_source(project: Project, tid: int) -> tuple[int, bool]:
    """(the team whose rows and files a created team starts from, copied): a team made from scratch (no template)
    starts from the model team's hidden columns and files, never from its values (see add_created_teams)."""
    template, copy = project.team_source(tid) or (teamkits.MODEL_TEAM, False)
    return (teamkits.MODEL_TEAM if template is None else template), copy


def _blank_team(project: Project, tid: int) -> bool:
    """A team made from scratch: no template (older projects made them from the model team, kept as they were)."""
    source = project.team_source(tid)
    return source is not None and source[0] is None


def _next(table, column: str) -> int:
    if not _has(table, column):
        return 0
    return max((table.get(r, column) for r in table.records), default=0) + 1


def _clone(table, row, **values) -> list:
    new = list(row)
    for column, value in values.items():
        if _has(table, column):
            table.set(new, column, value)
    table.records.append(new)
    return new


def add_created_teams(db: Database, project: Project) -> int:
    """Rows of the teams the user created: a copy of the model team's rows (team, stadium, Rest of World link,
    formation, kits of year 0) under the new id; the squad comes from write_rosters (or the model's, when copied)."""
    created = project.created('team')
    if not created:
        return 0
    teams, kits, formations = db.table('teams'), db.table('teamkits'), db.table('formations')
    stadiums, row_links = _table(db, 'teamstadiumlinks'), _table(db, 'rowteamnationlinks')
    links = db.table('teamplayerlinks')
    pointing = _table(db, FORMATION_LINKS) is not None
    for tid in created:
        if teams.find(teamid=tid):
            raise BuildError('team_id_taken', str(tid))
        template, copy = _team_source(project, tid)
        blank = _blank_team(project, tid)  # its stadium and formation are the user's (write_team_stadiums/_formations)
        if not copy and not project.roster(tid):
            raise BuildError('team_too_few_players', str(tid))
        rows = teams.find(teamid=template) or teams.find(teamid=teamkits.MODEL_TEAM) or teams.records[:1]
        name = _shown_name(project.names('team', tid)) or f'Team {tid}'
        row = _clone(teams, rows[0], teamid=tid, assetid=tid, teamname=name[:30])
        if blank:  # the neutral values it starts with (the user's saved fields are written over them)
            for column, value in fields.TEAM_DEFAULTS.items():
                if _has(teams, column):
                    teams.set(row, column, value)
        for table in (row_links,) if blank else (stadiums, row_links):
            if table is not None and table.find(teamid=template):
                _clone(table, table.find(teamid=template)[0], teamid=tid)
        own = None if blank or pointing else formations.find(teamid=template)  # pointing: write_formation_links
        if own:
            _clone(formations, own[0], teamid=tid, formationid=_next(formations, 'formationid'))
        for r in [r for r in kits.records if kits.get(r, 'teamtechid') == template and kits.get(r, 'year') == 0]:
            _clone(kits, r, teamtechid=tid, teamkitid=_next(kits, 'teamkitid'))
        if copy and project.roster(tid) is None:  # the copied team's squad (the players are in both teams)
            key = _next(links, 'artificialkey')
            for r in [r for r in links.records if links.get(r, 'teamid') == template]:
                _clone(links, r, teamid=tid, artificialkey=key)
                key += 1
    return len(created)


def write_created_adboard_ids(db: Database, project: Project) -> int:
    """teams.adboardid of each created team that is not a copy: the board the game gives its league
    (adboards.GAME_TABLE, else adboards.DEFAULT_BOARD), not the board of the model team it was made from. Run after
    write_members, when every team is in its leagues."""
    teams, links = db.table('teams'), db.table('leagueteamlinks')
    if not _has(teams, 'adboardid'):
        return 0
    league_of = {}
    for r in links.records:
        league_of.setdefault(links.get(r, 'teamid'), links.get(r, 'leagueid'))
    count = 0
    for tid in project.created('team'):
        if _team_source(project, tid)[1]:
            continue  # a copy keeps the board of the team it copies
        for row in teams.find(teamid=tid):
            teams.set(row, 'adboardid', adboards.GAME_TABLE.get(league_of.get(tid), adboards.DEFAULT_BOARD))
            count += 1
    return count


def write_team_stadiums(db: Database, project: Project) -> int:
    """The stadium of each team the user moved (teamstadiumlinks: one row per team); a team without a row gets one."""
    chosen = project.all_team_stadiums()
    links = _table(db, 'teamstadiumlinks')
    if not chosen or links is None or not links.records:
        return 0
    stadiums, teams = db.table('stadiums'), db.table('teams')
    stadium_ids = {stadiums.get(r, 'stadiumid') for r in stadiums.records}
    team_ids = {teams.get(r, 'teamid') for r in teams.records}
    written = 0
    for tid, sid in sorted(chosen.items()):
        if tid not in team_ids or sid not in stadium_ids:
            continue  # a team left out of the patch, or a stadium the game no longer has
        rows = links.find(teamid=tid)
        for row in rows:
            links.set(row, 'stadiumid', sid)
        if not rows:
            _clone(links, links.records[0], teamid=tid, stadiumid=sid)
        written += 1
    return written


def _project_formation(project: Project, fid) -> tuple[int | None, dict | None]:
    """A formation id of a team: (the game's generic one it is or is based on, the project's drawing when it is one of
    the project's and in the patch; a hidden one: its base only)."""
    if not isinstance(fid, int) or fid <= fifa14.GAME_FORMATIONS:
        return fid, None
    shape = project.formation(fid)
    if shape is None:
        return None, None
    return shape['base'], (shape if fid in project.formations() else None)


def write_formations(db: Database, project: Project) -> int:
    """The formation each team got (field `formation` = one of the game's 33, or one of the project's: its base
    then its drawing): its own row takes the positions."""
    formations, teams = db.table('formations'), db.table('teams')
    generic = {formations.get(r, 'relativeformationid'): r for r in formations.records
               if formations.get(r, 'teamid') == -1}
    pointing = set(project.created('team')) if _table(db, FORMATION_LINKS) is not None else set()
    count = 0
    for tid, values in project.all_fields('team').items():
        base, shape = _project_formation(project, values.get('formation'))
        chosen = generic.get(base)
        if chosen is None or tid in pointing or not teams.find(teamid=tid):
            continue
        own = formations.find(teamid=tid)
        if own:
            for f in formations.fields:
                if f.name not in ('teamid', 'formationid'):
                    formations.set(own[0], f.name, formations.get(chosen, f.name))
            row = own[0]
        else:
            row = _clone(formations, chosen, teamid=tid, formationid=_next(formations, 'formationid'))
        if shape:  # a game team keeps its own row: the drawing goes there
            _draw(formations, row, shape)
        count += 1
    return count


def _draw(formations, row: list, shape: dict) -> None:
    """A formation row takes a drawing (f14mod.formation): its name and columns. The game shows the text
    Formation_FullName_<formationfullnameid> when that id is set (a copy of the generic 9 showed '4-3-3 Conservador',
    27/11/2026), the row's own name only with -1: the drawing's name needs -1."""
    for column, value in shape['columns'].items():
        if _has(formations, column):
            formations.set(row, column, value)
    if _has(formations, 'formationname'):
        formations.set(row, 'formationname', shape['name'])
    if _has(formations, 'formationfullnameid'):
        formations.set(row, 'formationfullnameid', -1)


def add_project_formations(db: Database, shapes: dict) -> dict:
    """One generic formation (team -1) per formation of the project (shapes: {id: drawing}, f14mod.formation), made
    from the game's one it is based on: {id: its row}. The created teams with it point at it (it is one of the 899
    the game takes, and the game offers it to every team like its own)."""
    formations = db.table('formations')
    generic = {formations.get(r, 'relativeformationid'): r for r in formations.records
               if formations.get(r, 'teamid') == -1}
    rows = {}
    for key, shape in shapes.items():
        model = generic.get(shape['base']) or next(iter(generic.values()), None)
        if model is None:
            continue
        rows[key] = _clone(formations, model, teamid=-1, formationid=_next(formations, 'formationid'))
        _draw(formations, rows[key], shape)
    return rows


FORMATION_LINKS = 'teamformationteamstylelinks'  # a team pointing at one of the game's generic formations


def write_formation_links(db: Database, project: Project, drawn: dict[int, list] | None = None) -> dict[int, list]:
    """Created teams point at one of the game's 33 generic formations instead of a row of their own (test FM4,
    27/11/2026: the game takes formations 1-899 only; when the user picks a formation in Edit teams the game itself
    writes this link): one teamformationteamstylelinks row each (formationid of the generic one, teamstyleid 0). The
    generic one: the formation the user chose, else the one of the team it was made from (the base of that team's own
    row, or that team's choice when it is a created team too), else the model team's.
    {team id: the generic formation's row}."""
    links = _table(db, FORMATION_LINKS)
    teams = db.table('teams')
    present = {teams.get(r, 'teamid') for r in teams.records}
    created = [t for t in project.created('team') if t in present]
    if links is None or not created:
        return {}
    formations = db.table('formations')
    generic = {formations.get(r, 'relativeformationid'): r for r in formations.records
               if formations.get(r, 'teamid') == -1}
    own = {formations.get(r, 'teamid'): formations.get(r, 'relativeformationid') for r in formations.records
           if formations.get(r, 'teamid') != -1}
    if not generic:
        return {}
    fallback = own.get(teamkits.MODEL_TEAM)
    if fallback not in generic:
        fallback = next(iter(generic))
    fields_of = project.all_fields('team')
    made = set(created)
    drawn = drawn or {}

    def base(tid: int, seen=()):
        """The generic formation id, or the id of a formation of the project (drawn)."""
        chosen = (fields_of.get(tid) or {}).get('formation')
        if chosen in drawn:
            return chosen
        chosen = _project_formation(project, chosen)[0]
        if chosen in generic:
            return chosen
        if tid not in made:  # a team of the game: its own row
            return own[tid] if own.get(tid) in generic else fallback
        template = _team_source(project, tid)[0]
        if template != tid and template not in seen:
            return base(template, (*seen, tid))
        return fallback

    bases = {tid: base(tid) for tid in created}
    pointed = {tid: drawn[b] if b in drawn else generic.get(b, generic[fallback]) for tid, b in bases.items()}
    raws = links.raw_records + [bytes(links.rec_size)] * (len(links.records) - len(links.raw_records))
    kept = [(r, raw) for r, raw in zip(links.records, raws) if links.get(r, 'teamid') not in pointed]
    links.records, links.raw_records = [r for r, _ in kept], [raw for _, raw in kept]
    for tid, row in sorted(pointed.items()):
        new = [0] * len(links.fields)
        for column, value in (('teamid', tid), ('formationid', formations.get(row, 'formationid')),
                              ('teamstyleid', 0), ('cddl', 0)):
            if _has(links, column):
                links.set(new, column, value)
        links.records.append(new)
        links.raw_records.append(bytes(links.rec_size))
    return pointed


def place_pointed_starters(db: Database, pointed: dict[int, list]) -> int:
    """The starters of a team pointing at a generic formation stand on its slots (a squad copied from a team with a
    row of its own may use others): a starter on a slot the formation lacks takes a free one. Starters moved."""
    if not pointed:
        return 0
    formations, links = db.table('formations'), db.table('teamplayerlinks')
    starters: dict[int, list] = {}
    for r in links.records:
        tid = links.get(r, 'teamid')
        if tid in pointed and links.get(r, 'position') < BENCH:
            starters.setdefault(tid, []).append(r)
    moved = 0
    for tid, rows in starters.items():
        free = [formations.get(pointed[tid], f'position{i}') for i in range(STARTERS)]
        wrong = []
        for r in rows:
            if links.get(r, 'position') in free:
                free.remove(links.get(r, 'position'))
            else:
                wrong.append(r)
        for r, slot in zip(wrong, free):
            links.set(r, 'position', slot)
            moved += 1
    return moved


def compact_formations(db: Database, project: Project, hidden_leagues=()) -> int:
    """The formations table as the game takes it (fifa14.MAX_FORMATIONS): a team that cannot be picked loses its row -
    hidden in the game, or with leagues that are all hidden by the user (hidden_leagues: write_visibility's; the leagues
    the game itself hides count as shown; a team with no league keeps it) -; the teams the game uses by their id
    keep it all the same (fifa14.GAME_USED_TEAMS); the generic ones (team -1) stay, and the
    rows get ids 1-N in their order (the teams' formations keep their content). More rows than the game takes:
    BuildError with how many too many (the user hides that many teams or leagues of the game that are not played)."""
    formations, teams, links = db.table('formations'), db.table('teams'), db.table('leagueteamlinks')
    hidden_leagues = set(hidden_leagues)
    leagues_of: dict[int, set] = {}
    for r in links.records:
        leagues_of.setdefault(links.get(r, 'teamid'), set()).add(links.get(r, 'leagueid'))
    playing = {t for t in (teams.get(r, 'teamid') for r in teams.records)
               if not leagues_of.get(t) or leagues_of[t] - hidden_leagues} - project.hidden_in_game('team')
    playing |= fifa14.GAME_USED_TEAMS  # the game uses them all the same (fifa14.GAME_USED_TEAMS)
    raws = formations.raw_records + [bytes(formations.rec_size)] * (len(formations.records) - len(formations.raw_records))
    kept = [(row, raw) for row, raw in zip(formations.records, raws)
            if formations.get(row, 'teamid') == -1 or formations.get(row, 'teamid') in playing]
    if len(kept) > fifa14.MAX_FORMATIONS:
        raise BuildError('too_many_formations', str(len(kept) - fifa14.MAX_FORMATIONS))
    formations.records, formations.raw_records = [r for r, _ in kept], [raw for _, raw in kept]
    new_id = {}
    for n, row in enumerate(formations.records, 1):
        new_id[formations.get(row, 'formationid')] = n
        formations.set(row, 'formationid', n)
    style_links = _table(db, 'teamformationteamstylelinks')  # the only other table naming a formation (empty in the game)
    if style_links is not None and _has(style_links, 'formationid'):
        for row in style_links.records:
            old = style_links.get(row, 'formationid')
            if old in new_id:
                style_links.set(row, 'formationid', new_id[old])
    return len(formations.records)


def lineup(rows: list[dict], positions: list[int]) -> list[dict]:
    """The squad (at most MAX_SQUAD: the rest stays out of the patch) with one starter in each slot of the
    formation: a starter whose slot the formation has keeps it; the other starters take the free slots in order;
    with fewer than 11 starters the next players step up. A starter left without a slot goes to the bench."""
    rows = [dict(r, slot=r.get('slot', RESERVE)) for r in rows][:fifa14.MAX_SQUAD]
    free = list(positions)
    placed = set()
    for i, r in enumerate(rows):
        if r['slot'] < BENCH and r['slot'] in free:
            free.remove(r['slot'])
            placed.add(i)
    for wanted in (lambda r: r['slot'] < BENCH, lambda r: True):  # other starters first, then anyone
        for i, r in enumerate(rows):
            if free and i not in placed and wanted(r):
                r['slot'] = free.pop(0)
                placed.add(i)
    for i, r in enumerate(rows):
        if i not in placed and r['slot'] < BENCH:
            r['slot'] = BENCH
    return rows


def write_rosters(db: Database, project: Project, pointed: dict[int, list] | None = None) -> int:
    """The squad of every team whose squad the user changed: its teamplayerlinks rows replaced (jersey number and
    lineup slot); a captain or taker outside the new squad becomes its last starter."""
    rosters = project.all_rosters()
    if not rosters:
        return 0
    teams, links, formations = db.table('teams'), db.table('teamplayerlinks'), db.table('formations')
    team_rows_of = {}
    for r in teams.records:
        team_rows_of.setdefault(teams.get(r, 'teamid'), r)
    formation_of = dict(pointed or {})  # a created team: the generic formation it points at
    for r in formations.records:
        formation_of.setdefault(formations.get(r, 'teamid'), r)
    # the squads replaced: their links go in one pass (a big project has hundreds of teams and thousands of links)
    replaced = {tid for tid in rosters if tid in team_rows_of}
    model_of = {}
    raws = links.raw_records + [bytes(links.rec_size)] * (len(links.records) - len(links.raw_records))
    kept, kept_raw = [], []
    for row, raw in zip(links.records, raws):
        tid = links.get(row, 'teamid')
        if tid in replaced:
            model_of.setdefault(tid, row)
        else:
            kept.append(row)
            kept_raw.append(raw)
    fallback = links.records[0] if links.records else None
    links.records, links.raw_records = kept, kept_raw
    key = _next(links, 'artificialkey')  # unique: every new link after the highest one kept
    count = 0
    for tid, rows in rosters.items():
        rows = [r for r in rows if not r.get('hidden')]  # hidden in this team: out of the patch, kept on the screen
        if tid not in replaced:
            continue
        team_row = team_rows_of[tid]
        own = formation_of.get(tid)
        positions = [formations.get(own, f'position{i}') for i in range(STARTERS)] if own else list(range(STARTERS))
        rows = lineup(rows, positions)
        if len(rows) < STARTERS:
            raise BuildError('team_too_few_players', str(tid))
        model = model_of.get(tid, fallback)
        for r in rows:
            new = list(model)
            for f in links.fields:  # the counters of a new link start at zero
                if f.type == 3 and f.name not in ('teamid', 'playerid', 'artificialkey', 'position', 'jerseynumber'):
                    links.set(new, f.name, max(0, f.rangelow))
            for column, value in (('teamid', tid), ('playerid', r['player']), ('artificialkey', key),
                                  ('position', r['slot']), ('jerseynumber', r.get('jersey') or 0),
                                  ('form', 3), ('prevform', 3)):
                if _has(links, column):
                    links.set(new, column, value)
            links.records.append(new)
            links.raw_records.append(bytes(links.rec_size))
            key += 1
        squad = {r['player'] for r in rows}
        starters = [r['player'] for r in rows if r['slot'] < BENCH]
        for column in ('captainid', *fifa14.TAKERS.values()):
            if _has(teams, column) and teams.get(team_row, column) not in squad:
                teams.set(team_row, column, starters[-1])
        count += 1
    return count


# ---- players ---------------------------------------------------------------------------------------------------

def add_created_players(db: Database, project: Project) -> int:
    """Rows of the players the user created: a copy of the row of the player each one starts from (a game player, or
    the model player) under the new id; names, values, face and teams come after (saved fields, write_rosters)."""
    created = project.created('player')
    if not created:
        return 0
    players = db.table('players')
    by_id = {players.get(r, 'playerid'): r for r in players.records}
    blank = project.blank_players()
    sources = project.player_sources()
    # made from scratch: the neutral values (his saved fields are written over them)
    neutral = {c: v for c, v in fields.player_blank_columns().items() if v is not None and _has(players, c)}
    for pid in created:
        if pid in by_id:
            raise BuildError('player_id_taken', str(pid))
        template = sources.get(pid) or fifa14.MODEL_PLAYER
        model = by_id.get(template) or by_id.get(fifa14.MODEL_PLAYER) or players.records[0]
        # never the names of the row it starts from (the model player's, or the copied player's): only his own
        by_id[pid] = _clone(players, model, playerid=pid, **{c: 0 for c in fields.NAME_FIELDS.values()})
        if pid in blank:
            for column, value in neutral.items():
                players.set(by_id[pid], column, value)
    return len(created)


def write_player_files(files: GameFiles, db: Database, project: Project, builder: 'PatchBuilder',
                       counted=None) -> dict:
    """The head of every player whose face the user chose (headclasscode 0 = his own face files, named after his id:
    copied from another game player or from the pack face kept in the project; 1 = the generic head of his look
    codes) and the photo of every player with a picture (heads/p<id>.dds). A part the chosen face does not bring is
    removed (PatchBuilder.remove), never left to the game's file of that id; unless the user filled it in with the
    game's generic eyes or hair (facefill: the face's `fill`, put as the game has them, the hair painted)."""
    players = db.table('players')
    rows = {players.get(r, 'playerid'): r for r in players.records}
    has_class = _has(players, 'headclasscode')
    counts = {'faces': 0, 'photos': 0}
    template = None  # faceconv's template files, read once the first face needs converting
    saved = project.all_fields('player')
    for n, (pid, values) in enumerate(saved.items()):
        if counted is not None:  # counted(done, total): the players gone through
            counted(n, len(saved))
        face, row = values.get('face'), rows.get(pid)
        if not face or row is None:
            continue
        if face['source'] == 'generic':
            if has_class:
                players.set(row, 'headclasscode', 1)
            continue
        if face['source'] == 'player':
            own = {kind: files.read(path.format(face['player'])) for kind, path in fifa14.PLAYER_FACE_FILES.items()}
        else:  # the project's files: linked into the patch, only the meshes are read (faceconv's check)
            own = project.player_stored_files(pid)
        own = {kind: data for kind, data in own.items() if data is not None and kind in fifa14.PLAYER_FACE_FILES}
        if not all(kind in own for kind in fifa14.FACE_REQUIRED):
            raise BuildError('player_face_missing', str(pid))
        filled: dict[str, bytes] = {}  # the game's generic eyes / hair the user chose for the parts the pack lacks
        if face['source'] == 'pack' and face.get('fill'):
            try:
                color = players.get(row, 'haircolorcode') if _has(players, 'haircolorcode') else None
                filled = facefill.parts(files, face['fill'], facefill.hair_rgb(color))
            except facefill.FillError as e:
                raise BuildError('player_face_fill', f'{pid}: {e}') from e
        if face['source'] != 'player' or face['player'] != pid:
            for kind, path in fifa14.PLAYER_FACE_FILES.items():
                if kind in filled:  # the game's own files are already in FIFA 14's format: never converted
                    builder.put(path.format(pid), filled[kind])
                elif kind in own:
                    builder.put(path.format(pid), own[kind])
                else:  # never the part the game has under his id (another face's): the face goes without it
                    builder.remove(path.format(pid))
            convertible = {k: v for k, v in own.items() if k not in filled}
            if face['source'] != 'player' and faceconv.face_needs_conversion(
                    {k: _bytes(v) for k, v in convertible.items() if k in faceconv.MESHES}):
                convertible = {k: _bytes(v) for k, v in convertible.items()}
                if template is None:
                    template = _face_template(files)
                builder.later('face', builder.name('player', pid, project),
                              builder.key('face', ('faceconv',), pid,
                                          *[x for k in sorted(convertible) for x in (k, convertible[k])]),
                              functools.partial(_converted_face, template, pid, convertible))
        if has_class:
            players.set(row, 'headclasscode', 0)
        counts['faces'] += 1
    for pid in project.with_picture('player', 'photo'):
        if pid not in rows:
            continue
        png_data = project.picture('player', pid, 'photo')[0]
        builder.later('photo', builder.name('player', pid, project),
                      builder.key('photo', ('teamkits', 'images'), pid, png_data),
                      functools.partial(_photo_files, files, pid, png_data))
        counts['photos'] += 1
    return {k: v for k, v in counts.items() if v}


def _face_template(files: GameFiles) -> dict[str, bytes]:
    """The game's files of faceconv.TEMPLATE that pack faces are converted on."""
    template = faceconv.game_template(files)
    if template is None:
        raise BuildError('face_template_missing', str(faceconv.TEMPLATE))
    return template


def _converted_face(template: dict[str, bytes], pid: int, own: dict[str, bytes]) -> dict[str, bytes]:
    """{game path: bytes} of the meshes of a pack face converted into FIFA 14's format (faceconv); the textures and
    the parts it lacks were already put / removed by write_player_files."""
    try:
        converted = faceconv.convert_face(template, own)
    except faceconv.FaceFormatError as e:
        raise BuildError('player_face_format', str(pid)) from e
    return {fifa14.PLAYER_FACE_FILES[kind].format(pid): converted[kind] for kind in faceconv.MESHES if own.get(kind)}


def _photo_files(files: GameFiles, pid: int, png_data: bytes) -> dict[str, bytes]:
    model = files.read(fifa14.PHOTO.format(pid)) or files.read(fifa14.PHOTO.format(fifa14.MODEL_PLAYER))
    picture = images.fit(images.decode_png(png_data), fifa14.PHOTO_SIZE)
    return {fifa14.PHOTO.format(pid): teamkits.dds_like(model, picture) if model else images.dds(picture)}


def _picture(project: Project, kind: str, oid: int, slot: str) -> Image.Image | None:
    found = project.picture(kind, oid, slot)
    return images.decode_png(found[0]) if found else None


def _team_color(db: Database, project: Project, tid: int, n: int) -> list[int]:
    saved = project.fields('team', tid).get(f'teamcolor{n}')
    if saved:
        return list(saved)
    teams = db.table('teams')
    rows = teams.find(teamid=tid)
    return [teams.get(rows[0], f'teamcolor{n}{c}') for c in 'rgb'] if rows else [128, 128, 128]


def _renamed(name: str, old: int, new: int) -> str | None:
    """The file name of team `old` with the id of team `new`; None when the name is not one of `old`'s."""
    if not re.search(rf'(?:^|_|^l){old}(?=[_.])', name):
        return None
    return re.sub(rf'(?<!\d){old}(?!\d)', str(new), name, count=1)


def team_files(files: GameFiles, db: Database, project: Project, builder: 'PatchBuilder') -> dict:
    """Crest, kit and minikit files of the teams the user changed or created, and the model's other files for a created
    team (warm-up; banners, flags and boards only for a copy: TEAM_CROWD_FILES); kit colors (read from the pictures) and collar go into its
    teamkits rows."""
    created = set(project.created('team'))
    all_kits = project.all_kits()
    teams = created | set(project.with_picture('team', 'crest')) | set(all_kits)
    for slot in crowd.SLOTS:  # a game team with crowd pictures of the user's
        teams |= set(project.with_picture('team', slot))
    teams = {t for t in teams if db.table('teams').find(teamid=t)}
    if not teams:
        return {}
    kits_table = db.table('teamkits')
    listed = [p for p in files.list('data/') if TEAM_COPIED_FILES.match(p) or TEAM_LOOKS.match(p)] if created else []
    counts = {'crests': 0, 'kits': 0, 'copied': 0}
    # the model's files of each (template, copy), found once: hundreds of created teams share a few templates
    model_files: dict[tuple[int, bool], list[tuple[str, str, str]]] = {}
    read_once: dict[str, bytes | None] = {}
    colors_of: list[tuple[list, Future]] = []  # (teamkits row, its colors being read from the kit's pictures)
    for tid in sorted(teams):
        team_name = builder.name('team', tid, project)
        template, copy = _team_source(project, tid) if tid in created else (tid, True)
        if tid in created:  # the model's files under the new id (and its crest and kits when the team is a copy)
            if (template, copy) not in model_files:
                model_files[template, copy] = [
                    (path, *path.rsplit('/', 1)) for path in listed
                    if (copy or not (TEAM_LOOKS.match(path) or TEAM_CROWD_FILES.match(path)))
                    and _renamed(path.rsplit('/', 1)[1], template, template)]
            for path, folder, name in model_files[template, copy]:
                new_name = _renamed(name, template, tid)
                if new_name:
                    if path not in read_once:
                        read_once[path] = files.read(path)
                    builder.put(f'{folder}/{new_name}', read_once[path])
                    counts['copied'] += 1
        # the pictures are decoded by the picture jobs (in the pool), not here: a big project has thousands
        crest = _LazyPicture.of(_png(project, 'team', tid, 'crest'), images.decode_png)
        plain = tid in created and (not copy or project.fields('team', tid).get('plain_crest') == 1)
        if crest is None and plain:  # made from scratch, or a copy whose copied crest was removed
            names = with_derived_names('team', project.names('team', tid))
            crest = teamkits.plain_crest(_shown_name(names, 'abbr3'), _team_color(db, project, tid, 1),
                                         _team_color(db, project, tid, 2))
        if crest is not None:
            builder.later('crest', team_name, builder.key('crest', ('teamkits',), tid, template, _keyed(crest)),
                          functools.partial(_crest_files, files, crest, tid, template))
            counts['crests'] += 1
        else:
            crest = _LazyPicture.of(files.read(teamkits.CREST_FILE.format('crest', template)), images.decode_dds)
        configs = dict(all_kits.get(tid, {}))
        if tid in created and not copy:  # made from scratch: generic kits until the user picks others
            c1, c2 = _team_color(db, project, tid, 1), _team_color(db, project, tid, 2)
            defaults = {0: {'source': 'generic', 'model': teamkits.DEFAULT_MASKS[0], 'colors': [c1, c2]},
                        1: {'source': 'generic', 'model': teamkits.DEFAULT_MASKS[1], 'colors': [c2, c1]},
                        2: {'source': 'game', 'team': teamkits.GENERIC_GOALKEEPER, 'kind': 2}}
            for kind, default in defaults.items():
                own = configs.get(kind)
                if own is None or own.get('source') == 'keep':  # 'keep' = the default kit with the user's print
                    configs[kind] = {**default, **{k: v for k, v in (own or {}).items() if k != 'source'}}
        kit_rows = {kits_table.get(r, 'teamkittypetechid'): r for r in kits_table.records
                    if kits_table.get(r, 'teamtechid') == tid and kits_table.get(r, 'year') == 0}
        for kind, config in sorted(configs.items()):
            pics = {name: p for name in ('jersey', 'shorts', 'crest')
                    if (p := _png(project, 'team', tid, f'kit{kind}_{name}')) is not None}  # PNG bytes
            keep = config.get('source') == 'keep'  # only the name and numbers change
            if not keep:
                mini = _png(project, 'team', tid, f'kit{kind}_mini')
                builder.later('kit', team_name,
                              builder.key('kit', ('teamkits',), tid, kind, template, config, _keyed(crest),
                                          sorted(pics), *[pics[n] for n in sorted(pics)], mini),
                              functools.partial(_kit_files, files, tid, kind, template, config, crest, pics, mini))
            row = kit_rows.get(kind)
            if row is None and keep:
                continue  # nothing to print on: the team has no such kit
            if row is None:  # a kit type the team did not have
                model = kit_rows.get(0) or next((r for r in kits_table.records
                                                 if kits_table.get(r, 'teamtechid') == template), kits_table.records[0])
                row = _clone(kits_table, model, teamtechid=tid, teamkitid=_next(kits_table, 'teamkitid'),
                             teamkittypetechid=kind, year=0)
            if config.get('source') == 'game':
                _copy_kit_colors(kits_table, row, config['team'], config.get('kind', kind))
            elif not keep:
                shown_pics = {n: pics[n] for n in ('jersey', 'shorts') if n in pics}
                colors_of.append((row, builder.value(
                    builder.key('kit-colors', ('teamkits',), kind, config, sorted(shown_pics),
                                *[shown_pics[n] for n in sorted(shown_pics)]),
                    functools.partial(_kit_colors, files, config, kind, shown_pics))))
            if config.get('collar') is not None and _has(kits_table, 'jerseycollargeometrytype'):
                kits_table.set(row, 'jerseycollargeometrytype', int(config['collar']))
            shown = {k: v for k, v in (config.get('print') or {}).items() if v is not None}
            fonts = {key: kits_table.get(row, column) for key, column in teamkits.PRINT.items()
                     if not isinstance(column, tuple) and _has(kits_table, column)}  # what the kit's row has already
            # the project's fonts under their ids of the patch
            teamkits.apply_print(kits_table, row, {**shown, **project.patch_print({**fonts, **shown})})
            counts['kits'] += 1
        # the crowd's flags and banner (f14mod.crowd): the user's pictures over the team's (or its model's) own; a team
        # made from scratch or imported without them gets flags drawn from its crest and colors
        plain_crowd = tid in created and not copy
        crowd_flags = [_png(project, 'team', tid, slot) for slot in crowd.FLAG_SLOTS]
        if plain_crowd or any(f is not None for f in crowd_flags):
            colors = [_team_color(db, project, tid, 1), _team_color(db, project, tid, 2)] if plain_crowd else None
            builder.later('flag', team_name,
                          builder.key('crowd', ('crowd', 'teamkits'), tid, template, plain_crowd, colors,
                                      _keyed(crest) if plain_crowd else None, *crowd_flags),
                          functools.partial(_crowd_flag_files, files, tid, template, plain_crowd, crest, colors, crowd_flags))
        banner = _png(project, 'team', tid, crowd.BANNER_SLOT)
        if banner is not None:
            builder.later('flag', team_name, builder.key('crowd-banner', ('crowd', 'teamkits'), tid, template, banner),
                          functools.partial(_crowd_banner_files, files, tid, template, banner))
    for row, future in colors_of:
        for prefix, color in future.result().items():
            for c, v in zip('rgb', color):
                if _has(kits_table, f'{prefix}{c}'):
                    kits_table.set(row, f'{prefix}{c}', int(v))
    return counts


def _copy_kit_colors(kits_table: Table, row: list, team: int, kind: int) -> None:
    """The colors of a kit that is a game team's own: the ones of that team's row."""
    own = next((r for r in kits_table.records if kits_table.get(r, 'teamtechid') == team
                and kits_table.get(r, 'teamkittypetechid') == kind and kits_table.get(r, 'year') == 0), None)
    for column in (f'{prefix}{c}' for prefix in teamkits.KIT_COLORS for c in 'rgb'):
        if own is not None and _has(kits_table, column):
            kits_table.set(row, column, kits_table.get(own, column))


def _kit_colors(files: GameFiles, config: dict, kind: int, pngs: dict[str, bytes]) -> dict[str, list[int]]:
    """The database colors of an uploaded or generic kit. The game picks the referee's kit by them."""
    if config.get('source') == 'generic':
        pictures = teamkits.textures(teamkits.kit_file(files, config, kind, teamkits.MODEL_TEAM, None, {}))
    else:
        pictures = {name: images.decode_png(data) for name, data in pngs.items()}
    return teamkits.kit_colors(pictures.get('jersey'), pictures.get('shorts'))


def _crowd_flag_files(files: GameFiles, tid: int, template: int, plain: bool, crest, colors, pngs: list) -> dict[str, bytes]:
    """flag_<team>.rx3: each flag the user's picture, else the team's (or its model's) own, else drawn."""
    own = [] if plain else crowd.team_flags(files, tid, template)
    crest_image = _image(crest) if plain else None
    pictures = []
    for i, data in enumerate(pngs):
        if data is not None:
            pictures.append(images.decode_png(data))
        elif i < len(own):
            pictures.append(own[i])
        else:
            c1, c2 = colors or ([255, 255, 255], [0, 0, 0])
            pictures.append(crowd.draw_flag(i, crest_image, c1, c2))
    data = crowd.flag_file(files, tid, template, pictures)
    return {crowd.FLAG.format(tid): data} if data is not None else {}


def _crowd_banner_files(files: GameFiles, tid: int, template: int, png: bytes) -> dict[str, bytes]:
    data = crowd.banner_file(files, tid, template, images.decode_png(png))
    return {crowd.BANNER.format(tid): data} if data is not None else {}


class _LazyPicture:
    """A picture decoded on first use, once, by whichever picture job needs it first (the crest of a team is used by
    its crest job and by each of its kits)."""

    def __init__(self, data: bytes, decode):
        self.data, self._decode = data, decode
        self._image: Image.Image | None = None
        self._lock = threading.Lock()

    @classmethod
    def of(cls, data: bytes | None, decode) -> '_LazyPicture | None':
        return None if data is None else cls(data, decode)

    def image(self) -> Image.Image:
        with self._lock:
            if self._image is None:
                self._image = self._decode(self.data)
            return self._image


def _png(project: Project, kind: str, oid: int, slot: str) -> bytes | None:
    """The PNG bytes of a picture of the project (decoded later, in the picture job)."""
    found = project.picture(kind, oid, slot)
    return found[0] if found else None


def _keyed(picture):
    """What a cache key takes of a picture: the file bytes of a lazy one, the pixels of a drawn one."""
    return picture.data if isinstance(picture, _LazyPicture) else picture


def _image(picture) -> Image.Image | None:
    return picture.image() if isinstance(picture, _LazyPicture) else picture


def _crest_files(files: GameFiles, crest, tid: int, template: int) -> dict[str, bytes]:
    return teamkits.crest_files(files, _image(crest), tid, template)


def _kit_files(files: GameFiles, tid: int, kind: int, template: int, config: dict, crest, pngs: dict,
               mini_png: bytes | None) -> dict[str, bytes]:
    """The kit file and the minikit of one kit of a team (the pictures decoded here, in the picture pool). Without
    colors of its own, the minikit takes the average color of the user's jersey picture."""
    pics = {name: images.decode_png(data) for name, data in pngs.items()}
    tint = config if config.get('colors') or 'jersey' not in pics else {
        **config, 'colors': [list(pics['jersey'].convert('RGB').resize((1, 1)).getpixel((0, 0)))]}
    mini = images.decode_png(mini_png) if mini_png is not None else None
    crest_image = _image(crest)
    return {teamkits.KIT_FILE.format(tid, kind): teamkits.kit_file(files, config, kind, template, crest_image, pics),
            teamkits.MINIKIT.format(kind, tid): teamkits.minikit(files, tint, kind, template, mini)}


def write_adboards(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The advertising boards (f14mod.adboards): the game's boards the user edited (their own files, so they change
    wherever the game shows them), the boards the user created that teams and leagues use (each written once) and the
    stadium script that gives each team and league its board. A link to a board that has nothing to show (a created
    board without a picture or left out of the patch, a game board the game lacks) is left out. Teams and leagues the
    patch does not have keep their row in the script's tables: harmless."""
    created = set(project.created('adboard'))
    with_picture = set(project.with_picture('adboard', ADBOARD_PICTURE))
    game_boards = set(adboards.game_boards(files))
    edited_game = sorted(b for b in with_picture - created if b in game_boards)

    def shown(board: int) -> bool:
        return board in with_picture if board in created else board in game_boards

    teams = {t: b for t, b in project.all_adboard_links('team').items() if shown(b)}
    leagues = {lg: b for lg, b in project.all_adboard_links('league').items() if shown(b)}
    if not teams and not leagues and not edited_game:
        return None
    if teams or leagues:
        game_script = files.read(adboards.SCRIPT)
        if game_script is None:
            raise BuildError('adboard_script', adboards.SCRIPT)
        try:
            builder.put(adboards.SCRIPT, adboards.script(game_script, teams, leagues))
        except adboards.AdboardError as e:
            raise BuildError('adboard_script', str(e)) from e
    own = sorted(b for b in set(teams.values()) | set(leagues.values()) if b in created)
    if own:
        try:
            model = adboards.model_file(files)
        except FileNotFoundError as e:
            raise BuildError('adboard_model', str(e)) from e
    for board in own + edited_game:
        png = project.picture('adboard', board, ADBOARD_PICTURE)[0]
        name = (project.fields('adboard', board).get('name') or '').strip() or str(board)
        path = adboards.FILE.format(board) if board in created else adboards.GAME_FILE.format(board)
        base = model if board in created else files.read(path)  # a game board keeps its own file's layout
        builder.later('adboard', name, builder.key('adboard', ('adboards', 'teamkits'), path, png, base),
                      functools.partial(_adboard_files, base, path, png))
    return {'boards': len(own), 'game_boards': len(edited_game), 'teams': len(teams), 'leagues': len(leagues)}


CHANT_EVENTS = 'audiodata/chants/crowdevent/chants_events.xml'
CHANT_BANKS = 'audiodata/chants/chants/'
ASSET_INDEX = 'audiodata/moduledefs/assetindex.xml'
_CHANT_BANK_ENTRY = re.compile(r'<AssetDescription Name="Install" Type="EAAudioSampleBank">\s*'
                               r'<AssetAttribute Name="Path" Value="audiodata/chants/chants" />\s*'
                               r'<AssetAttribute Name="BankName" Value="([^"]+)" />\s*</AssetDescription>', re.I)


def _chant_group_keys(files: GameFiles) -> dict[str, tuple[int, int]]:
    """{sample group: (group key, sfx_team_id parameter key)} of the game's chant events."""
    data = files.read(CHANT_EVENTS)
    if data is None:
        raise BuildError('chant_index', CHANT_EVENTS)
    out = {}
    try:
        for bank in ElementTree.fromstring(data).iter('GraffitiBank'):
            params = bank.findall('SelectionParm')
            if len(params) == 1 and params[0].get('Name') == 'sfx_team_id':
                out[bank.get('SampleGroupName')] = (int(bank.get('SampleGroupKey'), 0),
                                                    int(params[0].get('SampleParameterKey'), 0))
    except (ElementTree.ParseError, TypeError, ValueError) as e:
        raise BuildError('chant_index', str(e)) from e
    return out


def write_chants(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The teams' crowd chants (f14mod.chants, chantbank): banks of the patch's own (chants_<n> after the game's,
    each group with up to chantbank.MAX_ROWS rows; more teams = more banks), listed in assetindex.xml after the game's
    banks; the game's banks stay as they are. A team's recordings go into the groups the user picked for each; a team
    is selected by its id (sfx_team_id: the team id, which is also the asset id of the teams the Studio makes)."""
    teams = {}
    for tid, items in project.all_team_chants().items():
        rows = {g: [c for c in items if g in chants.groups_of(c['meta'])] for g in chants.GROUPS}
        rows = {g: v[:chantbank.MAX_ROWS] for g, v in rows.items() if v}
        if rows:
            teams[tid] = rows
    if not teams:
        return None
    keys = _chant_group_keys(files)
    index_xml = files.read(ASSET_INDEX)
    if index_xml is None:
        raise BuildError('chant_index', ASSET_INDEX)
    text = index_xml.decode('utf-8-sig')
    entries = list(_CHANT_BANK_ENTRY.finditer(text))
    if not entries:
        raise BuildError('chant_index', ASSET_INDEX)
    taken = {m.group(1).lower() for m in entries}
    sample_id = chantbank.FIRST_SAMPLE_ID
    for name in taken:
        found = chantbank.sample_ids(files.read(f'{CHANT_BANKS}{name}.sbr') or b'')
        sample_id = max([sample_id, *(s + 1 for s in found)])

    banks: list[dict[int, dict[str, list[dict]]]] = []  # each: {team: {group: recordings}}
    for tid in sorted(teams):
        rows = {g: v for g, v in teams[tid].items() if g in keys}
        if not rows:
            continue
        for bank in banks:
            if all(sum(len(t.get(g, ())) for t in bank.values()) + len(v) <= chantbank.MAX_ROWS
                   for g, v in rows.items()):
                bank[tid] = rows
                break
        else:
            banks.append({tid: rows})
    if not banks:
        return None
    number, names, recordings = 1, [], 0
    for bank in banks:
        while f'chants_{number:02d}' in taken:
            number += 1
        name = f'chants_{number:02d}'
        taken.add(name)
        names.append(name)
        files_in, offsets = [], {}  # one copy of a recording per team of the bank
        for tid, rows in bank.items():
            for items in rows.values():
                for c in items:
                    if (tid, c['digest']) not in offsets:
                        data = project.file_bytes(c['file'])
                        if data is None:
                            raise BuildError('chant_file', c['id'])
                        offsets[(tid, c['digest'])] = len(files_in)
                        files_in.append(chants.check(data))
        stream, starts = chantbank.stream(files_in)
        groups = []
        for group in sorted({g for rows in bank.values() for g in rows}):
            entry = chantbank.Group(group, *keys[group])
            for tid, rows in bank.items():
                if group in rows:
                    entry.teams[tid] = []
                    for c in rows[group]:
                        entry.teams[tid].append((starts[offsets[(tid, c['digest'])]], sample_id))
                        sample_id += 1
            groups.append(entry)
        try:
            builder.put(f'{CHANT_BANKS}{name}.sbr', chantbank.index(chantbank.bank_id(name), groups))
        except chantbank.BankError as e:
            raise BuildError('chant_index', str(e)) from e
        builder.put(f'{CHANT_BANKS}{name}.sbs', stream)
        recordings += len(files_in)
    last = entries[-1]
    indent = text[text.rfind('\n', 0, last.start()) + 1:last.start()]
    nl = '\r\n' if '\r\n' in text else '\n'
    added = ''.join(f'{nl}{indent}<AssetDescription Name="Install" Type="EAAudioSampleBank">{nl}'
                    f'{indent}  <AssetAttribute Name="Path" Value="audiodata/chants/chants" />{nl}'
                    f'{indent}  <AssetAttribute Name="BankName" Value="{name}" />{nl}'
                    f'{indent}</AssetDescription>' for name in names)
    text = text[:last.end()] + added + text[last.end():]
    bom = b'\xef\xbb\xbf' if index_xml.startswith(b'\xef\xbb\xbf') else b''
    builder.put(ASSET_INDEX, bom + text.encode('utf-8'))
    return {'teams': sum(len(b) for b in banks), 'recordings': recordings, 'banks': names}


def write_dressings(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The stadium dressings (f14mod.dressing): the fallbacks in the stadium script (after the boards, which may have
    written it already), the transparent dressing and the dressing of every stadium with a picture of the user's. Only
    when the patch brings stadiums (created ones, or a game stadium with another 3D: models made for other patches use
    the dressing part where the game's stadiums do not) or a dressing. A script without the game's dressing path is
    left alone, unless a stadium has a dressing to show."""
    stadiums = sorted(project.with_picture('stadium', dressing.SLOT))
    if not stadiums and not project.created('stadium') and not project.with_stadium_scene():
        return None
    current = builder.read(dressing.SCRIPT) or files.read(dressing.SCRIPT)
    if current is None:
        if stadiums:
            raise BuildError('dressing_script', dressing.SCRIPT)
        return None
    try:
        changed = dressing.script(current)
    except dressing.DressingError as e:
        if stadiums:
            raise BuildError('dressing_script', str(e)) from e
        return None
    try:
        model = dressing.model_file(files)
    except (FileNotFoundError, ValueError) as e:
        raise BuildError('dressing_model', str(e)) from e
    builder.put(dressing.SCRIPT, changed)
    builder.put(dressing.NONE_FILE, dressing.none_file(model))
    for sid in stadiums:
        found = project.picture('stadium', sid, dressing.SLOT)
        if found is None:
            continue
        png = found[0]
        path = dressing.FILE.format(sid)
        builder.later('stadium', builder.name('stadium', sid, project),
                      builder.key('dressing', ('dressing', 'teamkits'), path, png, model),
                      functools.partial(_dressing_files, model, path, png))
    return {'stadiums': len(stadiums)}


def _dressing_files(model: bytes, path: str, png: bytes) -> dict[str, bytes]:
    return {path: dressing.dressing_file(model, png)}


def write_menus(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The game's menus (f14mod.menus): the layout with the user's changes and the pictures of its items. Their names
    go with the language texts (language_edits). What was written, or None."""
    edits = project.menu_edits(menus.MAIN)
    pictures = project.menu_pictures(menus.MAIN)
    if not edits and not pictures:
        return None
    layout = menus.LAYOUTS[menus.MAIN]
    raw = files.read(layout)
    if raw is None:
        raise BuildError('menu_layout', layout)
    xml = raw.decode('ascii')
    try:
        edits = menus.clean_edits(edits, xml)  # the rules of now over edits saved before them
    except (menus.MenuError, ValueError, TypeError):
        pass
    try:
        copied = menus.with_copies(xml, edits)
    except (menus.MenuError, ValueError) as e:
        raise BuildError('menu_layout', str(e)) from e
    animated = menus.animated_items(copied)  # and the copies
    pages = menus.page_items(copied)
    has_file = lambda n: files.exists(menus.TILE_FILE.format(n))  # noqa: E731
    with_picture = set()
    page_pictures = set()
    done = {'pictures': 0}
    for slot in pictures:
        png = project.picture(MENU_KIND, menus.MAIN, slot)
        if png is None:
            continue
        if slot.startswith(MENU_ANIMATED):
            iid = slot[len(MENU_ANIMATED):]
            item = animated.get(iid)
            if item is None:
                continue
            template = files.read(menus.TILE_FILE.format(menus.own_template(item, has_file)))
            path = menus.TILE_FILE.format(menus.ANIMATED_FILE.format(*iid.split(':', 1)))
            with_picture.add(iid)
        elif slot.startswith(MENU_PAGE):
            ref = slot[len(MENU_PAGE):]
            if ref not in pages:
                continue
            item, page = pages[ref]
            name = menus.page_template(item, page, has_file)
            template = files.read(menus.TILE_FILE.format(name))
            pid = ref.split(':', 1)[0]
            path = menus.TILE_FILE.format(menus.PAGE_FILE.format(pid, page['tile'], page['n']))
            page_pictures.add(ref)
        else:
            path = menus.TILE_FILE.format(slot[len(MENU_PICTURE):])
            template = files.read(path)
        if template is None:
            continue
        builder.later('menu', slot, builder.key('menu', ('menus', 'images'), path, png[0], template),
                      functools.partial(_menu_picture, template, path, png[0]))
        done['pictures'] += 1
    try:
        new = menus.apply(xml, edits, with_picture, page_pictures)
    except (menus.MenuError, ValueError) as e:
        raise BuildError('menu_layout', str(e)) from e
    if new != xml:
        builder.put(layout, new.encode('ascii'))
        done['layout'] = layout
    return done


def _menu_picture(template: bytes, path: str, png: bytes) -> dict[str, bytes]:
    return {path: menus.tile_file(template, png)}


def write_interface(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The interface's pictures the user replaced (f14mod.interface). What was written, or None."""
    slots = project.interface_pictures()
    if not slots:
        return None
    known = {p.slot for p in interface.catalog(files)}  # a picture this game folder does not have is left out
    done = 0
    for slot in slots:
        png = project.picture(UI_KIND, UI_ID, slot) if slot in known else None
        if png is None:
            continue
        raw = files.read(interface.source(slot))
        builder.later('interface', slot.rsplit('/', 1)[1],
                      builder.key('interface', ('interface', 'menus', 'images', 'big'), slot, png[0], raw),
                      functools.partial(_interface_picture, raw, slot, png[0]))
        done += 1
    return {'pictures': done} if done else None


def write_game_patches(files: GameFiles, project: Project, builder: 'PatchBuilder') -> list[str]:
    """The game patches switched on in the Patches screen (Project.game_patches). Which were written. Run after the
    adboards and the dressings, which may have written the stadium script already."""
    done = []
    if project.game_patches().get('custom_scoreboard'):
        # Loose files: write() redirects their records in the archive indexes.
        for paths, data in ((overlays.SCOREBOARD_PATHS, overlays.scoreboard()),
                            (cards.PATHS, cards.overlay()),
                            (substitution.PATHS, substitution.overlay()),
                            (comparisons.PATHS, comparisons.overlay()),
                            (player_highlight.PATHS, player_highlight.overlay()),
                            *(([path], name_bars.overlay(right)) for right, path in name_bars.PATHS.items()),
                            *broadcast.overlays()):
            for path in paths:
                builder.put(path, data)
        done.append('custom_scoreboard')
    if project.game_patches().get('close_up_heads'):
        current = builder.read(closeup.SCRIPT) or files.read(closeup.SCRIPT)
        if current is None:
            raise BuildError('close_up_script', closeup.SCRIPT)
        try:
            builder.put(closeup.SCRIPT, closeup.script(current))
        except closeup.CloseUpError as e:
            raise BuildError('close_up_script', str(e)) from e
        done.append('close_up_heads')
    options = [name for name in crashlog.OPTIONS if project.game_patches().get(name)]
    if options:
        library = crashlog.library()
        if library is None:
            raise BuildError('crash_log_missing')
        builder.put(crashlog.PATH, library)
        builder.put(crashlog.OPTIONS_PATH, crashlog.options_file(options))
        done += options
    return done


def _interface_picture(raw: bytes, slot: str, png: bytes) -> dict[str, bytes]:
    try:
        return {slot: interface.patch_file(raw, slot, png)}
    except (KeyError, *images.UNREADABLE) as e:
        raise BuildError('interface_picture', slot) from e


def _adboard_files(model: bytes, path: str, png: bytes) -> dict[str, bytes]:
    return {path: adboards.board_file(model, png)}


def shift_birthdates(db: Database, project: Project, years: int) -> int:
    """The birth dates the user typed or imported (players with a saved birthdate) moved `years` earlier, so the game,
    which counts ages from fifa14.GAME_AGE_YEAR, sees today's ages; the game's own players keep theirs."""
    if years <= 0:
        return 0
    typed = {pid for pid, values in project.all_fields('player').items() if values.get('birthdate')}
    if not typed:
        return 0
    players = db.table('players')
    count = 0
    for r in players.records:
        if players.get(r, 'playerid') in typed:
            players.set(r, 'birthdate', fifa14.years_earlier(players.get(r, 'birthdate'), years))
            count += 1
    return count


def write_database(files: GameFiles, project: Project, builder: 'PatchBuilder', part=None,
                   birthdate_years: int = 0) -> dict | None:
    """The database with the project's fields, created entities and league teams, loose (with its meta file).
    part(code, done=0, total=0): what it is doing (DATABASE_PARTS; 'faces' also counts the players).
    birthdate_years: how many years earlier the typed birth dates go (shift_birthdates; 0 = as typed)."""
    part = part or (lambda *_, **__: None)
    has_created = bool(project.created('country') or project.created('league') or project.created('team')
                       or project.created('player') or project.created('stadium'))
    hiding = any(project.hidden_in_game(kind) for kind in ('country', 'league', 'team'))
    team_work = project.all_rosters() or project.all_kits() or project.with_picture('team', 'crest') \
        or project.with_picture('player', 'photo') or project.all_team_stadiums()
    equipment_work = bool(project.created('boot') or project.created('ball') or named_game_boots(project))
    if not any(project.all_fields(kind) for kind in ID_COLUMNS) and not has_created and not project.all_members() \
            and not hiding and not team_work and not equipment_work:
        return None
    part('read')
    meta_raw, raw = files.read(fifa14.META), files.read(DATABASE)
    if meta_raw is None or raw is None:
        raise ValueError('database not found')
    db = Database(raw, t3db.load_meta(meta_raw))
    part('created')
    created = add_created(db, project)
    if new_teams := add_created_teams(db, project):
        created['team'] = new_teams
    if new_players := add_created_players(db, project):
        created['player'] = new_players
    part('fields')
    result = apply_database(db, project)
    result['created'] = created
    if aged := shift_birthdates(db, project, birthdate_years):
        result['birthdates_moved'] = aged
    pointed: dict[int, list] = {}

    def formations_and_links() -> int:
        drawn = add_project_formations(db, project.formations())
        count = write_formations(db, project)
        pointed.update(write_formation_links(db, project, drawn))
        return count

    def rosters() -> int:
        count = write_rosters(db, project, pointed)
        place_pointed_starters(db, pointed)
        return count

    for key, code, make in (
            ('formations', 'rosters', formations_and_links),
            ('rosters', None, rosters),
            ('team_stadiums', None, lambda: write_team_stadiums(db, project)),
            ('team_files', 'kits', lambda: team_files(files, db, project, builder)),
            ('player_files', 'faces', lambda: write_player_files(
                genericparts.overlay(files, project), db, project, builder, lambda done, total: part('faces', done, total)))):
        if code:
            part(code)
        if value := make():
            result[key] = value
    part('links')
    if rows := write_equipment_rows(db, project):
        result['equipment'] = rows
    result['league_links'] = write_members(db, project)
    national = write_national_teams(files, db, project, builder)
    if national:
        result['national_teams'] = national
    write_created_adboard_ids(db, project)
    visibility = write_visibility(db, project, set((national or {}).get('lost', ())))
    if visibility:
        result['visibility'] = visibility
    compact_formations(db, project, (visibility or {}).get('hidden_leagues', ()))
    part('save')
    builder.put(DATABASE, db.build())
    builder.put(fifa14.META, meta_raw)
    return result


def _game_ids(files: GameFiles, table: str, column: str) -> set[int]:
    meta, raw = files.read(fifa14.META), files.read(DATABASE)
    if meta is None or raw is None:
        raise ValueError('database not found')
    rows = _table(Database(raw, t3db.load_meta(meta)), table)
    return {rows.get(r, column) for r in rows.records} if rows is not None else set()


def write_tournaments(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The competition files with the project's tournaments, the calendar's first year and the trophies, over the
    database this patch has (its leagues and teams): the summary (written, skipped with the reason, hidden). None when
    the project changes no tournament."""
    if not tournament_files.changes(project):
        return None
    rows, ini = compdata.read(files), files.read(compdata.SETTINGS)
    if rows is None or ini is None:  # an installation without the competition engine's files
        return {'written': [], 'hidden': 0, 'skipped': [
            {'id': oid, 'code': 'no_competition_files', 'detail': ''} for oid in project.created('tournament')]}
    raw, meta = builder.read(DATABASE) or files.read(DATABASE), files.read(fifa14.META)
    leagues, teams = tournaments.read_leagues(Database(raw, t3db.load_meta(meta)))
    made = tournament_files.make(rows, project, leagues, teams, getattr(project, 'international', None))
    for name, data in made.pop('files').items():
        builder.put(compdata.COMPDATA + name, data)
    year = tournaments.config(project)['year']
    if (new_ini := tournament_files.with_year(ini, year)) != ini:
        builder.put(compdata.SETTINGS, new_ini)
    for oid in made['written']:
        own = project.picture('tournament', oid, tournament_files.TROPHY)
        source = project.fields('tournament', oid).get('trophy_from') or tournament_files.DEFAULT_TROPHY
        for pattern in (*(() if own else tournament_files.TROPHY_PICTURES), *tournament_files.TROPHY_MODEL):
            data = files.read(pattern.format(source)) or files.read(pattern.format(tournament_files.DEFAULT_TROPHY))
            if data is not None:
                builder.put(pattern.format(oid), data)
        if own:
            builder.later('tournament', builder.name('tournament', oid, project),
                          builder.key('trophy', ('images',), oid, own[0], tournament_files.TROPHY_PICTURES),
                          functools.partial(_trophy_files, oid, own[0]))
    return made


def _trophy_files(oid: int, png_data: bytes) -> dict[str, bytes]:
    return {pattern.format(oid): images.league_from_picture(png_data, size)
            for pattern, size in tournament_files.TROPHY_PICTURES.items()}


def write_stadiums(files: GameFiles, project: Project, builder: 'PatchBuilder') -> int:
    """The files of the stadiums the user created (f14mod.stadium_files): scene and menu pictures under their id;
    and the game's stadiums the user changed: the folder given to them (their 3D) and their menu pictures. The light and
    sky of the new ones go in the game's rendering settings, where their coaches stand in its attribute database."""
    # each stadium in the picture pool (its scene is hundreds of MB to read and its menu pictures are drawn): the
    # 'images' step shows them; no build cache (the scene is the user's own files, read as they are)
    created = project.created('stadium')
    for sid in created:
        builder.later('stadium', builder.name('stadium', sid, project), None,
                      functools.partial(stadium_files.patch_files, files, project, sid))
    seated = [sid for sid, values in project.all_fields('stadium').items() if values.get(bench_seats.FIELD)]
    changed = set().union(project.with_stadium_scene(), seated, *(project.with_picture('stadium', stadium_files.picture_slot(v))
                                                          for v in stadium_files.PICTURE_VARIANTS)) - set(created)
    for sid in sorted(changed):
        builder.later('stadium', builder.name('stadium', sid, project), None,
                      functools.partial(stadium_files.game_stadium_files, files, project, sid))
    lighting = stadium_files.lighting_patch(files, project)
    if lighting is not None:
        builder.put(rendercdb.PATCH, lighting)
    for path, data in technical_areas.patch(files, project).items():
        builder.put(path, data)
    return len(created) + len(changed)


def named_game_boots(project: Project) -> list[int]:
    """The game's boots the user named (they join the edit player screen's list)."""
    return [c for c in project.edited('boot') if (project.fields('boot', c).get('name') or '').strip()]


def write_equipment_rows(db: Database, project: Project) -> dict:
    """The rows the game lists boots and balls by: `playerboots` (new boots and the game's boots the user named)
    and `teamballs` (new balls: the match settings list)."""
    out = {}
    boots, named = project.created('boot'), named_game_boots(project)
    if boots or named:
        table = db.table('playerboots')
        added = equipment.add_store_boots(table, boots) if boots else 0
        listed = equipment.list_boots(table, set(named))
        if added or listed:
            out['boots'] = added
    balls = project.created('ball')
    if balls:
        if added := equipment.add_menu_balls(db.table('teamballs'), balls):
            out['balls'] = added
    return out


def write_generic(project: Project, builder: 'PatchBuilder') -> int:
    """The project's generic eyes, hair and beards (items of their kinds, project.GENERIC_ITEMS: new codes and the game's given
    new files; f14mod.genericparts), at the game's generic paths (a patch of the source game adds them the same way);
    how many files."""
    found = genericparts.game_paths(project.generic_files())
    for path, data in found.items():
        builder.put(path, data)
    return len(found)


def write_fonts(project: 'patchlimits.FittedProject', builder: 'PatchBuilder') -> int:
    """The kit fonts of the project (f14mod.fontitems) at the game's paths, under the ids they have in the patch; how
    many files."""
    found = project.patch_fonts()
    for path, kind, font, name in found:
        data = project.equipment_file(kind, font, name)
        if data is not None:
            builder.put(path, data)
    return len(found)


def write_equipment(files: GameFiles, project: Project, builder: 'PatchBuilder') -> dict | None:
    """The files of the project's boots, gloves and balls: new ones (their codes) and the game's own the user gave
    new files or a new picture (f14mod.equipment); made in the thread pool."""
    done = {}
    game_gloves = set(equipment.game_codes(files, 'glove'))
    for kind in EQUIPMENT_KINDS:
        if kind in GENERIC_ITEMS or kind in fontitems.KINDS:  # the generic eyes and hair, the kit fonts: write_generic
            continue  # and write_fonts
        created = set(project.created(kind))
        for code in sorted(created | set(project.edited(kind))):
            own = project.equipment_files(kind, code)
            picture = project.picture(kind, code, EQUIPMENT_PICTURE) if kind == 'ball' else None
            if not own and picture is None:
                continue
            name = (project.fields(kind, code).get('name') or '').strip() or str(code)
            new_mesh = kind == 'glove' and code not in game_gloves
            parts = (kind, code, own.get('mesh'), own.get('texture'), picture[0] if picture else None, new_mesh,
                     code in created)
            builder.later(kind, name, builder.key(kind, ('equipment',), *parts),
                          functools.partial(_equipment_files, files, *parts))
            done[kind] = done.get(kind, 0) + 1
    return done or None


def _equipment_files(files: GameFiles, kind: str, code: int, mesh: bytes | None, texture: bytes | None,
                     picture: bytes | None, new_mesh: bool, created: bool) -> dict[str, bytes]:
    if kind == 'boot':
        return equipment.boot_files(files, code, mesh, texture)
    if kind == 'glove':
        return equipment.glove_files(files, code, texture, new_mesh)
    shown = None
    if picture is not None:
        shown = Image.open(io.BytesIO(picture))
    elif created or mesh is not None or texture is not None:  # the menu's picture drawn from the ball's files
        m = mesh if mesh is not None else files.read(equipment.mesh_path('ball', code))
        t = texture if texture is not None else files.read(equipment.texture_path('ball', code))
        if m is not None and t is not None:
            try:
                shown = equipment.thumbnail('ball', rx3.unpack(m), equipment.game_textures('ball', t), 512)
            except Exception:  # noqa: BLE001 (a mesh the drawing cannot read: the menu keeps the game's picture)
                shown = None
    return equipment.ball_files(files, code, mesh, texture, shown)


def language_files(lang: str, base: bytes | None, upd: bytes | None, wanted: dict[str, str],
                   fill: dict[str, str], menu: tuple = ()) -> dict[str, bytes]:
    """The changed language databases of one language (run in a worker process: top level, plain arguments).
    The base database gets every string (a new one with its hashid) and, for the texts it lacks, the "every
    language" value of an original (fill); the _upd one only overrides its own strings. menu (menu_names): the
    menus' names, in this language its own text, else the one of every language, else the game's text of the
    stringid it replaces (the layout keeps another case than the database: found either way)."""
    out = {}
    if menu:
        found = {}
        for raw in (upd, base):  # the _upd text wins
            if raw is not None:
                old = {o.lower() for _, o, _ in menu if o}
                for sid, text in t3db.read_strings(raw, lambda k: k.lower() in old).items():
                    if text:
                        found.setdefault(sid.lower(), text)
        wanted = dict(wanted)
        for sid, old, names in menu:
            texts = dict(names)
            text = texts.get(lang) or texts.get(DEFAULT_LANG) or found.get(old.lower()) or old
            if text:
                wanted[sid] = text
    for name, raw in ((lang, base), (f'{lang}_upd', upd)):
        if raw is None:
            continue
        strings = LanguageStrings(raw)
        todo = wanted if name == lang else {k: v for k, v in wanted.items() if strings.get(k) is not None}
        if name == lang:
            todo = {**{k: v for k, v in fill.items() if strings.get(k) is None}, **todo}
        changed = False
        for sid, text in todo.items():
            if strings.get(sid) != text:
                strings.set(sid, text)
                changed = True
        if changed:
            out[f'data/loc/{name}.db'] = strings.build()
    return out


def limit_fits(files: GameFiles, project: Project, uses: dict[str, dict[int, int]] | None = None,
               kinds=None) -> dict[str, patchlimits.Fit]:
    """The fit of each limited kind (f14mod.patchlimits) of the project's visible items. uses: {kind: {code: how
    many wear it}} (the game's players too: f14api.validation); None = only what the project's fields say.
    kinds: only these (None = all)."""
    visible = project.visible()
    out = {}
    for name, limit in patchlimits.LIMITS.items():
        if kinds is not None and name not in kinds:
            continue
        counted = (uses or {}).get(name)
        if limit.owner == patchlimits.KIT:
            out[name] = _font_fit(files, project, visible, name, counted)
            continue
        if counted is None:
            counted = {}
            for values in project.all_fields(limit.owner).values():
                face = values.get('face') if isinstance(values.get('face'), dict) else {}
                fill = face.get('fill') or {}
                filled = limit.fill_keys and face.get('source') == 'pack'
                code = next((fill[k] for k in limit.fill_keys if k in fill), None) if filled \
                    else values.get(limit.column)
                if isinstance(code, int):
                    counted[code] = counted.get(code, 0) + 1
        items = visible.created(name)  # (without the ones still missing a file)
        if name in GENERIC_ITEMS:  # the ones with their files (by name: a beard is hundreds of files, never read here)
            kept = project.equipment_names(name)
            items = [c for c in items if kept.get(c)]
        game = equipment.game_codes(files, name)
        nearest = _nearest(files, project, name, game) if limit.nearest else None
        out[name] = patchlimits.fit(limit, game, items, counted, project.created(name), nearest)
    return out


def _font_fit(files: GameFiles, project: Project, visible, kind: str, counted: dict | None):
    """The fit of the project's number or name fonts. counted: {(font, color code) or font: how many kits show it};
    None = only what the project's kits say."""
    if counted is None:
        counted = {}
        for configs in project.all_kits().values():
            for config in configs.values():
                shown = config.get('print') or {}
                found = [shown.get(fontitems.NAME_KEY)] if kind == fontitems.NAME else [
                    (shown.get(f), shown.get(c)) for f, c in fontitems.NUMBER_KEYS]
                for key in found:
                    counted[key] = counted.get(key, 0) + 1
    names = project.equipment_names(kind)
    return font_fit(files, project, kind, names, [c for c in visible.created(kind) if names.get(c)],
                    project.created(kind), counted)


def font_fit(files: GameFiles, project: Project, kind: str, names: dict[int, dict[str, str]], items, known,
             counted: dict) -> patchlimits.Fit | patchlimits.NumberFit:
    """The fit of a kind of font. names: {font: {file name: digest}}; items: the visible ones with their files; known:
    every one of the project; counted: _font_fit's."""
    limit, game = patchlimits.LIMITS[kind], fontitems.game_fonts(files, kind)
    if kind == fontitems.NAME:
        return patchlimits.fit(limit, game, items, counted, known)

    def ink_of(font: int, color: int):
        dig = names.get(font, {}).get(str(color))
        return fontitems.ink(lambda: project.equipment_file(kind, font, str(color)), dig) if dig else None
    return patchlimits.fit_numbers(game, {c: sorted(int(n) for n in names[c]) for c in items}, counted,
                                   known, ink_of,
                                   functools.lru_cache(maxsize=1)(lambda: fontitems.game_inks(files, game)))


def _nearest(files: GameFiles, project: Project, part: str, game: list[int]):
    """nearest(code) -> the game's item of `part` that looks closest to the project's item `code` (genericparts.
    nearest; the game's files are read once, when first asked), or None (an item without its files)."""
    kept = project.generic_files((part,)).get(part) or {}
    scored = {}

    def find(code: int):
        data = kept.get(code)
        if not data or not genericparts.whole(part, data):
            return None
        if not scored:
            scored['files'] = genericparts.Measured(files, part, game)
        return scored['files'].nearest(data)
    return find


def build(files: GameFiles, project: Project, out_dir: str, progress=None, worker_count: int | None = None,
          cache: buildcache.BuildCache | None = None, cancel=None, log=None, name_of=None,
          fits: dict[str, patchlimits.Fit] | None = None, actions=(), birthdate_years: int = 0) -> dict:
    """The patch of the project over the clean game.
    progress(step, done, total, kind=None, name=None): step of BUILD_STEPS; the 'images' step also says what it waits
    for (kind: kit, crest, photo, league, flag, adboard; name: the team, player...). worker_count: processes for the language
    texts and threads for the pictures (None = workers.plan(), the machine's defaults). cache: a
    buildcache.BuildCache whose folder keeps texts and pictures between builds (None = no cache); entries this build
    did not use are deleted at the end. cancel: a threading.Event; once set, the build stops (BuildCancelled) at the
    next check and leaves out_dir as it was. log(line): what the build is doing. name_of(kind, id): shown names.
    fits: the limited kinds' fits (limit_fits; None = made here); actions: the build actions the user picked for them
    ('eyes:substitute': for this build only, f14mod.patchlimits). Items over a limit without one: BuildError.
    birthdate_years: the typed birth dates go this many years earlier (shift_birthdates; 0 = as typed)."""
    step = progress or (lambda *_, **__: None)
    say = log or (lambda _line: None)

    def check():
        if cancel is not None and cancel.is_set():
            raise BuildCancelled()

    worker_count = workers.plan() if worker_count is None else max(1, int(worker_count))
    if cache is not None and not cache.folder:
        cache = None
    parts, weight = list(DATABASE_PARTS), sum(DATABASE_PARTS.values())

    def part(code: str, done: int = 0, total: int = 0) -> None:
        """The 'database' step's own progress: it only moves forward (the parts come in DATABASE_PARTS' order);
        count = the items of this part gone through (the faces' players)."""
        check()
        before = sum(DATABASE_PARTS[p] for p in parts[:parts.index(code)])
        share = before + DATABASE_PARTS[code] * (min(done / total, 1) if total else 0)
        step('database', round(share / weight * DATABASE_SCALE), DATABASE_SCALE, kind='part', name=code,
             count=(done, total) if total else None)

    part('check')  # before visible(): on a big project its checks take a moment
    if fits is None:
        fits = limit_fits(files, project)
    project = project.visible()  # what is left out of the patch is not built
    try:  # the limited kinds under the codes the game's fields hold (the build actions apply here, saved nowhere)
        project = patchlimits.apply(project, fits, actions)
    except patchlimits.LimitError as e:
        raise BuildError('patch_limit_over', ', '.join(e.kinds)) from e
    if tournament_files.needs_international(project):  # its texts, flag and rows are made like the user's own ones
        project = tournament_files.with_international(project, _game_ids(files, 'nations', 'nationid'),
                                                      _game_ids(files, 'leagues', 'leagueid'))
    pool = ThreadPoolExecutor(max_workers=worker_count)
    # staging: next to the patch (same disk: write() renames it), emptied first; never the patch itself, which a
    # build that fails or is stopped leaves as it was
    _delete_old_patches(out_dir)
    builder = PatchBuilder(files, pool, cache, name_of, staging=os.path.abspath(out_dir) + '.building')
    try:
        if cache is not None:
            builder.game_key = buildcache.game_fingerprint(files)
        say(f'{worker_count} worker(s)' + (', cache on' if cache is not None else ', no cache'))

        # ---- the language texts first: they run in worker processes while the database is edited
        edits = language_edits(project)
        menu = menu_names(files, project)  # the menus' names: every language gets its own text or the game's
        languages = sorted({os.path.basename(p)[:-3] for p in files.list('data/loc/') if p.endswith('.db')})
        base_languages = [n for n in languages if not n.endswith('_upd')]
        text_version = buildcache.code_version('dbedit') + buildcache.function_source(language_files)
        texts = []  # (lang, files made or a workers.Task)
        to_make = []
        for lang in base_languages:
            wanted = {**edits.get(DEFAULT_LANG, {}), **edits.get(lang, {})}
            fill = {k: v for k, v in edits.get(FILL_ONLY, {}).items() if k not in wanted}
            if not wanted and not fill and not menu:
                continue
            args = (lang, files.read(f'data/loc/{lang}.db'), files.read(f'data/loc/{lang}_upd.db'), wanted, fill, menu)
            k = buildcache.key('language', text_version, *args) if cache is not None else None
            found = cache.get(k) if k is not None else None
            texts.append([lang, k, found])
            if found is None:
                to_make.append((texts[-1], args))
        procs = workers.Pool(min(worker_count, len(to_make)) if len(to_make) > 1 else 1, log_fn=say)
        try:
            for entry, args in to_make:
                task = entry[2] = procs.submit(language_files, *args)
                if entry[1] is not None:  # kept as soon as its worker ends, even if the build stops later
                    task.on_success(functools.partial(cache.put, entry[1]))
            check()

            # ---- database (its pictures go to the thread pool)
            database = write_database(files, project, builder, part, birthdate_years)
            part('adboards')
            boards = write_adboards(files, project, builder)
            dressings = write_dressings(files, project, builder)
            part('equipment')
            gear = write_equipment(files, project, builder)
            generic = write_generic(project, builder)
            fonts = write_fonts(project, builder)
            menu = write_menus(files, project, builder)
            part('interface')
            screens = write_interface(files, project, builder)
            game_patches = write_game_patches(files, project, builder)
            part('stadiums')
            stadiums = write_stadiums(files, project, builder)
            crowd_chants = write_chants(files, project, builder)
            part('tournaments')
            cups = write_tournaments(files, project, builder)
            step('database', DATABASE_SCALE, DATABASE_SCALE)
            check()
            pictures = created_pictures(files, project, builder)

            # ---- pictures
            step('images', 0, len(builder.jobs))
            builder.collect(step, check)
            step('images', 1, 1)
            check()

            # ---- texts
            total = len(base_languages)
            skipped = total - len(texts)
            for k, entry in enumerate(texts):
                lang, key, made = entry
                cached = not isinstance(made, workers.Task)
                if isinstance(made, workers.Task):
                    while not made.finished():
                        check()
                        step('texts', skipped + k, total, kind='language', name=lang)
                        if made.future is None:
                            break  # runs here, in result()
                        made.wait(0.5)
                    check()
                    step('texts', skipped + k, total, kind='language', name=lang)
                    made = made.result()
                    if key is not None:  # already there when its worker ended (put keeps the first)
                        cache.put(key, made)
                builder.put_all(made, cached)
            step('texts', total, total)
            check()
        finally:
            pool.shutdown(cancel_futures=True)
            procs.shutdown()  # waits for the languages being made: they still go to the cache
        if cache is not None:
            removed = cache.prune()
            say(f'cache: {cache.hits} reused, {cache.misses} made, {removed} old entries removed')

        # ---- files
        step('files', 0, 1)
        summary = builder.write(out_dir, step)
    except BaseException:  # after the pools stopped: nothing writes to the staging folder any more
        builder.discard()
        raise
    summary['missing_strings'] = []
    summary['database'] = database
    summary['pictures'] = pictures
    if boards:
        summary['adboards'] = boards
    if dressings and dressings['stadiums']:
        summary['dressings'] = dressings
    if gear:
        summary['equipment'] = gear
    if generic:
        summary['generic_files'] = generic
    if fonts:
        summary['font_files'] = fonts
    if stadiums:
        summary['stadiums'] = stadiums
    if crowd_chants:
        summary['chants'] = crowd_chants
    if menu:
        summary['menus'] = menu
    if screens:
        summary['interface'] = screens
    if game_patches:
        summary['game_patches'] = game_patches
    if cups:
        summary['tournaments'] = cups
    return summary
