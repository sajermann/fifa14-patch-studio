// What the backend sends (backend/f14api). Field names follow the API.

export type Raw = Record<string, string | number | null>

export interface Config {
  language: 'pt-BR' | 'en' | null
  game_dir: string | null
  names_language: string | null
  face_pack_dirs?: string[]
  project_dir?: string | null // where the project lives (null = the default folder)
  build_cores?: number | null // processor cores the build may use (null = all but one)
  build_memory_percent?: number | null // percent of the machine's memory the build may use (null = 50)
  terms_version?: number | null // version of the first-run notice the user accepted
  adjust_birthdates?: boolean | null // the build writes the typed birth dates years earlier (null = on)
}

/** What the build may use on this machine (GET /api/machine); cores / memory_mb null when the system does not tell. */
export interface MachineInfo {
  cores: number | null
  memory_mb: number | null
  default_cores: number
  default_memory_percent: number
  memory_percent_range: [number, number] // allowed memory setting (10-90)
  worker_memory_mb: number
  workers: number
}

/** Whether a patch was built and from the saved project (GET /api/status → patch). */
export interface PatchStatus {
  built: boolean
  up_to_date: boolean
  built_at?: string
}

/** Steps of "Gerar patch" in order (f14mod.builder.BUILD_STEPS). */
export type BuildStep = 'database' | 'images' | 'texts' | 'files'
export type BuildItemKind = 'face' | 'kit' | 'crest' | 'photo' | 'league' | 'flag' | 'language' | 'adboard' | 'stadium' | 'boot' | 'glove' | 'ball' | 'interface' | 'tournament' | 'part'
/** What the 'database' step is doing (item kind 'part'; builder.DATABASE_PARTS). */
export type BuildPart = 'check' | 'read' | 'created' | 'fields' | 'rosters' | 'kits' | 'faces' | 'links' | 'save' | 'adboards' | 'equipment' | 'interface' | 'stadiums' | 'tournaments'

/** Steps of installing / uninstalling the patch (GET /api/patch/install/progress). */
export type InstallPhase = 'checking' | 'restoring' | 'copying' | 'verifying'
export interface InstallProgress {
  running: boolean
  action?: 'install' | 'uninstall'
  phase?: InstallPhase | null
  /** files of the phase done / total, and the one being copied or restored */
  done: number
  total: number
  name?: string | null
  /** files already installed with the same content (not copied again) */
  kept?: number
  bytes_done: number
  bytes_total: number
  elapsed?: number
}

/** GET /api/patch/progress: the current (or last) build. */
export interface BuildProgress {
  running: boolean
  steps: BuildStep[]
  step: BuildStep | null
  done: number
  total: number
  message: string
  elapsed?: number
  error: string | null
  /** what the 'images' / 'texts' steps are waiting for (a kit, a language...) */
  /** count: [done, total] of the part being done (the 'database' step's done/total is its whole share instead) */
  item?: { kind: BuildItemKind; name: string; count?: [number, number] } | null
  /** the user asked the build to stop (it ends the languages already being made first) */
  stopping?: boolean
  cancelled?: boolean
  /** build cache entries (texts and pictures) reused / made so far */
  cache?: { reused: number; made: number }
}

export interface Issue {
  code: string
  detail: string
}

export type ImportStep = 'prepare' | 'write' | 'links' | 'save'

/** GET /api/share/apply/progress: the current (or last) import. */
/** Where the reading of a zip on the Import page is (GET /api/share/inspect/progress): step = what the backend does
 * now, done/total = bytes received or items gone through, item = the name it is on. */
export type InspectStep = 'receive' | 'read' | 'ids' | 'eyes' | 'fonts' | 'tree'
export interface InspectProgress {
  running: boolean
  step?: InspectStep
  done?: number
  total?: number
  item?: string | null
  started_at?: number
}

export interface ImportProgress {
  running: boolean
  steps: ImportStep[]
  step: ImportStep | null
  done: number
  total: number
  elapsed?: number
  /** the item being written */
  item?: { kind: ShareKind; name: string | null; id: number } | null
  error: { code: string; detail: string } | null
  stopping?: boolean
  cancelled?: boolean
  result?: { imported: Partial<Record<ShareKind, number[]>>; count: number } | null
}

/** A problem of the project (backend f14api.validation): an error stops the build, a warning does not. */
export interface ProjectIssue {
  code: string
  severity: 'error' | 'warning'
  kind: 'league' | 'team' | 'player' | 'stadium' | null
  id: number | null
  entity: string | null // 'team:123'
  field: string | null
  params: Record<string, string | number | string[]>
  name: string | null // the entity's shown name
}

export interface GameCheck {
  state: 'not_found' | 'invalid' | 'modified' | 'clean' | 'patched'
  game_dir: string | null
  issues: Issue[]
  installed: { version: string; installed_at: string } | null
}

export interface GameStatus {
  state: 'empty' | 'invalid' | 'building' | 'ready' | 'error'
  game_dir: string | null
  check: GameCheck | null
  progress: { step: string; done: number }
  error: string | null
  token: string
}

export interface Job {
  id: string
  kind: 'build' | 'install' | 'uninstall' | 'import'
  state: 'running' | 'done' | 'error'
  step: string
  done: number
  result: Record<string, unknown> | null
  error: string | null
  /** A limit of the game the build hit (buildError.<code> in the dictionaries). */
  code?: string | null
  detail?: string | null
}

export interface Status {
  version: string
  config: Config
  names_language: string
  game: GameStatus
  /** how many of each kind the project has: <kind> = edited from the game, new_<kind> = created (Project.counts) */
  project: Record<string, number>
  job: Job | null
  patch_built: boolean
  patch?: PatchStatus
  /** the app's folders shown in the Settings (backups: inside the game folder, null without a game) */
  folders?: { project: string; default_project: string; backups: string | null; patch: string; logs: string }
  /** the first-run screen: nothing else opens while it is required (no usable game, or the notice not accepted) */
  setup: { required: boolean; reasons: ('game_dir' | 'terms')[]; terms_version: number }
  /** how many years earlier the build writes the typed birth dates when adjust_birthdates is on */
  birthdate_years?: number
  /** the positions of the pitch (code and short name) */
  positions: Ref[]
}

/** POST /api/setup/apply: the first-run choices. */
export interface SetupRequest {
  game_dir: string
  face_pack_dirs: string[]
  terms_version: number
  build_cores: number | null
  build_memory_percent: number | null
}

