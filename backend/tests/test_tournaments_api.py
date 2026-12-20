"""Tournaments through the API: the user's (rules, preview, trophy, hide, delete), the game's (hide) and the choices for
all of them."""
import base64
import io

import fakegame
from PIL import Image

from f14api import main, tournament_data
from f14mod import builder, dbedit, fifa14, t3db, tournaments
from f14mod.gamefs import DATABASE
import pytest

# Tournaments are still being worked out: these tests are off until they are settled.
pytestmark = pytest.mark.skip(reason='tournaments still being worked out')


def _rules(**more):
    return {'format': 'cup', 'country': 54, 'teams': {'mode': 'teams', 'teams': [fakegame.TEAM, fakegame.SMALL_TEAM]},
            'calendar': {'first': '2013-03-03'}, **more}


def _picture(color) -> str:
    buf = io.BytesIO()
    Image.new('RGBA', (64, 64), color).save(buf, 'PNG')
    return base64.b64encode(buf.getvalue()).decode()


def _clear(client):
    for item in client.get('/api/tournaments').json()['items']:
        if item['is_new']:
            client.delete(f'/api/tournaments/{item["id"]}')
        elif item['hidden']:
            client.put(f'/api/tournaments/{item["id"]}/hidden', json={'hidden': False})
    client.put('/api/tournaments/settings', json={'year': 2013, 'originals': 'auto'})


def test_create_save_copy_and_delete(client):
    assert client.post('/api/tournaments', json={'names': {}, 'rules': _rules()}).status_code == 400  # a name is required
    cup = client.post('/api/tournaments', json={'names': {'full': {'*': 'A01'}}, 'rules': _rules()}).json()
    oid = cup['id']
    assert (oid, cup['name'], cup['teams'], cup['first'], cup['last'], cup['error']) == (
        3001, 'A01', 2, '2013-03-03', '2013-03-03', None)
    assert cup['saved']['format'] == 'cup' and cup['created_at']
    saved = client.put(f'/api/tournaments/{oid}', json={
        'names': {'full': {'*': 'A02'}, 'abbr15': {'*': 'A2'}}, 'rules': _rules(cup={'third_place': True}),
        'picture': _picture((200, 0, 0, 255))}).json()
    assert saved['name'] == 'A02' and saved['saved']['cup']['third_place'] and saved['own_trophy']
    png = client.get(f'/api/image/trophy/{oid}', params={'size': 64})
    assert Image.open(io.BytesIO(png.content)).getpixel((32, 32))[:3] == (200, 0, 0)
    too_long = {'names': {'full': {'*': 'A'}, 'abbr15': {'*': 'x' * 16}}, 'rules': _rules()}
    assert client.put(f'/api/tournaments/{oid}', json=too_long).status_code == 400
    assert client.put(f'/api/tournaments/{oid}', json={'names': {'full': {'*': 'A'}}, 'rules': {'format': 'x'}}).status_code == 422

    copy = client.post('/api/tournaments', json={'names': {'full': {'*': 'A03'}}, 'copy_of': oid}).json()
    assert copy['saved'] == saved['saved'] and copy['own_trophy']
    out = client.post('/api/bulk-delete', json={'kind': 'tournament', 'ids': [oid, copy['id'], 13]}).json()
    assert out['deleted'] == [oid, copy['id']] and [s['id'] for s in out['skipped']] == [13]  # one of the game's
    assert client.get(f'/api/tournaments/{oid}').status_code == 404
    _clear(client)


def test_preview_says_what_is_wrong(client):
    def ask(rules):
        return client.post('/api/tournaments/preview', json={'rules': rules}).json()
    out = ask(_rules())
    assert out['teams'] == 2 and [p['kind'] for p in out['phases']] == ['knockout'] and out['error'] is None
    assert ask(_rules(country=99))['error'] == {'code': 'country_not_listed', 'detail': '99'}
    late = ask(_rules(calendar={'first': '2015-01-01'}))
    assert late['error']['code'] == 'date_out_of_calendar' and late['teams'] == 2 and late['phases'] is None
    assert ask(_rules(teams={'mode': 'teams', 'teams': []}))['error']['code'] == 'no_teams'


