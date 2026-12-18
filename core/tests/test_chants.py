"""A team's crowd chants: checked as SPS recordings, brought by an extractor package, uploaded, removed and exported."""
import os

import pytest

from f14mod import chants, share
from f14mod.project import Project
from test_share import FakeDest
from test_share_package import _package, _rewrite


def _sps(payload: bytes = b'audio') -> bytes:
    """A small SPS recording: header block, one data block, end block (kind + 24-bit big-endian size)."""
    def block(kind, body):
        return bytes([kind]) + (len(body) + 4).to_bytes(3, 'big') + body
    return block(0x48, b'head') + block(0x44, payload) + block(0x45, b'')


def test_an_sps_recording_is_checked_and_a_bank_slot_prefix_dropped():
    data = _sps()
    assert chants.check(data) == data
    assert chants.check(b'slot' + bytes(0x2c) + data + b'tail') == data
    for bad in (b'', b'RIFF0000WAVE', data[:-4], bytes([0x44]) + data[1:]):
        with pytest.raises(chants.ChantError):
            chants.check(bad)


def test_the_package_chants_come_in_with_the_team(tmp_path):
    path = _package(tmp_path)
    uses = [{'group': 'TEAM_HIGH', 'group_key': 1, 'parameter_key': 2, 'event_ids': [3], 'dataset_id': 4, 'row': 5}]

    def add(manifest, files):
        manifest['teams'][0]['chants'] = [
            {'id': 'chants_03-02ce1e40', 'name': 'PALM0901', 'sample_id': 2269, 'audio': 'teams/1043/chants/a.sps',
             'source_path': 'audiodata/chants/chants_03.sbs', 'source_offset': 0x02ce1e40, 'uses': uses},
            {'id': 'broken', 'name': None, 'sample_id': 1, 'audio': 'teams/1043/chants/b.sps'},
            {'id': 'missing', 'name': None, 'sample_id': 2, 'audio': 'teams/1043/chants/c.sps'}]
        files['teams/1043/chants/a.sps'] = _sps(b'PALM')
        files['teams/1043/chants/b.sps'] = b'not a chant'
    _rewrite(path, add)
    bundle = share.read(path)
    assert any('broken' in w for w in bundle.warnings) and any('missing' in w for w in bundle.warnings)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    tid = ids['team:1043']['id']
    [chant] = dst.team_chants(tid)
    assert (chant['id'], chant['name'], chant['sample_id']) == ('chants_03-02ce1e40', 'PALM0901', 2269)
    assert chant['meta'] == {'source_path': 'audiodata/chants/chants_03.sbs', 'source_offset': 0x02ce1e40,
                             'uses': uses}
    assert dst.team_chant_file(tid, chant['id']) == _sps(b'PALM')

    # the app's own zip carries them too
    w = share.Writer()
    w.add(dst, 'team', tid)
    out = os.path.join(tmp_path, 'share.zip')
    w.write(out)
    again = Project(os.path.join(tmp_path, 'again.sqlite'))
    bundle = share.read(out)
    dest = FakeDest(again)
    ids = share.plan(bundle, dest)
    share.apply(again, bundle, ids, set(ids), dest)
    [copy] = again.team_chants(ids[f'team:{tid}']['id'])
    assert copy['meta'] == chant['meta'] and again.team_chant_file(ids[f'team:{tid}']['id'], copy['id']) == _sps(b'PALM')


def test_an_uploaded_chant_edits_a_game_team_and_removing_it_gives_the_team_back(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    data = _sps()
    cid = chants.new_id(data)
    p.add_team_chant(241, cid, data, 'Mine')
    assert [(c['id'], c['name']) for c in p.team_chants(241)] == [(cid, 'Mine')]
    assert 241 in p.edited('team') and p.dates('team', 241)[1]
    folder = p.file_path('chants')
    assert [n for n in os.listdir(folder) if n.endswith('.sps')]
    p.remove_team_chant(241, cid)
    assert p.team_chants(241) == [] and 241 not in p.edited('team')
    assert not os.listdir(folder)  # its file went with it


def test_deleting_a_created_team_takes_its_chants(tmp_path):
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.create('team', 131001, {'full': {'*': 'T01'}}, {})
    p.add_team_chant(131001, 'x', _sps())
    p.delete('team', 131001)
    assert p.team_chants(131001) == []


def test_each_chant_is_picked_in_the_import_tree(tmp_path):
    path = _package(tmp_path)

    def add(manifest, files):
        manifest['teams'][0]['chants'] = [
            {'id': 'a', 'name': 'A01', 'sample_id': 1, 'audio': 'c/a.sps',
             'uses': [{'group': 'TEAM_HIGH'}, {'group': 'TEAM_HIGH'}, {'group': 'TEAM_GOAL'}]},
            {'id': 'b', 'name': 'A02', 'sample_id': 2, 'audio': 'c/b.sps'}]
        files.update({'c/a.sps': _sps(b'A'), 'c/b.sps': _sps(b'B')})
    _rewrite(path, add)
    bundle = share.read(path)
    choices = {}
    rows = share.chant_preview(bundle, choices)['team:1043']
    assert [(r['name'], r['groups']) for r in rows] == [('A01', ['TEAM_HIGH', 'TEAM_GOAL']), ('A02', [])]
    assert set(choices) == {r['key'] for r in rows}
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    chosen = {k for k, v in ids.items() if v['default']} | {rows[1]['key']}  # A01 left out
    share.apply(dst, bundle, ids, chosen, dest, choices=choices)
    assert [c['name'] for c in dst.team_chants(ids['team:1043']['id'])] == ['A02']
