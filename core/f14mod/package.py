"""A FIFA patch package (`*.fifapkg.zip`, format `fifa-patch-package`, made by an extractor that knows nothing of this
app) read as the records of f14mod.share: every item comes in as a created entity (origin 'package'), its values
taken from the source database rows the package carries, its pictures and game files kept in the project.

What is converted:
  - country: its names (full, abbr3) and flag;
  - league: names, database name, level, country, logo, teams, the first board picture;
  - team: names, every editable column of its row (fields.TEAM), crest, kits (the jersey and shorts pictures with
    the colors, placements and collar of their name and numbers, and where the source kit puts them; the number fonts the game lacks come in too:
    f14mod.fontitems), the crowd's flags and banner (f14mod.crowd), its crowd chant recordings (f14mod.chants: kept
    in the project with their source references), squad (number and position), formation, stadium, ball, the first
    board picture and the leagues it is in;
  - player: names, every editable column of his row (fields.PLAYER), photo, his own face files and the teams he is in;
  - stadium: names, columns, menu pictures, scene files (with the lights' effects), light settings and where its
    coaches stand;
  - board picked on its own: its picture;
  - formation picked on its own: a formation of the project (f14mod.formation: name, drawing, work rates, runs);
  - boot, glove, ball: name, pack files (and the ball's picture).
The source's values are the same game's (FIFA 14 PC), so nothing is scaled; a value out of the editor's range is
left out (the entity keeps the model's). A reference to something the package does not have is dropped (its ids
belong to another database), except a stadium, boot, glove or ball the clean game has under that id (f14mod.share
resolver).
"""
import json
import re
import zipfile

from . import facefill, fields as fieldspecs, genericparts
from . import chants, crowd, dressing, fifa14, formation, teamkits
from .share import Bundle, ShareError, package_source as share_source
from .stadium_files import LIGHTING
from .technical_areas import SETTINGS as TECHNICAL_AREAS

FORMAT = 'fifa-patch-package'
FORMAT_VERSION = 1
MANIFEST = 'package.json'
MAX_MANIFEST = 512 * 1024 * 1024

KIT_TYPES = (0, 1, 2, 3, 4, 5, 7, 8)
PLAYER_NAME_KEYS = {'first': 'first', 'last': 'last', 'common': 'common', 'jersey': 'jersey_name'}
EQUIPMENT_LISTS = {'boots': 'boot', 'gloves': 'glove', 'balls': 'ball'}
# the generic eyes, hair and beards and kit fonts the user picked on their own in the extractor: {list: kind}; they
# come in as items of the screens Eyes, Hair, Beards and Fonts (project.GENERIC_ITEMS, fontitems), like a Studio zip's
LOOK_LISTS = {'eyes': 'eyes', 'hair': 'hair', 'beards': 'beard', 'number_fonts': 'numberfont', 'name_fonts': 'namefont'}
# the item's file name of each game file of a look (group 1, when there is one: the name is that)
LOOK_FILE_NAMES = {
    'eyes': (('texture', re.compile(r'/eyes_\d+_1_textures\.rx3$')),),
    'hair': (('mesh', re.compile(r'/hair_\d+_1_0\.rx3$')), ('texture', re.compile(r'/hair_\d+_1_textures\.rx3$')),
             ('lod', re.compile(r'/hairlod_\d+_1_0\.rx3$'))),
    'beard': ((None, re.compile(r'/face_0_1_0_(\d+_\d+_\d+)_\d+_(\d+_\d+)_textures\.rx3$')),),
    'numberfont': ((None, re.compile(r'/kitnumbers_\d+_(\d+)\.rx3$')),),
    'namefont': (('font', re.compile(r'/font_\d+\.ttf$')),),
}
EQUIPMENT_FILE_NAMES = {
    'boot': (('mesh', re.compile(r'/shoe_\d+\.rx3$')), ('texture', re.compile(r'/shoe_\d+_0_textures\.rx3$')),
             ('texture', re.compile(r'/shoe_\d+_\d+_textures\.rx3$'))),
    'glove': (('texture', re.compile(r'/gkglove_\d+_textures\.rx3$')),),
    'ball': (('mesh', re.compile(r'/ball_\d+\.rx3$')), ('texture', re.compile(r'/ball_\d+_textures\.rx3$'))),
}
GAME_PREFIX = 'game/'


def is_package(z: zipfile.ZipFile) -> bool:
    return MANIFEST in z.namelist()


