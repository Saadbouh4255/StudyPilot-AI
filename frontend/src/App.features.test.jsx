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
    expect((await screen.findAllByText('Gravity')).length).toBeGreaterThan(0)
    expect(screen.getByText(/Mastery:/)).toBeInTheDocument()
    // Interactive graph: the concept is a selectable node, no generation call on open.
    expect(screen.getByRole('button', { name: 'Gravity' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Gravity' }))
    expect((await screen.findAllByText('Attractive force.')).length).toBeGreaterThan(0)
  })

  it('switches tutor to Teach Back mode and sends teach-back request', async () => {
    mockBackend({ '/teach-back/': async ({ body }) => ({ answer: 'Can you explain why?', source_quote: 'Gravity keeps planets in orbit.', feedback: 'Good start.', follow_up_question: 'What causes orbit?', session_id: 's1', turn_count: 1, evaluation: { provisional: true } }) })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'AI tutor' }))
    fireEvent.click(screen.getByRole('button', { name: 'Teach Back' }))
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Gravity pulls objects.' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
    expect(await screen.findByText(/Feedback:/)).toBeInTheDocument()
    expect(screen.queryByText(/provisoire|provisional/i)).not.toBeInTheDocument()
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
    fireEvent.click(await screen.findByRole('button', { name: 'Study Plan & Exam Rescue' }))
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
    fireEvent.click(await screen.findByRole('button', { name: 'Study Plan & Exam Rescue' }))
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
    fireEvent.click(await screen.findByRole('button', { name: 'Study Plan & Exam Rescue' }))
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
    fireEvent.click(await screen.findByRole('button', { name: 'Study Plan & Exam Rescue' }))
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
    fireEvent.click(await screen.findByRole('button', { name: 'Export Center & Offline Pack' }))
    fireEvent.click(screen.getByRole('button', { name: /Save offline pack/i }))
    expect(await screen.findByText(/Offline pack saved/)).toBeInTheDocument()
    expect(localStorage.getItem('studypilot.offline.learner')).toContain('Physics')
  })

  const mistakeAttempt = { id: 'attempt-1', quiz_id: 'quiz-1', course_id: course.id, course_title: 'Physics', correct: 0, total: 1, wrong_count: 1, completed_at: '2026-01-02T00:00:00Z', is_corrective: false, quiz_type: 'original', quiz_title: 'Quiz 1', quiz_created_at: '2026-01-01T00:00:00Z' }
  const correctiveAttempt = { id: 'attempt-corrective', quiz_id: 'quiz-corrective', course_id: course.id, course_title: 'Physics', correct: 2, total: 4, wrong_count: 2, completed_at: '2026-01-03T00:00:00Z', is_corrective: true, quiz_type: 'corrective', quiz_title: 'Quiz 2', quiz_created_at: '2026-01-03T00:00:00Z', corrective_for: { attempt_id: 'attempt-1', question_index: 0 } }
  const mistakeData = {
    courses: [{ id: course.id, title: 'Physics', attempt_count: 2, wrong_count: 1, latest_attempt_id: 'attempt-corrective' }],
    attempts: [correctiveAttempt, mistakeAttempt],
    selected_attempt: mistakeAttempt,
    wrong_items: [{
      question_index: 0, question: 'What keeps planets in orbit?', options: ['Wind', 'Gravity', 'Rain', 'Sound'],
      selected_index: 0, selected_text: 'Wind', correct_index: 1, correct_text: 'Gravity',
      explanation: 'Gravity is responsible for orbital motion.',
      source_quote: 'Gravity keeps planets in orbit.',
      recommendations: [{ kind: 'concept', title: 'Gravity', detail: 'It attracts objects.', source_quote: 'Gravity keeps planets in orbit.' }],
      diagnosis: null, status: 'in_progress',
      corrective: { attempts: 1, best_correct: 2, best_total: 4 },
    }],
    wrong_count: 1, diagnosed_count: 0, corrected_count: 0, in_progress_count: 1, remaining_count: 1,
  }
  const mistakeOverrides = {
    '/mistake-detective/': async () => mistakeData,
    '/mistake-detective/?course_id=course-1': async () => mistakeData,
    '/mistake-detective/?attempt_id=attempt-1&course_id=course-1': async () => mistakeData,
    '/mistake-detective/?attempt_id=attempt-corrective&course_id=course-1': async () => ({ ...mistakeData, selected_attempt: correctiveAttempt }),
    '/quiz/submit/': async () => ({
      attempt_id: 'attempt-corrective', correct: 1, total: 1, answers: [0],
      questions: [{ question: 'Which force keeps planets in orbit?', options: ['Gravity', 'Wind', 'Rain', 'Sound'], correct_index: 0, explanation: 'Gravity keeps planets in orbit.' }],
      corrective_for: { attempt_id: 'attempt-1', question_index: 0, mistake_case_id: 'case-1' },
      mistake_status: 'corrected',
    }),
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

    // Status tracking: this mistake was practiced once (2/4) → in progress,
    // with corrected/remaining totals shown alongside the original tiles.
    expect(screen.getByText('In progress')).toBeInTheDocument()
    expect(screen.getByText('corrected')).toBeInTheDocument()
    expect(screen.getByText('remaining')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: /Corrective practice/ }))
    expect(await screen.findByText('Which force keeps planets in orbit?')).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Practice quiz' })).toHaveAttribute('aria-selected', 'true')
    // The practice quiz is linked to the exact original mistake.
    expect(api).toHaveBeenCalledWith('/quiz/corrective/', expect.objectContaining({
      method: 'POST',
      body: expect.objectContaining({
        course_id: 'course-1', attempt_id: 'attempt-1', question_index: 0, mistake_case_id: 'case-1',
      }),
    }))

    // Complete the corrective quiz: its own result stays visible first…
    fireEvent.click(screen.getByText('Gravity'))
    fireEvent.click(screen.getByRole('button', { name: /Submit answers/ }))
    expect(await screen.findByText(/The original mistake is now corrected/)).toBeInTheDocument()

    // …then "Back to original quiz" returns to the ORIGINAL attempt.
    fireEvent.click(screen.getByRole('button', { name: /Back to original quiz/ }))
    expect(await screen.findByRole('heading', { name: 'Mistake Detective' })).toBeInTheDocument()
    expect(await screen.findByText('What keeps planets in orbit?')).toBeInTheDocument()
    expect(api.mock.calls.some(([path]) => path === '/mistake-detective/?attempt_id=attempt-1&course_id=course-1')).toBe(true)
    // The original attempt is the selected one, not the corrective quiz.
    expect(screen.getByLabelText('Completed quiz attempt')).toHaveValue('attempt-1')
    // Selector labels show title · type · date · score for every attempt.
    expect(screen.getByRole('option', { name: /Quiz 1 · original quiz/ })).toBeInTheDocument()
    expect(screen.getByRole('option', { name: /Quiz 2 · corrective practice/ })).toBeInTheDocument()

    // Selecting the corrective attempt shows its own Back button, which
    // returns to the original attempt with its statuses preserved.
    fireEvent.change(screen.getByLabelText('Completed quiz attempt'), { target: { value: 'attempt-corrective' } })
    fireEvent.click(await screen.findByRole('button', { name: /Back to original quiz/ }))
    expect(await screen.findByText('What keeps planets in orbit?')).toBeInTheDocument()
    await waitFor(() => expect(screen.getByLabelText('Completed quiz attempt')).toHaveValue('attempt-1'))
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
    // Consolidated sidebar: one entry serves Study Plan + Exam Rescue.
    expect(screen.queryByRole('button', { name: 'Exam Rescue Mode' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Study Plan & Exam Rescue' }))
    fireEvent.click(screen.getByRole('button', { name: 'Exam Rescue' }))
    expect(screen.getByRole('button', { name: 'Exam Rescue' })).toHaveClass('selected')
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Study Plan & Exam Rescue')
    // Consolidated sidebar: one entry serves Export Center + Offline Pack.
    expect(screen.queryByRole('button', { name: 'Offline Study Pack' })).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Export Center & Offline Pack' }))
    expect(await screen.findByRole('heading', { name: 'Available offline' })).toBeInTheDocument()
    expect(document.querySelectorAll('.nav-item.active')).toHaveLength(1)
    expect(document.querySelector('.nav-item.active')?.textContent).toContain('Export Center & Offline Pack')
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

  it('tutor stream invalid_json retries twice automatically, then shows a visible retry that resends the same question', async () => {
    // Regression (2026-12-15 prod): malformed provider output failed the
    // stream instantly with no answer, no visible retry affordance.
    const encoder = new TextEncoder()
    const sse = (payload) => ({
      ok: true,
      body: {
        getReader: () => {
          let sent = false
          return {
            read: async () => {
              if (sent) return { done: true }
              sent = true
              return { done: false, value: encoder.encode(payload) }
            },
          }
        },
      },
    })
    const errorPayload = 'data: {"type":"error","code":"invalid_json","message":"The AI provider returned invalid JSON.","retry_after":0.01,"kind":null}\n\n'
    let streamCalls = 0
    const fetchMock = vi.fn(async (url) => {
      // The boot health probe also uses fetch — answer it without counting.
      if (String(url).includes('/api/health/')) return { ok: true }
      streamCalls += 1
      return sse(errorPayload)
    })
    global.fetch = fetchMock
    try {
      render(<App />)
      fireEvent.click(await screen.findByRole('button', { name: 'AI Tutor' }))
      expect(await screen.findByRole('heading', { name: 'AI Tutor' })).toBeInTheDocument()
      fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Est ce que tupel egal list' } })
      fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
      // 1 initial attempt + exactly 2 bounded auto-retries, then a visible
      // inline error with a manual retry (never an infinite loop).
      const retry = await screen.findByRole('button', { name: /Try again/ }, { timeout: 10000 })
      expect(streamCalls).toBe(3)
      expect(document.querySelector('.live-error')).not.toBeNull()
      expect(screen.getByText('Est ce que tupel egal list')).toBeInTheDocument()
      // Manual retry resends the preserved question and can succeed.
      fetchMock.mockImplementation(async (url) => {
        if (String(url).includes('/api/health/')) return { ok: true }
        streamCalls += 1
        return sse(
          'data: {"type":"delta","text":"Un tuple est immuable, une liste est mutable."}\n\ndata: {"type":"done","answer":"Un tuple est immuable, une liste est mutable.","source_quote":"","sources":[],"web_sources":[],"basis":"general","web_search":null}\n\n')
      })
      fireEvent.click(retry)
      expect(await screen.findByText(/Un tuple est immuable/)).toBeInTheDocument()
      expect(streamCalls).toBe(4)
      expect(screen.queryByRole('button', { name: /Try again/ })).not.toBeInTheDocument()
    } finally {
      delete global.fetch
    }
  }, 30000)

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

  it('upload supports all documented formats and blocks oversized files inline', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    const input = document.getElementById('course-file')
    expect(input.accept).toContain('.pdf')
    expect(input.accept).toContain('.docx')
    expect(input.accept).toContain('.pptx')
    expect(input.accept).toContain('.xlsx')
    expect(input.accept).toContain('.odt')
    expect(input.accept).toContain('.csv')
    expect(input.accept).toContain('.png')
    const huge = new File(['x'], 'huge.pdf', { type: 'application/pdf' })
    Object.defineProperty(huge, 'size', { value: 21 * 1024 * 1024 })
    fireEvent.change(input, { target: { files: [huge] } })
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('huge.pdf')
    expect(alert.textContent).toContain('20 MB')
    expect(alert.closest('main')).not.toBeNull()
    expect(screen.getByRole('button', { name: /Analyze course/ })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'Remove file' }))
    await waitFor(() => expect(screen.queryByRole('alert')).not.toBeInTheDocument())
  })

  it('unsupported file shows the supported formats and names the file', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    const input = document.getElementById('course-file')
    fireEvent.change(input, { target: { files: [new File(['x'], 'song.mp3')] } })
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('song.mp3')
    expect(alert.textContent).toContain('Word (.docx/.doc)')
    expect(alert.textContent).toContain('PowerPoint (.pptx/.ppt)')
  })

  it('failed upload keeps the chosen file and title and hides technical detail', async () => {
    mockBackend({
      '/courses/analyze/': async () => {
        const err = new Error('Groq exploded at https://api.groq.com/v1 500 tokens')
        err.code = 'corrupted_document'
        err.details = {}
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.change(document.getElementById('course-file'), {
      target: { files: [new File(['pdf-bytes'], 'MyDoc.pdf', { type: 'application/pdf' })] },
    })
    fireEvent.change(screen.getByLabelText('Course title'), { target: { value: 'Keep me' } })
    fireEvent.click(screen.getByRole('button', { name: /Analyze course/ }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('MyDoc.pdf')
    expect(alert.textContent).toContain('damaged')
    expect(alert.textContent).not.toContain('Groq')
    expect(alert.textContent).not.toContain('500')
    expect(screen.getByLabelText('Course title')).toHaveValue('Keep me')
    expect(screen.getByText('MyDoc.pdf')).toBeInTheDocument()
    expect(api.mock.calls.filter(([path]) => path === '/courses/analyze/')).toHaveLength(1)
  })

  it('shows coded server errors in French inside main content', async () => {
    const frenchProfile = { ...profile, language: 'fr' }
    mockBackend({
      '/auth/me/': async () => frenchProfile,
      '/dashboard/': async () => ({ profile: frenchProfile, stats, recent_courses: [], recent_results: [] }),
      '/weaknesses/': async () => {
        const err = new Error('Groq exploded 500')
        err.code = 'unsupported_format'
        err.details = { formats: 'PDF, Word (.docx/.doc), PowerPoint (.pptx/.ppt)', max_file_mb: 20, max_chars: 1000000, max_units: 500 }
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Plan d’étude et révision d’urgence' }))
    fireEvent.click(await screen.findByRole('button', { name: /Analyser les points faibles/ }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('format pris en charge')
    expect(alert.textContent).toContain('Word (.docx/.doc)')
    expect(alert.textContent).not.toContain('Groq')
    expect(alert.closest('main')).not.toBeNull()
  })

  it('Google import explains itself in English when unavailable', async () => {
    mockBackend({
      '/courses/analyze/': async () => {
        const err = new Error('google_not_configured on server')
        err.code = 'google_not_configured'
        err.details = {}
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.change(document.getElementById('drive-url'), {
      target: { value: 'https://docs.google.com/document/d/abcdefghijklmnop123456/edit' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Google import is not available')
    expect(alert.textContent).toContain('Export your document')
    expect(alert.textContent).not.toContain('google_not_configured')
  })

  it('daily limit message in Arabic shows a retry time only from the provider delay', async () => {
    const arabicProfile = { ...profile, language: 'ar' }
    mockBackend({
      '/auth/me/': async () => arabicProfile,
      '/dashboard/': async () => ({ profile: arabicProfile, stats, recent_courses: [], recent_results: [] }),
      '/weaknesses/': async () => {
        const err = new Error('daily limit reached on server')
        err.code = 'quota_exceeded'
        err.kind = 'daily'
        err.retryAfter = 3600
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'خطة الدراسة والإنقاذ قبل الامتحان' }))
    fireEvent.click(await screen.findByRole('button', { name: /حلّل نقاط الضعف/ }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('الخدمة اليومي')
    expect(alert.textContent).toMatch(/\d{1,2}:\d{2}/)
    expect(alert.closest('main')).not.toBeNull()
  })

  it('daily rate limit surfaces immediately without 30-second retry polling', async () => {
    // Regression: a provider daily 429 (rate_limited + kind=daily +
    // retry in ~600s) was retried every 30s by task(), spamming
    // POST /api/knowledge-dna/ with repeated 429s. It must surface once.
    let dnaCalls = 0
    mockBackend({
      '/courses/course-1/knowledge-dna/': async () => ({ course_id: 'course-1', concepts: [] }),
      '/knowledge-dna/': async () => {
        dnaCalls += 1
        const err = new Error('Groq is rate limited. Please retry in about 3600 seconds.')
        err.code = 'rate_limited'
        err.kind = 'daily'
        err.retryAfter = 3600
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Knowledge DNA' }))
    fireEvent.click(await screen.findByRole('button', { name: /Generate Knowledge DNA/ }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toMatch(/\d{1,2}:\d{2}/)
    // Give any (buggy) retry timer a chance to fire, then assert single call.
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(dnaCalls).toBe(1)
  })

  it('quiz progress shows the automatic resume wait while quota recovers', async () => {
    mockBackend({
      '/courses/': async () => ({ courses: [{ ...course, quizzes: [{ id: 'existing-q', questions: [{ question: 'Old question?', options: ['a', 'b', 'c', 'd'], correct_index: 0, explanation: 'Old.', source_quote: 'Gravity keeps planets in orbit.' }] }] }] }),
      '\/quiz/generate/': async () => ({ job_id: 'job-q1', status: 'queued', generated_count: 0, requested_count: 30 }),
      '/quiz/generate/job-q1/status/': async () => ({
        status: 'queued', generated_count: 3, requested_count: 30, next_attempt_in: 42, cancellable: true,
      }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
    fireEvent.click(screen.getByRole('button', { name: 'Custom' }))
    fireEvent.click(screen.getByRole('button', { name: /Generate a new quiz/i }))
    expect(await screen.findByText(/resumes automatically in about 42 seconds/, {}, { timeout: 6000 })).toBeInTheDocument()
    expect(screen.getByText(/3 of 30 ready/)).toBeInTheDocument()
  })

  it('Smart Quiz hides counts and finalizes with available questions after 60 seconds', async () => {
    const realNow = Date.now
    let now = realNow()
    const dateSpy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      mockBackend({
        '/quiz/generate/': async () => ({ job_id: 'job-s1', status: 'queued', generated_count: 0, requested_count: 30, smart: true }),
        '/quiz/generate/job-s1/status/': async () => ({
          status: 'processing', generated_count: 5, requested_count: 30, next_attempt_in: 0, cancellable: true, smart: true,
        }),
        '/quiz/generate/job-s1/finalize/': async () => ({
          job_id: 'job-s1', status: 'ready', quiz_id: 'quiz-fin', generated_count: 5, requested_count: 30, smart: true,
          questions: [{ question: 'Finalized smart question?', options: ['Gravity', 'Wind', 'Sound', 'Light'], correct_index: 0, explanation: 'Gravity.', source_quote: 'Gravity keeps planets in orbit.' }],
        }),
      })
      render(<App />)
      fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
      fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
      fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
      fireEvent.click(screen.getByRole('button', { name: /Generate a new quiz/i }))
      // Smart mode: animation only, never the internal planned count.
      await waitFor(() => expect(screen.getByText(/Preparing your questions/)).toBeInTheDocument(), { timeout: 6000 })
      expect(screen.queryByText(/of 30 ready/)).not.toBeInTheDocument()
      now += 61000
      expect(await screen.findByText('Finalized smart question?', {}, { timeout: 8000 })).toBeInTheDocument()
      expect(api.mock.calls.filter(([path]) => path === '/quiz/generate/job-s1/finalize/')).toHaveLength(1)
    } finally { dateSpy.mockRestore() }
  })

  it('Smart Quiz deadline anchors to job creation, not mount time', async () => {
    // Regression: returning to the quiz tab restarted the 60s timer
    // (startedAt = mount time), hiding the ready/finalize choice for
    // another full minute. The deadline must derive from created_at.
    const realNow = Date.now
    const now = realNow()
    const dateSpy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    try {
      const createdAt = new Date(now - 70000).toISOString()
      mockBackend({
        '/quiz/generate/': async () => ({ job_id: 'job-s2', status: 'queued', generated_count: 5, requested_count: 30, smart: true, created_at: createdAt }),
        '/quiz/generate/job-s2/status/': async () => ({
          status: 'processing', generated_count: 5, requested_count: 30, next_attempt_in: 0, cancellable: true, smart: true, created_at: createdAt,
        }),
        '/quiz/generate/job-s2/finalize/': async () => ({
          job_id: 'job-s2', status: 'ready', quiz_id: 'quiz-fin2', generated_count: 5, requested_count: 30, smart: true,
          questions: [{ question: 'Anchored deadline question?', options: ['Gravity', 'Wind', 'Sound', 'Light'], correct_index: 0, explanation: 'Gravity.', source_quote: 'Gravity keeps planets in orbit.' }],
        }),
      })
      render(<App />)
      fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
      fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
      fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
      fireEvent.click(screen.getByRole('button', { name: /Generate a new quiz/i }))
      // Deadline already passed at mount: finalize fires without waiting.
      expect(await screen.findByText('Anchored deadline question?', {}, { timeout: 8000 })).toBeInTheDocument()
      expect(api.mock.calls.filter(([path]) => path === '/quiz/generate/job-s2/finalize/')).toHaveLength(1)
    } finally { dateSpy.mockRestore() }
  })

  it('returning to the quiz tab does not regenerate when a stored quiz exists after refresh', async () => {
    // Regression: QuizPanel auto-generated on mount against stale
    // courses state (quiz finalized while away), duplicating AI calls.
    let coursesCalls = 0
    mockBackend({
      '/courses/': async () => {
        coursesCalls += 1
        const quizzes = coursesCalls >= 2
          ? [{ id: 'stored-q', questions: [{ question: 'Stored question?', options: ['Gravity', 'Wind', 'Sound', 'Light'], correct_index: 0, explanation: 'Gravity.', source_quote: 'Gravity keeps planets in orbit.' }] }]
          : []
        return { courses: [{ ...course, quizzes }] }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
    expect(await screen.findByText('Stored question?')).toBeInTheDocument()
    expect(api.mock.calls.filter(([path]) => path === '/quiz/generate/')).toHaveLength(0)
  })

  it('Manual Quiz offers start-with-available or keep waiting after 60 seconds', async () => {
    const realNow = Date.now
    let now = realNow()
    const dateSpy = vi.spyOn(Date, 'now').mockImplementation(() => now)
    let phase = 'waiting-choice'
    try {
      mockBackend({
        '/courses/': async () => ({ courses: [{ ...course, quizzes: [{ id: 'existing-q', questions: [{ question: 'Old question?', options: ['a', 'b', 'c', 'd'], correct_index: 0, explanation: 'Old.', source_quote: 'Gravity keeps planets in orbit.' }] }] }] }),
      '\/quiz/generate/': async () => ({ job_id: 'job-m1', status: 'queued', generated_count: 0, requested_count: 30 }),
        '/quiz/generate/job-m1/status/': async () => (phase === 'waiting-choice'
          ? { status: 'processing', generated_count: 18, requested_count: 30, next_attempt_in: 0, cancellable: true }
          : {
            status: 'ready', generated_count: 30, requested_count: 30, next_attempt_in: 0, cancellable: false, quiz_id: 'quiz-m1',
            questions: [{ question: 'Completed manual question?', options: ['Gravity', 'Wind', 'Sound', 'Light'], correct_index: 0, explanation: 'Gravity.', source_quote: 'Gravity keeps planets in orbit.' }],
          }),
      })
      render(<App />)
      fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
      fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
      fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
      fireEvent.click(screen.getByRole('button', { name: 'Custom' }))
      fireEvent.click(screen.getByRole('button', { name: /Generate a new quiz/i }))
      expect(await screen.findByText(/0 of 30 ready/, {}, { timeout: 6000 })).toBeInTheDocument()
      now += 61000
      const startBtn = await screen.findByRole('button', { name: 'Start with 18 questions' }, { timeout: 8000 })
      expect(startBtn).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Continue waiting' })).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: 'Continue waiting' }))
      phase = 'done'
      expect(await screen.findByText('Completed manual question?', {}, { timeout: 8000 })).toBeInTheDocument()
    } finally { dateSpy.mockRestore() }
  }, 20000)

  it('Knowledge DNA opens without a generation request and shows a skeleton while generating', async () => {
    let resolveGenerate
    let generated = false
    mockBackend({
      '/courses/course-1/knowledge-dna/': async () => (generated
        ? { course_id: 'course-1', concepts: [{ id: 'c1', title: 'Gravity', detail: 'Mass attracts mass.', source_quote: 'Gravity keeps planets in orbit.', mastery: { category: 'unassessed', evidence_count: 0, observed_correct: 0 }, relations: [] }] }
        : { course_id: 'course-1', concepts: [] }),
      '/knowledge-dna/': async () => new Promise((resolve) => {
        resolveGenerate = () => { generated = true; resolve({ concepts: [] }) }
      }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Knowledge DNA' }))
    // Opening the tab is a pure read: no generation request, no waiting.
    expect(await screen.findByText(/No Knowledge DNA yet/)).toBeInTheDocument()
    expect(api.mock.calls.filter(([path]) => path === '/knowledge-dna/')).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: /Generate Knowledge DNA/ }))
    // The mapping skeleton covers the whole generation wait.
    expect(await screen.findByText(/Mapping your concepts/)).toBeInTheDocument()
    resolveGenerate()
    expect((await screen.findAllByText('Gravity')).length).toBeGreaterThan(0)
    // No quiz evidence yet: mastery inference explains what is missing.
    expect(screen.getByText(/Mastery levels appear after you complete a quiz/)).toBeInTheDocument()
    expect(api.mock.calls.filter(([path]) => path === '/knowledge-dna/')).toHaveLength(1)
  })

  it('resumable quiz banner offers start-with-available and applies finalized questions', async () => {
    // Regression (2026-12-17 iPhone): a failed/resumable job only offered
    // "Resume", which could loop on the same quota error, while saved
    // questions stayed hidden until navigating away and back.
    mockBackend({
      '/quiz/generate/': async () => ({ job_id: 'job-r1', status: 'queued', generated_count: 5, requested_count: 20 }),
      '/quiz/generate/job-r1/status/': async () => ({ status: 'failed', generated_count: 5, requested_count: 20, resumable: true, cancellable: false, error: 'Daily quota exhausted' }),
      '/quiz/generate/job-r1/finalize/': async () => ({
        status: 'ready', quiz_id: 'quiz-r1', generated_count: 5, requested_count: 20,
        questions: [{ question: 'Saved partial question?', options: ['a', 'b', 'c', 'd'], correct_index: 0, explanation: 'Gravity.', source_quote: 'Gravity keeps planets in orbit.' }],
      }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
    const start = await screen.findByRole('button', { name: 'Start with 5 questions' }, { timeout: 9000 })
    fireEvent.click(start)
    expect(await screen.findByText('Saved partial question?')).toBeInTheDocument()
  }, 20000)

  it('Knowledge DNA reloads on tab re-entry so quiz mastery updates without page reload', async () => {
    let calls = 0
    mockBackend({
      '/courses/course-1/knowledge-dna/': async () => {
        calls += 1
        return { course_id: 'course-1', concepts: [{ id: 'c1', title: 'Gravity', detail: 'Mass attracts mass.', source_quote: 'Gravity keeps planets in orbit.', mastery: { category: 'unassessed', evidence_count: 0, observed_correct: 0 }, relations: [] }] }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Knowledge DNA' }))
    expect((await screen.findAllByText('Gravity')).length).toBeGreaterThan(0)
    const afterFirst = calls
    fireEvent.click(screen.getByRole('tab', { name: 'AI tutor' }))
    fireEvent.click(screen.getByRole('tab', { name: 'Knowledge DNA' }))
    await waitFor(() => expect(calls).toBeGreaterThan(afterFirst))
  })

  it('AI Tutor attaches a document, shows a chip, and removes it', async () => {
    mockBackend({
      '/tutor/attachments/': async (options = {}) => (options.method === 'POST'
        ? { id: 'att-1', title: 'notes.txt', format: 'txt', chars: 42 }
        : { items: [] }),
      '/tutor/attachments/att-1/': async () => ({ ok: true }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'AI Tutor' }))
    expect(await screen.findByRole('heading', { name: 'AI Tutor' })).toBeInTheDocument()
    fireEvent.change(document.getElementById('tutor-attach'), {
      target: { files: [new File(['hello'], 'notes.txt', { type: 'text/plain' })] },
    })
    expect(await screen.findByText('notes.txt')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Remove notes.txt' }))
    await waitFor(() => expect(screen.queryByText('notes.txt')).not.toBeInTheDocument())
    expect(api.mock.calls.filter(([path, o]) => path.startsWith('/tutor/attachments/') && o?.method === 'DELETE')).toHaveLength(1)
  })

  it('tutor sources label slides and rows', async () => {
    let resolveTutor
    mockBackend({ '/tutor/': async () => new Promise((resolve) => { resolveTutor = resolve }) })
    const { container } = render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'AI Tutor' }))
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Deck question?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
    await waitFor(() => expect(typeof resolveTutor).toBe('function'))
    resolveTutor({
      answer: 'Slide answer.',
      source_quote: 'Orbit text.',
      sources: [{ ref: 'S1', kind: 'course', course_id: 'course-1', course_title: 'Deck', unit: 'slide', page: 2, row: 5, excerpt: 'Orbit text.' }],
      web_sources: [], basis: 'course', web_search: { attempted: false, available: false },
    })
    expect(await screen.findByText(/Slide answer/)).toBeInTheDocument()
    const summary = container.querySelector('details.source-ref summary')
    expect(summary.textContent).toContain('Slide 2')
    expect(summary.textContent).toContain('Row 5')
  })
})
