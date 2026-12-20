import { useEffect, useState } from 'react'

const states = {
  checking: { label: 'Checking API', color: 'bg-slate-400' },
  online: { label: 'API online', color: 'bg-emerald-500' },
  offline: { label: 'API unavailable', color: 'bg-amber-500' },
}

export default function ApiStatus() {
  const [status, setStatus] = useState<keyof typeof states>('checking')

  useEffect(() => {
    const controller = new AbortController()
    const timeout = window.setTimeout(() => controller.abort(), 5000)
    let mounted = true

    async function checkHealth() {
      try {
        const base = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, '') ?? ''
        const response = await fetch(base + '/health', { signal: controller.signal })
        const healthy = response.ok && (await response.json()).status === 'ok'
        if (mounted) setStatus(healthy ? 'online' : 'offline')
      } catch {
        if (mounted) setStatus('offline')
      } finally {
        window.clearTimeout(timeout)
      }
    }

    void checkHealth()
    return () => {
      mounted = false
      window.clearTimeout(timeout)
      controller.abort()
    }
  }, [])

  return (
    <span role="status" className="flex items-center gap-2.5 text-xs font-bold text-slate-600 sm:text-sm">
      <span className={`size-2 rounded-full ring-4 ring-black/5 ${states[status].color}`} />
      {states[status].label}
    </span>
  )
}