def read_manifest(z: zipfile.ZipFile) -> dict:
    if z.getinfo(MANIFEST).file_size > MAX_MANIFEST:
        raise ShareError('invalid_package', 'manifest too big')
    try:
        manifest = json.loads(z.read(MANIFEST))
    except (ValueError, UnicodeDecodeError) as e:
        raise ShareError('invalid_package', str(e)) from None
    if not isinstance(manifest, dict) or manifest.get('format') != FORMAT:
        raise ShareError('invalid_package', 'format')
    version = manifest.get('format_version')
    if not isinstance(version, int) or version < 1:
        raise ShareError('invalid_package', 'format_version')
    if version > FORMAT_VERSION:
        raise ShareError('package_too_new', str(version))
    if (manifest.get('source') or {}).get('game') not in (None, 'fifa14'):
        raise ShareError('package_other_game', str(manifest['source'].get('game')))
    return manifest


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _shape(f: dict, positions: list[int], row: dict, base: int) -> dict:
    """A formation of a package (a team's `formation` or one picked on its own) as a drawing of f14mod.formation
    (checked: raises formation.ShapeError)."""
    columns = {c: row[c] for c in formation.COLUMNS if c in row}
    for i, p in enumerate(f['positions']):  # an older package: the positions only
        columns[f'position{i}'] = positions[i]
        for axis in 'xy':
            if f'offset{i}{axis}' not in columns and isinstance(p.get(axis), (int, float)):
                columns[f'offset{i}{axis}'] = p[axis]
    return formation.check({'name': f.get('name') or row.get('formationname'), 'base': base, 'columns': columns})


def _list(manifest: dict, key: str) -> list[dict]:
    value = manifest.get(key)
    return [i for i in value if isinstance(i, dict) and _int(i.get('source_id'))] if isinstance(value, list) else []


def _first_row(item: dict, table: str) -> dict:
    rows = (item.get('raw') or {}).get(table) or []
    return rows[0] if rows and isinstance(rows[0], dict) else {}


def _values(kind: str, row: dict, names: dict | None = None) -> dict:
    """The editor's values of a source row, each one checked alone (an out-of-range one is left out)."""
    out = {}
    for name, value in fieldspecs.original_values(kind, row, names).items():
        if value is None or value == '' or value == []:
            continue
        try:
            out.update(fieldspecs.clean(kind, {name: value}, {}))
        except fieldspecs.FieldError:
            pass
    return out


def _key_names(text, by_language) -> dict:
    """{'*': text, language: text}: the text most languages share goes to every language ('*'; a tie keeps the
    package language's text), and only the languages whose text differs get their own."""
    texts = {lang: t.strip() for lang, t in (by_language or {}).items()
             if isinstance(lang, str) and lang and lang != '*' and isinstance(t, str) and t.strip()}
    single = text.strip() if isinstance(text, str) and text.strip() else None
    if not texts:
        return {'*': single} if single else {}
    counts: dict[str, int] = {}
    for t in texts.values():
        counts[t] = counts.get(t, 0) + 1
    top = max(counts.values())
    common = single if counts.get(single) == top else min(t for t, n in counts.items() if n == top)
    return {'*': common, **{lang: t for lang, t in sorted(texts.items()) if t != common}}


def _names(names: dict, keys, by_language: dict | None = None) -> dict:
    """{key: {'*': text, language: text}}. `by_language` = the package's `language_names` ({key: {language: text}},
    every language database of the source); a package without it has one language (manifest source.language),
    kept for every language."""
    by_language = by_language if isinstance(by_language, dict) else {}
    out = {}
    for key in keys:
        found = by_language.get(key)
        texts = _key_names((names or {}).get(key), found if isinstance(found, dict) else None)
        if texts:
            out[key] = texts
    return out


def _formation_of(roster: list[dict], formations: dict[int, list[int]]) -> int | None:
    """The game's formation whose 11 positions are the starters' (a team with no formation of its own in its
    database: many patches leave them out, and the lineup still says where each starter plays), or None."""
    starters = sorted(r['position'] for r in roster if _int(r.get('position')) and 0 <= r['position'] <= 27)
    if len(starters) != 11:
        return None
    found = [fid for fid, positions in formations.items() if sorted(positions) == starters]
    return min(found) if found else None


