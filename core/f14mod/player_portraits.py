"""Live lineups, player lookups and portraits shared by the in-match overlays.

The game writes the subjects of a player comparison as "NAME (TEAM)", home player first.
"""

from . import overlays
from .overlays import method

LOADER = 'external/ion_sports07/components/stdControls'
WIDTH = 128
SCALE, VIRTUAL_SCALE = 24, 12
THIS = 1
UNKNOWN_PLAYER = 999999  # no photo with this ID: the game's loader draws its silhouette


def push_lineup(body, side, team):
    body.global_().member('GameState').member('ePlayerFilter').member('PLAYER_FILTER_STARTING11_AND_SUBS')
    body.reg(team).reg(side).byte(3).global_().member('ION_SquadManagement').const('GetCurrentPlayerLineup')
    return body.call_method()


def push_substitutes(body, side):
    return body.reg(side).one().global_().member('ION_SquadManagement').const('GetSubs').call_method()


def in_game_attributes(body, side, player, fields):
    body.reg(fields).reg(player).reg(side).byte(3).global_().member('ION_Player').const('GetAttributesInGame')
    return body.call_method()


def load(body, clip, player, virtual, path, done):
    """Use the game's own head lookup, including its Virtual Pro and missing-photo handling."""
    body.reg(player).one().global_().const('gIsThisPlayerTheVirtualPro').call_method().set_reg(virtual)
    body.reg(player).const('heads').byte(3).global_().const('getArtAssetPath').call_method().set_reg(path).pop()
    overlays.blank_checks(body, lambda: body.reg(path), done)
    for prop in ('_xscale', '_yscale'):
        clip().const(prop).byte(SCALE).set()
    ready = f'{done}_load_portrait'
    body.reg(virtual).not_().jump_if(ready)
    for prop in ('_xscale', '_yscale'):
        clip().const(prop).byte(VIRTUAL_SCALE).set()
    body.label(ready).reg(path).one()
    clip().call_named_method_pop('setImage')
    clip().const('_visible').true().set()


def capitalize(body):
    return body.one().global_().member('ION_Localization').const('ToUpperCase').call_method()


def side_value(body, side):
    return body.global_().member('GameServices').member('eTeamSide').member(f'SIDE_{side}')


def team_of(body, side):
    """Push the ID of the team on the side held in a register."""
    return body.reg(side).one().global_().member('ION_GameSetup').const('GetTeam').call_method().to_number()