export interface Page<T> {
  items: T[]
  total: number
  page: number
  size: number
  pages: number
  sort: string
  dir: 'asc' | 'desc'
  /** how many items of the project (created or edited) match the filters, on every page: what the checkboxes can pick */
  own_count?: number
  /** their ids: the only thing in the answer of a list asked with `own_ids` (the header's checkbox, every page) */
  own_ids?: number[]
}

/** The app's cache folder (settings screen): its whole size and what clearing deletes. */
export interface CacheInfo {
  folder: string
  bytes: number
  files: number
  clearable_bytes: number
  clearable_files: number
}

/** Where the running (or last) clearing of the cache is: files done and bytes freed. */
export interface CacheClearProgress {
  running: boolean
  done: number
  total: number
  bytes_done: number
  bytes_total: number
  failed: number
  elapsed?: number
}

/** what the lists' bulk delete takes */
export type BulkKind = 'country' | 'league' | 'team' | 'player' | 'stadium' | 'adboard' | 'tournament' | EquipmentKind

/** Where the running (or last) bulk delete is: items gone through and how each ended. */
export interface BulkDeleteProgress {
  running: boolean
  kind?: BulkKind
  done: number
  total: number
  deleted: number
  reset: number
  skipped: number
  elapsed?: number
  stopping?: boolean
  cancelled?: boolean
}

export interface Ref {
  id: number
  name: string
  /** Created in the project (countries list of the options). */
  is_new?: boolean
}

/** When an entity of the project was created and last changed (ISO 8601, UTC), set by the backend on save; a game
 * entity the project does not change has none (and one edited before they existed has no creation date). */
export interface Dated {
  created_at?: string | null
  updated_at?: string | null
}

export interface LeagueRow extends Dated {
  id: number
  name: string
  db_name: string | null
  level: number | null
  country_id: number | null
  country: string | null
  has_logo: number | boolean
  is_new: boolean
  team_count: number
  /** The advertising board of the league, null = the game's boards. */
  adboard: AdboardLink | null
  edited: boolean
  /** Left out of the patch (kept in the project). */
  hidden: boolean
  /** The game itself never lists it (no button to show it). */
  game_hidden: boolean
  /** Other countries the league shows in. */
  extra_countries: number[]
  /** Countries of the league where it is left out of the patch (it stays in them in the app). */
  hidden_in_countries: number[]
  /** Every country the league shows in is out of the patch: the league is out too. */
  hidden_by_countries: boolean
  own_logo: number | null
}

export interface CountryRow extends Dated {
  id: number
  name: string
  is_new: boolean
  has_flag: boolean
  flag_id: number
  /** The flag shown when the country has no picture of its own. */
  base_flag_id: number
  own_flag: number | null
  league_count: number
  /** Players whose nationality is this country (the game's and the project's). */
  player_count: number
  /** The database's confederation code (1 = none/other, 2 = UEFA, 3 = CAF, 4 = CONMEBOL, 5 = AFC, 6 = OFC, 7 = CONCACAF). */
  confederation: number | null
  edited: boolean
  /** Hidden by the project (Hide button). */
  hidden: boolean
  /** The game itself never lists it (no button to show it). */
  game_hidden: boolean
}

/** One stadium of the game, read-only (GET /api/teams/<id> `stadiums`; the same as the extractor's). */
export interface StadiumInfo {
  id: number
  name: string
  names: Record<string, string>
  capacity: number | null
  year_built: number | null
  country_id: number | null
  country: string | null
  home_team: Ref | null
  team_count: number
  /** times of day the match screen offers in this stadium (1 = day, 3 = night) and the weather allowed in each */
  conditions: { time_of_day: number; rain: boolean; snow: boolean }[]
  pictures: number[]
  /** where = the archive or 'project' (a created stadium's own files, with their size) */
  files: { path: string; where: string | null; size?: number }[]
  /** times of day the 3D preview can show (1 = day, 3 = night); empty = no 3D files */
  times: number[]
  raw: Raw
}

/** A row of the stadiums list (the project's changes over the game's values). */
export interface StadiumRow extends Dated {
  id: number
  /** the database name (the one the game shows), else the language text */
  name: string
  /** the StadiumName_ text in the names language */
  language_name: string | null
  country_id: number | null
  country: string | null
  home_team_id: number | null
  home_team: string | null
  capacity: number | null
  team_count: number
  /** the first menu picture variant, null = none */
  picture: number | null
  has_3d: boolean
  edited: boolean
  /** a stadium the user created */
  is_new: boolean
  /** a created stadium left out of the patch (Hide) */
  hidden: boolean
}

/** A team that plays in the stadium (the user's choices included). */
export interface StadiumTeam {
  id: number
  name: string
  league: string | null
  has_crest: boolean
  is_new: boolean
  edited: boolean
  stadium_custom_name: string | null
}

/** The stadium screen: what the extractor shows, the edit form and the teams that play in it. */
/** Where the coaches stand ([x1, y1, x2, y2] of home, then of away; cm) and the substitutes sit ([x1, x2, x3, z, y]) when the
 * user sets nothing; null = the stadium has none. */
export interface StadiumSideline {
  technical_areas: number[] | null
  bench_seats: number[] | null
  /** where the coaches stand in a stadium without areas */
  game_areas: number[]
  source: 'package' | 'copy' | 'game' | null
  /** a copy: the game's stadium they are from */
  stadium: number | null
  stadium_name: string | null
}

/** A stadium a package brought that is the game's own, untouched (GET /api/stadium-copies). */
export interface StadiumCopy {
  id: number
  name: string
  game_id: number
  game_name: string
  teams: number
  size: number
  /** the user edited it since it came in, or it has a dressing */
  changed: boolean
}

export interface StadiumDetail extends StadiumInfo, EditForm, Dated {
  is_new: boolean
  /** a created stadium left out of the patch (Hide) */
  hidden: boolean
  /** a created stadium: the game stadium it starts from (its row; its scene and pictures until it has its own) */
  template: number | null
  template_name: string | null
  /** a created stadium: the scene comes from a stadium's folder (else the template's) */
  own_scene: boolean
  /** the menu pictures (variants) the user replaced, on any stadium */
  own_pictures: number[]
  /** the user gave the stadium a dressing (the picture of its "tournament" part) */
  own_dressing: boolean
  /** the game stadium the files of the stadium's folder were made for (its data fit them), or null */
  folder_stadium: number | null
  folder_stadium_name: string | null
  name_keys: string[]
  languages: string[]
  original_names: NameTable
  saved_names: NameTable
  teams: StadiumTeam[]
}

