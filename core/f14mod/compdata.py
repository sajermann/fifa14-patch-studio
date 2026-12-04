"""The game's competition files (data/compdata/*.txt of the football competition engine) as a tree that can be edited.

compobj.txt has one line per object (id = line number, kind, code, name, parent): the world (0), confederations (1),
countries (2), competitions (3), their stages (4) and the stages' groups (5). Every other file speaks of the objects
by id. Here each object holds what the files say about it and points at the others directly, so objects can leave or
enter the tree; writing gives every one its new id (checked in the game: it takes renumbered files).
"""
import collections

FOLDER = 'dlc/dlc_footballcompeng/dlc/footballcompeng/data/'
COMPDATA = FOLDER + 'compdata/'
SETTINGS = FOLDER + 'cmsettings.ini'  # CALSTART_YEAR: the year the calendar starts
TABLES = ('compobj', 'compids', 'settings', 'tasks', 'schedule', 'standings', 'advancement', 'initteams', 'weather')
WORLD, CONFEDERATION, COUNTRY, COMPETITION, STAGE, GROUP = range(6)
MAX_COMPETITIONS = 100  # the game's engine has room for this many

# settings whose value is an object id (0 = none)
ID_SETTINGS = {'advance_standingskeep', 'advance_standingsrank', 'rule_suspension', 'schedule_forcecomp',
               'schedule_use_dates_comp', 'standings_checkrank', 'advance_maxteamsstageref', 'advance_pointskeep',
               'advance_teamcompdependency'}
# which arguments of a task are object ids (the others: only the first one)
TASK_ID_ARGS = {'FillFromCompTable': (0, 1), 'FillFromCompTableBackup': (0, 1, 2), 'UpdateTable': (0, 1),
                'FillFromCompTableBackupLeague': (0, 1)}
FILL_FROM_LEAGUE = {'FillFromLeague': 1, 'FillFromLeagueInOrder': 1, 'FillFromLeagueMaxFromCountry': 1,
                    'FillFromCompTableBackupLeague': 2}  # task -> the argument with the league


class CompDataError(ValueError):
    """The competition files do not hold together."""


class Obj:
    """One line of compobj.txt with everything the other files say about it."""

    def __init__(self, kind: int, code: str, name: str = ' '):
        self.kind, self.code, self.name = kind, code, name
        self.kids: list[Obj] = []
        self.settings: list[tuple] = []  # (key, value or Obj)
        self.teams = 0                   # rows of standings.txt
        self.schedule: list[tuple] = []  # (day, round, games, games, hour)
        self.tasks: list[tuple] = []     # (when, name, Obj or value, ...)
        self.advance: list[tuple] = []   # (position, group Obj, position there); position 0 = drawn
        self.init: list[tuple] = []
        self.weather: list[tuple] = []
        self.id = -1

    def add(self, kind: int, code: str, name: str = ' ', **settings) -> 'Obj':
        kid = Obj(kind, code, name)
        kid.settings = list(settings.items())
        self.kids.append(kid)
        return kid

    def walk(self):
        yield self
        for k in self.kids:
            yield from k.walk()

    def setting(self, key: str):
        return next((v for k, v in self.settings if k == key), None)


def read(files) -> dict[str, list[list[str]]] | None:
    """The rows of each file, or None when the game folder does not have them."""
    out = {}
    for name in TABLES:
        raw = files.read(f'{COMPDATA}{name}.txt')
        if raw is None:
            return None
        out[name] = [line.split(',') for line in raw.decode('latin1').splitlines() if line.strip()]
    return out


def load(rows: dict[str, list[list[str]]]) -> Obj:
    """The files as a tree (its root)."""
    objects = [Obj(int(p[1]), p[2], p[3]) for p in rows['compobj']]
    for i, (p, o) in enumerate(zip(rows['compobj'], objects)):
        if int(p[0]) != i:
            raise CompDataError(f'object {p[0]} out of order')
        if p[4] != '-1':
            objects[int(p[4])].kids.append(o)
    for p in rows['settings']:
        ref = p[1] in ID_SETTINGS and p[2] != '0'
        objects[int(p[0])].settings.append((p[1], objects[int(p[2])] if ref else p[2]))
    for p in rows['standings']:
        objects[int(p[0])].teams += 1
    for p in rows['tasks']:
        refs = TASK_ID_ARGS.get(p[2], (0,))
        objects[int(p[0])].tasks.append((p[1], p[2], *(objects[int(a)] if i in refs else a
                                                       for i, a in enumerate(p[3:]))))
    for a, i, b, j in rows['advancement']:
        objects[int(a)].advance.append((i, objects[int(b)], j))
    for name, attr in (('schedule', 'schedule'), ('initteams', 'init'), ('weather', 'weather')):
        for p in rows[name]:
            getattr(objects[int(p[0])], attr).append(tuple(p[1:]))
    return objects[0]