def add_name_methods(code):
    name, cut = 2, 3
    clean = code.body()
    clean.const(' (').one().reg(name).const('indexOf').call_method().set_reg(cut).pop()
    clean.zero().reg(cut).less().not_().jump_if('no_tag')
    clean.reg(cut).zero().byte(2).reg(name).const('substring').call_method().set_reg(name).pop()
    clean.label('no_tag').reg(name)
    capitalize(clean).op(0x3E)
    method(code, 'CleanName', clean, args=((name, 'name'),), regs=4)

    # One screen can use the first initial and another the full first name.
    short = code.body()
    short.const(' ').one().reg(name).const('indexOf').call_method().set_reg(cut).pop()
    short.zero().reg(cut).less().not_().jump_if('as_is')
    short.zero().one().reg(name).const('charAt').call_method().const('.').op(0x47)
    short.reg(cut).one().reg(name).const('substring').call_method().op(0x47).op(0x3E)
    short.label('as_is').reg(name).op(0x3E)
    method(code, 'ShortName', short, args=((name, 'name'),), regs=4)

    # The only player of a lineup with the name: 0 when there is none, -1 when two players share it.
    lineup, side, key, use_short, index, fields, player, shown, match = range(2, 11)
    scan = code.body()
    scan.zero().set_reg(match).pop()
    scan.reg(lineup).not_().jump_if('return')
    scan.global_().member('Player').member('eAttribute').member('DISPLAY_NAME').one().init_array()
    scan.set_reg(fields).pop().zero().set_reg(index).pop()
    scan.label('next').reg(index).reg(lineup).member('length').less().not_().jump_if('return')
    scan.reg(lineup).reg(index).get().to_number().set_reg(player).pop()
    scan.zero().reg(player).less().not_().jump_if('advance')
    in_game_attributes(scan, side, player, fields).set_reg(shown).pop()
    scan.reg(shown).not_().jump_if('advance')
    scan.reg(shown).member('DISPLAY_NAME').set_reg(shown).pop()
    scan.reg(shown).not_().jump_if('advance')
    scan.reg(shown).one().reg(THIS).const('CleanName').call_method().set_reg(shown).pop()
    scan.reg(use_short).not_().jump_if('compare')
    scan.reg(shown).one().reg(THIS).const('ShortName').call_method().set_reg(shown).pop()
    scan.label('compare').reg(shown).reg(key).eq().not_().jump_if('advance')
    scan.reg(match).zero().eq().jump_if('store')
    scan.reg(match).reg(player).eq().jump_if('advance')
    scan.byte(-1).op(0x3E)
    scan.label('store').reg(player).set_reg(match).pop()
    scan.label('advance').reg(index).op(0x50).set_reg(index).pop().jump('next')
    scan.label('return').reg(match).op(0x3E)
    method(code, 'MatchName', scan, args=((lineup, 'lineup'), (side, 'side'), (key, 'key'), (use_short, 'useShort')),
           regs=11)

    # The full name wins over the abbreviated one; players already substituted are only in the second list.
    name, side, team, key, found = range(2, 7)
    find = code.body()
    team_of(find, side).set_reg(team).pop()
    find.zero().reg(team).less().not_().jump_if('missing')
    find.reg(name).one().reg(THIS).const('CleanName').call_method().set_reg(key).pop()
    for step, use_short in (('full', False), ('short', True)):
        if use_short:
            find.reg(key).one().reg(THIS).const('ShortName').call_method().set_reg(key).pop()
        for source in ('lineup', 'subs'):
            (find.true() if use_short else find.false()).reg(key).reg(side)
            if source == 'lineup':
                push_lineup(find, side, team)
            else:
                push_substitutes(find, side)
            find.byte(4).reg(THIS).const('MatchName').call_method().set_reg(found).pop()
            find.zero().reg(found).less().jump_if('found')
            find.reg(found).byte(-1).eq().jump_if(f'{step}_done')
        find.label(f'{step}_done')
    find.label('missing').zero().op(0x3E)
    find.label('found').reg(found).op(0x3E)
    method(code, 'FindPlayerByName', find, args=((name, 'name'), (side, 'side')), regs=7)


def add_side_method(code):
    lineup, player, index = range(2, 5)
    has = code.body()
    has.reg(lineup).not_().jump_if('no').zero().set_reg(index).pop()
    has.label('next').reg(index).reg(lineup).member('length').less().not_().jump_if('no')
    has.reg(lineup).reg(index).get().to_number().reg(player).eq().jump_if('yes')
    has.reg(index).op(0x50).set_reg(index).pop().jump('next')
    has.label('yes').true().op(0x3E).label('no').false().op(0x3E)
    method(code, 'HasPlayer', has, args=((lineup, 'lineup'), (player, 'player')), regs=5)

    # True for the away side. The player decides; the team (ID or asset ID) covers messages without one.
    player, asset, side, team = range(2, 6)
    find = code.body()
    find.zero().reg(player).less().not_().jump_if('by_team')
    for name in ('HOME', 'AWAY'):
        side_value(find, name).set_reg(side).pop()
        team_of(find, side).set_reg(team).pop()
        for source in ('lineup', 'subs'):
            find.reg(player)
            if source == 'lineup':
                push_lineup(find, side, team)
            else:
                push_substitutes(find, side)
            find.byte(2).reg(THIS).const('HasPlayer').call_method().jump_if(name.lower())
    find.label('by_team')
    side_value(find, 'AWAY').set_reg(side).pop()
    team_of(find, side).set_reg(team).pop()
    find.zero().reg(team).less().not_().jump_if('home')
    find.reg(team).reg(asset).eq().jump_if('away')
    find.global_().member('Team').member('eAttribute').member('ASSET_ID').one().init_array()
    find.reg(team).byte(2).global_().member('ION_Team').const('GetAttributes').call_method().member('ASSET_ID')
    find.to_number().reg(asset).eq().jump_if('away')
    find.label('home').false().op(0x3E).label('away').true().op(0x3E)
    method(code, 'IsAwaySide', find, args=((player, 'player'), (asset, 'asset')), regs=6)


