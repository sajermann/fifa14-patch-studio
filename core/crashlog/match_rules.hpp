// More substitutions and a bigger bench for the game's matches. Included by one source file inside a namespace of its own,
// after <windows.h>, <cstdint>, <cstdlib>, <cstring> and <initializer_list>; that file defines, before including it:
//   void note(const char *format, ...);               a line of the log
//   void rules_for(bool kick_off, Rules &rules);      what the match being set up gets (zeros = the game's own)
// and calls install_rules() from a thread.
//
// The game's code is never changed: its protection then refuses to start it (error 6005). Only slots of its tables, which
// are data, are replaced. Another DLL may replace the same slots: each keeps what it found there and calls it, so both
// work whichever comes first.
//
// Bench: Kick Off copies its options to the match setup (action 0x6f) and marks 7 players of each team sheet; tournaments and
// Career copy the competition's rule. The match itself starts from another copy of the teams, filled by action 0x28 in
// Kick Off; every mode then goes through MatchService::Match, whose preparation reads it. The bench is written in all of
// them. The match keeps 23 players per team, so 12 on the bench is the limit. Matches without a bench are left alone.
//
// Player models: 28 in all, 22 for the starters (2-23) and 3 spare ones per team (24-29). A player who left keeps his until the
// end of the match, so the 4th substitute of a team would be invisible; the list of who left has 6 places for both teams
// and the game does not check it. Before the game handles a substitution, the model of who left first is given back when
// models or places would be missing. 3 + 3 at the same moment is exactly 28, so each team starts with 3 substitutions and
// gets the others as those are made: 3/3, then 2/2, and one more in extra time. A restarted match starts over.
struct Rules { int bench, subs; bool extra; };
void note(const char *format, ...);
void rules_for(bool kick_off, Rules &rules);

constexpr DWORD rules_base = 0x400000;
BYTE *game;
BYTE *address(DWORD va) { return game + (va - rules_base); }
template<class Function>
Function original(DWORD va) { return reinterpret_cast<Function>(address(va)); }

struct Slot { DWORD at, function; void *next; }; // next: what was there before, the game's own or another DLL's
Slot kick_off_slot{0x3c78ccc, 0xa3cdb0};
Slot state_slot{0x3c78cdc, 0xa10c00}; // the mode's new state: action 0x28 calls it at its end, with the match's data ready
Slot prepare_slot{0x3cff2d4, 0x1032770};
Slot tournament_slot{0x3c78e6c, 0xa3de10};
Slot career_slot{0x3c7866c, 0xa3bcb0};
Slot models_slot{0x3c9e0e8, 0xce0a90};
Slot ball_out_slot{0x3c4b9c4, 0x7b04a0};  // Gameplay::BallOOP
Slot kickoff_slot{0x3c4b9cc, 0x7b04f0};   // Gameplay::Kickoff
Slot new_match_slot{0x3c4ba94, 0x7c0c30}; // Gameplay::PrepareNewGame: fills the team manager

constexpr DWORD start_action = 0x28, match_entity = 0x26a40;
constexpr DWORD team_stride = 0x240, team_position = 0xdc, team_subs = 0x210, team_limit = 0x214, team_squad = 0x220;
constexpr DWORD squad_player = 0x624, service_data = 0x14;
constexpr DWORD player_id = 0x3a8, player_injury = 0x3dc;
constexpr int most_players = 42;
constexpr DWORD options_action = 0x6f, sheets_action = 0x70, screen_action = 0x45, setup_question = 6;
constexpr DWORD prematch_screen = 73, match_screen = 12;
constexpr DWORD setup_bench = 0xb34, setup_subs = 0xb38;
constexpr DWORD side_stride = 0x3fc, side_players = 0x0, side_bench = 0xc, side_subs = 0x3d0, side_position = 0x118, side_team = 0x1c, side_ids = 0x28;
constexpr int max_bench = 12;

BYTE *bench_setup()
{
    void *root = original<void *(__cdecl *)()>(0x97dd10)();
    return root ? original<BYTE *(__thiscall *)(void *)>(0x9828d0)(root) : nullptr;
}

int &field(BYTE *setup, DWORD offset) { return *reinterpret_cast<int *>(setup + offset); }

int want_bench, want_subs;
constexpr int subs_at_once = 3;
int subs_later[2];                // each team's remaining ones, given as the first ones are made
int subs_total[2], bench_size[2]; // of this match, without the one of extra time
bool want_extra;                  // one more substitution in extra time
bool ours;                        // this match has these substitutions
bool kick_off_match;              // the last match started is Kick Off's, not a competition's

