"""The name and numbers every kit shows (the project's, else the game's): which kits show each kit font
(f14mod.fontitems) and each of its files, in SQL."""
from f14mod import fontitems
from f14mod.teamkits import MODEL_TEAM

KEYS = tuple(dict.fromkeys(key for pair in (*fontitems.NUMBER_KEYS, (fontitems.NAME_KEY,)) for key in pair))


def view() -> str:
    """v_kit_prints: the fonts and colors (KEYS, of teamkits.PRINT) of every kit of the game and of the project's teams.
    What the user chose (team_kits) goes over the kit the team has in the game (a created team: its model's); a kit type
    the team lacks starts from its home kit, as in the build."""
    def chosen(key: str) -> str:
        return ', '.join(f"json_extract({column}, '$.{path}{key}')" for column, path in (
            ('own', 'print.'), ('own_home', 'print.'), ('game', '')))
    columns = ', '.join(f'COALESCE({chosen(key)}) AS {key}' for key in KEYS)
    return f"""CREATE TEMP VIEW v_kit_prints AS
        WITH base AS (
            SELECT team_id, kind, print FROM kit_print
            UNION ALL
            SELECT c.id, k.kind, k.print FROM p.created c JOIN p.team_sources s ON s.team_id = c.id
                JOIN kit_print k ON k.team_id = s.template
            WHERE c.kind = 'team'
            UNION ALL
            SELECT c.id, k.kind, k.print FROM p.created c LEFT JOIN p.team_sources s ON s.team_id = c.id
                JOIN (SELECT n.value AS kind, COALESCE(
                          (SELECT print FROM kit_print WHERE team_id = {MODEL_TEAM} AND kind = n.value),
                          (SELECT print FROM kit_print WHERE team_id = {MODEL_TEAM} AND kind = 0)) AS print
                      FROM json_each('[0, 1, 2]') n) k
            WHERE c.kind = 'team' AND s.template IS NULL)
        SELECT team_id, kind, {columns} FROM (
            SELECT b.team_id, b.kind, o.config AS own, NULL AS own_home, b.print AS game
            FROM base b LEFT JOIN p.team_kits o ON o.team_id = b.team_id AND o.kind = b.kind
            UNION ALL
            SELECT o.team_id, o.kind, o.config, h.config, b.print
            FROM p.team_kits o LEFT JOIN p.team_kits h ON h.team_id = o.team_id AND h.kind = 0
                 LEFT JOIN base b ON b.team_id = o.team_id AND b.kind = 0
            WHERE (o.team_id, o.kind) NOT IN (SELECT team_id, kind FROM base))"""


def shown(kinds) -> list[str]:
    """The common tables of what each kit shows of these kinds of font: `shown` = kind, team, kit, code and color, once
    per kit: a number file (font, color code) or a name font (no color)."""
    parts = []
    if fontitems.NUMBER in kinds:
        parts += [f"SELECT '{fontitems.NUMBER}' AS kind, team_id AS team, kind AS kit, {font} AS code, {color} AS color "
                  f'FROM prints WHERE {font} IS NOT NULL AND {color} IS NOT NULL'
                  for font, color in fontitems.NUMBER_KEYS]
    if fontitems.NAME in kinds:
        parts.append(f"SELECT '{fontitems.NAME}' AS kind, team_id AS team, kind AS kit, {fontitems.NAME_KEY} AS code, "
                     f'NULL AS color FROM prints WHERE {fontitems.NAME_KEY} IS NOT NULL')
    return ['prints AS MATERIALIZED (SELECT * FROM v_kit_prints)',
            f"shown AS MATERIALIZED ({' UNION '.join(parts)})"]
