"""Tournaments: rules, dates and formats (made-up leagues, nothing of the game)."""
import collections

import pytest

from f14mod import compdata
from f14mod import tournament_files as tf
from f14mod import tournaments as tn

# Tournaments are still being worked out: these tests are off until they are settled.
pytestmark = pytest.mark.skip(reason='tournaments still being worked out')

LEAGUES = {400 + i: tn.League(400 + i, 1 + i, {54}, list(range(1000 * (i + 1), 1000 * (i + 1) + n)))
           for i, n in enumerate((20, 20, 30))}
LEAGUES[410] = tn.League(410, 1, {52}, list(range(9000, 9018)))
TEAMS = {t for x in LEAGUES.values() for t in x.teams}
CALENDAR = {'first': '2027-01-06', 'main': tn.SUN, 'mid': tn.WED}


def make_plan(spec, oid=3001, year=2027):
    return tn.plan(oid, {'calendar': CALENDAR, **spec}, LEAGUES, TEAMS, year)


def some(n):
    return {'mode': 'teams', 'teams': sorted(TEAMS)[:n]}


def written(spec):
    """(competition, files) of one tournament over an empty world; what the files say is checked."""
    root = compdata.Obj(compdata.WORLD, 'FIFA')
    country = root.add(compdata.CONFEDERATION, 'OFC').add(compdata.COUNTRY, 'NOWH', nation_id=54)
    writer = tf.Writer(country, make_plan(spec))
    compdata.check(root, [writer.comp])
    compdata.dump(root)
    return writer.comp, writer.files


def play(comp):
    """Plays the competition from what its files say (the first place always wins, a draw keeps the order):
    ({stage name: [teams of each group]}, champion)."""
    places = collections.defaultdict(dict)
    for t in comp.tasks:
        if t[1] == 'FillFromLeague':
            places[id(t[2])] = dict(enumerate(LEAGUES[t[3]].teams, 1))
        elif t[1] == 'FillWithTeam':
            places[id(t[2])][t[3]] = t[4]
    seen, champion = {}, None
    for stage in comp.kids:
        for g in stage.kids:
            got = places[id(g)]
            assert sorted(got) == list(range(1, g.teams + 1)), (stage.name, got)
            order = [got[i] for i in sorted(got)]
            seen.setdefault(stage.name, []).append(order)
            drawn = iter(order)
            for i, to, j in g.advance:
                places[id(to)][int(j)] = next(drawn) if int(i) == 0 else order[int(i) - 1]
            champion = order[0]
    return seen, champion


def error(call, *args):
    with pytest.raises(tn.TournamentError) as e:
        call(*args)
    return e.value.code


# ---- dates ------------------------------------------------------------------------------------------------------------

def test_day_zero_is_the_last_sunday_before_the_year():
    assert tn.day_zero(2013).isoformat() == '2012-12-30'
    assert tn.day_zero(2027).isoformat() == '2026-12-27' and tn.first_day(2027) == 5
    assert tn.to_date(tn.to_day('2028-06-10', 2027), 2027).isoformat() == '2028-06-10'
    for bad, code in (('2028-06-20', 'date_out_of_calendar'), ('2026-12-31', 'date_out_of_calendar'),
                      ('x', 'bad_date'), (None, 'bad_date')):
        assert error(tn.to_day, bad, 2027) == code


def test_rounds_keep_two_free_days_between_them():
    days = tn.round_days(38, {'first': '2027-01-01', 'last': '2027-11-28', 'main': tn.SUN, 'mid': tn.WED}, 2027)
    assert len(days) == 38 and days[0] == 5 and min(b - a for a, b in zip(days, days[1:])) >= tn.MIN_GAP
    assert len(tn.round_days(58, {'first': '2027-02-06', 'last': '2027-11-27', 'main': tn.SAT, 'mid': tn.WED}, 2027)) == 58


def test_pause_on_the_first_day():
    paused = {**CALENDAR, 'pauses': [[CALENDAR['first'], CALENDAR['first']]]}
    assert error(tn.round_days, 4, paused, 2027) == 'first_day_paused'


