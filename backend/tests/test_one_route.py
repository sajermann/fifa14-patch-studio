"""Every screen draws itself with one request, and that request asks the database a fixed number of questions: its
answers bring what its rows point at, and a longer list costs no more queries than a short one."""
import dataclasses
import json
import sqlite3

import fakegame
import pytest
from f14api import limits, main, queries, tournament_data
from f14mod import builder, catalog, patchlimits


@pytest.fixture
def statements(monkeypatch):
    """The SQL run since the list was last cleared."""
    seen: list[str] = []
    connect = sqlite3.connect

    def traced(*args, **kwargs):
        con = connect(*args, **kwargs)
        con.set_trace_callback(seen.append)
        return con
    monkeypatch.setattr(sqlite3, 'connect', traced)
    return seen


def _count(client, statements, url: str) -> int:
    client.get(url)  # what is read once per game (its codes) is not the list's
    statements.clear()
    r = client.get(url)
    assert r.status_code == 200, r.text
    return len(statements)


@pytest.mark.parametrize('url, create, field', [
    ('/api/picker/adboards', '/api/adboards', 'id'),
    ('/api/picker/equipment/boot', '/api/equipment/boot', 'code'),
    ('/api/picker/equipment/namefont', '/api/equipment/namefont', 'code'),
    ('/api/picker/formations', '/api/formations', 'id'),
])
def test_queries_do_not_grow_with_the_rows(client, statements, url, create, field):
    body = {'copy_of': 8} if create == '/api/formations' else {}

    def add(n):
        r = client.post(create, json={'name': f'N{n:02d}', **body})
        assert r.status_code == 200, r.text
        return r.json()[field]
    made = [add(1)]
    before = _count(client, statements, url)
    made += [add(n) for n in range(2, 8)]
    assert _count(client, statements, url) == before
    for oid in made:
        assert client.delete(f'{create}/{oid}').status_code == 200


@pytest.mark.parametrize('url', [
    '/api/countries', '/api/leagues', '/api/teams', '/api/players', '/api/stadiums', '/api/picker/formations',
    '/api/picker/adboards', '/api/picker/tournaments'])
@pytest.mark.parametrize('asked', ['', '?q=a&origin=original&sort=name&dir=desc'])
def test_a_list_is_one_query(client, statements, url, asked):
    client.get(url + asked)
    statements.clear()
    assert client.get(url + asked).status_code == 200
    read = [s for s in statements if s.split()[0] in ('SELECT', 'WITH')]
    assert len(read) == 1 and ' LIMIT ' in read[0], read


def test_the_stadium_copies_are_one_query(client, statements):
    """Not paged: every copy is compared with the game's files."""
    client.get('/api/stadium-copies')
    statements.clear()
    assert client.get('/api/stadium-copies').status_code == 200
    assert len([s for s in statements if s.split()[0] in ('SELECT', 'WITH')]) == 1


@pytest.mark.parametrize('kind', ['boot', 'glove', 'ball', 'eyes', 'hair', 'beard', 'fonts', 'numberfont'])
def test_an_equipment_list_is_its_page_and_its_limit(client, statements, kind):
    url = f'/api/picker/equipment/{kind}?sort=wearers'
    client.get(url)  # (the game's codes are read once per game)
    statements.clear()
    assert client.get(url).status_code == 200
    read = [s for s in statements if s.split()[0] in ('SELECT', 'WITH')]
    assert len(read) == 2 and ' LIMIT ' in read[0] and 'p.created' in read[1], read


@pytest.mark.parametrize('kind', ['boot', 'glove', 'ball', 'eyes', 'hair', 'beard', 'numberfont', 'namefont'])
def test_an_equipment_screen_is_its_item_and_its_limit(client, statements, kind):
    """An item of the game's = one query; one of the user's = one more, the patch's limit."""
    game = client.get(f'/api/picker/equipment/{kind}?origin=original').json()['items'][0]['code']
    asked = {game: 1}
    if kind != 'beard':  # (only packages bring beards)
        asked[client.post(f'/api/equipment/{kind}', json={'name': 'N01'}).json()['code']] = 2
    for code, queries_made in asked.items():
        client.get(f'/api/equipment/{kind}/{code}')  # (the game's codes are read once per game)
        statements.clear()
        assert client.get(f'/api/equipment/{kind}/{code}').status_code == 200
        read = [s for s in statements if s.split()[0] in ('SELECT', 'WITH')]
        assert len(read) == queries_made, read
        if code != game:
            client.delete(f'/api/equipment/{kind}/{code}')
    assert client.get(f'/api/equipment/{kind}/999999').status_code == 404