export interface CountryDetail extends CountryRow, EditForm {
  name_keys: string[]
  languages: string[]
  original_names: NameTable
  saved_names: NameTable
  leagues: LeagueRow[]
  /** The game's national team of the country (nations.teamid), if any. */
  national_team: Ref | null
  top_tier: number | null
  /** The country's row of the audionation table (commentary and crowd sound regions); null = none. */
  audio: Raw | null
  /** The country's row of the nations table (the game's; empty for a created country). */
  raw: Raw
}

export interface Limits {
  countries_free: number
  league_links: number
  max_league_links: number
  max_squad: number
}

export interface TeamRow extends Dated {
  id: number
  name: string
  abbr15: string | null
  abbr3: string | null
  overall: number | null
  attack: number | null
  midfield: number | null
  defense: number | null
  color: (number | null)[] | null
  /** The kit colors the team has (1 to 3), as [r, g, b]. */
  colors: number[][]
  /** How many kits the team has (the ones set in the project, the game's and, for a team made from scratch, the
   * generic ones). */
  kit_count: number
  has_crest: boolean
  national_of: number | null
  league_id: number | null
  league: string | null
  player_count: number
  edited: boolean
  /** Hidden by the project (Hide button). */
  hidden: boolean
  /** Created in the project. */
  is_new: boolean
  /** When the user's crest picture was saved (null = none). */
  own_crest: number | null
}

export interface PlayerRow extends Dated {
  id: number
  name: string
  overall: number | null
  potential: number | null
  position: number | null
  position_name: string | null
  birthdate: string | null
  /** The value came in as a placeholder of the source patch and nobody corrected it. */
  birthdate_suspect: boolean
  nationality_suspect: boolean
  height: number | null
  nationality: number | null
  nationality_name: string | null
  has_photo: boolean
  /** A real face: the game's, a pack's or another player's (not a generic one). */
  has_face: boolean
  team_id: number | null
  team: string | null
  edited: boolean
  /** Created in the project. */
  is_new: boolean
  /** A created player left out of the patch (Hide). */
  hidden: boolean
}

/** {name key: {language code or '*': text}} */
export type NameTable = Record<string, Record<string, string>>

export type FieldKind = 'int' | 'select' | 'text' | 'date' | 'color' | 'nation' | 'nations' | 'team' | 'roster' | 'position' | 'code' | 'traits' | 'face' | 'technical_areas' | 'bench_seats'
export type FieldValue = string | number | number[] | string[] | FaceChoice | Record<string, number> | null

/** The game's generic eyes / hair a pack face lacking them is filled in with (codes of the game's files; the hair is painted with his hair color). */
export interface FaceFill {
  eyes?: number
  hair?: number
  /** only the hair seen from afar (a face with its own hair but not this one); the hair brings its own */
  hairlod?: number
}

/** Where a player's head comes from (field `face`; none = his own: his real face when the game has one). */
export type FaceChoice =
  | { source: 'generic' }
  | { source: 'player'; player: number }
  | { source: 'pack'; pack: string; id: number; pack_name?: string; part?: string; name?: string; credits?: string; credits_url?: string; fill?: FaceFill }

/** One editable value of a database row (backend f14mod.fields). */
export interface FieldSpec {
  name: string
  group: string
  kind: FieldKind
  min: number | null
  max: number | null
  options: number[]
  max_length: number | null
  optional: boolean
}

/** What every edit screen gets: the specs, the game's values and the values saved in the project. */
export interface EditForm {
  fields: FieldSpec[]
  values: Record<string, FieldValue>
  saved: Record<string, FieldValue>
  edited: boolean
  /** The names of the countries and teams the fields point at, by id. */
  refs?: { nation: Record<number, string>; team: Record<number, string> }
}

export interface RosterRow {
  id: number
  name: string
  overall: number | null
  position: number | null
  position_name: string | null
  jersey: number | null
  link_position: number | null
  link_position_name: string | null
  /** the name printed on the back of the jersey (jersey name, else last name) */
  back_name: string | null
  has_photo: boolean
  /** the game has the player's own face */
  has_face: boolean
  is_new: boolean
  edited: boolean
  /** out of the patch in this team only */
  hidden: boolean
  /** the player is out of the patch everywhere (Hide) */
  player_hidden: boolean
}

/** One row of a squad being edited: lineup slot = a position code (starter), 28 = bench, 29 = out of the squad. */
export interface SquadRow {
  player: number
  jersey: number | null
  slot: number
  /** out of the patch in this team only (kept in the squad on the screen) */
  hidden?: boolean
}

/** One page of a list, as the picker dialogs read it (the lists of the screens add their order and selection). */
export type PickPage<T> = Pick<Page<T>, 'items' | 'total' | 'page' | 'size' | 'pages'>

/** A board of its list and the pickers (GET /api/picker/adboards): `uses` = a game board: where the game itself shows it. */
export type AdboardRow = Adboard & { uses: number | null }

/** A page of the equipment (GET /api/picker/equipment/{kind}; kind 'fonts' = both kinds of font, `own_ids` keyed as the
 * Fonts screen's lines). Each kind's `limits`; one kind: its `limit` and `free` codes too. */
export type EquipmentPage = Page<Equipment> & {
  limits: Partial<Record<EquipmentKind, PatchLimit | null>>
  limit?: PatchLimit | null
  free?: number
}

/** A line of the kit font picker (GET /api/picker/kit-fonts): a number font says its color closest to the kit's. */
export interface KitFontPick {
  id: number
  name: string | null
  is_new: boolean
  near: { color: number; far: number; rgb: number[] | null } | null
}

/** A line of the game's trophies picker (GET /api/picker/trophies). */
export interface TrophyPick {
  trophy: number
  name: string
  country: string | null
}

/** A line of the tournament's league picker (GET /api/picker/tournament-leagues). */
export interface TournamentLeaguePick {
  id: number
  name: string
  level: number | null
  countries: string[]
  teams: number
}

/** A formation a team may take: one of the game's 33, or one the user created (`is_new`, the Formations screen;
 * `teams` = how many teams have it): the position code of each of the 11 slots. */
export interface Formation {
  id: number
  name: string
  positions: number[]
  /** where each slot stands on the pitch: [depth, side] (0-1, own goal at depth 0), as the Formations screen draws it */
  spots?: [number, number][]
  is_new?: boolean
  teams?: number
  hidden?: boolean
}

