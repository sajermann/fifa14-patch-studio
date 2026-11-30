import type { MenuCell, MenuDetail, MenuEdits, MenuItem, MenuItemEdit, MenuPage } from '@/api/types'

/** The first number of the pages the user adds (f14mod.menus.NEW_PAGE_FIRST). */
export const NEW_PAGE_FIRST = 50
/** An item and its pages shown: at most this many options when the user adds pages (f14mod.menus.MAX_OPTIONS). */
export const MAX_OPTIONS = 4

/** A name ({language or '*': text}) without its empty texts. */
export function cleanName(name: Record<string, string> | undefined): Record<string, string> {
  return Object.fromEntries(Object.entries(name ?? {}).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v))
}

/** The name the user gave, in the language the screen shows names in (its own text, else the one of every language). */
export function shownName(name: Record<string, string> | undefined, lang: string): string {
  const n = cleanName(name)
  return n[lang] ?? n['*'] ?? ''
}

/** The tab panels in the order of the bar (the user's, else the game's). */
export function tabOrder(data: MenuDetail, edits: MenuEdits): number[] {
  const game = data.tabs.filter((t) => data.tab_panels.includes(t.panel)).map((t) => t.panel)
  const own = edits.tab_order
  return own && own.length === game.length && own.every((p) => game.includes(p)) ? own : game
}

/** The tab panels hidden from the bar (the user's choice, else the game's). */
export function hiddenTabs(data: MenuDetail, edits: MenuEdits): number[] {
  return edits.tabs_hidden ?? data.tabs.filter((t) => data.tab_panels.includes(t.panel) && !t.is_tab).map((t) => t.panel)
}

/** Where an item is now (null = hidden or off the grid). */
export function cellOf(item: MenuItem, edit: MenuItemEdit | undefined): MenuCell | null {
  if (edit?.hidden || !item.cell) return null
  return {
    col: edit?.col ?? item.cell.col,
    row: edit?.row ?? item.cell.row,
    cols: edit?.cols ?? item.cell.cols,
    rows: edit?.rows ?? item.cell.rows,
  }
}

/** {tileid: page numbers} of the pages the game shows, in its order (f14mod.menus.game_pages). */
export function gamePages(item: MenuItem): Record<string, number[]> {
  const out: Record<string, number[]> = Object.fromEntries(item.pages.map((p) => [p.tile, []]))
  for (const p of item.pages) {
    out[p.tile] ??= []
    if (p.shown_in_game) out[p.tile].push(p.n)
  }
  return out
}

/** The pages of one tile of the item as the game will show them (the user's choice, else the game's). */
export function shownPages(item: MenuItem, edit: MenuItemEdit | undefined, tile: string): number[] {
  return edit?.pages?.[tile] ?? gamePages(item)[tile] ?? []
}

/** The options of an item as the game shows them: the item itself (null) and the pages of its first version shown. */
export function itemOptions(item: MenuItem, edit: MenuItemEdit | undefined): (MenuPage | null)[] {
  if (item.continue_place) return [null] // never shows: no pages (f14mod.menus.clean_edits)
  const tile = item.tiles[0]
  const pages = shownPages(item, edit, tile)
    .map((n) => item.pages.find((p) => p.tile === tile && p.n === n))
    .filter((p): p is MenuPage => !!p)
  return [null, ...pages]
}

/** The number of a new page of the item: after the ones it has, from NEW_PAGE_FIRST on. */
export function nextPage(item: MenuItem): number {
  return Math.max(NEW_PAGE_FIRST - 1, ...item.pages.map((p) => p.n)) + 1
}

/** What a copy or a new option can do what does (f14mod.menus.game_sources): an item of the game on the grid or one
 * of its pages (id: the item's id, or '<panel>:<tileid>.<n>'). */
export interface MenuSource {
  id: string
  item: MenuItem
  page: MenuPage | null
}

