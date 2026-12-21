"""Tournaments: kept in the project and written into the patch (fake installation only)."""
import io
import pathlib
import sqlite3

import fakegame
import pytest
from PIL import Image

from f14mod import builder, catalog, compdata, dbedit, fifa14, installer, t3db
from f14mod import tournament_files as tf
from f14mod import tournaments as tn
from f14mod.big import BigArchive
from f14mod.gamefs import DATABASE, GameFiles
from f14mod.project import Project

# Tournaments are still being worked out: these tests are off until they are settled.
pytestmark = pytest.mark.skip(reason='tournaments still being worked out')


@pytest.fixture
def installed(tmp_path):
    return fakegame.build_installed(str(tmp_path))


@pytest.fixture
def project(tmp_path):
    out = Project(str(tmp_path / 'p.sqlite'))
    out.save_tournament_settings({'year': 2027})
    return out


def cup(**more):
    return {'format': 'cup', 'country': 54, 'teams': {'mode': 'teams', 'teams': [fakegame.TEAM, fakegame.SMALL_TEAM]},
            'calendar': {'first': '2027-03-07'}, **more}


def build(installed, project, out):
    summary = builder.build(catalog.open_game(installed), project, str(out), worker_count=1)
    return summary, {p: (out / p).read_bytes() for p in summary['loose']}


def competitions(files):
    rows = {n: [r.split(',') for r in files[f'{compdata.COMPDATA}{n}.txt'].decode().splitlines()] for n in compdata.TABLES}
    return {c.code: (c, country) for c, country in compdata.competitions(compdata.load(rows))}


def disk(folder):
    return {p.relative_to(folder): p.read_bytes() for p in pathlib.Path(folder).rglob('*') if p.is_file()}


def test_the_games_files_survive_the_round_trip(installed):
    rows = compdata.read(GameFiles(installed))
    assert {n: [','.join(r) for r in v] for n, v in rows.items()} == compdata.dump(compdata.load(rows))


def test_removing_takes_what_depends_on_it(installed):
    root = compdata.load(compdata.read(GameFiles(installed)))
    removed = tf.hide_originals(root, 'keep', {13}, set())
    assert [c.code for c in removed] == ['C13', 'C14']  # the super cup takes its teams from C13
    assert [c.code for c, _ in compdata.competitions(root)] == ['C20', 'C900']
    assert 'NOWH' not in [o.code for o in root.walk()]
    compdata.dump(root)


def test_the_patch_has_the_tournament(installed, project, tmp_path):
    project.create('tournament', 3001, {'full': {'*': 'The Long Name of a Cup'}}, cup())
    summary, files = build(installed, project, tmp_path / 'out')
    cups = summary['tournaments']
    assert (cups['written'], cups['skipped'], cups['hidden'], cups['competitions']) == ([3001], [], 0, 5)
    assert competitions(files)['C3001'][1].setting('nation_id') == '54'
    assert files[compdata.SETTINGS] == b'[General]\r\nCALSTART_YEAR = 2027\r\nOTHER = 1\r\n'
    assert 'data4.bh' in summary['indexes']
    locale = BigArchive(str(tmp_path / 'out' / 'data' / 'loc' / 'locale.big'))
    strings = t3db.read_strings(locale.read('data/loc/por_br.db'), lambda s: s.lower().startswith('trophyname'))
    assert strings['TrophyName_3001'] == 'The Long Name of a Cup' and strings['TrophyName_Abbr15_3001'] == 'The Long Name o'


def test_the_users_trophy(installed, project, tmp_path):
    png = io.BytesIO()
    Image.new('RGBA', (64, 64), (255, 0, 0, 255)).save(png, 'PNG')
    project.create('tournament', 3001, {'full': {'*': 'Cup'}}, cup())
    project.set_picture('tournament', 3001, tf.TROPHY, png.getvalue())
    _, files = build(installed, project, tmp_path / 'out')
    assert {p: Image.open(io.BytesIO(files[p.format(3001)])).size for p in tf.TROPHY_PICTURES} == tf.TROPHY_PICTURES


def test_an_international_tournament_brings_its_country(installed, project, tmp_path):
    project.create('tournament', 3001, {'full': {'*': 'Cup'}}, cup(country=None))
    project.create('country', 217, {'full': {'*': 'Free Land'}})
    summary, files = build(installed, project, tmp_path / 'out')
    assert summary['tournaments']['written'] == [3001]
    country = competitions(files)['C3001'][1]
    assert country.setting('nation_id') == '218' and country.code == 'N218'  # 217 is the user's
    assert summary['database']['created'] == {'country': 2, 'league': 1}
    assert project.created('country') == [217] and project.created('league') == []  # the other one is only in the patch
    leagues, _ = tn.read_leagues(dbedit.Database(files[DATABASE], t3db.load_meta(files[fifa14.META])))
    assert [(x.level, x.teams) for x in leagues.values() if x.countries == {218}] == [(1, [])]  # the game lists it


