import { Component, lazy, Suspense, useState, useEffect, type ReactNode } from 'react'
import { QueryClient, QueryClientProvider, useQuery, useQueryClient } from '@tanstack/react-query'
import { BrowserRouter, NavLink, Link, useLocation } from 'react-router-dom'
import {
  LayoutDashboard,
  Map as MapIcon,
  ClipboardList,
  House,
  Users,
  ChartNoAxesCombined,
  FlaskConical,
  Workflow,
  PanelLeft,
  Menu,
  MapPin,
  RefreshCw,
  CloudSun,
  Radio,
  CheckCircle,
  MessageSquareText,
} from 'lucide-react'
import { loadCity, Notify, api, useProvider, interactive, resetSimulation, type Weather } from './data'
import { ErrorBox, Dialog } from './ui'
import './workspace.css'
const Guide = lazy(() => import('./App'))
const Overview = lazy(() => import('./Overview'))
const LiveMap = lazy(() => import('./Map'))
const Directory = lazy(() => import('./Directory'))
const Report = lazy(() => import('./Report'))
const Engine = lazy(() => import('./Engine'))
const Recommendations = lazy(() => import('./Recommendations'))
const Analytics = lazy(() => import('./Analytics'))
const Demo = lazy(() => import('./Demo'))
const pages = [
  ['/', 'Overview', LayoutDashboard],
  ['/map', 'Live Map', MapIcon],
  ['/report', 'AI Report', MessageSquareText],
  ['/requests', 'Assistance Requests', ClipboardList],
  ['/shelters', 'Shelters', House],
  ['/volunteers', 'Volunteers', Users],
  ['/allocation', 'Allocation Engine', Workflow],
  ['/analytics', 'Analytics', ChartNoAxesCombined],
  ['/demo', 'Demo Lab', FlaskConical],
] as const
class Boundary extends Component<{ children: ReactNode }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    return this.state.failed ? (
      <div className="panel pad">
        This view could not load. <button onClick={() => location.reload()}>Reload</button>
      </div>
    ) : (
      this.props.children
    )
  }
}
function Loading() {
  return <div aria-label="Loading workspace" role="status" className="skeleton" />
}
function Shell() {
  const { pathname: rawPath, search } = useLocation(),
    pathname = rawPath.replace(/\/+$/, '') || '/',
    client = useQueryClient()
  const [compact, toggle] = useState(false),
    [mobile, open] = useState(false),
    [toast, notify] = useState('')
  const city = useQuery({ queryKey: ['city'], queryFn: loadCity, refetchInterval: 60000 })
  const health = useQuery({
    queryKey: ['health'],
    queryFn: () => api<{ status: string }>('health'),
    refetchInterval: 30000,
  })
  const provider = useProvider()
  const readOnly = !interactive(provider.data?.database)
  const sky = useQuery({
    queryKey: ['delhi'],
    queryFn: () => api<Weather>('weather?latitude=28.61&longitude=77.21&confirmed=true'),
    refetchInterval: 600000,
  })
  const w = sky.error ? undefined : sky.data
  useEffect(() => {
    open(false)
    window.scrollTo(0, 0)
  }, [pathname])
  useEffect(() => {
    if (toast) {
      const t = setTimeout(() => notify(''), 4500)
      return () => clearTimeout(t)
    }
  }, [toast])
  const [path, title] = pages.find((p) => p[0] === pathname) || pages[0]
  const nav = (
    <>
      <Link to="/" className="brand" aria-label="WarmGrid AI">
        <svg width="36" height="36" viewBox="0 0 36 36" aria-hidden="true">
          <path
            fill="#14b8a6"
            d="M2 15Q2 13 4 11L16 2Q18 1 20 2L32 11Q34 13 34 15V30Q34 34 30 34H6Q2 34 2 30Z"
          />
          <path fill="white" d="M15 10h6v7h7v6h-7v7h-6v-7H8v-6h7z" />
        </svg>
        <div>
          WarmGrid <b>AI</b>
          <small>Intelligent Winter Response</small>
        </div>
      </Link>
      <nav>
        {pages.map(([to, text, Icon], i) => (
          <div key={to}>
            {[0, 6].includes(i) && <small>{i ? 'Intelligence' : 'Operations'}</small>}
            <NavLink to={to} onClick={() => open(false)} title={text} aria-label={text}>
              <Icon />
              <span>{text}</span>
            </NavLink>
          </div>
        ))}
      </nav>
      <div className="sidebottom">
        <div
          className="signal"
          title={health.data?.status === 'ok' && !health.error ? 'API online' : 'API unavailable'}
        >
          <i className={health.data?.status === 'ok' && !health.error ? 'on' : ''} />
          <span>
            {health.isPending
              ? 'Connecting'
              : health.data?.status === 'ok' && !health.error
                ? 'API online'
                : 'API unavailable'}
          </span>
        </div>
        <div className="identity">
          <b className="avatar">SC</b>
          <span>
            Sim Coordinator<small>Simulated reviewer</small>
          </span>
        </div>
      </div>
    </>
  )
  if (pathname === '/guide')
    return (
      <>
        <Link className="block bg-teal-800 p-3 text-center text-white" to="/">
          Return to dashboard
        </Link>
        <Guide />
      </>
    )
  const d = city.data,
    independent = ['/analytics', '/demo', '/report'].includes(path)
  const needsMode = ['/demo', '/report', '/allocation'].includes(path)
  return (
    <Notify.Provider value={notify}>
      <div className={'wg ' + (compact ? 'compact' : '')}>
        <aside>{nav}</aside>
        {mobile && (
          <Dialog title="Navigation" drawer close={() => open(false)}>
            <div className="mobileNav">{nav}</div>
          </Dialog>
        )}
        <div className="content">
          <header className="appHeader">
            <button
              className="plain desk"
              aria-label="Collapse sidebar"
              onClick={() => toggle(!compact)}
            >
              <PanelLeft />
            </button>
            <button
              className="plain mobile"
              aria-label="Open navigation"
              onClick={() => open(true)}
            >
              <Menu />
            </button>
            <strong>{title}</strong>
            <Services
              verified={provider.data?.inference_access === 'verified'}
              mode={provider.error ? undefined : provider.data?.mode}
              database={provider.data?.database}
              weather={w}
              sources={d?.shelters.map((s) => s.data_source)}
              online={health.data?.status === 'ok' && !health.error}
            />
            <span className="spacer" />
            <span className="where">
              <MapPin />
              Delhi, IN
            </span>
            <span className="sky" title={w?.source || w?.reason || 'Weather unavailable'}>
              <CloudSun />
              {w?.conditions
                ? Math.round(w.conditions.temperature_c) +
                  '°C' +
                  (w.mode === 'simulated' ? ' demo' : '')
                : 'Weather unavailable'}
            </span>
            <span className="updated">
              Updated{' '}
              {city.dataUpdatedAt
                ? new Date(city.dataUpdatedAt).toLocaleTimeString('en-IN', {
                    hour: '2-digit',
                    minute: '2-digit',
                  })
                : '—'}
            </span>
            <button
              aria-label="Refresh data"
              title="Refresh data"
              disabled={city.isFetching}
              onClick={() => client.invalidateQueries()}
            >
              <RefreshCw className={city.isFetching ? 'spin' : ''} />
            </button>
            <span className="avatar" title="Sim Coordinator · Simulation">
              SC
            </span>
          </header>
          <main>
            {provider.data?.database === 'sandbox' && (
              <div className="notice bar bare">
                <span>Interactive simulation · Synthetic data only · Reservations last up to 2 hours. No real dispatch.</span>
                <button onClick={resetSimulation}>Reset simulation</button>
              </div>
            )}
            {provider.data?.database === 'public' && (
              <div className="notice">
                Read-only synthetic demo. Creating requests, reserving beds and testing transactions
                require the local workspace.
              </div>
            )}
            <Boundary key={path}>
              <Suspense fallback={<Loading />}>
                {city.error && !independent && (
                  <ErrorBox error={city.error} retry={() => city.refetch()} />
                )}
                {!independent && !d ? (
                  city.isPending ? (
                    <Loading />
                  ) : null
                ) : needsMode && provider.isPending ? (
                  <Loading />
                ) : needsMode && provider.error ? (
                  <ErrorBox error={provider.error} retry={() => provider.refetch()} />
                ) : path === '/report' && readOnly ? (
                  <Demo readOnly report enabled={provider.data?.enable_demo} />
                ) : path === '/report' ? (
                  <Report mode={provider.data?.mode} />
                ) : path === '/analytics' ? (
                  <Analytics />
                ) : path === '/demo' ? (
                  <Demo
                    readOnly={provider.data?.database !== 'local'}
                    enabled={provider.data?.enable_demo}
                  />
                ) : path === '/map' ? (
                  <LiveMap key={search} city={d!} />
                ) : path === '/allocation' && readOnly ? (
                  <Recommendations city={d!} />
                ) : path === '/allocation' ? (
                  <Engine city={d!} />
                ) : path === '/' ? (
                  <Overview city={d!} readOnly={readOnly} />
                ) : (
                  <Directory
                    key={path}
                    city={d!}
                    kind={
                      path === '/requests'
                        ? 'requests'
                        : path === '/volunteers'
                          ? 'volunteers'
                          : 'shelters'
                    }
                  />
                )}
              </Suspense>
            </Boundary>
          </main>
        </div>
        {toast && (
          <div className="toast" role="status">
            <CheckCircle />
            {toast}
          </div>
        )}
      </div>
    </Notify.Provider>
  )
}
export default function Workspace() {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 30000, retry: 1, refetchOnWindowFocus: false } },
      }),
  )
  return (
    <QueryClientProvider client={client}>
      <BrowserRouter>
        <Suspense fallback={<Loading />}>
          <Shell />
        </Suspense>
      </BrowserRouter>
    </QueryClientProvider>
  )
}
export function Services({
  verified,
  mode,
  database,
  weather: w,
  sources,
  online,
}: {
  verified?: boolean
  mode?: string
  database?: string
  weather?: Weather
  sources?: string[]
  online: boolean
}) {
  const [visible, set] = useState(false)
  const kinds = new Set(sources)
  const items = {
    'API connectivity': online ? 'Online' : 'Unavailable',
    'AI provider':
      mode === 'mock'
        ? 'Simulated · fixtures'
        : mode === 'manual'
          ? 'Manual'
          : mode === 'live'
            ? verified
              ? 'Live Amazon Bedrock · verified this session'
              : 'Bedrock configured · unverified'
            : 'Unknown',
    Weather: !w?.available
      ? 'Unavailable'
      : w.mode === 'simulated'
        ? 'Simulated'
        : w.cached
          ? 'Cached · Open-Meteo'
          : 'Live · Open-Meteo',
    'Shelter data': !kinds.size
      ? 'No records'
      : kinds.size > 1
        ? 'Mixed'
        : kinds.has('SIMULATED')
          ? 'Synthetic'
          : 'Imported',
    Database:
      database === 'sandbox' ? 'DynamoDB (isolated simulation)' :
        database === 'public' ? 'DynamoDB (read-only)' : database === 'local' ? 'Local' : 'Unknown',
  }
  return (
    <>
      <button className="sim" aria-label="Simulation service status" onClick={() => set(true)}>
        <Radio />
        Simulation
      </button>
      {visible && (
        <Dialog title="Service status" close={() => set(false)}>
          {Object.entries(items).map(([k, v]) => (
            <div className="bar bare" key={k}>
              <span>{k}</span>
              <b>{v}</b>
            </div>
          ))}
          <small>Simulated coordinator · No live dispatch</small>
        </Dialog>
      )}
    </>
  )
}
