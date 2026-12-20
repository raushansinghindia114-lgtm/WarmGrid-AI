import { useState, type FormEvent } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { ChevronRight, MapPin, Search } from 'lucide-react'
import {
  openBeds,
  interactive,
  active,
  type Site,
  type Person,
  type City,
  type Incident,
  api,
  room,
  available,
  coord,
  age,
  short,
  states,
  priorities,
  needs,
  when,
  label,
  name,
  nearby,
  pct,
  useOperation,
  useProvider,
} from './data'
import { Dialog, Stats, Badge, Select, Meter, Empty, ErrorBox } from './ui'
type Row = Site | Person | Incident
type Kind = 'requests' | 'shelters' | 'volunteers'
const titles = { requests: 'Assistance requests', shelters: 'Shelters', volunteers: 'Volunteers' }
const status = (r: Row) =>
  'availability' in r ? (available(r) ? 'Available' : 'Unavailable') : r.status
const title = (r: Row) =>
  'priority' in r ? '#' + short(r.id) : 'total_capacity' in r ? name(r) : r.name
export function filterRows(rows: Row[], text: string, filter: string, extra: string, sort: string) {
  return rows
    .filter((r) => {
      if (
        ![r.id, title(r), coord(r), 'priority' in r ? r.description : 'address' in r ? r.address : '']
          .join(' ')
          .toLowerCase()
          .includes(text.trim().toLowerCase())
      )
        return false
      if (filter === 'Active') {
        if (!('priority' in r) || !active(r)) return false
      } else if (filter && status(r) !== filter && (!('total_capacity' in r) || room(r) !== filter))
        return false
      if (!extra) return true
      if ('priority' in r)
        return extra === 'Urgent'
          ? priorities.indexOf(r.priority) < 2 && active(r)
          : r.priority === extra
      return 'accessibility' in r && r.accessibility.includes(extra)
    })
    .sort((a, b) => {
      if ('priority' in a && 'priority' in b)
        return sort === 'Priority'
          ? priorities.indexOf(a.priority) - priorities.indexOf(b.priority)
          : a.created_at.localeCompare(b.created_at) * (sort === 'Oldest' ? 1 : -1)
      if ('available_capacity' in a && 'available_capacity' in b && sort === 'Free beds')
        return openBeds(b) - openBeds(a)
      return title(a).localeCompare(title(b))
    })
}
export const paginate = <T,>(rows: T[], page: number) => rows.slice((page - 1) * 10, page * 10)
export default function Directory({ city, kind }: { city: City; kind: Kind }) {
  const local = interactive(useProvider().data?.database)
  const [params, setParams] = useSearchParams(),
    [text, setText] = useState(''),
    [page, go] = useState(1)
  const req = kind === 'requests',
    site = kind === 'shelters',
    [sort, order] = useState(req ? 'Newest' : 'Name')
  const statuses = req
    ? ['Active', ...states]
    : site
      ? ['OPEN', 'Available', 'Limited', 'FULL', 'CLOSED']
      : ['Available', 'Unavailable']
  const extras = req
    ? [...priorities, 'Urgent']
    : [...new Set(city.shelters.flatMap((s) => s.accessibility))]
  const filter = statuses.find((s) => s === params.get('status')) ?? ''
  const extra = req && params.has('urgent') ? 'Urgent' : extras.find((s) => s === params.get('extra')) ?? ''
  function updateParam(key: string, value: string) {
    const next = new URLSearchParams(params)
    if (key === 'extra') next.delete('urgent')
    if (value) next.set(key, value)
    else next.delete(key)
    setParams(next, { replace: true })
  }
  const rows = filterRows(city[kind], text, filter, extra, sort),
    selected = city[kind].find((r) => r.id === params.get('id'))
  const pages = Math.max(1, Math.ceil(rows.length / 10)),
    current = Math.min(page, pages)
  const headings = req
    ? ['Request', 'Priority', 'People', 'Location estimate', 'Waiting', 'Status']
    : site
      ? ['Shelter', 'Available beds', 'Occupancy', 'Access', 'Updated', 'Status']
      : ['Volunteer', 'Location', 'Active', 'Maximum', 'Remaining', 'Status']
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>{titles[kind]}</h1>
          <p>{rows.length} matching records · simulated Delhi directory</p>
        </div>
        <Link to={req ? '/report' : '/map'} className="btn primary">
          {req ? (local ? 'Report Assistance' : 'Try sample report') : 'Open Live Map'}
        </Link>
      </div>
      <section className="panel">
        <div className="filters pad" onChangeCapture={() => go(1)}>
          <div className="search">
            <Search />
            <input
              placeholder="Search directory"
              aria-label="Search directory"
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
          <Select
            title="Status"
            empty="All statuses"
            options={statuses}
            value={filter}
            onChange={(value) => updateParam('status', value)}
          />
          {(req || site) && (
            <Select
              title={req ? 'Priority' : 'Accessibility'}
              options={extras}
              empty={req ? 'All priorities' : 'All access'}
              value={extra}
              onChange={(value) => updateParam('extra', value)}
            />
          )}
          <Select
            title="Sort by"
            options={req ? ['Newest', 'Oldest', 'Priority'] : site ? ['Name', 'Free beds'] : ['Name']}
            value={sort}
            onChange={order}
          />
        </div>
        <div className="scroll">
          <table>
            <thead>
              <tr>
                {headings.map((h) => (
                  <th key={h}>{h}</th>
                ))}
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {paginate(rows, current).map((r) => (
                <tr key={r.id}>
                  <td>
                    <button className="text" onClick={() => updateParam('id', r.id)}>
                      {title(r)}
                    </button>
                    <small>
                      {'address' in r
                        ? r.address
                        : 'priority' in r
                          ? when(r.created_at)
                          : '#' + short(r.id)}
                    </small>
                  </td>
                  {'priority' in r ? (
                    <>
                      <td>
                        <Badge value={r.priority} />
                      </td>
                      <td>{r.people_count}</td>
                      <td>{nearby(r, city.shelters)}</td>
                      <td>{['COMPLETED', 'CANCELLED'].includes(r.status) ? '—' : age(r.created_at)}</td>
                    </>
                  ) : 'available_capacity' in r ? (
                    <>
                      <td>
                        {openBeds(r)} / {r.total_capacity}
                        {r.status === 'CLOSED' && <small>{r.available_capacity} unavailable</small>}
                      </td>
                      <td>
                        {pct(1 - r.available_capacity / r.total_capacity)}
                        <Meter value={1 - r.available_capacity / r.total_capacity} />
                      </td>
                      <td>{r.accessibility.join(', ') || '—'}</td>
                      <td>
                        {age(r.last_updated)} ago{' '}
                        {Date.now() - Date.parse(r.last_updated) > 86400000 && '· Stale'}
                      </td>
                    </>
                  ) : (
                    <>
                      <td>{coord(r)}</td>
                      <td>{r.active_assignments}</td>
                      <td>{r.max_assignments}</td>
                      <td>{r.max_assignments - r.active_assignments}</td>
                    </>
                  )}
                  <td>
                    <Badge value={status(r)} />
                  </td>
                  <td>
                    <button aria-label={'View ' + title(r)} onClick={() => updateParam('id', r.id)}>
                      <ChevronRight />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {!rows.length && <Empty>No records match these filters.</Empty>}
        <div className="bar">
          <small>
            Page {current} of {pages}
          </small>
          <div className="actions">
            <button disabled={current === 1} onClick={() => go(current - 1)}>
              Previous
            </button>
            <button disabled={current >= pages} onClick={() => go(current + 1)}>
              Next
            </button>
          </div>
        </div>
      </section>
      {selected && (
        <Details
          key={
            selected.id +
            ('last_updated' in selected
              ? selected.last_updated
              : 'updated_at' in selected
                ? selected.updated_at
                : '')
          }
          city={city}
          row={selected}
          close={() => updateParam('id', '')}
        />
      )}
    </div>
  )
}
function Details({ row: r, city, close }: { row: Row; city: City; close: () => void }) {
  const local = interactive(useProvider().data?.database)
  const op = useOperation()
  function save(e: FormEvent<HTMLFormElement>, site: Site) {
    e.preventDefault()
    const data = new FormData(e.currentTarget),
      free = Number(data.get('free')),
      state = data.get('status')
    if (
      free < 0 ||
      free > site.total_capacity - site.reserved_capacity ||
      !Number.isInteger(free) ||
      (state === 'FULL' && free !== 0) ||
      (state === 'OPEN' && free === 0)
    ) {
      e.currentTarget.reportValidity()
      return
    }
    op.run(async () => {
      await api('shelters/' + r.id, { available_capacity: free, status: state }, undefined, 'PATCH')
      close()
    }, 'Shelter updated')
  }
  const [state, setState] = useState(status(r)),
    [free, setFree] = useState('available_capacity' in r ? r.available_capacity : 0)
  return (
    <Dialog title={title(r)} close={close} drawer busy={op.pending}>
      <div className="actions">
        <Badge value={status(r)} />
        <Link to={'/map?id=' + r.id}>
          <MapPin /> View on map
        </Link>
      </div>
      <small>
        {r.id} · {coord(r)}
      </small>
      {'priority' in r ? (
        <RequestInfo r={r} city={city} close={close} />
      ) : 'address' in r ? (
        <>
          <p>
            {r.address} · {r.data_source}
          </p>
          <Stats
            items={{
              'Total beds': r.total_capacity,
              Available: openBeds(r),
              Unavailable: r.available_capacity - openBeds(r),
              'Occupied incl. reserved': r.total_capacity - r.available_capacity,
              Reserved: r.reserved_capacity,
              Facilities: r.facilities.join(', ') || '—',
              Accessibility: r.accessibility.join(', ') || '—',
              Updated: when(r.last_updated),
            }}
          />
          {local && <form onSubmit={(e) => save(e, r)} className="stack">
            <h3>Update inventory</h3>
            <label>
              Free beds
              <input
                name="free"
                type="number"
                required
                min="0"
                max={r.total_capacity - r.reserved_capacity}
                value={Number.isNaN(free) ? '' : free}
                onChange={(e) => setFree(e.target.valueAsNumber)}
              />
            </label>
            <label>
              Operational status
              <select name="status" value={state} onChange={(e) => setState(e.target.value)}>
                {['OPEN', 'FULL', 'CLOSED'].map((x) => (
                  <option key={x}>{x}</option>
                ))}
              </select>
            </label>
            <small>
              Closed shelters keep free beds unavailable. Full requires zero beds. Open requires at least
              one. Reserved beds remain protected.
            </small>
            <button
              className="primary"
              disabled={
                op.pending ||
                !Number.isInteger(free) ||
                free < 0 ||
                free > r.total_capacity - r.reserved_capacity ||
                (state === 'FULL' && free !== 0) ||
                (state === 'OPEN' && !free)
              }
            >
              Save inventory
            </button>
          </form>}
        </>
      ) : (
        <VolunteerInfo row={r} />
      )}
      <ErrorBox error={op.error} />
    </Dialog>
  )
}
function VolunteerInfo({ row: r }: { row: Person }) {
  return (
    <Stats
      items={{
        Availability: r.availability ? 'On duty' : 'Unavailable',
        Active: r.active_assignments,
        Maximum: r.max_assignments,
        Remaining: r.max_assignments - r.active_assignments,
      }}
    />
  )
}
function RequestInfo({ r, city, close }: { r: Incident; city: City; close: () => void }) {
  const local = interactive(useProvider().data?.database)
  const op = useOperation()
  const transitions: Record<string, string[]> = {
    PENDING: ['REVIEWED', 'CANCELLED'],
    REVIEWED: ['UNALLOCATED', 'CANCELLED'],
    UNALLOCATED: ['REVIEWED', 'CANCELLED'],
    ALLOCATED: ['IN_PROGRESS'],
    IN_PROGRESS: ['COMPLETED'],
  }
  const [target, setTarget] = useState('')
  return (
    <>
      <h3>{r.description}</h3>
      <small>
        Waiting · {['COMPLETED', 'CANCELLED'].includes(r.status) ? 'Closed' : age(r.created_at)}
      </small>
      <p>{needs(r)}</p>
      <Stats
        items={{
          Priority: r.priority,
          People: r.people_count,
          Shelter: name(city.shelters.find((s) => s.id === r.assigned_shelter_id)),
          Volunteer: city.volunteers.find((v) => v.id === r.assigned_volunteer_id)?.name || 'Unassigned',
          Created: when(r.created_at),
          Updated: when(r.updated_at),
          Allocation: r.allocation_id || 'None',
        }}
      />
      <h3>Request lifecycle</h3>
      <div className="actions">
        {states.slice(0, 5).map((s) => (
          <span key={s} className={'tag ' + (r.status === s ? 'reviewed' : '')}>
            {label(s)}
          </span>
        ))}
      </div>
      {local && <div className="actions">
        {transitions[r.status]?.map((t) => (
          <button key={t} onClick={() => setTarget(t)}>
            Mark {label(t)}
          </button>
        ))}
        {r.status === 'REVIEWED' && (
          <Link className="btn primary" to={'/allocation?id=' + r.id}>
            Plan allocation
          </Link>
        )}
        {r.allocation_id && ['IN_PROGRESS', 'ALLOCATED'].includes(r.status) && (
          <Link className="btn" to={'/allocation?booking=' + r.allocation_id}>
            Manage reservation
          </Link>
        )}
      </div>}
      {local && target && (
        <Dialog
          title={'Mark request ' + label(target) + '?'}
          busy={op.pending}
          close={() => setTarget('')}
        >
          <p>
            Confirm the simulated transition for #{short(r.id)}.{' '}
            {target === 'COMPLETED' && 'This releases the reserved beds.'}
          </p>
          <ErrorBox error={op.error} />
          <button
            className="primary"
            disabled={op.pending}
            onClick={() =>
              op.run(async () => {
                await api('requests/' + r.id + '/status', { status: target }, undefined, 'PATCH')
                close()
              }, 'Request updated')
            }
          >
            Confirm transition
          </button>
        </Dialog>
      )}
    </>
  )
}
