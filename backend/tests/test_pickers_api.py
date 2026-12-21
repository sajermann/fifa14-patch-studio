"""The lists of the screens and the picker dialogs that show the game's own items with the user's: one page at a time,
searched, filtered and ordered by the backend."""
import fakegame
import pytest

from f14api import main
from f14mod import adboards, equipment
from f14mod.project import EQUIPMENT_KINDS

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


def own(client, what: str, **asked) -> set[int]:
    """The ids the header's checkbox picks on every page; the list's own answer only counts them."""
    found = client.get(f'/api/{what}', params={**asked, 'own_ids': True}).json()
    page = client.get(f'/api/{what}', params=asked).json()
    assert set(found) == {'own_ids'} and 'own_ids' not in page and page['own_count'] == len(found['own_ids'])
    return set(found['own_ids'])


def test_the_own_ids_of_every_list_follow_its_filters(client):
    for what in ('players', 'teams', 'leagues', 'countries', 'stadiums', 'picker/adboards', 'picker/tournaments',
                 'picker/equipment/boot', 'picker/equipment/fonts'):
        everything = own(client, what)
        assert own(client, what, q='no such name') == set()
        assert own(client, what, origin='project') <= everything
        page = client.get(f'/api/{what}', params={'size': 100}).json()
        if page['pages'] == 1 and 'fonts' not in what:
            assert everything == {r.get('code', r.get('id')) for r in page['items'] if r['is_new'] or r.get('edited')}


def test_adboards_list_filters_sorts_and_picks(client):
    board = client.post('/api/adboards', json={'name': 'Aaa Listed Board'}).json()
    mine = client.get('/api/picker/adboards', params={'origin': 'project', 'sort': 'name'}).json()
    assert all(b['is_new'] for b in mine['items']) and own(client, 'picker/adboards', origin='project') == {b['id'] for b in mine['items']}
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
    assert boot['code'] in [e['code'] for e in mine['items']] and boot['code'] in own(client, 'picker/equipment/boot')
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
    assert font['code'] + 10000 in own(client, 'picker/equipment/fonts', origin='project') and set(fonts['limits']) == {'numberfont', 'namefont'}
    names = client.get('/api/picker/equipment/fonts', params={'type': 'namefont', 'size': 100}).json()
    assert {e['kind'] for e in names['items']} == {'namefont'}
    by_code = client.get('/api/picker/equipment/boot', params={'origin': 'original', 'sort': 'id', 'dir': 'asc'}).json()
    codes = [e['code'] for e in by_code['items']]
    assert codes == sorted(codes)


def test_boots_are_one_list_of_the_database(client):
    """The game's boots (the originals cache) and the user's, filtered and sorted by one query."""
    url = '/api/picker/equipment/boot'

    def codes(**params):
        return [e['code'] for e in client.get(url, params={'size': 100, **params}).json()['items']]
    for code in codes(origin='project'):  # another test's
        client.delete(f'/api/equipment/boot/{code}')
    game = codes(origin='original')
    assert game == equipment.game_codes(main.game.files(), 'boot') and len(game) >= 1
    kept = client.get('/api/status').json()['project']
    ten, two = (client.post('/api/equipment/boot', json={'name': n, 'credits': c}).json()['code']
                for n, c in (('Zed 10', 'Maker'), ('zéd 2', '')))
    assert codes(sort='name', origin='project') == [two, ten]  # numbers as people read them
    assert codes(sort='name', dir='desc', origin='project') == [ten, two]
    assert codes(sort='credits', dir='desc', origin='project') == [ten, two]  # nothing written: last
    assert codes(q='zed') == [ten, two] and codes(q='maker 10') == [ten] and codes(q='zed %') == []
    assert codes(q='ea', origin='original') == game
    changed = game[-1]
    client.put(f'/api/equipment/boot/{changed}', json={'name': 'Zed Original'})
    assert codes(origin='edited') == [changed] and codes(q='zed original') == [changed]
    assert codes()[:3] == [ten, two, changed]  # the user's, the edited ones, then the untouched
    page = client.get(url, params={'size': 25}).json()
    assert own(client, 'picker/equipment/boot') == {ten, two, changed} and page['total'] == len(game) + 2 and page['sort'] == ''
    client.put(f'/api/players/{fakegame.KEEPER}', json={'fields': {'shoetypecode': two}})
    assert codes(sort='wearers', origin='project') == [two, ten]
    client.delete(f'/api/players/{fakegame.KEEPER}/edits')
    client.put(f'/api/equipment/boot/{two}/hidden', json={'hidden': True})
    assert codes(status='hidden') == [two] and two not in codes(status='in') and two not in codes(visible=True)
    for code in (ten, two):
        client.delete(f'/api/equipment/boot/{code}')
    client.put(f'/api/equipment/boot/{changed}', json={})  # the game's again
    assert codes() == game and client.get('/api/status').json()['project'] == kept