def test_a_tournament_that_cannot_be_made_stays_out_and_says_why(installed, project, tmp_path):
    project.create('tournament', 3001, {'full': {'*': 'A'}}, cup())
    project.create('tournament', 3002, {'full': {'*': 'B'}}, cup(teams={'mode': 'teams', 'teams': [1]}))
    project.create('tournament', 3003, {'full': {'*': 'C'}}, cup(country=99))
    project.create('tournament', 3004, {'full': {'*': 'D'}}, cup())
    project.set_hidden('tournament', 3004, True)
    cups = build(installed, project, tmp_path / 'out')[0]['tournaments']
    assert cups['written'] == [3001]
    assert [(s['id'], s['code']) for s in cups['skipped']] == [(3002, 'no_teams'), (3003, 'country_not_listed')]


def test_the_games_tournaments_the_user_hides(installed, project, tmp_path):
    project.set_hidden('tournament', 20, True)
    cups = build(installed, project, tmp_path / 'a')[0]['tournaments']
    assert (cups['hidden'], cups['competitions']) == (1, 3)
    project.set_hidden('tournament', 20, False)
    project.save_tournament_settings({'originals': 'all'})
    summary, files = build(installed, project, tmp_path / 'b')
    assert summary['tournaments']['hidden'] == 3 and set(competitions(files)) == {'C900'}
    project.save_tournament_settings({'year': 2027})
    project.create('tournament', 3001, {'full': {'*': 'A'}}, cup())
    project.set_hidden('league', fakegame.PLAIN_LEAGUE, True)  # 'auto': C20 takes its teams from a league not shown
    files = build(installed, project, tmp_path / 'c')[1]
    assert set(competitions(files)) == {'C13', 'C14', 'C900', 'C3001'}


def test_a_project_without_tournaments_does_not_touch_the_files(installed, project, tmp_path):
    project.save('league', fakegame.LEAGUE, {'full': {'*': 'X'}})
    summary, files = build(installed, project, tmp_path / 'out')
    assert 'tournaments' not in summary and not any(p.startswith('dlc/') for p in files)


def test_install_and_remove_give_the_competition_files_back(installed, project, tmp_path):
    before = disk(installed)
    project.create('tournament', 3001, {'full': {'*': 'A'}}, cup())
    build(installed, project, tmp_path / 'out')
    installer.install(str(tmp_path / 'out'), installed)
    assert (pathlib.Path(installed) / compdata.SETTINGS).exists()
    again = build(installed, project, tmp_path / 'out2')[0]  # from the originals again, not over the installed ones
    assert again['tournaments']['competitions'] == 5
    installer.uninstall(installed)
    after = disk(installed)
    assert {k: v for k, v in after.items() if k in before} == before
    assert not (pathlib.Path(installed) / compdata.SETTINGS).exists()


def test_tournaments_in_the_project(project):
    project.save_tournament_settings(None)
    assert project.next_tournament_id() == 3001 and tn.config(project)['year'] == 2013
    project.create('tournament', 3001, {'full': {'*': 'A', 'por_br': 'B'}}, cup())
    assert project.next_tournament_id() == 3002 and project.fields('tournament', 3001) == cup()
    assert project.counts()['new_tournament'] == 1 and project.dates('tournament', 3001)[0]
    project.save_tournament_settings({'year': 2027, 'originals': None})
    assert tn.config(project) == {'year': 2027, 'originals': 'auto'}
    project.set_hidden('tournament', 3001, True)
    assert project.visible().created('tournament') == [] and project.hidden_in_game('tournament') == set()
    project.delete('tournament', 3001)
    assert project.names('tournament', 3001) == {} and project.next_tournament_id() == 3001


def test_a_schema_21_project_opens_as_it_is(tmp_path):
    path = str(tmp_path / 'old.sqlite')
    Project(path).create('league', 400, {'full': {'*': 'L'}}, {'countryid': 54})
    con = sqlite3.connect(path)
    con.execute('DROP TABLE tournament_names')
    con.execute("UPDATE meta SET value = '21' WHERE key = 'schema'")
    con.commit()
    con.close()
    new = Project(path)
    assert new.created('league') == [400] and new.created('tournament') == [] and new.names('tournament', 3001) == {}


def test_a_schema_26_project_works_its_tournaments_out_again(tmp_path):
    """Schema 26 stored them without what the tournament's screen shows; the user's own tournament stays as it is."""
    path = str(tmp_path / 'project.sqlite')
    project = Project(path)
    project.create('tournament', 3001, {'full': {'*': 'A01'}}, {'format': 'cup'})
    con = project.connect()
    con.executescript("""
        DROP TABLE tournament_today; DROP TABLE tournament_total;
        CREATE TABLE tournament_today (tournament_id INTEGER PRIMARY KEY, teams INTEGER, leagues TEXT, first TEXT,
                                       last TEXT, error TEXT);
        CREATE TABLE tournament_total (made_from TEXT, stay INTEGER);
        INSERT INTO tournament_today VALUES (3001, 2, '[]', NULL, NULL, NULL);
        INSERT INTO tournament_total VALUES ('game 1', 3);
        UPDATE meta SET value = '26' WHERE key = 'schema';""")
    con.close()
    project = Project(path)
    assert project.tournaments_from() is None
    project.store_tournaments('game 2', lambda: ([(3001, 2, '[]', None, None, None, '{}')], {13}, 4, '[]'))
    assert project.tournaments_from() == 'game 2'
    assert project.fields('tournament', 3001) == {'format': 'cup'}