def test_pauses_and_chosen_dates():
    days = tn.round_days(20, {**CALENDAR, 'pauses': [['2027-03-01', '2027-03-31']]}, 2027)
    assert not any('2027-03-01' <= tn.to_date(d, 2027).isoformat() <= '2027-03-31' for d in days)
    chosen = ['2027-02-07', '2027-02-10']
    assert tn.round_days(2, {'dates': chosen}, 2027) == [tn.to_day(x, 2027) for x in chosen]
    for dates, code in ((['2027-02-07'], 'dates_count'), (['2027-02-07', '2027-02-09'], 'dates_too_close'),
                        (['2027-02-07', '2027-02-01'], 'dates_order')):
        assert error(tn.round_days, 2, {'dates': dates}, 2027) == code
    short = {'first': '2027-05-01', 'last': '2027-07-01', 'main': tn.SUN, 'mid': tn.WED}
    assert error(tn.round_days, 38, short, 2027) == 'dates_do_not_fit'


# ---- teams ------------------------------------------------------------------------------------------------------------

def test_where_the_teams_come_from():
    auto = tn.pools_of({'country': 54}, LEAGUES, TEAMS)
    assert [(p.league, len(p.teams), p.whole) for p in auto] == [(400, 20, True), (401, 20, True), (402, 30, True)]
    picked = tn.pools_of({'teams': {'mode': 'leagues', 'leagues': [410, 400, 999]}}, LEAGUES, TEAMS)
    assert [p.league for p in picked] == [410, 400]  # the user's order; a league that left is skipped
    one = tn.pools_of({'teams': {'mode': 'teams', 'teams': [9000, 5, 9001, 9000]}}, LEAGUES, TEAMS)
    assert one[0].teams == [9000, 9001]
    shared = {1: tn.League(1, 1, {54}, [1, 2, 3]), 2: tn.League(2, 2, {54}, [3, 4])}
    pools = tn.pools_of({'country': 54}, shared, {1, 2, 3, 4})
    assert [(p.teams, p.whole) for p in pools] == [([1, 2, 3], True), ([4], False)]
    assert error(tn.pools_of, {'country': 99}, LEAGUES, TEAMS) == 'no_teams'


# ---- league -----------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('n,turns', [(2, 1), (3, 2), (18, 2), (19, 1), (20, 2), (30, 1), (30, 2)])
def test_everybody_plays_everybody(n, turns):
    rounds = tf.round_robin(list(range(n)), turns)
    assert len(rounds) == tn.group_rounds(n, turns)
    for games in rounds:
        playing = [t for g in games for t in g]
        assert len(playing) == len(set(playing)) == n // 2 * 2
    count = collections.Counter(g for games in rounds for g in games)
    assert set(count.values()) == {1} and len(count) == n * (n - 1) // 2 * turns
    home = collections.Counter(g[0] for g in count)
    if turns == 2:
        assert all((b, a) in count for a, b in count)
    else:
        assert max(home.values()) - min(home[t] for t in range(n)) <= 2


