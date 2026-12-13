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

  it('loads cached recommendations without a generation request and regenerates only on explicit click', async () => {
    mockBackend({
      '/recommendations/?course_id=course-1&language=en&kind=recommendations': async () => ({
        items: [{ title: 'Cached gravity recommendation', detail: 'Revisit gravity.', source_quote: 'Gravity keeps planets in orbit.' }],
        cached: true,
      }),
      '/recommendations/': async ({ body }) => {
        expect(body.regenerate).toBe(true)
        return { items: [{ title: 'Fresh recommendation', detail: 'Practice orbits.', source_quote: 'Gravity keeps planets in orbit.' }], cached: false }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Study plan' }))
    expect(await screen.findByRole('heading', { name: 'Cached gravity recommendation' })).toBeInTheDocument()
    expect(api.mock.calls.some(([path, options]) => path === '/recommendations/' && options?.method === 'POST')).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: /Get recommendations/ }))
    expect(await screen.findByRole('heading', { name: 'Fresh recommendation' })).toBeInTheDocument()
  })

  it('automatically retries a quota-deferred request without another click or error toast', async () => {
    let attempts = 0
    mockBackend({
      '/recommendations/': async () => {
        attempts += 1
        if (attempts === 1) {
          const error = new Error('Groq is rate limited. Please retry in about 1 seconds.')
          error.code = 'rate_limited'
          error.retryAfter = 0.1
          throw error
        }
        return { items: [{ title: 'Recovered recommendation', detail: 'Practice orbits.', source_quote: 'Gravity keeps planets in orbit.' }], cached: false }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Study plan' }))
    fireEvent.click(await screen.findByRole('button', { name: /Get recommendations/ }))
    expect(await screen.findByRole('heading', { name: 'Recovered recommendation' })).toBeInTheDocument()
    expect(attempts).toBe(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('allows a different AI action while another is still running, without duplicating either', async () => {
    let resolveWeaknesses
    mockBackend({
      '/weaknesses/': async () => new Promise((resolve) => { resolveWeaknesses = resolve }),
      '/recommendations/': async () => ({ items: [{ title: 'Simultaneous recommendation', detail: 'Practice orbits.', source_quote: 'Gravity keeps planets in orbit.' }], cached: false }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Study plan' }))
    fireEvent.click(screen.getByRole('button', { name: /Analyze weaknesses/ }))
    await waitFor(() => expect(screen.getByRole('button', { name: /Get recommendations/ })).not.toBeDisabled())
    fireEvent.click(screen.getByRole('button', { name: /Get recommendations/ }))
    expect(await screen.findByRole('heading', { name: 'Simultaneous recommendation' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Analyze weaknesses/ })).toBeDisabled()
    resolveWeaknesses({ items: [{ title: 'Simultaneous weakness', detail: 'Review gravity.', source_quote: 'Gravity keeps planets in orbit.' }] })
    expect(await screen.findByRole('heading', { name: 'Simultaneous weakness' })).toBeInTheDocument()
    expect(api.mock.calls.filter(([path]) => path === '/weaknesses/')).toHaveLength(1)
    expect(api.mock.calls.filter(([path]) => path === '/recommendations/')).toHaveLength(1)
  })

  it('saves offline study pack from export center', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Export center' }))
    fireEvent.click(screen.getByRole('button', { name: /Save offline pack/i }))
    expect(await screen.findByText(/Offline pack saved/)).toBeInTheDocument()
    expect(localStorage.getItem('studypilot.offline.learner')).toContain('Physics')
  })

  const mistakeAttempt = { id: 'attempt-1', quiz_id: 'quiz-1', course_id: course.id, course_title: 'Physics', correct: 0, total: 1, wrong_count: 1, completed_at: '2026-01-02T00:00:00Z' }
  const mistakeData = {
    courses: [{ id: course.id, title: 'Physics', attempt_count: 1, wrong_count: 1, latest_attempt_id: 'attempt-1' }],
    attempts: [mistakeAttempt],
    selected_attempt: mistakeAttempt,
    wrong_items: [{
      question_index: 0, question: 'What keeps planets in orbit?', options: ['Wind', 'Gravity', 'Rain', 'Sound'],
      selected_index: 0, selected_text: 'Wind', correct_index: 1, correct_text: 'Gravity',
      explanation: 'Gravity is responsible for orbital motion.',
      source_quote: 'Gravity keeps planets in orbit.',
      recommendations: [{ kind: 'concept', title: 'Gravity', detail: 'It attracts objects.', source_quote: 'Gravity keeps planets in orbit.' }],
      diagnosis: null,
    }],
    wrong_count: 1, diagnosed_count: 0,
  }
  const mistakeOverrides = {
    '/mistake-detective/': async () => mistakeData,
    '/mistake-detective/?course_id=course-1': async () => mistakeData,
    '/mistake-detective/?attempt_id=attempt-1&course_id=course-1': async () => mistakeData,
    '/mistake-diagnosis/': async () => ({
      hypothesis: 'Wind may have seemed strong enough to hold planets.',
      misconceptions: [{ title: 'Wind', detail: 'Wind may have seemed strong enough to hold planets.', source_quote: 'Gravity keeps planets in orbit.' }],
      mistake_case_id: 'case-1', cached: false, attempt_id: 'attempt-1', question_index: 0,
    }),
    '/quiz/corrective/': async () => ({
      quiz_id: 'quiz-corrective',
      questions: [{ question: 'Which force keeps planets in orbit?', options: ['Gravity', 'Wind', 'Rain', 'Sound'] }],
    }),
  }

  it('opens Mistake Detective from the sidebar, diagnoses on demand, and launches corrective practice', async () => {
    mockBackend(mistakeOverrides)
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Mistake Detective' }))
    expect(await screen.findByRole('heading', { name: 'Mistake Detective' })).toBeInTheDocument()
    expect(screen.getByLabelText('Completed quiz attempt')).toBeInTheDocument()
    expect(screen.getByText('What keeps planets in orbit?')).toBeInTheDocument()
    expect(screen.getByText('Wind')).toBeInTheDocument()
    expect(screen.getAllByText('Gravity').length).toBeGreaterThan(0)
    expect(screen.getByText(/Gravity is responsible for orbital motion/)).toBeInTheDocument()
    expect(screen.getAllByText(/Gravity keeps planets in orbit/).length).toBeGreaterThan(0)
    expect(screen.getByText(/It attracts objects/)).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Diagnose this mistake/ }))
    expect(await screen.findByText(/Wind may have seemed strong enough/)).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/mistake-diagnosis/', expect.objectContaining({
      method: 'POST',
      body: expect.objectContaining({ course_id: 'course-1', attempt_id: 'attempt-1', question_index: 0 }),
    }))

    fireEvent.click(screen.getByRole('button', { name: /Corrective practice/ }))
    expect(await screen.findByText('Which force keeps planets in orbit?')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Practice quiz' })).toHaveAttribute('aria-selected', 'true')
  })

  it('opens the preselected attempt from Progress and from a dashboard review task', async () => {
    const result = [{ id: 'attempt-1', quiz_id: 'quiz-1', course_id: 'course-1', course_title: 'Physics', correct: 0, total: 1, answers: [0], questions: [{ question: 'What keeps planets in orbit?', options: ['Wind', 'Gravity', 'Rain', 'Sound'], correct_index: 1 }], completed_at: '2026-01-02T00:00:00Z' }]
    mockBackend({
      ...mistakeOverrides,
      '/quiz/results/': async () => ({ results: result }),
      '/dashboard/': async () => ({ profile, stats, recent_courses: [{ id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [{ id: 'attempt-1', quiz_id: 'quiz-1', course_id: 'course-1', course_title: 'Physics', correct: 0, total: 1 }] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: /Review your mistakes: Physics/ }))
    expect(await screen.findByRole('heading', { name: 'Mistake Detective' })).toBeInTheDocument()
    expect(api.mock.calls.some(([path]) => path === '/mistake-detective/?attempt_id=attempt-1&course_id=course-1')).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Progress' }))
    fireEvent.click(await screen.findByRole('button', { name: /Review mistakes in a course/ }))
    expect(await screen.findByRole('heading', { name: 'Mistake Detective' })).toBeInTheDocument()
    expect(screen.getByText('What keeps planets in orbit?')).toBeInTheDocument()
  })

  it('provides direct Mistake Detective access from inside a course', async () => {
    mockBackend({ ...mistakeOverrides, '/quiz/results/': async () => ({ results: [{ id: 'attempt-1', quiz_id: 'quiz-1', course_id: 'course-1', course_title: 'Physics', correct: 0, total: 1, answers: [0], questions: [], completed_at: '2026-01-02T00:00:00Z' }] }) })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Mistake Detective' }))
    expect(await screen.findByRole('heading', { name: 'Mistake Detective' })).toBeInTheDocument()
    expect(screen.getByText('What keeps planets in orbit?')).toBeInTheDocument()
    expect(screen.queryByLabelText('Course')).not.toBeInTheDocument()
  })

  it('learning-tool sidebar entries open their actual course tabs and modes', async () => {
    render(<App />)
    await screen.findByRole('button', { name: 'Continue learning' })
    fireEvent.click(screen.getByRole('button', { name: 'Knowledge DNA' }))
    expect(await screen.findByRole('tab', { name: 'Knowledge DNA' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Teach Back AI' }))
    expect(await screen.findByRole('tab', { name: 'AI tutor' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('button', { name: 'Teach Back' })).toHaveClass('selected')
    fireEvent.click(screen.getByRole('button', { name: 'Exam Rescue Mode' }))
    expect(screen.getByRole('button', { name: 'Exam Rescue' })).toHaveClass('selected')
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Exam Rescue')
    fireEvent.click(screen.getByRole('button', { name: 'Offline Study Pack' }))
    expect(await screen.findByRole('heading', { name: 'Available offline' })).toBeInTheDocument()
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Offline Study Pack')
    fireEvent.click(screen.getByRole('button', { name: 'Export center' }))
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Export center')
    fireEvent.click(screen.getByRole('button', { name: 'Study plan' }))
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Study plan')
  })

  it('Teach Back sidebar asks for a course when several are available, then opens Teach Back mode', async () => {
    const second = { ...course, id: 'course-2', title: 'Chemistry' }
    mockBackend({ '/courses/': async () => ({ courses: [course, second] }) })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Teach Back AI' }))
    expect(await screen.findByText(/Choose a course to continue to Teach Back AI/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    expect(await screen.findByRole('tab', { name: 'AI tutor' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('button', { name: 'Teach Back' })).toHaveClass('selected')
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Teach Back AI')
  })

  it('global AI Tutor shows the student message and typing dots immediately, streams by fallback, and collapses sources', async () => {
    let resolveTutor
    mockBackend({
      '/tutor/': async () => new Promise((resolve) => { resolveTutor = resolve }),
    })
    const { container } = render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'AI Tutor' }))
    expect(await screen.findByRole('heading', { name: 'AI Tutor' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Explain gravity across my courses' } })
    const send = screen.getByRole('button', { name: 'Send question' })
    fireEvent.click(send)
    expect(screen.getByText('Explain gravity across my courses')).toBeInTheDocument()
    expect(container.querySelector('.typing-dots')).not.toBeNull()
    fireEvent.click(send)
    await waitFor(() => expect(typeof resolveTutor).toBe('function'))
    resolveTutor({
      answer: 'Gravity attracts mass.',
      source_quote: 'Gravity keeps planets in orbit.',
      sources: [{ ref: 'S1', kind: 'course', course_id: 'course-1', course_title: 'Physics', chapter: 'Chapter 1', page: 3, excerpt: 'Gravity keeps planets in orbit.' }],
      web_sources: [], basis: 'course', web_search: { attempted: false, available: false },
    })
    expect(await screen.findByText(/Gravity attracts mass/)).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    const details = container.querySelector('details.source-ref')
    expect(details).not.toBeNull()
    expect(details.open).toBe(false)
    expect(details.querySelector('summary')?.textContent).toContain('Physics')
    expect(details.querySelector('summary')?.textContent).toContain('Page 3')
    fireEvent.click(details.querySelector('summary'))
    expect(details.open).toBe(true)
    expect(api.mock.calls.filter(([path]) => path === '/tutor/')).toHaveLength(1)
    expect(api.mock.calls.find(([path]) => path === '/tutor/')?.[1].body).toMatchObject({ scope: 'all', details: 'Explain gravity across my courses' })
  })

  it('shows the Mistake Detective workspace in French', async () => {
    const frenchProfile = { ...profile, language: 'fr' }
    mockBackend({
      ...mistakeOverrides,
      '/auth/me/': async () => frenchProfile,
      '/dashboard/': async () => ({ profile: frenchProfile, stats, recent_courses: [{ id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: "Détective d'erreurs" }))
    expect(await screen.findByRole('heading', { name: "Détective d'erreurs" })).toBeInTheDocument()
    expect(screen.getByLabelText('Tentative de quiz terminée')).toBeInTheDocument()
    expect(screen.getByText('Votre réponse')).toBeInTheDocument()
    expect(screen.getByText('Bonne réponse')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Analyser cette erreur/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Exercice correctif/ })).toBeInTheDocument()
  })

  it('shows the Mistake Detective workspace in Arabic RTL', async () => {
    const arabicProfile = { ...profile, language: 'ar' }
    mockBackend({
      ...mistakeOverrides,
      '/auth/me/': async () => arabicProfile,
      '/dashboard/': async () => ({ profile: arabicProfile, stats, recent_courses: [{ id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'محقق الأخطاء' }))
    expect(await screen.findByRole('heading', { name: 'محقق الأخطاء' })).toBeInTheDocument()
    expect(screen.getByLabelText('محاولة اختبار مكتملة')).toBeInTheDocument()
    expect(screen.getByText('إجابتك')).toBeInTheDocument()
    expect(screen.getByText('الإجابة الصحيحة')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /شخّص هذا الخطأ/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /تدريب تصحيحي/ })).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('dir', 'rtl')
  })
})