/** {id: source} of the game's items on the grid and their pages (the game's, not the user's). */
export function gameSources(data: MenuDetail): Record<string, MenuSource> {
  const out: Record<string, MenuSource> = {}
  for (const [panel, list] of Object.entries(data.panels))
    for (const item of list) {
      if (item.copy_of || !item.cell) continue
      out[item.id] = { id: item.id, item, page: null }
      for (const page of item.pages) if (page.n < NEW_PAGE_FIRST) out[`${panel}:${page.key}`] ??= { id: `${panel}:${page.key}`, item, page }
    }
  return out
}

/** A source's name, title key, action and game picture (a page: the picture it shares, else none). */
export function sourceLook(source: MenuSource) {
  const { item, page } = source
  if (!page)
    return { text: item.text, title_key: item.title_key, destination: item.destination, picture: item.pictures.find((p) => !p.animated && !p.copy) ?? null, size: item.pictures[0] ?? null }
  const shared = item.pictures.find((p) => p.slot === page.file_slot) ?? null
  return { text: page.text, title_key: page.title_key, destination: page.destination, picture: shared, size: shared ?? page.picture ?? item.pictures[0] ?? null }
}

/** A page added on screen and not saved yet, as the backend will give it: what the source does, its title and its
 * picture (shared, else none), and a picture of its own possible. */
export function newPage(item: MenuItem, n: number, source: MenuSource): MenuPage {
  const panel = item.id.split(':')[0]
  const tile = item.tiles[0]
  const look = sourceLook(source)
  return {
    key: `${tile}.${n}`,
    tile,
    n,
    title_key: look.title_key,
    text: look.text,
    destination: look.destination,
    file: look.picture?.name ?? null,
    file_slot: look.picture?.slot ?? null,
    shown_in_game: false,
    picture: look.size ? { slot: `page/${panel}:${tile}.${n}`, name: `studio_menu_${panel}_${tile}_${n}`, size: look.size.size, visible: look.size.visible, version: null, animated: false, empty: !look.picture } : null,
  }
}

const sameCell = (a: MenuCell, b: MenuCell) => a.col === b.col && a.row === b.row && a.cols === b.cols && a.rows === b.rows

/** A copy put on screen and not saved yet, as the backend will give it: the original's first tile with a new tileid
 * (a page's copy: a simple item made of the page, its item's size), its own picture (without one, the original's) and
 * the pages of that tile. */
export function cloneCopy(source: MenuSource, id: string): MenuItem {
  const [panel, tile] = id.split(':')
  const { item, page } = source
  if (page) {
    const look = sourceLook(source)
    const base = look.size
    return {
      ...item,
      id,
      tiles: [tile],
      hidden_in_game: false,
      copy_of: source.id,
      continue_place: false,
      title_key: look.title_key,
      text: look.text,
      renamable: !!look.title_key,
      destination: look.destination,
      subpanel: null,
      pictures: base ? [{ slot: `anim/${id}`, name: null, size: base.size, visible: base.visible, version: null, animated: false, copy: true, fallback: look.picture }] : [],
      pages: [],
    }
  }
  const base = item.pictures[0]
  return {
    ...item,
    id,
    tiles: [tile],
    hidden_in_game: false,
    copy_of: source.id,
    continue_place: false,
    pictures: base ? [{ slot: `anim/${id}`, name: null, size: base.size, visible: base.visible, version: null, animated: !!base.animated, copy: true, fallback: base }] : [],
    pages: item.pages
      .filter((p) => p.tile === item.tiles[0])
      .map((p) => ({
        ...p,
        key: `${tile}.${p.n}`,
        tile,
        picture: p.picture && { ...p.picture, slot: `page/${panel}:${tile}.${p.n}`, name: `studio_menu_${panel}_${tile}_${p.n}`, version: null },
      })),
  }
}

