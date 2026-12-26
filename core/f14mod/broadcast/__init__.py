"""The presentation panels of the broadcast in the look of the custom scoreboard: match opening, commentary, referee,
line-ups, substitutions, goal, card, score at half-time and full-time, and league table."""
from .captions import Card, Commentary, Goal, Opening, Referee
from .lineup import Lineup
from .substitutions import Substitutions
from .tables import Result, Table

PANELS = {panel.family: panel for panel in (Opening(), Commentary(), Referee(), Lineup(), Substitutions(), Goal(), Card(),
                                            Result(), Table())}


def overlays():
    """(paths, file) of each panel: every broadcast style of the game gets the same one."""
    return [(panel.paths, panel.overlay()) for panel in PANELS.values()]
