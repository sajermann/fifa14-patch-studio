"""An update that keeps some parts of the entity as the project has them (share.UPDATE_GROUPS, apply's keep)."""
import os

from f14mod import fields as fieldspecs, share
from f14mod.project import OWN_TABLES, Project
from test_share_update import OriginDest, _repack


class GroupsDest(OriginDest):
    """OriginDest that also gives the entity as the project has it (as the backend's GameDestination)."""

    def current(self, kind, oid):
        return share.current_record(self.p, kind, oid)

    def imported_groups(self, kind, oid):
        return self.p.imported_groups(kind, oid)


def _import(dst: Project, path: str, keep=None, as_new=()) -> dict:
    bundle = share.read(path)
    dest = GroupsDest(dst)
    ids = share.as_new(share.plan(bundle, dest), as_new)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest, keep=keep)
    return ids


def _plan(dst: Project, path: str) -> dict:
    return share.plan(share.read(path), GroupsDest(dst))


def _v2(manifest):
    manifest['teams'][0]['names']['full'] = 'T01 v2'
    manifest['leagues'][0]['names']['full'] = 'L01 v2'


def _two_leagues(change=None):
    """The test package with a second league (8, no teams) next to league 7 (team 1043)."""
    def go(manifest):
        league = manifest['leagues'][0]
        manifest['leagues'].append({**league, 'source_id': 8, 'names': {'database': 'L02 DB', 'full': 'L02'},
                                    'level': 2, 'team_ids': [], 'raw': {'leagues': [{'leagueid': 8, 'level': 2}]}})
        if change:
            change(manifest)
    return go


def _later(p: Project):
    p.now = lambda: 4_000_000_000  # what the user does after the import


def _my_lineup(dst: Project, team: int) -> list[dict]:
    """The user's formation and squad: another formation and the two players' spots and numbers swapped."""
    _later(dst)
    dst.save('team', team, dst.names('team', team), {**dst.fields('team', team), 'formation': 7})
    squad = dst.roster(team)
    mine = [{**squad[1], 'jersey': 9, 'slot': 25}, {**squad[0], 'jersey': 2, 'slot': 0}]
    dst.set_roster(team, mine)
    return dst.roster(team)


