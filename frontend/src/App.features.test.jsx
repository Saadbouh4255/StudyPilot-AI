import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from './App.jsx'
import { api, downloadReport } from './api'

vi.mock('./api', () => ({ api: vi.fn(), downloadReport: vi.fn() }))

const profile = { username: 'learner', language: 'en', goals: 'Master physics', subjects: ['Science'], study_minutes: 30, onboarded: true }
const course = { id: 'course-1', title: 'Physics', created_at: '2026-01-01T00:00:00Z',
  analysis: { summary: 'Gravity keeps planets in orbit.', source_quote: 'Gravity keeps planets in orbit.',
    concepts: [{ title: 'Gravity', detail: 'It attracts objects.', source_quote: 'Gravity keeps planets in orbit.' }],
    revision_notes: [{ title: 'Orbit', detail: 'Revise gravity.', source_quote: 'Gravity keeps planets in orbit.' }] },
  quizzes: [] }
const stats = { xp: 20, level: 1, next_level_xp: 80, streak: 1, courses: 1, quizzes_completed: 0, correct_answers: 0, total_answers: 0, accuracy: 0, badges: [] }

function mockBackend(overrides = {}) {
  api.mockImplementation(async (path, options = {}) => {
    if (overrides[path]) return overrides[path](options)
    if (path === '/auth/csrf/') return { ok: true }
    if (path === '/auth/me/') return profile
    if (path === '/status/') return { mode: 'live' }
    if (path === '/courses/') return { courses: [course] }
    if (path === '/dashboard/') return { profile, stats, recent_courses: [{ id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [] }
    if (path === '/quiz/results/') return { results: [] }
    if (path === '/conversations/') return { conversations: [] }
    if (path.startsWith('/courses/course-1/knowledge-dna/')) return { course_id: 'course-1', concepts: [{ id: 'c1', title: 'Gravity', detail: 'Attractive force.', source_quote: 'Gravity keeps planets in orbit.', mastery: { category: 'unassessed', evidence_count: 0, observed_correct: 0 }, relations: [] }] }
    throw new Error(`Unexpected request: ${path}`)
  })
}

beforeEach(() => { vi.clearAllMocks(); mockBackend(); localStorage.clear() })
afterEach(cleanup)

describe('Phase C-G UI integration', () => {
  it('shows Knowledge DNA tab and loads concepts', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(await screen.findByRole('tab', { name: 'Knowledge DNA' }))
    expect(await screen.findByText('Gravity')).toBeInTheDocument()
    expect(screen.getByText(/Mastery:/)).toBeInTheDocument()
  })

  it('switches tutor to Teach Back mode and sends teach-back request', async () => {
    mockBackend({ '/teach-back/': async ({ body }) => ({ answer: 'Can you explain why?', source_quote: 'Gravity keeps planets in orbit.', feedback: 'Good start.', follow_up_question: 'What causes orbit?', session_id: 's1', turn_count: 1, evaluation: { provisional: true } }) })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'AI tutor' }))
    fireEvent.click(screen.getByRole('button', { name: 'Teach Back' }))
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Gravity pulls objects.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
    expect(await screen.findByText(/Feedback \(provisional\):/)).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/teach-back/', expect.objectContaining({ method: 'POST' }))
  })

  it('renders tutor math, tables and code without raw symbols', async () => {
    mockBackend({ '/tutor/': async () => ({ answer: 'Le résultat est $x^2 + 1$ pour tout x.\n\nComparaison rapide\n| x | y |\n|---|---|\n| 1 | 2 |\n\n```python\nprint(x)\n```', source_quote: 'Gravity keeps planets in orbit.' }) })
    const { container } = render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'AI tutor' }))
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Explain the formula?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
    await screen.findByText(/Le résultat est/)
    await waitFor(() => expect(container.querySelector('.katex')).not.toBeNull())
    expect(container.querySelector('.math')?.textContent).toContain('x')
    expect(container.querySelector('table.rich-table')).not.toBeNull()
    expect(screen.getByText('Comparaison rapide')).toBeInTheDocument()
    expect(container.querySelector('.code-block')).not.toBeNull()
    expect(container.querySelector('.chat-content')?.textContent).not.toContain('$x')
  })

  it('shows Exam Rescue mode and creates exam rescue plan', async () => {
    mockBackend({ '/exam-rescue/': async () => ({ exam_plan_id: 'p1', exam_at: '2026-12-20T09:00:00Z', timezone: 'UTC', available_minutes: 60, tasks: [{ task_type: 'review', duration_minutes: 30, status: 'pending' }] }) })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Study plan' }))
    fireEvent.click(screen.getByRole('button', { name: 'Exam Rescue' }))
    fireEvent.change(screen.getByLabelText('Exam date and time'), { target: { value: '2026-12-20T09:00' } })
    fireEvent.click(screen.getByRole('button', { name: /Create Exam Rescue plan/i }))
    expect(await screen.findByText(/Exam Rescue plan/)).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/exam-rescue/', expect.objectContaining({ method: 'POST' }))
  })

  it('saves offline study pack from export center', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Export center' }))
    fireEvent.click(screen.getByRole('button', { name: /Save offline pack/i }))
    expect(await screen.findByText(/Offline pack saved/)).toBeInTheDocument()
    expect(localStorage.getItem('studypilot.offline.learner')).toContain('Physics')
  })
})