def test_a_list_names_the_first_wearers_and_counts_them_all(client, monkeypatch):
    code = client.post('/api/equipment/boot', json={'name': 'N01'}).json()['code']
    made = [client.post('/api/players', json={'template': fakegame.STAR, 'fields': {
        'name.common': f'N{n:02d}', 'shoetypecode': code}}).json()['id'] for n in (3, 1, 2)]
    monkeypatch.setattr(queries, 'NAMED', 2)
    line = client.get('/api/picker/equipment/boot?origin=project').json()['items'][0]
    assert (line['code'], line['wearer_count'], [w['name'] for w in line['wearers']]) == (code, 3, ['N01', 'N02'])
    whole = client.get(f'/api/equipment/boot/{code}').json()
    assert [w['name'] for w in whole['wearers']] == ['N01', 'N02', 'N03'] and whole['wearer_count'] == 3
    # a page with no lines still counts the kind's limit
    assert client.get('/api/picker/equipment/boot?q=zzz').json()['limit'] == client.get(
        '/api/picker/equipment/boot').json()['limit']
    for pid in made:
        client.delete(f'/api/players/{pid}')
    client.delete(f'/api/equipment/boot/{code}')


@pytest.mark.parametrize('kind', ['boot', 'hair'])
def test_the_screen_shows_the_fit_the_build_uses(client, monkeypatch, kind):
    game = max(client.get(f'/api/picker/equipment/{kind}').json()['items'], key=lambda e: e['code'])['code']
    monkeypatch.setitem(patchlimits.LIMITS, kind, dataclasses.replace(  # room for one of the user's
        patchlimits.LIMITS[kind], low=game, high=game + 1))
    made = [client.post(f'/api/equipment/{kind}', json={'name': f'N{n}'}).json()['code'] for n in (1, 2)]
    with sqlite3.connect(main.project().path) as con:
        con.executemany("INSERT INTO equipment_files (kind, id, name, file, size, digest) VALUES (?, ?, ?, '', 0, '')",
                        [(kind, code, name) for code in made for name in ('mesh', 'texture')])
    monkeypatch.setattr(builder, '_nearest', lambda *_: lambda code: None)
    shown = client.get(f'/api/picker/equipment/{kind}').json()['limit']
    with main.db() as con:
        fits, counted = limits.fits(con, 'eng_us', main.game.files(), main.project(), (kind,))
    assert shown == fits[kind].as_dict(counted[kind]) and (shown['fits'], shown['over']) == (made[:1], made[1:])
    for code in made:
        client.delete(f'/api/equipment/{kind}/{code}')


def test_a_kit_shows_the_fonts_the_build_gives_it(client):
    """The kit's own choice, else the game's kit; a type the team lacks starts from its home kit; a team made from
    scratch from the model's."""
    copy, blank = (client.post('/api/teams', json=body).json()['id'] for body in (
        {'names': {'full': {'*': 'N01'}}, 'template': fakegame.TEAM}, {'names': {'full': {'*': 'N02'}}}))
    with main.db() as con:
        game = {r['kind']: json.loads(r['print']) for r in con.execute(
            'SELECT kind, print FROM kit_print WHERE team_id = ?', (fakegame.TEAM,))}
    lacks = next(k for k in queries.KIT_KINDS if k not in game)
    with sqlite3.connect(main.project().path) as con:
        con.executemany('INSERT INTO team_kits (team_id, kind, config) VALUES (?, ?, ?)', [
            (copy, lacks, json.dumps({'print': {'name_font': 77, 'number_font': None}})),  # (before its home kit)
            (copy, 0, json.dumps({'print': {'number_font': 66, 'number_color': 5}}))])
    with main.db() as con:
        kits = {(r['team_id'], r['kind']): dict(r) for r in con.execute('SELECT * FROM v_kit_prints')}
        counted = limits.uses(con, 'eng_us', ('numberfont', 'namefont'))
    try:
        assert kits[fakegame.TEAM, 0]['name_font'] == kits[copy, 0]['name_font'] == game[0]['name_font']
        assert (kits[copy, 0]['number_font'], kits[copy, 0]['number_color']) == (66, 5)
        assert (kits[copy, lacks]['name_font'], kits[copy, lacks]['number_font']) == (77, 66)
        assert counted['numberfont'][66, 5] == 2 and counted['namefont'][77] == 1
        assert {kind for team, kind in kits if team == blank} == {0, 1, 2}
    finally:
        for tid in (copy, blank):
            client.delete(f'/api/teams/{tid}')


