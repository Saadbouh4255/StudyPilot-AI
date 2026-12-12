import {
  ArrowRight, Award, BookOpen, CalendarDays, Check, ChevronRight, Clock3,
  FileQuestion, Flame, MessageCircle, Play, Plus, Target, Trophy, Zap,
} from 'lucide-react'
import { dashboardCopy } from './dashboard-copy'
import StudyScene from './StudyScene'

function ProgressBar({ value, label, className = '' }) {
  return <div className={`dash-meter ${className}`} role="progressbar" aria-label={label}
    aria-valuenow={value} aria-valuemin={0} aria-valuemax={100}>
    <span style={{ width: `${Math.min(100, Math.max(0, value))}%` }} />
  </div>
}

function Metric({ icon: Icon, label, value, detail, tone, children }) {
  return <div className={`dash-metric dash-metric--${tone}`}>
    <div className="dash-metric-top">
      <span className="dash-metric-icon"><Icon size={24} aria-hidden="true" /></span>
      <div><span className="dash-metric-label">{label}</span><strong>{value}</strong></div>
    </div>
    <div className="dash-metric-detail">{children}<span>{detail}</span></div>
  </div>
}

function PanelTitle({ icon: Icon, title, action, onAction, actionLabel }) {
  return <div className="dash-panel-title">
    <h2>{Icon && <Icon size={21} aria-hidden="true" />}{title}</h2>
    {action && <button className="dash-link" onClick={onAction} aria-label={actionLabel}>
      {action}<ArrowRight size={16} aria-hidden="true" /></button>}
  </div>
}

function courseAccuracy(course, results) {
  const attempts = results.filter(result => course?.quizzes?.some(quiz => quiz.id === result.quiz_id))
  const total = attempts.reduce((sum, result) => sum + result.total, 0)
  return total ? Math.round(attempts.reduce((sum, result) => sum + result.correct, 0) / total * 100) : null
}