def test_list_settings_and_the_games_own(client):
    items = {x['id']: x for x in client.get('/api/tournaments').json()['items']}
    assert set(items) == {13, 14, 20}  # the national teams' one is not in the Tournament Mode
    assert items[13]['country_id'] == 54 and items[13]['format'] == 'league' and not items[13]['out']
    client.put('/api/tournaments/13/hidden', json={'hidden': True})
    out = client.get('/api/tournaments').json()
    assert {x['id']: (x['hidden'], x['out']) for x in out['items']} == {
        13: (True, True), 14: (False, True), 20: (False, False)}  # the super cup goes with the league it depends on
    assert out['competitions'] == 2
    assert client.put('/api/tournaments/999/hidden', json={'hidden': True}).status_code == 404
    out = client.put('/api/tournaments/settings', json={'year': 2027, 'originals': 'all'}).json()
    assert out['settings']['year'] == 2027 and all(x['out'] for x in out['items']) and out['competitions'] == 1
    assert client.put('/api/tournaments/settings', json={'year': 1950, 'originals': 'all'}).status_code == 422
    _clear(client)
    assert client.get('/api/tournaments').json()['settings'] == {'year': 2013, 'originals': 'auto'}


def test_a_new_first_year_moves_the_dates(client):
    rules = _rules(calendar={'first': '2013-03-03', 'pauses': [['2013-05-01', '2013-05-10']], 'main': 0})
    oid = client.post('/api/tournaments', json={'names': {'full': {'*': 'A01'}}, 'rules': rules}).json()['id']
    client.put('/api/tournaments/settings', json={'year': 2027, 'originals': 'auto'})
    cup = client.get(f'/api/tournaments/{oid}').json()
    assert cup['saved']['calendar'] == {'first': '2027-02-28', 'pauses': [['2027-04-28', '2027-05-07']], 'main': 0,
                                        'spread': False}  # Sundays again
    assert cup['first'] == '2027-02-28' and cup['error'] is None
    client.put('/api/tournaments/settings', json={'year': 2013, 'originals': 'auto'})
    assert client.get(f'/api/tournaments/{oid}').json()['saved']['calendar']['first'] == '2013-03-03'
    _clear(client)


def test_a_tournament_out_of_the_patch_is_an_issue(client):
    oid = client.post('/api/tournaments', json={'names': {'full': {'*': 'A01'}}, 'rules': _rules(country=99)}).json()['id']

    def found():
        return [(i['code'], i['name']) for i in client.get('/api/issues').json()['issues'] if i['kind'] == 'tournament']
    assert found() == [('tournament_country_not_listed', 'A01')]
    client.put(f'/api/tournaments/{oid}/hidden', json={'hidden': True})
    assert found() == []
    _clear(client)


def test_the_screens_see_the_leagues_the_patch_will_have(client, tmp_path):
    """tournament_data.world against the database of a build, with leagues and teams hidden, moved and created."""
    p = main.project()
    lid = client.post('/api/leagues', json={'names': {'full': {'*': 'New'}}, 'fields': {'countryid': 52}}).json()['id']
    empty = client.post('/api/leagues', json={'names': {'full': {'*': 'Empty'}}, 'fields': {'countryid': 52}}).json()['id']
    client.put(f'/api/leagues/{lid}/teams', json={'team_ids': [fakegame.TEAM, fakegame.SMALL_TEAM],
                                                  'hidden_team_ids': [fakegame.SMALL_TEAM]})
    client.put(f'/api/leagues/{fakegame.PLAIN_LEAGUE}/hidden', json={'hidden': True})
    try:
        with main.db() as con:
            leagues, teams = tournament_data.world(con, p)
        assert lid in leagues and empty not in leagues and fakegame.PLAIN_LEAGUE not in leagues
        summary = builder.build(main.game.files(), p, str(tmp_path / 'out'), worker_count=1)
        assert summary
        built = dbedit.Database((tmp_path / 'out' / DATABASE).read_bytes(), t3db.load_meta(main.game.files().read(fifa14.META)))
        theirs, their_teams = tournaments.read_leagues(built)
        assert {i: (x.level, x.countries, set(x.teams)) for i, x in leagues.items()} == {
            i: (x.level, x.countries, set(x.teams)) for i, x in theirs.items()}
        assert teams == their_teams
    finally:
        client.put(f'/api/leagues/{fakegame.PLAIN_LEAGUE}/hidden', json={'hidden': False})
        for oid in (lid, empty):
            client.delete(f'/api/leagues/{oid}')
    options = client.get('/api/tournaments/options').json()
    assert 54 in {c['id'] for c in options['countries']} and fakegame.LEAGUE in {x['id'] for x in options['leagues']}