def test_the_codes_a_player_wears_are_the_ones_of_his_row(client):
    made = [client.post('/api/players', json={'fields': {'name.common': 'N01'}, **more}).json()['id']
            for more in ({'template': fakegame.STAR}, {})]  # a copy, and one made from scratch
    with main.db() as con:
        rows = con.execute('SELECT * FROM v_players').fetchall()
    assert set(made) < {r['id'] for r in rows}
    for r in rows:
        raw = json.loads(r['raw'])
        assert [r[c] for c in catalog.PLAYER_CODES] == [raw.get(c) for c in catalog.PLAYER_CODES], r['id']
    for pid in made:
        client.delete(f'/api/players/{pid}')


def test_a_team_keeps_a_board_this_game_lacks(client):
    with sqlite3.connect(main.project().path) as con:
        con.execute('INSERT OR REPLACE INTO team_adboards (team_id, adboard_id) VALUES (?, ?)', (fakegame.TEAM, 999))
    try:
        board = client.get(f'/api/teams/{fakegame.TEAM}').json()['adboard']
        assert (board['id'], board['is_new'], board['picture']) == (999, False, 0)
        assert client.get('/api/adboards/999').status_code == 404
    finally:
        with sqlite3.connect(main.project().path) as con:
            con.execute('DELETE FROM team_adboards WHERE team_id = ?', (fakegame.TEAM,))


def test_details_bring_what_they_point_at(client):
    kept = client.get('/api/status').json()['project']
    board = client.post('/api/adboards', json={'name': 'N01'}).json()['id']
    boot = client.post('/api/equipment/boot', json={'name': 'N01'}).json()['code']
    team, league = f'/api/teams/{fakegame.TEAM}', f'/api/leagues/{fakegame.LEAGUE}'
    # a saved screen answers with the same whole detail its GET gives
    saved = client.put(f'{league}/adboard', json={'adboard': board}).json()
    assert saved == client.get(league).json() and saved['adboard']['name'] == 'N01'
    assert {r['id'] for r in saved['teams']} == set(saved['team_ids']) and saved['game_teams'] == []
    assert [c['id'] for c in saved['countries']] == [saved['country_id']] and saved['tournament_id'] is None
    row = next(r for r in client.get('/api/leagues').json()['items'] if r['id'] == fakegame.LEAGUE)
    assert row['adboard'] == {'id': board, 'is_new': True, 'name': 'N01', 'picture': None, 'hidden': False}
    # a team taken out of the league is still named, for "the game's teams again"
    out = client.put(f'{league}/teams', json={'team_ids': [t for t in saved['team_ids'] if t != fakegame.TEAM]}).json()
    assert [r['id'] for r in out['game_teams']] == [fakegame.TEAM]
    client.delete(f'{league}/teams')
    shown = client.put(team, json={'fields': {'rivalteam': fakegame.TEAM}}).json()
    assert shown == client.get(team).json()
    assert shown['refs']['team'][str(fakegame.TEAM)] == shown['name']
    assert next(r for r in shown['leagues'] if r['id'] == fakegame.LEAGUE)['adboard'] == row['adboard']
    client.delete(f'{team}/edits')
    player = f'/api/players/{fakegame.KEEPER}'
    worn = client.put(player, json={'fields': {'shoetypecode': boot}}).json()
    assert worn['boots'][0]['name'] == 'N01' and worn == client.get(player).json()
    client.delete(f'{player}/edits')
    client.put(f'{league}/adboard', json={'adboard': None})
    client.delete(f'/api/adboards/{board}')
    client.delete(f'/api/equipment/boot/{boot}')
    assert client.get('/api/status').json()['project'] == kept


