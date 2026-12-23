"""Close-up players at any distance (game patch "close_up_heads").

The game picks a player's level of detail from his size on screen times the setting PlayerLodPercentageMultiplier
(Lua table "Settings"): close by, his own head, hair and eyes; far away, a generic head and the simple hair (hairlod).
The setting is read once, the first time a player is drawn. With a very high value every player counts as close.

The script that sets it (settings.lua) is encrypted in the game, so the lines go at the end of the stadium script,
which runs after it and before any player is drawn (validated in game).
"""
SCRIPT = 'data/fifarna/lua/assets/stadium.lua'
ANCHOR = 'function StadiumUpdate('  # a readable stadium script has it (an encrypted one does not)
LINES = ('gSportsRNA:SetFloat(gSportsRNA:GetTable("Settings"), "PlayerLodPercentageMultiplier", 1000.0)',
         'gSportsRNA:SetInt(gSportsRNA:GetTable("Settings"), "PlayerLodMinimum", 0)')


class CloseUpError(ValueError):
    """The stadium script is not one this app can read."""


def script(stadium_script: bytes) -> bytes:
    """The stadium script with the two settings at its end."""
    text = stadium_script.decode('latin-1')
    if ANCHOR not in text:
        raise CloseUpError('the stadium script cannot be read')
    if text.rstrip().endswith(LINES[-1]):
        return stadium_script
    nl = '\r\n' if '\r\n' in text else '\n'
    return (text + ('' if text.endswith('\n') else nl) + nl.join(LINES) + nl).encode('latin-1')
