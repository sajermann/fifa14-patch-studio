"""The user's tournaments for the Tournament Mode: from the rules kept in the project to a plan with teams and dates.

The project keeps rules, never results: where the teams come from, the format and the calendar. Teams, phases, places and
dates are worked out when the patch is built (or when a screen asks: `plan`), with what the project has at that moment;
a tournament that cannot be made then (TournamentError, code) stays out of the patch and the others go on.
f14mod.tournament_files turns the plans into the game's files.

Fields of a tournament (project kind 'tournament'; its id is also its number in the game: code, name and trophy):
  format    'league', 'cup' or 'stages'
  country   nation id, or None = international (listed in a country of its own, tournament_files.with_international)
  teams     {'mode': 'auto'} every shown league of the country, {'mode': 'leagues', 'leagues': [ids, the strongest first]}
            or {'mode': 'teams', 'teams': [ids]}
  league    {'turns': 1|2, 'table': fixed fixture list (default True), 'promoted': n, 'relegated': n,
            'promotion': league id or None, 'relegation': league id or None}
  cup       {'legs': 1|2, 'first_legs': 1|2, 'final_legs': 1|2, 'third_place': bool,
            'enter': {league id: round it enters, from 1}} (without 'enter': the lowest leagues play the first round,
            as many teams as needed for the next one to be a power of two)
  stages    list of phases, in order:
            {'kind': 'groups', 'sizes': [4, 4, ...], 'turns': 1|2, 'qualify': n, 'draw': bool}: `draw` (first phase only)
            = pots in the order of the teams and the game draws the groups; without it the first group gets the first
            teams... As the last phase: a single group, its leader is the champion
            {'kind': 'knockout', 'legs': 1|2, 'final_legs': 1|2, 'third_place': bool, 'draw': bool}: always the last
  calendar  {'first': 'YYYY-MM-DD', 'last': 'YYYY-MM-DD' or None, 'main': weekday, 'mid': weekday or None,
            'spread': bool (leagues: part of each round on the day before), 'pauses': [[from, to], ...],
            'dates': [one per round] or None}; weekdays: 0 = Sunday
  seed      number that shuffles the teams of the fixture list (the Draw button changes it)
  trophy_from  tournament of the game whose trophy it shows without a picture of its own

Seen working in the game: leagues of 18 to 30 teams, cups of 18 to 50, 8 groups of 4 with a draw and then the knockout, teams
of several countries, dates from 1 January to 11 June of the next year. Groups of other sizes, two group phases in a
row, a last group with no final and the third place match were only checked by the tests.
"""
import collections
import datetime as dt
from dataclasses import dataclass, field

from . import fifa14
from .project import TOURNAMENTS_ID, TOURNAMENTS_KIND

KIND = 'tournament'
ORIGINALS = ('auto', 'all', 'keep')
GAME_YEAR = 2013
MIN_YEAR, MAX_YEAR = 2008, 2040

SUN, MON, TUE, WED, THU, FRI, SAT = range(7)
LAST_DAY = 533  # the latest day the game's own tournaments use (mid June of the second year)
MIN_GAP = 3     # days from one round to the next: two free days between them
MAX_LEAGUE = 64  # positions of a league table in the database
MAX_GROUPS = 12  # the game has names for groups A to L
MAX_TEAMS = 128


class TournamentError(ValueError):
    """The tournament cannot be made now; `code` names the message."""

    def __init__(self, code: str, detail: str = ''):
        super().__init__(f'{code} {detail}'.strip())
        self.code, self.detail = code, detail


def config(project) -> dict:
    """{'year': first year of the calendar, 'originals': 'auto' (the game's tournaments whose leagues are not shown leave
    the list), 'all' (every club tournament of the game leaves it) or 'keep', 'international_name': {lang: text}}."""
    return choices(project.fields(TOURNAMENTS_KIND, TOURNAMENTS_ID))


def choices(saved: dict) -> dict:
    """config, of the values saved."""
    return {'year': GAME_YEAR, 'originals': 'auto', **saved}


# ---- dates ------------------------------------------------------------------------------------------------------------

def day_zero(year: int) -> dt.date:
    """Day 0 of the game's calendar: the last Sunday before 1 January of the first year."""
    d = dt.date(year, 1, 1) - dt.timedelta(1)
    return d - dt.timedelta((d.weekday() + 1) % 7)


def first_day(year: int) -> int:
    return (dt.date(year, 1, 1) - day_zero(year)).days


def to_day(text: str, year: int) -> int:
    try:
        day = (dt.date.fromisoformat(text) - day_zero(year)).days
    except (TypeError, ValueError):
        raise TournamentError('bad_date', str(text)) from None
    if not first_day(year) <= day <= LAST_DAY:
        raise TournamentError('date_out_of_calendar', text)
    return day