def test_the_players_list_follows_every_save(client):
    """The overall is stored with the player: a save must show at once, in any order."""
    pid = client.get('/api/players', params={'size': 25}).json()['items'][-1]['id']
    path, before = f'/api/players/{pid}', client.get(f'/api/players/{pid}').json()['saved']

    def line(**asked):
        return next(p for p in client.get('/api/players', params={'size': 100, **asked}).json()['items']
                    if p['id'] == pid)
    seen = []
    for value in (20, 95, 60):
        saved = {**before, 'preferredposition1': 0, 'internationalrep': 1, **dict.fromkeys(
            ('gkreflexes', 'gkhandling', 'gkdiving', 'gkpositioning', 'gkkicking', 'reactions'), value)}
        r = client.put(path, json={'fields': saved})
        assert r.status_code == 200, r.text
        seen.append(line()['overall'])
        assert line(sort='name') == line(sort='team') == line(sort='overall')  # the order asks for other columns only
    assert seen == [20, 95, 60]
    client.put(path, json={'fields': before})


def _today(client) -> dict:
    """What the project has stored of its tournaments, checked against all of it worked out again."""
    p = main.project()

    def rows(con, of='p.'):
        return [[tuple(r) for r in con.execute(f'SELECT * FROM {of}{table} ORDER BY 1')]
                for table in ('tournament_today', 'tournament_out', 'tournament_total')]
    with main.db() as con:
        stored = rows(con)
        tournament_data.lend(con, p, main.game.catalog_path, main.game.files())
        assert stored == rows(con, 'temp.')
    return {r[0]: r for r in stored[0]}


def test_every_save_stores_what_the_tournaments_are_today(client):
    league = f'/api/leagues/{fakegame.LEAGUE}'
    rules = {'format': 'cup', 'country': 54, 'teams': {'mode': 'leagues', 'leagues': [fakegame.LEAGUE]}}
    oid = client.post('/api/tournaments', json={'names': {'full': {'*': 'N01'}}, 'rules': rules}).json()['id']
    ids = [fakegame.TEAM, fakegame.SMALL_TEAM]
    client.put(f'{league}/teams', json={'team_ids': ids})
    teams = _today(client)[oid][1]
    try:
        assert teams == len(ids)
        steps = [('put', f'{league}/hidden', {'hidden': True}), ('put', f'{league}/hidden', {'hidden': False}),
                 ('put', f'{league}/teams', {'team_ids': ids[1:]}), ('put', '/api/tournaments/13/hidden', {'hidden': True}),
                 ('put', '/api/countries/54/hidden', {'hidden': True}), ('put', '/api/countries/54/hidden', {'hidden': False}),
                 ('put', f'/api/tournaments/{oid}/hidden', {'hidden': True}),
                 ('put', '/api/tournaments/settings', {'year': 2027, 'originals': 'all'})]
        seen = []
        for method, url, body in steps:
            r = getattr(client, method)(url, json=body)
            assert r.status_code == 200, r.text
            row = _today(client)[oid]
            seen.append((row[1], bool(row[5])))
        assert seen[0][1] and seen[1][0] == teams and seen[2][0] < teams, seen
        # a team made from scratch only counts once it is complete: the squad, the fields and the stadium matter
        blank = client.post('/api/teams', json={'names': {'full': {'*': 'N02'}}, 'league_ids': [fakegame.LEAGUE]}).json()['id']
        _today(client)
        client.put(f'/api/teams/{blank}/roster', json={'rows': [{'player_id': fakegame.STAR}]})
        assert main.project().tournaments_from() and _today(client)
        client.delete(f'/api/teams/{blank}')
        _today(client)
    finally:
        client.delete(f'{league}/teams')
        client.put('/api/tournaments/13/hidden', json={'hidden': False})
        client.put('/api/tournaments/settings', json={'year': 2013, 'originals': 'auto'})
        client.delete(f'/api/tournaments/{oid}')
    assert oid not in _today(client)


def test_a_list_read_while_the_stored_tournaments_are_old_is_right(client):
    """As during an import: read without writing to the project."""
    oid = client.post('/api/tournaments', json={'names': {'full': {'*': 'N01'}}, 'rules': {'country': 99}}).json()['id']
    try:
        with sqlite3.connect(main.project().path) as con:
            con.execute("DELETE FROM fields WHERE kind = 'tournament' AND id = ? AND field = 'country'", (oid,))
        assert main.project().tournaments_from() is None
        line = client.get('/api/picker/tournaments?origin=project').json()['items'][0]
        assert line['country_id'] is None and line['error'] == client.get(f'/api/tournaments/{oid}').json()['error']
        assert client.get('/api/picker/tournaments?status=problem&own_ids=true').json() == {'own_ids': [oid]}
        assert main.project().tournaments_from() is None
    finally:
        client.delete(f'/api/tournaments/{oid}')
    assert main.project().tournaments_from()