def silhouette_if_missing(body, player, label):
    body.zero().reg(player).less().jump_if(label)
    body.const(str(UNKNOWN_PLAYER)).to_number().set_reg(player).pop().label(label)


def find_player_method(code):
    """Search a native lineup array for a single player wearing the given shirt."""
    lineup, side, shirt, index, candidate, match, number_attr, attrs = range(2, 10)
    body = code.body()
    body.zero().set_reg(match).pop()
    body.reg(lineup).not_().jump_if('return')
    body.global_().member('Player').member('eAttribute').member('NUMBER').one().init_array()
    body.set_reg(number_attr).pop()
    body.zero().set_reg(index).pop()
    body.label('next_player').reg(index).reg(lineup).member('length').less().not_().jump_if('return')
    body.reg(lineup).reg(index).get().to_number().set_reg(candidate).pop()
    body.zero().reg(candidate).less().not_().jump_if('advance')
    in_game_attributes(body, side, candidate, number_attr).set_reg(attrs).pop()
    body.reg(attrs).not_().jump_if('advance')
    body.reg(attrs).member('number').to_number().reg(shirt).eq().not_().jump_if('advance')
    body.reg(match).zero().eq().jump_if('store_match')
    body.reg(match).reg(candidate).eq().jump_if('advance')
    body.byte(-1).op(0x3E)
    body.label('store_match').reg(candidate).set_reg(match).pop()
    body.label('advance').reg(index).op(0x50).set_reg(index).pop().jump('next_player')
    body.label('return').reg(match).op(0x3E)
    method(code, 'FindPlayerByShirt', body, args=((lineup, 'lineup'), (side, 'side'), (shirt, 'shirt')), regs=10)


def add_shirt_methods(code):
    """FindTeamShirt(team, shirt): the player of either match team with the number, 0 or less when not found."""
    find_player_method(code)
    team, shirt, side, found = range(2, 6)
    find = code.body()
    find.zero().reg(shirt).less().not_().jump_if('missing')
    for name in ('HOME', 'AWAY'):
        side_value(find, name).set_reg(side).pop()
        team_of(find, side).reg(team).eq().jump_if('search')
    find.label('missing').zero().op(0x3E)
    find.label('search').reg(shirt).reg(side)
    push_lineup(find, side, team)
    find.byte(3).reg(THIS).const('FindPlayerByShirt').call_method().set_reg(found).pop()
    find.reg(found).zero().eq().not_().jump_if('found')
    find.reg(shirt).reg(side)
    push_substitutes(find, side)
    find.byte(3).reg(THIS).const('FindPlayerByShirt').call_method().set_reg(found).pop()
    find.label('found').reg(found).op(0x3E)
    method(code, 'FindTeamShirt', find, args=((team, 'team'), (shirt, 'shirt')), regs=6)


def add_team_player_method(code):
    """FindTeamPlayer(team, name, shirt): by name, or by number when the name is missing or shared."""
    team, name, shirt, side, found = range(2, 7)
    find = code.body()
    find.zero().set_reg(found).pop()
    for side_name in ('HOME', 'AWAY'):
        side_value(find, side_name).set_reg(side).pop()
        team_of(find, side).reg(team).eq().jump_if('search')
    find.jump('missing')
    find.label('search').reg(side).reg(name).byte(2).reg(THIS).const('FindPlayerByName').call_method()
    find.set_reg(found).pop().zero().reg(found).less().jump_if('found')
    find.label('missing').reg(shirt).reg(team).byte(2).reg(THIS).const('FindTeamShirt').call_method().op(0x3E)
    find.label('found').reg(found).op(0x3E)
    method(code, 'FindTeamPlayer', find, args=((team, 'team'), (name, 'name'), (shirt, 'shirt')), regs=7)
