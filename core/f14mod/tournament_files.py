"""The user's tournaments (plans of f14mod.tournaments) as the game's competition files, names and trophies.

The files are always made from the game's own ones: the originals the user hid (or that have no teams left) leave them,
the project's tournaments enter at the end of their country, and every object gets its new number. Only the Tournament
Mode is covered: the career reads the same files and was not made to work with changed leagues.
"""
import random
import re

from . import compdata, fifa14
from .compdata import Obj
from .tournaments import (FRI, KIND, SAT, SUN, League, Phase, Plan, Pool, TournamentError, config, group_rounds, plan,
                          to_date)

TROPHY = 'trophy'  # picture slot
DEFAULT_TROPHY = 229
TROPHY_PICTURES = {'data/ui/imgassets/trophy128x128/t{}.dds': (128, 128),
                   'data/ui/imgassets/trophy256x256/t{}.dds': (256, 256)}
TROPHY_MODEL = ('data/sceneassets/trophy/trophy_{}.rx3', 'data/sceneassets/trophy/trophy_{}_textures.rx3')
INTERNATIONAL_NAMES = {'*': 'International Tournaments', 'por_br': 'Torneios Internacionais',
                       'por_pt': 'Torneios Internacionais'}
FIRST_INTERNATIONAL_COUNTRY, LAST_INTERNATIONAL_LEAGUE = 217, 1999
SPECIAL_CONFEDERATION = 'OFC'  # holds the countries that have no line of their own in the files

MONTHS = 'JAN FEB MAR APR MAY JUN JUL AUG'.split()
NIGHT, WEEKEND = ((1930, 1), (2130, 1)), ((1600, 5), (1830, 3), (2000, 2))
HOURS = {SUN: WEEKEND, SAT: WEEKEND, FRI: NIGHT}  # weekday -> ((hour, share of the day's games), ...); the rest NIGHT
ROUND_NAMES = {16: ('FCE_Round_of_16', 'ROUND16', 125000), 8: ('FCE_Quarter_Finals', 'QUARTER', 250000),
               4: ('FCE_Semi_Finals', 'SEMI', 500000), 2: ('FCE_Final', 'FINAL', 1300000)}
LAST_ROUND_NAME = 6  # the game has texts for FCE_Round_1 to FCE_Round_6

Place = tuple[Obj, int]  # a group and a position in it


# ---- games ------------------------------------------------------------------------------------------------------------

def hours_of(games: int, weekday: int) -> list[tuple[int, int]]:
    """(hour, games) of a day, in the proportion of HOURS."""
    shares = HOURS.get(weekday, NIGHT)
    if games == 1:
        return [(shares[-1][0], 1)]
    total, used, acc, out = sum(s for _, s in shares), 0, 0, []
    for hour, share in shares:
        acc += share
        n = round(games * acc / total) - used
        used += n
        if n:
            out.append((hour, n))
    return out


def round_slots(day: int, games: int, spread: bool = False) -> list[tuple[int, int, int]]:
    """(day, hour, games) of one round; a spread round plays part of the games on the day before."""
    before = games // 2 if spread else 0
    return [(d, h, n) for d, g in ((day - 1, before), (day, games - before)) if g for h, n in hours_of(g, d % 7)]