def test_the_originals_cache_lists_what_the_game_has(client):
    files = main.game.files()
    for kind in EQUIPMENT_KINDS:
        page = client.get(f'/api/picker/equipment/{kind}', params={'origin': 'original', 'size': 100}).json()
        codes = equipment.game_codes(files, kind)
        assert [e['code'] for e in page['items']] == codes[:100] and page['total'] == len(codes), kind
        assert all(e['kind'] == kind and not e['is_new'] for e in page['items'])
    boards = client.get('/api/picker/adboards', params={'origin': 'original', 'size': 100}).json()
    assert [b['id'] for b in boards['items']] == adboards.game_boards(files)


def test_tournaments_sort_by_date(client):
    """The game's have no dates: they come after the user's, in the game's order."""
    asked = {'size': 100}
    plain = [t['id'] for t in client.get('/api/picker/tournaments', params=asked).json()['items'] if not t['is_new']]
    for sort in ('created_at', 'updated_at', 'first', 'teams'):
        r = client.get('/api/picker/tournaments', params={**asked, 'sort': sort})
        assert r.status_code == 200, r.text
        assert [t['id'] for t in r.json()['items'] if not t['is_new']] == plain


def test_formations_list_filters_and_sorts(client):
    game = client.get('/api/picker/formations', params={'origin': 'original', 'sort': 'id', 'dir': 'desc'}).json()
    ids = [f['id'] for f in game['items']]
    assert ids == sorted(ids, reverse=True) and game['max'] > 0
    assert all(not f.get('is_new') for f in game['items'])


def test_tournaments_list_filters_sorts_and_picks(client):
    rules = {'format': 'cup', 'teams': {'mode': 'auto'}}
    made = client.post('/api/tournaments', json={'names': {'full': {'*': 'Paged Cup Omega'}}, 'rules': rules}).json()
    found = client.get('/api/picker/tournaments', params={'q': 'cup omega'}).json()
    assert [t['id'] for t in found['items']] == [made['id']] and own(client, 'picker/tournaments', q='cup omega') == {made['id']}
    # the header's numbers and the countries of the filter come with the page
    assert {'settings', 'min_year', 'max_year', 'competitions', 'max_competitions', 'countries'} <= set(found)
    game = client.get('/api/picker/tournaments', params={'origin': 'original', 'sort': 'id', 'dir': 'asc'}).json()
    ids = [t['id'] for t in game['items']]
    assert ids == sorted(ids) and game['own_count'] == 0 and all(not t['is_new'] for t in game['items'])
    cups = client.get('/api/picker/tournaments', params={'format': 'cup', 'origin': 'project'}).json()
    assert cups['items'] and all(t['format'] == 'cup' and t['is_new'] for t in cups['items'])
    world = client.get('/api/picker/tournaments', params={'country': 'international'}).json()
    assert all(t['country_id'] is None for t in world['items'])