def to_date(day: int, year: int) -> dt.date:
    return day_zero(year) + dt.timedelta(day)


def move_calendar(calendar: dict, old: int, new: int) -> dict:
    """The same calendar when the first year changes: every date moves by whole weeks, to the same day of the game's
    calendar (so the weekdays stay). A date that is not one stays as it is."""
    by = day_zero(new) - day_zero(old)

    def move(value):
        if isinstance(value, (list, tuple)):
            return [move(v) for v in value]
        try:
            return (dt.date.fromisoformat(value) + by).isoformat()
        except (TypeError, ValueError):
            return value
    return {k: move(v) if k in ('first', 'last', 'pauses', 'dates') else v for k, v in calendar.items()}


def round_days(rounds: int, calendar: dict, year: int) -> list[int]:
    """One day per round: the user's dates, or spread by the calendar's rules. Never out of order or too close."""
    dates = calendar.get('dates')
    if dates:
        if len(dates) != rounds:
            raise TournamentError('dates_count', f'{len(dates)}/{rounds}')
        days = [to_day(x, year) for x in dates]
    else:
        days = _spread_days(rounds, calendar, year)
    for a, b in zip(days, days[1:]):
        if b <= a:
            raise TournamentError('dates_order', to_date(b, year).isoformat())
        if b - a < MIN_GAP:
            raise TournamentError('dates_too_close', to_date(b, year).isoformat())
    return days