def round_robin(teams: list[int], turns: int) -> list[list[tuple[int, int]]]:
    """Everybody against everybody, home and away in turns; the second half repeats the order of the first one with the
    home team swapped. An odd number of teams: one rests in each round."""
    ring: list[int | None] = list(teams) + ([None] if len(teams) % 2 else [])
    n, rounds = len(ring), []
    for r in range(n - 1):
        games = []
        for i in range(n // 2):
            a, b = ring[i], ring[n - 1 - i]
            if a is not None and b is not None:
                games.append((b, a) if (r if i == 0 else i) % 2 else (a, b))
        rounds.append(games)
        ring = [ring[0], ring[-1], *ring[1:-1]]
    return rounds + [[(b, a) for a, b in games] for games in rounds] if turns == 2 else rounds


def interleave(free: list, winners: list) -> list:
    """Teams that had nothing to play against the winners of the round, as far as they go."""
    n = min(len(free), len(winners))
    return [x for pair in zip(free, winners) for x in pair] + free[n:] + winners[n:]


def deal_places(sizes: list[int], origin: list[tuple[int, int]]) -> list[list[int]]:
    """The places of one group phase ((group, position), the leaders first) dealt to the groups of the next one: indexes
    of `origin` per group. The leaders go one to each group in turn, the others where no team of their group is (when
    there is room)."""
    groups: list[list[int]] = [[] for _ in sizes]
    for i, (group, _) in enumerate(origin):
        free = [k for k in range(len(sizes)) if len(groups[k]) < sizes[k]]
        groups[min(free, key=lambda k: (any(origin[x][0] == group for x in groups[k]), len(groups[k]), k))].append(i)
    for a, members in enumerate(groups):  # what that left together changes places with a team of another group
        for x, i in enumerate(members):
            mates = {origin[j][0] for j in members if j != i}
            if origin[i][0] not in mates:
                continue
            for b, others in enumerate(groups):
                y = None if b == a else next(
                    (y for y, j in enumerate(others) if origin[j][0] not in mates
                     and origin[i][0] not in {origin[z][0] for z in others if z != j}), None)
                if y is not None:
                    members[x], others[y] = others[y], i
                    break
    return groups


def bracket_order(origin: list[tuple[int, int]], first_round: int) -> list[int]:
    """The order of a group phase's qualified teams (indexes of `origin`, the leaders first) in the knockout: neighbours
    play each other; with more teams than the first round takes, the best ones are at the end (they enter later)."""
    groups, qualify = 1 + max(k for k, _ in origin), max(i for _, i in origin)
    index = {o: i for i, o in enumerate(origin)}
    if qualify == 2 and groups % 2 == 0 and len(origin) == first_round:
        # A1-B2, C1-D2... in one half and B1-A2, D1-C2... in the other: two teams of a group only meet in the final
        pairs = [((k, 1), (k ^ 1, 2)) for k in (*range(0, groups, 2), *range(1, groups, 2))]
        return [index[x] for pair in pairs for x in pair]
    if qualify == 1 and len(origin) == first_round:
        return list(range(len(origin)))
    free = len(origin) - first_round
    high = list(range(free, free + first_round // 2))
    low = list(range(free + first_round // 2, len(origin)))[::-1]
    for i, a in enumerate(high):  # not against a team of the same group, when it can be
        if origin[a][0] == origin[low[i]][0]:
            j = next((j for j, b in enumerate(high) if origin[low[j]][0] != origin[a][0]
                      and origin[b][0] != origin[low[i]][0]), i)
            low[i], low[j] = low[j], low[i]
    return [x for pair in zip(high, low) for x in pair] + list(range(free))


# ---- one tournament ---------------------------------------------------------------------------------------------------

class Writer:
    """Writes one plan under its country: `comp` is the competition, `files` its fixture lists."""

    def __init__(self, country: Obj, tournament: Plan):
        self.plan = tournament
        self.spread = tournament.spec.get('format') == 'league' and bool(
            (tournament.spec.get('calendar') or {}).get('spread'))
        self.files: dict[str, bytes] = {}
        league = tournament.phases[0].kind == 'league'
        self.comp = country.add(compdata.COMPETITION, f'C{tournament.id}', f'TrophyName_Abbr15_{tournament.id}',
                                asset_id=tournament.id, comp_type='LEAGUE' if league else 'CUP',
                                match_matchimportance=17)
        month = to_date(tournament.phases[0].days[0] - self.spread, tournament.year).month
        # always written: the country's own may be another one
        self.comp.settings.append(('schedule_seasonstartmonth', MONTHS[min(month, len(MONTHS)) - 1]))
        last = self._league(tournament.phases[0]) if league else self._stages(tournament.phases)
        self.comp.tasks.append(('end', 'UpdateTable', self.comp, last, 1, 1))
        if league and len(tournament.pools) == 1 and tournament.pools[0].whole:
            self.comp.tasks.append(('end', 'UpdateLeagueTable', self.comp.kids[0], tournament.pools[0].league, 0, 0))
        self.comp.init.append((0, tournament.teams[0]))

    def _stage(self, name: str, **settings) -> Obj:
        return self.comp.add(compdata.STAGE, f'S{len(self.comp.kids) + 1}', name, **settings)

    @staticmethod
    def _group(stage: Obj, size: int, name: str = ' ', **settings) -> Obj:
        g = stage.add(compdata.GROUP, f'G{len(stage.kids) + 1}', name, **settings)
        g.teams = size
        return g

    def _fill(self, group: Obj, pool: Pool) -> None:
        if pool.whole:
            self.comp.tasks.append(('start', 'FillFromLeague', group, pool.league, 0, 0))
        else:
            self.comp.tasks += [('start', 'FillWithTeam', group, i, t, 0) for i, t in enumerate(pool.teams, 1)]

    # ---- league
    def _league(self, phase: Phase) -> Obj:
        rules, n, year = self.plan.spec.get('league') or {}, phase.teams, self.plan.year
        self.comp.settings.append(('match_matchsituation', 'LEAGUE'))
        stage = self._stage('FCE_League_Stage', info_prize_money=1000000, info_prize_money_drop=15)
        group = self._group(stage, n, num_games=phase.legs, info_slot_champ=1, info_color_slot_champ=1)
        for key, count, league in (('promo', rules.get('promoted'), rules.get('promotion')),
                                   ('releg', rules.get('relegated'), rules.get('relegation'))):
            count = min(int(count or 0), (n - 1) // 2)
            places = range(1, count + 1) if key == 'promo' else range(n - count + 1, n + 1)
            group.settings += [(f'info_{k}{key}', i) for k in ('slot_', 'color_slot_') for i in places]
            if count and league:
                self.comp.settings.append((f'info_league_{key}', league))
        pools = self.plan.pools
        self._fill(group, pools[0] if len(pools) == 1 else Pool(self.plan.teams))
        rounds = [round_slots(d, n // 2, self.spread) for d in phase.days]
        stage.schedule = [(d, r, g, g, h) for r, slots in enumerate(rounds, 1) for d, h, g in slots]
        if not rules.get('table', True):
            return group  # the game draws the fixtures
        stage.settings.append(('schedule_year_real', year))
        teams = list(self.plan.teams)
        random.Random(self.plan.spec.get('seed') or self.plan.id).shuffle(teams)
        lines = ['Date,Local Time,Home ID,Away ID']
        for slots, games in zip(rounds, round_robin(teams, phase.legs), strict=True):
            when = [(d, h) for d, h, g in slots for _ in range(g)]
            lines += [f'{to_date(d, year):%Y%m%d},{h},{a},{b}' for (d, h), (a, b) in zip(when, games, strict=True)]
        self.files[f'schedules/c{self.plan.id}_s1_{year}.txt'] = '\r\n'.join(lines).encode()
        return group

    # ---- groups and knockout
    def _stages(self, phases: list[Phase]) -> Obj:
        """Returns the group whose leader is the champion."""
        entries: list[Place] = []  # who plays the next phase
        waiting: list[Place] = []  # who enters in the round after it
        losers: list[Place] = []   # of the semifinals (or the runners-up of the two groups before a final)
        origin: list[tuple[int, int]] = []  # where each one of `entries` was in the group phase before
        pools: list[list[Place]] = []
        last, round_no = None, 0
        if phases[0].kind == 'knockout':
            setup = self._stage('FCE_Setup_Stage', match_stagetype='SETUP')
            for pool in self.plan.pools:
                g = self._group(setup, len(pool.teams))
                self._fill(g, pool)
                pools.append([(g, i) for i in range(1, len(pool.teams) + 1)])
            if not any(p.enter for p in phases):  # the lowest leagues play the first round, as many teams as it takes
                while len(entries) < phases[0].teams:
                    entries = pools.pop() + entries
                waiting = [e for p in pools for e in p]
        for k, phase in enumerate(phases):
            following = phases[k + 1] if k + 1 < len(phases) else None
            if phase.kind == 'groups':
                stage = self._groups(phase, entries, origin, final=following is None)
                last = stage.kids[0]
                origin = [(g, i) for i in range(1, phase.qualify + 1) for g in range(len(phase.sizes))]
                entries = [(stage.kids[g], i) for g, i in origin]
                losers = [(g, 2) for g in stage.kids]
                if following is not None and following.kind == 'knockout':
                    entries = [entries[i] for i in bracket_order(origin, following.teams)]
            elif phase.kind == 'third':
                stage = self._stage('FCE_Third_Place', match_stagetype='KO1LEG', match_matchsituation='THIRDPLACE')
                self._match(stage, losers, 1)
                stage.schedule = self._schedule(phase, 1)
            else:
                round_no += 1
                entries = entries + [e for i in phase.enter for e in pools[i]]
                name, situation, money = ROUND_NAMES.get(phase.teams, ('', '', 0))
                if phase.early or not name:
                    name, situation, money = f'FCE_Round_{min(round_no, LAST_ROUND_NAME)}', 'ROUNDX', 25000 * round_no
                if phase.draw and phase.teams > 2:
                    entries = self._draw(f'{name}_Draw', entries)
                stage = self._stage(name, match_stagetype='KO2LEGS' if phase.legs == 2 else 'KO1LEG',
                                    match_matchsituation=situation, info_prize_money=money, info_prize_money_drop=100)
                if phase.draw:
                    stage.settings += [('advance_randomdraw', 1)] * (phase.teams == 2) + [('advance_random_draw_event', 1)]
                games = [self._match(stage, entries[i:i + 2], phase.legs) for i in range(0, phase.teams, 2)]
                stage.schedule = self._schedule(phase, len(games))
                winners, losers = [(g, 1) for g in games], [(g, 2) for g in games]
                free, waiting = waiting + entries[phase.teams:], []
                entries = free + winners if phase.draw else interleave(free, winners)
                last = games[0]
                if following is None:
                    last.settings.append(('info_slot_champ', 1))
        return last

    def _match(self, stage: Obj, places: list[Place], legs: int) -> Obj:
        g = self._group(stage, 2, num_games=legs)
        self._lead(places, g)
        return g

    @staticmethod
    def _lead(places: list[Place], to: Obj) -> None:
        for j, (o, i) in enumerate(places, 1):
            o.advance.append((i, to, j))

    def _draw(self, name: str, entries: list[Place]) -> list[Place]:
        """A stage with no games that mixes the teams."""
        g = self._group(self._stage(name, match_stagetype='SETUP', advance_randomdraw=1), len(entries))
        self._lead(entries, g)
        return [(g, j) for j in range(1, len(entries) + 1)]

    @staticmethod
    def _schedule(phase: Phase, games: int) -> list[tuple]:
        return [(d, r, n, n, h) for r, day in enumerate(phase.days, 1) for d, h, n in round_slots(day, games)]

    def _pots(self, sizes: list[int], teams: list[int]) -> list[Obj]:
        """One pot per place of a group, in the order of the teams (the first pot = the first ones of the list); the game
        draws the group of each team."""
        stage, at, out = self._stage('FCE_Group_Stage_Pots', match_stagetype='SETUP'), 0, []
        for place in range(1, max(sizes) + 1):
            g = self._group(stage, sum(s >= place for s in sizes))
            self._fill(g, Pool(teams[at:at + g.teams]))
            at += g.teams
            out.append(g)
        return out

    def _groups(self, phase: Phase, entries: list[Place], origin: list[tuple[int, int]], final: bool) -> Obj:
        sizes, teams = phase.sizes, self.plan.teams
        pots = self._pots(sizes, teams) if phase.draw else []
        name = 'FCE_Championship_Group' if final else 'FCE_Stage_2' if entries else 'FCE_Group_Stage'
        stage = self._stage(name, match_stagetype='LEAGUE',
                            match_matchsituation='GROUP', info_prize_money=1000000, info_prize_money_drop=100)
        dealt = deal_places(sizes, origin) if entries else []
        at = 0
        for k, size in enumerate(sizes):
            g = self._group(stage, size, f'FCE_Group_{"ABCDEFGHIJKL"[k]}' if len(sizes) > 1 else ' ',
                            num_games=phase.legs)
            g.settings += [('info_slot_champ', 1), ('info_color_slot_champ', 1)] if final else [
                ('info_color_slot_adv_group', i) for i in range(1, phase.qualify + 1)]
            days = phase.days[:group_rounds(size, phase.legs)]
            g.schedule = [(d, r, size // 2, size // 2, NIGHT[k % 2][0]) for r, d in enumerate(days, 1)]
            if entries:
                self._lead([entries[i] for i in dealt[k]], g)
            elif pots:
                for place, pot in enumerate(pots[:size], 1):
                    pot.advance.append((0, g, place))
            else:
                self._fill(g, Pool(teams[at:at + size]))
                at += size
        return stage


# ---- every tournament of the patch ------------------------------------------------------------------------------------

def original_id(comp: Obj) -> int | None:
    """The number of a tournament of the game (its code is C + number)."""
    return int(comp.code[1:]) if re.fullmatch(r'C\d+', comp.code) else None


def country_node(root: Obj, nation: int) -> Obj:
    """The country's line; a country without one gets it under SPECIAL_CONFEDERATION."""
    nodes = [o for o in root.walk() if o.kind == compdata.COUNTRY]
    for o in nodes:
        if str(o.setting('nation_id')) == str(nation):
            return o
    confederations = [o for o in root.walk() if o.kind == compdata.CONFEDERATION]
    parent = next((o for o in confederations if o.code == SPECIAL_CONFEDERATION), confederations[-1])
    node = parent.add(compdata.COUNTRY, f'N{nation:03d}', f'NationName_{nation}', nation_id=nation)
    node.settings.append(('rule_suspension', node))
    node.weather = list(next((o.weather for o in root.walk() if o.weather), []))
    return node


def hide_originals(root: Obj, mode: str, hidden: set[int], shown_leagues: set[int]) -> list[Obj]:
    """Takes the game's club tournaments out of the files: the ones the user hid, and the mode's (config 'originals')."""
    return compdata.remove(root, {id(comp) for comp, _ in compdata.competitions(root) if compdata.for_clubs(comp) and (
        mode == 'all' or original_id(comp) in hidden
        or mode == 'auto' and compdata.leagues_of(comp) - shown_leagues)})


def changes(project) -> bool:
    """Whether the project changes anything in the tournaments."""
    return bool(project.created(KIND) or project.hidden_in_game(KIND) or config(project)['originals'] == 'all')


def make(rows: dict, project, leagues: dict[int, League], teams: set[int], international: int | None = None) -> dict:
    """The competition files with the project's tournaments: {'files': {name in compdata: bytes}, 'written': [ids],
    'skipped': [{'id', 'code', 'detail'}], 'hidden': how many of the game's left, 'competitions', 'settings': totals}."""
    options = config(project)
    own, hidden = project.created(KIND), project.hidden_in_game(KIND)
    listed = {c for x in leagues.values() for c in x.countries}
    plans, skipped = [], []
    for oid in own:
        spec = project.fields(KIND, oid)
        country = spec.get('country') or international
        try:
            if country not in listed:  # the game only lists countries with a league
                raise TournamentError('country_not_listed', str(country))
            plans.append((country, plan(oid, spec, leagues, teams, options['year'])))
        except TournamentError as e:
            skipped.append({'id': oid, 'code': e.code, 'detail': e.detail})
    root = compdata.load(rows)
    mode = options['originals'] if plans or options['originals'] == 'all' else 'keep'
    removed = hide_originals(root, mode, hidden, set(leagues))
    made, files = [], {}
    room = compdata.MAX_COMPETITIONS - len(compdata.competitions(root))
    for country, p in plans:
        if len(made) >= room:
            skipped.append({'id': p.id, 'code': 'too_many_tournaments', 'detail': str(compdata.MAX_COMPETITIONS)})
            continue
        writer = Writer(country_node(root, country), p)
        files.update(writer.files)
        made.append(writer.comp)
    compdata.check(root, made)
    tables = compdata.dump(root)
    if made or removed:
        files.update({f'{name}.txt': compdata.pack(lines) for name, lines in tables.items()})
    return {'files': files, 'written': [original_id(c) for c in made], 'skipped': skipped, 'hidden': len(removed),
            'competitions': len(tables['compids']), 'settings': len(tables['settings'])}


def with_year(ini: bytes, year: int) -> bytes:
    """cmsettings.ini with the calendar's first year."""
    out, n = re.subn(rb'(?m)^(\s*CALSTART_YEAR\s*=\s*)\d+', rb'\g<1>%d' % year, ini)
    if n != 1:
        raise ValueError('CALSTART_YEAR not found')
    return out


# ---- international tournaments ----------------------------------------------------------------------------------------

class WithInternational:
    """A view of the project with one more country, where the tournaments of no country are, and its league: empty, it
    only makes the game list the country."""

    def __init__(self, project, country: int, league: int, names: dict):
        self._project = project
        self.international = country
        given = {k: v for k, v in (names or {}).items() if v}
        full = given if given.get('*') else {**INTERNATIONAL_NAMES, **given}
        self._extra = {'country': (country, {'full': full}, {}),
                       'league': (league, {'full': full}, {'countryid': country, 'level': 1})}

    def __getattr__(self, name):
        return getattr(self._project, name)

    def visible(self) -> 'WithInternational':
        return self

    def _of(self, kind: str, oid: int):
        extra = self._extra.get(kind)
        return extra if extra and extra[0] == oid else None

    def created(self, kind: str) -> list[int]:
        extra = self._extra.get(kind)
        return self._project.created(kind) + ([extra[0]] if extra else [])

    def is_created(self, kind: str, oid: int) -> bool:
        return self._of(kind, oid) is not None or self._project.is_created(kind, oid)

    def names(self, kind: str, oid: int) -> dict:
        extra = self._of(kind, oid)
        return extra[1] if extra else self._project.names(kind, oid)

    def fields(self, kind: str, oid: int) -> dict:
        extra = self._of(kind, oid)
        return extra[2] if extra else self._project.fields(kind, oid)

    def all_names(self, kind: str) -> dict:
        extra = self._extra.get(kind)
        return {**self._project.all_names(kind), **({extra[0]: extra[1]} if extra else {})}

    def all_fields(self, kind: str) -> dict:
        extra = self._extra.get(kind)
        return {**self._project.all_fields(kind), **({extra[0]: extra[2]} if extra and extra[2] else {})}


def needs_international(project) -> bool:
    return any(not project.fields(KIND, oid).get('country') for oid in project.created(KIND))


def with_international(project, nations: set[int], leagues: set[int]):
    """The project with the international country (nations, leagues: the ids the game has); the project itself when the
    game has no room for it (its tournaments stay out: country_not_listed)."""
    nations, leagues = nations | set(project.created('country')), leagues | set(project.created('league'))
    country = next((i for i in range(FIRST_INTERNATIONAL_COUNTRY, fifa14.MAX_NATION_ID + 1) if i not in nations), None)
    league = next((i for i in range(LAST_INTERNATIONAL_LEAGUE, fifa14.FIRST_FREE_LEAGUE, -1) if i not in leagues), None)
    if country is None or league is None:
        return project
    return WithInternational(project, country, league, config(project).get('international_name') or {})