export interface FormationList {
  items: Formation[]
  /** the formations the game takes (its own, the teams' and the user's) */
  max: number
}

/** One formation on its screen: the game's (read only) or the user's, its whole drawing (`columns`: per slot i
 * position<i>, offset<i>x/y, attackingrole_<i>, defensiverole_<i>, attackingdirection_<i>, defensivedirection_<i>). */
export interface FormationDetail extends EditForm {
  id: number
  is_new: boolean
  name: string
  base: number
  hidden: boolean
  created_at: string | null
  updated_at: string | null
  columns: Record<string, number>
  positions: number[]
  teams: { id: number; name: string; is_new: boolean; has_crest?: boolean; own_crest?: number | null }[]
}

export interface FormationBody {
  name: string
  columns?: Record<string, number>
  copy_of?: number
}

/** Where a kit comes from: a kit of the game, the user's pictures, or one of the game's mask kits painted. */
/** Name and numbers of a kit (teamkits columns; a value left out keeps the kit's own). */
export interface KitPrint {
  name_color?: number[]
  number_color?: number
  shorts_number_color?: number
  front_number?: boolean
  shorts_number?: boolean
  show_name?: boolean
  name_layout?: number
  name_font?: number
  number_font?: number
  shorts_number_font?: number
  collar?: number
}

interface KitExtras {
  collar?: number
  print?: KitPrint
  /** an imported kit: where its crest, name and numbers go (the position table of the kit its pictures came from) */
  positions?: number[][]
}

export type KitConfig =
  | ({ source: 'keep' } & KitExtras)
  | ({ source: 'game'; team: number; kind: number } & KitExtras)
  /** crest: the game draws the crest over the kit (its own picture, else the team's); without it, the pictures have it */
  | ({ source: 'upload'; crest?: boolean } & KitExtras)
  | ({ source: 'generic'; model: number; colors: number[][] } & KitExtras)

/** The game's kit fonts: name fonts, number fonts with the colors each has, and the color each number color shows. */
export interface KitFonts {
  name: { id: number; name: string | null; is_new: boolean }[]
  /** The color codes of each number font. */
  number: Record<string, number[]>
  number_names: Record<string, string>
  number_new: number[]
  /** The color the digits of each number file really show: {font: {color code: rgb}}. */
  inks: Record<string, Record<string, number[]>>
  /** The digits the game does not find in a number file (its textures have wrong names): {font: {color code: digits}}. */
  missing: Record<string, Record<string, number[]>>
  /** Changes with the project's font files (the pictures' address). */
  stamp: number
  colors: { id: number; rgb: number[] }[]
}

export type KitPart = 'jersey' | 'shorts' | 'mini' | 'crest'

/** Body of POST /api/preview/kit-print: the layer with a crest not saved yet (base64 picture, or 'remove'). */
export interface KitPrintBody {
  part: 'jersey' | 'shorts'
  values: Omit<KitPrint, 'collar'>
  number: number | null
  name: string | null
  config: KitConfig | null
  crest?: string
  /** The same for an uploaded kit's own crest. */
  kit_crest?: string
}

export interface TeamKit {
  kind: number
  /** The user's choice; null = `default`. */
  config: KitConfig | null
  /** When each of the user's pictures was saved. */
  pictures: Record<KitPart, number | null>
  /** Without a choice: 'game' (the team's own, or the team it copies), 'generic' (a team made from scratch), null = none. */
  default: 'game' | 'generic' | null
  /** The name and numbers the kit has now (its teamkits row; collar included). */
  print: KitPrint
}

export interface TeamDetail extends TeamRow, EditForm {
  db_name: string | null
  /** The crowd's flags and banner (backend f14mod.crowd). */
  crowd: TeamCrowd
  /** The team's crowd chant recordings (backend f14mod.chants). */
  chants: TeamChants
  /** The team's stadium (the user's choice, else the game's) and the name the team gives its stadium. */
  stadium_ids: number[]
  /** The user chose the stadium (not the game's). */
  stadium_changed: boolean
  /** The game's stadium of the team (a created team: the one of the team it starts from); null = none. */
  game_stadium_id: number | null
  stadiums: StadiumInfo[]
  stadium_custom_name: string | null
  name_keys: string[]
  languages: string[]
  original_names: NameTable
  saved_names: NameTable
  roster: RosterRow[]
  roster_changed: boolean
  /** the leagues the team is in; hidden_here: out of the patch in that league only */
  leagues: (LeagueRow & { hidden_here: boolean })[]
  /** A created team: the game team it starts from. */
  template: number | null
  /** The crest and kits come from the game (the team's own, or the team a created one copies). */
  copied: boolean
  formations: Formation[]
  kits: TeamKit[]
  max_squad: number
  /** The advertising board of the team (its home games), null = the game's boards. */
  adboard: Adboard | null
  /** The balls it plays with: the one saved and the game's. */
  balls: WornEquipment[]
  raw: Raw
}

export interface LeagueDetail extends EditForm, Dated {
  id: number
  name: string
  db_name: string | null
  level: number | null
  country_id: number | null
  country: string | null
  has_logo: boolean
  /** The game has a logo of its own for this league. */
  game_has_logo: boolean
  /** The user's picture (saved at), null = none. */
  own_logo: number | null
  /** The league's own pictures ({slot: saved at}; f14mod.fifa14.LEAGUE_PICTURE_SLOTS). */
  own_pictures: Record<string, number>
  /** The league pictures the game has a file for (slots). */
  game_pictures?: string[]
  hidden: boolean
  game_hidden: boolean
  /** Every country the league shows in is hidden: the league is hidden too. */
  hidden_by_countries: boolean
  is_new: boolean
  names: NameTable
  original_names: NameTable
  saved_names: NameTable
  languages: string[]
  name_keys: string[]
  team_ids: number[]
  /** teams left out of the patch in this league only (kept in its list on the screen) */
  hidden_team_ids: number[]
  /** The league's teams in the game (a created league: none). */
  game_team_ids: number[]
  teams_changed: boolean
  /** The advertising board of the league, null = the game's boards. */
  adboard: Adboard | null
  teams: TeamRow[]
  /** The game's teams of the league the user took out of it. */
  game_teams: TeamRow[]
  /** The countries it shows in. */
  countries: CountryRow[]
  /** The user's league tournament made of this league, null = none. */
  tournament_id: number | null
  raw: Raw
}