def _spread_days(rounds: int, calendar: dict, year: int) -> list[int]:
    """The first day is always used; then the main weekday, plus the midweek days that are needed (spread over the season
    when there is a last day, all of them when there is none)."""
    first = to_day(calendar.get('first'), year)
    last = to_day(calendar['last'], year) if calendar.get('last') else None
    main, mid = calendar.get('main', SUN), calendar.get('mid')
    pauses = [(to_day(a, year), to_day(b, year)) for a, b in calendar.get('pauses') or ()]

    def free(d):
        return not any(a <= d <= b for a, b in pauses)

    end = LAST_DAY if last is None else last
    if not free(first):
        raise TournamentError('first_day_paused', to_date(first, year).isoformat())
    if end < first:
        raise TournamentError('dates_do_not_fit', str(rounds))
    later = range(first + MIN_GAP, end + 1)
    mains = [first, *(d for d in later if d % 7 == main and free(d))]
    mids = [d for d in later if mid is not None and d % 7 == mid and d % 7 != main and free(d)]
    if last is None:
        days = []
        for d in sorted({*mains, *mids}):
            if len(days) < rounds and (not days or d - days[-1] >= MIN_GAP):
                days.append(d)
    elif rounds == 1:
        days = [first]
    elif len(mains) >= rounds:
        days = [mains[round(i * (len(mains) - 1) / (rounds - 1))] for i in range(rounds)]
    else:
        need = min(rounds - len(mains), len(mids))
        days = sorted({*mains, *(mids[(2 * i + 1) * len(mids) // (2 * need)] for i in range(need))})
    if len(days) < rounds:
        raise TournamentError('dates_do_not_fit', str(rounds - len(days)))
    return days


# ---- teams ------------------------------------------------------------------------------------------------------------

@dataclass
class League:
    id: int
    level: int
    countries: set[int]
    teams: list[int]


@dataclass
class Pool:
    """Teams that enter together: of a league (`league`; `whole` = every team of it) or picked one by one."""
    teams: list[int]
    league: int | None = None
    whole: bool = False


def read_leagues(db) -> tuple[dict[int, League], set[int]]:
    """The leagues the game lists and every team of the database (a Database as it goes into the patch)."""
    leagues, links, teams = db.table('leagues'), db.table('leagueteamlinks'), db.table('teams')
    members = collections.defaultdict(list)
    for r in links.records:
        members[links.get(r, 'leagueid')].append(links.get(r, 'teamid'))
    out: dict[int, League] = {}
    for r in leagues.records:
        country = leagues.get(r, 'countryid')
        if country == fifa14.HIDDEN_COUNTRY or country in fifa14.UNLISTED_NATIONS:
            continue
        lid = leagues.get(r, 'leagueid')
        out.setdefault(lid, League(lid, leagues.get(r, 'level'), set(), members.get(lid, []))).countries.add(country)
    return out, {teams.get(r, 'teamid') for r in teams.records}


def pools_of(spec: dict, leagues: dict[int, League], teams: set[int]) -> list[Pool]:
    """The teams of the tournament now, the strongest league first."""
    source = spec.get('teams') or {'mode': 'auto'}
    mode = source.get('mode', 'auto')
    if mode == 'teams':
        picked = [t for t in dict.fromkeys(source.get('teams') or ()) if t in teams]
        pools = [Pool(picked)] if picked else []
    else:
        if mode == 'leagues':
            chosen = [leagues[i] for i in dict.fromkeys(source.get('leagues') or ()) if i in leagues]
        else:
            chosen = sorted((x for x in leagues.values() if spec.get('country') in x.countries),
                            key=lambda x: (x.level, x.id))
        pools, seen = [], set()
        for x in chosen:  # a team in two of the leagues plays once, for the first one
            members = [t for t in dict.fromkeys(x.teams) if t not in seen]
            seen |= set(members)
            if members:
                pools.append(Pool(members, x.id, len(members) == len(x.teams)))
    if sum(len(p.teams) for p in pools) < 2:
        raise TournamentError('no_teams')
    return pools


# ---- formats ----------------------------------------------------------------------------------------------------------

@dataclass
class Phase:
    """One phase of a tournament, with its teams counted and its days."""
    kind: str                # 'league', 'groups', 'knockout' (one round) or 'third'
    teams: int               # teams that play it
    rounds: int              # days it takes
    sizes: list[int] = field(default_factory=list)  # teams of each group
    qualify: int = 0         # teams of each group that go on
    legs: int = 1            # games against each opponent
    draw: bool = False
    early: bool = False      # a knockout round that not everybody plays (or that others enter after)
    enter: list[int] = field(default_factory=list)  # knockout: pools (their index) that enter in this round
    days: list[int] = field(default_factory=list)


@dataclass
class Plan:
    """What a tournament is today."""
    id: int
    spec: dict
    pools: list[Pool]
    phases: list[Phase]
    year: int

    @property
    def teams(self) -> list[int]:
        return [t for p in self.pools for t in p.teams]

    def describe(self) -> dict:
        """For the screens: teams, leagues, phases and the date of every round."""
        return {'teams': len(self.teams), 'leagues': [p.league for p in self.pools if p.league is not None],
                'phases': [{'kind': p.kind, 'teams': p.teams, 'sizes': p.sizes, 'legs': p.legs, 'qualify': p.qualify,
                            'early': p.early, 'dates': [to_date(d, self.year).isoformat() for d in p.days]}
                           for p in self.phases]}


def group_rounds(size: int, turns: int) -> int:
    """An odd group takes one more round: a team rests in each."""
    return (size - 1 + size % 2) * turns


def cup_sizes(n: int) -> list[int]:
    """Teams playing each round of a knockout of n teams: with no power of two, a first round brings them down to one
    (40 -> 16, 32, 16, 8, 4, 2: 24 teams enter in the second)."""
    p = 1 << (n.bit_length() - 1)
    return ([2 * (n - p)] if n > p else []) + [p >> i for i in range(p.bit_length() - 1)]


def _legs(value, default: int) -> int:
    return value if value in (1, 2) else default


def knockout_phases(n: int, rules: dict, pools=()) -> list[Phase]:
    """The rounds of a knockout of n teams. With rules['enter'] each league enters in its round, and everybody plays
    until the last league is in."""
    enter = {int(k): int(v) for k, v in (rules.get('enter') or {}).items()}
    sizes: list[int] = []
    arrivals: list[list[int]] = []
    if enter and len(pools) > 1:
        rounds = [max(1, enter.get(p.league, 1)) for p in pools]
        rounds = [r - min(rounds) + 1 for r in rounds]
        n = 0
        for k in range(1, max(rounds) + 1):
            arrivals.append([i for i, r in enumerate(rounds) if r == k])
            n += sum(len(pools[i].teams) for i in arrivals[-1])
            if k < max(rounds):
                if n % 2:
                    raise TournamentError('round_teams', f'{k}: {n}')
                sizes.append(n)
                n //= 2
    early = len(sizes) + (n & (n - 1) != 0)
    sizes += cup_sizes(n)
    out = []
    for k, size in enumerate(sizes):
        legs = _legs(rules.get('legs'), 2)
        if size == 2 and k >= early:
            legs = _legs(rules.get('final_legs'), 1)
        elif k < early:
            legs = _legs(rules.get('first_legs'), 1)
        if size == 2 and k > early and rules.get('third_place'):
            out.append(Phase('third', 2, 1))
        out.append(Phase('knockout', size, legs, legs=legs, draw=bool(rules.get('draw', True)), early=k < early,
                         enter=arrivals[k] if k < len(arrivals) else []))
    return out


def league_phases(n: int, rules: dict) -> list[Phase]:
    if n > MAX_LEAGUE:
        raise TournamentError('too_many_teams', str(MAX_LEAGUE))
    turns = _legs(rules.get('turns'), 2)
    return [Phase('league', n, group_rounds(n, turns), sizes=[n], legs=turns)]


def stage_phases(n: int, stages: list[dict]) -> list[Phase]:
    """Groups and knockout in the order the user put them."""
    if not stages:
        raise TournamentError('no_phases')
    out: list[Phase] = []
    for i, s in enumerate(stages):
        last = i == len(stages) - 1
        if s.get('kind') == 'knockout':
            if not last:
                raise TournamentError('knockout_not_last')
            before = out[-1] if out else None
            rounds = knockout_phases(n, {'legs': 1, 'draw': before is None, **s})
            if before and n == 2 and s.get('third_place') and len(before.sizes) == 2:
                rounds.insert(0, Phase('third', 2, 1))  # no semifinals: the runners-up of the two groups play it
            out += rounds
            continue
        if s.get('kind') != 'groups':
            raise TournamentError('bad_format', str(s.get('kind')))
        sizes = [int(x) for x in s.get('sizes') or ()]
        turns, qualify = _legs(s.get('turns'), 1), 0 if last else int(s.get('qualify') or 0)
        if not sizes or len(sizes) > MAX_GROUPS or min(sizes) < 2:
            raise TournamentError('bad_groups', str(len(sizes)))
        if sum(sizes) != n:
            raise TournamentError('groups_teams', f'{sum(sizes)}/{n}')
        if last and len(sizes) != 1:
            raise TournamentError('last_groups')
        if not last and not (1 <= qualify <= min(sizes) and 2 <= qualify * len(sizes) < n):
            raise TournamentError('bad_qualify', str(qualify))
        out.append(Phase('groups', n, max(group_rounds(x, turns) for x in sizes), sizes=sizes, qualify=qualify,
                         legs=turns, draw=bool(s.get('draw')) and not out))
        n = len(sizes) * qualify
    return out


def plan(oid: int, spec: dict, leagues: dict[int, League], teams: set[int], year: int) -> Plan:
    """The tournament with today's teams; TournamentError when it cannot be made."""
    pools = pools_of(spec, leagues, teams)
    n = sum(len(p.teams) for p in pools)
    if n > MAX_TEAMS:
        raise TournamentError('too_many_teams', str(MAX_TEAMS))
    kind, calendar = spec.get('format'), spec.get('calendar') or {}
    if kind == 'league':
        phases = league_phases(n, spec.get('league') or {})
    elif kind == 'cup':
        phases = knockout_phases(n, spec.get('cup') or {}, pools)
    elif kind == 'stages':
        phases = stage_phases(n, spec.get('stages') or [])
    else:
        raise TournamentError('bad_format', str(kind))
    days = round_days(sum(p.rounds for p in phases), calendar, year)
    if kind == 'league' and calendar.get('spread') and days[0] - 1 < first_day(year):
        raise TournamentError('date_out_of_calendar', to_date(days[0] - 1, year).isoformat())
    for p in phases:
        p.days, days = days[:p.rounds], days[p.rounds:]
    return Plan(oid, spec, pools, phases, year)


# ---- ready-made formats -----------------------------------------------------------------------------------------------

def group_sizes(n: int, groups: int) -> list[int]:
    """n teams in groups as even as they can be, the bigger ones first."""
    return [n // groups + (i < n % groups) for i in range(groups)]


def preset(name: str, n: int) -> list[dict] | None:
    """The phases of a ready-made format for n teams (None: it does not fit them).
    'groups_knockout': groups of about 4, two go on, then the knockout;
    'two_group_phases': groups of 4, two of each go to groups of 3, whose leaders play the semifinals;
    'final_group': groups of 4 at most, the leaders play a last group and its leader is the champion;
    'group_winners_final': two groups, their leaders play the final and the runners-up the third place."""
    knockout = {'kind': 'knockout', 'legs': 1, 'final_legs': 1, 'third_place': True}
    if name == 'groups_knockout':
        fits = [g for g in (16, 8, 4, 2) if g <= MAX_GROUPS and n // g >= 3]
        if fits:
            return [{'kind': 'groups', 'sizes': group_sizes(n, fits[0]), 'turns': 1, 'qualify': 2, 'draw': True},
                    {**knockout, 'third_place': False}]
    elif name == 'two_group_phases' and 18 <= n <= 36:
        return [{'kind': 'groups', 'sizes': group_sizes(n, 6), 'turns': 1, 'qualify': 2, 'draw': True},
                {'kind': 'groups', 'sizes': [3, 3, 3, 3], 'turns': 1, 'qualify': 1}, knockout]
    elif name == 'final_group' and 9 <= n <= 40:
        groups = max(3, -(-n // 4))
        return [{'kind': 'groups', 'sizes': group_sizes(n, groups), 'turns': 1, 'qualify': 1, 'draw': True},
                {'kind': 'groups', 'sizes': [groups], 'turns': 1}]
    elif name == 'group_winners_final' and 6 <= n <= 20:
        return [{'kind': 'groups', 'sizes': group_sizes(n, 2), 'turns': 1, 'qualify': 1, 'draw': True}, knockout]
    return None


PRESETS = ('groups_knockout', 'two_group_phases', 'final_group', 'group_winners_final')
