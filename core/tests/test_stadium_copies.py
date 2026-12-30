"""Stadiums of a package that are the game's own, untouched: left out of an import, and the copies a project has."""
import json
import os
import sqlite3

import pytest

from f14mod import share, stadium_copies
from f14mod.project import Project
from test_share import FIRST, GAME, FakeDest
from test_share_package import _package, _rewrite

SID = 1  # a stadium FakeDest's game has
SCENE = {'data/sceneassets/stadium/stadium_1.rx3': b'S01 scene',
         'data/sceneassets/stadium/stadium_1_1_textures.rx3': b'S01 day',
         'data/sceneassets/stadium/stadium_1_3_textures.rx3': b'S01 night',
         'data/sceneassets/crowdplacement/crowd_1_1.dat': b'S01 crowd',
         'data/sceneassets/fx/glares_1_0.rx3': b'S01 glares'}


class Files:
    """The game's files."""

    def __init__(self, files=SCENE):
        self.files = dict(files)

    def exists(self, path):
        return path in self.files

    def read(self, path):
        return self.files.get(path)


class Dest(FakeDest):
    def __init__(self, project, files):
        super().__init__(project)
        self.files = files

    def match(self, kind, source, source_id):
        return self.p.find_origin(kind, source, source_id)

    def changed_since_import(self, kind, oid):
        return self.p.changed_since_import(kind, oid)

    def current(self, kind, oid):
        return share.current_record(self.p, kind, oid)

    def untouched(self, bundle, rec):
        return stadium_copies.of_package(self.files, bundle, rec, {'name': 'Game name'})


def _with_stadium(tmp_path, change=None, **more):
    path = _package(tmp_path)
    scene = dict(SCENE)
    if change:
        change(scene)

    def add(manifest, files):
        files.update({f'game/{p}': data for p, data in scene.items()})
        manifest['stadiums'] = [{'source_id': SID, 'names': {'database': 'S01'}, 'files': {p: f'game/{p}' for p in scene},
                                 'raw': {'stadiums': [{'stadiumid': SID}]}, **more}]
    _rewrite(path, add)
    return path


def _import(tmp_path, path, take=()):
    project = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest, bundle = Dest(project, Files()), share.read(path)
    ids = share.plan(bundle, dest)
    chosen = {k for k, v in ids.items() if v['default']} | set(take)
    share.apply(project, bundle, ids, chosen, dest)
    return project, ids


def test_an_untouched_stadium_stays_out_and_its_team_plays_in_the_games(tmp_path):
    assert SID in GAME['stadium']
    project, ids = _import(tmp_path, _with_stadium(tmp_path))
    plan = ids[f'stadium:{SID}']
    assert (plan['default'], plan['game_has'], plan['differs']) == (False, True, ['name'])
    assert project.created('stadium') == []
    assert project.team_stadium(ids['team:1043']['id']) == SID


def test_an_untouched_stadium_the_user_ticks_comes_in_as_a_new_one(tmp_path):
    project, ids = _import(tmp_path, _with_stadium(tmp_path), take=[f'stadium:{SID}'])
    new = ids[f'stadium:{SID}']['id']
    assert new >= FIRST['stadium'] and project.created('stadium') == [new]
    assert project.team_stadium(ids['team:1043']['id']) == new


@pytest.mark.parametrize('change', [
    lambda s: s.update({'data/sceneassets/stadium/stadium_1.rx3': b'S02 scene'}),
    lambda s: s.update({'data/sceneassets/stadium/stadium_1_3_textures.rx3': b'S02 night'}),
    lambda s: s.update({'data/sceneassets/crowdplacement/crowd_1_1.dat': b'S02 crowd'}),
    lambda s: s.update({'data/sceneassets/fx/glares_1_0.rx3': b'S02 glares'}),
    lambda s: s.update({'data/sceneassets/stadium/specificstadium_1_9.rx3': b'one more'}),
    lambda s: s.pop('data/sceneassets/stadium/stadium_1_3_textures.rx3'),
])
def test_a_stadium_with_any_other_scene_file_comes_in(tmp_path, change):
    project, ids = _import(tmp_path, _with_stadium(tmp_path, change))
    assert ids[f'stadium:{SID}']['default'] and not ids[f'stadium:{SID}'].get('game_has')
    assert project.created('stadium') == [ids[f'stadium:{SID}']['id']]


def test_a_stadium_with_a_dressing_of_its_own_comes_in(tmp_path):
    # (a picture the package has)
    path = _with_stadium(tmp_path, dressings=[{'tournament': None, 'image': 'teams/1043/crest.png'}])
    _, ids = _import(tmp_path, path)
    assert ids[f'stadium:{SID}']['default']
    path = _with_stadium(tmp_path, dressings=[{'tournament': 7, 'image': 'teams/1043/crest.png'}])
    assert share.read(path).by_key()[f'stadium:{SID}']['own_dressing'] is False  # a competition's