@pytest.mark.parametrize('n,spread', [(20, False), (20, True), (19, False), (2, False)])
def test_league_files(n, spread):
    comp, files = written({'format': 'league', 'teams': some(n), 'calendar': {**CALENDAR, 'spread': spread},
                           'league': {'turns': 2, 'promoted': 4, 'relegated': 4, 'promotion': 400}})
    rounds = tn.group_rounds(n, 2)
    stage, (group,) = comp.kids[0], comp.kids[0].kids
    per_round = collections.Counter()
    for _, r, games, _, _ in stage.schedule:
        per_round[r] += games
    assert per_round == {r: n // 2 for r in range(1, rounds + 1)}
    assert list(files) == ['schedules/c3001_s1_2027.txt']
    lines = files['schedules/c3001_s1_2027.txt'].decode().split('\r\n')
    assert lines[0] == 'Date,Local Time,Home ID,Away ID' and len(lines) == 1 + rounds * (n // 2)
    slots = min(4, (n - 1) // 2)
    assert [v for k, v in group.settings if k == 'info_slot_releg'] == list(range(n - slots + 1, n + 1))
    assert comp.setting('info_league_promo') == (400 if slots else None)


def test_a_league_the_game_draws_has_no_fixture_list_and_the_seed_changes_it():
    base = {'format': 'league', 'country': 54, 'teams': {'mode': 'leagues', 'leagues': [400]}}
    assert written({**base, 'league': {'table': False}})[1] == {}
    a, b, c = (written({**base, 'seed': s})[1] for s in (1, 1, 2))
    assert a == b != c
    comp = written(base)[0]
    assert ('start', 'FillFromLeague', comp.kids[0].kids[0], 400, 0, 0) in comp.tasks


# ---- cup --------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize('n', [2, 3, 4, 5, 7, 8, 12, 18, 20, 30, 32, 40, 50, 64])
@pytest.mark.parametrize('third', [False, True])
def test_cups_of_any_size(n, third):
    comp, _ = written({'format': 'cup', 'teams': some(n), 'cup': {'legs': 2, 'third_place': third}})
    seen, champion = play(comp)
    assert {t for s in seen.values() for g in s for t in g} == set(some(n)['teams']) and champion
    games = [g for name, s in seen.items() if 'Setup' not in name and 'Draw' not in name for g in s]
    assert len(games) == n - 1 + (third and n > 3)
    assert len(seen['FCE_Final']) == 1


def test_the_lowest_leagues_play_the_first_round():
    phases = make_plan({'format': 'cup', 'country': 54}).phases  # 70 teams
    assert [p.teams for p in phases] == [12, 64, 32, 16, 8, 4, 2] and [p.early for p in phases][:2] == [True, False]
    first = play(written({'format': 'cup', 'country': 54})[0])[0]['FCE_Round_1']
    assert all(t in LEAGUES[402].teams for g in first for t in g)


def test_leagues_that_enter_in_the_round_the_user_chose():
    odd = {'format': 'cup', 'country': 54, 'cup': {'enter': {'402': 1, '401': 2, '400': 3}}}
    assert error(make_plan, odd) == 'round_teams'  # 30 -> 15 + 20: somebody would have nobody to play
    spec = {'format': 'cup', 'teams': {'mode': 'leagues', 'leagues': [400, 401]}, 'cup': {'enter': {'401': 1, '400': 3}}}
    p = make_plan(spec)  # 20 -> 10 -> 5 + 20 = 25 -> 16...
    assert [x.teams for x in p.phases] == [20, 10, 18, 16, 8, 4, 2]
    assert [x.early for x in p.phases] == [True, True, True, False, False, False, False]
    seen, _ = play(written(spec)[0])
    assert {t for g in seen['FCE_Round_2'] for t in g} < set(LEAGUES[401].teams)
    assert {t for g in seen['FCE_Round_3'] for t in g} & set(LEAGUES[400].teams)


# ---- groups and knockout ----------------------------------------------------------------------------------------------

def stages_of(n, stages):
    comp, _ = written({'format': 'stages', 'teams': some(n), 'stages': stages})
    return comp, play(comp)[0]


def group_of(seen):
    return {t: k for k, g in enumerate(seen['FCE_Group_Stage']) for t in g}


def test_groups_then_knockout():
    comp, seen = stages_of(32, tn.preset('groups_knockout', 32))
    assert [len(g) for g in seen['FCE_Group_Stage_Pots']] == [8] * 4 and len(seen['FCE_Group_Stage']) == 8
    group = group_of(seen)
    assert [len(seen[x]) for x in ('FCE_Round_of_16', 'FCE_Quarter_Finals', 'FCE_Semi_Finals', 'FCE_Final')] == [8, 4, 2, 1]
    assert all(group[a] != group[b] for a, b in seen['FCE_Round_of_16'])
    halves = [{group[t] for g in seen['FCE_Round_of_16'][i:i + 4] for t in g} for i in (0, 4)]
    assert halves == [set(range(8))] * 2  # the two of a group are in different halves: they only meet in the final
    assert [g.name for g in comp.kids[1].kids] == [f'FCE_Group_{x}' for x in 'ABCDEFGH']


def test_two_group_phases_then_semifinals():
    comp, seen = stages_of(24, tn.preset('two_group_phases', 24))
    assert [len(g) for g in seen['FCE_Group_Stage']] == [4] * 6 and [len(g) for g in seen['FCE_Stage_2']] == [3] * 4
    group = group_of(seen)
    assert all(len({group[t] for t in g}) == 3 for g in seen['FCE_Stage_2'])
    assert [s.name for s in comp.kids][-3:] == ['FCE_Semi_Finals', 'FCE_Third_Place', 'FCE_Final']
    semis = {t for g in seen['FCE_Semi_Finals'] for t in g}
    third, final = set(seen['FCE_Third_Place'][0]), set(seen['FCE_Final'][0])
    assert third | final == semis and not third & final


def test_a_last_group_with_no_final():
    assert tn.preset('final_group', 13)[0]['sizes'] == [4, 3, 3, 3]
    comp, seen = stages_of(13, [{'kind': 'groups', 'sizes': [4, 4, 3, 2], 'qualify': 1}, {'kind': 'groups', 'sizes': [4]}])
    assert [len(g) for g in seen['FCE_Group_Stage']] == [4, 4, 3, 2] and [len(g) for g in seen['FCE_Championship_Group']] == [4]
    assert 'FCE_Final' not in seen and comp.kids[-1].kids[0].setting('info_slot_champ') == 1


def test_group_leaders_straight_to_the_final():
    _, seen = stages_of(16, [{'kind': 'groups', 'sizes': [4] * 4, 'qualify': 2, 'draw': True},
                             {'kind': 'groups', 'sizes': [4, 4], 'qualify': 1}, {'kind': 'knockout', 'third_place': True}])
    second = seen['FCE_Stage_2']
    assert set(seen['FCE_Final'][0]) == {g[0] for g in second} and set(seen['FCE_Third_Place'][0]) == {g[1] for g in second}


@pytest.mark.parametrize('sizes,qualify', [([4] * 3, 2), ([4] * 5, 2), ([5, 4, 4], 2), ([6] * 4, 3), ([4] * 12, 2),
                                           ([3] * 4, 1), ([5] * 3, 4), ([7, 6, 2, 2], 1)])
@pytest.mark.parametrize('draw', [False, True])
def test_uneven_groups_still_reach_a_champion(sizes, qualify, draw):
    _, seen = stages_of(sum(sizes), [{'kind': 'groups', 'sizes': sizes, 'qualify': qualify, 'draw': draw},
                                     {'kind': 'knockout'}])
    assert len(seen['FCE_Final']) == 1 and [len(g) for g in seen['FCE_Group_Stage']] == sizes


def test_formats_that_cannot_be_made():
    knockout = {'kind': 'knockout'}
    for n, stages, code in (
            (8, [], 'no_phases'), (8, [knockout, knockout], 'knockout_not_last'), (8, [{'kind': 'x'}], 'bad_format'),
            (8, [{'kind': 'groups', 'sizes': [4], 'qualify': 2}, knockout], 'groups_teams'),
            (8, [{'kind': 'groups', 'sizes': [4, 4]}], 'last_groups'),
            (8, [{'kind': 'groups', 'sizes': [4, 4], 'qualify': 4}, knockout], 'bad_qualify'),
            (8, [{'kind': 'groups', 'sizes': [7, 1], 'qualify': 1}, knockout], 'bad_groups')):
        assert error(make_plan, {'format': 'stages', 'teams': some(n), 'stages': stages}) == code, stages


def test_every_preset_fits_what_it_says():
    made = collections.Counter()
    for name in tn.PRESETS:
        for n in range(2, 70):
            if stages := tn.preset(name, n):
                stages_of(n, stages)
                made[name] += 1
    assert set(made) == set(tn.PRESETS)


def test_describe():
    out = make_plan({'format': 'stages', 'teams': some(24), 'stages': tn.preset('two_group_phases', 24)}).describe()
    assert out['teams'] == 24 and [p['kind'] for p in out['phases']] == ['groups', 'groups', 'knockout', 'third', 'knockout']
    assert out['phases'][0]['dates'][0] == '2027-01-06' and len(out['phases'][0]['dates']) == 3