def test_a_changed_update_lists_only_the_parts_that_differ(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    _my_lineup(dst, team)
    ids = _plan(dst, _repack(tmp_path, 'v2.zip', change=_v2))
    assert ids['team:1043']['changed'] is True
    # the name changed in the zip, the lineup in the project
    assert ids['team:1043']['groups'] == [{'key': 'club', 'edited': False},
                                          {'key': 'lineup', 'edited': True, 'outside': 0}]
    # not changed since: nothing to keep (it is updated whole, as before)
    assert ids['player:9002']['changed'] is False and ids['player:9002']['groups'] == []


def test_the_same_package_again_shows_no_group_for_what_the_user_did_not_change(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    _later(dst)
    dst.save('team', team, {'full': {'*': 'T01 mine'}}, dst.fields('team', team))
    ids = _plan(dst, _repack(tmp_path, 'v1b.zip'))
    assert ids['team:1043']['groups'] == [{'key': 'club', 'edited': True}]  # the name only: crest, kits, squad... are the same


def test_keeping_the_lineup_updates_the_rest_of_the_team(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    mine = _my_lineup(dst, team)
    captain = dst.fields('team', team).get('captainid')
    _import(dst, _repack(tmp_path, 'v2.zip', change=_v2), keep={'team:1043': {'lineup'}})
    assert dst.names('team', team)['full'] == {'*': 'T01 v2'}  # the rest came from the zip
    values = dst.fields('team', team)
    assert values['formation'] == 7 and values.get('captainid') == captain
    assert dst.roster(team) == mine
    assert dst.picture('team', team, 'crest') is not None


def test_without_keep_an_update_is_whole_as_before(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    _my_lineup(dst, team)
    _import(dst, _repack(tmp_path, 'v2.zip', change=_v2))
    assert dst.fields('team', team)['formation'] == 5
    assert [(r['jersey'], r['slot']) for r in dst.roster(team)] == [(10, 25), (1, 0)]


def test_keeping_the_league_lists_keeps_a_team_moved_to_another_league(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip', change=_two_leagues()))
    a, b, team = first['league:7']['id'], first['league:8']['id'], first['team:1043']['id']
    assert dst.members(a) == [team] and not dst.members(b)
    _later(dst)
    dst.set_members(a, [])  # relegated
    dst.set_members(b, [team])
    path = _repack(tmp_path, 'v2.zip', change=_two_leagues(_v2))
    ids = _plan(dst, path)
    assert ids['league:7']['groups'] == [{'key': 'data', 'edited': False},  # v2 renames it
                                         {'key': 'teams', 'edited': True, 'outside': 1}]
    assert {'key': 'teams', 'edited': True, 'outside': 0} in ids['league:8']['groups']
    _import(dst, path, keep={'league:7': {'teams'}, 'league:8': {'teams'}})
    assert dst.members(a) == [] and dst.members(b) == [team]  # in one league only
    assert dst.names('league', a)['full'] == {'*': 'L01 v2'}  # the rest of the league came from the zip


def test_an_updated_team_does_not_join_its_league_again_when_the_league_is_left_out(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip', change=_two_leagues()))
    a, b, team = first['league:7']['id'], first['league:8']['id'], first['team:1043']['id']
    _later(dst)
    dst.set_members(a, [])  # relegated
    dst.set_members(b, [team])
    bundle = share.read(_repack(tmp_path, 'v2.zip', change=_two_leagues(_v2)))
    dest = GroupsDest(dst)
    ids = share.plan(bundle, dest)
    chosen = {k for k, v in ids.items() if v['default']} - {'league:7', 'league:8'}
    share.apply(dst, bundle, ids, chosen, dest)
    assert dst.names('team', team)['full'] == {'*': 'T01 v2'}
    assert dst.members(a) == [] and dst.members(b) == [team]  # where the user put it


def test_a_save_that_changed_nothing_of_the_zip_is_not_a_change_that_gets_lost(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    names = dst.names('team', team)
    _later(dst)
    dst.save('team', team, {**names, 'full': {'*': 'T01 mine'}}, dst.fields('team', team))
    dst.now = lambda: 4_100_000_000
    dst.save('team', team, names, dst.fields('team', team))  # back as it came
    assert dst.changed_since_import('team', team)
    ids = _plan(dst, _repack(tmp_path, 'v1b.zip'))
    assert ids['team:1043']['changed'] is False and ids['team:1043']['groups'] == []


def test_a_league_from_before_the_digests_shows_its_list_as_the_users_even_unchanged_since(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip', change=_two_leagues()))
    a, b, team = first['league:7']['id'], first['league:8']['id'], first['team:1043']['id']
    _later(dst)
    dst.set_members(a, [])
    dst.set_members(b, [team])
    # an import that kept the lists before the digests existed: dates as it left them, no digests
    _import(dst, _repack(tmp_path, 'v2.zip', change=_two_leagues()), keep={'league:7': {'teams'}, 'league:8': {'teams'}})
    dst.set_imported_groups([('league', a, None), ('league', b, None)])
    assert not dst.changed_since_import('league', a)
    ids = _plan(dst, _repack(tmp_path, 'v3.zip', change=_two_leagues()))
    assert ids['league:7']['changed'] is True
    assert ids['league:7']['groups'] == [{'key': 'teams', 'edited': True, 'outside': 1}]


def test_a_list_kept_at_the_last_import_is_still_the_users_on_the_next_one(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip', change=_two_leagues()))
    a, b, team = first['league:7']['id'], first['league:8']['id'], first['team:1043']['id']
    _later(dst)
    dst.set_members(a, [])
    dst.set_members(b, [team])
    _import(dst, _repack(tmp_path, 'v2.zip', change=_two_leagues()), keep={'league:7': {'teams'}, 'league:8': {'teams'}})
    assert not dst.changed_since_import('league', a)  # the import moved its dates
    ids = _plan(dst, _repack(tmp_path, 'v3.zip', change=_two_leagues()))
    assert ids['league:7']['changed'] is True
    assert ids['league:7']['groups'] == [{'key': 'teams', 'edited': True, 'outside': 1}]
    assert ids['team:1043']['changed'] is False and ids['team:1043']['groups'] == []


def test_an_item_updated_whole_that_the_user_changed_starts_unticked(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    boot = first['boot:30']['id']
    _later(dst)
    dst.save('boot', boot, None, {**dst.fields('boot', boot), 'name': 'B30 mine'})
    ids = _plan(dst, _repack(tmp_path, 'v2.zip'))
    assert ids['boot:30']['reason'] == 'updates' and ids['boot:30']['changed'] is True
    assert ids['boot:30']['default'] is False
    assert ids['team:1043']['default'] is True


def test_the_league_lists_of_the_zip_without_keep(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip', change=_two_leagues()))
    a, b, team = first['league:7']['id'], first['league:8']['id'], first['team:1043']['id']
    _later(dst)
    dst.set_members(a, [])
    dst.set_members(b, [team])
    _import(dst, _repack(tmp_path, 'v2.zip', change=_two_leagues(_v2)))
    assert dst.members(a) == [team] and not dst.members(b)


def test_a_kept_lineup_counts_the_players_of_the_zip_left_out_of_the_squad(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    _later(dst)
    dst.set_roster(team, dst.roster(team)[:1])  # the user took one out
    ids = _plan(dst, _repack(tmp_path, 'v2.zip'))
    assert ids['team:1043']['groups'] == [{'key': 'lineup', 'edited': True, 'outside': 1}]
    _import(dst, _repack(tmp_path, 'v2.zip'), keep={'team:1043': {'lineup'}})
    assert [r['player'] for r in dst.roster(team)] == [first['player:9001']['id']]
    assert dst.is_created('player', first['player:9002']['id'])  # still in the project, out of the squad


def test_keeping_the_look_of_a_player_keeps_his_face_and_photo(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    player = first['player:9001']['id']
    _later(dst)
    dst.set_picture('player', player, 'photo', b'my photo')
    values = dst.fields('player', player)
    dst.save('player', player, None, {**values, 'finishing': 40})

    def v2(manifest):
        manifest['players'][0]['raw']['players'][0]['finishing'] = 95
    ids = _plan(dst, _repack(tmp_path, 'v2.zip', change=v2))
    assert [g['key'] for g in ids['player:9001']['groups']] == ['ratings', 'look']
    _import(dst, _repack(tmp_path, 'v2.zip', change=v2), keep={'player:9001': {'look'}})
    assert dst.fields('player', player)['finishing'] == 95
    assert dst.picture('player', player, 'photo')[0] == b'my photo'
    assert dst.player_files(player)  # the face files are still there


def test_a_part_kept_as_it_was_is_still_the_users_on_the_next_import(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    _my_lineup(dst, team)
    _import(dst, _repack(tmp_path, 'v2.zip', change=_v2), keep={'team:1043': {'lineup'}})
    dst.now = lambda: 4_100_000_000
    dst.save('team', team, {'full': {'*': 'T01 mine'}}, dst.fields('team', team))
    ids = _plan(dst, _repack(tmp_path, 'v3.zip', change=_v2))
    # the name is the user's now, and the lineup kept last time still is
    assert ids['team:1043']['groups'] == [{'key': 'club', 'edited': True},
                                          {'key': 'lineup', 'edited': True, 'outside': 0}]


def test_an_import_from_before_the_digests_counts_every_part_that_differs_as_the_users(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    first = _import(dst, _repack(tmp_path, 'v1.zip'))
    team = first['team:1043']['id']
    dst.set_imported_groups([('team', team, None)])  # as an older import left it
    assert dst.imported_groups('team', team) is None
    _my_lineup(dst, team)
    ids = _plan(dst, _repack(tmp_path, 'v2.zip', change=_v2))
    assert [g['edited'] for g in ids['team:1043']['groups']] == [True, True]


def test_a_value_a_save_left_out_as_the_original_is_not_a_difference():
    rec = {'kind': 'team', 'fields': {'buspositioning': 1, 'balltype': 3}, 'tables': {}, 'pictures': {}}
    mine = {'kind': 'team', 'fields': {'balltype': 3}, 'tables': {}, 'pictures': {},
            'original': {'buspositioning': 1, 'balltype': 1}}
    assert share.group_digests('team', mine) == share.group_digests('team', {**rec, 'original': mine['original']})


def test_keep_is_ignored_for_an_item_that_is_not_an_update(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    ids = _import(dst, _repack(tmp_path, 'v1.zip'), keep={'team:1043': {'lineup'}})
    team = ids['team:1043']['id']
    assert dst.fields('team', team)['formation'] == 5 and len(dst.roster(team)) == 2


def test_every_part_of_a_team_player_and_league_is_in_one_group():
    for kind, groups in share.UPDATE_GROUPS.items():
        field_groups = [g for fs, _, _ in groups.values() for g in fs]
        tables = [t for _, ts, _ in groups.values() for t in ts]
        assert len(field_groups) == len(set(field_groups)) and len(tables) == len(set(tables)), kind
        assert {s.group for s in fieldspecs.SPECS[kind]} == set(field_groups), kind  # no field group left out
        assert {t for t, _ in OWN_TABLES[kind]} == set(tables), kind
        assert share.UPDATE_DEFAULT[kind] in groups
    assert share.update_group('team', 'picture', 'kit2_shorts') == 'kits'
    assert share.update_group('team', 'picture', 'crowd_flag3') == 'crowd'
    assert share.update_group('team', 'picture', 'crest') == 'crest'
    assert share.update_group('team', 'field', 'some_future_field') == 'club'
    assert share.update_group('stadium', 'field', 'name') is None
