import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { Navigate, Outlet, RouterProvider, createBrowserRouter } from 'react-router-dom'
import { Toaster } from '@/components/ui/sonner'
import { TooltipProvider } from '@/components/ui/tooltip'
import { api } from '@/api/client'
import { AppShell, RequireGame } from '@/components/layout/AppShell'
import { LoadingBlock } from '@/components/layout/LoadingBlock'
import { I18nProvider, onLanguageChange, useI18n } from '@/i18n'
import { flushNotifications, onNotificationsChanged } from '@/lib/notify'
import { ThemeProvider } from '@/lib/theme'
import { AdboardPage } from '@/pages/AdboardPage'
import { AdboardsPage } from '@/pages/AdboardsPage'
import { InterfacePage } from '@/pages/InterfacePage'
import { PatchesPage } from '@/pages/PatchesPage'
import { MenusPage } from '@/pages/MenusPage'
import { FormationPage } from '@/pages/FormationPage'
import { FormationsPage } from '@/pages/FormationsPage'
import { BallPage } from '@/pages/BallPage'
import { BallsPage } from '@/pages/BallsPage'
import { BootPage } from '@/pages/BootPage'
import { BootsPage } from '@/pages/BootsPage'
import { EyePage } from '@/pages/EyePage'
import { EyesPage } from '@/pages/EyesPage'
import { FontsPage, NameFontPage, NumberFontPage } from '@/pages/FontPages'
import { HairListPage } from '@/pages/HairListPage'
import { HairPage } from '@/pages/HairPage'
import { BeardsPage } from '@/pages/BeardsPage'
import { BeardPage } from '@/pages/BeardPage'
import { GlovePage } from '@/pages/GlovePage'
import { GlovesPage } from '@/pages/GlovesPage'
import { ImportPage } from '@/pages/ImportPage'
import { CountriesPage } from '@/pages/CountriesPage'
import { CountryPage } from '@/pages/CountryPage'
import { LeaguePage } from '@/pages/LeaguePage'
import { StadiumPage } from '@/pages/StadiumPage'
import { StadiumsPage } from '@/pages/StadiumsPage'
import { LeaguesPage } from '@/pages/LeaguesPage'
import { TournamentPage } from '@/pages/TournamentPage'
import { TournamentsPage } from '@/pages/TournamentsPage'
import { PatchPage } from '@/pages/PatchPage'
import { PlayerPage } from '@/pages/PlayerPage'
import { PlayersPage } from '@/pages/PlayersPage'
import { NotificationsPage } from '@/pages/NotificationsPage'
import { SettingsPage } from '@/pages/SettingsPage'
import { SetupPage } from '@/pages/SetupPage'
import { TeamPage } from '@/pages/TeamPage'
import { TeamsPage } from '@/pages/TeamsPage'
import { useStatus } from '@/state/queries'

const queryClient = new QueryClient({ defaultOptions: { queries: { refetchOnWindowFocus: false, retry: 1 } } })

/** The interface language saved in the backend wins when the app opens; the first choice is saved there, and so is
 * every switch (sidebar menu or Settings): the names shown follow it (the names language defaults to the interface's),
 * so everything is fetched again. */
function LanguageSync() {
  const { lang, setLang } = useI18n()
  const config = useStatus().data?.config
  const applied = useRef(false)
  useEffect(() => {
    if (!config || applied.current) return
    applied.current = true
    if (config.language && config.language !== lang) setLang(config.language)
    else if (!config.language) void api.saveSettings({ language: lang }).then(() => queryClient.invalidateQueries()).catch(() => undefined)
  }, [config, lang, setLang])
  useEffect(
    () =>
      onLanguageChange((next) => {
        void api
          .saveSettings({ language: next })
          .then(() => queryClient.invalidateQueries())
          .catch(() => undefined)
      }),
    [],
  )
  return null
}

/** The bell and the notifications page refresh whenever a toast reaches the backend; the ones queued while the
 * backend was down are sent as soon as the app talks to it again. */
