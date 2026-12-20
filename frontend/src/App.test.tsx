import { render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import App from './App'

afterEach(() => {
  vi.unstubAllEnvs()
})

it('explains all three roles and links to the prototype overview', async () => {
  vi.stubEnv('VITE_API_BASE_URL', '')
  const fetchHealth = vi.fn().mockResolvedValue(Response.json({ status: 'ok' }))
  vi.stubGlobal('fetch', fetchHealth)
  render(<App />)

  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(/Warmth when it.*matters most/)
  expect(screen.getByText(/Prototype only/)).toBeVisible()
  for (const role of ['Citizens', 'Volunteers', 'NGO administrators']) {
    expect(screen.getByRole('heading', { name: role })).toBeVisible()
  }
  expect(screen.getByRole('link', { name: 'Explore roles' })).toHaveAttribute('href', '#roles')
  expect(screen.getByRole('region', { name: 'A role for everyone' })).toHaveAttribute('id', 'roles')
  expect(await screen.findByText('API online')).toBeVisible()
  expect(fetchHealth).toHaveBeenCalledWith('/health', expect.anything())
})

it('checks the configured API when the guide is on a separate host', async () => {
  vi.stubEnv('VITE_API_BASE_URL', 'https://api.example.test/api/v1/')
  const check = vi.fn().mockResolvedValue(Response.json({ status: 'ok' }))
  vi.stubGlobal('fetch', check)
  render(<App />)
  expect(await screen.findByText('API online')).toBeVisible()
  expect(check).toHaveBeenCalledWith('https://api.example.test/api/v1/health', expect.anything())
})

it('keeps the page readable when the API is unreachable', async () => {
  vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')))
  render(<App />)

  expect(await screen.findByText('API unavailable')).toBeVisible()
  expect(screen.getByRole('heading', { name: 'How it works' })).toBeVisible()
})

it('does not treat an unexpected health response as success', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(Response.json({ status: 'unknown' })))
  render(<App />)

  expect(await screen.findByText('API unavailable')).toBeVisible()
})