def test_a_tournament_is_the_same_in_the_list_and_on_its_screen(client):
    teams = {'mode': 'teams', 'teams': [fakegame.TEAM, fakegame.SMALL_TEAM]}
    league = {'mode': 'leagues', 'leagues': [fakegame.LEAGUE]}
    client.put(f'/api/leagues/{fakegame.LEAGUE}/teams', json={'team_ids': teams['teams']})
    made = [client.post('/api/tournaments', json={'names': {'full': names}, 'rules': rules}).json()['id'] for names, rules in (
        ({'*': 'N01'}, {'format': 'cup', 'country': 54, 'teams': teams, 'calendar': {'first': '2013-03-03'}}),
        ({'*': 'N02', 'eng_us': 'N02 en'}, {'format': 'league', 'country': 54, 'teams': league, 'trophy_from': 20,
                                            'calendar': {'first': '2013-03-03', 'last': '2013-05-05'}}),
        ({'*': 'N03'}, {'format': 'cup', 'teams': teams, 'calendar': {'first': '2013-03-03'}}))]
    try:
        lines = client.get('/api/picker/tournaments?origin=project&sort=id&dir=asc').json()['items']
        assert [r['id'] for r in lines] == made
        for line in lines:
            screen = client.get(f"/api/tournaments/{line['id']}").json()
            assert line == {k: screen[k] for k in line}
            # what is stored of it is what its rules give when asked, and its choices are the New dialog's
            assert screen['preview'] == client.post('/api/tournaments/preview', json={
                'id': line['id'], 'rules': screen['saved']}).json()
            assert screen['options'] == client.get('/api/tournaments/options').json()
        assert (lines[0]['first'], lines[0]['last'], lines[0]['error']) == ('2013-03-03', '2013-03-03', None)
        assert lines[1]['first'] < lines[1]['last'] and lines[1]['leagues'] == [fakegame.LEAGUE]
    finally:
        for oid in made:
            client.delete(f'/api/tournaments/{oid}')
        client.delete(f'/api/leagues/{fakegame.LEAGUE}/teams')


def test_the_game_is_not_read_again_on_every_start(client):
    """The cache keeps the game's own mark: without it, opening the app builds the cache again."""
    kept = catalog.read_meta(main.game.catalog_path)['fingerprint']
    assert kept == catalog.fingerprint(main.game.files()) and kept.startswith(main.game.token)


@pytest.mark.parametrize('url', ['/api/countries/54', '/api/countries/{country}', f'/api/leagues/{fakegame.LEAGUE}',
                                 '/api/leagues/{league}', f'/api/teams/{fakegame.TEAM}', '/api/teams/{team}',
                                 '/api/stadiums/3', '/api/stadiums/{stadium}', f'/api/players/{fakegame.SHARED}',
                                 '/api/players/{player}', '/api/formations/8', '/api/formations/{formation}',
                                 '/api/adboards/1', '/api/adboards/{board}', '/api/tournaments/{tournament}'])
def test_a_detail_screen_is_one_query(client, statements, url):
    ids = {'country': client.post('/api/countries', json={'names': {'full': {'*': 'N01'}}, 'template': 54}).json()['id'],
           'league': client.post('/api/leagues', json={'names': {'full': {'*': 'N02'}}, 'template': fakegame.LEAGUE,
                                                       'fields': {'countryid': 54}, 'copy_teams': True}).json()['id'],
           'team': client.post('/api/teams', json={'names': {'full': {'*': 'N04'}}, 'copy': True, 'template': fakegame.TEAM,
                                                   'league_ids': [fakegame.LEAGUE]}).json()['id'],
           'stadium': client.post('/api/stadiums', json={'names': {'full': {'*': 'N05'}}, 'template': 3}).json()['id']}
    ids['player'] = client.post('/api/players', json={'fields': {'name.last': 'N06'}, 'template': fakegame.STAR,
                                                      'team': ids['team']}).json()['id']
    client.put(f"/api/teams/{ids['team']}/stadium", json={'stadium': ids['stadium']})
    board = client.post('/api/adboards', json={'name': 'N03'}).json()['id']
    ids['board'] = board
    ids['formation'] = client.post('/api/formations', json={'name': 'N07', 'copy_of': 8}).json()['id']
    client.put(f"/api/teams/{ids['team']}", json={'fields': {'formation': ids['formation']}})
    ids['tournament'] = client.post('/api/tournaments', json={'names': {'full': {'*': 'N08'}}, 'rules': {
        'format': 'cup', 'teams': {'mode': 'teams', 'teams': [ids['team'], fakegame.TEAM]}}}).json()['id']
    client.put(f"/api/leagues/{ids['league']}/adboard", json={'adboard': board})
    client.put(f"/api/teams/{ids['team']}/adboard", json={'adboard': board})
    try:
        asked = url.format(**ids)
        client.get(asked)
        statements.clear()
        assert client.get(asked).status_code == 200
        read = [s for s in statements if s.lstrip().split()[0] in ('SELECT', 'WITH')]
        assert len(read) == 1, read
        assert client.get(url.split('{')[0].rstrip('/0123456789') + '/999999').status_code == 404
    finally:
        client.delete(f"/api/tournaments/{ids['tournament']}")
        client.delete(f"/api/players/{ids['player']}")
        client.delete(f"/api/teams/{ids['team']}")
        client.delete(f"/api/formations/{ids['formation']}")
        client.delete(f"/api/stadiums/{ids['stadium']}")
        client.delete(f"/api/countries/{ids['country']}")
        client.delete(f"/api/leagues/{ids['league']}")
        client.delete(f'/api/adboards/{board}')


