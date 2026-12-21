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


@pytest.mark.parametrize('kind', ['boot', 'glove', 'ball', 'eyes', 'hair', 'beard', 'fonts', 'numberfont'])
def test_an_equipment_list_is_its_page_and_its_limit(client, statements, kind):
    url = f'/api/picker/equipment/{kind}?sort=wearers'
    client.get(url)  # (the game's codes are read once per game)
    statements.clear()
    assert client.get(url).status_code == 200
    read = [s for s in statements if s.split()[0] in ('SELECT', 'WITH')]
    assert len(read) == 2 and ' LIMIT ' in read[0] and 'p.created' in read[1], read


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
        assert (lines[0]['first'], lines[0]['last'], lines[0]['error']) == ('2013-03-03', '2013-03-03', None)
        assert lines[1]['first'] < lines[1]['last'] and lines[1]['leagues'] == [fakegame.LEAGUE]
    finally:
        for oid in made:
            client.delete(f'/api/tournaments/{oid}')
        client.delete(f'/api/leagues/{fakegame.LEAGUE}/teams')