export default function Dashboard({ data, courses, results, profile, onNavigate, onCourse, onAdd }) {
  const language = profile.language || 'en'
  const t = dashboardCopy(language)
  const format = new Intl.NumberFormat(language)
  if (!data) return <div className="dashboard-home" role="status">{t.loading}</div>
  const stats = data.stats || {}
  const recent = (data.recent_courses || []).map(item => ({
    ...item, ...courses.find(course => course.id === item.id),
  }))
  const current = recent[0]
  const xp = stats.xp || 0
  const level = stats.level || 1
  const levelPercent = xp % 100
  const pending = courses.filter(course => course.status && course.status !== 'ready')
  const date = new Intl.DateTimeFormat(language, { day: 'numeric', month: 'long', weekday: 'long' }).format(new Date())
  const actions = [
    { icon: BookOpen, title: t.review, detail: t.reviewDetail, tab: 0 },
    { icon: FileQuestion, title: t.practice, detail: t.practiceDetail, tab: 2 },
    { icon: MessageCircle, title: t.askTutor, detail: t.tutorDetail, tab: 3 },
  ]
  return <div className="dashboard-home">
    <div className="dash-greeting">
      <div><h1>{t.greeting} <bdi>{profile.username}</bdi><span className="greeting-dot" aria-hidden="true">.</span></h1>
        <p>{t.intro}</p></div>
      <span className="dash-date"><CalendarDays size={17} aria-hidden="true" />{date}</span>
    </div>

    <div className="dash-top-row">
      <section className="dash-resume" aria-labelledby="resume-title">
        <div className="dash-resume-content">
          <h2 id="resume-title">{current ? <><span className="dash-resume-title-long">{t.resume}</span>
            <span className="dash-resume-title-short">{t.resumeShort}</span></> : t.firstCourse}</h2>
          <p className="dash-resume-course">{current ? current.title : t.firstCourseDetail}</p>
          <button className="dash-button dash-button--coral" onClick={() => current ? onCourse(current.id) : onAdd()}>
            {current ? <Play size={17} fill="currentColor" aria-hidden="true" /> : <Plus size={19} aria-hidden="true" />}
            {current ? t.continue : t.add}<ArrowRight size={17} aria-hidden="true" />
          </button>
          {current && <div className="dash-resume-meta"><span><Check size={14} aria-hidden="true" />{t.ready}</span>
            {!!current.analysis?.concepts?.length && <span>{format.format(current.analysis.concepts.length)} {t.concepts}</span>}
          </div>}
        </div>
        <StudyScene />
      </section>
      <section className="dash-goal dash-panel" aria-labelledby="goal-title">
        <h2 id="goal-title"><Target size={24} aria-hidden="true" />{t.dailyGoal}</h2>
        <div className="dash-goal-time"><strong>{format.format(profile.study_minutes || 30)}</strong>
          <div><span>{t.minutes}</span><small>{t.dailyTime}</small></div></div>
        <p className="dash-personal-goal"><span>{t.personalGoal}</span>{profile.goals || t.setGoal}</p>
        <button className="dash-link" onClick={() => onNavigate('plan')}>{t.openPlan}<ArrowRight size={16} aria-hidden="true" /></button>
      </section>
    </div>

    <section className="dash-metrics" aria-label={t.progress}>
      <Metric icon={Trophy} label={t.level} value={format.format(level)} tone="gold"
        detail={`${format.format(levelPercent)} / ${format.format(100)} XP`}>
        <ProgressBar value={levelPercent} label={t.levelProgress} />
      </Metric>
      <Metric icon={Zap} label={t.xp} value={format.format(xp)} tone="blue" detail={t.earnedXp} />
      <Metric icon={Flame} label={t.streak} value={format.format(stats.streak || 0)} tone="coral" detail={t.activeDays} />
      <Metric icon={FileQuestion} label={t.accuracy} value={stats.total_answers ? `${format.format(stats.accuracy)}%` : '—'}
        tone="violet" detail={stats.quizzes_completed
          ? `${format.format(stats.quizzes_completed)} ${stats.quizzes_completed === 1 ? t.completedQuiz : t.completedQuizzes}` : t.noAttempts} />
    </section>

    <div className="dash-lower-grid">
      <section className="dash-panel dash-courses">
        <PanelTitle icon={BookOpen} title={t.recent} action={t.viewAll} actionLabel={t.allCourses}
          onAction={() => onNavigate('courses')} />
        {recent.length ? <div className="dash-course-list">{recent.map((course, index) => {
          const accuracy = courseAccuracy(course, results)
          const concepts = course.analysis?.concepts?.length || 0
          return <button className="dash-course" key={course.id} onClick={() => onCourse(course.id)}>
            <span className={`dash-course-icon dash-course-icon--${index % 3}`}><BookOpen size={22} aria-hidden="true" /></span>
            <span className="dash-course-info"><strong>{course.title}</strong>
              <small>{concepts ? `${format.format(concepts)} ${t.concepts}` : t.ready}</small>
              {accuracy !== null ? <span className="dash-course-score">
                <span>{t.courseQuiz}</span><span className="dash-course-track" aria-hidden="true"><i style={{ width: `${accuracy}%` }} /></span>
                <strong>{format.format(accuracy)}%</strong>
              </span> : <span className="dash-course-ready"><Check size={13} aria-hidden="true" />{t.ready}</span>}
            </span>
            <ChevronRight className="dash-direction" size={19} aria-hidden="true" />
          </button>
        })}</div> : <div className="dash-empty"><BookOpen size={32} aria-hidden="true" />
          <h3>{t.noCourses}</h3><p>{t.noCoursesDetail}</p></div>}
        <button className="dash-add-course" onClick={onAdd}><Plus size={18} aria-hidden="true" />{t.add}</button>
        {pending.length > 0 && <button className="dash-pending" onClick={() => onCourse(pending[0].id)}>
          <Clock3 size={16} aria-hidden="true" /><span>{t.checkAnalysis} ({format.format(pending.length)})</span>
          <ChevronRight size={16} aria-hidden="true" /></button>}
      </section>

      <section className="dash-panel dash-next">
        <PanelTitle icon={CalendarDays} title={t.nextSession} action={t.viewPlan} onAction={() => onNavigate('plan')} />
        {current ? <div className="dash-action-list">{actions.map(({ icon: Icon, title, detail, tab }) =>
            <button className="dash-action" key={tab} onClick={() => onCourse(current.id, tab)}>
              <span className="dash-action-icon"><Icon size={19} aria-hidden="true" /></span>
              <span><strong>{title}</strong><small>{detail}</small></span>
              <ChevronRight className="dash-direction" size={16} aria-hidden="true" />
            </button>)}</div> : <p className="dash-empty">{t.emptyNext}</p>}
      </section>

      <section className="dash-panel dash-progress">
        <PanelTitle icon={Target} title={t.progressTitle} action={<span className="sr-only">{t.viewProgress}</span>}
          onAction={() => onNavigate('progress')} />
        <div className="dash-ring-row">
          <div className="dash-ring" role="img" aria-label={`${t.levelProgress}: ${levelPercent}%`}
            style={{ '--progress': `${levelPercent}%` }}>
            <div><strong>{format.format(levelPercent)}<small>%</small></strong><span>{t.towardsLevel} {format.format(level + 1)}</span></div>
          </div>
          <p className="dash-next-level"><strong>{format.format(stats.next_level_xp || 100)}</strong> {t.nextLevel}</p>
        </div>
        <dl className="dash-progress-facts">
          <div><dt><span className="dash-dot dash-dot--indigo" />{t.readyCourses}</dt><dd>{format.format(stats.courses || 0)}</dd></div>
          <div><dt><span className="dash-dot dash-dot--coral" />{t.quizzes}</dt><dd>{format.format(stats.quizzes_completed || 0)}</dd></div>
        </dl>
      </section>
    </div>

    <section className="dash-achievements" aria-labelledby="achievements-title">
      <div className="dash-achievement-heading"><span><Award size={23} aria-hidden="true" /></span>
        <h2 id="achievements-title">{t.achievements}</h2></div>
      {stats.badges?.length ? <div className="dash-earned-badges">{stats.badges.slice(0, 3).map(badge =>
        <span className="dash-earned-badge" key={badge.id}>
          <Trophy size={16} aria-hidden="true" />{t.badges[badge.id]?.[0] || badge.label}
        </span>)}</div> : <p>{t.noBadges}</p>}
      <button className="dash-link" onClick={() => onNavigate('progress')} aria-label={t.allAchievements}>
        {t.viewAll}<ArrowRight size={16} aria-hidden="true" /></button>
    </section>
  </div>
}