class _Converter:
    def __init__(self, z: zipfile.ZipFile, manifest: dict, formations: dict[int, list[int]] | None = None):
        self.z, self.m = z, manifest
        self.formations = formations or {}
        self.names = set(z.namelist())
        self.records: list[dict] = []
        self.warnings: list[str] = []
        self._board = 0
        self.ids = {kind: {i['source_id'] for i in _list(manifest, key)} for kind, key in (
            ('team', 'teams'), ('player', 'players'), ('league', 'leagues'), ('country', 'nations'),
            ('stadium', 'stadiums'))}
        self.ids.update({kind: {i['source_id'] for i in _list(manifest, key)} for key, kind in EQUIPMENT_LISTS.items()})
        # national teams: {team: its country}; they play in the game's national teams' league, not in one of the zip
        self.national = {t['source_id']: t['national_team_of'] for t in _list(manifest, 'teams')
                         if _int(t.get('national_team_of')) and 1 <= t['national_team_of'] <= fifa14.MAX_NATION_ID}

    def file(self, name) -> str | None:
        """A file of the package (its name), or None when it is missing."""
        if not isinstance(name, str) or name not in self.names:
            return None
        return name  # read when it is written into the project (Bundle.read_file)

    def image(self, picture) -> str | None:
        return self.file(picture.get('image')) if isinstance(picture, dict) else None

    def record(self, kind: str, oid: int, names=None, values=None, pictures=None, tables=None, links=None,
               label=None) -> dict:
        rec = {'kind': kind, 'id': oid, 'created': True, 'names': names or {}, 'fields': values or {},
               'hidden': False, 'dates': {'created_at': None, 'updated_at': None},
               'pictures': {k: v for k, v in (pictures or {}).items() if v}, 'tables': tables or {},
               'links': links or {}}
        if label:
            rec['label'] = label
        self.records.append(rec)
        return rec

    def board(self, picture: dict, name: str) -> int | None:
        """A board picture of a team or league as a board of its own (a negative id: plan() gives it a new one)."""
        img = self.image(picture)
        if img is None:
            return None
        self._board -= 1
        self.record('adboard', self._board, values={'name': name[:60]}, pictures={'board': img})
        return self._board

    def formation(self, f) -> dict:
        """The team's formation fields: one of the game's 33 when its 11 positions are one of theirs and it has no
        work rate or run arrow of its own (players moved a little are not kept); a drawing with those, or another
        drawing (a patch's 2-3-5, 'Zona Mista'...) is kept
        whole (`formation_shape`, f14mod.formation) with the game's nearest one as `formation`. A package without
        positions: its base, when it is one of the game's."""
        if not isinstance(f, dict):
            return {}
        positions = [p.get('code') if isinstance(p, dict) else None for p in f.get('positions') or []]
        options = range(1, fifa14.GAME_FORMATIONS + 1)
        if len(positions) != formation.STARTERS or not all(_int(p) for p in positions) or not self.formations:
            base = f.get('base')
            return {'formation': base} if _int(base) and base in options else {}
        match = formation.game_match(positions, self.formations)
        row = f.get('row') if isinstance(f.get('row'), dict) else {}
        if match is not None and not formation.has_settings(row):
            return {'formation': match}  # the game's drawing (spots moved a little are not kept: every team has them)
        base = match if match is not None else formation.nearest(positions, self.formations)
        try:
            shape = _shape(f, positions, row, base)
        except formation.ShapeError:  # a drawing the game cannot take: the nearest of the game's
            return {'formation': base} if base in options else {}
        return {'formation': base, 'formation_shape': shape}

    def formation_item(self, f: dict) -> None:
        """A formation picked on its own: a formation of the project, its drawing whole (even one of the game's 33:
        it was asked for), with the game's formation it matches or the nearest one as its base."""
        positions = [p.get('code') if isinstance(p, dict) else None for p in f.get('positions') or []]
        row = f.get('row') if isinstance(f.get('row'), dict) else {}
        if len(positions) != formation.STARTERS or not all(_int(p) for p in positions):
            self.warnings.append(f"formation {f['source_id']}: no positions")
            return
        base = formation.game_match(positions, self.formations) or formation.nearest(positions, self.formations)
        if base is None:  # the game's formations are not known: the package's own base, when it is one of them
            base = f.get('base') if _int(f.get('base')) and 1 <= f['base'] <= fifa14.GAME_FORMATIONS else 1
        try:
            shape = _shape(f, positions, row, base)
        except formation.ShapeError:
            self.warnings.append(f"formation {f['source_id']}: a drawing the game cannot take")
            return
        self.record('formation', f['source_id'], values=shape)

    # ---- kinds
    def country(self, n: dict) -> None:
        names = _names(n.get('names') or {}, fifa14.COUNTRY_NAME_STRINGS, n.get('language_names'))
        if 'full' not in names and isinstance(n.get('name'), str):
            names['full'] = {'*': n['name']}
        self.record('country', n['source_id'], names, pictures={'flag': self.image(n.get('flag'))})

    def league(self, lg: dict) -> None:
        team_ids = [x for x in lg.get('team_ids') or [] if _int(x)]
        if team_ids and all(t in self.national for t in team_ids):
            return  # the source's national teams' league: they go to the game's (the national team field)
        names = lg.get('names') or {}
        values = _values('league', _first_row(lg, 'leagues'))
        values.pop('countryid', None)
        if isinstance(names.get('database'), str) and names['database'].strip():
            values['leaguename'] = names['database'].strip()[:60]
        if _int(lg.get('level')) and 1 <= lg['level'] <= 8:
            values['level'] = lg['level']
        if _int(lg.get('country_nation_id')):
            values['countryid'] = lg['country_nation_id']
        tables = {'league_members': [{'team_id': t, 'ord': i, 'hidden': 0}
                                     for i, t in enumerate(x for x in lg.get('team_ids') or [] if _int(x))]}
        boards = [b for b in lg.get('adboards') or [] if isinstance(b, dict)]
        board = self.board(boards[0], (names.get('full') or str(lg['source_id']))) if boards else None
        if board is not None:
            tables['league_adboards'] = [{'adboard_id': board}]
        images = lg.get('images') or {}
        self.record('league', lg['source_id'], _names(names, fifa14.LEAGUE_NAME_STRINGS, lg.get('language_names')), values,
                    {slot: self.image(images.get(slot)) for slot in fifa14.LEAGUE_PICTURE_SLOTS}, tables)

    def team(self, t: dict) -> None:
        tid = t['source_id']
        values = _values('team', _first_row(t, 'teams'))
        values.update(self.formation(t.get('formation')))
        if values.get('rivalteam') not in self.ids['team']:  # a rival outside the package: another team of it
            others = sorted(self.ids['team'] - {tid})
            values['rivalteam'] = others[0] if others else tid
        roster = [r for r in t.get('roster') or [] if isinstance(r, dict) and _int(r.get('player_id'))]
        if 'formation' not in values and (found := _formation_of(roster, self.formations)) is not None:
            values['formation'] = found
        tables = {
            'team_sources': [{'template': None, 'copy': 0}],
            'team_rosters_set': [{}],
            'team_rosters': [{'player_id': r['player_id'], 'ord': i,
                              'jersey': r.get('jersey_number') if _int(r.get('jersey_number')) else None,
                              'slot': r['position'] if _int(r.get('position')) and 0 <= r['position'] <= 29 else 29,
                              'hidden': 0} for i, r in enumerate(roster)],
        }
        stadiums = [s for s in t.get('stadium_ids') or [] if _int(s)]
        if stadiums:
            tables['team_stadiums'] = [{'stadium_id': stadiums[0]}]
        boards = [b for b in t.get('adboards') or [] if isinstance(b, dict)]
        name = (t.get('names') or {}).get('full') or str(tid)
        board = self.board(boards[0], name) if boards else None
        if board is not None:
            tables['team_adboards'] = [{'adboard_id': board}]
        crest = t.get('crest') or {}
        pictures = {'crest': self.file(crest.get('image_no_background')) if crest.get('preferred') == 'no_background'
                    else None}
        pictures['crest'] = pictures['crest'] or self.image(crest)
        crowd_files = t.get('crowd') if isinstance(t.get('crowd'), dict) else {}  # the crowd's flags and banner
        flag_images = (crowd_files.get('flags') or {}).get('images') if isinstance(crowd_files.get('flags'), dict) else None
        for i, name in enumerate((flag_images if isinstance(flag_images, list) else [])[:len(crowd.FLAG_SLOTS)]):
            pictures[crowd.FLAG_SLOTS[i]] = self.file(name)
        pictures[crowd.BANNER_SLOT] = self.image(crowd_files.get('banner'))
        kits, fonts = [], []
        for k in t.get('kits') or []:
            if not isinstance(k, dict) or k.get('type') not in KIT_TYPES:
                continue
            jersey, shorts = self.file(k.get('jersey')), self.file(k.get('shorts'))
            if not jersey:
                continue
            pictures[f"kit{k['type']}_jersey"] = jersey
            if shorts:
                pictures[f"kit{k['type']}_shorts"] = shorts
            config = {'source': 'upload', 'print': _kit_print(k)}
            if _int(k.get('collar')) and 0 <= k['collar'] <= 15:
                config['collar'] = k['collar']
            if crest_picture := self.file(k.get('crest')):  # the game draws it: not painted on the pictures
                config['crest'] = True
                pictures[f"kit{k['type']}_crest"] = crest_picture
            if positions := teamkits.positions_of(k.get('print_positions')):  # where the source kit has its print
                config['positions'] = positions
            kits.append({'kind': k['type'], 'config': json.dumps(config, ensure_ascii=False)})
            fonts += self.kit_fonts(k)
        if kits:
            tables['team_kits'] = kits
        if found_chants := self.chants(tid, t.get('chants')):
            tables['team_chants'] = found_chants
        links = {'leagues': [x for x in t.get('league_ids') or [] if _int(x)]}
        if tid in self.national:
            values['national_of'] = self.national[tid]
            links = {'game_leagues': [fifa14.NATIONAL_LEAGUE]}
        rec = self.record('team', tid, _names(t.get('names') or {}, fifa14.TEAM_NAME_STRINGS, t.get('language_names')),
                          values, pictures, tables, links)
        if fonts:
            rec['kit_fonts'] = fonts

    def chants(self, tid: int, items) -> list[dict]:
        """The team's crowd chant recordings (rows of team_chants); one whose file is missing or is not an SPS
        recording is left out with a warning."""
        out, seen = [], set()
        for i, c in enumerate(items if isinstance(items, list) else []):
            if not isinstance(c, dict) or not isinstance(c.get('id'), str) or not c['id'].strip() or c['id'] in seen:
                continue
            name = self.file(c.get('audio'))
            try:
                if name is None:
                    raise chants.ChantError('missing')
                chants.check(self.z.read(name))
            except (chants.ChantError, OSError, zipfile.BadZipFile) as e:
                self.warnings.append(f'team {tid} chant {c["id"]}: {e}')
                continue
            seen.add(c['id'])
            meta = {k: c[k] for k in ('source_path', 'source_offset', 'uses') if c.get(k) is not None}
            out.append({'chant_id': c['id'].strip()[:80], 'ord': i, 'name': chants.clean_name(c.get('name')),
                        'sample_id': c['sample_id'] if _int(c.get('sample_id')) else None,
                        'meta': json.dumps(meta, ensure_ascii=False), 'data': name})
        return out

    def kit_fonts(self, k: dict) -> list[dict]:
        """The fonts of a package kit as the source game shows them: {'kind', 'key' (teamkits.PRINT), 'font', 'color'
        (None = a file that is not of a font and color code), 'file' (in the package, if any), 'group' (what its files
        have in common in the source: _font_group), 'of_team' (a file made for the team), 'name', 'ink'}; share.apply
        finds where each goes in this game (f14mod.fontitems) and writes it into the kit's print."""
        out = []
        for key in ('number_font', 'shorts_number_font', 'name_font'):
            f = k.get(key)
            if not isinstance(f, dict) or not _int(f.get('id')) or f['id'] < 0:
                continue
            color = f.get('color') if _int(f.get('color')) else None
            if key != 'name_font' and color is None:
                continue
            font, color, group, of_team = _font_group(f.get('source_path'), f['id'], color)
            out.append({'kind': k['type'], 'key': key, 'font': font, 'color': color, 'file': self.file(f.get('file')),
                        'group': group, 'of_team': of_team, 'name': f.get('family_name'), 'ink': f.get('ink_color')})
        return out

    def player(self, pl: dict) -> None:
        pid = pl['source_id']
        names = {PLAYER_NAME_KEYS[k]: v for k, v in (pl.get('names') or {}).items() if k in PLAYER_NAME_KEYS}
        values = _values('player', _first_row(pl, 'players'), names)
        if _int(pl.get('nationality_id')):
            values['nationality'] = pl['nationality_id']
        tables = {'player_sources': [{'template': None}]}
        # what the package says the source patch never filled in (`nationality_suspect`: packages since 01/01/2027)
        suspects = {name: int(pl.get(f'{name}_suspect') is True and name in values) for name in ('birthdate', 'nationality')}
        if any(suspects.values()):
            tables['player_suspects'] = [suspects]
        face = {}
        for path, part in ((pl.get('face') or {}).get('files') or {}).items():
            game_path = path.lower()
            zip_name = part.get('file') if isinstance(part, dict) else None
            for kind, pattern in fifa14.PLAYER_FACE_FILES.items():
                if game_path == pattern.format(pid) and self.file(zip_name):
                    face[kind] = zip_name
        fill = None
        if all(k in face for k in fifa14.FACE_REQUIRED):
            tables['player_files'] = [{'name': k, 'data': v} for k, v in face.items()]
            values['face'] = {'source': 'pack', 'pack': 'package', 'id': pid}
            fill = self.fill(face, _first_row(pl, 'players'))
        teams = [{'team': x['team_id'], 'jersey': x.get('jersey_number') if _int(x.get('jersey_number')) else None,
                  'slot': x['position'] if _int(x.get('position')) and 0 <= x['position'] <= 29 else 29}
                 for x in pl.get('teams') or [] if isinstance(x, dict) and _int(x.get('team_id'))]
        rec = self.record('player', pid, values=values, pictures={'photo': self.image(pl.get('photo'))},
                          tables=tables, links={'teams': teams})
        if fill:
            rec['fill'] = fill
        row = _first_row(pl, 'players')
        if 'face' not in values and row.get('headclasscode') == 1 and (generic := self.generic(row)):
            rec['generic'] = generic

    def generic(self, row: dict) -> dict | None:
        """The generic eyes, hair and beard of a player with a generic head, as the source game has them (generic_parts):
        {'eyes': {code, files}, 'hair': {code, files}, 'beard': {code, files}}; share.apply keeps the ones the game lacks
        (f14mod.genericparts). Only whole parts (hair: model and texture)."""
        generic = self.m.get('generic_parts') if isinstance(self.m.get('generic_parts'), dict) else {}
        out = {}
        eye = row.get('eyecolorcode')
        given = (generic.get('eyes') or {}).get(str(eye)) if _int(eye) else None
        if isinstance(given, dict) and (name := self.file(given.get('file'))):
            out['eyes'] = {'code': eye, 'files': {'eyes': name}}
        hair = row.get('hairtypecode')
        given = ((generic.get('hair') or {}).get(str(hair)) or {}).get('files') if _int(hair) and hair > 0 else None
        if isinstance(given, dict):
            files = {k: self.file(given.get(k)) for k in facefill.HAIR_KINDS if given.get(k)}
            files = {k: v for k, v in files.items() if v}
            if 'hair' in files and 'hair_textures' in files:
                out['hair'] = {'code': hair, 'files': files}
        beard = row.get('facialhairtypecode')  # a beard the source added (the package brings only those)
        given = ((generic.get('beard') or {}).get(str(beard)) or {}).get('files') if _int(beard) else None
        if isinstance(given, dict):
            files = {k: self.file(v) for k, v in given.items() if k in genericparts.BEARD_KEYS and v}
            files = {k: v for k, v in files.items() if v}
            if files:
                out['beard'] = {'code': beard, 'files': files}
        return out or None

    def fill(self, face: dict, row: dict) -> dict | None:
        """What a real face of the package lacks and the source game shows in its place (the generic eyes / hair of
        the player's codes): {'eyes': {code, files?}, 'hair': {code, files?, hair_color}, 'hairlod': {code, files?}},
        files = the generic files the package brings (generic_parts); share.apply puts them in when the user wants
        (else nothing changes). 'hairlod': a face with its own hair but not the one seen from afar. Hair code 0 is no
        hair (the game has no generic of it): nothing to fill."""
        generic = self.m.get('generic_parts') if isinstance(self.m.get('generic_parts'), dict) else {}
        out = {}
        eye = row.get('eyecolorcode')
        if 'eyes' not in face and _int(eye) and eye > 0:
            given = (generic.get('eyes') or {}).get(str(eye)) or {}
            files = {'eyes': self.file(given.get('file'))} if isinstance(given, dict) else {}
            out['eyes'] = {'code': eye, **({'files': files} if all(files.values()) and files else {})}
        hair = row.get('hairtypecode')
        if not ('hair' in face and 'hair_textures' in face) and _int(hair) and hair > 0:
            given = ((generic.get('hair') or {}).get(str(hair)) or {}).get('files') or {}
            files = {k: self.file(given.get(k)) for k in facefill.HAIR_KINDS if isinstance(given, dict) and given.get(k)}
            files = {k: v for k, v in files.items() if v}
            whole = 'hair' in files and 'hair_textures' in files
            out['hair'] = {'code': hair, 'hair_color': row.get('haircolorcode'), **({'files': files} if whole else {})}
        elif 'hairlod' not in face and _int(hair) and hair > 0:
            given = (generic.get('hairlod') or {}).get(str(hair))
            name = given.get('file') if isinstance(given, dict) else None
            if not name:  # the whole generic hair of the same code, taken for another player
                whole = ((generic.get('hair') or {}).get(str(hair)) or {}).get('files')
                name = whole.get('hairlod') if isinstance(whole, dict) else None
            lod = self.file(name) if name else None
            out['hairlod'] = {'code': hair, **({'files': {'hairlod': lod}} if lod else {})}
        return out or None

    def stadium(self, s: dict) -> None:
        sid = s['source_id']
        names = s.get('names') or {}
        values = _values('stadium', _first_row(s, 'stadiums'))
        values.pop('hometeamid', None)
        if isinstance(names.get('database'), str) and names['database'].strip():
            values['name'] = names['database'].strip()[:60]
        pictures = {f"menu_{p['variant']}": self.image(p) for p in s.get('pictures') or []
                    if isinstance(p, dict) and _int(p.get('variant'))}
        pictures[dressing.SLOT] = self.dressing(s)
        scene = []
        mark = re.compile(rf'((?:specific)?stadium_|crowd_|glares_|volumefx_){sid}(?=[._])')
        for game_path, zip_name in (s.get('files') or {}).items():
            if self.file(zip_name):
                scene.append({'name': mark.sub(r'\g<1>#', game_path.lower()), 'data': zip_name})
        tables = {'stadium_sources': [{'template': None, 'folder_stadium': None}]}
        if scene:
            lighting = s.get('lighting')  # absent in a package made before it
            if isinstance(lighting, str) and self.file(lighting):
                scene.append({'name': LIGHTING, 'data': lighting})
            areas = s.get('technical_areas')  # the same: absent, or null when the source has none
            if isinstance(areas, str) and self.file(areas):
                scene.append({'name': TECHNICAL_AREAS, 'data': areas})
            tables['stadium_scene'] = scene
        rec = self.record('stadium', sid, _names(names, fifa14.STADIUM_NAME_STRINGS, s.get('language_names')), values,
                          pictures, tables)
        # a dressing made for this stadium, not for a competition (f14mod.stadium_copies)
        rec['own_dressing'] = any(isinstance(d, dict) and d.get('tournament') is None and self.image(d)
                                  for d in s.get('dressings') or [])

    def dressing(self, s: dict) -> str | None:
        """The stadium's dressing (f14mod.dressing): its own for any competition, else the one of the competition its
        home team's league is (a patch names them after the league id; the home team, else the first team of the
        package that plays there); None when it has neither."""
        found = [d for d in s.get('dressings') or [] if isinstance(d, dict)]
        owners = [s.get('home_team_id'), *(s.get('team_ids') or [])]  # the home team, else the teams that play there
        teams = {t.get('source_id'): t for t in self.m.get('teams') or [] if isinstance(t, dict)}
        home = next((teams[t] for t in owners if _int(t) and t in teams), {})
        leagues = [x for x in home.get('league_ids') or [] if _int(x)]
        for wanted in (None, *leagues):
            for d in found:
                if d.get('tournament') == wanted and (img := self.image(d)):
                    return img
        return None

    def adboard(self, a: dict) -> None:
        img = self.image(a)
        if img is None:
            return
        self._board -= 1
        self.record('adboard', self._board, values={'name': str(a.get('name') or 'board')[:60]},
                    pictures={'board': img})

    def equipment(self, kind: str, e: dict) -> None:
        files = {}
        for game_path, zip_name in (e.get('files') or {}).items():
            for name, pattern in EQUIPMENT_FILE_NAMES[kind]:
                if name not in files and pattern.search(game_path.lower()) and self.file(zip_name):
                    files[name] = zip_name
        values = {'name': e['name'].strip()[:60]} if isinstance(e.get('name'), str) and e['name'].strip() else {}
        credits = (self.m.get('credits') or {}).get('text')
        if isinstance(credits, str) and credits.strip():
            values['credits'] = credits.strip()[:200]
        self.record(kind, e['source_id'], values=values, pictures={'thumbnail': self.image(e.get('picture'))},
                    tables={'equipment_files': [{'name': k, 'data': v} for k, v in files.items()]})

    def look(self, kind: str, e: dict) -> None:
        """A generic eyes, hair or beard or a kit font picked on its own: an item of that kind with its files (beard:
        one per skin, named fifa14.BEARD_KEYS; number font: one per color code '0'-'19'). One without its needed
        files is left out with a warning."""
        files = {}
        for game_path, zip_name in (e.get('files') or {}).items():
            if not isinstance(game_path, str) or not self.file(zip_name):
                continue
            for name, pattern in LOOK_FILE_NAMES[kind]:
                if m := pattern.search(game_path.lower()):
                    name = name or '_'.join(m.groups())
                    if kind == 'beard' and name not in fifa14.BEARD_KEYS:
                        break
                    if kind == 'numberfont' and not 0 <= int(name) <= 19:
                        break
                    files.setdefault(name, zip_name)
                    break
        needs = {'eyes': ('texture',), 'hair': ('mesh', 'texture'), 'namefont': ('font',)}.get(kind, ())
        if not files or not all(k in files for k in needs):
            self.warnings.append(f"{kind} {e['source_id']}: files missing")
            return
        name = e['name'].strip()[:60] if isinstance(e.get('name'), str) and e['name'].strip() else str(e['source_id'])
        values = {'name': name}
        credits = (self.m.get('credits') or {}).get('text')
        if isinstance(credits, str) and credits.strip():
            values['credits'] = credits.strip()[:200]
        self.record(kind, e['source_id'], values=values,
                    tables={'equipment_files': [{'name': k, 'data': v} for k, v in sorted(files.items())]})

    def convert(self) -> list[dict]:
        for n in _list(self.m, 'nations'):
            self.country(n)
        for lg in _list(self.m, 'leagues'):
            self.league(lg)
        for s in _list(self.m, 'stadiums'):
            self.stadium(s)
        for t in _list(self.m, 'teams'):
            self.team(t)
        for p in _list(self.m, 'players'):
            self.player(p)
        for a in self.m.get('adboards') or []:
            if isinstance(a, dict):
                self.adboard(a)
        for key, kind in EQUIPMENT_LISTS.items():
            for e in _list(self.m, key):
                self.equipment(kind, e)
        for f in _list(self.m, 'formations'):  # missing in older packages
            self.formation_item(f)
        for key, kind in LOOK_LISTS.items():  # missing in older packages
            for e in _list(self.m, key):
                self.look(kind, e)
        return self.records


