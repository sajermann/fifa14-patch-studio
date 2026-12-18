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


def test_a_chant_plays_in_the_groups_picked_or_else_in_its_source_ones(tmp_path):
    assert chants.groups_of({'uses': [{'group': 'TEAM_LOW'}, {'group': 'CLUB_ANTHEM'}, {'group': 'REGION_LOW'}]}) == [
        'CLUB_ANTHEM', 'TEAM_LOW']
    assert chants.groups_of({'uses': [{'group': 'TEAM_LOW'}], 'groups': []}) == []
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    p.add_team_chant(241, 'x', _sps(), meta={'uses': [{'group': 'TEAM_LOW'}]})
    p.set_team_chant_groups(241, 'x', ['TEAM_GOAL', 'nope', 'CLUB_ANTHEM', 'TEAM_GOAL'])
    [c] = p.team_chants(241)
    assert c['meta'] == {'uses': [{'group': 'TEAM_LOW'}], 'groups': ['CLUB_ANTHEM', 'TEAM_GOAL']}
    assert chants.groups_of(c['meta']) == ['CLUB_ANTHEM', 'TEAM_GOAL']
    assert list(p.all_team_chants()) == [241]


def _bank_rows(sbr: bytes) -> dict:
    """{group key: {team: [(offset, sample id)]}} of an index made by chantbank (read independently of it)."""
    u = lambda pos, w=4: int.from_bytes(sbr[pos:pos + w], 'little')  # noqa: E731

    def values(ds, tag):
        count, start = u(ds + 0x38), ds + 0x48
        for k in range(3):
            pos = start + k * 0x18
            if sbr[pos:pos + 4] == tag:
                mode, b6, b7, base = sbr[pos + 5], sbr[pos + 6], sbr[pos + 7], u(pos + 8, 8)
                if mode == 0:
                    return [base] * count
                if mode == 1:
                    step = int.from_bytes(sbr[pos + 6:pos + 8], 'little', signed=True)
                    return [base + step * i for i in range(count)]
                table = u(pos + 0x10)
                return [base + (u(table + i * b7, b7) << b6) for i in range(count)]

    out = {}
    for i in range(u(0x0A, 2)):
        ds = u(u(0x18) + 8 * i)
        assert sbr[ds:ds + 4] == b'TESD'
        param = ds + 0xB0
        n, width, base = u(param + 4, 3), sbr[param + 7], u(param + 8)
        ids = [base + u(u(param + 0x10) + k * width, width) for k in range(n)] if width else [base]
        limits = list(sbr[u(ds + 0x90):u(ds + 0x90) + n + 1])
        offsets, samples = values(ds, b'FFO.'), values(ds, b'DIS.')
        assert values(ds, b'SBS.') == [6] * u(ds + 0x38)
        out[u(ds + 0x0C)] = {t: list(zip(offsets, samples))[limits[k]:limits[k + 1]] for k, t in enumerate(ids)}
    return out


def test_a_chant_bank_index_selects_each_team_its_rows():
    from f14mod import chantbank
    groups = [chantbank.Group('TEAM_HIGH', 0x771F8A92, 0xFB6A7C8F, {120002: [(0x20, 7300), (0x4A0, 7301)],
                                                                    120001: [(0x20, 7302)], 383: [(0x900, 7303)]}),
              chantbank.Group('CLUB_ANTHEM', 0xD14811DE, 0xC6740A0F, {131071: [(0x20, 9000)]}),
              chantbank.Group('TEAM_LOW', 1, 2)]
    sbr = chantbank.index(chantbank.bank_id('chants_04'), groups)
    assert sbr[:4] == b'SBle' and int.from_bytes(sbr[4:8], 'little') == len(sbr) and len(sbr) % 16 == 0
    assert int.from_bytes(sbr[0x0A:0x0C], 'little') == 2  # the group without rows is left out
    assert _bank_rows(sbr) == {0x771F8A92: {383: [(0x900, 7303)], 120001: [(0x20, 7302)],
                                            120002: [(0x20, 7300), (0x4A0, 7301)]},
                               0xD14811DE: {131071: [(0x20, 9000)]}}
    # one chain of pointers, in file order, from 0x18 to the end mark
    slot, seen = 0x18, []
    while slot != chantbank.NO_NEXT:
        seen.append(slot)
        slot = int.from_bytes(sbr[slot + 4:slot + 8], 'little')
    assert seen == sorted(seen) and len(seen) > 10
    assert sorted(chantbank.sample_ids(sbr)) == [7300, 7301, 7302, 7303, 9000]
    with pytest.raises(chantbank.BankError):
        chantbank.index(1, [chantbank.Group('TEAM_HIGH', 1, 2, {t: [(0x20, t)] for t in range(256)})])
    stream, offsets = chantbank.stream([b'ab', b'cde'])
    assert stream[:4] == b'data' and offsets == [0x20, 0x40] and stream[0x40:0x43] == b'cde'