/** The items of a tab or sub menu as on screen: the copies taken out on screen leave, the new ones come in. */
export function panelItems(data: MenuDetail, edits: MenuEdits, panel: string): MenuItem[] {
  const copies = edits.copies ?? {}
  const shown = (data.panels[panel] ?? []).filter((it) => !it.copy_of || copies[it.id])
  const sources = gameSources(data)
  for (const [id, source] of Object.entries(copies))
    if (id.split(':')[0] === panel && !shown.some((it) => it.id === id) && sources[source]) shown.push(cloneCopy(sources[source], id))
  // the pages added on screen and not saved yet
  return shown.map((it) => {
    const added = Object.entries(edits.items?.[it.id]?.new_pages ?? {}).filter(([n, src]) => sources[src] && !it.pages.some((p) => p.tile === it.tiles[0] && p.n === Number(n)))
    return added.length ? { ...it, pages: [...it.pages, ...added.map(([n, src]) => newPage(it, Number(n), sources[src]))] } : it
  })
}

/** Every item of the menu as on screen. */
export function allItems(data: MenuDetail, edits: MenuEdits): MenuItem[] {
  return Object.keys(data.panels).flatMap((p) => panelItems(data, edits, p))
}

/** The tileid of a new copy: from data.copy_first on, one the game and the other copies do not use. */
export function nextCopyTile(data: MenuDetail, edits: MenuEdits): number {
  const used = new Set([...data.game_tileids, ...allItems(data, edits).flatMap((it) => it.tiles.map(Number))])
  let tile = data.copy_first
  while (used.has(tile)) tile++
  return tile
}

/** The first place of a tab where an item of this size fits without covering another (null = none). */
export function freePlace(data: MenuDetail, edits: MenuEdits, panel: string, cols: number, rows: number): MenuCell | null {
  const { columns, rows: gridRows } = data.grid
  const cells = panelItems(data, edits, panel).map((it) => cellOf(it, edits.items?.[it.id]))
  const taken = (c: number, r: number) => cells.some((x) => x && c >= x.col && c < x.col + x.cols && r >= x.row && r < x.row + x.rows)
  for (let row = 0; row + rows <= gridRows; row++)
    for (let col = 0; col + cols <= columns; col++) {
      let ok = true
      for (let r = row; r < row + rows && ok; r++) for (let c = col; c < col + cols && ok; c++) if (taken(c, r)) ok = false
      if (ok) return { col, row, cols, rows }
    }
  return null
}

/** Where an item goes when put at a free place of the grid: its own size from there if it fits without covering
 * another item, else that one place. */
export function placeAt(data: MenuDetail, edits: MenuEdits, panel: string, col: number, row: number, cols: number, rows: number, skip?: string): MenuCell {
  const cells = panelItems(data, edits, panel)
    .filter((it) => it.id !== skip)
    .map((it) => cellOf(it, edits.items?.[it.id]))
  const free = (c: number, r: number) => !cells.some((x) => x && c >= x.col && c < x.col + x.cols && r >= x.row && r < x.row + x.rows)
  const fits = col + cols <= data.grid.columns && row + rows <= data.grid.rows
  if (fits) {
    let ok = true
    for (let r = row; r < row + rows && ok; r++) for (let c = col; c < col + cols && ok; c++) if (!free(c, r)) ok = false
    if (ok) return { col, row, cols, rows }
  }
  return { col, row, cols: 1, rows: 1 }
}

/** Whether an item fits at this place without covering another item of the tab. */
export function fitsAt(data: MenuDetail, edits: MenuEdits, panel: string, id: string, cell: MenuCell): boolean {
  if (cell.col < 0 || cell.row < 0 || cell.col + cell.cols > data.grid.columns || cell.row + cell.rows > data.grid.rows) return false
  return !panelItems(data, edits, panel)
    .filter((it) => it.id !== id)
    .map((it) => cellOf(it, edits.items?.[it.id]))
    .some((x) => x && x.col < cell.col + cell.cols && cell.col < x.col + x.cols && x.row < cell.row + cell.rows && cell.row < x.row + x.rows)
}

/** The edits with only what changes something (as the backend keeps them: f14mod.menus.clean_edits), so the screen
 * knows whether there is something to save. */