def _font_group(source_path, font: int, color: int | None) -> tuple[int | None, int | None, str, bool]:
    """(font, color code, group, made for a team) of a font file of the source, by its path: one of the source game's
    font table (its id and color code), or a file a patch named after a team or a tournament (no id of its own; the
    files of one team go together: up to 20 color codes fit in a number font). No path (an older package): the table's."""
    name = source_path.rsplit('/', 1)[-1].lower() if isinstance(source_path, str) else ''
    if m := re.fullmatch(r'kitnumbers_(\d+)_(\d+)\.rx3', name):  # what the game really shows (it may be its fallback)
        return int(m.group(1)), int(m.group(2)), m.group(1), False
    if m := re.fullmatch(r'specifickitnumbers_(\d+)_(\d+)_(\d+)_(\d+)\.rx3', name):
        team, part, league, last = (int(g) for g in m.groups())
        code = last if part == 0 and last <= 19 else None  # named after a kit: its color code is any free one
        return None, code, f'team {team}' if team else f'tournament {league}', team > 0
    if m := re.fullmatch(r'font_(\d+)\.ttf', name):
        return int(m.group(1)), None, m.group(1), False
    if name.startswith('specificfont_'):
        return None, None, name, False
    return font, color, str(font), False


def _kit_print(k: dict) -> dict:
    """The name and numbers of a package kit as config['print'] (f14mod.teamkits.PRINT). The number fonts (ids of
    another database) go in at import (_Converter.kit_fonts, share._kit_fonts), which also sets their color."""
    out = {}
    color = k.get('name_color')
    if isinstance(color, list) and len(color) == 3 and all(_int(c) and 0 <= c <= 255 for c in color):
        out['name_color'] = color
    if k.get('name_layout') in (0, 1):
        out['name_layout'] = k['name_layout']
    for key, source in (('show_name', 'back_name_placement'), ('front_number', 'front_number_placement'),
                        ('shorts_number', 'shorts_number_placement')):
        if _int(k.get(source)):
            out[key] = bool(k[source])
    for key, source in (('number_color', 'number_font'), ('shorts_number_color', 'shorts_number_font')):
        color = (k.get(source) or {}).get('color') if isinstance(k.get(source), dict) else None
        if _int(color) and 0 <= color <= 19:
            out[key] = color
    return out


def convert(z: zipfile.ZipFile, formations: dict[int, list[int]] | None = None) -> Bundle:
    """The package as share records (origin 'package'). formations: the game's generic formations {id: 11
    positions}, to find the formation of a team that has none of its own (from its starters)."""
    manifest = read_manifest(z)
    c = _Converter(z, manifest, formations)
    records = c.convert()
    source = manifest.get('source') or {}
    # where its items come from: the patch name (none: nothing tells this package from another, all come in as new)
    origin = share_source(source.get('patch_name'))
    for rec in records:
        rec['origin'] = {'source': origin, 'id': rec['id']} if origin else None
    meta = {'tool': manifest.get('tool'), 'created_at': manifest.get('created_at'),
            'patch_name': source.get('patch_name'), 'credits': manifest.get('credits')}
    return Bundle(records, 'package', meta, warnings=c.warnings)