export interface PlayerTeam {
  id: number
  name: string
  jersey: number | null
  position: number | null
  position_name: string | null
  national_of: number | null
  /** out of the patch in this team only */
  hidden: boolean
  /** the team is out of the patch everywhere (Hide) */
  team_hidden: boolean
  is_new: boolean
  /** players of the team in the patch (hidden ones not counted) */
  squad_size: number
  /** the 11 lineup positions of the team's formation */
  slots: number[]
}

export interface PlayerDetail extends EditForm, Dated {
  /** The boots and goalkeeper gloves he wears: the ones saved and the game's. */
  boots: WornEquipment[]
  gloves: WornEquipment[]
  id: number
  name: string
  names: Partial<Record<'first' | 'last' | 'common' | 'jersey_name', string>>
  overall: number | null
  potential: number | null
  position: number | null
  position_name: string | null
  birthdate: string | null
  /** The value came in as a placeholder of the source patch and nobody corrected it. */
  birthdate_suspect: boolean
  nationality_suspect: boolean
  height: number | null
  weight: number | null
  nationality: number | null
  nationality_name: string | null
  has_photo: boolean
  /** When the user's photo was saved (null = none). */
  own_photo: number | null
  /** The game has his own face (headclasscode 0). */
  game_face: boolean
  /** The pack face chosen has its files kept in the project. */
  face_stored?: boolean
  /** Optional parts the saved pack face does not bring (only with `face_stored`). */
  face_missing?: FacePart[]
  is_new: boolean
  /** A created player: the player whose values he started from. */
  template: number | null
  /** A created player left out of the patch (Hide). */
  hidden: boolean
  max_squad: number
  attributes: Record<string, number>
  /** every trait there is (the Traits tab) */
  trait_keys: string[]
  teams: PlayerTeam[]
  raw: Raw
}

/** The values the screen offers for the player's codes and the traits (GET /api/player-options). */
export interface PlayerOptions {
  codes: Record<string, number[]>
  /** codes with pictures (front view of the generic head / hair) */
  thumbs: string[]
  hair_colors: string[]
  /** generic eyes and hair styles the game has files of (what a face lacking them can be filled in with) */
  fill?: { eyes: number[]; hair: number[]; hairlod: number[] }
  /** the accessory codes each place of the body can hold (accessorycode1-4 are slots of a list) */
  accessories?: AccessoryOptions
}

export interface AccessoryOptions {
  places: Record<string, number[]>
  slots: number
  colours: number[]
  /** drawn from their own picture: only colour 0 */
  textured: number[]
  /** the colour picks the glove model */
  model: number[]
}

export interface FacePackPart {
  path: string
  label: string
  count: number
  named: number
  warnings: { code: string; count?: number; detail?: string }[]
}

/** A pack found in a face folder of the Settings (POST /api/facepacks/check; index = the folder's position). */
export interface FacePackCheck extends FacePagePack {
  index: number
}

export interface FacePackFolder {
  folder: string
  exists: boolean
  parts: FacePackPart[]
}

/** A pack of the face picker's page (folder = its asset folder; error = a folder without faces). */
export interface FacePagePack {
  folder: string
  name: string
  count: number
  warnings: { code: string; count?: number; detail?: string }[]
  error: string | null
}

export interface FacePage {
  packs: FacePagePack[]
  items: (PackFace & { folder: string; pack: string })[]
  total: number
}

export type FacePart = 'eyes' | 'hair' | 'hair_textures' | 'hairlod'

export interface PackFace {
  id: number
  hair: boolean
  hairlod: boolean
  photo: boolean
  /** optional parts the pack does not bring (the app never fills them in) */
  missing?: FacePart[]
  name?: string
  credits?: string
  credits_url?: string
}

export interface Options {
  leagues: Ref[]
  languages: string[]
  nations: Ref[]
  teams: Ref[]
  stadiums: Ref[]
  /** Confederation codes in use (countries filter). */
  confederations: number[]
  /** Division levels in use (leagues filter). */
  levels: number[]
  /** Countries that are the main country of a league (leagues filter). */
  league_countries: number[]
}

/** How the player looks (GET /api/preview/look/<id>, f14mod.preview.look): real = his own face files (head, hair,
 * eyes and face are then his id); hair 0 = bald; eyes null = a real face without eyes (drawn dark, never filled in);
 * scale = his height over the reference model's. */
export interface PreviewLook {
  real: boolean
  head: number
  hair: number
  hair_color: string
  eyes: number | null
  face: string
  skin: number
  sleeve: number
  socks: number
  shoe: number
  glove: number
  scale: number
  /** with a face of a pack (or kept in the project): what the face URLs carry */
  query?: string
  /** the version of the hair's files (the screen Hair: a hair whose files changed is loaded again) */
  hair_version?: number
}

/** An advertising board: one the user created (is_new) or one of the game's (edited = its picture replaced). A
 * picture of 512x1024 = 16 bands; linked to teams and leagues. */
export interface Adboard extends EditForm, Dated {
  id: number
  is_new: boolean
  /** The name of a board the user created ('' for the game's: the screen names them by number). */
  name: string
  hidden: boolean
  /** The picture's version: when the user's picture was saved, 0 = the game's own picture, null = no picture yet. */
  picture: number | null
  teams: (Ref & { is_new: boolean })[]
  leagues: (Ref & { is_new: boolean })[]
  /** A game board: the competitions the game shows it in (name null = not a league of the database). */
  competitions?: { id: number; name: string | null }[]
  /** A game board: the one of every competition the game's table lacks (friendlies, cups, new leagues). */
  default?: boolean
  /** The board picture's size in the game and its number of bands. */
  size: [number, number]
  bands: number
}

/** A board as the list of the leagues shows it. */
export type AdboardLink = Pick<Adboard, 'id' | 'is_new' | 'name' | 'picture' | 'hidden'>

export interface AdboardBody {
  name: string
  /** A new picture (base64); omitted = keep the one it has. */
  picture?: string
  remove_picture?: boolean
  /** Create: a copy of this board (its picture; the game's own one for a game board not edited). */
  copy_of?: number
}

/** Boots, goalkeeper gloves and balls (f14mod.equipment). */
export type EquipmentKind = 'boot' | 'glove' | 'ball' | 'eyes' | 'hair' | 'numberfont' | 'namefont' | 'beard'