export function cleanEdits(data: MenuDetail, edits: MenuEdits): MenuEdits {
  const out: MenuEdits = {}
  const gameOrder = tabOrder(data, {})
  const order = tabOrder(data, edits)
  if (order.join() !== gameOrder.join()) out.tab_order = order
  const gameHidden = hiddenTabs(data, {}).slice().sort()
  const hidden = hiddenTabs(data, edits).slice().sort()
  if (hidden.join() !== gameHidden.join()) out.tabs_hidden = hidden
  const names = Object.fromEntries(Object.entries(edits.tab_names ?? {}).map(([k, v]) => [k, cleanName(v)]).filter(([, v]) => Object.keys(v).length))
  if (Object.keys(names).length) out.tab_names = names
  const copies = Object.fromEntries(Object.entries(edits.copies ?? {}).filter(([id]) => allItems(data, edits).some((it) => it.id === id)))
  if (Object.keys(copies).length) out.copies = copies
  const items: Record<string, MenuItemEdit> = {}
  for (const list of Object.keys(data.panels).map((p) => panelItems(data, edits, p)))
    for (const item of list) {
      const raw = edits.items?.[item.id]
      if (!raw) continue
      // the item at the continue place keeps only its name (f14mod.menus.clean_edits)
      const e: MenuItemEdit = item.continue_place ? { title: raw.title } : raw
      const c: MenuItemEdit = {}
      if (e.hidden && !item.hidden_in_game) c.hidden = true
      const now = cellOf(item, e)
      if (item.cell && now && !c.hidden && !sameCell(now, item.cell)) Object.assign(c, now)
      const title = cleanName(e.title)
      if (Object.keys(title).length && item.renamable) c.title = title
      const game = gamePages(item)
      const pages = Object.fromEntries(
        Object.entries(e.pages ?? {}).filter(([tile, shown]) => game[tile] && shown.join() !== game[tile].join()),
      )
      if (Object.keys(pages).length) c.pages = pages
      const titled = new Set(item.pages.filter((p) => p.title_key).map((p) => p.key))
      const pageTitles = Object.fromEntries(
        Object.entries(e.page_titles ?? {})
          .filter(([k]) => titled.has(k))
          .map(([k, v]) => [k, cleanName(v)])
          .filter(([, v]) => Object.keys(v).length),
      )
      if (Object.keys(pageTitles).length) c.page_titles = pageTitles
      const shown0 = shownPages(item, e, item.tiles[0])
      const added = Object.fromEntries(Object.entries(e.new_pages ?? {}).filter(([n]) => shown0.includes(Number(n))))
      if (Object.keys(added).length) c.new_pages = added
      if (Object.keys(c).length) items[item.id] = c
    }
  if (Object.keys(items).length) out.items = items
  return out
}

/** A stable text of the edits (to compare what is on screen with what is saved). */
export function editsKey(edits: MenuEdits): string {
  const sort = (v: unknown): unknown =>
    Array.isArray(v) ? v.map(sort) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).sort(([a], [b]) => a.localeCompare(b)).map(([k, x]) => [k, sort(x)])) : v
  return JSON.stringify(sort(edits))
}

/** The places of the grid nobody uses (on the tabs: the game's arrows get lost in a hole) and the places two items
 * share that the game did not share already. */
export function gridProblems(data: MenuDetail, panel: string, edits: MenuEdits) {
  const items = panelItems(data, edits, panel)
  const { columns, rows } = data.grid
  const used = (cells: (MenuCell | null)[]) => {
    const grid = Array.from({ length: rows }, () => Array<number>(columns).fill(0))
    for (const c of cells) if (c) for (let r = c.row; r < c.row + c.rows; r++) for (let k = c.col; k < c.col + c.cols; k++) if (grid[r]) grid[r][k] = (grid[r][k] ?? 0) + 1
    return grid
  }
  const now = used(items.map((it) => cellOf(it, edits.items?.[it.id])))
  const game = used(items.map((it) => it.cell))
  let holes = 0
  let gameHoles = 0
  let overlaps = 0
  for (let r = 0; r < rows; r++)
    for (let k = 0; k < columns; k++) {
      if (!now[r][k]) holes++
      if (!game[r][k]) gameHoles++
      if (now[r][k] > Math.max(1, game[r][k])) overlaps++
    }
  return { holes: holes > gameHoles ? holes : 0, overlaps }
}