def test_any_sound_becomes_a_recording_laid_out_like_the_games():
    np = pytest.importorskip('numpy')
    pytest.importorskip('lameenc')
    t = np.arange(44100) / 44100
    sps = chants.from_pcm((np.sin(2 * np.pi * 440 * t) * 12000).astype('<i2'), 44100)  # 1 s mono at 44.1 kHz
    assert chants.check(sps) == sps
    assert sps[4:8] == bytes.fromhex('1604bb80')  # SPS, EA-Layer3 v2, stereo, 48 kHz
    total = int.from_bytes(sps[8:12], 'big') & 0x1FFFFFFF
    pos, blocks = 12, []
    while sps[pos] == 0x44:
        size = int.from_bytes(sps[pos + 1:pos + 4], 'big')
        blocks.append((size, int.from_bytes(sps[pos + 4:pos + 8], 'big'), sps[pos + 8] >> 7))
        pos += size
    assert sps[pos:] == bytes.fromhex('45000004')
    assert [b[1] for b in blocks[:2]] == [576, 576] and [b[2] for b in blocks[:3]] == [1, 1, 0]  # extended, then not
    assert all(b[1] == 17 * 576 for b in blocks[2:-1]) and sum(b[1] for b in blocks) == total >= 48000
    with pytest.raises(chants.ChantError):
        chants.from_pcm(np.zeros(0, '<i2'), 44100)


EVENTS_XML = b'''<AudioFramework><Module><PlayerPatch><GraffitiEventGroup>
<GraffitiEvent EventId="108"><GraffitiBank SampleGroupName="CLUB_ANTHEM" SampleGroupKey="0xD14811DE">
<SelectionParm Name="sfx_team_id" SampleParameterKey="0xC6740A0F" /></GraffitiBank></GraffitiEvent>
<GraffitiEvent EventId="103"><GraffitiBank SampleGroupName="TEAM_HIGH" SampleGroupKey="0x771F8A92">
<SelectionParm Name="sfx_team_id" SampleParameterKey="0xFB6A7C8F" /></GraffitiBank>
<GraffitiBank SampleGroupName="REGION_LOW" SampleGroupKey="0x5210F3BB">
<SelectionParm Name="sfx_region_id" SampleParameterKey="0x1" /></GraffitiBank></GraffitiEvent>
</GraffitiEventGroup></PlayerPatch></Module></AudioFramework>'''


def _asset_index(*banks: str) -> bytes:
    entries = ''.join(f'\r\n    <AssetDescription Name="Install" Type="EAAudioSampleBank">\r\n'
                      f'      <AssetAttribute Name="Path" Value="audiodata/chants/chants" />\r\n'
                      f'      <AssetAttribute Name="BankName" Value="{b}" />\r\n    </AssetDescription>' for b in banks)
    return f'\ufeff<AudioFramework>\r\n  <AssetStore>{entries}\r\n    <AssetDescription Name="Other" />\r\n' \
           f'  </AssetStore>\r\n</AudioFramework>'.encode('utf-8')


