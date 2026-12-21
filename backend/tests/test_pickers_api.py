"""The lists built in Python (f14api.paging), for their screens and the picker dialogs: one page at a time, searched,
filtered and ordered by the backend."""
import pytest

PAGE_KEYS = {'items', 'total', 'page', 'size', 'pages'}

PICKERS = ['/api/picker/adboards', '/api/picker/equipment/boot', '/api/picker/equipment/ball', '/api/picker/equipment/fonts',
           '/api/picker/kit-fonts?kind=numberfont', '/api/picker/kit-fonts?kind=namefont', '/api/picker/formations',
           '/api/picker/trophies', '/api/picker/tournament-leagues', '/api/picker/tournaments']


@pytest.mark.parametrize('url', PICKERS)
def test_every_picker_is_a_page(client, url):
    r = client.get(url)
    assert r.status_code == 200, r.text
    out = r.json()
    assert PAGE_KEYS <= set(out)
    assert len(out['items']) <= out['size'] and out['page'] == 1 and out['pages'] >= 1
    # a search nothing has: an empty page, not an error
    empty = client.get(url, params={'q': 'zzqqxx nothing'}).json()
    assert empty['items'] == [] and empty['total'] == 0 and empty['pages'] == 1


def test_adboards_picker_searches_and_pages(client):
    board = client.post('/api/adboards', json={'name': 'Picker Board Zeta'}).json()
    found = client.get('/api/picker/adboards', params={'q': 'board zeta'}).json()
    assert [b['id'] for b in found['items']] == [board['id']] and found['items'][0]['is_new']
    # the user's boards come first
    first = client.get('/api/picker/adboards', params={'size': 25}).json()
    assert first['items'][0]['is_new'] and first['size'] == 25
    # a page past the last is the last one
    last = client.get('/api/picker/adboards', params={'page': 999}).json()
    assert last['page'] == last['pages']


def test_formations_picker_searches_by_position(client):
    every = client.get('/api/picker/formations', params={'size': 100}).json()
    assert every['total'] == len(every['items']) > 0
    some = every['items'][0]
    assert {'id', 'name', 'positions', 'is_new'} <= set(some)
    by_id = client.get('/api/picker/formations', params={'q': str(some['id'])}).json()
    assert some['id'] in [f['id'] for f in by_id['items']]


def test_unknown_kinds_are_refused(client):
    assert client.get('/api/picker/equipment/nothing').status_code == 404
    assert client.get('/api/picker/kit-fonts', params={'kind': 'nothing'}).status_code == 400


def test_adboards_list_filters_sorts_and_picks(client):
    board = client.post('/api/adboards', json={'name': 'Aaa Listed Board'}).json()
    mine = client.get('/api/picker/adboards', params={'origin': 'project', 'sort': 'name'}).json()
    assert all(b['is_new'] for b in mine['items']) and set(mine['own_ids']) == {b['id'] for b in mine['items']}
    # a whole line: the board's teams and leagues, as its screen ("Aaa": the first by name)
    line = mine['items'][0]
    assert line['id'] == board['id']
    assert {'teams', 'leagues', 'created_at', 'uses'} <= set(line) and line['created_at']
    game = client.get('/api/picker/adboards', params={'origin': 'original', 'sort': 'name', 'dir': 'desc'}).json()
    ids = [b['id'] for b in game['items']]
    assert board['id'] not in ids and ids == sorted(ids, reverse=True) and game['dir'] == 'desc'
    assert all(b['uses'] is not None for b in game['items'])


def test_equipment_list_filters_and_fonts_together(client):
    boot = client.post('/api/equipment/boot', json={'name': 'Listed Boot'}).json()
    mine = client.get('/api/picker/equipment/boot', params={'origin': 'project'}).json()
    assert boot['code'] in [e['code'] for e in mine['items']] and boot['code'] in mine['own_ids']
    assert all(e['is_new'] for e in mine['items'])
    assert {'wearers', 'wearer_count', 'patch'} <= set(mine['items'][0]) and 'free' in mine and 'limit' in mine
    client.put(f"/api/equipment/boot/{boot['code']}/hidden", json={'hidden': True})
    hidden = client.get('/api/picker/equipment/boot', params={'status': 'hidden'}).json()
    assert boot['code'] in [e['code'] for e in hidden['items']] and all(e['hidden'] for e in hidden['items'])
    assert boot['code'] not in [e['code'] for e in client.get(
        '/api/picker/equipment/boot', params={'visible': 'true', 'origin': 'project'}).json()['items']]
    # the Fonts screen: both kinds in one list, a name font's key above the number fonts'
    font = client.post('/api/equipment/namefont', json={'name': 'Listed Font'}).json()
    fonts = client.get('/api/picker/equipment/fonts', params={'origin': 'project'}).json()
    assert font['code'] + 10000 in fonts['own_ids'] and set(fonts['limits']) == {'numberfont', 'namefont'}
    names = client.get('/api/picker/equipment/fonts', params={'type': 'namefont', 'size': 100}).json()
    assert {e['kind'] for e in names['items']} == {'namefont'}
    by_code = client.get('/api/picker/equipment/boot', params={'origin': 'original', 'sort': 'id', 'dir': 'asc'}).json()
    codes = [e['code'] for e in by_code['items']]
    assert codes == sorted(codes)


def test_formations_list_filters_and_sorts(client):
    game = client.get('/api/picker/formations', params={'origin': 'original', 'sort': 'id', 'dir': 'desc'}).json()
    ids = [f['id'] for f in game['items']]
    assert ids == sorted(ids, reverse=True) and game['own_ids'] == [] and game['max'] > 0
    assert all(not f.get('is_new') for f in game['items'])


def test_tournaments_list_filters_sorts_and_picks(client):
    rules = {'format': 'cup', 'teams': {'mode': 'auto'}}
    made = client.post('/api/tournaments', json={'names': {'full': {'*': 'Paged Cup Omega'}}, 'rules': rules}).json()
    found = client.get('/api/picker/tournaments', params={'q': 'cup omega'}).json()
    assert [t['id'] for t in found['items']] == [made['id']] and made['id'] in found['own_ids']
    # the header's numbers and the countries of the filter come with the page
    assert {'settings', 'min_year', 'max_year', 'competitions', 'max_competitions', 'countries'} <= set(found)
    game = client.get('/api/picker/tournaments', params={'origin': 'original', 'sort': 'id', 'dir': 'asc'}).json()
    ids = [t['id'] for t in game['items']]
    assert ids == sorted(ids) and game['own_ids'] == [] and all(not t['is_new'] for t in game['items'])
    cups = client.get('/api/picker/tournaments', params={'format': 'cup', 'origin': 'project'}).json()
    assert cups['items'] and all(t['format'] == 'cup' and t['is_new'] for t in cups['items'])
    world = client.get('/api/picker/tournaments', params={'country': 'international'}).json()
    assert all(t['country_id'] is None for t in world['items'])