/** A boot, glove or ball: one the user created (is_new, its own code) or one of the game's (edited = a new name, files
 * or picture). Players wear one (their boot and glove), teams play with one (their ball). */
export interface Equipment extends EditForm, Dated {
  kind: EquipmentKind
  id: number
  /** Its code in the game (players.shoetypecode, players.gkglovetypecode, teams.balltype). */
  code: number
  is_new: boolean
  name: string
  /** A game item: its own name in the game (in the shown language), null = it has none. */
  game_name: string | null
  credits: string
  credits_url: string | null
  hidden: boolean
  /** The pack's files saved ('mesh', 'texture') and the ones a new item needs. */
  files: string[]
  needs: string[]
  complete: boolean
  /** The user's picture (its version), null = drawn from the files. */
  picture: number | null
  version: number
  /** False for a new glove: the game's edit player screen does not list it. */
  listed: boolean
  /** Players (boot, glove) or teams (ball) wearing it, by name (a list line: only the first ones). */
  wearers: (Ref & { is_new: boolean })[]
  wearer_count: number
  /** A limited kind (backend f14mod.patchlimits): 'in' = goes in the patch (under patch_code),
   * 'over' = left out by the patch's limit; null = not limited, hidden or without its files. */
  patch: 'in' | 'over' | null
  patch_code: number | null
  /** 'over' only: the game's item its wearers get if the build dialog says so */
  substitute?: number | null
  /** a hair without its hair seen from afar (the player is bald from afar) */
  lod_missing?: boolean
  /** a beard: how many skins it has (one file per eyebrow, sideburns, beard color, skin type and tone); null = another
   * kind */
  skins?: number | null
  /** A number font: its color codes (each one is a file, the digits painted in that color); null = another kind. */
  colors: FontColor[] | null
}

/** One color code of a number font (backend f14mod.fontitems). */
export interface FontColor {
  color: number
  /** The color its digits really show; null = not a file the app reads. */
  rgb: number[] | null
  /** The digits the game does not find in the file (its textures have wrong names). */
  missing: number[]
  /** The file is the project's (over the game's, when the game has this code too: in_game). */
  own: boolean
  in_game: boolean
  /** Kits showing it, jersey or shorts. */
  kits: number
}

/** How the items of a limited kind fit in the patch (backend f14mod.patchlimits.Fit). */
export interface PatchLimit {
  kind: EquipmentKind
  /** Codes the patch has for the project's items (the game's database field). */
  capacity: number
  /** The codes of the items that go in / that the limit leaves out (most used first). */
  fits: number[]
  over: number[]
  /** The game's most used code (what the items over the limit become if the build dialog says so). */
  substitute: number | null
  /** Players (the ball: teams; the fonts: kits) wearing the items over the limit. */
  over_uses: number
  /** What each item over the limit becomes ({code: the game's code}): the most used, or the closest one ('nearest',
   * the hair) */
  substitutes?: Record<string, number | null>
  rule?: 'most_used' | 'nearest' | 'color'
  /** 'color' (the number fonts): what is counted is the files, one per color: all of them, the ones left out, and how
   * many of these would show in a color the eye tells apart from theirs if replaced */
  files?: number
  over_files?: number
  color_off?: number
}

/** What a player or a team wears, as its card on their screen shows it. */
export type WornEquipment = Pick<Equipment, 'code' | 'is_new' | 'name' | 'game_name' | 'credits' | 'hidden' | 'picture' | 'version' | 'listed'>

export interface EquipmentBody {
  name: string
  credits?: string
  credits_url?: string | null
  /** Create: a copy of this item (its files; a created one's picture and credits too). */
  copy_of?: number
}

export interface EquipmentFiles {
  mesh?: string
  texture?: string
  /** the hair seen from afar (hair only) */
  lod?: string
  /** the .ttf of a name font */
  font?: string
  /** the files of a number font, by color code */
  colors?: Record<number, string>
  remove?: string[]
}

/** Import and export (backend share_routes): one item of the tree of what goes. */
export type ShareKind = 'country' | 'league' | 'team' | 'player' | 'stadium' | 'adboard' | 'formation' | 'boot' | 'glove' | 'ball' | 'numberfont' | 'namefont' | 'chant'
/** A part of an item an update may leave as the project has it (share.UPDATE_GROUPS). */
export interface UpdateGroup {
  key: string
  /** the user changed this part since the last import: it starts unticked (stays as the project has it) */
  edited?: boolean
  outside?: number
}
export interface ShareNode {
  key: string
  kind: ShareKind
  id: number
  name: string | null
  /** false = a change to one of the game's own items (the same id in every game) */
  created: boolean
  /** the slot of its own picture in the zip, or null */
  picture: string | null
  children: string[]
  /** import only: the id it gets in the project, why it changes, picked at first, why it cannot come in */
  new_id?: number | null
  reason?: 'taken' | 'range' | 'replaces' | 'updates' | null
  default?: boolean
  error?: 'not_in_game' | 'limit' | null
  /** a country of a package the game already has, or a stadium the package left as the game has it (left out at first: whoever uses it keeps the game's) */
  game_has?: boolean
  /** a stadium that is the game's own, untouched (game_has): what of it is not the game's, besides the 3D */
  differs?: ('name' | 'data' | 'pictures' | 'lighting' | 'technical')[]
  /** an update (it came in from the same origin before): the user changed it since */
  changed?: boolean
  /** an update: the id it takes if it comes in as a new item instead (null = none left), and why */
  alt_id?: number | null
  alt_reason?: 'taken' | 'range' | null
  /** an update the user changed since it came in: the parts that differ from the file, which may stay as the project
   * has them (keep); outside = players of the file left out of the squad (lineup) or teams out of the league (teams) */
  groups?: UpdateGroup[]
  /** import only: what happens to the generic eyes and hair a player brings, or to the kit fonts a team brings (they
   * come in with it) */
  generic?: (GenericOutcome | FontOutcome | ChantOutcome)[]
  /** a team: the formation it brings (game = one of the game's 33; else a drawing that becomes one of the project's) */
  formation?: { name: string | null; game: boolean }
}
/** A generic part a player of a package brings (backend share.generic_preview): 'game' = the game's own of `code`
 * (the same picture), 'same' = one the project keeps (`to`), 'new' = comes in as new eyes under `to`, 'full' = no
 * code left, the game's closest (`to`). */