def test_the_copies_of_a_project_give_their_teams_back_to_the_games_stadium(tmp_path):
    path = _with_stadium(tmp_path)
    project, ids = _import(tmp_path, path, take=[f'stadium:{SID}'])
    copy, team = ids[f'stadium:{SID}']['id'], ids['team:1043']['id']
    project.create('stadium', copy + 1)  # the user's own, with the game's scene: not from a package
    project.set_stadium_scene(copy + 1, {stadium_copies.STADIUM_SCENE_NAME: b'S01 scene'})
    kept = project.stadium_scene_stored(copy, 'data/sceneassets/crowdplacement/crowd_#_1.dat').path
    assert stadium_copies.in_project(Files(), project) == {copy: SID}

    out = stadium_copies.replace(Files(), project, [copy, copy + 1])
    assert (out['replaced'], out['teams']) == ([copy], 1)
    assert project.created('stadium') == [copy + 1] and project.team_stadium(team) == SID
    assert not os.path.exists(kept)

    # the backup is the project as it was, with the files that left
    con = sqlite3.connect(os.path.join(out['backup'], 'dst.sqlite'))
    assert con.execute('SELECT stadium_id FROM team_stadiums WHERE team_id = ?', (team,)).fetchone() == (copy,)
    con.close()
    before = Project(os.path.join(out['backup'], 'dst.sqlite'))
    assert before.stadium_scene_file(copy, 'data/sceneassets/crowdplacement/crowd_#_1.dat') == b'S01 crowd'

    # the same package again: nothing comes back
    bundle = share.read(path)
    ids = share.plan(bundle, Dest(project, Files()))
    assert ids[f'stadium:{SID}']['game_has'] and not ids[f'stadium:{SID}']['default']


def test_a_copy_already_in_the_project_is_updated_by_its_package(tmp_path):
    path = _with_stadium(tmp_path)
    project, ids = _import(tmp_path, path, take=[f'stadium:{SID}'])
    again = share.plan(share.read(path), Dest(project, Files()))[f'stadium:{SID}']
    assert (again['reason'], again['id']) == ('updates', ids[f'stadium:{SID}']['id'])


def test_a_changed_scene_is_not_a_copy(tmp_path):
    project, ids = _import(tmp_path, _with_stadium(tmp_path), take=[f'stadium:{SID}'])
    copy = ids[f'stadium:{SID}']['id']
    project.set_stadium_scene(copy, {stadium_copies.STADIUM_SCENE_NAME: b'mine'})
    assert stadium_copies.in_project(Files(), project) == {}
    assert stadium_copies.replace(Files(), project, [copy]) == {'replaced': [], 'teams': 0, 'backup': None}


def test_the_lights_that_differ_are_told(tmp_path):
    path = _with_stadium(tmp_path, lighting='stadiums/1/lighting.json')

    def add(manifest, files):
        files['stadiums/1/lighting.json'] = json.dumps({'1': {'env_dry': [1.0]}}).encode()
    _rewrite(path, add)
    _, ids = _import(tmp_path, path)
    assert ids[f'stadium:{SID}']['differs'] == ['name', 'lighting']


@pytest.mark.parametrize('field, value', [('technical_areas', [900, -3500, 600, -3650, 300, -3500, 100, -3650]),
                                          ('bench_seats', [-700, -600, -500, -4000, 0, 500, 600, 700, -4000, 0])])
def test_a_stadium_the_user_changed_starts_unticked(tmp_path, field, value):
    """The same package again: a stadium with places of the user's (coaches, substitutes) is not replaced unless ticked."""
    path = _with_stadium(tmp_path, lambda s: s.update({'data/sceneassets/stadium/stadium_1.rx3': b'S02 scene'}))
    project, ids = _import(tmp_path, path)
    sid = ids[f'stadium:{SID}']['id']
    again = share.plan(share.read(path), Dest(project, Files()))[f'stadium:{SID}']
    assert (again['reason'], again['changed'], again['default']) == ('updates', False, True)
    project.now = lambda: 4_000_000_000  # what the user does after the import
    project.save('stadium', sid, project.names('stadium', sid), {**project.fields('stadium', sid), field: value})
    bundle, dest = share.read(path), Dest(project, Files())
    plan = share.plan(bundle, dest)
    assert (plan[f'stadium:{SID}']['reason'], plan[f'stadium:{SID}']['changed'], plan[f'stadium:{SID}']['default']) == (
        'updates', True, False)
    share.apply(project, bundle, plan, {k for k, v in plan.items() if v['default']}, dest)
    assert project.fields('stadium', sid)[field] == value


def test_a_copy_with_other_coaches_areas_says_so(tmp_path):
    areas = {a: [1.0, 2.0, 3.0, 4.0] for a in ('home', 'away', 'warmup_home', 'warmup_away')}
    path = _with_stadium(tmp_path, technical_areas='stadiums/1/technical_areas.json')
    _rewrite(path, lambda manifest, files: files.update({'stadiums/1/technical_areas.json': json.dumps(areas).encode()}))
    _, ids = _import(tmp_path, path)
    assert ids[f'stadium:{SID}']['game_has'] and ids[f'stadium:{SID}']['differs'] == ['name', 'technical']
