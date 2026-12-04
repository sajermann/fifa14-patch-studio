# Frontend

React + Vite + TypeScript + Tailwind + shadcn/ui. Code is English; the UI is translated (pt-BR and English).

- **Languages** (`src/i18n/`): flat dictionaries `pt-BR.ts` (the reference) and `en.ts` (typed: a missing key fails
  `tsc`). Components use `const { t } = useI18n()`; code outside React uses `translate()`. Backend errors are
  translated by their `code` (`apiError.<code>`). The choice is saved in the backend's settings and in the browser.
- **Lists** (`src/lib/list.tsx`): every filter, the sort and the page live in the URL (`useListState`) and go to the
  backend as they are — nothing is filtered or paged in the browser. Detail pages keep their tab in the URL too
  (`src/lib/tabs.tsx`).
- **Toasts and notifications** (`src/lib/notify.ts`): always `import { toast } from '@/lib/notify'`, never from
  `sonner` — same calls. Errors and the messages with `keep: true` (the end of a long task: import, export,
  build, install; not saving an item) also go to the notification center (bell in the header,
  `components/layout/NotificationBell.tsx`; page `/notifications`, paged and filtered by the backend; dialog in
  `components/common/notifications.tsx`), kept in `notifications.json` next to `config.json`. While the backend does
  not answer, notifications wait in the browser (`f14ps.notifications.pending`) and are sent when it comes back.
- **Pictures** (`src/components/common/pictures.tsx`): URLs carry the token of the loaded game (`?v=`), so the
  browser cache never mixes two games.
- **Editing** (`src/pages/TeamPage.tsx`): one item at a time. The form is local until **Save** (the whole item goes to
  the backend); leaving with unsaved changes asks first (`useBlocker` of the data router, `beforeunload`).
- **Dialogs**: always `components/ui/dialog.tsx`; width only through the `width` prop (`sm`, `md`, `lg`).
- **Theme** (`src/lib/theme.tsx`): light / dark / system, class `dark` on `<html>`, saved in `f14ps.theme`.

- `npm run dev` — dev server on http://localhost:5177 (proxies `/api` to the backend on port 8773).
- `npm run build` — builds `dist/`, served by the backend at `/`.
