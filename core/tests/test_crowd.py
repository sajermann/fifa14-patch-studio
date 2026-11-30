"""The crowd's flags and banner of a team (f14mod.crowd): imported from a package, drawn, written on a game file."""
import os

import fakegame
from f14mod import crowd, rx3, share
from f14mod.project import Project
from test_share import FakeDest
from test_share_package import _package, _rewrite


def test_a_package_brings_the_crowd_flags_and_banner_as_the_teams_pictures(tmp_path):
    def change(manifest, files):
        manifest['teams'][0]['crowd'] = {
            'flags': {'images': [f'teams/1043/crowd/flag_{i}.png' for i in range(4)], 'source_path': 'x'},
            'banner': {'image': 'teams/1043/crowd/banner.png', 'source_path': 'y'}}
        files.update({f'teams/1043/crowd/flag_{i}.png': f'FLAG {i}'.encode() for i in range(4)})
        files['teams/1043/crowd/banner.png'] = b'BANNER'
    path = _package(tmp_path)
    _rewrite(path, change)
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    bundle = share.read(path)
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    tid = ids['team:1043']['id']
    assert [dst.picture('team', tid, slot)[0] for slot in crowd.FLAG_SLOTS] == [f'FLAG {i}'.encode() for i in range(4)]
    assert dst.picture('team', tid, crowd.BANNER_SLOT)[0] == b'BANNER'
    assert set(dst.picture_dates('team', tid, crowd.SLOTS)) == set(crowd.SLOTS)


def test_a_package_without_crowd_brings_no_pictures(tmp_path):
    dst = Project(os.path.join(tmp_path, 'dst.sqlite'))
    bundle = share.read(_package(tmp_path))
    dest = FakeDest(dst)
    ids = share.plan(bundle, dest)
    share.apply(dst, bundle, ids, {k for k, v in ids.items() if v['default']}, dest)
    assert dst.picture_dates('team', ids['team:1043']['id'], crowd.SLOTS) == {}


class _Files:
    def __init__(self, own):
        self.own = own

    def read(self, path):
        return self.own.get(path)


def test_the_flags_go_on_the_models_file_in_its_order_and_a_drawn_flag_shows_the_crest():
    model = fakegame.number_font_rx3((10, 120, 60), count=4)
    files = _Files({crowd.FLAG.format(383): model})
    pictures = [crowd.draw_flag(i, None, [200, 0, 0], [255, 255, 255]) for i in range(4)]
    data = crowd.flag_file(files, 120500, 383, pictures)
    assert len(data) == len(model)
    found = crowd.textures(data)
    corners = [img.convert('RGB').getpixel((0, 0)) for img in found]  # scaled to the model's size: about the colors
    assert corners[0][1] > 240 and all(c[0] > 190 and c[1] < 20 for c in corners[1:])  # white edge, then red ones
    assert crowd.flag_file(_Files({}), 120500, 120400, pictures) is None  # no game file to follow: nothing written
    crest = fakegame.Image.new('RGBA', (64, 64), (0, 0, 255, 255))
    assert crowd.draw_flag(0, crest, [200, 0, 0], [255, 255, 255]).getpixel((64, 64))[:3] == (0, 0, 255)
    assert len(rx3.textures(rx3.unpack(data))) == 4
