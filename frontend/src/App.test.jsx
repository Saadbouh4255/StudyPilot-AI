import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import App from './App.jsx'
import { api, downloadReport } from './api'
import { existsSync, readFileSync } from 'node:fs'
import { join } from 'node:path'

vi.mock('./api', () => ({ api: vi.fn(), downloadReport: vi.fn() }))

const profile = { username: 'learner', language: 'en', goals: 'Master physics',
  subjects: ['Science'], study_minutes: 30, onboarded: true }
const course = { id: 'course-1', title: 'Physics', created_at: '2026-01-01T00:00:00Z',
  analysis: { summary: 'Gravity keeps planets in orbit.',
    source_quote: 'Gravity keeps planets in orbit.',
    concepts: [{ title: 'Gravity', detail: 'It attracts objects.', source_quote: 'Gravity keeps planets in orbit.' }],
    revision_notes: [{ title: 'Orbit', detail: 'Revise gravity.', source_quote: 'Gravity keeps planets in orbit.' }] },
  quizzes: [] }
const stats = { xp: 20, level: 1, next_level_xp: 80, streak: 1, courses: 1,
  quizzes_completed: 0, correct_answers: 0, total_answers: 0, accuracy: 0, badges: [] }

function mockBackend(overrides = {}) {
  api.mockImplementation(async (path, options = {}) => {
    if (overrides[path]) return overrides[path](options)
    if (path === '/auth/csrf/') return { ok: true }
    if (path === '/auth/me/') return profile
    if (path === '/status/') return { mode: 'live' }
    if (path === '/courses/') return { courses: [course] }
    if (path === '/dashboard/') return { profile, stats, recent_courses: [
      { id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [] }
    if (path === '/quiz/results/') return { results: [] }
    if (path === '/conversations/') return { conversations: [] }
    if (path.startsWith('/search/')) return { results: [
      { type: 'notes', course_id: course.id, title: course.title, snippet: 'Revise gravity.', relevance: 2 }] }
    throw new Error(`Unexpected request: ${path}`)
  })
}

beforeEach(() => { vi.clearAllMocks(); mockBackend() })
afterEach(cleanup)

describe('StudyPilot interface', () => {
  it('has accessible navigation, keyboard search and relevant clickable search results', async () => {
    render(<App />)
    expect(await screen.findByRole('heading', { name: /Welcome back, learner/i })).toBeInTheDocument()
    expect(screen.getByRole('navigation')).toBeInTheDocument()
    fireEvent.keyDown(window, { key: '/' })
    const search = await screen.findByRole('searchbox', { name: /Search your learning materials/i })
    expect(search).toHaveFocus()
    fireEvent.change(search, { target: { value: 'gravity' } })
    fireEvent.click(within(screen.getByRole('search')).getByRole('button', { name: /^Search$/ }))
    expect(await screen.findByRole('button', { name: /notes Physics Revise gravity/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /notes Physics Revise gravity/i }))
    expect(await screen.findByRole('tab', { name: 'Revision notes' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Revision notes' }), { key: 'ArrowRight' })
    expect(screen.getByRole('tab', { name: 'Practice quiz' })).toHaveAttribute('aria-selected', 'true')
  })

  it('completes first-login onboarding and personalizes the dashboard', async () => {
    const newbie = { ...profile, onboarded: false, goals: '', subjects: [] }
    mockBackend({
      '/auth/me/': async () => newbie,
      '/onboarding/': async () => profile,
    })
    render(<App />)
    expect(await screen.findByRole('heading', { name: /Great things start with/i })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Let's begin/i }))
    fireEvent.change(await screen.findByLabelText('Your learning goals'), { target: { value: 'Master physics' } })
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
    fireEvent.click(await screen.findByLabelText('Science'))
    fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
    fireEvent.change(await screen.findByLabelText('Preferred language'), { target: { value: 'fr' } })
    fireEvent.change(screen.getByLabelText('Time available each day'), { target: { value: '45' } })
    fireEvent.click(screen.getByRole('button', { name: /Open my dashboard/i }))
    await waitFor(() => expect(api).toHaveBeenCalledWith('/onboarding/', {
      method: 'POST', body: { goals: 'Master physics', language: 'fr', subjects: ['Science'], study_minutes: 45 },
    }))
    expect(await screen.findByRole('heading', { name: /Welcome back, learner/i })).toBeInTheDocument()
  })

  it('onboarding step changes release focus and reset scroll (iOS first-entry scroll freeze)', async () => {
    // Regression (2026-12-15): on iOS Safari, advancing while the goals
    // textarea / selects still hold focus could leave the next step
    // unscrollable until Back+forward. Navigation must blur first, reset
    // scroll to top, and never leave a body scroll lock behind.
    const newbie = { ...profile, onboarded: false, goals: '', subjects: [] }
    mockBackend({ '/auth/me/': async () => newbie, '/onboarding/': async () => profile })
    const scrollTo = vi.fn()
    const originalScrollTo = window.scrollTo
    window.scrollTo = scrollTo
    try {
      render(<App />)
      expect(await screen.findByRole('heading', { name: /Great things start with/i })).toBeInTheDocument()
      fireEvent.click(screen.getByRole('button', { name: /Let's begin/i }))
      const goals = await screen.findByLabelText('Your learning goals')
      fireEvent.change(goals, { target: { value: 'Master physics' } })
      goals.focus()
      expect(document.activeElement).toBe(goals)
      fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
      // Focus is released synchronously; the step switch itself is deferred
      // so iOS can finish dismissing the keyboard first.
      expect(document.activeElement).not.toBe(goals)
      expect(await screen.findByLabelText('Science')).toBeInTheDocument()
      expect(document.body.style.overflow).toBe('')
      // Subjects step (incl. Other) -> language step, first entry each.
      fireEvent.click(screen.getByLabelText('Other'))
      fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
      const language = await screen.findByLabelText('Preferred language')
      language.focus()
      fireEvent.click(screen.getByRole('button', { name: /Back/i }))
      expect(document.activeElement).not.toBe(language)
      expect(await screen.findByLabelText('Science')).toBeInTheDocument()
      expect(document.body.style.overflow).toBe('')
      fireEvent.click(screen.getByRole('button', { name: /Continue/i }))
      expect(await screen.findByLabelText('Preferred language')).toBeInTheDocument()
      expect(document.body.style.overflow).toBe('')
      expect(scrollTo).toHaveBeenCalledWith(0, 0)
    } finally {
      window.scrollTo = originalScrollTo
    }
  })

  it('shows a localized Connecting state while the backend cold-starts, then clears', async () => {
    // Render free tier sleeps after ~15 min idle; the first visitor waits
    // ~1 min. The boot probe must surface "Connecting…" (bounded retries,
    // no duplicate storms) and disappear once the backend answers.
    let resolveMe
    mockBackend({ '/auth/me/': async () => new Promise((resolve) => { resolveMe = resolve }) })
    const fetchMock = vi.fn(async () => { throw new Error('still waking') })
    global.fetch = fetchMock
    try {
      render(<App />)
      expect(await screen.findByText('Connecting to StudyPilot AI…', {}, { timeout: 5000 })).toBeInTheDocument()
      await waitFor(() => expect(typeof resolveMe).toBe('function'))
      resolveMe(null)
      expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
      expect(screen.queryByText('Connecting to StudyPilot AI…')).not.toBeInTheDocument()
      expect(fetchMock).toHaveBeenCalledWith('/api/health/', expect.objectContaining({ cache: 'no-store' }))
    } finally {
      delete global.fetch
    }
  })

  it('boot timeout renders the auth shell with a retry instead of gating forever', async () => {
    // Regression (2026-12-17 iPhone normal Safari): auth bootstrap stalls
    // left the app on "Connecting…" indefinitely. After 10s it must render
    // provisionally, offer Retry, and still upgrade to the real session
    // when the pending bootstrap finally resolves.
    let resolveMe
    mockBackend({ '/auth/me/': async () => new Promise((resolve) => { resolveMe = resolve }) })
    global.fetch = vi.fn(async () => { throw new Error('still waking') })
    vi.useFakeTimers()
    try {
      render(<App />)
      await act(async () => { await vi.advanceTimersByTimeAsync(10001) })
      expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
      await act(async () => { resolveMe(profile) })
      await act(async () => { await vi.advanceTimersByTimeAsync(50) })
      expect(screen.queryByRole('button', { name: 'Try again' })).not.toBeInTheDocument()
    } finally {
      vi.useRealTimers()
      delete global.fetch
    }
  }, 20000)

  it('exports real reports from the export center', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Export Center & Offline Pack' }))
    expect(screen.getByRole('heading', { name: 'Export center' })).toBeInTheDocument()
    fireEvent.click(screen.getAllByRole('button', { name: /Download PDF/i })[4])
    await waitFor(() => expect(downloadReport).toHaveBeenCalledWith('analytics', undefined))
  })

  it('shows a clearly labeled provider warning instead of sample AI data', async () => {
    mockBackend({ '/status/': async () => ({
      mode: 'demonstration', message: 'Demonstration mode: Groq credentials are missing.',
    }) })
    render(<App />)
    expect(await screen.findByText(/Preview mode/)).toHaveAttribute('role', 'status')
  })

  it('submits quiz answers before revealing the explanation and score', async () => {
    const question = { question: 'What keeps planets in orbit?', options: ['Gravity', 'Wind', 'Rain', 'Sound'] }
    mockBackend({
      '/quiz/generate/': async () => ({ quiz_id: 'quiz-1', questions: [question] }),
      '/quiz/submit/': async ({ body }) => ({
        attempt_id: 'attempt-1', correct: 1, total: 1, answers: body.answers, already_submitted: false,
        questions: [{ ...question, correct_index: 0, explanation: 'Gravity is responsible.',
          source_quote: 'Gravity keeps planets in orbit.' }],
      }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    fireEvent.click(screen.getByRole('tab', { name: 'Practice quiz' }))
    fireEvent.click(screen.getByRole('button', { name: /Generate a new quiz/i }))
    expect(await screen.findByText('What keeps planets in orbit?')).toBeInTheDocument()
    expect(screen.queryByText('Gravity is responsible.')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('radio', { name: /Gravity/i }))
    fireEvent.click(screen.getByRole('button', { name: /Submit answers/i }))
    expect(await screen.findByText('1 / 1 correct')).toBeInTheDocument()
    expect(screen.getByText(/Gravity is responsible/)).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/quiz/submit/', {
      method: 'POST', body: { quiz_id: 'quiz-1', answers: [0] },
    })
  })

  it('shows earned badges and a personalized plan without inventing progress', async () => {
    mockBackend({
      '/dashboard/': async () => ({ profile, stats: {
        ...stats, xp: 70, quizzes_completed: 1,
        badges: [{ id: 'first_quiz', label: 'Knowledge seeker', description: 'Completed a quiz' }],
      }, recent_courses: [], recent_results: [] }),
      '/study-plan/': async () => ({ items: [{
        title: 'Review gravity', detail: 'Revisit your course.',
        source_quote: 'Gravity keeps planets in orbit.',
      }] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Progress' }))
    expect(screen.getByText('Knowledge seeker')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Study Plan & Exam Rescue' }))
    fireEvent.click(screen.getByRole('button', { name: /Create study plan/i }))
    expect(await screen.findByRole('heading', { name: 'Review gravity' })).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/study-plan/', expect.objectContaining({
      method: 'POST', body: expect.objectContaining({ course_id: course.id }),
    }))
  })

  it('keeps weakness analysis separate from the study plan and recommendations', async () => {
    mockBackend({
      '/weaknesses/': async () => ({ items: [{
        title: 'Review orbital forces', detail: 'Revisit your incorrect answers.',
        source_quote: 'Gravity keeps planets in orbit.',
      }] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Study Plan & Exam Rescue' }))
    fireEvent.click(screen.getByRole('button', { name: 'Analyze weaknesses' }))
    expect(await screen.findByRole('heading', { name: 'Review orbital forces' })).toBeInTheDocument()
    expect(api).toHaveBeenCalledWith('/weaknesses/', expect.objectContaining({
      method: 'POST', body: expect.objectContaining({ course_id: course.id }),
    }))
    expect(api.mock.calls.some(([path]) => path === '/study-plan/')).toBe(false)
  })

  it('opens the actual recent course and its quiz and tutor from the dashboard', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    expect(screen.getByRole('heading', { name: 'Physics' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Overview' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Dashboard' }))
    fireEvent.click(screen.getByRole('button', { name: /Practice with a quiz/ }))
    expect(screen.getByRole('tab', { name: 'Practice quiz' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(screen.getByRole('button', { name: 'Dashboard' }))
    fireEvent.click(screen.getByRole('button', { name: /Ask your AI tutor/ }))
    expect(screen.getByRole('tab', { name: 'AI tutor' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.click(screen.getByRole('tab', { name: 'Overview' }))
    fireEvent.click(screen.getByRole('button', { name: 'AI tutor', exact: true }))
    expect(screen.getByRole('tab', { name: 'AI tutor' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('button', { name: 'AI tutor', exact: true })).toHaveAttribute('aria-current', 'page')
  })

  it('uses recorded XP and does not invent quiz accuracy for a new learner', async () => {
    mockBackend({
      '/courses/': async () => ({ courses: [] }),
      '/dashboard/': async () => ({ profile, stats: {
        ...stats, xp: 0, courses: 0, streak: 0, next_level_xp: 100,
      }, recent_courses: [], recent_results: [] }),
    })
    render(<App />)
    expect(await screen.findByRole('heading', { name: 'Your next chapter starts here' })).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Progress to next level' })).toHaveAttribute('aria-valuenow', '0')
    expect(screen.getByText('Take your first quiz')).toBeInTheDocument()
    expect(screen.queryByText('75%')).not.toBeInTheDocument()
    fireEvent.click(within(screen.getByRole('navigation')).getByRole('button', { name: 'My courses' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Add course' }))
    expect(await screen.findByLabelText('Course title')).toBeInTheDocument()
  })

  it('saves the dashboard language preference and switches to Arabic RTL', async () => {
    mockBackend({
      '/onboarding/': async ({ body }) => ({ ...profile, ...body }),
    })
    render(<App />)
    fireEvent.change(await screen.findByRole('combobox', { name: 'Language' }), { target: { value: 'ar' } })
    expect(await screen.findByRole('heading', { name: /مرحبًا learner/ })).toBeInTheDocument()
    expect(document.documentElement).toHaveAttribute('dir', 'rtl')
    expect(document.documentElement).toHaveAttribute('lang', 'ar')
    expect(api).toHaveBeenCalledWith('/onboarding/', {
      method: 'POST', body: { goals: profile.goals, subjects: profile.subjects, study_minutes: 30, language: 'ar' },
    })
  })

  it('automatically retries quota-delayed analysis without inserting fake course content', async () => {
    let attempts = 0
    mockBackend({
      '/courses/analyze/': async () => {
        attempts += 1
        if (attempts === 1) {
          const error = new Error('Groq is rate limited. Please retry in about 1 seconds.')
          error.code = 'rate_limited'
          error.retryAfter = 0.1
          throw error
        }
        return { course_id: course.id, status: 'queued', progress: 0, total: 1 }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paste text' }))
    fireEvent.change(screen.getByLabelText('Course content'), { target: { value: 'A course about gravity.' } })
    fireEvent.click(screen.getByRole('button', { name: /Analyze course/i }))
    expect(await screen.findByRole('heading', { name: 'Physics' })).toBeInTheDocument()
    expect(attempts).toBe(2)
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('shows the dedicated analysis loading interface immediately on Analyse', async () => {
    let resolveAnalyze
    mockBackend({
      '/courses/analyze/': async () => new Promise((resolve) => { resolveAnalyze = resolve }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paste text' }))
    fireEvent.change(screen.getByLabelText('Course content'), { target: { value: 'A course about gravity.' } })
    fireEvent.click(screen.getByRole('button', { name: /Analyze course/i }))
    // Loading interface appears immediately, before any response.
    expect(await screen.findByText(/Reading your course/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Analysing/ })).toBeDisabled()
    resolveAnalyze({ course_id: course.id, status: 'ready' })
    await waitFor(() => expect(screen.queryByText(/Gravity keeps planets in orbit/)).toBeInTheDocument(), { timeout: 8000 })
  })

  it('shows friendly copy instead of raw technical validation messages', async () => {
    mockBackend({
      '/tutor/': async () => { throw new Error('details are required for this task') },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Continue learning' }))
    fireEvent.click(screen.getByRole('tab', { name: 'AI tutor' }))
    fireEvent.change(screen.getByLabelText('Ask your tutor'), { target: { value: 'Gravity?' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Please write your question first.')
    expect(alert).not.toHaveTextContent('details are required')
  })

  it('accepts long pasted course text without truncation', async () => {
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paste text' }))
    const input = screen.getByLabelText('Course content')
    fireEvent.change(input, { target: { value: 'A'.repeat(10001) } })
    expect(input).toHaveValue('A'.repeat(10001))
    expect(screen.getByText(/prepared in full — nothing is cut off/i)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /Analyze course/i })).toBeEnabled()
  })

  it('shows progress for a long course without claiming XP before completion', async () => {
    const pending = { ...course, id: 'long-1', title: 'Long document', status: 'queued',
      progress: 0, total: 4, analysis: {}, quizzes: [] }
    let uploaded = false
    mockBackend({
      '/courses/analyze/': async ({ body }) => {
        expect(body.course_text).toHaveLength(12000)
        uploaded = true
        return { course_id: pending.id, status: 'queued', progress: 0, total: 4 }
      },
      '/courses/': async () => ({ courses: uploaded ? [pending, course] : [course] }),
      '/courses/long-1/status/': async () => ({ course_id: pending.id, status: 'processing',
        progress: 1, total: 4, message: '' }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: 'Add course' }))
    fireEvent.click(screen.getByRole('button', { name: 'Paste text' }))
    fireEvent.change(screen.getByLabelText('Course content'), { target: { value: 'A'.repeat(12000) } })
    fireEvent.click(screen.getByRole('button', { name: /Analyze course/i }))
    expect(await screen.findByText(/25%/)).toBeInTheDocument()
    expect(screen.getByRole('progressbar', { name: 'Course analysis progress' })).toHaveAttribute('aria-valuenow', '1')
    expect(screen.queryByText(/You earned 20 XP/i)).not.toBeInTheDocument()
  })

  it('analysis progress keeps polling through extracting to ready without a refresh', async () => {
    // Regression: the poll effect only ran for queued/processing, so a
    // PDF course passing through 'extracting' froze the UI at the
    // extraction percentage forever (backend ready, frontend stuck).
    const pending = { ...course, id: 'long-1', title: 'Long document', status: 'extracting',
      progress: 13, total: 48, analysis: {}, quizzes: [] }
    const readyCourse = { ...pending, status: 'ready', progress: 4, total: 4, analysis: course.analysis }
    const sequence = [
      { status: 'extracting', progress: 26, total: 48, message: '' },
      { status: 'processing', progress: 1, total: 4, message: '' },
      { status: 'ready', progress: 4, total: 4, message: '' },
    ]
    let calls = 0
    let ready = false
    mockBackend({
      '/courses/': async () => ({ courses: [ready ? readyCourse : pending] }),
      '/courses/long-1/status/': async () => {
        const step = sequence[Math.min(calls, sequence.length - 1)]
        calls += 1
        if (step.status === 'ready') ready = true
        return { course_id: pending.id, ...step }
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Long document/i }))
    expect(await screen.findByText(/27%/)).toBeInTheDocument()
    // No manual reload: polling must carry extracting -> processing -> ready.
    expect((await screen.findAllByText(/Gravity keeps planets in orbit/, {}, { timeout: 15000 })).length).toBeGreaterThan(0)
    expect(screen.queryByRole('progressbar', { name: 'Course analysis progress' })).not.toBeInTheDocument()
  }, 20000)

  it('resumes a failed long analysis from saved progress', async () => {
    const pending = { ...course, id: 'long-1', title: 'Long document', status: 'failed',
      progress: 2, total: 4, message: 'Temporary analysis error.', analysis: {}, quizzes: [] }
    let restarted = false
    mockBackend({
      '/courses/': async () => ({ courses: [{ ...pending, status: restarted ? 'queued' : 'failed' }] }),
      '/courses/long-1/retry/': async () => {
        restarted = true
        return { status: 'queued', progress: 2, total: 4 }
      },
      '/courses/long-1/status/': async () => ({
        status: 'processing', progress: 2, total: 4, message: '',
      }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Long document/i }))
    expect(screen.getByText(/couldn't prepare this course yet/i)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: /Continue preparing/i }))
    await waitFor(() => expect(api).toHaveBeenCalledWith('/courses/long-1/retry/', { method: 'POST' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
    expect(screen.queryByText(/Picking up where we left off/i)).not.toBeInTheDocument()
  })

  it('failed sign-in shows a localized credentials message inside the auth main area', async () => {
    mockBackend({
      '/auth/me/': async () => { throw new Error('Unauthorized') },
      '/auth/login/': async () => {
        const err = new Error('Incorrect username or password.')
        err.code = 'invalid_credentials'
        err.status = 401
        throw err
      },
    })
    render(<App />)
    fireEvent.change(await screen.findByLabelText('Username'), { target: { value: 'toto' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'wrong-password' } })
    fireEvent.click(screen.getByRole('button', { name: /Sign in/i }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('Incorrect username or password. Please check them and try again')
    expect(alert.textContent).not.toContain('invalid_credentials')
    expect(alert.closest('main')).not.toBeNull()
  })

  it('double-submitting registration posts once (no duplicate/CSRF-403 race)', async () => {
    let resolveRegister
    mockBackend({
      '/auth/me/': async () => { throw new Error('Unauthorized') },
      '/auth/register/': async () => new Promise((resolve) => { resolveRegister = resolve }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Create an account' }))
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'newlearner' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'some-valid-pass123' } })
    const submitButton = screen.getByRole('button', { name: /Create account/i })
    fireEvent.click(submitButton)
    fireEvent.click(submitButton)
    await waitFor(() => expect(
      api.mock.calls.filter(([path]) => path === '/auth/register/'),
    ).toHaveLength(1))
    expect(submitButton).toBeDisabled()
    resolveRegister(profile)
    expect(await screen.findByRole('heading', { name: /Welcome back, learner/i })).toBeInTheDocument()
  })

  it('mobile drawer: Escape closes, scroll locks, aria-expanded tracks state', async () => {
    const originalMatchMedia = window.matchMedia
    window.matchMedia = (query) => ({
      matches: query.includes('690px') || query.includes('1024px'),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    })
    try {
      render(<App />)
      const openButton = await screen.findByRole('button', { name: 'Open menu' })
      expect(openButton).toHaveAttribute('aria-expanded', 'false')
      fireEvent.click(openButton)
      await waitFor(() => expect(openButton).toHaveAttribute('aria-expanded', 'true'))
      expect(document.body.style.overflow).toBe('hidden')
      fireEvent.keyDown(document, { key: 'Escape' })
      await waitFor(() => expect(openButton).toHaveAttribute('aria-expanded', 'false'))
      expect(document.body.style.overflow).toBe('')
    } finally {
      window.matchMedia = originalMatchMedia
    }
  })

  it('French course page has no leftover English chrome labels', async () => {
    mockBackend({
      '/auth/me/': async () => ({ ...profile, language: 'fr' }),
      '/dashboard/': async () => ({ profile: { ...profile, language: 'fr' }, stats, recent_courses: [{ id: course.id, title: course.title, summary: course.analysis.summary }], recent_results: [] }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Mes cours' }))
    fireEvent.click(screen.getByRole('button', { name: /Physics Gravity keeps planets/i }))
    expect(await screen.findByText('Retour aux cours')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: 'Tuteur IA' }).length).toBeGreaterThan(0)
    expect(screen.queryByRole('button', { name: 'AI tutor' })).not.toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Aperçu' })).toBeInTheDocument()
    expect(screen.queryByText('Back to courses')).not.toBeInTheDocument()
  })

  it('processing page shows the auto-update reassurance once, not duplicated', async () => {
    const processing = { ...course, title: 'Processing course', status: 'processing',
      progress: 17, total: 48, analysis: {} }
    mockBackend({
      '/courses/': async () => ({ courses: [processing] }),
      '/courses/course-1/status/': async () => ({ status: 'processing', progress: 17, total: 48, message: '' }),
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'My courses' }))
    fireEvent.click(screen.getByRole('button', { name: /Processing course/i }))
    expect(await screen.findByRole('progressbar', { name: 'Course analysis progress' }))
      .toHaveAttribute('aria-valuenow', '17')
    expect(screen.getAllByText(/updates automatically/i)).toHaveLength(1)
  })

  it('theme toggle cycles system/light/dark, sets data-theme and persists', async () => {
    localStorage.clear()
    render(<App />)
    const toggle = await screen.findByRole('button', { name: 'Toggle theme' })
    fireEvent.click(toggle) // system -> light
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('light'))
    expect(localStorage.getItem('studypilot.theme')).toBe('light')
    fireEvent.click(toggle) // light -> dark
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('dark'))
    expect(localStorage.getItem('studypilot.theme')).toBe('dark')
    fireEvent.click(toggle) // dark -> system (attribute removed)
    await waitFor(() => expect(document.documentElement.dataset.theme).toBeUndefined())
    expect(localStorage.getItem('studypilot.theme')).toBeNull()
  })

  it('theme tokens drive chat surfaces (no hardcoded white bubble/composer)', () => {
    const css = readFileSync(join(process.cwd(), 'src/styles.css'), 'utf8')
    // Dark is the first-visit default: :root tokens are the dark set;
    // light applies only via an explicit persisted data-theme.
    expect(css).toMatch(/:root\{[^}]*--bg:#050e26/)
    expect(css).toContain(':root[data-theme="light"]')
    expect(css).toContain('--bubble-ai:#ffffff')
    expect(css).toContain('--bubble-ai:#0d2350')
    expect(css).not.toMatch(/\.ai-bubble\{[^}]*background:#fff/)
    expect(css).not.toMatch(/\.chat-form\{[^}]*background:#fff/)
    expect(css).toContain('@media (prefers-color-scheme: dark)')
    expect(css).toContain(':root[data-theme="dark"]')
    // Mistake Detective / source cards must not repaint light surfaces
    // under themed (light-in-dark-scheme) text (2026-12-15 prod defect).
    expect(css).not.toMatch(/\.mistake-summary>div\{[^}]*background:#f8fafd/)
    expect(css).not.toMatch(/\.mistake-diagnosis[^{]*\{[^}]*background:#f8fafd/)
    expect(css).not.toMatch(/\.source-ref\{[^}]*background:#f8fafd/)
    expect(css).not.toMatch(/\.verification-box\{[^}]*background:#f8fbff/)
    expect(css).toContain('.verification-box{border:1px solid var(--line);background:var(--surface-2)')
    expect(css).toContain('--answer-wrong:#f87171')
    expect(css).toContain('--answer-right:#4ade80')
    expect(css).toContain('.mistake-wrong{color:var(--answer-wrong)}')
  })

  it('interaction states never paint light hover backgrounds (dark-mode regression)', () => {
    const css = readFileSync(join(process.cwd(), 'src/styles.css'), 'utf8')
    // The 2026-12-15 iPhone defect: .note-row/:concept-list hover was
    // hardcoded #f8faff while mobile text is light -> 1.19:1 after tap.
    expect(css).not.toMatch(/\.note-row:hover[^{]*\{[^}]*background:#f8faff/)
    expect(css).not.toMatch(/:hover\{[^}]*background:#eef3ff/)
    expect(css).not.toMatch(/:hover\{[^}]*background:#eef1ff/)
    expect(css).toContain('@media (hover:none), (pointer:coarse)')
    expect(css).toContain('.note-row:hover,.concept-list article:hover{background:var(--surface-2)}')
  })

  it('registration trims the username and shows the password-specific error', async () => {
    let seenBody
    mockBackend({
      '/auth/me/': async () => { throw new Error('Unauthorized') },
      '/auth/register/': async ({ body }) => {
        seenBody = body
        const err = new Error('The password is too similar to the username.')
        err.code = 'password_similar'
        err.status = 400
        throw err
      },
    })
    render(<App />)
    fireEvent.click(await screen.findByRole('button', { name: 'Create an account' }))
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: '  sidimed4  ' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'sidimed4pw' } })
    fireEvent.click(screen.getByRole('button', { name: /Create account/i }))
    const alert = await screen.findByRole('alert')
    expect(alert.textContent).toContain('too similar to your username')
    expect(alert.textContent).not.toContain('3–50')
    expect(seenBody.username).toBe('sidimed4')
  })

  it('theme toggle is available before authentication and survives sign-in', async () => {
    localStorage.clear()
    mockBackend({
      '/auth/me/': async () => { throw new Error('Unauthorized') },
      '/auth/login/': async () => profile,
    })
    render(<App />)
    const toggle = await screen.findByRole('button', { name: 'Toggle theme' })
    fireEvent.click(toggle)
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('light'))
    fireEvent.change(screen.getByLabelText('Username'), { target: { value: 'learner' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'some-valid-pass123' } })
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByRole('heading', { name: /Welcome back, learner/i })).toBeInTheDocument()
    expect(document.documentElement.dataset.theme).toBe('light')
    expect(localStorage.getItem('studypilot.theme')).toBe('light')
  })

  it('mobile sidebar is vertically touch-scrollable (sign-out reachable)', () => {
    const css = readFileSync(join(process.cwd(), 'src/styles.css'), 'utf8')
    expect(css).toMatch(/\.sidebar\{[^}]*touch-action:pan-y/)
    expect(css).toMatch(/\.sidebar\{[^}]*100dvh/)
    expect(css).toMatch(/\.sidebar\{[^}]*overflow-y:auto/)
  })

  it('onboarding shows the theme toggle and it cycles data-theme', async () => {
    localStorage.clear()
    mockBackend({
      '/auth/me/': async () => ({ ...profile, onboarded: false, goals: '', subjects: [] }),
    })
    render(<App />)
    const toggle = await screen.findByRole('button', { name: 'Toggle theme' })
    fireEvent.click(toggle)
    await waitFor(() => expect(document.documentElement.dataset.theme).toBe('light'))
    expect(screen.getByText(/YOUR SPACE, YOUR PACE/)).toBeInTheDocument()
  })

  it('mobile sidebar reserves bottom-nav clearance so Sign Out is reachable', () => {
    const css = readFileSync(join(process.cwd(), 'src/styles.css'), 'utf8')
    const sidebarBlock = css.match(/\.sidebar\{width:min\(280px,85vw\)[^}]*\}/)
    expect(sidebarBlock).not.toBeNull()
    expect(sidebarBlock[0]).toContain('padding-bottom:calc(73px')
    expect(sidebarBlock[0]).toContain('touch-action:pan-y')
  })

  it('ships the favicon and manifest icons every page references (no 404s)', () => {
    const root = process.cwd()
    const html = readFileSync(join(root, 'index.html'), 'utf8')
    expect(html).toContain('rel="icon"')
    expect(html).toContain('/favicon.svg')
    expect(html).toContain('/favicon.ico')
    expect(html).toContain('/manifest.json')
    for (const asset of ['favicon.svg', 'favicon.ico', 'logo192.png', 'logo512.png', 'manifest.json']) {
      expect(existsSync(join(root, 'public', asset)), asset).toBe(true)
    }
    const manifest = JSON.parse(readFileSync(join(root, 'public', 'manifest.json'), 'utf8'))
    for (const icon of manifest.icons) {
      expect(existsSync(join(root, 'public', icon.src)), icon.src).toBe(true)
    }
  })
})