export interface GenericOutcome {
  part: 'eyes' | 'hair' | 'beard'
  how: 'game' | 'same' | 'new' | 'full'
  code: number
  to: number
  /** its node in the tree (picked like an item; left out, the player gets the game's `instead`); null = the game's */
  key: string | null
  instead: number | null
}
/** A kit font a team of a package brings (backend share.font_preview): 'game' = the game's own (it looks the same),
 * 'same' = one the project keeps, 'closest' = the package has no file, the game's closest, 'color' = new colors of a
 * font the project keeps, 'new' = comes in as a new font. `code` = its id in the package (null: made for the team). */
export interface FontOutcome {
  part: 'numberfont' | 'namefont'
  how: 'game' | 'same' | 'closest' | 'color' | 'new'
  code: number | null
  to: number
  name: string | null
  uses: ('shirt' | 'shorts')[]
  colors: number[][]
  file: string | null
  /** its node in the tree (picked like an item); null = the game's */
  key: string | null
  /** left out: the game's fonts the kits get and, for a number font, the color in the place of each of `colors`
   * (off = the eye sees another color) */
  instead: number[]
  swaps: { to: number[] | null; off: boolean }[]
}
/** A crowd chant a team of the zip brings (backend share.chant_preview): picked like an item, it comes in only with its
 * team. `code` = its sample id in the source game, `groups` = the moments the source game plays it in. */
export interface ChantOutcome {
  part: 'chant'
  key: string
  id: string
  name: string | null
  code: number | null
  groups: string[]
}
export interface ShareTree {
  token: string
  nodes: Record<string, ShareNode>
  roots: string[]
}
export interface ShareInspect extends ShareTree {
  origin: 'own' | 'package'
  warnings: string[]
  /** players whose face lacks its eyes or hair (the import may complete them with the generic ones) */
  fillable?: number
  patch_name?: string | null
  credits?: { text?: string; url?: string } | null
}

/** The crowd of a team: the user's pictures ({slot: saved at}), whether the game files give it flags and a banner (its
 * own, or its model's for a copy), and whether its flags are drawn from its crest and colors (made from scratch or
 * imported without them). */
export interface TeamCrowd {
  own: Partial<Record<CrowdSlot, number>>
  game_flags: boolean
  game_banner: boolean
  drawn: boolean
}

/** A team's crowd chants: its recordings (from a package or uploaded) and whether this machine can play them. */
export interface TeamChants {
  items: TeamChant[]
  playable: boolean
}

export interface TeamChant {
  id: string
  name: string | null
  sample_id: number | null
  /** the moments of the match it plays in (its selection groups, e.g. TEAM_HIGH): the ones picked on the team page,
   * else the ones the source game played it in; none = it stays in the project and out of the game */
  groups: string[]
  size: number
  updated_at: number | null
}

export const CROWD_FLAG_SLOTS = ['crowd_flag0', 'crowd_flag1', 'crowd_flag2', 'crowd_flag3'] as const
export type CrowdSlot = (typeof CROWD_FLAG_SLOTS)[number] | 'crowd_banner'

/** A change of the main menu's item (f14mod.menus): hidden, its place on the 4 x 3 grid, its name. */
export interface MenuItemEdit {
  hidden?: boolean
  col?: number
  row?: number
  cols?: number
  rows?: number
  /** {language or '*': text} */
  title?: Record<string, string>
  /** {tileid: the page numbers shown, in order} (only the tiles that differ from the game) */
  pages?: Record<string, number[]>
  /** {page key: {language or '*': text}} */
  page_titles?: Record<string, Record<string, string>>
  /** {page number (50 on): the id of the item it does what does} of the pages the user added */
  new_pages?: Record<string, string>
}

/** What the project changed in the main menu (empty = the game's). */
export interface MenuEdits {
  tab_order?: number[]
  tabs_hidden?: number[]
  /** {panel: {language or '*': text}} */
  tab_names?: Record<string, Record<string, string>>
  items?: Record<string, MenuItemEdit>
  /** {copy item id '<panel>:<tileid>': the original item's id} */
  copies?: Record<string, string>
}

export interface MenuCell {
  col: number
  row: number
  cols: number
  rows: number
}

/** A picture of a menu item: the game's file (name) or, for an item the game animates, a picture of its own. */
export interface MenuPicture {
  slot: string
  name: string | null
  size: [number, number]
  /** the columns the game shows clearly */
  visible: [number, number]
  /** when the user's picture was saved; null = the game's */
  version: number | null
  animated?: boolean
  /** a page's own picture where the page has none in the game */
  empty?: boolean
  /** a copy's picture of its own */
  copy?: boolean
  /** what shows without a picture of its own (a copy: its original's picture) */
  fallback?: MenuPicture | null
}

/** A page of an item (the dots under it in the game, turned with RS). */
export interface MenuPage {
  /** '<tileid>.<n>' */
  key: string
  tile: string
  /** its number in the game */
  n: number
  title_key: string | null
  text: string
  destination: string
  /** the game picture it shares with other pages (null = none) */
  file: string | null
  file_slot: string | null
  shown_in_game: boolean
  /** its own picture (null = cannot have one) */
  picture: MenuPicture | null
}

export interface MenuItem {
  /** '<panel>:<first tileid>' */
  id: string
  tiles: string[]
  /** its place in the game; null = off the grid */
  cell: MenuCell | null
  hidden_in_game: boolean
  title_key: string | null
  text: string
  renamable: boolean
  destination: string
  subpanel: string | null
  pictures: MenuPicture[]
  pages: MenuPage[]
  /** a copy: the original item's id */
  copy_of?: string | null
  /** an item of Home at the place the game's continue tile takes (the last mode played): it never shows there */
  continue_place?: boolean
}

export interface MenuTab {
  panel: number
  key: string
  text: string
  is_tab: boolean
  /** a sub menu opened from an item (not in the tab bar) */
  sub: boolean
}

export interface MenuDetail {
  id: number
  tabs: MenuTab[]
  panels: Record<string, MenuItem[]>
  edits: MenuEdits
  edited: boolean
  updated_at: string | null
  grid: { columns: number; rows: number }
  tab_panels: number[]
  home: number
  /** the game's languages */
  languages: string[]
  /** the first tileid of the copies */
  copy_first: number
  /** the tileids of the game's file (a copy takes another) */
  game_tileids: number[]
}

/** {game stringid: {language: text}} of the names of the main menu's tabs and items (GET /api/menus/main/names) */
export type MenuNames = Record<string, Record<string, string>>

