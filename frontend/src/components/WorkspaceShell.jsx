import { useEffect, useRef, useState } from 'react'
import {
  Award, BarChart3, BookOpen, CalendarDays, ChevronDown, Download,
  FileQuestion, GraduationCap, Home, Languages, LogOut, Menu, MessageCircle,
  Plus, Search, Settings2, UserRound, X,
} from 'lucide-react'
import { dashboardCopy } from './dashboard-copy'
import './dashboard.css'

function WorkspaceBrand() {
  return <span className="workspace-brand" translate="no">
    <GraduationCap size={36} strokeWidth={1.8} aria-hidden="true" />
    <span>StudyPilot <b>AI</b></span>
  </span>
}

export default function WorkspaceShell({
  user, view, currentCourse, courseTab, status, busy, onNavigate, onAdd, onQuickCourse,
  onLanguage, onSignout, children,
}) {
  const t = dashboardCopy(user.language)
  const activeView = view === 'courses' && currentCourse && ['quiz', 'tutor'].includes(courseTab) ? courseTab : view
  const [mobile, setMobile] = useState(() => window.matchMedia?.('(max-width: 960px)').matches ?? false)
  const [menuOpen, setMenuOpen] = useState(false)
  const dialogRef = useRef(null)
  const menuButtonRef = useRef(null)
  useEffect(() => {
    const media = window.matchMedia?.('(max-width: 960px)')
    if (!media) return
    const update = () => { setMobile(media.matches); setMenuOpen(false) }
    media.addEventListener('change', update)
    return () => media.removeEventListener('change', update)
  }, [])
  useEffect(() => { setMenuOpen(false) }, [view, currentCourse])
  useEffect(() => {
    if (!mobile || !menuOpen) {
      dialogRef.current?.close()
      return
    }
    dialogRef.current.showModal()
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = previousOverflow
      dialogRef.current?.close()
      menuButtonRef.current?.focus()
    }
  }, [mobile, menuOpen])
  const act = (callback) => { setMenuOpen(false); callback() }
  const entries = [
    { id: 'dashboard', icon: Home, label: t.dashboard, action: () => onNavigate('dashboard') },
    { id: 'courses', icon: BookOpen, label: t.courses, action: () => onNavigate('courses') },
    { id: 'add', icon: Plus, label: t.add, action: onAdd },
    { id: 'quiz', icon: FileQuestion, label: t.quiz, action: () => onQuickCourse(2) },
    { id: 'tutor', icon: MessageCircle, label: t.tutor, action: () => onQuickCourse(3) },
    { id: 'plan', icon: CalendarDays, label: t.plan, action: () => onNavigate('plan') },
    { id: 'progress', icon: BarChart3, label: t.progress, action: () => onNavigate('progress') },
    { id: 'search', icon: Search, label: t.search, action: () => onNavigate('search') },
    { id: 'exports', icon: Download, label: t.exports, action: () => onNavigate('exports') },
  ]
  const sidebar = <>
    <div className="workspace-sidebar-brand"><WorkspaceBrand />
      {mobile && <button className="workspace-icon" aria-label={t.closeMenu} onClick={() => setMenuOpen(false)}><X size={22} aria-hidden="true" /></button>}
    </div>
    <nav className="workspace-nav" aria-label={t.navigation}>
      {entries.map(({ id, icon: Icon, label, action }) => <button key={id} type="button"
        className={`workspace-nav-item ${activeView === id ? 'is-active' : ''}`}
        aria-current={activeView === id ? 'page' : undefined} onClick={() => act(action)}>
        <Icon size={21} strokeWidth={1.7} aria-hidden="true" /><span>{label}</span>
      </button>)}
    </nav>
    <div className="workspace-sidebar-bottom">
      <button className="workspace-user" onClick={() => act(() => onNavigate('preferences'))} aria-label={t.account}>
        <span className="workspace-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
        <span><strong>{user.username}</strong><small>{t.student}</small></span><ChevronDown size={16} aria-hidden="true" />
      </button>
      <button className={`workspace-nav-item ${view === 'preferences' ? 'is-active' : ''}`}
        aria-current={view === 'preferences' ? 'page' : undefined} onClick={() => act(() => onNavigate('preferences'))}>
        <Settings2 size={21} aria-hidden="true" />{t.preferences}</button>
      <button className="workspace-nav-item workspace-signout" onClick={() => act(onSignout)} disabled={busy}>
        <LogOut size={20} aria-hidden="true" />{t.signout}</button>
    </div>
  </>
  return <div className="workspace-shell">
    <a className="skip-link" href="#main">{t.skip}</a>
    {mobile ? <dialog ref={dialogRef} className="workspace-drawer" aria-label={t.navigation}
      onCancel={() => setMenuOpen(false)} onClose={() => setMenuOpen(false)}
      onClick={event => { if (event.target === dialogRef.current) setMenuOpen(false) }}>
      <div className="workspace-drawer-content">{sidebar}</div>
    </dialog> : <aside className="workspace-sidebar">{sidebar}</aside>}
    <div className="workspace-main-column">
      <header className="workspace-header">
        {mobile && <><button ref={menuButtonRef} className="workspace-icon" aria-label={t.openMenu} aria-expanded={menuOpen}
          onClick={() => setMenuOpen(true)}><Menu size={23} aria-hidden="true" /></button><WorkspaceBrand /></>}
        <button className="workspace-search" onClick={() => onNavigate('search')} aria-label={t.searchLabel}>
          <Search size={20} aria-hidden="true" /><span>{t.searchPlaceholder}</span><kbd aria-hidden="true">/</kbd>
        </button>
        <div className="workspace-header-actions">
          <label className="workspace-language"><Languages size={17} aria-hidden="true" />
            <span className="sr-only">{t.language}</span>
            <select name="interface-language" autoComplete="off" value={user.language} disabled={busy} onChange={event => onLanguage(event.target.value)}>
              <option value="en">EN</option><option value="fr">FR</option><option value="ar">العربية</option>
            </select>
          </label>
          {!mobile && <><button className="workspace-icon workspace-achievements" aria-label={t.allAchievements}
            onClick={() => onNavigate('progress')}><Award size={23} aria-hidden="true" /></button>
            <button className="workspace-header-user" onClick={() => onNavigate('preferences')} aria-label={t.account}>
              <span className="workspace-avatar" aria-hidden="true">{user.username.slice(0, 1).toUpperCase()}</span>
              <span><strong>{user.username}</strong><small>{t.student}</small></span><ChevronDown size={16} aria-hidden="true" />
            </button></>}
        </div>
      </header>
      {status?.mode === 'demonstration' && <div className="mode-banner" role="status">{{
        en: "Preview mode — AI study tools aren't available right now, but you can explore the interface.",
        fr: "Mode aperçu — les outils d'étude IA ne sont pas disponibles pour le moment, mais vous pouvez explorer l'interface.",
        ar: 'وضع المعاينة — أدوات الدراسة بالذكاء الاصطناعي غير متاحة حالياً، لكن يمكنك استكشاف الواجهة.',
      }[user.language] || "Preview mode — AI study tools aren't available right now, but you can explore the interface."}</div>}
      <main id="main" tabIndex="-1" className={view === 'dashboard' ? 'workspace-content workspace-content--dashboard' : 'main-content'}>
        {children}
      </main>
      <footer className="workspace-footer"><span>© {new Date().getFullYear()} StudyPilot AI</span><span>{t.footer}</span></footer>
    </div>
    {mobile && <nav className="workspace-bottom-nav" aria-label={t.mobileNavigation}>
      <button aria-current={view === 'dashboard' ? 'page' : undefined} onClick={() => onNavigate('dashboard')}><Home size={22} aria-hidden="true" /><span>{t.home}</span></button>
      <button aria-current={activeView === 'courses' ? 'page' : undefined} onClick={() => onNavigate('courses')}><BookOpen size={22} aria-hidden="true" /><span>{t.library}</span></button>
      <button className="workspace-bottom-add" onClick={onAdd} aria-label={t.add}><span><Plus size={26} aria-hidden="true" /></span></button>
      <button aria-current={activeView === 'quiz' ? 'page' : undefined} onClick={() => onQuickCourse(2)}><FileQuestion size={22} aria-hidden="true" /><span>{t.quiz}</span></button>
      <button aria-current={view === 'preferences' ? 'page' : undefined} onClick={() => onNavigate('preferences')}><UserRound size={22} aria-hidden="true" /><span>{t.profile}</span></button>
    </nav>}
  </div>
}