int all_subs(int bench) { return want_subs < bench ? want_subs : bench; }
int first_subs(int bench) { return all_subs(bench) < subs_at_once ? all_subs(bench) : subs_at_once; }

void read_wanted(bool kick_off)
{
    Rules rules{};
    rules_for(kick_off, rules);
    want_bench = rules.bench > max_bench ? max_bench : rules.bench;
    want_subs = rules.subs > max_bench ? max_bench : rules.subs;
    want_extra = rules.extra;
}

void put_wanted()
{
    BYTE *setup = bench_setup();
    if (!setup) return;
    const int bench = want_bench, subs = want_subs;
    __try {
        if (bench > 0) field(setup, setup_bench) = bench;
        if (subs > 0) field(setup, setup_subs) = subs;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("rules: setup not writable");
    }
}

// What the game's own 0x9a9490 does on action 0x75, for as many players as each team has.
void put_sheets(BYTE *setup)
{
    if (!setup) return;
    const int want = want_bench, subs = want_subs;
    __try {
        for (int side = 0; side < 2; ++side) {
            BYTE *sheet = setup + side * side_stride;
            const int players = field(sheet, side_players);
            if (players <= 11 || players > 60) continue;
            if (want > 0) {
                const int bench = want < players - 11 ? want : players - 11;
                field(sheet, side_bench) = bench;
                for (int i = 11; i < players; ++i) field(sheet, side_position + i * 4) = i < 11 + bench ? 28 : 29;
            }
            const int bench = field(sheet, side_bench);
            if (subs > 0) field(sheet, side_subs) = first_subs(bench);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("sheets not writable");
    }
}

using BenchAction = DWORD (__thiscall *)(void *, DWORD, const DWORD *);
bool sheets_ours; // from the building of the sheets to the kick-off

bool kick_off(DWORD action, const DWORD *params)
{
    __try {
        return action == screen_action && params && params[0] == prematch_screen && params[1] == match_screen;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

// The game answers bench_setup() by asking this same handler (action 6): whatever arrives while this part runs
// must go straight to the game, or the question never ends.
bool probing;
bool starting; // inside action 0x28

void after_action(DWORD action)
{
    if (action == options_action) {
        put_wanted();
        sheets_ours = false; // a side is about to be built again
    }
    if (action == sheets_action) sheets_ours = true;
    if (sheets_ours) put_sheets(bench_setup());
}

void check_time(const char *when);
int suspended_count; // players out of the next match of a competition

DWORD __fastcall on_kick_off(void *self, void *, DWORD action, const DWORD *params)
{
    const auto next = reinterpret_cast<BenchAction>(kick_off_slot.next);
    if (probing || action == setup_question) return next(self, action, params);
    probing = true;
    read_wanted(true);
    suspended_count = 0;
    check_time(nullptr); // the pause menu's own actions come before its numbers
    if (sheets_ours) put_sheets(bench_setup());
    if (kick_off(action, params)) sheets_ours = false;
    probing = false;
    if (action == start_action) starting = kick_off_match = true;
    const DWORD result = next(self, action, params);
    if (action == start_action) starting = false;
    probing = true;
    read_wanted(true);
    after_action(action);
    probing = false;
    return result;
}

// The match's data, reached as the game's own 0xa2d020 does.
void put_match_data(BYTE *mode)
{
    __try {
        void *holder = *reinterpret_cast<void **>(mode + match_entity);
        if (!holder) return;
        void *entity = (*reinterpret_cast<void *(__thiscall ***)(void *)>(holder))[8](holder);
        // 0xa2ddf0 holds the write lock here. It is not recursive: taking it again would hang the game, so only check it.
        if (!original<bool (__thiscall *)(void *)>(0x12e7350)(entity)) {
            note("rules: match data not locked, left alone");
            return;
        }
        BYTE *teams = *original<BYTE **(__thiscall *)(void *, DWORD, DWORD)>(0x12e7280)(
            entity, *reinterpret_cast<DWORD *>(address(0x3d371dc)), *reinterpret_cast<DWORD *>(address(0x498c230)));
        for (int side = 0; side < 2; ++side) {
            BYTE *team = teams + side * team_stride;
            const int squad = (field(team, team_squad + 4) - field(team, team_squad)) / static_cast<int>(squad_player);
            if (squad <= 11 || squad > 60) continue;
            const int bench = want_bench < squad - 11 ? want_bench : squad - 11;
            if (bench > 0) {
                for (int i = 11; i < 42; ++i) field(team, team_position + i * 4) = i < 11 + bench ? 28 : 29;
                if (field(team, team_limit) < 11 + bench) field(team, team_limit) = 11 + bench;
            }
            if (want_subs > 0) field(team, team_subs) = first_subs(squad - 11);
            subs_total[side] = want_subs > 0 ? all_subs(squad - 11) : field(team, team_subs);
            bench_size[side] = bench > 0 ? bench : 7;
            subs_later[side] = want_subs > 0 ? subs_total[side] - first_subs(squad - 11) : 0;
        }
        ours = want_subs > 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("rules: match data not usable");
    }
}

DWORD __fastcall on_state(BYTE *self, void *, DWORD state)
{
    if (starting && state == 1) {
        const bool outer = probing;
        probing = true;
        put_match_data(self);
        probing = outer;
    }
    return reinterpret_cast<DWORD (__thiscall *)(void *, DWORD)>(state_slot.next)(self, state);
}

constexpr DWORD mode_setup = 0x260;
bool rules_ours; // from the competition's rules to the match

// The competition's own list of suspensions (SuspensionManager), read as 0xf23c30 "IsPlayerSuspendedForNextGame" does.
// Tournament (0xa3aa50) and career (0xa35460) keep the object that holds the managers in the mode itself.
constexpr DWORD mode_competition = 0x26a40, competition_managers = 4;
constexpr DWORD manager_fixture = 0x30, manager_suspensions = 0x64;
constexpr DWORD suspension_type = 0x3cdff28;
constexpr DWORD fixture_competition = 0xa0;
struct Suspension { DWORD type; int competition, player, team, used, yellows, reds, kind, matches; };
static_assert(sizeof(Suspension) == 0x24);
struct Suspended { int player, team; };
constexpr int most_suspended = 256;
Suspended suspended_list[most_suspended]; // for the next match; kept until the match starts, when the managers may be gone

BYTE *pointer(BYTE *from, DWORD offset) { return *reinterpret_cast<BYTE **>(from + offset); }
BYTE *manager_of(BYTE *managers, DWORD id)
{
    if (field(managers, id * 16) != static_cast<int>(id)) return nullptr;
    return pointer(pointer(managers, id * 16 + 0xc), 0);
}

bool is_suspended(int player, int team)
{
    for (int i = 0; i < suspended_count; ++i)
        if (suspended_list[i].player == player && suspended_list[i].team == team) return true;
    return false;
}

void read_suspended(BYTE *mode, const char *name)
{
    static int last_count = -2, last_competition = -2;
    int found = 0, competition = -1;
    Suspended now[most_suspended];
    __try {
        BYTE *managers = pointer(pointer(mode, mode_competition), competition_managers);
        BYTE *data = pointer(manager_of(managers, manager_suspensions), 0x10);
        auto *item = reinterpret_cast<Suspension *>(pointer(data, 4)), *end = reinterpret_cast<Suspension *>(pointer(data, 8));
        const DWORD type = static_cast<DWORD>(reinterpret_cast<uintptr_t>(address(suspension_type)));
        if (item >= end || end - item > 20000 || item->type != type) {
            if (last_count != -1) note("%s: the suspensions are not where expected", name);
            last_count = -1;
            return;
        }
        BYTE *fixture = pointer(manager_of(managers, manager_fixture), 0x2c);
        if (fixture) competition = field(fixture, fixture_competition);
        for (; item < end && found < most_suspended; ++item)
            if (item->type == type && item->used && item->matches > 0 && (competition == -1 || item->competition == competition))
                now[found++] = {item->player, item->team};
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        if (last_count != -1) note("%s: suspensions not usable", name);
        last_count = -1;
        return;
    }
    std::memcpy(suspended_list, now, found * sizeof now[0]);
    suspended_count = found;
    if (found == last_count && competition == last_competition) return;
    last_count = found, last_competition = competition;
    note("%s: %d suspended, competition %d", name, found, competition);
    for (int i = 0; i < found && i < 20; ++i) note("  player %d of team %d", now[i].player, now[i].team);
}

// The last player of a sheet in this position who can play, after place `from`; -1 = nobody.
int last_available(BYTE *sheet, int players, int position, int from)
{
    for (int i = players - 1; i > from; --i)
        if (field(sheet, side_position + i * 4) == position &&
            !is_suspended(field(sheet, side_ids + i * 4), field(sheet, side_team))) return i;
    return -1;
}

// A competition's sheet keeps the squad's own order: starters and bench may be anywhere in it. Only bench and reserves change. A
// suspended one trades places with the last reserve who can play, so that the bench has no gap. The lineup screen (0x9a9490)
// marks as bench the first ones after the starters again, up to the rule's number, suspended or not:
// they are taken out here, and a team without enough players keeps a shorter bench.
void grow_sheets(BYTE *setup)
{
    for (int side = 0; side < 2; ++side) {
        BYTE *sheet = setup + side * side_stride;
        const int players = field(sheet, side_players);
        if (players <= 11 || players > 60) continue;
        int marked = 0;
        for (int i = 0; i < players; ++i) marked += field(sheet, side_position + i * 4) == 28;
        if (marked < 1) continue; // not built yet
        for (int i = 0; i < players; ++i) {
            int &position = field(sheet, side_position + i * 4);
            const bool bench = position == 28;
            if (!bench && (position != 29 || marked >= want_bench)) continue;
            int &id = field(sheet, side_ids + i * 4);
            if (is_suspended(id, field(sheet, side_team))) {
                int other = last_available(sheet, players, 29, bench ? -1 : i);
                if (other < 0 && bench) other = last_available(sheet, players, 28, i);
                if (other < 0) {
                    if (bench) position = 29, --marked, note("side %d: player %d is suspended, nobody for the place", side, id);
                    continue;
                }
                const int out = id;
                id = field(sheet, side_ids + other * 4);
                field(sheet, side_ids + other * 4) = out;
                note("side %d: player %d is suspended, player %d takes the place", side, out, id);
            }
            if (!bench) position = 28, ++marked;
        }
        field(sheet, side_bench) = marked;
        if (want_subs > 0) field(sheet, side_subs) = first_subs(marked);
    }
}

void put_rules(BYTE *mode, const char *name, bool sheets)
{
    kick_off_match = false;
    read_wanted(false);
    __try {
        BYTE *setup = *reinterpret_cast<BYTE **>(mode + mode_setup);
        if (!setup) return;
        const int rule = field(setup, setup_bench);
        if (rule >= 1 && rule <= max_bench) {
            if (want_bench > rule) {
                note("%s: the competition's bench %d and substitutions %d", name, rule, field(setup, setup_subs));
                field(setup, setup_bench) = want_bench;
                if (want_subs > 0) field(setup, setup_subs) = first_subs(want_bench);
                rules_ours = true;
            }
        }
        if (rules_ours) read_suspended(mode, name);
        if (rules_ours && sheets) grow_sheets(setup);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("%s: setup not usable", name);
    }
}

DWORD __fastcall on_tournament(BYTE *self, void *, DWORD action, const DWORD *params)
{
    put_rules(self, "tournament", true);
    const DWORD result = reinterpret_cast<BenchAction>(tournament_slot.next)(self, action, params);
    put_rules(self, "tournament", true);
    return result;
}

DWORD __fastcall on_career(BYTE *self, void *, DWORD action, const DWORD *params)
{
    put_rules(self, "career", false);
    const DWORD result = reinterpret_cast<BenchAction>(career_slot.next)(self, action, params);
    put_rules(self, "career", false);
    return result;
}

// The squad in the match's own data. The game's player objects (0x1c8d490) are still empty at this point in a tournament.
int players_of(BYTE *team)
{
    BYTE *squad = *reinterpret_cast<BYTE **>(team + team_squad);
    const int count = squad ? (field(team, team_squad + 4) - field(team, team_squad)) / static_cast<int>(squad_player) : 0;
    return count < 0 || count > most_players ? 0 : count;
}

int marked_as_bench(BYTE *team)
{
    int marked = 0;
    for (int i = 0; i < most_players && i < field(team, team_limit); ++i) marked += field(team, team_position + i * 4) == 28;
    return marked;
}

// The starters may be anywhere in the squad's order. The game's own bench stays, without the
// suspended; the next players of the squad join it, except the injured and the suspended.
void grow_bench(BYTE *team, int players, int marked)
{
    BYTE *squad = *reinterpret_cast<BYTE **>(team + team_squad);
    for (int i = 0; i < players && i < field(team, team_limit); ++i) {
        int &position = field(team, team_position + i * 4);
        const int id = field(squad, i * squad_player + player_id);
        if (position != 28 || !is_suspended(id, field(team, 8))) continue;
        position = 29, --marked;
        note("match: player %d is suspended, off the bench", id);
    }
    for (int i = 0; i < players && marked < want_bench; ++i) {
        int &position = field(team, team_position + i * 4);
        if (i < field(team, team_limit) && position != 29) continue;
        if (field(squad, i * squad_player + player_injury) != 0) {
            position = 29;
            continue;
        }
        if (is_suspended(field(squad, i * squad_player + player_id), field(team, 8))) {
            position = 29;
            note("match: player %d is suspended", field(squad, i * squad_player + player_id));
            continue;
        }
        position = 28;
        ++marked;
        for (int j = field(team, team_limit); j < i; ++j) field(team, team_position + j * 4) = 29;
        if (field(team, team_limit) <= i) field(team, team_limit) = i + 1;
    }
}

void prepare_teams(BYTE *service)
{
    read_wanted(kick_off_match);
    ours = rules_ours = false;
    void *entity = *reinterpret_cast<void **>(service + service_data);
    if (!entity) {
        note("rules: no match data");
        return;
    }
    original<void (__thiscall *)(void *)>(0x12e7320)(entity); // as the preparation itself does first
    __try {
        BYTE *teams = *original<BYTE **(__thiscall *)(void *, DWORD, DWORD)>(0x12e7280)(
            entity, *reinterpret_cast<DWORD *>(address(0x3d371dc)), *reinterpret_cast<DWORD *>(address(0x498c230)));
        int players[2], marked[2];
        for (int side = 0; side < 2; ++side) {
            BYTE *team = teams + side * team_stride;
            players[side] = players_of(team);
            marked[side] = marked_as_bench(team);
        }
        const bool normal = players[0] > 11 && players[1] > 11 && marked[0] > 0 && marked[1] > 0;
        for (int side = 0; side < 2 && normal; ++side) {
            BYTE *team = teams + side * team_stride;
            grow_bench(team, players[side], marked[side]);
            bench_size[side] = marked_as_bench(team);
            if (want_subs > 0) field(team, team_subs) = first_subs(bench_size[side]);
            subs_total[side] = want_subs > 0 ? all_subs(bench_size[side]) : field(team, team_subs);
            subs_later[side] = subs_total[side] - field(team, team_subs);
            note("match: team %d, bench %d (the game's %d), substitutions %d and %d later", field(team, 8), bench_size[side],
                 marked[side], field(team, team_subs), subs_later[side]);
        }
        ours = normal && want_subs > 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("rules: match data not usable");
    }
    suspended_count = 0;
    original<void (__thiscall *)(void *)>(0x12e7340)(entity);
}

DWORD __fastcall on_prepare(BYTE *self, void *)
{
    prepare_teams(self);
    return reinterpret_cast<DWORD (__thiscall *)(void *)>(prepare_slot.next)(self);
}

constexpr DWORD model_ids = 0x4a60620; // player id and team side of each model
constexpr int first_model = 2, first_spare = 24, models = 30;
constexpr DWORD left_count = 0x114, left_list = 0x3d8, left_stride = 0xc, spare_free = 0x428; // in the models' store
constexpr int left_places = 6;
constexpr DWORD list_stride = 0x14c, list_ids = 0x1c, list_changed = 0x104, list_count = 0x13c, list_is_change = 0x298;

struct Models {
    int id[models], side[models];
    bool spare[models];
};

// What the game's 0xccd0f0 will do for everybody on the pitch: how many would get no model.
int without_model(Models state, BYTE *list)
{
    int missing = 0;
    for (int side = 0; side < 2; ++side) {
        BYTE *team = list + side * list_stride;
        for (int i = 0; i < 11 && i < field(team, list_count); ++i) {
            const int id = field(team, list_ids + i * 4);
            if (id < 0) continue;
            int found = -1;
            for (int m = first_model; m < models && found < 0; ++m)
                if (state.id[m] == id && state.side[m] == side) found = m;
            for (int m = first_model; m < models && found < 0; ++m)
                if (state.id[m] == -1) found = m;
            const int own = first_spare + side * 3;
            for (int m = own + 2; m >= own && found < 0; --m)
                if (state.spare[m]) found = m;
            if (found < 0) {
                ++missing;
                continue;
            }
            state.id[found] = id;
            state.side[found] = side;
            state.spare[found] = false;
        }
    }
    return missing;
}

bool on_pitch(BYTE *list, int id, int side)
{
    BYTE *team = list + side * list_stride;
    for (int i = 0; i < 11 && i < field(team, list_count); ++i)
        if (field(team, list_ids + i * 4) == id) return true;
    return false;
}

int count_changes(BYTE *list, int side)
{
    int changes = 0;
    for (int i = 0; i < 11 && i < field(list + side * list_stride, list_count); ++i)
        changes += list[side * list_stride + list_changed + i] != 0;
    return changes;
}

// The last change of a team is made without its scene: who comes in is loaded as anybody on the pitch, who leaves is not
// kept. The game pairs the first half of the marked players (in) with the second half (out), so the last of each go.
int forget_last_change(BYTE *list, int side)
{
    BYTE *team = list + side * list_stride;
    int in = -1, out = -1;
    for (int i = 0; i < field(team, list_count) && i < 0x38; ++i)
        if (team[list_changed + i]) (i < 11 ? in : out) = i;
    if (in < 0 || out < 0) return -1;
    team[list_changed + in] = team[list_changed + out] = 0;
    return field(team, list_ids + out * 4);
}

void free_models(BYTE *store, BYTE *list)
{
    if (!list[list_is_change]) return;
    int *table = reinterpret_cast<int *>(address(model_ids));
    Models state{};
    for (int m = 0; m < models; ++m) {
        state.id[m] = table[m * 2];
        state.side[m] = table[m * 2 + 1];
        state.spare[m] = m >= first_spare && store[spare_free + m - first_spare];
    }
    int changes = count_changes(list, 0) + count_changes(list, 1);
    int &left = field(store, left_count);
    if (left < 0 || left > left_places) {
        note("models: unexpected list of %d, left alone", left);
        return;
    }
    while (left > 0 && (left + changes > left_places || without_model(state, list) > 0)) {
        const int id = field(store, left_list), side = field(store, left_list + 4); // who left first
        std::memmove(store + left_list, store + left_list + left_stride, (left_places - 1) * left_stride);
        --left;
        if (on_pitch(list, id, side)) continue;
        for (int m = first_model; m < models; ++m)
            if (state.id[m] == id && state.side[m] == side) {
                state.id[m] = state.side[m] = table[m * 2] = table[m * 2 + 1] = -1;
                if (m >= first_spare) state.spare[m] = false, store[spare_free + m - first_spare] = 0;
            }
    }
    // Several at once: the other team's unused spares.
    for (int m = first_spare; m < models && without_model(state, list) > 0; ++m) {
        if (!state.spare[m] || on_pitch(list, state.id[m], state.side[m])) continue;
        Models tried = state;
        tried.id[m] = tried.side[m] = -1;
        tried.spare[m] = false;
        if (without_model(tried, list) >= without_model(state, list)) continue;
        state = tried;
        table[m * 2] = table[m * 2 + 1] = -1;
        store[spare_free + m - first_spare] = 0;
    }
    // Still too many at the same moment: everybody on the pitch is shown, some of those leaving are not.
    while (changes > 0 && (left + changes > left_places || without_model(state, list) > 0)) {
        const int side = count_changes(list, 0) >= count_changes(list, 1) ? 0 : 1;
        const int id = forget_last_change(list, side);
        if (id < 0) break;
        --changes;
        for (int m = first_model; m < models; ++m)
            if (state.id[m] == id && state.side[m] == side) {
                state.id[m] = state.side[m] = table[m * 2] = table[m * 2 + 1] = -1;
                if (m >= first_spare) state.spare[m] = false, store[spare_free + m - first_spare] = 0;
            }
        note("models: player %d side %d leaves without a scene", id, side);
    }
}

// The match's team manager. Each team has two sheets, the one of the match and the one with what was already asked for:
// substitutions still allowed (what the game checks) and the maximum (only shown).
constexpr DWORD manager_pointer = 0x49fda40, manager_subs = 0x7c50, manager_subs_asked = 0x8448;
constexpr DWORD manager_max = 0x7894, manager_max_asked = 0x808c, manager_pending = 0x5d4;
constexpr DWORD match_clock = 0x49f3148, match_period = 0x49f3a5c; // period: 0 and 1, 2 and 3 in extra time, 4 shoot-out

BYTE *team_manager() { return *reinterpret_cast<BYTE **>(address(manager_pointer)); }

// `made`: how many were just made, 0 = none (extra time). What was asked for and not made yet still takes its place.
void give_subs(BYTE *manager, int side, int made)
{
    int &allowed = field(manager, manager_subs + side * side_stride);
    int &asked = field(manager, manager_subs_asked + side * side_stride);
    const int pending = made > 0 ? 0 : field(manager, manager_pending + side * 4);
    if (allowed < 0 || allowed > max_bench || asked < 0 || asked > max_bench || pending < 0 || pending > max_bench) {
        note("subs: side %d unexpected, allowed %d (%d) pending %d", side, allowed, asked, pending);
        return;
    }
    int more = subs_at_once - asked - pending;
    if (made > 0 && more > made) more = made;
    if (more > subs_later[side]) more = subs_later[side];
    if (more < 0) more = 0;
    note("subs: side %d made %d, allowed %d (%d) pending %d, giving %d", side, made, allowed, asked, pending, more);
    allowed += more;
    asked += more;
    subs_later[side] -= more;
    if (asked + pending <= 0) return; // all made: 0 of the last maximum
    field(manager, manager_max + side * side_stride) = field(manager, manager_max_asked + side * side_stride) =
        asked + pending;
}

volatile LONG extra_given;
bool normal_time_seen; // the period of the match before stays until the new one starts
int last_seconds;

void start_over(const char *why)
{
    if (!ours) return;
    for (int side = 0; side < 2; ++side)
        subs_later[side] = subs_total[side] - (subs_total[side] < subs_at_once ? subs_total[side] : subs_at_once);
    InterlockedExchange(&extra_given, 0);
    normal_time_seen = false;
    last_seconds = 0;
    BYTE *manager = team_manager();
    note("match %s: to give later %d and %d, allowed now %d and %d", why, subs_later[0], subs_later[1],
         manager ? field(manager, manager_subs_asked) : -1, manager ? field(manager, manager_subs_asked + side_stride) : -1);
}

void check_time(const char *when)
{
    __try {
        BYTE *manager = team_manager();
        if (!manager || !ours) return;
        const int period = field(address(match_period), 0), seconds = field(address(match_clock), 0);
        if (period == 0 || period == 1) normal_time_seen = true;
        // A restart the game did not announce as a new match.
        if (when && period == 0 && seconds < 5 && last_seconds > 30) {
            start_over("clock went back");
            normal_time_seen = true;
            for (int side = 0; side < 2; ++side)
                for (const DWORD at : {manager_subs, manager_subs_asked, manager_max, manager_max_asked})
                    field(manager, at + side * side_stride) = subs_total[side] - subs_later[side];
        }
        last_seconds = seconds;
        if (!want_extra || !normal_time_seen || (period != 2 && period != 3) || InterlockedExchange(&extra_given, 1)) return;
        note("extra time");
        for (int side = 0; side < 2; ++side) {
            if (subs_total[side] >= bench_size[side]) continue; // nobody left to come in
            ++subs_later[side];
            give_subs(manager, side, 0);
        }
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("time: not usable");
    }
}

using Message = DWORD (__thiscall *)(void *, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD);
DWORD __fastcall on_ball_out(void *self, void *, DWORD a, DWORD b, DWORD c, DWORD d, DWORD e, DWORD f)
{
    check_time(nullptr);
    return reinterpret_cast<Message>(ball_out_slot.next)(self, a, b, c, d, e, f);
}

DWORD __fastcall on_kickoff(void *self, void *, DWORD a, DWORD b, DWORD c, DWORD d, DWORD e, DWORD f)
{
    check_time("kickoff");
    return reinterpret_cast<Message>(kickoff_slot.next)(self, a, b, c, d, e, f);
}

DWORD __fastcall on_new_match(void *self, void *, DWORD a, DWORD b, DWORD c, DWORD d, DWORD e, DWORD f)
{
    const DWORD result = reinterpret_cast<Message>(new_match_slot.next)(self, a, b, c, d, e, f);
    __try {
        start_over("prepared");
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("match: not usable");
    }
    return result;
}

using SetPlayers = DWORD (__thiscall *)(void *, DWORD, DWORD, BYTE *, DWORD, DWORD, DWORD);

DWORD __fastcall on_players(BYTE *self, void *, DWORD a, DWORD b, BYTE *list, DWORD d, DWORD e, DWORD f)
{
    original<void (__cdecl *)(const char *)>(0x1cb5990)("ScopedLock"); // the game's rendering lock, recursive
    int made[2] = {};
    if (ours) __try {
        if (list[list_is_change])
            for (int side = 0; side < 2; ++side) made[side] = count_changes(list, side);
        free_models(*reinterpret_cast<BYTE **>(self + 0x18), list);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("models: not usable");
    }
    original<void (__cdecl *)()>(0x1cb5a10)();
    const DWORD result = reinterpret_cast<SetPlayers>(models_slot.next)(self, a, b, list, d, e, f);
    __try {
        BYTE *manager = team_manager();
        for (int side = 0; side < 2 && manager && ours; ++side)
            if (made[side] > 0) give_subs(manager, side, made[side]);
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        note("subs: not usable");
    }
    return result;
}

bool usable(const Slot &slot)
{
    MEMORY_BASIC_INFORMATION page;
    void *now = *reinterpret_cast<void **>(address(slot.at));
    return now == address(slot.function) || (now && VirtualQuery(now, &page, sizeof page) && page.State == MEM_COMMIT &&
        (page.Protect & (PAGE_EXECUTE | PAGE_EXECUTE_READ | PAGE_EXECUTE_READWRITE | PAGE_EXECUTE_WRITECOPY)));
}

// Another DLL may be changing the same page's protection: tried again then.
bool replace_slot(Slot &slot, void *with)
{
    void **entry = reinterpret_cast<void **>(address(slot.at));
    for (int i = 0; i < 20; ++i, Sleep(5)) {
        DWORD old, unused;
        if (!VirtualProtect(entry, sizeof(void *), PAGE_READWRITE, &old)) continue;
        bool done = false;
        __try {
            slot.next = *entry; // before ours can run
            done = InterlockedCompareExchangePointer(entry, with, slot.next) == slot.next;
        } __except (EXCEPTION_EXECUTE_HANDLER) {
        }
        VirtualProtect(entry, sizeof(void *), old, &unused);
        if (done) return true;
    }
    return false;
}

// One DLL at a time changes the tables: a mutex of the process, by a name both use.
struct TablesLock {
    HANDLE mutex;
    TablesLock()
    {
        char name[40] = "Local\\f14_tables_";
        _ultoa_s(GetCurrentProcessId(), name + std::strlen(name), sizeof name - std::strlen(name), 10);
        mutex = CreateMutexA(nullptr, FALSE, name);
        if (mutex) WaitForSingleObject(mutex, 10000);
    }
    ~TablesLock()
    {
        if (mutex) ReleaseMutex(mutex), CloseHandle(mutex);
    }
};

struct Hook { Slot *slot; void *function; };
const Hook hooks[] = {
    {&models_slot, reinterpret_cast<void *>(on_players)}, {&state_slot, reinterpret_cast<void *>(on_state)},
    {&prepare_slot, reinterpret_cast<void *>(on_prepare)}, {&tournament_slot, reinterpret_cast<void *>(on_tournament)},
    {&career_slot, reinterpret_cast<void *>(on_career)}, {&ball_out_slot, reinterpret_cast<void *>(on_ball_out)},
    {&kickoff_slot, reinterpret_cast<void *>(on_kickoff)}, {&new_match_slot, reinterpret_cast<void *>(on_new_match)},
    {&kick_off_slot, reinterpret_cast<void *>(on_kick_off)}}; // the one that starts everything goes last

// The code is decrypted while the game starts: false until it can be read, and always in another executable.
bool rules_ready()
{
    const BYTE handler[] = {0x55, 0x8b, 0xec, 0x8b, 0x45, 0x08, 0x83, 0xf8}, options[] = {0x56, 0x57, 0x68};
    __try {
        for (const Hook &hook : hooks)
            if (!usable(*hook.slot)) return false;
        return std::memcmp(address(kick_off_slot.function), handler, sizeof handler) == 0 &&
               std::memcmp(address(0xa11380), options, sizeof options) == 0;
    } __except (EXCEPTION_EXECUTE_HANDLER) {
        return false;
    }
}

bool install_rules()
{
    const TablesLock lock;
    game = reinterpret_cast<BYTE *>(GetModuleHandleW(nullptr));
    if (!rules_ready()) return false;
    for (const Hook &hook : hooks)
        if (!replace_slot(*hook.slot, hook.function)) return false; // the ones in place only pass on without the last one
    return true;
}