export interface MenuBody {
  edits: MenuEdits
  /** slot -> a new picture (base64), or null to give the item the game's again */
  pictures: Record<string, string | null>
}

/** A picture of the game's interface (f14mod.interface), named by its game path. */
export interface InterfacePicture {
  slot: string
  name: string
  /** the size the screen shows it at */
  size: [number, number]
  /** whether the game's own picture can be shown (an encrypted one cannot) */
  preview: boolean
  /** when the user's picture was saved; null = the game's */
  version: number | null
}

export interface InterfaceGroup {
  id: 'backgrounds' | 'career' | 'countries' | 'pause' | 'clubs' | 'seasons'
  pictures: InterfacePicture[]
}

/** GET /api/interface */
/** Every game patch the app knows (f14mod.project.GAME_PATCHES). */
export type GamePatch = 'custom_scoreboard' | 'close_up_heads' | 'more_substitutions' | 'bigger_bench' | 'background_sound' | 'crash_log'

/** GET /api/patches: the game patches switched on in the project. */
export interface GamePatchesDetail {
  patches: Record<GamePatch, boolean>
  edited: boolean
}

export interface InterfaceDetail {
  groups: InterfaceGroup[]
  edited: boolean
  updated_at: string | null
}

// ---- tournaments (backend f14mod.tournaments: the rules; f14api.tournament_routes) ---------------------------------

export type TournamentFormat = 'league' | 'cup' | 'stages'

/** One phase of a "groups and knockout" tournament. */
export interface TournamentStage {
  kind: 'groups' | 'knockout'
  /** groups: teams of each one */
  sizes?: number[]
  turns?: 1 | 2
  /** groups: teams of each one that go on */
  qualify?: number
  draw?: boolean
  legs?: 1 | 2
  final_legs?: 1 | 2
  third_place?: boolean
}

export interface TournamentTeams {
  mode: 'auto' | 'leagues' | 'teams'
  leagues?: number[]
  teams?: number[]
}

export interface TournamentCalendar {
  first?: string
  last?: string
  /** weekdays: 0 = Sunday */
  main?: number
  mid?: number
  spread?: boolean
  pauses?: [string, string][]
  /** one day per round, chosen by hand */
  dates?: string[]
}

export interface TournamentRules {
  format?: TournamentFormat
  /** none = international */
  country?: number
  teams?: TournamentTeams
  league?: { turns?: 1 | 2; table?: boolean; promoted?: number; relegated?: number; promotion?: number; relegation?: number }
  cup?: { legs?: 1 | 2; first_legs?: 1 | 2; final_legs?: 1 | 2; third_place?: boolean; enter?: Record<string, number> }
  stages?: TournamentStage[]
  calendar?: TournamentCalendar
  seed?: number
  trophy_from?: number
}

export interface TournamentError {
  code: string
  detail: string
}

export interface TournamentPhase {
  kind: 'league' | 'groups' | 'knockout' | 'third'
  teams: number
  sizes: number[]
  legs: number
  qualify: number
  early: boolean
  dates: string[]
}

export type TournamentPreset = 'groups_knockout' | 'two_group_phases' | 'final_group' | 'group_winners_final'

/** What some rules give today (nothing is saved). */
export interface TournamentPreview {
  teams: number
  leagues: { id: number; teams: number }[]
  phases: TournamentPhase[] | null
  error: TournamentError | null
  /** the ready-made formats for this number of teams (null: it does not fit) */
  presets: Partial<Record<TournamentPreset, TournamentStage[] | null>>
}

export interface TournamentRow extends Dated {
  id: number
  is_new: boolean
  name: string
  /** one of the game's may have other kinds (supercup, playoff) */
  format: string | null
  country_id: number | null
  country: string | null
  teams: number | null
  leagues: number[]
  first: string | null
  last: string | null
  error: TournamentError | null
  hidden: boolean
  /** one of the game's that leaves the patch: hidden, its leagues are not shown, or it depends on one that leaves */
  out?: boolean
  own_trophy: number | null
  /** the trophy of the game it shows without a picture of its own */
  trophy: number
}

export interface TournamentSettings {
  year: number
  originals: 'auto' | 'all' | 'keep'
  international_name?: Record<string, string>
}

export interface TournamentList {
  items: TournamentRow[]
  settings: TournamentSettings
  min_year: number
  max_year: number
  competitions: number
  max_competitions: number
}

/** One page of the Tournaments screen (/api/picker/tournaments): the list's page, what its header and settings show,
 * and the countries of every tournament (for the filter). */
export type TournamentPage = Page<TournamentRow> & Omit<TournamentList, 'items'> & { countries: { id: number; name: string }[] }

export interface TournamentOptions {
  countries: { id: number; name: string }[]
  leagues: { id: number; name: string; level: number | null; countries: number[]; teams: number }[]
  year: number
  default_trophy: number
}

export interface TournamentDetail extends TournamentRow, EditForm {
  year: number
  /** The teams chosen one by one, as their list shows them. */
  team_rows: TeamRow[]
  /** The tournament of the game its trophy (`trophy`) is from. */
  trophy_name: string | null
  /** What the saved rules give today. */
  preview: TournamentPreview
  /** What a tournament can be made of. */
  options: TournamentOptions
  names: NameTable
  original_names: NameTable
  saved_names: NameTable
  name_keys: string[]
  languages: string[]
}

export interface TournamentBody {
  names: NameTable
  rules?: TournamentRules
  copy_of?: number
  picture?: string
  remove_picture?: boolean
}

export type NotificationKind = 'error' | 'warning' | 'success' | 'info'
export type NotificationReadState = 'all' | 'read' | 'unread'

/** A message of the interface kept by the backend (notification center). */
export interface AppNotification {
  id: number
  kind: NotificationKind
  title: string
  description?: string | null
  created_at: string // ISO 8601
  read: boolean
  language?: string | null // interface language it was written in
}

export interface NewNotification {
  kind: NotificationKind
  title: string
  description?: string
  created_at?: string
  language?: string
}

export interface NotificationQuery {
  offset?: number
  limit?: number
  kind?: NotificationKind
  state?: NotificationReadState
}

export interface NotificationPage {
  total: number // matching the filters
  unread: number // all unread ones
  items: AppNotification[]
}

/** The given ids, or (all) every notification matching the filters except `exclude`. */
export interface NotificationSelection {
  ids?: number[]
  all?: boolean
  kind?: NotificationKind
  state?: NotificationReadState
  exclude?: number[]
}
