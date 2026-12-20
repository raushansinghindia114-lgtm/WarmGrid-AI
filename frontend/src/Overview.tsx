import { Link } from 'react-router-dom'
import {
  ClipboardList,
  BedDouble,
  Users,
  TriangleAlert,
  Plus,
  Workflow,
  ArrowUpRight,
  ChevronRight,
  Clock3,
  MapPin,
  FlaskConical,
  Map as MapIcon,
  ListOrdered,
} from 'lucide-react'
import { PieChart, Pie, Cell, BarChart, Bar, Tooltip, XAxis, ResponsiveContainer } from 'recharts'
import {
  openBeds,
  count,
  when,
  queue,
  nearby,
  short,
  age,
  needs,
  pct,
  name,
  label,
  type City,
} from './data'
import { Badge, Empty } from './ui'
import { CityMap } from './Map'
export function overviewData(city: City) {
  const rows = queue(city.requests),
    s = city.summary
  return {
    rows,
    urgent: rows.filter((r) => ['CRITICAL', 'HIGH'].includes(r.priority)).length,
    used: s.occupied_capacity,
    status: Object.entries(s.requests_by_status)
      .map(([key, value]) => ({ name: label(key), value }))
      .filter((x) => x.value),
  }
}
const colors = ['#0d9488', '#4f83e5', '#f59e0b', '#8b5cf6', '#16a34a', '#db657a', '#94a3b8']
export default function Overview({ city, readOnly }: { city: City; readOnly?: boolean }) {
  const { summary: s } = city,
    { urgent, rows, status, used } = overviewData(city)
  const cards = [
    [
      'Active requests',
      rows.length,
      ClipboardList,
      s.total_requests + ' total requests',
      '/requests?status=Active',
      'teal',
    ],
    [
      'Available beds',
      s.available_capacity,
      BedDouble,
      s.total_capacity.toLocaleString('en-US') + ' total beds',
      '/shelters?status=OPEN',
      'blue',
    ],
    [
      'Available volunteers',
      s.available_volunteers,
      Users,
      s.total_volunteers + ' registered',
      '/volunteers?status=Available',
      'violet',
    ],
    ['Urgent requests', urgent, TriangleAlert, 'Critical & high priority', '/requests?urgent=1', 'red'],
  ] as const
  const chart = city.shelters
    .slice()
    .sort((a, b) => b.total_capacity - a.total_capacity)
    .slice(0, 6)
    .map((x) => ({
      name: name(x).replace(' Winter Centre', ''),
      Occupied: x.total_capacity - x.available_capacity,
      Available: openBeds(x),
      Unavailable: x.available_capacity - openBeds(x),
    }))
  const recent = city.allocations
    .slice()
    .sort((a, b) => b.created_at.localeCompare(a.created_at))
    .slice(0, 5)
  return (
    <div className="stack overview">
      <div className="heading">
        <div>
          <h1>Response overview</h1>
          <p>
            Delhi, India ·{' '}
            {new Date().toLocaleDateString('en-IN', {
              weekday: 'long',
              day: 'numeric',
              month: 'long',
              year: 'numeric',
              timeZone: 'Asia/Kolkata',
            })}
          </p>
        </div>
        <div className="actions">
          <Link className="btn" to={readOnly ? '/analytics' : '/allocation'}>
            <Workflow />
            {readOnly ? 'Compare strategies' : 'Run Optimization'}
          </Link>
          <Link className="btn primary" to="/report">
            <Plus />
            {readOnly ? 'Try sample report' : 'Report Assistance'}
          </Link>
        </div>
      </div>
      <div className="kpis">
        {cards.map(([title, value, Icon, sub, to, color]) => (
          <Link className={'panel kpi ' + color} to={to} key={title}>
            <div>
              <span>{title}</span>
              <strong>{value.toLocaleString('en-US')}</strong>
              <small>{sub}</small>
            </div>
            <b>
              <Icon />
            </b>
          </Link>
        ))}
      </div>
      <div className="split">
        <section className="panel mapCard">
          <div className="bar">
            <h2>
              <MapIcon />
              Response map
            </h2>
            <Link to="/map">
              Open Live Map <ArrowUpRight />
            </Link>
          </div>
          <CityMap city={city} small />
        </section>
        <section className="panel queue">
          <div className="bar">
            <h2>
              <ListOrdered />
              Priority queue
            </h2>
            <Link to="/requests">
              View all <ChevronRight />
            </Link>
          </div>
          {rows.slice(0, 4).map((r) => (
            <Link
              className="queueRow"
              to={'/requests?id=' + r.id}
              key={r.id}
              aria-label={'Review ' + short(r.id)}
            >
              <div>
                <div className="flexrow">
                  <Badge value={r.priority} />
                  <b>#{short(r.id)}</b>
                  <small>
                    <Clock3 />
                    {age(r.created_at)}
                  </small>
                </div>
                <strong>
                  <MapPin />
                  {nearby(r, city.shelters)}
                </strong>
                <p>
                  {r.people_count} {r.people_count === 1 ? 'person' : 'people'} · {needs(r)}
                </p>
              </div>
              <ChevronRight />
            </Link>
          ))}
          {!rows.length && <Empty>No active requests</Empty>}
        </section>
      </div>
      <div className="split charts">
        <section className="panel">
          <div className="bar">
            <h2>Shelter occupancy</h2>
            <small>6 largest shelters</small>
          </div>
          <div className="pad">
            <div className="inventory">
              <b>
                {pct(used / (s.total_capacity || 1))} occupied · {count(s.total_capacity)} total
              </b>
              <span>
                Occupied {count(used)} (incl. {s.reserved_capacity} reserved)
              </span>
              <span>Available {count(s.available_capacity)}</span>
              <span>Unavailable {count(s.unavailable_capacity)}</span>
            </div>
            <ResponsiveContainer width="100%" height={185}>
              <BarChart data={chart}>
                <XAxis dataKey="name" fontSize={11} axisLine={false} tickLine={false} />
                <Tooltip />
                <Bar
                  isAnimationActive={false}
                  dataKey="Occupied"
                  stackId="a"
                  fill="#0d9488"
                  maxBarSize={43}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="Available"
                  stackId="a"
                  fill="#ccece9"
                  radius={[5, 5, 0, 0]}
                  maxBarSize={43}
                />
                <Bar
                  isAnimationActive={false}
                  dataKey="Unavailable"
                  stackId="a"
                  fill="#94a3b8"
                  maxBarSize={43}
                />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
        <section className="panel">
          <div className="bar">
            <h2>Request status</h2>
          </div>
          <div className="donut pad">
            <PieChart width={145} height={160}>
              <Pie
                isAnimationActive={false}
                data={status}
                dataKey="value"
                innerRadius={47}
                outerRadius={66}
              >
                {status.map((x, i) => (
                  <Cell key={x.name} fill={colors[i]} />
                ))}
              </Pie>
              <Tooltip />
            </PieChart>
            <div>
              {status.map((x, i) => (
                <p key={x.name}>
                  <i style={{ background: colors[i] }} />
                  {x.name} <b>{x.value}</b>
                </p>
              ))}
            </div>
          </div>
        </section>
      </div>
      <section className="panel">
        <div className="bar">
          <h2>Recent allocation activity</h2>
          <Link to="/demo">
            <FlaskConical />
            {readOnly ? 'Open Demo Lab' : 'Run Demo'}
          </Link>
        </div>
        {recent.map((a) => (
          <div className="bar" key={a.id}>
            <Link to={'/requests?id=' + a.request_id}>#{short(a.request_id)}</Link>
            <span>
              {name(city.shelters.find((s) => s.id === a.shelter_id))}
              <small>
                Created {when(a.created_at)} IST · {a.distance_km.toFixed(1)} km
              </small>
            </span>
            <Badge value={a.status} />
          </div>
        ))}
        {!recent.length && <Empty>No allocation activity yet.</Empty>}
      </section>
    </div>
  )
}
