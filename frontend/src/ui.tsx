import { useEffect, useRef, type ReactNode } from 'react'
import { X, AlertCircle } from 'lucide-react'
import { label, APIError } from './data'
export function Badge({ value }: { value: string }) {
  return <span className={'tag ' + value.toLowerCase()}>{label(value)}</span>
}
export function ErrorBox({ error, retry }: { error: Error | null; retry?: () => void }) {
  if (!error) return null
  return (
    <div role="alert" className="error">
      <AlertCircle size={17} />
      <span>
        {error instanceof APIError && error.status === 409 ? 'Conflict · ' : ''}
        {error.message}
      </span>
      {retry && <button onClick={retry}>Retry</button>}
    </div>
  )
}
export function Dialog({
  title,
  close,
  children,
  drawer = false,
  busy = false,
}: {
  title: string
  close: () => void
  children: ReactNode
  drawer?: boolean
  busy?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = ref.current!
    d.showModal()
    return () => d.close()
  }, [])
  return (
    <dialog
      aria-label={title}
      className={drawer ? 'drawer' : ''}
      ref={ref}
      onCancel={(e) => {
        e.preventDefault()
        if (!busy) close()
      }}
    >
      <div className="bar">
        <h2>{title}</h2>
        <button disabled={busy} aria-label="Close" onClick={close}>
          <X />
        </button>
      </div>
      <div className="pad stack">{children}</div>
    </dialog>
  )
}
export function Select({
  title,
  value,
  onChange,
  options,
  empty,
  disabled,
}: {
  disabled?: boolean
  title: string
  value: string
  onChange: (s: string) => void
  options: readonly string[]
  empty?: string
}) {
  return (
    <select
      disabled={disabled}
      aria-label={title}
      value={value}
      onChange={(e) => onChange(e.target.value)}
    >
      {empty && <option value="">{empty}</option>}
      {options.map((x) => (
        <option key={x} value={x}>
          {label(x)}
        </option>
      ))}
    </select>
  )
}
export function Meter({ value }: { value: number }) {
  return (
    <div className="meter">
      <i
        style={{
          width: Math.min(100, value * 100) + '%',
          background: value >= 1 ? '#dc2626' : value > 0.8 ? '#d97706' : undefined,
        }}
      />
    </div>
  )
}
export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>
}
export function Stats({ items }: { items: Record<string, ReactNode> }) {
  return (
    <dl className="stats">
      {Object.entries(items).map(([k, v]) => (
        <div key={k}>
          <dt>{k}</dt>
          <dd>{v}</dd>
        </div>
      ))}
    </dl>
  )
}