class _Files:
    def __init__(self, data):
        self.data = data

    def read(self, path):
        return self.data.get(path)


class _Out:
    def __init__(self):
        self.entries = {}

    def put(self, path, data):
        self.entries[path] = data


def test_the_patch_puts_the_chants_in_banks_of_its_own_after_the_games(tmp_path):
    from f14mod import builder, chantbank
    game = chantbank.index(9, [chantbank.Group('TEAM_HIGH', 0x771F8A92, 0xFB6A7C8F, {1: [(0x20, 7500)]})])
    files = _Files({builder.CHANT_EVENTS: EVENTS_XML, builder.ASSET_INDEX: _asset_index('chants_01', 'chants_03'),
                    'audiodata/chants/chants/chants_01.sbr': game})
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    assert builder.write_chants(files, p, _Out()) is None  # no chants: nothing written
    anthem, high, unused = _sps(b'anthem'), _sps(b'high'), _sps(b'unused')
    p.add_team_chant(120001, 'a', anthem, meta={'groups': ['CLUB_ANTHEM']})
    p.add_team_chant(120001, 'h', high, meta={'uses': [{'group': 'TEAM_HIGH'}, {'group': 'CLUB_ANTHEM'}]})
    p.add_team_chant(120001, 'u', unused, meta={'groups': []})
    p.add_team_chant(383, 'h', high, meta={'groups': ['TEAM_HIGH', 'TEAM_GOAL']})  # TEAM_GOAL: not in these events
    out = _Out()
    summary = builder.write_chants(files, p, out)
    assert summary == {'teams': 2, 'recordings': 3, 'banks': ['chants_02']}
    sbr, sbs = out.entries['audiodata/chants/chants/chants_02.sbr'], out.entries['audiodata/chants/chants/chants_02.sbs']
    rows = _bank_rows(sbr)
    at = {o: chants.check(sbs[o:]) for o in {r[0] for team in rows.values() for v in team.values() for r in v}}
    assert {k: {t: [at[o] for o, _ in v] for t, v in team.items()} for k, team in rows.items()} == {
        0xD14811DE: {120001: [anthem, high]}, 0x771F8A92: {383: [high], 120001: [high]}}
    assert sorted(s for team in rows.values() for v in team.values() for _, s in v) == [7501, 7502, 7503, 7504]
    xml = out.entries[builder.ASSET_INDEX].decode('utf-8-sig')
    assert xml.index('"chants_03"') < xml.index('"chants_02"') < xml.index('Name="Other"')
    assert '\r\n    <AssetDescription Name="Install" Type="EAAudioSampleBank">\r\n      <AssetAttribute Name="Path" ' \
           'Value="audiodata/chants/chants" />\r\n      <AssetAttribute Name="BankName" Value="chants_02" />' in xml
    assert out.entries[builder.ASSET_INDEX].startswith(b'\xef\xbb\xbf')


def test_more_rows_than_a_bank_holds_go_to_another_bank(tmp_path):
    from f14mod import builder, chantbank
    files = _Files({builder.CHANT_EVENTS: EVENTS_XML, builder.ASSET_INDEX: _asset_index('chants_01')})
    p = Project(os.path.join(tmp_path, 'p.sqlite'))
    for t in range(3):
        for k in range(100):
            data = _sps(f'{t}-{k}'.encode())
            p.add_team_chant(120001 + t, f'c{k}', data, meta={'groups': ['TEAM_HIGH']})
    out = _Out()
    assert builder.write_chants(files, p, out)['banks'] == ['chants_02', 'chants_03']
    first = _bank_rows(out.entries['audiodata/chants/chants/chants_02.sbr'])[0x771F8A92]
    second = _bank_rows(out.entries['audiodata/chants/chants/chants_03.sbr'])[0x771F8A92]
    assert sorted(first) == [120001, 120002] and sorted(second) == [120003] and chantbank.MAX_ROWS == 255
