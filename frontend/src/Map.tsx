import { useState, useEffect, useMemo, useCallback } from 'react'
import { useSearchParams } from 'react-router-dom'
import { MapContainer, TileLayer, Marker, Polyline, useMap, useMapEvents } from 'react-leaflet'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import 'leaflet.markercluster'
import 'leaflet.markercluster/dist/MarkerCluster.css'
import { Crosshair, Maximize, Minimize, Layers } from 'lucide-react'
import {
  type City,
  type Point,
  type Pair,
  priorities,
  room,
  openBeds,
  available,
  needs,
  active,
  name,
  short,
  label,
  when,
  pct,
} from './data'
import { Select } from './ui'

const delhi: L.LatLngTuple = [28.61, 77.21]
const pos = (p: Point): L.LatLngTuple => [p.latitude, p.longitude]
const colors: Record<string, string> = {
  Available: '#14965b',
  Limited: '#c77c08',
  Full: '#d83838',
  Closed: '#64748b',
  HIGH: '#ea7b17',
  CRITICAL: '#dd343e',
  MEDIUM: '#9556c8',
  LOW: '#64748b',
  Volunteer: '#2563eb',
}
export function markers(c: City) {
  return [
    ...c.shelters.map((s) => ({
      type: 'shelters',
      id: s.id,
      title: name(s),
      state: room(s),
      point: pos(s),
      details: [
        s.address,
        openBeds(s) +
          ' / ' +
          s.total_capacity +
          ' available · ' +
          (s.available_capacity - openBeds(s)) +
          ' unavailable · ' +
          pct(1 - s.available_capacity / s.total_capacity) +
          ' occupied',
        'Facilities · ' + (s.facilities.join(', ') || 'None listed'),
        'Access · ' + (s.accessibility.join(', ') || 'None listed'),
        s.status + ' · ' + s.data_source,
        when(s.last_updated) + ' IST',
      ],
    })),
    ...c.requests.map((r) => ({
      type: 'requests',
      id: r.id,
      title: 'Request #' + short(r.id),
      state: r.priority,
      point: pos(r),
      details: [
        r.people_count + (r.people_count === 1 ? ' person · ' : ' people · ') + label(r.status),
        needs(r),
        r.description,
      ],
    })),
    ...c.volunteers.map((v) => ({
      type: 'volunteers',
      id: v.id,
      title: v.name,
      state: 'Volunteer',
      point: pos(v),
      details: [
        available(v) ? 'Available' : 'Unavailable',
        v.active_assignments + ' / ' + v.max_assignments + ' assignments',
      ],
    })),
  ]
}
type Pin = ReturnType<typeof markers>[number]
function icon(pin: Pin) {
  const shape =
    pin.type === 'requests'
      ? '<path d="M12 2 23 21H1Z" fill="white"/><path d="M12 9v5m0 2v2" stroke="currentColor" stroke-width="2.5"/>'
      : pin.type === 'shelters'
        ? '<path fill="white" d="M2 11 12 2l10 9v10h-7v-7H9v7H2Z"/>'
        : '<circle fill="white" cx="12" cy="7" r="5"/><path fill="white" d="M2 22q0-15 20 0Z"/>'
  return L.divIcon({
    className: '',
    iconSize: [26, 26],
    html:
      '<span class="pin ' +
      pin.type +
      '" style="background:' +
      colors[pin.state] +
      ';color:' +
      colors[pin.state] +
      '"><svg viewBox="0 0 24 24">' +
      shape +
      '</svg></span>',
  })
}
function fit(map: L.Map, points: L.LatLngTuple[]) {
  map.invalidateSize()
  if (points.length)
    map.fitBounds(L.latLngBounds(points), { padding: [26, 26], maxZoom: 14, animate: false })
  else map.setView(delhi, 11)
}
function Pins({
  pins,
  focus,
  reset,
  full,
  cluster,
}: {
  pins: Pin[]
  focus: string
  reset: number
  full: boolean
  cluster: boolean
}) {
  const map = useMap()
  useEffect(() => {
    const group = cluster
      ? L.markerClusterGroup({
          maxClusterRadius: 28,
          showCoverageOnHover: false,
          disableClusteringAtZoom: 15,
          iconCreateFunction: (g) =>
            L.divIcon({ className: 'cluster', iconSize: [30, 30], html: String(g.getChildCount()) }),
        })
      : L.layerGroup()
    const target = pins.find((p) => p.id === focus)
    fit(map, target ? [target.point] : pins.map((p) => p.point))
    for (const pin of pins) {
      const el = document.createElement('div')
      const title = document.createElement('strong')
      title.textContent = pin.title + ' · ' + label(pin.state)
      el.append(title)
      pin.details.filter(Boolean).forEach((text) => {
        const line = document.createElement('div')
        line.textContent = text
        el.append(line)
      })
      const a = document.createElement('a')
      a.href = '/' + pin.type + '?id=' + pin.id
      a.textContent = pin.type === 'requests' ? 'Review request' : 'View details'
      el.append(a)
      const m = L.marker(pin.point, { icon: icon(pin), title: pin.title, alt: pin.title }).bindPopup(
        el,
        { offset: [0, -6] },
      )
      m.on('popupopen', () => m.getElement()?.classList.add('selected')).on('popupclose', () =>
        m.getElement()?.classList.remove('selected'),
      )
      group.addLayer(m)
    }
    group.addTo(map)
    if (target)
      group.eachLayer((m) => {
        if (
          m instanceof L.Marker &&
          m.options.title === target.title &&
          m.getLatLng().equals(target.point)
        )
          m.openPopup()
      })
    return () => {
      group.remove()
    }
  }, [pins, map, focus, reset, full, cluster])
  return null
}
function Base() {
  const [fail, failed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [slow, setSlow] = useState(false)
  const map = useMap()
  useEffect(() => {
    if (!loading) return
    const timer = window.setTimeout(() => setSlow(true), 8000)
    return () => window.clearTimeout(timer)
  }, [loading])
  useEffect(() => {
    const obs = new ResizeObserver(() => map.invalidateSize())
    obs.observe(map.getContainer())
    return () => obs.disconnect()
  }, [map])
  return (
    <>
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        eventHandlers={{
          tileerror: () => failed(true),
          loading: () => {
            failed(false)
            setLoading(true)
          },
          load: () => {
            setLoading(false)
            setSlow(false)
          },
        }}
      />
      {!fail && loading && slow && (
        <span role="status" className="tileError">Map tiles are loading slowly</span>
      )}
      {fail && (
        <span className="tileError">Map tiles unavailable · zoom or reset the view to retry</span>
      )}
    </>
  )
}
function Locate({ select }: { select: (p: Point) => void }) {
  useMapEvents({
    click: (e) => select({ latitude: +e.latlng.lat.toFixed(5), longitude: +e.latlng.lng.toFixed(5) }),
  })
  return null
}
export function Picker({ point, select }: { point?: Point; select: (p: Point) => void }) {
  return (
    <MapContainer
      fadeAnimation={false}
      center={point ? pos(point) : delhi}
      zoom={11}
      style={{ height: 300 }}
    >
      <Base />
      <Locate select={select} />
      {point && (
        <Marker position={pos(point)} icon={L.divIcon({ className: 'chosen', iconSize: [22, 22] })} />
      )}
    </MapContainer>
  )
}
export function CityMap({
  city,
  small = false,
  pairs,
}: {
  city: City
  small?: boolean
  pairs?: Pick<Pair, 'request_id' | 'shelter_id'>[]
}) {
  const [params] = useSearchParams(),
    [focus, setFocus] = useState(small ? '' : params.get('id') || ''),
    [full, setFull] = useState(false),
    [reset, rerender] = useState(0)
  const [layers, setLayers] = useState(['shelters', 'requests', ...(!small ? ['volunteers'] : [])]),
    [search, setSearch] = useState(''),
    [priority, setPriority] = useState(''),
    [status, setStatus] = useState('')
  const pins = useMemo(
    () =>
      markers(city).filter((p) => {
        if (pairs) return pairs.some((a) => a.request_id === p.id || a.shelter_id === p.id)
        if (focus === p.id) return true
        if (
          !layers.includes(p.type) ||
          ![p.title, p.id, ...p.details].join(' ').toLowerCase().includes(search.toLowerCase())
        )
          return false
        if (p.type === 'requests')
          return (
            (!priority || p.state === priority) && city.requests.some((r) => r.id === p.id && active(r))
          )
        return !status || p.state === status || (p.type === 'volunteers' && p.details[0] === status)
      }),
    [city, pairs, focus, layers, priority, search, status],
  )
  const resetView = useCallback(() => {
    setFocus('')
    rerender((n) => n + 1)
  }, [])
  useEffect(() => {
    function exit(e: KeyboardEvent) {
      if (e.key === 'Escape') setFull(false)
    }
    window.addEventListener('keydown', exit)
    return () => window.removeEventListener('keydown', exit)
  }, [])
  return (
    <div className={'mapBox ' + (full ? 'full ' : '') + (small ? 'mini' : '')}>
      {!small && !pairs && (
        <div className="filters pad" onChangeCapture={() => setFocus('')}>
          <input
            aria-label="Search map"
            placeholder="Search locations or IDs"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
          <Select
            title="Priority"
            empty="All priorities"
            options={priorities}
            value={priority}
            onChange={setPriority}
          />
          <Select
            title="Availability"
            empty="All availability"
            options={['Available', 'Limited', 'Full', 'Closed', 'Unavailable']}
            value={status}
            onChange={setStatus}
          />
          {['shelters', 'requests', 'volunteers'].map((l) => (
            <label className="check" key={l}>
              <input
                type="checkbox"
                checked={layers.includes(l)}
                onChange={() =>
                  setLayers(layers.includes(l) ? layers.filter((x) => x !== l) : [...layers, l])
                }
              />
              {label(l)}
            </label>
          ))}
        </div>
      )}
      <div className="mapCanvas">
        <MapContainer
          fadeAnimation={false}
          center={delhi}
          zoom={11}
          zoomSnap={0.25}
          scrollWheelZoom={!small}
          style={{ height: '100%' }}
        >
          <Base />
          <Pins pins={pins} focus={focus} reset={reset} full={full} cluster={!pairs && !focus} />
          {pairs?.map((a) => {
            const r = city.requests.find((x) => x.id === a.request_id),
              s = city.shelters.find((x) => x.id === a.shelter_id)
            return r && s ? (
              <Polyline
                key={r.id}
                positions={[pos(r), pos(s)]}
                pathOptions={{ color: '#0f766e', weight: 4, dashArray: '6 4' }}
              />
            ) : null
          })}
        </MapContainer>
        <div className="mapTools">
          <button aria-label="Reset map view" onClick={resetView}>
            <Crosshair />
          </button>
          <button aria-label="Toggle fullscreen" onClick={() => setFull(!full)}>
            {full ? <Minimize /> : <Maximize />}
          </button>
        </div>
        {!pins.length && <div className="tileError">No matching locations</div>}
      </div>
      <div className="legend">
        <Layers />
        {[
          'Available',
          'Limited',
          'Full',
          'Closed',
          ...priorities,
          ...(small || pairs ? [] : ['Volunteer']),
        ].map((k) => (
          <span key={k}>
            <i
              className={k === 'Requests' || priorities.includes(k) ? 'triangle' : ''}
              style={{ background: colors[k] || '#db4950' }}
            />
            {label(k)}
            {k === 'CRITICAL' ? ' request' : ''}
          </span>
        ))}
        {pairs && <strong>Proposed straight lines · no road routing</strong>}
      </div>
    </div>
  )
}
export default function LiveMap({ city }: { city: City }) {
  return (
    <div className="stack">
      <div className="heading">
        <div>
          <h1>Live map</h1>
          <p>Simulated Delhi inventory · active requests · limited means 20% or fewer free beds</p>
        </div>
      </div>
      <section className="panel">
        <CityMap city={city} />
      </section>
    </div>
  )
}