def test_a_detail_shows_what_it_points_at_as_their_lists_do(client):
    """Every line of another list on a screen has the same columns and values as in that list."""
    def listed(url: str) -> dict:
        return {r['id']: r for r in client.get(url).json()['items']}
    country = client.post('/api/countries', json={'names': {'full': {'*': 'N01'}}}).json()['id']
    league = f'/api/leagues/{fakegame.LEAGUE}'
    board = client.post('/api/adboards', json={'name': 'N03'}).json()['id']
    client.put(league, json={'names': {'full': {'*': 'N02'}}, 'fields': {'extra_countries': [country]}})
    client.put(f'{league}/teams', json={'team_ids': [fakegame.SMALL_TEAM]})
    client.put(f'{league}/adboard', json={'adboard': board})
    try:
        shown = client.get(league).json()
        countries, teams = listed('/api/countries'), listed('/api/teams')
        assert {c['id'] for c in shown['countries']} == {shown['country_id'], country}
        assert all(c == countries[c['id']] for c in shown['countries'])
        assert [t['id'] for t in shown['teams']] == shown['team_ids'] == [fakegame.SMALL_TEAM]
        assert shown['game_teams'] and all(t == teams[t['id']] for t in shown['teams'] + shown['game_teams'])
        assert shown['adboard'] == client.get(f'/api/adboards/{board}').json()
        assert shown['refs']['nation'][str(country)] == 'N01'
        leagues = listed('/api/leagues')
        for cid in (shown['country_id'], country):
            screen = client.get(f'/api/countries/{cid}').json()
            assert {k: screen[k] for k in countries[cid]} == countries[cid]
            assert fakegame.LEAGUE in {x['id'] for x in screen['leagues']}
            assert all(x == leagues[x['id']] for x in screen['leagues'])
    finally:
        client.delete(f'{league}/teams')
        client.delete(f'{league}/edits')
        client.put(f'{league}/adboard', json={'adboard': None})
        client.delete(f'/api/countries/{country}')
        client.delete(f'/api/adboards/{board}')


