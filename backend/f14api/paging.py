"""One page of a list built in Python (the lists that are not one SQL query: boards, equipment, fonts, formations,
the tournaments, their trophies and leagues), for their screens and their picker dialogs: the search, the filters, the order
and the page are made here, so the page asks one page at a time, as with the lists of queries._page."""
import re
from typing import Callable, Optional

from f14mod import catalog

from .queries import DEFAULT_PAGE_SIZE, PAGE_SIZES


def words(q: str) -> list[str]:
    """The words of a search, folded (no case, no accents)."""
    return catalog.fold(q).split()[:8]


def found(wanted: list[str], *texts) -> bool:
    """Every word of the search is in one of the texts (a name, an ID, a country...)."""
    hay = catalog.fold(' '.join(str(t) for t in texts if t is not None and t != ''))
    return all(w in hay for w in wanted)


def page_of(items: list, page: int, size: int) -> dict:
    """The page of `items` (already filtered and in order), shaped as queries._page's."""
    size = size if size in PAGE_SIZES else DEFAULT_PAGE_SIZE
    total = len(items)
    pages = max(1, -(-total // size))
    page = min(max(1, page), pages)
    return {'items': items[(page - 1) * size:page * size], 'total': total, 'page': page, 'size': size,
            'pages': pages}


TEXT_SORTS = ('name', 'credits', 'type', 'country', 'format')  # ascending at first, as queries._page's names; the rest descending


def _rank(row: dict) -> int:
    """The user's created items first, then the game's the project edited, then the untouched ones."""
    return 0 if row.get('is_new') else 1 if row.get('edited') else 2


def _natural(value) -> tuple:
    """A text in the order people read it ("n.2" before "n.10"), any case and accent; a number as it is."""
    if isinstance(value, (int, float)):
        return ((0, value, ''),)
    value = str(value)
    return tuple((0, int(part), '') if part.isdigit() else (1, 0, part)
                 for part in re.split(r'(\d+)', catalog.fold(value)) if part)


def sorted_page(rows: list[dict], sorts: dict[str, Callable[[dict], object]], sort: Optional[str],
                direction: Optional[str], page: int, size: int,
                own: Callable[[dict], bool] = lambda r: bool(r.get('is_new') or r.get('edited')),
                key_of: Callable[[dict], object] = lambda r: r['id'],
                expand: Optional[Callable[[list[dict]], list[dict]]] = None) -> dict:
    """A page of a whole list (filtered) in the lists' order: created, edited, then untouched, and inside each the
    column asked (`sorts`; none = as built), empty values last; texts (TEXT_SORTS) ascending at first, numbers and
    dates descending. Also `own_ids`, on every page: the keys (`key_of`) of the project's items (`own`), what the list's
    checkboxes can pick (as queries._page's). `expand`: the page's light rows (what filters and sorts) made whole
    (what a line shows), so only the page's are."""
    key = sorts.get(sort or '')
    desc = (direction or ('asc' if sort in TEXT_SORTS else 'desc')) == 'desc' if key else False
    if key:
        filled = [r for r in rows if key(r) not in (None, '')]
        filled.sort(key=lambda r: _natural(key(r)), reverse=desc)
        rows = filled + [r for r in rows if key(r) in (None, '')]
    rows = sorted(rows, key=_rank)  # stable: the column's order stays inside each group
    out = page_of(rows, page, size)
    if expand is not None:
        out['items'] = expand(out['items'])
    out.update(sort=sort if key else '', dir=('desc' if desc else 'asc') if key else '',
               own_ids=[key_of(r) for r in rows if own(r)])
    return out
