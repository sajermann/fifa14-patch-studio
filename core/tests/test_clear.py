"""Emptying the whole project (the settings' danger zone): nothing created or edited is left, nor its files."""
import os

from f14mod.project import Project


def test_clear_leaves_an_empty_project_with_its_id(tmp_path):
    p = Project(str(tmp_path / 'project.sqlite'))
    uid = p.uid()
    p.create('team', 131001, names={'full': {'*': 'A01'}})
    p.create('league', 2001, names={'full': {'*': 'L01'}})
    p.save('player', 7, fields={'height': 180})
    p.set_picture('team', 131001, 'crest', b'\x89PNG-test')
    files = os.path.join(str(tmp_path), 'project_files')
    assert any(names for _, _, names in os.walk(files))

    assert p.clear() >= 1
    assert p.counts() == {}
    assert p.created('team') == [] and p.fields('player', 7) == {} and p.names('team', 131001) == {}
    assert p.picture('team', 131001, 'crest') is None
    assert not any(names for _, _, names in os.walk(files))
    assert p.uid(create=False) == uid
    p.create('team', 131001, names={'full': {'*': 'A02'}})  # still a working project
    assert p.created('team') == [131001]