def test_a_team_shows_what_it_has_as_their_own_screens_do(client):
    """Its leagues, formations, stadium, ball and board: the same columns and values as in their lists and screens."""
    team = f'/api/teams/{fakegame.TEAM}'
    player = client.post('/api/players', json={'fields': {'name.last': 'N01'}}).json()['id']
    board = client.post('/api/adboards', json={'name': 'N02'}).json()['id']
    ball = client.post('/api/equipment/ball', json={'name': 'N03'}).json()['code']
    client.put(team, json={'fields': {'balltype': ball}})
    client.put(f'{team}/adboard', json={'adboard': board})
    client.put(f'{team}/stadium', json={'stadium': 3})
    client.put(f'{team}/roster', json={'rows': [{'player': fakegame.STAR, 'jersey': 10, 'slot': 28},
                                                {'player': player, 'hidden': True}]})
    try:
        shown = client.get(team).json()
        row = next(t for t in client.get('/api/teams').json()['items'] if t['id'] == fakegame.TEAM)
        assert {k: shown[k] for k in row} == row
        leagues = {r['id']: r for r in client.get('/api/leagues').json()['items']}
        assert shown['leagues'] and all(r == {**leagues[r['id']], 'hidden_here': False} for r in shown['leagues'])
        stadium = client.get('/api/stadiums/3').json()
        assert fakegame.TEAM in {t['id'] for t in stadium.pop('teams')} and shown['stadiums'] == [stadium]
        assert shown['stadium_ids'] == [3] and not shown['stadium_changed']  # (the game's own one)
        assert shown['adboard'] == client.get(f'/api/adboards/{board}').json()
        assert [(b['code'], b['is_new'], b['name']) for b in shown['balls']] == [
            (ball, True, 'N03'), (fakegame.GAME_BALL, False, '')]
        assert [(p['id'], p['jersey'], p['link_position'], p['hidden'], p['is_new']) for p in shown['roster']] == [
            (fakegame.STAR, 10, 28, False, False), (player, None, 29, True, True)]
        listed = {f['id']: f for f in client.get('/api/picker/formations').json()['items']}
        assert shown['formations'] and all(f.items() <= listed[f['id']].items() for f in shown['formations'])
        assert not {'look_from', 'pictures', 'has_source'} & set(shown)
    finally:
        client.put(f'{team}/adboard', json={'adboard': None})
        client.put(f'{team}/stadium', json={'stadium': None})
        client.put(f'{team}/roster', json={'rows': None})
        client.delete(f'{team}/edits')
        client.delete(f'/api/adboards/{board}')
        client.delete(f'/api/equipment/ball/{ball}')
        client.delete(f'/api/players/{player}')


def test_a_player_shows_his_teams_and_what_he_wears(client):
    player, team = f'/api/players/{fakegame.STAR}', f'/api/teams/{fakegame.SMALL_TEAM}'
    boot = client.post('/api/equipment/boot', json={'name': 'N01', 'credits': 'N02'}).json()['code']
    client.put(player, json={'fields': {'shoetypecode': boot}})
    client.put(f'{team}/roster', json={'rows': [{'player': fakegame.STAR, 'jersey': 7, 'slot': 28},
                                                {'player': fakegame.SHARED, 'hidden': True}]})
    try:
        shown = client.get(player).json()
        teams = {t['id']: t for t in shown['teams']}
        assert set(teams) == {fakegame.TEAM, fakegame.SMALL_TEAM}
        small = teams[fakegame.SMALL_TEAM]
        assert (small['jersey'], small['position'], small['squad_size'], small['hidden']) == (7, 28, 1, False)
        full = client.get(f'/api/teams/{fakegame.TEAM}').json()
        assert teams[fakegame.TEAM]['squad_size'] == len(full['roster'])
        lineup = next(f['positions'] for f in full['formations'] if f['id'] == full['values']['formation'])
        assert teams[fakegame.TEAM]['slots'] == lineup
        assert [(b['code'], b['is_new'], b['name'], b['credits']) for b in shown['boots']][0] == (boot, True, 'N01', 'N02')
        assert shown['nationality_name'] == shown['refs']['nation'].get(str(shown['nationality']))
    finally:
        client.put(f'{team}/roster', json={'rows': None})
        client.delete(f'{player}/edits')
        client.delete(f'/api/equipment/boot/{boot}')


def test_a_league_knows_its_tournament_at_once(client):
    """Also in the answer of the save that changes it, before the tournaments are worked out again."""
    league = f'/api/leagues/{fakegame.LEAGUE}'
    client.put(f'{league}/teams', json={'team_ids': [fakegame.TEAM, fakegame.SMALL_TEAM]})
    rules = {'format': 'league', 'country': 54, 'teams': {'mode': 'leagues', 'leagues': [fakegame.LEAGUE]}}
    oid = client.post('/api/tournaments', json={'names': {'full': {'*': 'N01'}}, 'rules': rules}).json()['id']
    try:
        assert client.get(league).json()['tournament_id'] == oid
        # one team is not a tournament
        assert client.put(f'{league}/teams', json={'team_ids': [fakegame.TEAM]}).json()['tournament_id'] is None
        assert client.get(league).json()['tournament_id'] is None
    finally:
        client.delete(f'/api/tournaments/{oid}')
        client.delete(f'{league}/teams')


def test_the_positions_come_with_the_status(client):
    assert client.get('/api/status').json()['positions'][0] == {'id': 0, 'name': 'GK'}
    assert 'positions' not in client.get('/api/options').json()