function NotificationsSync() {
  useEffect(() => {
    void flushNotifications()
    return onNotificationsChanged(() => void queryClient.invalidateQueries({ queryKey: ['notifications'] }))
  }, [])
  return null
}

/** First run (no usable game, or the notice not accepted): nothing else opens before the setup screen. */
function Gate() {
  const { data: status } = useStatus()
  if (!status)
    return (
      <div className="p-8">
        <LoadingBlock />
      </div>
    )
  if (status.setup.required) return <SetupPage status={status} />
  return <Outlet />
}

/** The setup screen opened from the Settings (to change the game folder). */
function SetupRoute() {
  const status = useStatus().data
  return status ? <SetupPage status={status} /> : null
}

// a data router: the edit screens can hold the user back when there are unsaved changes (useBlocker)
const router = createBrowserRouter([
  {
    element: <Gate />,
    children: [
      { path: 'setup', element: <SetupRoute /> },
      {
        element: <AppShell />,
        children: [
          { index: true, element: <Navigate to="/teams" replace /> },
          { path: 'settings', element: <SettingsPage /> },
          { path: 'notifications', element: <NotificationsPage /> },
      {
        element: <RequireGame />,
        children: [
          { path: 'countries', element: <CountriesPage /> },
          { path: 'countries/:id', element: <CountryPage /> },
          { path: 'leagues', element: <LeaguesPage /> },
          { path: 'leagues/:id', element: <LeaguePage /> },
          { path: 'tournaments', element: <TournamentsPage /> },
          { path: 'tournaments/:id', element: <TournamentPage /> },
          { path: 'stadiums', element: <StadiumsPage /> },
          { path: 'stadiums/:id', element: <StadiumPage /> },
          { path: 'adboards', element: <AdboardsPage /> },
          { path: 'adboards/:id', element: <AdboardPage /> },
          { path: 'formations', element: <FormationsPage /> },
          { path: 'formations/:id', element: <FormationPage /> },
          { path: 'boots', element: <BootsPage /> },
          { path: 'boots/:id', element: <BootPage /> },
          { path: 'gloves', element: <GlovesPage /> },
          { path: 'gloves/:id', element: <GlovePage /> },
          { path: 'eyes', element: <EyesPage /> },
          { path: 'eyes/:id', element: <EyePage /> },
          { path: 'hair', element: <HairListPage /> },
          { path: 'hair/:id', element: <HairPage /> },
          { path: 'beards', element: <BeardsPage /> },
          { path: 'beards/:id', element: <BeardPage /> },
          { path: 'fonts', element: <FontsPage /> },
          { path: 'fonts/number/:id', element: <NumberFontPage /> },
          { path: 'fonts/name/:id', element: <NameFontPage /> },
          { path: 'balls', element: <BallsPage /> },
          { path: 'balls/:id', element: <BallPage /> },
          { path: 'teams', element: <TeamsPage /> },
          { path: 'teams/:id', element: <TeamPage /> },
          { path: 'players', element: <PlayersPage /> },
          { path: 'players/:id', element: <PlayerPage /> },
          { path: 'menus', element: <MenusPage /> },
          { path: 'interface', element: <InterfacePage /> },
          { path: 'patches', element: <PatchesPage /> },
          { path: 'import', element: <ImportPage /> },
          { path: 'patch', element: <PatchPage /> },
            ],
          },
          { path: '*', element: <Navigate to="/" replace /> },
        ],
      },
    ],
  },
])

export default function App() {
  return (
    <ThemeProvider>
      <I18nProvider>
        <QueryClientProvider client={queryClient}>
          <TooltipProvider>
            <LanguageSync />
            <NotificationsSync />
            <RouterProvider router={router} />
            <Toaster richColors position="bottom-right" />
          </TooltipProvider>
        </QueryClientProvider>
      </I18nProvider>
    </ThemeProvider>
  )
}