def dump(root: Obj) -> dict[str, list[str]]:
    """The lines of each file; a reference to an object out of the tree is an error."""
    order = list(root.walk())
    for i, o in enumerate(order):
        o.id = i
    alive = {id(o) for o in order}

    def text(v) -> str:
        if not isinstance(v, Obj):
            return str(v)
        if id(v) not in alive:
            raise CompDataError(f'reference to {v.code} {v.name}, which is out')
        return str(v.id)

    parent = {id(k): o.id for o in order for k in o.kids}
    out: dict[str, list[str]] = {name: [] for name in TABLES}
    for o in order:
        out['compobj'].append(f'{o.id},{o.kind},{o.code},{o.name},{parent.get(id(o), -1)}')
        if o.kind == COMPETITION:
            out['compids'].append(str(o.id))
        out['standings'] += [f'{o.id},{i}' for i in range(o.teams)]
        for name, items in (('settings', o.settings), ('schedule', o.schedule), ('tasks', o.tasks),
                            ('advancement', o.advance), ('initteams', o.init), ('weather', o.weather)):
            out[name] += [','.join([str(o.id), *map(text, item)]) for item in items]
    return out


def pack(lines: list[str]) -> bytes:
    """The game's files end every line with CRLF."""
    return ''.join(line + '\r\n' for line in lines).encode('latin1')


def competitions(root: Obj) -> list[tuple[Obj, Obj]]:
    """(competition, its parent) of the whole tree."""
    return [(k, o) for o in root.walk() for k in o.kids if k.kind == COMPETITION]


def for_clubs(comp: Obj) -> bool:
    """False for the national teams' competitions and the friendlies (not in the Tournament Mode's list)."""
    return not str(comp.setting('comp_type') or '').startswith(('INTER', 'FRIENDLY'))


def leagues_of(comp: Obj) -> set[int]:
    """The leagues whose teams the competition takes by itself."""
    return {int(t[2 + FILL_FROM_LEAGUE[t[1]]]) for o in comp.walk() for t in o.tasks if t[1] in FILL_FROM_LEAGUE}


def remove(root: Obj, out: set[int]) -> list[Obj]:
    """Takes competitions (id() of each) out of the tree, with the ones that take their teams from them (a super cup, a
    play-off) and the countries left with none; everything removed is returned."""
    comps = competitions(root)
    owner = {id(o): c for c, _ in comps for o in c.walk()}
    gone = set(out)
    while True:
        more = {id(c) for c, _ in comps if id(c) not in gone and any(
            isinstance(a, Obj) and id(owner.get(id(a))) in gone
            for o in c.walk() for t in o.tasks if t[0] == 'start' for a in t[2:])}
        if not more:
            break
        gone |= more
    removed = [c for c, _ in comps if id(c) in gone]
    emptied = {id(p) for c, p in comps if id(c) in gone and p.kind == COUNTRY} - {
        id(p) for c, p in comps if id(c) not in gone}
    dead = {id(o) for c in removed for o in c.walk()} | emptied
    for o in root.walk():
        o.kids = [k for k in o.kids if id(k) not in dead]
    for o in root.walk():  # what the others still say about them
        o.settings = [s for s in o.settings if id(s[1]) not in dead]
        o.tasks = [t for t in o.tasks if not any(id(a) in dead for a in t[2:])]
        o.advance = [a for a in o.advance if id(a[1]) not in dead]
    return removed


def check(root: Obj, comps: list[Obj]) -> None:
    """Raises CompDataError when something could make the game close: more competitions than it takes, two with one
    code, or (in `comps`, the ones the Studio wrote) a place filled twice or never, or stages out of order."""
    codes = [c.code for c, _ in competitions(root)]
    if len(codes) > MAX_COMPETITIONS:
        raise CompDataError(f'{len(codes)} competitions')
    double = [c for c, n in collections.Counter(codes).items() if n > 1]
    if double:
        raise CompDataError(f'code used twice: {double}')
    for comp in comps:
        groups = [g for s in comp.kids for g in s.kids]
        filled = collections.Counter()
        for g in groups:
            for i, to, j in g.advance:
                if not (0 <= int(i) <= g.teams and 1 <= int(j) <= to.teams):
                    raise CompDataError(f'{comp.code}: place {i} -> {j}')
                filled[id(to), int(j)] += 1
        by_task = {id(t[2]) for t in comp.tasks if t[1].startswith('Fill')}
        for g in groups:
            fed = [filled[id(g), j] for j in range(1, g.teams + 1)]
            if fed != [0 if id(g) in by_task else 1] * g.teams:
                raise CompDataError(f'{comp.code}: places of {g.code} {g.name}: {fed}')
        before = -1
        for s in comp.kids:
            days = [int(r[0]) for x in (s, *s.kids) for r in x.schedule]
            if days:
                if min(days) <= before:
                    raise CompDataError(f'{comp.code}: {s.name} starts before the stage before it ends')
                before = max(days)
