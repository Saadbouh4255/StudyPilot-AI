import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import {
  ArrowLeft, ArrowRight, Award, BookOpen, Brain, Check, ChevronDown, Clock3,
  Download, FileQuestion, FileText, Flame, GraduationCap, LayoutDashboard,
  LogOut, Menu, MessageCircle, Plus, Search, Send, Sparkles, Target, Trophy,
  UploadCloud, X, Settings2, RefreshCw,
} from 'lucide-react'
import { api, downloadReport } from './api'
const MathSpan = lazy(() => import('./MathSpan.jsx'))
import { savePack as saveOfflinePackDb, getPack as getOfflinePackDb, removePack as removeOfflinePackDb, queueAttempt, listPendingAttempts, markAttemptSynced, clearAccountAttempts, hasEncryptedPack, setupPackEncryption, unlockPack, lockPack, lockAllPacks, clearAccountOfflineData, countPendingAttempts } from './offline'

const words = {
  en: { dashboard: 'Dashboard', courses: 'My courses', search: 'Search', progress: 'Progress',
    plan: 'Study plan', exports: 'Export center', preferences: 'Preferences', welcome: 'Welcome back', signout: 'Sign out',
    dna: 'Knowledge DNA', mistakes: 'Mistake Detective', teachback: 'Teach Back AI', examrescue: 'Exam Rescue Mode', offlinepack: 'Offline Study Pack', tools: 'Tools', addCourse: 'Add a course' },
  fr: { dashboard: 'Tableau de bord', courses: 'Mes cours', search: 'Recherche', progress: 'Progrès',
    plan: 'Plan de révision', exports: "Centre d'export", preferences: 'Préférences', welcome: 'Bon retour', signout: 'Déconnexion',
    dna: 'ADN des connaissances', mistakes: "Détective d'erreurs", teachback: 'Teach Back AI', examrescue: 'Mode Exam Rescue', offlinepack: 'Pack hors ligne', tools: 'Outils', addCourse: 'Ajouter un cours' },
  ar: { dashboard: 'لوحة التحكم', courses: 'دوراتي', search: 'بحث', progress: 'تقدمي',
    plan: 'خطة الدراسة', exports: 'مركز التصدير', preferences: 'التفضيلات', welcome: 'مرحبًا بعودتك', signout: 'تسجيل الخروج',
    dna: 'خريطة المعرفة', mistakes: 'محقق الأخطاء', teachback: 'علّم الذكاء الاصطناعي', examrescue: 'إنقاذ الامتحان', offlinepack: 'حزمة دون اتصال', tools: 'الأدوات', addCourse: 'إضافة مقرر' },
}
// Student-facing copy for loading / waiting / error states, fully localized.
// Technical details (provider names, quotas, retries, endpoints) stay in
// backend logs only; studentText() maps any raw server message to friendly copy.
const STR = {
  en: {
    busyAssistant: 'Our study assistant is helping a lot of students right now. Please give it a moment and try again — your work is safe.',
    genericError: "Something didn't go as planned. Please try again in a moment.",
    connectionError: "We couldn't reach the server. Please check your connection and try again.",
    unavailable: 'This study tool is temporarily unavailable. Please try again later.',
    previewBanner: "Preview mode — AI study tools aren't available right now, but you can explore the interface.",
    chooseCount: 'Please choose between 1 and 50 questions.',
    chooseConcept: 'Please select at least one concept from your course.',
    askFirst: 'Please write your question first.', chooseCourse: 'Please open a course first, then try again.',
    analysisReading: 'Reading your course…',
    analysisFinding: 'Finding the key ideas…',
    analysisPreparing: 'Preparing your revision materials…',
    analysisReady: 'Your course is ready soon…',
    analysisWaiting: 'This page updates automatically — you can leave and come back anytime.',
    analysisFailedTitle: "We couldn't prepare this course yet",
    analysisFailedBody: "Your course is saved. Please try again — we'll pick up where we left off.",
    retryPrepare: 'Continue preparing',
    preparingCourse: 'Preparing your course',
    needsAttention: 'Needs a little attention',
    quizPreparing: 'Preparing your questions in the background…',
    quizWaiting: 'This can take a little while for large quizzes. You can keep studying in other sections meanwhile.',
    quizFailed: "We couldn't finish preparing those questions. Your saved progress is kept — you can resume below.",
    quizCount: 'Number of questions', difficulty: 'Difficulty', coverage: 'Coverage',
    entireCourse: 'Entire course', specificConcepts: 'Specific concepts', weakPoints: 'My weak points',
    easy: 'Easy', medium: 'Medium', hard: 'Hard', mixed: 'Mixed',
    generateQuiz: 'Generate a new quiz', cancelGeneration: 'Cancel generation', resumeGeneration: 'Resume generation',
    resumeSaved: 'Generation stopped. Your saved questions are kept.',
    dnaLoading: 'Mapping your concepts…',
    tutorThinking: 'Your tutor is thinking…',
    tutorPlaceholder: 'Ask a question about this course...', tutorAskLabel: 'Ask your tutor',
    savedOnDevice: 'saved on this device', smartMode: 'Smart', customMode: 'Custom', smartQuizLabel: 'Smart quiz',
    smartDescription: 'Questions are chosen automatically to cover the most examinable ideas in this course.',
    refreshAnalysis: 'Refresh analysis', reanalyzing: 'Preparing an updated version of this course…',
  },
  fr: {
    busyAssistant: "Notre assistant d'étude est très sollicité en ce moment. Veuillez patienter un instant puis réessayer — votre travail est en sécurité.",
    genericError: "Quelque chose n'a pas fonctionné comme prévu. Veuillez réessayer dans un instant.",
    connectionError: 'Impossible de joindre le serveur. Vérifiez votre connexion puis réessayez.',
    unavailable: "Cet outil d'étude est temporairement indisponible. Veuillez réessayer plus tard.",
    previewBanner: "Mode aperçu — les outils d'étude IA ne sont pas disponibles pour le moment, mais vous pouvez explorer l'interface.",
    chooseCount: 'Veuillez choisir entre 1 et 50 questions.',
    chooseConcept: 'Veuillez sélectionner au moins un concept de votre cours.',
    askFirst: 'Veuillez d’abord écrire votre question.', chooseCourse: 'Veuillez d’abord ouvrir un cours, puis réessayer.',
    analysisReading: 'Lecture de votre cours…',
    analysisFinding: 'Recherche des idées clés…',
    analysisPreparing: 'Préparation de vos supports de révision…',
    analysisReady: 'Votre cours sera bientôt prêt…',
    analysisWaiting: 'Cette page se met à jour automatiquement — vous pouvez la quitter et revenir à tout moment.',
    analysisFailedTitle: "Nous n'avons pas encore pu préparer ce cours",
    analysisFailedBody: 'Votre cours est enregistré. Veuillez réessayer — nous continuerons là où nous étions.',
    retryPrepare: 'Continuer la préparation',
    preparingCourse: 'Préparation de votre cours',
    needsAttention: 'Demande un peu d\u2019attention',
    quizPreparing: 'Préparation de vos questions en arrière-plan…',
    quizWaiting: 'Cela peut prendre un moment pour les grands quiz. Vous pouvez continuer à étudier dans d\u2019autres sections.',
    quizFailed: "Nous n'avons pas pu terminer la préparation de ces questions. Votre progression est conservée — vous pouvez reprendre ci-dessous.",
    quizCount: 'Nombre de questions', difficulty: 'Difficulté', coverage: 'Couverture',
    entireCourse: 'Cours entier', specificConcepts: 'Concepts spécifiques', weakPoints: 'Mes points faibles',
    easy: 'Facile', medium: 'Moyen', hard: 'Difficile', mixed: 'Mixte',
    generateQuiz: 'Générer un nouveau quiz', cancelGeneration: 'Annuler la génération', resumeGeneration: 'Reprendre la génération',
    resumeSaved: 'La génération s\u2019est arrêtée. Vos questions enregistrées sont conservées.',
    dnaLoading: 'Cartographie de vos concepts…',
    tutorThinking: 'Votre tuteur réfléchit…',
    tutorPlaceholder: 'Posez une question sur ce cours...', tutorAskLabel: 'Demandez à votre tuteur',
    savedOnDevice: 'enregistré sur cet appareil', smartMode: 'Intelligent', customMode: 'Personnalisé', smartQuizLabel: 'Quiz intelligent',
    smartDescription: 'Les questions sont choisies automatiquement pour couvrir les idées les plus examinables de ce cours.',
    refreshAnalysis: 'Actualiser l’analyse', reanalyzing: 'Préparation d’une version mise à jour de ce cours…',
  },
  ar: {
    busyAssistant: 'مساعد الدراسة منشغل مع طلاب كثيرين الآن. يرجى الانتظار قليلاً ثم المحاولة مجدداً — عملك محفوظ بأمان.',
    genericError: 'حدث خطأ غير متوقع. يرجى المحاولة مجدداً بعد قليل.',
    connectionError: 'تعذر الاتصال بالخادم. يرجى التحقق من اتصالك ثم المحاولة مجدداً.',
    unavailable: 'أداة الدراسة هذه غير متاحة مؤقتاً. يرجى المحاولة لاحقاً.',
    previewBanner: 'وضع المعاينة — أدوات الدراسة بالذكاء الاصطناعي غير متاحة حالياً، لكن يمكنك استكشاف الواجهة.',
    chooseCount: 'يرجى اختيار ما بين سؤال واحد و٥٠ سؤالاً.',
    chooseConcept: 'يرجى اختيار مفهوم واحد على الأقل من مقررك.',
    askFirst: 'يرجى كتابة سؤالك أولاً.', chooseCourse: 'يرجى فتح مقرر أولاً ثم المحاولة مجدداً.',
    analysisReading: 'جارٍ قراءة المقرر…',
    analysisFinding: 'جارٍ إيجاد الأفكار الرئيسية…',
    analysisPreparing: 'جارٍ تجهيز مواد المراجعة…',
    analysisReady: 'مقررك سيكون جاهزاً قريباً…',
    analysisWaiting: 'تتحدث هذه الصفحة تلقائياً — يمكنك المغادرة والعودة في أي وقت.',
    analysisFailedTitle: 'لم نتمكن بعد من تجهيز هذا المقرر',
    analysisFailedBody: 'مقررك محفوظ. يرجى المحاولة مجدداً — سنكمل من حيث توقفنا.',
    retryPrepare: 'متابعة التجهيز',
    preparingCourse: 'جارٍ تجهيز مقررك',
    needsAttention: 'يحتاج إلى انتباه بسيط',
    quizPreparing: 'جارٍ تجهيز أسئلتك في الخلفية…',
    quizWaiting: 'قد يستغرق ذلك وقتاً قصيراً للاختبارات الكبيرة. يمكنك مواصلة الدراسة في أقسام أخرى.',
    quizFailed: 'تعذر إكمال تجهيز الأسئلة. تقدمك محفوظ — يمكنك المتابعة أدناه.',
    quizCount: 'عدد الأسئلة', difficulty: 'الصعوبة', coverage: 'التغطية',
    entireCourse: 'المقرر كاملاً', specificConcepts: 'مفاهيم محددة', weakPoints: 'نقاط ضعفي',
    easy: 'سهل', medium: 'متوسط', hard: 'صعب', mixed: 'مختلط',
    generateQuiz: 'إنشاء اختبار جديد', cancelGeneration: 'إلغاء الإنشاء', resumeGeneration: 'استئناف الإنشاء',
    resumeSaved: 'توقف الإنشاء. أسئلتك المحفوظة محفوظة.',
    dnaLoading: 'جارٍ رسم خريطة المفاهيم…',
    tutorThinking: 'المدرّس يفكر…',
    tutorPlaceholder: 'اسأل سؤالاً حول هذا المقرر...', tutorAskLabel: 'اسأل مدرّسك',
    savedOnDevice: 'محفوظ على هذا الجهاز', smartMode: 'ذكي', customMode: 'مخصص', smartQuizLabel: 'اختبار ذكي',
    smartDescription: 'تُختار الأسئلة تلقائياً لتغطية الأفكار الأكثر قابلية للامتحان في هذا المقرر.',
    refreshAnalysis: 'تحديث التحليل', reanalyzing: 'جارٍ تجهيز نسخة محدّثة من هذا المقرر…',
  },
}
const uiText = (lang) => STR[lang] || STR.en

// Map any raw (possibly technical) server message to friendly student copy.
function studentText(raw, lang = 'en') {
  if (!raw || typeof raw !== 'string') return raw
  const s = uiText(lang)
  if (/question_count|between 1 and 50/i.test(raw)) return s.chooseCount
  if (/concepts must|selected concepts/i.test(raw)) return s.chooseConcept
  if (/valid course_id|provide a valid course/i.test(raw)) return s.chooseCourse
  if (/details are required|details must be/i.test(raw)) return s.askFirst
  if (/rate.?limit|quota|429|too many requests|busy/i.test(raw)) return s.busyAssistant
  if (/timeout|timed out|network|reach the server|could not be reached|failed to fetch|connection/i.test(raw)) return s.connectionError
  if (/groq|api key|credential|authentication failed|unsupported.*model|model.*unavailable|configure.*server|provider|missing_api_key|demo|demonstration/i.test(raw)) return s.unavailable
  if (/\b\d{3}\b|https?:|endpoint|\btokens?\b|chunk|worker|process_ai_jobs|scheduler|\bjson\b|conversation context|history must/i.test(raw)) return s.genericError
  return raw
}

function AiDots({ label }) {
  return <span className="ai-dots" role="status" aria-label={label || 'Loading'}><span /><span /><span /></span>
}

function SkeletonLines({ count = 3 }) {
  return <div className="skeleton-wrap" aria-hidden="true">{Array.from({ length: count }, (_, i) => <div className="skeleton-line" key={i} style={{ width: `${92 - i * 14}%` }} />)}</div>
}

const subjects = ['Mathematics', 'Science', 'History', 'Languages', 'Technology', 'Business', 'Arts', 'Other']
const navigation = [
  { id: 'dashboard', icon: LayoutDashboard, label: 'dashboard' },
  { id: 'courses', icon: BookOpen, label: 'courses' },
  { id: 'search', icon: Search, label: 'search' },
  { id: 'progress', icon: Trophy, label: 'progress' },
  { id: 'plan', icon: Target, label: 'plan' },
  { id: 'exports', icon: Download, label: 'exports' },
  { id: 'preferences', icon: Settings2, label: 'preferences' },
]

function Brand() {
  return <span className="brand"><span className="brand-mark"><GraduationCap size={21} strokeWidth={2.5} /></span>
    <span>StudyPilot<span>.</span><small>Don't just study. Understand.</small></span></span>
}

function Notice({ message, clear }) {
  if (!message) return null
  return <div className="notice" role="alert"><span>{message}</span>
    <button className="icon-button" type="button" onClick={clear} aria-label="Dismiss message"><X size={17} /></button>
  </div>
}

function renderInline(text, keyPrefix) {
  const parts = []
  let rest = String(text || '')
  let key = 0
  const re = /(\$[^$]+\$|\\\([^)]+\\\)|`[^`]+`|\*\*[^*]+\*\*|\*[^*]+\*)/g
  let last = 0
  let m
  while ((m = re.exec(rest))) {
    if (m.index > last) parts.push(rest.slice(last, m.index))
    const token = m[0]
    if (token.startsWith('$')) parts.push(<MathView key={`${keyPrefix}-${key++}`} tex={token.slice(1,-1)} />)
    else if (token.startsWith('\\(')) parts.push(<MathView key={`${keyPrefix}-${key++}`} tex={token.slice(2,-2)} />)
    else if (token.startsWith('`')) parts.push(<code key={`${keyPrefix}-${key++}`} className="inline-code">{token.slice(1,-1)}</code>)
    else if (token.startsWith('**')) parts.push(<strong key={`${keyPrefix}-${key++}`}>{token.slice(2,-2)}</strong>)
    else parts.push(<em key={`${keyPrefix}-${key++}`}>{token.slice(1,-1)}</em>)
    last = m.index + token.length
  }
  if (last < rest.length) parts.push(rest.slice(last))
  return parts.length ? parts : text
}

function MathView({ tex, display }) {
  return <Suspense fallback={display ? <div className="math-block">{tex}</div> : <span className="math">{tex}</span>}>
    <MathSpan tex={tex} display={display} />
  </Suspense>
}

function CodeBlock({ code, lang }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try { await navigator.clipboard?.writeText(code); setCopied(true); setTimeout(() => setCopied(false), 1200) } catch {}
  }
  return <div className="code-block-wrap" dir="ltr">
    <div className="code-block-bar"><span>{lang || 'Code'}</span><button type="button" className="code-copy" onClick={copy}>{copied ? 'Copied' : 'Copy'}</button></div>
    <pre className="code-block"><code>{code}</code></pre>
  </div>
}

function RichText({ text }) {
  const content = String(text || '').replace(/\r\n/g, '\n').trim()
  if (!content) return null
  const parts = content.split(/(```[\s\S]*?```)/g).filter(Boolean)
  const blocks = []
  for (const part of parts) {
    if (part.startsWith('```')) {
      const langMatch = part.match(/^```([a-zA-Z0-9_-]*)/)
      const code = part.replace(/^```[a-zA-Z0-9_-]*\n?/, '').replace(/```$/, '').replace(/\n$/, '')
      blocks.push({ type: 'code', code, lang: langMatch?.[1] || '' })
    } else {
      part.split(/\n\n+/).map(b => b.trim()).filter(Boolean).forEach(b => blocks.push({ type: 'text', text: b }))
    }
  }
  return <div className="rich-text">
    {blocks.map((block, i) => {
      if (block.type === 'code') return <CodeBlock key={i} code={block.code} lang={block.lang} />
      const lines = block.text.split('\n')
      if (block.text.startsWith('$$') && block.text.endsWith('$$') && block.text.length > 4) return <MathView key={i} display tex={block.text.slice(2,-2).trim()} />
      const takeaway = block.text.match(/^(?:\*\*)?Key takeaway:?(?:\*\*)?\s*(.*)$/is)
      if (takeaway) return <div key={i} className="takeaway"><strong>Key takeaway</strong><p>{renderInline(takeaway[1].trim(), `${i}`)}</p></div>
      const isTable = lines.length >= 2 && lines[0].includes('|') && lines[1].includes('|')
      if (isTable) {
        const rows = lines.filter(l => l.trim().includes('|')).map(l => l.split('|').map(c => c.trim()).filter((c, idx, arr) => !(idx === 0 && c === '') && !(idx === arr.length - 1 && c === '')))
        const clean = rows.filter(r => !r.every(c => /^:?-{2,}:?$/.test(c)))
        if (clean.length >= 2) return <div key={i} className="table-wrap"><table className="rich-table"><thead><tr>{clean[0].map((c,j)=><th key={j}>{renderInline(c,`${i}h${j}`)}</th>)}</tr></thead><tbody>{clean.slice(1).map((r,ri)=><tr key={ri}>{r.map((c,j)=><td key={j}>{renderInline(c,`${i}${ri}${j}`)}</td>)}</tr>)}</tbody></table></div>
      }
      // Heading/paragraph lines followed by a table in the same block
      // (models often emit single newlines): render the lead-in, then the table.
      const tableStart = lines.findIndex((l, idx) => idx + 1 < lines.length && l.includes('|') && lines[idx + 1].includes('|') && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[idx + 1]) && lines[idx + 1].includes('-'))
      if (tableStart > 0) {
        const lead = lines.slice(0, tableStart)
        const tableLines = []
        for (let j = tableStart; j < lines.length; j++) { if (!lines[j].includes('|')) break; tableLines.push(lines[j]) }
        const rows = tableLines.map(l => l.split('|').map(c => c.trim()).filter((c, idx, arr) => !(idx === 0 && c === '') && !(idx === arr.length - 1 && c === '')))
        const clean = rows.filter(r => !r.every(c => /^:?-{2,}:?$/.test(c)))
        if (clean.length >= 2) {
          return <div key={i}>
            {lead.map((line, j) => /^#{1,3}\s+/.test(line)
              ? <h4 key={`lead${j}`}>{renderInline(line.replace(/^#{1,3}\s+/, ''), `${i}lead${j}`)}</h4>
              : <p key={`lead${j}`}>{renderInline(line, `${i}lead${j}`)}</p>)}
            <div className="table-wrap"><table className="rich-table"><thead><tr>{clean[0].map((c,j)=><th key={j}>{renderInline(c,`${i}h${j}`)}</th>)}</tr></thead><tbody>{clean.slice(1).map((r,ri)=><tr key={ri}>{r.map((c,j)=><td key={j}>{renderInline(c,`${i}${ri}${j}`)}</td>)}</tr>)}</tbody></table></div>
          </div>
        }
      }
      if (lines.every(l => /^[-*]\s+/.test(l))) return <ul key={i}>{lines.map((l, j) => <li key={j}>{renderInline(l.replace(/^[-*]\s+/, ''), `${i}-${j}`)}</li>)}</ul>
      if (lines.every(l => /^\d+\.\s+/.test(l))) return <ol key={i}>{lines.map((l, j) => <li key={j}>{renderInline(l.replace(/^\d+\.\s+/, ''), `${i}-${j}`)}</li>)}</ol>
      if (/^#{1,3}\s+/.test(block.text)) {
        const level = (block.text.match(/^#{1,3}/)[0].length)
        const txt = block.text.replace(/^#{1,3}\s+/, '')
        const Tag = level === 1 ? 'h4' : level === 2 ? 'h4' : 'h5'
        return <Tag key={i}>{renderInline(txt, `${i}`)}</Tag>
      }
      if (lines.every(l => /^>\s?/.test(l))) return <blockquote key={i} className="rich-quote">{lines.map((l,j)=><p key={j}>{renderInline(l.replace(/^>\s?/,''),`${i}-${j}`)}</p>)}</blockquote>
      return <p key={i}>{lines.map((line, j) => <span key={j}>{renderInline(line, `${i}-${j}`)}{j < lines.length - 1 ? <br /> : null}</span>)}</p>
    })}
  </div>
}

function AuthScreen({ onAuth, notify, busy }) {
  const [register, setRegister] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const submit = async (event) => {
    event.preventDefault()
    await onAuth(register ? '/auth/register/' : '/auth/login/', { username, password })
  }
  return <div className="auth-shell">
    <aside className="auth-visual" aria-hidden="true">
      <Brand />
      <div className="auth-visual-content">
        <span className="eyebrow">A SMARTER WAY TO STUDY</span>
        <h1>Make every study session <em>count.</em></h1>
        <p>Your courses, your questions, your progress — all in one focused learning space.</p>
        <div className="orbit-art"><div className="orbit orbit-one" /><div className="orbit orbit-two" />
          <div className="orbit-core"><BookOpen size={50} /></div>
          <span className="orbit-dot dot-one"><Sparkles size={20} /></span>
          <span className="orbit-dot dot-two"><Target size={20} /></span>
          <span className="orbit-dot dot-three"><Trophy size={20} /></span></div>
      </div>
      <span className="auth-caption">LEARN WITH DIRECTION. GROW WITH PURPOSE.</span>
    </aside>
    <main className="auth-form-area" id="main">
      <div className="auth-mobile-logo"><Brand /></div>
      <div className="auth-card">
        <div className="auth-icon"><GraduationCap size={26} /></div>
        <span className="eyebrow">YOUR LEARNING JOURNEY STARTS HERE</span>
        <h2>{register ? 'Create your account' : 'Welcome back'}</h2>
        <p className="muted">{register ? 'A better way to understand, remember and grow.' : 'Pick up right where your curiosity left off.'}</p>
        <form onSubmit={submit} className="stack top-gap">
          <label htmlFor="auth-name">Username</label>
          <input id="auth-name" required autoComplete="username" minLength={3} maxLength={50} value={username}
            onChange={(e) => setUsername(e.target.value)} placeholder="Your username" />
          <label htmlFor="auth-password">Password</label>
          <input id="auth-password" required type="password" autoComplete={register ? 'new-password' : 'current-password'}
            value={password} onChange={(e) => setPassword(e.target.value)}
            placeholder={register ? 'At least 8 characters' : 'Enter your password'} />
          <button type="submit" className="button primary full big">{register ? 'Create account' : 'Sign in'} <ArrowRight size={17} /></button>
        </form>
        <p className="auth-switch">{register ? 'Already have an account?' : 'New to StudyPilot?'}{' '}
          <button type="button" className="text-button" onClick={() => setRegister(!register)}>
            {register ? 'Sign in' : 'Create an account'}</button></p>
      </div>
      <p className="auth-foot">Built with StudyPilot.</p>
    </main>
  </div>
}

function Onboarding({ user, save, busy }) {
  const [step, setStep] = useState(0)
  const [goals, setGoals] = useState(user.goals || '')
  const [language, setLanguage] = useState(user.language || 'en')
  const [chosen, setChosen] = useState(user.subjects || [])
  const [minutes, setMinutes] = useState(user.study_minutes || 30)
  const toggle = (subject) => setChosen((current) => current.includes(subject)
    ? current.filter((item) => item !== subject) : [...current, subject])
  const stepLabels = ['Tell us your goal', 'Pick your subjects', 'Choose your language', 'Set your routine']
  return <div className="onboarding-shell" id="main">
    <header className="onboarding-header"><Brand /><span>YOUR SPACE, YOUR PACE</span></header>
    <main className="onboarding-card">
      <div className="step-dots" aria-label={`Onboarding step ${step + 1} of 4`}>
        {[0, 1, 2, 3].map((item) => <span key={item} className={item <= step ? 'active' : ''} />)}
      </div>
      {step < 4 && <p className="muted centered" style={{marginBottom: '12px'}}>
        Step {step + 1} of 4
      </p>}
      {step === 0 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Sparkles size={44} /><span className="illustration-ring" /></div>
        <span className="eyebrow">WELCOME TO STUDYPILOT</span>
        <h1>Great things start with <em>a plan.</em></h1>
        <p>Hi {user.username}! In just a few steps, we'll shape a learning space that feels like yours. No pressure — just progress.</p>
      </div>}
      {step === 1 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Target size={42} /></div>
        <span className="eyebrow">STEP 01 / YOUR DIRECTION</span><h1>What are you <em>working toward?</em></h1>
        <p>Your goal gives meaning to every study session.</p>
        <label htmlFor="learning-goals">Your learning goals</label>
        <textarea id="learning-goals" rows="4" maxLength={500} value={goals} onChange={(e) => setGoals(e.target.value)}
          placeholder="e.g. Prepare for my final exams, understand biology better..." />
      </div>}
      {step === 2 && <div className="onboarding-body">
        <div className="onboarding-illustration"><BookOpen size={42} /></div>
        <span className="eyebrow">STEP 02 / YOUR INTERESTS</span><h1>What lights up <em>your curiosity?</em></h1>
        <p>Pick the subjects you're most excited to explore.</p>
        <fieldset className="subject-grid"><legend>Subjects of interest</legend>
          {subjects.map((subject) => <label key={subject} className={`subject-choice ${chosen.includes(subject) ? 'selected' : ''}`}>
            <input type="checkbox" checked={chosen.includes(subject)} onChange={() => toggle(subject)} />{subject}
            {chosen.includes(subject) && <Check size={16} />}</label>)}
        </fieldset>
      </div>}
      {step === 3 && <div className="onboarding-body">
        <div className="onboarding-illustration"><Clock3 size={42} /></div>
        <span className="eyebrow">STEP 03 / YOUR ROUTINE</span><h1>Let's find your <em>rhythm.</em></h1>
        <p>Small, consistent steps make the biggest difference.</p>
        <div className="onboarding-fields">
          <label htmlFor="study-language">Preferred language</label>
          <select id="study-language" value={language} onChange={(e) => setLanguage(e.target.value)}>
            <option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
          </select>
          <label htmlFor="study-minutes">Time available each day</label>
          <select id="study-minutes" value={minutes} onChange={(e) => setMinutes(Number(e.target.value))}>
            {[15, 30, 45, 60, 90, 120, 180].map((value) => <option key={value} value={value}>{value} minutes</option>)}
          </select>
        </div>
      </div>}
      <div className="onboarding-actions">
        {step > 0 && <button className="text-button" onClick={() => setStep(step - 1)}><ArrowLeft size={16} /> Back</button>}
        <button className="button primary" disabled={step === 1 && !goals.trim()}
          onClick={() => step < 3 ? setStep(step + 1) : save({ goals, language, subjects: chosen, study_minutes: minutes })}>
          {step === 3 ? 'Open my dashboard' : step === 0 ? "Let's begin" : 'Continue'} <ArrowRight size={16} />
        </button>
      </div>
    </main>
    <p className="muted centered">You can change your preferences anytime.</p>
  </div>
}

function StatCard({ icon: Icon, label, value, detail, tone }) {
  return <div className={`stat-card ${tone || ''}`}><span className="stat-icon"><Icon size={21} /></span>
    <div><span className="stat-value">{value}</span><span className="stat-label">{label}</span>
      {detail && <span className="stat-detail">{detail}</span>}</div></div>
}

function Dashboard({ data, onNavigate, onCourse, onMistakes, onLanguageChange }) {
  const stats = data?.stats || {}
  const profile = data?.profile || {}
  const first = (profile.username || 'Student').split(' ')[0]
  const recent = data?.recent_courses?.[0]
  const hasCourses = (stats.courses || 0) > 0 || (data?.recent_courses?.length || 0) > 0
  const isNew = !hasCourses && (stats.quizzes_completed || 0) === 0
  const lang = profile.language || 'en'
  const hello = lang === 'ar' ? `مرحبًا ${first}` : lang === 'fr' ? `Bonjour ${first}` : `Welcome back, ${first}`
  const newTitle = lang === 'ar' ? 'فصلك التالي يبدأ هنا' : lang === 'fr' ? 'Votre prochain chapitre commence ici' : 'Your next chapter starts here'
  const overviewPct = stats.quizzes_completed ? (stats.accuracy || 0) : (stats.xp || 0) % 100
  const overviewLabel = stats.quizzes_completed
    ? (lang === 'ar' ? 'دقة الاختبارات' : lang === 'fr' ? 'Précision quiz' : 'Quiz accuracy')
    : (lang === 'ar' ? 'تقدم المستوى' : lang === 'fr' ? 'Progression niveau' : 'Level progress')
  const ring = 2 * Math.PI * 42
  const coursesLabel = lang === 'ar' ? 'دورات' : lang === 'fr' ? 'Cours' : 'Courses'
  const tr = (en, fr, ar) => lang === 'ar' ? ar : lang === 'fr' ? fr : en
  const streakLabel = lang === 'ar' ? 'أيام متتالية' : lang === 'fr' ? 'Jours de suite' : 'Day streak'
  const resultByTitle = {}
  ;(data?.recent_results || []).forEach((r) => { resultByTitle[r.course_title] = r })
  const tasks = (data?.recent_courses || []).slice(0, 4).map((c) => {
    const r = resultByTitle[c.title]
    if (!r) return { id: c.id, title: tr(`Take your first quiz: ${c.title}`, `Faites votre premier quiz : ${c.title}`, `أكمل أول اختبار: ${c.title}`), detail: tr('Not practiced yet', 'Pas encore pratiqué', 'لم يتم التدرب بعد'), pill: 'New', pillClass: 'pill-new' }
    if (r.correct < r.total) return { id: c.id, attemptId: r.id, title: tr(`Review your mistakes: ${c.title}`, `Revoir vos erreurs : ${c.title}`, `راجع أخطاءك: ${c.title}`), detail: `Last quiz ${r.correct}/${r.total}`, pill: 'Review', pillClass: 'pill-review' }
    return { id: c.id, title: tr(`Practice more: ${c.title}`, `Continuez à pratiquer : ${c.title}`, `تابع التدرب: ${c.title}`), detail: tr(`Last quiz ${r.correct}/${r.total}`, `Dernier quiz ${r.correct}/${r.total}`, `آخر اختبار ${r.correct}/${r.total}`), pill: 'Strong', pillClass: 'pill-ok' }
  })
  return <div className="dashboard-dark">
    <div className="welcome-banner">
      <div><span className="eyebrow">{tr('YOUR LEARNING SPACE', 'VOTRE ESPACE D\u2019APPRENTISSAGE', 'مساحة التعلم الخاصة بك')}</span>
        <h2>{isNew ? newTitle : hello}</h2>
        <p>{profile.goals || 'Every great result starts with a small step. Make today count.'}</p>
        <div className="hero-pills">
          <span className="hero-pill"><BookOpen size={16} /> {stats.courses || 0} {coursesLabel}</span>
          <span className="hero-pill"><Flame size={16} /> {stats.streak || 0} {streakLabel}</span>
          <span className="hero-pill"><Sparkles size={16} /> {stats.xp || 0} XP</span>
        </div>
      </div>
      <div className="welcome-art" aria-hidden="true"><span className="welcome-art-ring" /><GraduationCap size={96} strokeWidth={1.1} /></div>
    </div>
    <div className="dash-actions">
      <section className="dash-action">
        <span className="dash-action-icon ia-blue"><BookOpen size={24} /></span>
        <h3>{tr('Continue Learning', 'Continuer à apprendre', 'متابعة التعلم')}</h3>
        <p>{tr('Jump back to your last course or lesson.', 'Reprenez votre dernier cours.', 'ارجع إلى آخر مقرر أو درس.')}</p>
        <button className="button cyan-primary" onClick={() => recent ? onCourse(recent.id) : onNavigate('courses')}>{tr('Continue learning', 'Continuer à apprendre', 'متابعة التعلم')} <ArrowRight size={16} /></button>
      </section>
      <section className="dash-action">
        <span className="dash-action-icon ia-teal"><Target size={24} /></span>
        <h3>{tr('Practice with Quiz', 'Entraînement quiz', 'التدرب بالاختبار')}</h3>
        <p>{tr('Test your understanding and strengthen your knowledge.', 'Testez votre compréhension et consolidez vos acquis.', 'اختبر فهمك وعزّز معرفتك.')}</p>
        <button className="button outline-light" onClick={() => recent ? onCourse(recent.id, 2) : onNavigate('courses')}><FileQuestion size={16} /> {tr('Practice with a quiz', 'Entraînement quiz', 'التدرب بالاختبار')}</button>
      </section>
      <section className="dash-action">
        <span className="dash-action-icon ia-violet"><MessageCircle size={24} /></span>
        <h3>{tr('Ask Your AI Tutor', 'Demandez à votre tuteur IA', 'اسأل معلمك الذكي')}</h3>
        <p>{tr('Get clear explanations, examples, and personalized help.', "Des explications claires, des exemples et une aide personnalisée.", 'احصل على شرح واضح وأمثلة ومساعدة مخصصة.')}</p>
        <button className="button outline-light" onClick={() => recent ? onCourse(recent.id, 3) : onNavigate('courses')}><MessageCircle size={16} /> {tr('Ask your AI tutor', 'Demander au tuteur IA', 'اسأل معلمك الذكي')}</button>
      </section>
    </div>
    <div className="dash-grid">
      <section className="dark-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('AT A GLANCE', 'EN UN COUP D\u0152IL', 'بنظرة سريعة')}</span><h3>{tr('Your Progress', 'Votre progression', 'تقدمك')}</h3></div>
          <button className="dash-link" onClick={() => onNavigate('progress')}>{tr('View full progress', 'Voir le détail', 'عرض التفاصيل')} <ArrowRight size={15} /></button></div>
        <div className="donut-wrap">
          <div className="donut" role="img" aria-label={`${overviewPct}% ${overviewLabel}`}>
            <svg viewBox="0 0 100 100" width="118" height="118">
              <circle cx="50" cy="50" r="42" fill="none" stroke="#1d3468" strokeWidth="10" />
              <circle cx="50" cy="50" r="42" fill="none" stroke="#22d3ee" strokeWidth="10" strokeLinecap="round"
                strokeDasharray={`${ring}`} strokeDashoffset={`${ring - (ring * Math.max(0, Math.min(100, overviewPct))) / 100}`}
                transform="rotate(-90 50 50)" />
            </svg>
            <div className="donut-center"><strong>{overviewPct}%</strong><small>{overviewLabel}</small></div>
          </div>
          <div className="progress-stats">
            <div><BookOpen size={18} className="ps-blue" /><span><strong>{stats.courses || 0}</strong><small>{coursesLabel}</small></span></div>
            <div><Target size={18} className="ps-teal" /><span><strong>{stats.quizzes_completed || 0}</strong><small>{stats.quizzes_completed ? tr('Quizzes completed', 'Quiz terminés', 'اختبارات مكتملة') : tr('Take your first quiz', 'Faites votre premier quiz', 'أكمل أول اختبار')}</small></span></div>
            <div><Sparkles size={18} className="ps-gold" /><span><strong>{stats.xp || 0}</strong><small>{tr(`Total XP · Level ${stats.level || 1}`, `XP total · Niveau ${stats.level || 1}`, `مجموع النقاط · المستوى ${stats.level || 1}`)}</small></span></div>
            <div><Flame size={18} className="ps-orange" /><span><strong>{stats.streak || 0}</strong><small>{streakLabel}</small></span></div>
          </div>
        </div>
      </section>
      <section className="surface inner-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('STAY ON TRACK', 'RESTEZ SUR LA VOIE', 'ابقَ على المسار')}</span><h3>{tr('Upcoming Study Tasks', 'Tâches à venir', 'مهام قادمة')}</h3></div>
          <button className="link-arrow" onClick={() => onNavigate('plan')}>{tr('View plan', 'Voir le plan', 'عرض الخطة')} <ArrowRight size={15} /></button></div>
        {tasks.length ? <div className="tasks-list">{tasks.map((task) => <button key={task.id} className="task-row" onClick={() => task.attemptId && onMistakes ? onMistakes(task.id, task.attemptId) : onCourse(task.id, 2)}>
          <span className="task-box" aria-hidden="true" />
          <span className="task-text"><strong>{task.title}</strong>{task.detail && <small>{task.detail}</small>}</span>
          <span className={`task-pill ${task.pillClass}`}>{task.pill === 'New' ? tr('New', 'Nouveau', 'جديد') : task.pill === 'Review' ? tr('Review', 'Révision', 'مراجعة') : tr('Strong', 'Solide', 'قوي')}</span></button>)}</div>
          : <div className="empty-small"><Target size={25} /><p>{tr('No tasks yet. Add a course and take a quiz to get personalized tasks.', 'Pas encore de tâches. Ajoutez un cours et faites un quiz pour obtenir des tâches personnalisées.', 'لا مهام بعد. أضف مقرراً وأكمل اختباراً للحصول على مهام مخصصة.')}</p>
            <button className="button outline" onClick={() => onNavigate('courses')}>{tr('Add a course', 'Ajouter un cours', 'إضافة مقرر')}</button></div>}
      </section>
    </div>
    <div className="dash-grid">
      <section className="surface inner-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('PICK UP WHERE YOU LEFT OFF', 'REPRENEZ OÙ VOUS ÉTIEZ', 'تابع من حيث توقفت')}</span><h3>{tr('Recent courses', 'Cours récents', 'المقررات الأخيرة')}</h3></div>
          <button className="link-arrow" onClick={() => onNavigate('courses')}>{tr('View all courses', 'Voir tous les cours', 'عرض كل المقررات')} <ArrowRight size={15} /></button></div>
        {data?.recent_courses?.length ? data.recent_courses.map((course) =>
          <button className="course-row" key={course.id} onClick={() => onCourse(course.id)}>
            <span className="course-row-icon"><BookOpen size={20} /></span>
            <span className="course-row-text"><strong>{course.title}</strong><small>{course.summary?.slice(0, 90) || tr('Ready to explore', 'Prêt à explorer', 'جاهز للاستكشاف')}</small></span>
            <ArrowRight size={17} /></button>) : <div className="empty-small"><BookOpen size={25} /><p>{tr('No courses yet. Upload a PDF to get started.', 'Pas encore de cours. Importez un PDF pour commencer.', 'لا مقررات بعد. ارفع ملف PDF للبدء.')}</p>
              <button className="button outline" onClick={() => onNavigate('courses')}>{tr('Add a course', 'Ajouter un cours', 'إضافة مقرر')}</button></div>}
      </section>
      <section className="dark-card dna-card">
        <div className="card-heading"><div><span className="eyebrow">{tr('KNOWLEDGE DNA', 'ADN DES CONNAISSANCES', 'خريطة المعرفة')}</span><h3>{tr('Your understanding', 'Votre compréhension', 'فهمك')}</h3></div></div>
        <div className="dna-card-body">
          <svg className="dna-graph" viewBox="0 0 120 100" width="118" height="98" aria-hidden="true">
            <line x1="60" y1="50" x2="20" y2="22" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="100" y2="22" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="18" y2="78" stroke="#2f7bff" strokeWidth="2" />
            <line x1="60" y1="50" x2="102" y2="80" stroke="#2f7bff" strokeWidth="2" />
            <circle cx="20" cy="22" r="9" fill="#38bdf8" /><circle cx="100" cy="22" r="9" fill="#38bdf8" />
            <circle cx="18" cy="78" r="9" fill="#38bdf8" /><circle cx="102" cy="80" r="9" fill="#38bdf8" />
            <circle cx="60" cy="50" r="15" fill="#2563eb" stroke="#22d3ee" strokeWidth="2" />
          </svg>
          <div>
            <p className="muted">{recent ? tr(`Map concepts and evidence-based mastery for ${recent.title}.`, `Cartographiez les concepts et la maîtrise pour ${recent.title}.`, `خريطة المفاهيم وإتقان الأدلة لـ ${recent.title}.`) : tr('Generate a concept map inside a course to see what you know and what needs practice.', 'Générez une carte de concepts dans un cours pour voir ce que vous savez et ce qu’il faut pratiquer.', 'أنشئ خريطة مفاهيم داخل مقرر لترى ما تعرفه وما يحتاج إلى تدريب.')}</p>
            <button className="button cyan-primary small" onClick={() => recent ? onCourse(recent.id, 4) : onNavigate('courses')}><Brain size={16} /> {tr('Open Knowledge DNA', 'Ouvrir la carte des connaissances', 'افتح خريطة المعرفة')}</button>
          </div>
        </div>
        <div className="dna-legend">
          <span><i className="dot-ok" /> {tr('Consistent practice (≥ 80%)', 'Pratique régulière (≥ 80 %)', 'ممارسة منتظمة (≥ 80٪)')}</span>
          <span><i className="dot-dev" /> {tr('Developing (60–79%)', 'En développement (60–79 %)', 'قيد التطوير (60–79٪)')}</span>
          <span><i className="dot-need" /> {tr('Needs practice (< 60%)', 'À pratiquer (< 60 %)', 'يحتاج إلى تدريب (< 60٪)')}</span>
          <span><i className="dot-none" /> {tr('Unassessed', 'Non évalué', 'غير مقيّم')}</span>
        </div>
      </section>
    </div>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">{tr('SMALL WINS ADD UP', 'LES PETITES VICTOIRES COMPTENT', 'الانتصارات الصغيرة تتراكم')}</span><h3>{tr('Your achievements', 'Vos réussites', 'إنجازاتك')}</h3></div><Award size={21} className="muted" /></div>
      {stats.badges?.length ? <div className="badge-list achieve-row">{stats.badges.slice(0, 3).map((badge) =>
        <div key={badge.id} className="badge-row"><span className="badge-icon"><Trophy size={19} /></span>
          <span><strong>{badge.label}</strong><small>{badge.description}</small></span></div>)}</div>
        : <div className="empty-small"><Trophy size={26} /><p>{tr('Your first badge is waiting. Analyze a course to earn it!', 'Votre premier badge vous attend. Analysez un cours pour l’obtenir !', 'شارتك الأولى بانتظارك. حلّل مقرراً للحصول عليها!')}</p></div>}
      <button className="link-arrow lower-link" onClick={() => onNavigate('progress')}>{tr('See all achievements', 'Voir toutes mes réussites', 'عرض كل إنجازاتي')} <ArrowRight size={15} /></button>
    </section>
    <div className="tip-banner"><span><Sparkles size={20} /></span><p><strong>{tr('Study tip', 'Conseil d’étude', 'نصيحة للدراسة')}</strong> · {tr(`Just ${profile.study_minutes || 30} focused minutes a day can change everything. You've got this.`, `Juste ${profile.study_minutes || 30} minutes concentrées par jour peuvent tout changer. Vous y arriverez.`, `٣٠ دقيقة مركزة يومياً قد تغيّر كل شيء. يمكنك ذلك.` )}</p></div>
  </div>
}

function CourseList({ courses, open, onUpload, busy, autofocus }) {
  const [file, setFile] = useState(null)
  const [text, setText] = useState('')
  const [title, setTitle] = useState('')
  const [mode, setMode] = useState('pdf')
  const [showUpload, setShowUpload] = useState(false)
  const [analysisLang, setAnalysisLang] = useState('auto')
  useEffect(() => { if (autofocus) setShowUpload(true) }, [autofocus])
  useEffect(() => { if (showUpload && autofocus) document.getElementById('course-title')?.focus() }, [showUpload, autofocus])
  const submit = async (event) => {
    event.preventDefault()
    if (mode === 'pdf' && !file) return
    const body = mode === 'pdf' ? new FormData() : { title: title.trim() || 'My course', course_text: text, language: analysisLang }
    if (mode === 'pdf') { body.append('file', file); body.append('title', title.trim() || file.name.replace(/\.pdf$/i, '')); body.append('language', analysisLang) }
    await onUpload(body)
    setFile(null); setText(''); setTitle('')
    event.target.reset()
  }
  return <>
    <div className="page-heading"><div><span className="eyebrow">YOUR KNOWLEDGE LIBRARY</span><h1>My courses</h1>
      <p>Turn course material into meaningful understanding.</p></div>
      <button className="button primary" type="button" aria-expanded={showUpload} onClick={() => setShowUpload((v) => !v)}><Plus size={17} /> Add course</button></div>
    {showUpload && <section className="surface upload-panel"><div className="upload-head"><span className="upload-icon"><UploadCloud size={24} /></span>
      <div><h2>Add something new</h2><p>Upload your notes or paste course text. StudyPilot will do the heavy lifting.</p></div>
      <button className="icon-button upload-close" type="button" aria-label="Close upload form" onClick={() => setShowUpload(false)}><X size={19} /></button></div>
      <div className="segmented" aria-label="Course input type"><button type="button" className={mode === 'pdf' ? 'selected' : ''} onClick={() => setMode('pdf')}>Upload PDF</button>
        <button type="button" className={mode === 'text' ? 'selected' : ''} onClick={() => setMode('text')}>Paste text</button></div>
      <form className="upload-form" onSubmit={submit}>
        <label htmlFor="course-title">Course title</label>
        <input id="course-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={180}
          placeholder="e.g. Introduction to Biology" />
        <label htmlFor="analysis-language">Analysis language</label>
        <select id="analysis-language" value={analysisLang} onChange={(e) => setAnalysisLang(e.target.value)}>
          <option value="auto">Source language (auto)</option><option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
        </select>
        {mode === 'pdf' ? <div className="file-drop"><UploadCloud size={30} /><label htmlFor="course-file">
          <strong>{file ? file.name : 'Choose a PDF file'}</strong><span>Text-based PDF, up to 20 MB / 500 pages. Long courses are analyzed in the background.</span></label>
          <input id="course-file" className="file-input-hidden" type="file" accept=".pdf,application/pdf" required
            onChange={(e) => setFile(e.target.files?.[0] || null)} /></div>
          : <><label htmlFor="course-text">Course content</label><textarea id="course-text" rows={6} required
            aria-describedby="course-text-limit" value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Paste your course notes or lecture content here..." />
            <small id="course-text-limit" className={text.length > 1000000 ? 'text-warning' : 'muted'}>
              {text.length.toLocaleString()} characters. Long courses are prepared in full — nothing is cut off.
            </small></>}
        <button className="button primary" disabled={mode === 'text' && text.length > 1000000} type="submit">
          Analyze course <Sparkles size={17} /></button>
      </form>
    </section>}
    <div className="section-heading"><div><span className="eyebrow">READY WHEN YOU ARE</span><h2>Your library <span className="count-pill">{courses.length}</span></h2></div></div>
    {courses.length ? <div className="course-grid">{courses.map((course) =>
      <button key={course.id} className="library-card" onClick={() => open(course.id)}>
        <span className="library-icon"><FileText size={25} /></span>
        <span className="library-body"><strong>{course.title}</strong><small>{
          course.status && course.status !== 'ready'
            ? course.status === 'failed'
              ? uiText(document.documentElement.lang || 'en').needsAttention
              : `${uiText(document.documentElement.lang || 'en').preparingCourse} · ${Math.round((course.progress || 0) / Math.max(course.total || 1, 1) * 100)}%`
            : `${course.analysis?.summary?.slice(0, 150) || 'Explore your course'}...`
        }</small>
          <span className="library-meta">{course.quizzes.length} {course.quizzes.length === 1 ? 'quiz' : 'quizzes'} · {new Date(course.created_at).toLocaleDateString()}</span></span>
        <span className="library-arrow"><ArrowRight size={18} /></span></button>)}</div>
      : <div className="empty-state"><BookOpen size={35} /><h3>A blank page is a beginning.</h3><p>Add your first course to see it here.</p>
        <button className="button primary top-gap" type="button" onClick={() => setShowUpload(true)}><Plus size={16} /> Add your first course</button></div>}
  </>
}

function QuizPanel({ course, run, busy, refresh, notify, user, initialGenerated = null, onOpenMistakes }) {
  const [generated, setGenerated] = useState(initialGenerated)
  const [quizId, setQuizId] = useState(initialGenerated?.quiz_id || initialGenerated?.id || null)
  const [answers, setAnswers] = useState({})
  const [result, setResult] = useState(null)
  const [mistakes, setMistakes] = useState({})
  const stored = course.quizzes.find((quiz) => quiz.id === quizId) || course.quizzes.at(-1)
  const active = generated || stored
  const questions = result?.questions || active?.questions || []
  const answeredCount = questions.filter((_, i) => answers[i] !== undefined).length
  const [quizMode, setQuizMode] = useState('smart')
  const [countPreset, setCountPreset] = useState('10')
  const [customCount, setCustomCount] = useState('10')
  const [difficulty, setDifficulty] = useState('mixed')
  const [coverage, setCoverage] = useState('entire_course')
  const [selectedConcepts, setSelectedConcepts] = useState([])
  const [jobProgress, setJobProgress] = useState(null)
  const [resumableJob, setResumableJob] = useState(null)
  const conceptTitles = [...new Set([
    ...(course.analysis?.concepts || []).map((c) => c.title).filter(Boolean),
    ...(course.concepts || []).map((c) => (typeof c === 'string' ? c : c.title)).filter(Boolean),
  ])]
  const s = uiText(user?.language || 'en')
  const tr3 = (en, fr, ar) => (user?.language === 'fr' ? fr : user?.language === 'ar' ? ar : en)
  useEffect(() => {
    if (initialGenerated) {
      setGenerated(initialGenerated)
      setQuizId(initialGenerated.quiz_id || initialGenerated.id || null)
      setResult(null); setAnswers({}); setMistakes({})
    }
  }, [initialGenerated])
  const requestedCount = countPreset === 'custom'
    ? Math.min(50, Math.max(1, Number.parseInt(customCount, 10) || 0))
    : Number.parseInt(countPreset, 10)
  const applyGenerated = async (data) => {
    if (data) { setGenerated(data); setQuizId(data.quiz_id); setResult(null); setAnswers({}); setMistakes({}); await refresh() }
  }
  const pollJob = async (jobId, total) => {
    for (let attempt = 0; attempt < 900; attempt += 1) {
      await new Promise((resolve) => setTimeout(resolve, 2000))
      let status
      try { status = await api(`/quiz/generate/${jobId}/status/`) } catch { continue }
      setJobProgress({
        jobId, generated: status.generated_count || 0, total: status.requested_count || total,
        status: status.status, error: status.error || null,
        nextAttemptIn: status.next_attempt_in || 0, cancellable: !!status.cancellable,
      })
      if (status.status === 'ready') { setJobProgress(null); setResumableJob(null); return status }
      if (status.status === 'failed' || status.status === 'cancelled') {
        setJobProgress(null)
        if (status.resumable) setResumableJob({ id: jobId, generated: status.generated_count || 0, total: status.requested_count || total })
        if (status.status === 'failed') notify(s.quizFailed)
        return null
      }
    }
    setJobProgress(null); notify('Quiz generation is taking longer than expected — check back shortly.')
    return null
  }
  const cancelJob = async () => {
    if (!jobProgress?.jobId) return
    try { await api(`/quiz/generate/${jobProgress.jobId}/cancel/`, { method: 'POST', body: {} }) } catch {}
  }
  const resumeJob = async () => {
    if (!resumableJob?.id) return
    const resumed = await run(`/quiz/generate/${resumableJob.id}/resume/`, {})
    if (resumed?.job_id) {
      setResumableJob(null)
      setJobProgress({ jobId: resumed.job_id, generated: resumed.generated_count || 0, total: resumed.requested_count || resumableJob.total, status: resumed.status, cancellable: true })
      const ready = await pollJob(resumed.job_id, resumed.requested_count || resumableJob.total)
      if (ready) await applyGenerated(ready)
    }
  }
  const generate = async () => {
    if (quizMode === 'custom' && countPreset === 'custom' && (!Number.parseInt(customCount, 10) || requestedCount < 1)) { notify(s.chooseCount); return }
    if (quizMode === 'custom' && coverage === 'concepts' && !selectedConcepts.length) { notify(s.chooseConcept); return }
    const data = await run('/quiz/generate/', quizMode === 'smart'
      ? { course_id: course.id, smart: true }
      : {
          course_id: course.id, question_count: requestedCount, difficulty, coverage,
          ...(coverage === 'concepts' ? { concepts: selectedConcepts } : {}),
        })
    if (data?.job_id) {
      setResumableJob(null)
      setJobProgress({ jobId: data.job_id, generated: data.generated_count || 0, total: data.requested_count || requestedCount, status: data.status || 'queued', cancellable: true })
      const ready = await pollJob(data.job_id, requestedCount)
      if (ready) await applyGenerated(ready)
      return
    }
    await applyGenerated(data)
  }
  const generateCorrective = async (question) => {
    const data = await run('/quiz/corrective/', { course_id: course.id, question_count: 4, difficulty: 'mixed', coverage: 'weak_points', details: `Corrective practice: create questions that address the same concept as this missed question, without repeating it verbatim. Missed question: ${question.question} Correct answer: ${question.options?.[question.correct_index] || ''}` })
    if (data) { await applyGenerated(data); notify('Corrective practice quiz ready — focused on the concept you missed.') }
  }
  const autoGenerateTried = useRef(false)
  useEffect(() => {
    // Guard against StrictMode double-invocation in dev firing two
    // generations (duplicate quota consumption) for the same mount.
    if (!generated && !stored && !autoGenerateTried.current) {
      autoGenerateTried.current = true
      generate()
    }
  }, [generated, stored])
  const submit = async (event) => {
    event.preventDefault()
    const ordered = questions.map((_, index) => answers[index])
    if (!navigator.onLine) {
      const accountKey = `studypilot.offline.${user?.username || 'anon'}`
      const clientAttemptId = crypto?.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
      let payloadHash = ''
      try {
        const msg = new TextEncoder().encode(JSON.stringify({answers: ordered, quiz_id: active.quiz_id || active.id}))
        const buf = await crypto.subtle.digest('SHA-256', msg)
        payloadHash = Array.from(new Uint8Array(buf)).map(b=>b.toString(16).padStart(2,'0')).join('')
      } catch {}
      try {
        await queueAttempt(accountKey, { client_attempt_id: clientAttemptId, quiz_id: active.quiz_id || active.id, answers: ordered, payload_hash: payloadHash })
        notify('Offline: attempt saved locally (encrypted). It will sync when you reconnect.')
      } catch (e) {
        notify(e.message || 'Offline pack is locked. Unlock it before saving attempts offline.')
      }
      return
    }
    const data = await run('/quiz/submit/', { quiz_id: active.quiz_id || active.id, answers: ordered })
    if (data) { setResult(data); await refresh(); notify(data.already_submitted ? 'Showing your original attempt. XP is awarded once per quiz.' : 'Quiz complete. Your progress has been saved!') }
  }
  return <div className="quiz-layout">
    <section className="surface inner-card">
    <div className="card-heading"><div><span className="eyebrow">PRACTICE MAKES PROGRESS</span><h3>Test your knowledge</h3></div><FileQuestion size={23} className="accent-icon" /></div>
    <p className="muted">Questions are generated from this course, never from thin air.</p>
    <div className="segmented top-gap" aria-label={s.quizCount}>
      <button type="button" className={quizMode === 'smart' ? 'selected' : ''} onClick={() => setQuizMode('smart')}>{s.smartMode}</button>
      <button type="button" className={quizMode === 'custom' ? 'selected' : ''} onClick={() => setQuizMode('custom')}>{s.customMode}</button>
    </div>
    {quizMode === 'smart'
      ? <p className="muted">{s.smartDescription}</p>
      : <>
    <div className="field"><label htmlFor="quiz-count">{s.quizCount}</label>
      <select id="quiz-count" value={countPreset} onChange={(e) => setCountPreset(e.target.value)}>
        {[5, 10, 20, 30, 50].map((n) => <option key={n} value={n}>{n} questions</option>)}
        <option value="custom">Custom number…</option>
      </select></div>
    {countPreset === 'custom' && <div className="field"><label htmlFor="quiz-custom-count">{s.quizCount} (1–50)</label>
      <input id="quiz-custom-count" type="number" min="1" max="50" value={customCount} onChange={(e) => setCustomCount(e.target.value)} /></div>}
    <div className="field"><label htmlFor="quiz-difficulty">{s.difficulty}</label>
      <select id="quiz-difficulty" value={difficulty} onChange={(e) => setDifficulty(e.target.value)}>
        <option value="easy">{s.easy}</option><option value="medium">{s.medium}</option>
        <option value="hard">{s.hard}</option><option value="mixed">{s.mixed}</option>
      </select></div>
    <div className="field"><label htmlFor="quiz-coverage">{s.coverage}</label>
      <select id="quiz-coverage" value={coverage} onChange={(e) => setCoverage(e.target.value)}>
        <option value="entire_course">{s.entireCourse}</option>
        <option value="concepts">{s.specificConcepts}</option>
        <option value="weak_points">{s.weakPoints}</option>
      </select></div>
    {coverage === 'concepts' && <div className="field"><span>Concepts to cover</span>
      {conceptTitles.length ? conceptTitles.map((title) => (
        <label key={title} className="option"><input type="checkbox" checked={selectedConcepts.includes(title)}
          onChange={(e) => setSelectedConcepts((old) => e.target.checked ? [...old, title] : old.filter((t) => t !== title))} />
          <span className="option-text">{title}</span></label>
      )) : <p className="muted">No concepts are available yet — generate Knowledge DNA first, or choose another coverage.</p>}</div>}
      </>}
    {jobProgress && <div className="field" aria-live="polite">
      <span>{s.quizPreparing} <AiDots /></span>
      <span>{jobProgress.generated} of {jobProgress.total} ready. {s.quizWaiting}</span>
      <span className="rail-bar quiz-progress-bar" role="progressbar" aria-label="Quiz generation progress" aria-valuemin={0} aria-valuemax={jobProgress.total} aria-valuenow={jobProgress.generated}>
        <span style={{ width: `${jobProgress.total ? Math.round((jobProgress.generated / jobProgress.total) * 100) : 0}%` }} /></span>
      {jobProgress.cancellable && <button type="button" className="button outline small" onClick={cancelJob}>{s.cancelGeneration}</button>}
    </div>}
    {resumableJob && !jobProgress && <div className="field">
      <span>{s.resumeSaved} ({resumableJob.generated} of {resumableJob.total})</span>
      <button type="button" className="button primary small" onClick={resumeJob} disabled={busy}>{s.resumeGeneration}</button>
    </div>}
    <button className="button outline" type="button" onClick={generate} disabled={busy || !!jobProgress}><Plus size={17} /> {s.generateQuiz}</button>
    {course.quizzes.length > 1 && <div className="field top-gap"><label htmlFor="quiz-select">Previous quizzes</label>
      <select id="quiz-select" value={quizId || stored?.id || ''} onChange={(e) => {
        setQuizId(e.target.value); setGenerated(null); setResult(null); setAnswers({})
      }}>{course.quizzes.map((quiz, index) => <option key={quiz.id} value={quiz.id}>Quiz {index + 1} · {new Date(quiz.created_at).toLocaleDateString()}</option>)}</select></div>}
    {questions.length ? <form onSubmit={submit} className="question-list">
      <div className="quiz-progress-head">
        <span>{active?.smart ? `${s.smartQuizLabel} · ` : ''}{result ? `Question ${questions.length} of ${questions.length} answered` : `${answeredCount} of ${questions.length} answered`}</span>
        <span className="rail-bar quiz-progress-bar" role="progressbar" aria-label="Quiz progress" aria-valuemin={0} aria-valuemax={questions.length} aria-valuenow={result ? questions.length : answeredCount}><span style={{ width: `${questions.length ? Math.round(((result ? questions.length : answeredCount) / questions.length) * 100) : 0}%` }} /></span>
      </div>
      {questions.map((question, index) => <fieldset key={`${active.id || active.quiz_id}-${index}`} className="question">
        <legend><span className="question-number">{String(index + 1).padStart(2, '0')}</span>{question.question}</legend>
        <div className="options">{question.options.map((option, optionIndex) => {
          const selected = (result?.answers || answers)[index] === optionIndex
          const correct = result && question.correct_index === optionIndex
          return <label key={optionIndex} className={`option ${selected ? 'chosen' : ''} ${correct ? 'correct' : ''} ${result && selected && !correct ? 'incorrect' : ''}`}>
            <input type="radio" name={`question-${index}`} checked={selected} disabled={!!result}
              onChange={() => setAnswers((old) => ({ ...old, [index]: optionIndex }))} required />
            <span className="option-letter">{String.fromCharCode(65 + optionIndex)}</span><span className="option-text">{option}</span>
            {correct && <Check size={18} />}</label>
        })}</div>
        {result && <p className={`answer-explanation ${result.answers?.[index] === question.correct_index ? 'exp-ok' : 'exp-bad'}`}><strong>Why:</strong> {question.explanation} <small>Source: “{question.source_quote}”</small></p>}
        {result && result.answers?.[index] !== question.correct_index && <div className="top-gap">
          <div className="action-row">
          <button type="button" className="button outline small" onClick={async () => {
            const data = await run('/mistake-diagnosis/', { course_id: course.id, attempt_id: result.attempt_id, question_index: index, language: user?.language || 'en', details: `Question: ${question.question}\nSelected: ${question.options[result.answers[index]] || ''}\nCorrect: ${question.options[question.correct_index] || ''}` })
            if (data) setMistakes((m) => ({ ...m, [index]: data }))
          }}>Understand my mistake</button>
          <button type="button" className="button primary small" disabled={busy} onClick={() => generateCorrective(question)}><Target size={15} /> Corrective practice</button>
          {onOpenMistakes && <button type="button" className="button outline small" onClick={() => onOpenMistakes(course.id, result.attempt_id)}><FileQuestion size={15} /> {tr3('Open in Mistake Detective', "Ouvrir dans le Détective d'erreurs", 'افتح في محقق الأخطاء')}</button>}
          </div>
          {mistakes[index] && <div className="answer-explanation top-gap"><strong>Possible misconception (hypothesis):</strong> {mistakes[index].misconceptions?.[0]?.detail || mistakes[index].mistake?.[0]?.explanation || 'Review the course source.'}
            {mistakes[index].misconceptions?.[0]?.source_quote && <small> Source: “{mistakes[index].misconceptions[0].source_quote}”</small>}
          </div>}
        </div>}
      </fieldset>)}
      {result ? <div className="score-panel"><Trophy size={27} /><span><strong>{result.correct} / {result.total} correct</strong>
        <small>{result.already_submitted ? 'Your saved first attempt' : 'Keep learning, keep growing.'}</small></span></div>
        : <button className="button primary" type="submit" disabled={questions.some((_, index) => answers[index] === undefined)}>Submit answers <ArrowRight size={16} /></button>}
    </form> : <div className="empty-small"><FileQuestion size={27} /><p>Generate a quiz when you feel ready to practice.</p></div>}
    </section>
    <aside className="surface inner-card quiz-rail">
      <h3>Quiz Progress</h3>
      <p className="muted">{result ? `All ${questions.length} questions answered` : `${answeredCount} of ${questions.length} answered`}</p>
      <div className="rail-bar" role="progressbar" aria-label="Quiz completion" aria-valuemin={0} aria-valuemax={questions.length || 1} aria-valuenow={result ? questions.length : answeredCount}><span style={{ width: `${questions.length ? Math.round(((result ? questions.length : answeredCount) / questions.length) * 100) : 0}%` }} /></div>
      {result ? <>
        <div className="rail-row"><span>Correct answers</span><strong>{result.correct}</strong></div>
        <div className="rail-row"><span>Incorrect answers</span><strong>{result.total - result.correct}</strong></div>
        <div className="rail-row"><span>Score</span><strong>{result.total ? Math.round((result.correct / result.total) * 100) : 0}%</strong></div>
        <p className="muted">This result was graded by the server and recorded as learning evidence.</p>
        {onOpenMistakes && result.total > result.correct && <button className="button outline small" type="button" onClick={() => onOpenMistakes(course.id, result.attempt_id)}><FileQuestion size={15} /> {tr3('Open in Mistake Detective', "Ouvrir dans le Détective d'erreurs", 'افتح في محقق الأخطاء')}</button>}
        <button className="button primary small" type="button" disabled={busy} onClick={generate}><Plus size={15} /> Practice again</button>
      </> : <p className="muted">Answer every question, then submit. Your score and explanations will appear here.</p>}
    </aside>
  </div>
}

function TutorPanel({ course, history, run, busy, refresh, stats, lang = 'en', initialMode = 'tutor' }) {
  const [question, setQuestion] = useState('')
  const [response, setResponse] = useState(null)
  const [followUps, setFollowUps] = useState(null)
  const [mode, setMode] = useState(initialMode === 'teach_back' ? 'teach_back' : 'tutor')
  const [teachBackSession, setTeachBackSession] = useState(null)
  const [verification, setVerification] = useState(null)
  const [vAnswers, setVAnswers] = useState({})
  const [vResult, setVResult] = useState(null)
  const messages = history.filter((message) => message.course_id === course.id).slice(0, 8).reverse()
  const [streaming, setStreaming] = useState(false)
  const streamTutor = async (questionText, historyPayload) => {
    // Genuine token streaming via SSE. Returns true on validated completion,
    // false on a handled stream error (partial discarded), null to fall back
    // to the regular endpoint (e.g. no streaming support / mocked fetch).
    let res
    try {
      const token = decodeURIComponent(
        document.cookie.split('; ').find((c) => c.startsWith('csrftoken='))?.slice(10) || '',
      )
      res = await fetch('/api/tutor/stream/', {
        method: 'POST', credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token },
        body: JSON.stringify({ course_id: course.id, details: questionText, history: historyPayload }),
      })
    } catch { return null }
    if (!res?.ok || !res.body?.getReader) return null
    const previous = response
    setStreaming(true)
    setResponse({ answer: '', source_quote: '' })
    try {
      const reader = res.body.getReader()
      const decoder = new TextDecoder()
      let buffer = ''
      for (;;) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() || ''
        for (const line of lines) {
          if (!line.startsWith('data:')) continue
          let event
          try { event = JSON.parse(line.slice(5).trim()) } catch { continue }
          if (event.type === 'delta') {
            setResponse((prev) => ({ answer: (prev?.answer || '') + event.text, source_quote: prev?.source_quote || '' }))
          } else if (event.type === 'done') {
            setResponse({ answer: event.answer, source_quote: event.source_quote })
            setStreaming(false)
            await refresh()
            return true
          } else if (event.type === 'error') {
            setResponse(previous)
            setStreaming(false)
            notify(event.message || 'Tutor request failed. Please try again.')
            return false
          }
        }
      }
    } catch {
      setResponse(previous)
      setStreaming(false)
      return null
    }
    setResponse(previous)
    setStreaming(false)
    return null
  }
  const submit = async (event) => {
    event.preventDefault()
    if (mode === 'teach_back') {
      const data = await run('/teach-back/', { course_id: course.id, details: question, session_id: teachBackSession || undefined })
      if (data) { setResponse(data); setTeachBackSession(data.session_id || teachBackSession); setQuestion(''); await refresh() }
      return
    }
    const historyPayload = messages.flatMap((item) => [
      { role: 'user', content: item.question }, { role: 'assistant', content: item.answer },
    ]).slice(-12)
    const questionText = question
    setQuestion('')
    const streamed = await streamTutor(questionText, historyPayload)
    if (streamed === true) return
    if (streamed === false) { setQuestion(questionText); return }
    const data = await run('/tutor/', { course_id: course.id, details: questionText, history: historyPayload })
    if (data) { setResponse(data); await refresh() } else setQuestion(questionText)
  }
  const suggest = async () => {
    const data = await run('/follow-ups/', {
      course_id: course.id, details: response?.answer || messages.at(-1)?.answer || '',
    })
    if (data) setFollowUps(data.items)
  }
  const startVerification = async () => {
    const data = await run('/quiz/generate/', { course_id: course.id, details: `Verification assessment after a Teach Back session in this course. Feedback given: ${response?.feedback || ''} Follow-up question: ${response?.follow_up_question || ''} Create a short verification quiz on the same concept the student explained.` })
    if (data) { setVerification(data); setVAnswers({}); setVResult(null) }
  }
  const submitVerification = async (event) => {
    event.preventDefault()
    const qs = verification.questions || []
    const data = await run('/quiz/submit/', { quiz_id: verification.quiz_id || verification.id, answers: qs.map((_, i) => vAnswers[i]) })
    if (data) { setVResult(data); await refresh() }
  }
  const conceptsCount = course.analysis?.concepts?.length || 0
  const suggestedPrompts = lang === 'fr' ? [
    'Explique simplement les concepts principaux de ce cours.',
    "Donne-moi une courte question d'entraînement sur ce cours.",
    'Quelles sont les erreurs fréquentes à éviter dans ce cours ?',
    'Résume ce cours pour réviser.',
  ] : lang === 'ar' ? [
    'اشرح المفاهيم الرئيسية لهذا المقرر ببساطة.',
    'أعطني سؤال تدريب قصير حول هذا المقرر.',
    'ما هي الأخطاء الشائعة التي يجب تجنبها في هذا المقرر؟',
    'لخص هذا المقرر للمراجعة.',
  ] : [
    'Explain the main concepts of this course simply.',
    'Give me a short practice question about this course.',
    'What are the most common mistakes to avoid in this course?',
    'Summarize this course for revision.',
  ]
  return <div className="tutor-layout">
    <section className="surface inner-card tutor-main">
    <div className="card-heading"><div><span className="eyebrow">ASK AWAY</span><h3>{mode === 'teach_back' ? 'Teach Back AI' : 'Your course tutor'}</h3></div><MessageCircle size={23} className="accent-icon" /></div>
    <div className="segmented top-gap" aria-label="Tutor mode">
      <button type="button" className={mode === 'tutor' ? 'selected' : ''} onClick={() => setMode('tutor')}>AI Tutor</button>
      <button type="button" className={mode === 'teach_back' ? 'selected' : ''} onClick={() => setMode('teach_back')}>Teach Back</button>
    </div>
    <p className="muted">{mode === 'teach_back' ? 'Explain the concept in your own words. The AI will ask follow-up questions and give provisional grounded feedback.' : 'Ask anything about this course. Answers include a real excerpt from your material.'}</p>
    <div className="chat-feed" role="log" aria-label="Tutor conversation" aria-live="polite">
      {messages.length === 0 && !response && <div className="empty-small"><Brain size={27} /><p>Curiosity is always welcome here. Ask your first question!</p></div>}
      {messages.map((item) => <div className="chat-pair" key={item.id}>
        <p className="chat-bubble user-bubble">{item.question}</p>
        <div className="chat-bubble ai-bubble"><span className="ai-avatar"><Sparkles size={17} /></span><div className="chat-content"><RichText text={item.answer} />{item.source_quote ? <span className="source-pill"><BookOpen size={13} /> Source: “{item.source_quote}”</span> : null}</div></div>
      </div>)}
      {response && !messages.some((item) => item.answer === response.answer) && <div className="chat-bubble ai-bubble">
        <span className="ai-avatar"><Sparkles size={17} /></span><div className="chat-content">{streaming && !response.answer && <span className="tutor-thinking"><AiDots /> {uiText(lang).tutorThinking}</span>}<RichText text={response.answer} />{response.feedback ? <p><strong>Feedback (provisional):</strong> {response.feedback}</p> : null}{response.follow_up_question ? <p><strong>Follow-up:</strong> {response.follow_up_question}</p> : null}{response.source_quote ? <span className="source-pill"><BookOpen size={13} /> Source: “{response.source_quote}”</span> : null}</div></div>}
    </div>
    <form className="chat-form" onSubmit={submit}>
      <label className="sr-only" htmlFor="tutor-question">{uiText(lang).tutorAskLabel}</label>
      <input id="tutor-question" value={question} maxLength={4000} required onChange={(e) => setQuestion(e.target.value)}
        placeholder={uiText(lang).tutorPlaceholder} />
      <button className="button primary" type="submit" aria-label="Send question" disabled={streaming || busy}><Send size={18} /></button>
    </form>
    <button className="button outline small top-gap" onClick={suggest}>
      <Sparkles size={16} /> Suggest follow-up questions
    </button>
    {followUps?.length > 0 && <div className="followup-list" aria-label="Suggested follow-up questions">
      {followUps.map((item, index) => <button className="followup-item" key={index} onClick={() => {
        setQuestion(item.title); document.getElementById('tutor-question')?.focus()
      }}><strong>{item.title}</strong><small>{item.detail} · “{item.source_quote}”</small></button>)}
    </div>}
    {mode === 'teach_back' && response && <div className="verification-box top-gap">
      <h4>Verification assessment</h4>
      <p className="muted">Turn your explanation into recorded learning evidence with a short server-graded quiz. AI feedback alone never proves mastery.</p>
      {!verification && <button className="button primary small" type="button" disabled={busy} onClick={startVerification}><FileQuestion size={15} /> Take verification quiz</button>}
      {verification && !vResult && <form onSubmit={submitVerification} className="question-list">
        {(verification.questions || []).map((q, qi) => <fieldset key={qi} className="question"><legend>{q.question}</legend>
          <div className="options">{(q.options || []).map((o, oi) => <label key={oi} className={`option ${vAnswers[qi] === oi ? 'chosen' : ''}`}><input type="radio" name={`verification-${qi}`} checked={vAnswers[qi] === oi} required onChange={() => setVAnswers((old) => ({ ...old, [qi]: oi }))} /><span className="option-letter">{String.fromCharCode(65 + oi)}</span><span className="option-text">{o}</span></label>)}</div></fieldset>)}
        <button className="button primary small" type="submit">Submit verification</button></form>}
      {vResult && <p className="answer-explanation exp-ok"><strong>Verification result: {vResult.correct} / {vResult.total} correct.</strong> Graded by the server and recorded as learning evidence.</p>}
    </div>}
    </section>
    <aside className="tutor-rail">
      <section className="surface inner-card">
        <div className="rail-heading"><BookOpen size={18} /><h3>Course Context</h3></div>
        <p className="rail-course"><strong>{course.title}</strong><small>{conceptsCount ? `${conceptsCount} key concepts` : 'Concepts from course analysis'}</small></p>
        <p className="rail-active"><span className="dot-ok" /> Course context active</p>
      </section>
      <section className="surface inner-card">
        <div className="rail-heading"><Target size={18} /><h3>Your Learning Progress</h3></div>
        <div className="rail-row"><span>Quiz accuracy</span><strong>{stats?.accuracy || 0}%</strong></div>
        <div className="rail-bar" role="progressbar" aria-label="Quiz accuracy" aria-valuemin={0} aria-valuemax={100} aria-valuenow={stats?.accuracy || 0}><span style={{ width: `${stats?.accuracy || 0}%` }} /></div>
        <div className="rail-row"><span>Quizzes completed</span><strong>{stats?.quizzes_completed || 0}</strong></div>
        <div className="rail-row"><span>Total XP</span><strong>{stats?.xp || 0}</strong></div>
        <div className="rail-row"><span>Day streak</span><strong>{stats?.streak || 0}</strong></div>
      </section>
      <section className="surface inner-card">
        <div className="rail-heading"><Sparkles size={18} /><h3>Suggested Prompts</h3></div>
        <div className="rail-prompts">
          {suggestedPrompts.map((prompt) => <button key={prompt} type="button" className="rail-prompt" onClick={() => { setQuestion(prompt); document.getElementById('tutor-question')?.focus() }}><MessageCircle size={14} /> {prompt}</button>)}
        </div>
      </section>
    </aside>
  </div>
}

function CourseDetail({ course, back, run, busy, refresh, history, results = [], notify, exportPdf, retry, initialTab = 0, user, stats, onOpenMistakes, onCorrectiveGenerated, initialTutorMode = 'tutor', initialGeneratedQuiz = null }) {
  const tabIds = ['overview', 'notes', 'quiz', 'tutor', 'dna', 'mistakes']
  const tabLabels = {
    overview: ['Overview', 'Aperçu', 'نظرة عامة'],
    notes: ['Revision notes', 'Notes de révision', 'ملاحظات المراجعة'],
    quiz: ['Practice quiz', 'Quiz d’entraînement', 'اختبار تدريبي'],
    tutor: ['AI tutor', 'Tuteur IA', 'المعلم الذكي'],
    dna: ['Knowledge DNA', 'ADN des connaissances', 'خريطة المعرفة'],
    mistakes: ['Mistake Detective', "Détective d'erreurs", 'محقق الأخطاء'],
  }
  const tabLabel = (id) => {
    const labels = tabLabels[id] || [id]
    return user?.language === 'fr' ? labels[1] : user?.language === 'ar' ? labels[2] : labels[0]
  }
  const [tab, setTab] = useState(tabIds[initialTab] || 'overview')
  const [dna, setDna] = useState(null)
  const [dnaLoading, setDnaLoading] = useState(false)
  const loadDna = async () => {
    setDnaLoading(true)
    try { setDna(await api(`/courses/${course.id}/knowledge-dna/`)) } catch (e) { notify(e.message) }
    finally { setDnaLoading(false) }
  }
  const generateDna = async () => {
    const data = await run('/knowledge-dna/', { course_id: course.id, details: 'Extract key concepts and prerequisite relationships for this course.' })
    if (data) { notify('Knowledge DNA updated.'); await loadDna() }
  }
  useEffect(() => { if (tab === 'dna' && !dna && !dnaLoading) loadDna() }, [tab])
  const onTabKey = (event, id) => {
    const current = tabIds.indexOf(id)
    const next = event.key === 'ArrowRight' ? (current + 1) % tabIds.length :
      event.key === 'ArrowLeft' ? (current + tabIds.length - 1) % tabIds.length : event.key === 'Home' ? 0 : event.key === 'End' ? tabIds.length - 1 : -1
    if (next >= 0) {
      event.preventDefault()
      setTab(tabIds[next])
      event.currentTarget.parentElement.querySelectorAll('[role="tab"]')[next].focus()
    }
  }
  const dnaColors = { consistent_recent_practice: '#22c55e', developing: '#eab308', needs_practice: '#ef4444', unassessed: '#64748b' }
  const dnaNodes = (dna?.concepts || []).map((c, i, arr) => { const a = (i / Math.max(1, arr.length)) * Math.PI * 2 - Math.PI / 2; return { c, x: 200 + Math.cos(a) * 148, y: 104 + Math.sin(a) * 76 } })
  const analysis = course.analysis || {}
  if (course.status && course.status !== 'ready') {
    const progress = Math.round((course.progress || 0) / Math.max(course.total || 1, 1) * 100)
    const s = uiText(user?.language || 'en')
    const stage = progress < 34 ? s.analysisReading : progress < 67 ? s.analysisFinding : progress < 100 ? s.analysisPreparing : s.analysisReady
    return <>
      <button className="back-link" onClick={back}><ArrowLeft size={17} /> Back to courses</button>
      <div className="page-heading"><div><span className="eyebrow">YOUR COURSE</span><h1>{course.title}</h1>
        <p>{s.analysisWaiting}</p></div></div>
      <section className="surface inner-card" role="status" aria-live="polite">
        <div className="card-heading"><div><span className="eyebrow">YOUR COURSE IS SAFE</span>
          <h3>{course.status === 'failed' ? s.analysisFailedTitle : stage}</h3></div>
          {course.status !== 'failed' && <AiDots />}</div>
        <div className="progress-track" role="progressbar" aria-label="Course analysis progress"
          aria-valuenow={course.progress || 0} aria-valuemin={0} aria-valuemax={course.total || 1}>
          <div style={{ width: `${progress}%` }} /></div>
        {course.status === 'failed'
          ? <><p className="muted">{s.analysisFailedBody}</p>
            <button className="button primary" onClick={() => retry(course.id)}>{s.retryPrepare} <ArrowRight size={16} /></button></>
          : <><p><strong>{progress}%</strong> · {stage}</p>
            <p className="muted">{s.analysisWaiting}</p></>}
      </section>
    </>
  }
  return <>
    <button className="back-link" onClick={back}><ArrowLeft size={17} /> Back to courses</button>
    <div className="course-band">
    <div className="page-heading course-band-head"><div><span className="eyebrow">COURSE WORKSPACE</span><h1>{course.title}</h1>
      <p>Your course, distilled into the things that matter most.</p>
      <div className="course-chips"><span><BookOpen size={13} /> {analysis.concepts?.length || 0} key concepts</span><span><FileQuestion size={13} /> {course.quizzes?.length || 0} quizzes</span></div></div>
      <div className="action-row"><button className="button outline" aria-current={tab === 'tutor' ? 'page' : undefined} onClick={() => setTab('tutor')}>AI tutor</button><button className="button outline" onClick={async () => { notify(uiText(user?.language || 'en').reanalyzing); await run(`/courses/${course.id}/reanalyze/`, {}); await refresh() }}><RefreshCw size={15} /> {uiText(user?.language || 'en').refreshAnalysis}</button><button className="button outline" onClick={() => {
        const key = `studypilot.offline.${user?.username || 'anon'}`
        const existing = JSON.parse(localStorage.getItem(key) || '{"courses":{}}')
        existing.courses = existing.courses || {}
        existing.courses[course.id] = { id: course.id, title: course.title, saved_at: new Date().toISOString() }
        localStorage.setItem(key, JSON.stringify(existing))
        notify('Offline pack metadata saved. Use Export Center to encrypt and download private study materials.')
      }}>Save offline</button><span className="heading-icon"><BookOpen size={28} /></span></div></div>
    <div className="tabs" role="tablist" aria-label="Course sections">
      {tabIds.map((id) => { const label = tabLabel(id); return (
        <button key={id} id={`course-tab-${id}`} type="button" role="tab" aria-selected={tab === id}
          aria-current={tab === id ? 'page' : undefined}
          aria-controls="course-panel" tabIndex={tab === id ? 0 : -1} className={tab === id ? 'tabs-btn active' : 'tabs-btn'}
          onKeyDown={(event) => onTabKey(event, id)} onClick={() => setTab(id)}>{label}</button>);})}</div>
    </div>
    <div id="course-panel" role="tabpanel" aria-labelledby={`course-tab-${tab}`} tabIndex={0}>
    {tab === 'overview' && <div className="course-content-grid">
      <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">THE BIG PICTURE</span><h3>Course summary</h3></div>
        <button className="icon-button" onClick={() => exportPdf('summary', course.id)} aria-label="Download course summary PDF"><Download size={18} /></button></div>
        {analysis.sections?.length > 1
          ? analysis.sections.map((section) => <article className="note-row" key={section.number}>
            <span className="note-bullet">{section.number}</span><div>
              <h4>Section {section.number}</h4><p className="prose">{section.summary}</p>
              <small>Based on: “{section.source_quote}”</small>
            </div></article>)
          : <><p className="prose">{analysis.summary}</p><p className="source-line">Based on: “{analysis.source_quote}”</p></>}</section>
      <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">REMEMBER THESE</span><h3>Key concepts</h3></div><Sparkles size={21} className="accent-icon" /></div>
        <div className="concept-list">{analysis.concepts?.map((concept, index) => <article key={index}>
          <span className="concept-number">{String(index + 1).padStart(2, '0')}</span>
          <div><h4>{concept.title}</h4><p>{concept.detail}</p><small>“{concept.source_quote}”</small></div></article>)}</div></section>
    </div>}
    {tab === 'notes' && <section className="surface inner-card"><div className="card-heading"><div><span className="eyebrow">YOUR STUDY COMPANION</span><h3>Revision notes</h3></div>
      <button className="button outline small" onClick={() => exportPdf('notes', course.id)}><Download size={16} /> Download PDF</button></div>
      {analysis.revision_notes?.map((note, index) => <article className="note-row" key={index}>
        <span className="note-bullet">{index + 1}</span><div><h4>{note.title}</h4><p>{note.detail}</p><small>From your course: “{note.source_quote}”</small></div></article>)}
      {analysis.key_definitions?.length > 0 && <>
        <div className="card-heading top-gap"><div><span className="eyebrow">SAY IT IN ONE BREATH</span><h3>Key definitions</h3></div></div>
        {analysis.key_definitions.map((def, index) => <article className="note-row" key={index}>
          <span className="note-bullet">{index + 1}</span><div><h4>{def.term}</h4><p>{def.definition}</p><small>From your course: “{def.source_quote}”</small></div></article>)}
      </>}</section>}
    {tab === 'quiz' && <QuizPanel course={course} run={run} busy={busy} refresh={refresh} notify={notify} user={user} initialGenerated={initialGeneratedQuiz} onOpenMistakes={onOpenMistakes} />}
    {tab === 'tutor' && <TutorPanel course={course} history={history} run={run} busy={busy} refresh={refresh} stats={stats} lang={user?.language || 'en'} initialMode={initialTutorMode} />}
    {tab === 'dna' && <section className="surface inner-card">
      <div className="card-heading"><div><span className="eyebrow">KNOWLEDGE DNA</span><h3>Concept map</h3></div>
        <button className="button outline small" onClick={generateDna} disabled={busy || dnaLoading}><Sparkles size={16} /> {dna?.concepts?.length ? 'Refresh Knowledge DNA' : 'Generate Knowledge DNA'}</button></div>
      <p className="muted">Concepts and prerequisites are grounded in this course. Mastery is based on recorded evidence only.</p>
      {dnaLoading && <div role="status"><p className="muted">{uiText(user?.language || 'en').dnaLoading}</p><SkeletonLines count={4} /></div>}
      {!dnaLoading && !dna?.concepts?.length && <div className="empty-small"><Brain size={27} /><p>No Knowledge DNA yet. Generate it to see concepts, prerequisites, and evidence-based mastery.</p></div>}
      {!!dna?.concepts?.length && <><svg className="dna-big-graph" viewBox="0 0 400 212" role="img" aria-label="Knowledge DNA concept graph">
        {dnaNodes.flatMap(({ c, x, y }) => (c.relations || []).map((r, ri) => { const t = dnaNodes.find((n) => n.c.title === r.to_title); return t ? <line key={`${c.title}-${ri}`} x1={x} y1={y} x2={t.x} y2={t.y} stroke="#7dd3fc" strokeWidth="2" opacity="0.7" /> : null }))}
        {dnaNodes.map(({ c, x, y }) => <circle key={c.id || c.title} cx={x} cy={y} r="23" fill={dnaColors[c.mastery?.category] || dnaColors.unassessed} stroke="#fff" strokeWidth="2.5" />)}
        <circle cx="200" cy="104" r="29" fill="#2563eb" stroke="#22d3ee" strokeWidth="2.5" />
      </svg>
      <div className="concept-list">{dna.concepts.map((concept) => <article key={concept.id} className="note-row">
        <span className="note-bullet"><Brain size={14} /></span>
        <div>
          <h4>{concept.title}</h4>
          <p>{concept.detail}</p>
          <small>Source: “{concept.source_quote}”</small>
          <p className="muted"><strong>Mastery:</strong> {concept.mastery?.category || 'unassessed'} · Evidence: {concept.mastery?.evidence_count || 0} · Correct: {concept.mastery?.observed_correct || 0}</p>
          {['needs_practice', 'developing'].includes(concept.mastery?.category) && <button type="button" className="button outline small top-gap" onClick={() => setTab('quiz')}><Target size={14} /> Practice {concept.title}</button>}
          {concept.relations?.length > 0 && <p className="muted"><strong>Prerequisites/links:</strong> {concept.relations.map(r => `${r.to_title} (${r.type})`).join(', ')}</p>}
        </div>
      </article>)}</div></>}
    </section>}
    {tab === 'mistakes' && <MistakeDetectivePage lang={user?.language || 'en'} run={run} busy={busy} notify={notify} embedded
      lockedCourseId={course.id} initialCourseId={course.id}
      initialAttemptId={results.find((result) => result.course_id === course.id && result.total > result.correct)?.id || ''}
      onCorrectiveGenerated={onCorrectiveGenerated}
      onOpenCourse={(id, tabIndex) => { if (id === course.id) setTab(tabIds[tabIndex] || 'quiz') }} />}
    </div>
  </>
}

function SearchPage({ query, setQuery, results, perform, busy, open }) {
  const inputRef = useRef(null)
  useEffect(() => { inputRef.current?.focus() }, [])
  return <><div className="course-band"><div className="page-heading course-band-head"><div><span className="eyebrow">FIND YOUR NEXT ANSWER</span><h1>Search everything</h1>
    <p>One place to find courses, notes, quizzes and tutor conversations.</p></div><span className="heading-icon"><Search size={28} /></span></div></div>
    <form className="surface search-box" onSubmit={(event) => { event.preventDefault(); perform(query) }} role="search">
      <label htmlFor="global-search" className="sr-only">Search your learning materials</label><Search size={22} />
      <input id="global-search" ref={inputRef} type="search" value={query} onChange={(e) => setQuery(e.target.value)}
        minLength={2} maxLength={100} required placeholder="Search a concept, course, question..." />
      <button className="button primary" type="submit">Search <ArrowRight size={16} /></button></form>
    <div className="section-heading"><div><span className="eyebrow">YOUR RESULTS</span><h2>{results ? `${results.length} matches found` : 'Everything in reach'}</h2></div></div>
    {results?.length ? <div className="search-results">{results.map((item, index) =>
      <button className="result-row" key={`${item.type}-${item.course_id}-${index}`} onClick={() => open(item)}>
        <span className="result-icon">{item.type === 'quiz' ? <FileQuestion size={21} /> :
          item.type === 'conversation' ? <MessageCircle size={21} /> : <BookOpen size={21} />}</span>
        <span><span className="result-category">{item.type}</span><strong>{item.title}</strong><small>{item.snippet}</small></span>
        <ArrowRight size={18} /></button>)}</div> : <div className="empty-state"><Search size={34} />
      <h3>{results ? 'No matches just yet' : 'Your knowledge is a search away'}</h3>
      <p>{results ? 'Try another keyword or a shorter phrase.' : 'Search across all your saved learning materials.'}</p></div>}
  </>
}

function MistakeDetectivePage({ lang = 'en', run, busy, notify, initialCourseId = '', initialAttemptId = '', lockedCourseId = '', embedded = false, onCorrectiveGenerated, onOpenCourse }) {
  const copy = {
    en: {
      eyebrow: 'LEARN FROM EVERY ANSWER', title: 'Mistake Detective', intro: 'Review the answers you missed, understand what may have misled you, and practice the exact idea again.',
      chooseCourse: 'Course', chooseAttempt: 'Completed quiz attempt', loading: 'Loading your saved quiz analysis…', loadError: 'We could not load this analysis. Please try again.', retry: 'Try again',
      noAttemptsTitle: 'No completed quiz yet', noAttemptsBody: 'Complete a quiz first. Your incorrect answers will then appear here for review.', openCourses: 'Open my courses',
      score: 'Quiz score', correct: 'correct', mistakes: 'mistakes to review', diagnosed: 'with a saved diagnosis', noWrongTitle: 'No mistakes in this attempt', noWrongBody: 'Every answer in this attempt was correct. Choose another attempt to review its mistakes.',
      question: 'Question', yourAnswer: 'Your answer', correctAnswer: 'Correct answer', why: 'Why this is correct', source: 'Course source',
      misconception: 'Possible misconception', diagnosisMissing: 'No diagnosis saved yet', diagnosisMissingBody: 'The explanation and source below come from your saved quiz. Generate a provisional hypothesis only when you want one.',
      diagnose: 'Diagnose this mistake', diagnosing: 'Diagnosing…', savedDiagnosis: 'Saved diagnosis loaded.', diagnosisReady: 'Diagnosis ready and saved.',
      recommendations: 'Targeted review', reviewSource: 'Review the source passage', practice: 'Corrective practice', practiceReady: 'Corrective practice is ready in the quiz tab.', openCourse: 'Open course quiz', attempt: 'Attempt',
      citationUnavailable: 'No source quote was stored with this question.',
    },
    fr: {
      eyebrow: 'APPRENDRE DE CHAQUE RÉPONSE', title: "Détective d'erreurs", intro: 'Revoyez les réponses manquées, comprenez ce qui a pu vous induire en erreur, puis retravaillez l’idée exacte.',
      chooseCourse: 'Cours', chooseAttempt: 'Tentative de quiz terminée', loading: 'Chargement de l’analyse de votre quiz enregistré…', loadError: 'Nous n’avons pas pu charger cette analyse. Veuillez réessayer.', retry: 'Réessayer',
      noAttemptsTitle: 'Aucun quiz terminé pour le moment', noAttemptsBody: 'Terminez d’abord un quiz. Vos réponses incorrectes apparaîtront ensuite ici pour révision.', openCourses: 'Ouvrir mes cours',
      score: 'Score du quiz', correct: 'correctes', mistakes: 'erreurs à revoir', diagnosed: 'avec un diagnostic enregistré', noWrongTitle: 'Aucune erreur dans cette tentative', noWrongBody: 'Toutes les réponses de cette tentative sont correctes. Choisissez une autre tentative pour revoir ses erreurs.',
      question: 'Question', yourAnswer: 'Votre réponse', correctAnswer: 'Bonne réponse', why: 'Pourquoi c’est correct', source: 'Source du cours',
      misconception: 'Idée reçue possible', diagnosisMissing: 'Aucun diagnostic enregistré', diagnosisMissingBody: 'L’explication et la source ci-dessous proviennent de votre quiz enregistré. Générez une hypothèse provisoire seulement si vous le souhaitez.',
      diagnose: 'Analyser cette erreur', diagnosing: 'Analyse…', savedDiagnosis: 'Diagnostic enregistré chargé.', diagnosisReady: 'Diagnostic prêt et enregistré.',
      recommendations: 'Révision ciblée', reviewSource: 'Revoir le passage source', practice: 'Exercice correctif', practiceReady: 'L’exercice correctif est prêt dans l’onglet Quiz.', openCourse: 'Ouvrir le quiz du cours', attempt: 'Tentative',
      citationUnavailable: 'Aucune citation source n’est enregistrée pour cette question.',
    },
    ar: {
      eyebrow: 'تعلّم من كل إجابة', title: 'محقق الأخطاء', intro: 'راجع الإجابات التي أخطأت فيها، وافهم ما قد يكون ضلّلك، ثم تدرّب على الفكرة نفسها مجدداً.',
      chooseCourse: 'المقرر', chooseAttempt: 'محاولة اختبار مكتملة', loading: 'جارٍ تحميل تحليل الاختبار المحفوظ…', loadError: 'تعذر تحميل هذا التحليل. يرجى المحاولة مجدداً.', retry: 'حاول مجدداً',
      noAttemptsTitle: 'لا يوجد اختبار مكتمل بعد', noAttemptsBody: 'أكمل اختباراً أولاً. ستظهر إجاباتك الخاطئة هنا بعد ذلك للمراجعة.', openCourses: 'افتح مقرراتي',
      score: 'نتيجة الاختبار', correct: 'صحيحة', mistakes: 'أخطاء للمراجعة', diagnosed: 'بتشخيص محفوظ', noWrongTitle: 'لا أخطاء في هذه المحاولة', noWrongBody: 'كل إجابات هذه المحاولة صحيحة. اختر محاولة أخرى لمراجعة أخطائها.',
      question: 'سؤال', yourAnswer: 'إجابتك', correctAnswer: 'الإجابة الصحيحة', why: 'لماذا هذه هي الإجابة الصحيحة', source: 'مصدر المقرر',
      misconception: 'تصور خاطئ محتمل', diagnosisMissing: 'لا يوجد تشخيص محفوظ بعد', diagnosisMissingBody: 'الشرح والمصدر أدناه محفوظان من اختبارك. أنشئ فرضية مؤقتة فقط عند الحاجة إليها.',
      diagnose: 'شخّص هذا الخطأ', diagnosing: 'جارٍ التشخيص…', savedDiagnosis: 'تم تحميل التشخيص المحفوظ.', diagnosisReady: 'التشخيص جاهز ومحفوظ.',
      recommendations: 'مراجعة موجهة', reviewSource: 'راجع المقطع المصدر', practice: 'تدريب تصحيحي', practiceReady: 'التدريب التصحيحي جاهز في تبويب الاختبار.', openCourse: 'افتح اختبار المقرر', attempt: 'محاولة',
      citationUnavailable: 'لا يوجد مصدر محفوظ لهذا السؤال.',
    },
  }[lang] || {}
  const enCopy = {
    eyebrow: 'LEARN FROM EVERY ANSWER', title: 'Mistake Detective', intro: 'Review the answers you missed, understand what may have misled you, and practice the exact idea again.',
    chooseCourse: 'Course', chooseAttempt: 'Completed quiz attempt', loading: 'Loading your saved quiz analysis…', loadError: 'We could not load this analysis. Please try again.', retry: 'Try again',
    noAttemptsTitle: 'No completed quiz yet', noAttemptsBody: 'Complete a quiz first. Your incorrect answers will then appear here for review.', openCourses: 'Open my courses',
    score: 'Quiz score', correct: 'correct', mistakes: 'mistakes to review', diagnosed: 'with a saved diagnosis', noWrongTitle: 'No mistakes in this attempt', noWrongBody: 'Every answer in this attempt was correct. Choose another attempt to review its mistakes.',
    question: 'Question', yourAnswer: 'Your answer', correctAnswer: 'Correct answer', why: 'Why this is correct', source: 'Course source',
    misconception: 'Possible misconception', diagnosisMissing: 'No diagnosis saved yet', diagnosisMissingBody: 'The explanation and source below come from your saved quiz. Generate a provisional hypothesis only when you want one.',
    diagnose: 'Diagnose this mistake', diagnosing: 'Diagnosing…', savedDiagnosis: 'Saved diagnosis loaded.', diagnosisReady: 'Diagnosis ready and saved.',
    recommendations: 'Targeted review', reviewSource: 'Review the source passage', practice: 'Corrective practice', practiceReady: 'Corrective practice is ready in the quiz tab.', openCourse: 'Open course quiz', attempt: 'Attempt',
    citationUnavailable: 'No source quote was stored with this question.',
  }
  const c = (key) => copy[key] || enCopy[key]
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [selectedCourseId, setSelectedCourseId] = useState(lockedCourseId || initialCourseId || '')
  const [selectedAttemptId, setSelectedAttemptId] = useState(initialAttemptId || '')
  const [diagnoses, setDiagnoses] = useState({})
  const [diagnosingIndex, setDiagnosingIndex] = useState(null)
  const [practicingIndex, setPracticingIndex] = useState(null)

  const load = async (attemptId = '', courseId = '') => {
    setLoading(true)
    setLoadError('')
    const params = new URLSearchParams()
    if (attemptId) params.set('attempt_id', attemptId)
    if (courseId) params.set('course_id', courseId)
    try {
      const response = await api(`/mistake-detective/${params.toString() ? `?${params}` : ''}`)
      setData(response)
      setDiagnoses({})
      if (response.selected_attempt) {
        setSelectedCourseId(lockedCourseId || response.selected_attempt.course_id)
        setSelectedAttemptId(response.selected_attempt.id)
      } else {
        setSelectedAttemptId('')
        if (!lockedCourseId) setSelectedCourseId(courseId || '')
      }
    } catch (error) {
      setLoadError(studentText(error.message, lang))
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load(initialAttemptId, lockedCourseId || initialCourseId) }, [initialAttemptId, initialCourseId, lockedCourseId])

  const selectedAttempt = data?.selected_attempt || null
  const courseAttempts = (data?.attempts || []).filter((attempt) => !selectedCourseId || attempt.course_id === selectedCourseId)
  const chooseCourse = (courseId) => {
    setSelectedCourseId(courseId)
    const next = (data?.attempts || []).find((attempt) => attempt.course_id === courseId && attempt.wrong_count > 0)
      || (data?.attempts || []).find((attempt) => attempt.course_id === courseId)
    if (next) load(next.id, courseId)
    else load('', courseId)
  }
  const chooseAttempt = (attemptId) => {
    setSelectedAttemptId(attemptId)
    load(attemptId, selectedCourseId)
  }
  const diagnose = async (item) => {
    if (!selectedAttempt) return
    setDiagnosingIndex(item.question_index)
    const result = await run('/mistake-diagnosis/', {
      course_id: selectedAttempt.course_id, attempt_id: selectedAttempt.id,
      question_index: item.question_index, language: lang,
    })
    if (result) {
      setDiagnoses((old) => ({ ...old, [item.question_index]: result }))
      notify?.(result.cached ? c('savedDiagnosis') : c('diagnosisReady'))
    }
    setDiagnosingIndex(null)
  }
  const practice = async (item) => {
    if (!selectedAttempt) return
    setPracticingIndex(item.question_index)
    const result = await run('/quiz/corrective/', {
      course_id: selectedAttempt.course_id, question_count: 4, difficulty: 'mixed', coverage: 'weak_points',
      details: `Corrective practice: create questions that address the same concept as this missed question, without repeating it verbatim. Missed question: ${item.question} Selected answer: ${item.selected_text} Correct answer: ${item.correct_text} Explanation: ${item.explanation}`,
    })
    if (result?.quiz_id && onCorrectiveGenerated) {
      notify?.(c('practiceReady'))
      onCorrectiveGenerated(result, selectedAttempt.course_id)
    }
    setPracticingIndex(null)
  }

  return <>
    <div className="page-heading"><div><span className="eyebrow">{c('eyebrow')}</span>{embedded ? <h2>{c('title')}</h2> : <h1>{c('title')}</h1>}<p>{c('intro')}</p></div><span className="heading-icon"><FileQuestion size={28} /></span></div>
    {loading && !data && <section className="surface inner-card" role="status" aria-live="polite"><p className="muted">{c('loading')}</p><SkeletonLines count={4} /></section>}
    {loadError && <section className="surface inner-card" role="alert"><h2>{c('loadError')}</h2><button type="button" className="button primary" onClick={() => load(selectedAttemptId, selectedCourseId)}>{c('retry')}</button></section>}
    {data && !selectedAttempt && <section className="surface inner-card empty-state"><FileQuestion size={34} /><h2>{lockedCourseId ? c('noWrongTitle') : c('noAttemptsTitle')}</h2><p>{lockedCourseId ? c('noWrongBody') : c('noAttemptsBody')}</p>
      {!lockedCourseId && onOpenCourse && <button type="button" className="button primary top-gap" onClick={() => onOpenCourse(data.courses?.[0]?.id || '', 2)}>{c('openCourses')}</button>}</section>}
    {data && selectedAttempt && <>
      <section className="surface inner-card" aria-labelledby="mistake-selectors">
        <h2 id="mistake-selectors" className="sr-only">{c('chooseCourse')} · {c('chooseAttempt')}</h2>
        <div className="mistake-selectors">
          {!lockedCourseId && <div className="field"><label htmlFor="mistake-course">{c('chooseCourse')}</label>
            <select id="mistake-course" value={selectedCourseId} onChange={(event) => chooseCourse(event.target.value)}>
              {(data.courses || []).map((course) => <option key={course.id} value={course.id}>{course.title}</option>)}
            </select></div>}
          <div className="field"><label htmlFor="mistake-attempt">{c('chooseAttempt')}</label>
            <select id="mistake-attempt" value={selectedAttemptId} onChange={(event) => chooseAttempt(event.target.value)}>
              {courseAttempts.map((attempt) => <option key={attempt.id} value={attempt.id}>
                {c('attempt')} · {attempt.completed_at ? new Date(attempt.completed_at).toLocaleDateString(lang === 'ar' ? 'ar' : lang === 'fr' ? 'fr-FR' : 'en') : ''} · {attempt.correct}/{attempt.total} · {attempt.wrong_count} {c('mistakes')}
              </option>)}
            </select></div>
        </div>
        <div className="mistake-summary" aria-label={c('score')}>
          <div><strong>{selectedAttempt.correct}/{selectedAttempt.total}</strong><span>{c('score')}</span></div>
          <div><strong>{data.wrong_count}</strong><span>{c('mistakes')}</span></div>
          <div><strong>{data.diagnosed_count}</strong><span>{c('diagnosed')}</span></div>
        </div>
        <div className="rail-bar mistake-score-bar" role="progressbar" aria-label={c('score')} aria-valuemin={0} aria-valuemax={selectedAttempt.total || 1} aria-valuenow={selectedAttempt.correct}>
          <span style={{ width: `${selectedAttempt.total ? Math.round((selectedAttempt.correct / selectedAttempt.total) * 100) : 0}%` }} />
        </div>
      </section>
      {data.wrong_items?.length ? <div className="mistake-list">{data.wrong_items.map((item) => {
        const diagnosis = diagnoses[item.question_index] || item.diagnosis
        const hypothesis = diagnosis?.hypothesis || diagnosis?.misconceptions?.[0]?.detail || diagnosis?.mistake?.[0]?.explanation || ''
        const quotes = diagnosis?.supporting_quotes || diagnosis?.source_quotes || (diagnosis?.misconceptions || []).map((entry) => entry.source_quote).filter(Boolean)
        return <article className="surface inner-card mistake-card" key={item.question_index} aria-labelledby={`mistake-question-${item.question_index}`}>
          <div className="card-heading"><span className="mistake-pill">{c('question')} {item.question_index + 1}</span>
            <span className="muted">{c('attempt')} · {selectedAttempt.correct}/{selectedAttempt.total}</span></div>
          <h3 id={`mistake-question-${item.question_index}`}>{item.question}</h3>
          <dl className="mistake-answers">
            <div><dt>{c('yourAnswer')}</dt><dd className="mistake-wrong">{item.selected_text || `—`}</dd></div>
            <div><dt>{c('correctAnswer')}</dt><dd className="mistake-right">{item.correct_text || `—`}</dd></div>
          </dl>
          {item.explanation && <p><strong>{c('why')}:</strong> {item.explanation}</p>}
          <blockquote className="mistake-source"><strong>{c('source')}:</strong> “{item.source_quote || c('citationUnavailable')}”</blockquote>
          <section className="mistake-diagnosis" aria-label={c('misconception')}>
            <h4>{c('misconception')}</h4>
            {hypothesis ? <>
              <p>{hypothesis}</p>
              {quotes.map((quote, quoteIndex) => <small key={`${quoteIndex}-${quote}`}>“{quote}”</small>)}
            </> : <>
              <p className="muted">{c('diagnosisMissingBody')}</p>
              <button type="button" className="button outline small" disabled={busy || diagnosingIndex === item.question_index}
                aria-label={`${c('diagnose')} — ${c('question')} ${item.question_index + 1}`} onClick={() => diagnose(item)}>
                <Brain size={16} /> {diagnosingIndex === item.question_index ? c('diagnosing') : c('diagnose')}
              </button>
            </>}
          </section>
          <section className="mistake-recommendations" aria-label={c('recommendations')}>
            <h4>{c('recommendations')}</h4>
            {item.recommendations?.length ? <ul>{item.recommendations.map((rec, recIndex) => <li key={`${rec.title}-${recIndex}`}>
              <strong>{rec.title || c('reviewSource')}</strong>{rec.detail ? <span> — {rec.detail}</span> : null}
              {rec.source_quote ? <small>“{rec.source_quote}”</small> : null}
            </li>)}</ul> : <p className="muted">{c('diagnosisMissing')}</p>}
          </section>
          <div className="action-row top-gap">
            <button type="button" className="button primary small" disabled={busy || practicingIndex === item.question_index}
              aria-label={`${c('practice')} — ${c('question')} ${item.question_index + 1}`} onClick={() => practice(item)}>
              <Target size={16} /> {c('practice')}
            </button>
            {onOpenCourse && <button type="button" className="button outline small" onClick={() => onOpenCourse(selectedAttempt.course_id, 2)}>{c('openCourse')}</button>}
          </div>
        </article>
      })}</div> : <section className="surface inner-card empty-state"><FileQuestion size={34} /><h2>{c('noWrongTitle')}</h2><p>{c('noWrongBody')}</p></section>}
    </>}
  </>
}

function ProgressPage({ stats, results, onNavigate, onOpenCourse, onMistakes, courses = [], lang = 'en' }) {
  const safeResults = results || []
  const mistakesByCourse = []
  for (const r of safeResults) {
    const wrong = (r.questions || []).filter((q, i) => (r.answers || [])[i] !== undefined && q.correct_index !== r.answers[i]).length
    if (wrong > 0) {
      const found = mistakesByCourse.find((m) => (r.course_id && m.courseId === r.course_id) || (!r.course_id && m.title === r.course_title))
      if (found) found.count += wrong
      else mistakesByCourse.push({ title: r.course_title || 'Course', courseId: r.course_id || '', latestAttemptId: r.id || '', count: wrong })
    }
  }
  mistakesByCourse.sort((a, b) => b.count - a.count)
  const tr = (en, fr, ar) => lang === 'ar' ? ar : lang === 'fr' ? fr : en
  const perfByCourse = []
  for (const r of safeResults) {
    const found = perfByCourse.find((m) => m.title === r.course_title)
    if (found) { found.correct += r.correct || 0; found.total += r.total || 0 }
    else perfByCourse.push({ title: r.course_title || 'Course', correct: r.correct || 0, total: r.total || 0 })
  }
  const activity = []
  for (let i = 6; i >= 0; i--) {
    const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - i)
    const count = safeResults.filter((r) => { const c = new Date(r.completed_at); return c.getFullYear() === d.getFullYear() && c.getMonth() === d.getMonth() && c.getDate() === d.getDate() }).length
    activity.push({ label: d.toLocaleDateString(undefined, { weekday: 'narrow' }), count })
  }
  const activityMax = Math.max(1, ...activity.map((a) => a.count))
  return <><div className="page-heading"><div><span className="eyebrow">EVERY STEP COUNTS</span><h1>Your progress</h1>
    <p>See how far you've come. All points come from real learning activity.</p></div><span className="heading-icon"><Trophy size={28} /></span></div>
    <div className="stats-grid">
      <StatCard icon={Sparkles} label="Total XP" value={stats.xp} detail={`Level ${stats.level}`} tone="violet" />
      <StatCard icon={Flame} label="Learning streak" value={`${stats.streak} days`} detail="Based on days studied" tone="orange" />
      <StatCard icon={FileQuestion} label="Quizzes completed" value={stats.quizzes_completed} detail={`${stats.correct_answers}/${stats.total_answers} answers correct`} tone="blue" />
      <StatCard icon={Target} label="Accuracy" value={`${stats.accuracy}%`} detail="Across all quizzes" tone="green" />
    </div>
    <section className="inner-card surface top-gap"><div className="card-heading"><div><span className="eyebrow">LEVEL UP</span><h3>Level {stats.level}</h3></div><span className="level-pill">{stats.xp % 100}/100 XP</span></div>
      <div className="progress-track" role="progressbar" aria-label="Progress to next level" aria-valuenow={stats.xp % 100} aria-valuemin={0} aria-valuemax={100}>
        <div style={{ width: `${stats.xp % 100}%` }} /></div><p className="muted">{stats.next_level_xp} XP until level {stats.level + 1}</p></section>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">SUBJECT PERFORMANCE</span><h3>{tr('Your average score by course', 'Votre moyenne par cours', 'متوسط درجاتك حسب المقرر')}</h3></div><Target size={21} className="muted" /></div>
        {perfByCourse.length ? <div className="perf-list">{perfByCourse.map((p) => { const pct = p.total ? Math.round((p.correct / p.total) * 100) : 0; return <div key={p.title} className="perf-row">
          <span className="perf-icon"><BookOpen size={17} /></span>
          <span className="perf-main"><span className="perf-head"><strong>{p.title}</strong><span>{pct}%</span></span>
          <span className="rail-bar" role="progressbar" aria-label={`${p.title} accuracy`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}><span style={{ width: `${pct}%` }} /></span></span></div> })}</div>
          : <p className="muted top-gap">Complete a quiz and your subject performance will appear here.</p>}</section>
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">LEARNING ACTIVITY</span><h3>{tr('Quizzes completed — last 7 days', 'Quiz terminés — 7 derniers jours', 'اختبارات منجزة — آخر 7 أيام')}</h3></div><Clock3 size={21} className="muted" /></div>
        <div className="activity-chart" role="img" aria-label={`Quiz activity in the last 7 days: ${activity.map((a) => a.count).join(', ')}`}>
          {activity.map((a, i) => <div key={i} className="activity-col"><span className="activity-bar" style={{ height: `${a.count ? Math.max(12, Math.round((a.count / activityMax) * 100)) : 4}%` }} /><small>{a.label}</small><strong>{a.count}</strong></div>)}
        </div></section>
    </div>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">MISTAKE PATTERNS</span><h3>{tr('Most common areas to improve', 'Points à améliorer', 'أهم نقاط للتحسين')}</h3></div><FileQuestion size={21} className="muted" /></div>
        {mistakesByCourse.length ? <div className="history-list">{mistakesByCourse.slice(0, 5).map((m) => <div key={m.courseId || m.title}>
          <span><strong>{m.title}</strong><small>{tr('Incorrect answers recorded', 'Réponses incorrectes enregistrées', 'إجابات خاطئة مسجلة')}</small></span><span className="mistake-pill">{m.count} {m.count === 1 ? tr('mistake', 'erreur', 'خطأ') : tr('mistakes', 'erreurs', 'أخطاء')}</span>
          <button type="button" className="button outline small" onClick={() => onMistakes ? onMistakes(m.courseId, m.latestAttemptId) : onNavigate?.('mistakes')}>{tr('Review', 'Revoir', 'مراجعة')}</button></div>)}</div>
          : <p className="muted top-gap">{tr('No mistakes recorded yet. Complete a quiz and your patterns will appear here.', 'Aucune erreur enregistrée pour le moment. Terminez un quiz et vos tendances apparaîtront ici.', 'لا أخطاء مسجلة بعد. أكمل اختباراً وستظهر أنماطك هنا.')}</p>}
        <button className="link-arrow lower-link" onClick={() => onMistakes ? onMistakes(mistakesByCourse[0]?.courseId || '', mistakesByCourse[0]?.latestAttemptId || '') : onNavigate?.('mistakes')}>{tr('Review mistakes in a course', 'Revoir les erreurs d’un cours', 'راجع أخطاء مقرر')} <ArrowRight size={15} /></button></section>
      <section className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">KNOWLEDGE DNA</span><h3>{tr('Your understanding', 'Votre compréhension', 'فهمك')}</h3></div><Brain size={21} className="muted" /></div>
        <p className="muted">Open Knowledge DNA inside a course to map its concepts, prerequisites, and evidence-based mastery. Mastery is never guessed — it comes from your graded answers.</p>
        <button className="button outline small" onClick={() => {
          const dnaCourse = courses.find((course) => course.id === mistakesByCourse[0]?.courseId) || courses[0]
          if (dnaCourse && onOpenCourse) onOpenCourse(dnaCourse.id, 4)
          else onNavigate?.('courses')
        }}><Brain size={16} /> {tr('Open Knowledge DNA', 'Ouvrir la carte des connaissances', 'افتح خريطة المعرفة')}</button></section>
    </div>
    <div className="dashboard-columns top-gap">
      <section className="inner-card surface"><span className="eyebrow">EARNED, NOT GIVEN</span><h3>Achievement badges</h3>
        {stats.badges?.length ? <div className="badge-list">{stats.badges.map((badge) => <div key={badge.id} className="badge-row">
          <span className="badge-icon"><Award size={20} /></span><span><strong>{badge.label}</strong><small>{badge.description}</small></span></div>)}</div>
          : <p className="muted top-gap">Analyze a course or complete a quiz to start collecting badges.</p>}</section>
      <section className="inner-card surface"><span className="eyebrow">KEEP BUILDING</span><h3>Quiz history</h3>
        {safeResults.length ? <div className="history-list">{safeResults.map((result) => <div key={result.id}>
          <span><strong>{result.course_title}</strong><small>{new Date(result.completed_at).toLocaleDateString()}</small></span>
          <strong>{result.correct}/{result.total}</strong></div>)}</div> : <p className="muted top-gap">Your completed quizzes will appear here.</p>}</section>
    </div>
  </>
}

function PlanPage({ courses, profile, results, run, busy, initialMode = 'regular' }) {
  const [selected, setSelected] = useState(courses[0]?.id || '')
  const [plan, setPlan] = useState(null)
  const [weaknesses, setWeaknesses] = useState(null)
  const [recommendations, setRecommendations] = useState(null)
  const [mode, setMode] = useState(initialMode === 'exam_rescue' ? 'exam_rescue' : 'regular')
  const [examAt, setExamAt] = useState('')
  const [timezone, setTimezone] = useState('UTC')
  const [availableMinutes, setAvailableMinutes] = useState(profile.study_minutes || 60)
  const [examPlan, setExamPlan] = useState(null)
  const [doneTasks, setDoneTasks] = useState([])
  const study = async (path, setter) => {
    const history = results.filter((r) => courses.find((c) => c.id === selected)?.quizzes.some((q) => q.id === r.quiz_id))
    const details = `Student goal: ${profile.goals}. Available study time: ${profile.study_minutes} minutes/day. Quiz results: ${
      JSON.stringify(history.map((r) => ({ correct: r.correct, total: r.total, wrong_questions: r.questions.filter(
        (question, index) => question.correct_index !== r.answers[index]).map((q) => q.question),
      }))).slice(0, 2500) || 'None yet'}.`
    const data = await run(path, { course_id: selected, details })
    if (data) setter(data.items)
  }
  const createExamRescue = async () => {
    const history = results.filter((r) => courses.find((c) => c.id === selected)?.quizzes.some((q) => q.id === r.quiz_id))
    const evidence = history.length ? JSON.stringify(history.slice(-3).map((r) => ({ correct: r.correct, total: r.total, wrong_questions: (r.questions || []).filter((q, i) => q.correct_index !== (r.answers || [])[i]).map((q) => q.question) }))).slice(0, 1800) : 'No quiz results yet'
    const data = await run('/exam-rescue/', { course_id: selected, details: `Exam date: ${examAt}. Time zone: ${timezone}. Available minutes: ${availableMinutes}. Goal: ${profile.goals || ''}. Recent quiz evidence (prioritize these weak concepts first): ${evidence}` })
    if (data) { setExamPlan(data); setDoneTasks([]) }
  }
  return <><div className="page-heading"><div><span className="eyebrow">MADE FOR YOUR JOURNEY</span><h1>Your study plan</h1>
    <p>A little more direction, a lot more confidence.</p></div><span className="heading-icon"><Target size={28} /></span></div>
    <div className="inner-card surface"><div className="card-heading"><div><span className="eyebrow">PERSONALIZED TO YOU</span><h3>Build your next steps</h3></div></div>
      <div className="segmented top-gap" aria-label="Plan mode">
        <button type="button" className={mode === 'regular' ? 'selected' : ''} onClick={() => setMode('regular')}>Regular Study Plan</button>
        <button type="button" className={mode === 'exam_rescue' ? 'selected' : ''} onClick={() => setMode('exam_rescue')}>Exam Rescue</button>
      </div>
      <p className="muted">Based on your course, goals and quiz results — not generic advice.</p>
      <label htmlFor="plan-course">Choose a course</label>
      <select id="plan-course" value={selected} onChange={(e) => { setSelected(e.target.value); setPlan(null); setWeaknesses(null); setRecommendations(null) }}>
        {courses.map((course) => <option key={course.id} value={course.id}>{course.title}</option>)}</select>
      {courses.length ? <div className="action-row">
        <button className="button primary" onClick={() => study('/study-plan/', setPlan)}><Target size={17} /> Create study plan</button>
        <button className="button outline" onClick={() => study('/weaknesses/', setWeaknesses)}>Analyze weaknesses</button>
        <button className="button outline" onClick={() => study('/recommendations/', setRecommendations)}>Get recommendations</button>
      </div> : <p className="muted top-gap">Add a course to start planning your learning.</p>}
      {mode === 'exam_rescue' && courses.length > 0 && <div className="top-gap stack">
        <label htmlFor="exam-at">Exam date and time</label>
        <input id="exam-at" type="datetime-local" value={examAt} onChange={(e) => setExamAt(e.target.value)} />
        <label htmlFor="exam-timezone">Time zone</label>
        <select id="exam-timezone" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
          <option value="UTC">UTC</option><option value="en">English locale</option><option value="fr">French locale</option><option value="ar">Arabic locale</option>
        </select>
        <label htmlFor="exam-minutes">Available study time (minutes)</label>
        <input id="exam-minutes" type="number" min="15" max="1440" value={availableMinutes} onChange={(e) => setAvailableMinutes(Number(e.target.value))} />
        <button className="button primary" type="button" onClick={createExamRescue} disabled={busy || !examAt}><Target size={17} /> Create Exam Rescue plan</button>
      </div>}
    </div>
    {[['Your plan', plan], ['Areas to revisit', weaknesses], ['Recommended next steps', recommendations]].map(([heading, items]) =>
      items && <section key={heading} className="inner-card surface top-gap"><span className="eyebrow">GROUNDED IN YOUR COURSE</span><h3>{heading}</h3>
        <div className="plan-list">{items.map((item, index) => <article key={index}><span>{String(index + 1).padStart(2, '0')}</span>
          <div><h4>{item.title}</h4><p>{item.detail}</p><small>Source: “{item.source_quote}”</small></div></article>)}</div></section>)}
    {examPlan && <section className="inner-card surface top-gap"><span className="eyebrow">EXAM RESCUE</span><h3>Exam Rescue plan</h3>
      <p className="muted">Exam: {examPlan.exam_at || examAt} · Time zone: {examPlan.timezone || timezone} · Available: {examPlan.available_minutes || availableMinutes} min</p>
      <p className="muted">{doneTasks.length} of {(examPlan.tasks || examPlan.plan || []).length} tasks completed. After new quiz results, create the plan again to adapt it to your latest evidence.</p>
      <div className="rail-bar" role="progressbar" aria-label="Exam Rescue progress" aria-valuemin={0} aria-valuemax={(examPlan.tasks || examPlan.plan || []).length || 1} aria-valuenow={doneTasks.length}><span style={{ width: `${(examPlan.tasks || examPlan.plan || []).length ? Math.round((doneTasks.length / (examPlan.tasks || examPlan.plan || []).length) * 100) : 0}%` }} /></div>
      <div className="plan-list">{(examPlan.tasks || examPlan.plan || []).map((item, index) => <article key={index} className={doneTasks.includes(index) ? 'task-done' : ''}><span>{String(index + 1).padStart(2, '0')}</span>
        <div><h4>{item.title || item.task_type || 'Task'}</h4><p>{item.detail || `Type: ${item.task_type || 'review'} · ${item.duration_minutes || 0} minutes`}</p>{item.source_quote && <small>Source: “{item.source_quote}”</small>}</div>
        <label className="exam-task-check"><input type="checkbox" checked={doneTasks.includes(index)} onChange={(e) => setDoneTasks((old) => e.target.checked ? [...old, index] : old.filter((i) => i !== index))} /> Done</label></article>)}</div></section>}
  </>
}

function ExportPage({ courses, exportPdf, busy, user, notify, focusOffline = false }) {
  const [selected, setSelected] = useState(courses[0]?.id || '')
  const [offlineStatus, setOfflineStatus] = useState('')
  const [passphrase, setPassphrase] = useState('')
  const [unlocked, setUnlocked] = useState(false)
  const accountKey = `studypilot.offline.${user?.username || 'anon'}`
  const reports = [
    { type: 'summary', name: 'Course summary', description: 'A clear overview and key concepts.', icon: FileText, course: true },
    { type: 'notes', name: 'Revision notes', description: 'Your take-anywhere study companion.', icon: BookOpen, course: true },
    { type: 'quiz', name: 'Generated quizzes', description: 'Questions, answers and explanations.', icon: FileQuestion, course: true },
    { type: 'results', name: 'Quiz results', description: 'Your quiz history and answer breakdown.', icon: Target },
    { type: 'analytics', name: 'Learning analytics', description: 'Progress, XP, streaks and badges.', icon: Trophy },
  ]
  const ensureUnlocked = async () => {
    if (!passphrase || passphrase.length < 8) throw new Error('Enter a passphrase (8+ chars) to protect offline data.')
    const configured = await hasEncryptedPack(accountKey)
    if (configured) await unlockPack(accountKey, passphrase)
    else await setupPackEncryption(accountKey, passphrase)
    setUnlocked(true)
  }
  const saveOfflinePack = async () => {
    const course = courses.find((c) => c.id === selected)
    if (!course) return
    let serverPack = null
    try {
      serverPack = await api('/offline-study-pack/', { method: 'POST', body: { course_id: course.id, details: 'Save offline study pack for selected course materials.' } })
    } catch (e) {
      serverPack = { local_only: true, error: e.message }
    }
    // Save minimal metadata for UI/listing (no private content).
    const metadata = { courses: { [course.id]: { id: course.id, title: course.title, saved_at: new Date().toISOString() } }, pack_id: serverPack?.pack_id || null, saved_at: new Date().toISOString() }
    localStorage.setItem(accountKey, JSON.stringify(metadata))
    // Save encrypted private content only when unlocked.
    let encryptedSaved = false
    try {
      if (!unlocked) {
        // try setup/unlock only if passphrase was provided; otherwise keep metadata-only save
        if (passphrase && passphrase.length >= 8) await ensureUnlocked()
      }
      if (unlocked || (passphrase && passphrase.length >= 8)) {
        const fullPack = { accountKey, pack_id: serverPack?.pack_id || null, course: { id: course.id, title: course.title, analysis: course.analysis, quizzes: course.quizzes || [] }, serverPack, saved_at: new Date().toISOString() }
        await saveOfflinePackDb(accountKey, { ...fullPack, key: accountKey })
        encryptedSaved = true
      }
    } catch (e) {
      setOfflineStatus(`Offline pack saved for "${course.title}" (metadata). Encrypted private content not saved: ${e.message}`)
      notify?.('Offline study pack saved (metadata only).')
      return
    }
    setOfflineStatus(`Offline pack saved for "${course.title}". ${encryptedSaved ? 'Private content encrypted on this device.' : 'Set a passphrase to encrypt private content.'} ${serverPack?.pack_id ? 'Server pack registered for sync.' : 'Connect to register for sync.'}`)
    notify?.('Offline study pack saved on this device.')
  }
  const clearOfflinePack = async () => {
    try {
      const pending = await countPendingAttempts(accountKey)
      if (pending > 0) {
        const ok = window.confirm(`You have ${pending} pending offline attempt(s) not synced. Removing the offline pack will delete them. Cancel to keep them.`)
        if (!ok) return
      }
    } catch {}
    localStorage.removeItem(accountKey)
    try { await clearAccountOfflineData(accountKey) } catch {}
    lockPack(accountKey); setUnlocked(false); setOfflinePackData(null)
    setOfflineStatus('Offline study pack removed from this device.')
    notify?.('Offline study pack removed.')
  }
  const [offlinePackData, setOfflinePackData] = useState(null)
  const [offlineQuiz, setOfflineQuiz] = useState(null)
  const [offlineAnswers, setOfflineAnswers] = useState({})
  const [pendingCount, setPendingCount] = useState(0)
  const [storageInfo, setStorageInfo] = useState('')
  const offlineHeadingRef = useRef(null)
  useEffect(() => { navigator.storage?.estimate?.().then((e) => { if (e?.usage != null) setStorageInfo(`≈${(e.usage / 1048576).toFixed(1)} MB ${uiText(user?.language || 'en').savedOnDevice}.`) }).catch(() => {}) }, [])
  useEffect(() => {
    if (focusOffline) offlineHeadingRef.current?.scrollIntoView?.({ behavior: 'smooth', block: 'start' })
  }, [focusOffline])
  const refreshPendingCount = async () => { try { setPendingCount(await countPendingAttempts(accountKey)) } catch { setPendingCount(0) } }
  const loadOfflinePack = async () => {
    try {
      if (!unlocked) await ensureUnlocked()
      const pack = await getOfflinePackDb(accountKey)
      if (!pack || pack.locked) { setOfflineStatus(pack?.legacy ? 'Legacy unencrypted pack found. Remove it and save a new encrypted pack.' : 'Offline pack is locked.'); return }
      setOfflinePackData(pack)
      await refreshPendingCount()
      setOfflineStatus('Offline pack loaded.')
    } catch (e) {
      setOfflineStatus(e.message || 'Could not load offline pack.')
    }
  }
  const saveOfflineAttempt = async () => {
    if (!offlineQuiz) return
    const ordered = offlineQuiz.questions.map((_, i) => offlineAnswers[i])
    if (ordered.some((a) => a === undefined)) { setOfflineStatus('Answer all questions before saving.'); return }
    try {
      const clientAttemptId = crypto?.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`
      let payloadHash = ''
      try {
        const msg = new TextEncoder().encode(JSON.stringify({answers: ordered, quiz_id: offlineQuiz.id}))
        const buf = await crypto.subtle.digest('SHA-256', msg)
        payloadHash = Array.from(new Uint8Array(buf)).map(b=>b.toString(16).padStart(2,'0')).join('')
      } catch {}
      await queueAttempt(accountKey, { client_attempt_id: clientAttemptId, quiz_id: offlineQuiz.id, answers: ordered, payload_hash: payloadHash })
      setOfflineQuiz(null); setOfflineAnswers({})
      await refreshPendingCount()
      setOfflineStatus('Offline attempt saved (encrypted). It will sync when you reconnect.')
      notify?.('Offline attempt saved.')
    } catch (e) {
      setOfflineStatus(e.message || 'Could not save offline attempt.')
    }
  }
  return <><div className="course-band"><div className="page-heading course-band-head"><div><span className="eyebrow">YOUR WORK, YOUR WAY</span><h1>Export center</h1>
    <p>Beautifully formatted PDF reports, ready to download and keep.</p></div><span className="heading-icon"><Download size={28} /></span></div></div>
    <div className="surface inner-card"><label htmlFor="export-course">Choose a course for course-based reports</label>
      <select id="export-course" value={selected} onChange={(e) => setSelected(e.target.value)}>
        {courses.length ? courses.map((course) => <option key={course.id} value={course.id}>{course.title}</option>)
          : <option value="">No courses yet</option>}</select></div>
    <div className="export-grid">{reports.map(({ type, name, description, icon: Icon, course }) =>
      <article className="export-card" key={type}><span className="export-icon"><Icon size={23} /></span>
        <div><h3>{name}</h3><p>{description}</p></div><button className="button outline small" disabled={course && !selected} onClick={() => exportPdf(type, course ? selected : undefined)}>
          <Download size={16} /> Download PDF</button></article>)}</div>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">OFFLINE STUDY PACK</span><h3 ref={offlineHeadingRef} tabIndex={-1}>Available offline</h3></div></div>
      {storageInfo && <p className="muted">Local storage: {storageInfo}</p>}
      <p className="muted">Save selected course materials on this device for offline review. Private materials are encrypted in IndexedDB with a passphrase (AES-GCM). Quizzes and AI features require reconnection for server grading/generation.</p>
      <label className="field">Offline passphrase
        <input type="password" value={passphrase} onChange={(e) => setPassphrase(e.target.value)} placeholder="Enter passphrase (8+ characters)" autoComplete="new-password" />
      </label>
      <div className="action-row">
        <button className="button outline" type="button" onClick={async () => { try { await ensureUnlocked(); setOfflineStatus('Offline pack unlocked for this session.'); } catch (e) { setOfflineStatus(e.message) } }}>Unlock / Set passphrase</button>
        <button className="button primary" type="button" onClick={saveOfflinePack} disabled={!selected}><Download size={16} /> Save offline pack</button>
        <button className="button outline" type="button" onClick={loadOfflinePack}>View offline pack</button>
        <button className="button outline" type="button" onClick={clearOfflinePack}>Remove offline pack</button>
        <button className="button outline" type="button" onClick={() => { lockPack(accountKey); setUnlocked(false); setOfflinePackData(null); setOfflineStatus('Offline pack locked.'); }}>Lock</button>
      </div>
      {offlineStatus && <p className="muted top-gap" role="status">{studentText(offlineStatus, user?.language || 'en')}</p>}
      {offlinePackData?.course && <div className="inner-card top-gap">
        <h4>Downloaded: {offlinePackData.course.title}</h4>
        <p className="muted">Saved: {offlinePackData.saved_at ? new Date(offlinePackData.saved_at).toLocaleString() : 'Unknown'} · Pending attempts: {pendingCount}</p>
        {offlinePackData.course.analysis?.summary && <p><strong>Summary:</strong> {offlinePackData.course.analysis.summary}</p>}
        {offlinePackData.course.analysis?.revision_notes?.length > 0 && <div><strong>Revision notes</strong><ul>{offlinePackData.course.analysis.revision_notes.map((n,i)=><li key={i}><strong>{n.title}:</strong> {n.detail}</li>)}</ul></div>}
        {offlinePackData.course.analysis?.key_definitions?.length > 0 && <div><strong>Key definitions</strong><ul>{offlinePackData.course.analysis.key_definitions.map((d,i)=><li key={i}><strong>{d.term}:</strong> {d.definition}</li>)}</ul></div>}
        {offlinePackData.course.analysis?.concepts?.length > 0 && <div><strong>Knowledge DNA concepts</strong><ul>{offlinePackData.course.analysis.concepts.map((c,i)=><li key={i}><strong>{c.title}:</strong> {c.detail}</li>)}</ul></div>}
        {offlinePackData.course.quizzes?.length > 0 && <div className="top-gap">
          <strong>Offline quizzes</strong>
          <div className="action-row">{offlinePackData.course.quizzes.map((q, idx) => <button key={q.id || idx} type="button" className="button outline small" onClick={() => { setOfflineQuiz(q); setOfflineAnswers({}); }}>Practice quiz {idx + 1}</button>)}</div>
        </div>}
        {offlineQuiz && <div className="inner-card top-gap">
          <h4>Offline practice (will sync for server grading)</h4>
          {offlineQuiz.questions?.map((q, i) => <fieldset key={i} className="question"><legend>{q.question}</legend>
            <div className="options">{(q.options || []).map((opt, oi) => <label key={oi} className={`option ${offlineAnswers[i] === oi ? 'chosen' : ''}`}>
              <input type="radio" name={`offline-q-${i}`} checked={offlineAnswers[i] === oi} onChange={() => setOfflineAnswers((a) => ({ ...a, [i]: oi }))} />
              <span className="option-letter">{String.fromCharCode(65 + oi)}</span>{opt}</label>)}</div>
          </fieldset>)}
          <div className="action-row">
            <button type="button" className="button primary" onClick={saveOfflineAttempt}>Save offline answers</button>
            <button type="button" className="button outline" onClick={() => { setOfflineQuiz(null); setOfflineAnswers({}); }}>Cancel</button>
          </div>
          <p className="muted">Answers are saved encrypted on this device. Correct answers and XP are confirmed only after reconnection and server grading.</p>
        </div>}
      </div>}
    </section>
    <p className="export-note"><Check size={16} /> All reports are generated from your own saved learning activity.</p>
  </>
}

function PreferencesPage({ profile, save, busy }) {
  const [goals, setGoals] = useState(profile.goals)
  const [language, setLanguage] = useState(profile.language)
  const [chosen, setChosen] = useState(profile.subjects)
  const [minutes, setMinutes] = useState(profile.study_minutes)
  const toggle = (subject) => setChosen((current) => current.includes(subject)
    ? current.filter((item) => item !== subject) : [...current, subject])
  const offlineKey = `studypilot.offline.${profile?.username || 'anon'}`
  const [offlineInfo, setOfflineInfo] = useState(() => {
    try { return localStorage.getItem(offlineKey) ? 'Offline pack is stored on this device for this account.' : 'No offline pack stored on this device.' } catch { return 'Offline storage unavailable.' }
  })
  const langName = language === 'fr' ? 'Français' : language === 'ar' ? 'العربية' : 'English'
  return <><div className="page-heading"><div><span className="eyebrow">LEARNING YOUR WAY</span><h1>Your preferences</h1>
    <p>Update your goals and routine whenever your plans change.</p></div><span className="heading-icon"><Settings2 size={28} /></span></div>
    <section className="surface inner-card profile-strip">
      <span className="avatar profile-avatar" aria-hidden="true">{(profile.username || 'S').slice(0, 1).toUpperCase()}</span>
      <div><strong>{profile.username}</strong><small>Interface language: {langName} · {profile.study_minutes || minutes} min/day</small></div>
    </section>
    <form className="preference-form" onSubmit={(event) => {
      event.preventDefault(); save({ goals, language, subjects: chosen, study_minutes: minutes })
    }}>
      <div className="settings-grid">
        <section className="surface inner-card">
          <div className="card-heading"><div><span className="eyebrow">GENERAL</span><h3>Goals & routine</h3></div></div>
          <label htmlFor="preference-goals">Learning goals</label><textarea id="preference-goals" required maxLength={500}
            rows={3} value={goals} onChange={(event) => setGoals(event.target.value)} />
          <label htmlFor="preference-minutes">Daily study time</label>
          <select id="preference-minutes" value={minutes} onChange={(event) => setMinutes(Number(event.target.value))}>
            {[15, 30, 45, 60, 90, 120, 180].map((value) => <option key={value} value={value}>{value} minutes</option>)}
          </select>
        </section>
        <section className="surface inner-card">
          <div className="card-heading"><div><span className="eyebrow">LANGUAGE</span><h3>Language / Langue / اللغة</h3></div></div>
          <label htmlFor="preference-language">Preferred language for AI responses</label>
          <select id="preference-language" value={language} onChange={(event) => setLanguage(event.target.value)}>
            <option value="en">English</option><option value="fr">Français</option><option value="ar">العربية</option>
          </select>
          <fieldset className="subject-grid"><legend>Subjects of interest</legend>
            {subjects.map((subject) => <label key={subject} className={`subject-choice ${chosen.includes(subject) ? 'selected' : ''}`}>
              <input type="checkbox" checked={chosen.includes(subject)} onChange={() => toggle(subject)} />{subject}</label>)}</fieldset>
        </section>
      </div>
      <button className="button primary" type="submit">Save preferences <Check size={17} /></button>
    </form>
    <section className="surface inner-card top-gap">
      <div className="card-heading"><div><span className="eyebrow">OFFLINE STORAGE</span><h3>Offline study pack</h3></div></div>
      <p className="muted">Offline packs are stored locally in this browser and scoped to the signed-in account name. Remove them on shared devices. AI generation/grading requires connection.</p>
      <p className="muted" role="status">{offlineInfo}</p>
      <button className="button outline" type="button" onClick={() => { localStorage.removeItem(offlineKey); setOfflineInfo('Offline pack removed from this device.') }}>Remove offline pack</button>
    </section></>
}

export default function App() {
  const [user, setUser] = useState(undefined)
  const [status, setStatus] = useState(null)
  const [view, setView] = useState('dashboard')
  const [selectedCourse, setSelectedCourse] = useState(null)
  const [selectedCourseTab, setSelectedCourseTab] = useState(0)
  const [mistakeIntent, setMistakeIntent] = useState({ courseId: '', attemptId: '' })
  const [courseToolOptions, setCourseToolOptions] = useState({ tutorMode: 'tutor', generatedQuiz: null })
  const [planModeIntent, setPlanModeIntent] = useState('regular')
  const [exportOfflineFocus, setExportOfflineFocus] = useState(false)
  const [focusCourseTitle, setFocusCourseTitle] = useState(false)
  const [courses, setCourses] = useState([])
  const [dashboard, setDashboard] = useState(null)
  const [results, setResults] = useState([])
  const [conversations, setConversations] = useState([])
  const [query, setQuery] = useState('')
  const [searchResults, setSearchResults] = useState(null)
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')
  const [menuOpen, setMenuOpen] = useState(false)
  const [isMobile, setIsMobile] = useState(false)
  useEffect(() => {
    const mq = window.matchMedia?.('(max-width: 690px)')
    if (!mq) return undefined
    const update = () => setIsMobile(mq.matches)
    update()
    mq.addEventListener?.('change', update)
    return () => mq.removeEventListener?.('change', update)
  }, [])
  const currentStatus = courses.find((course) => course.id === selectedCourse)?.status
  const lang = user?.language || 'en'
  const t = words[lang] || words.en

  const refresh = async () => {
    const [courseData, dashData, resultData, messageData] = await Promise.all([
      api('/courses/'), api('/dashboard/'), api('/quiz/results/'), api('/conversations/'),
    ])
    setCourses(courseData.courses)
    setDashboard(dashData)
    setResults(resultData.results)
    setConversations(messageData.conversations)
  }
  useEffect(() => {
    api('/auth/csrf/').then(() => api('/auth/me/')).then((current) => {
      setUser(current)
      if (current.onboarded) refresh().catch((error) => setNotice(error.message))
    }).catch(() => setUser(null))
    api('/status/').then(setStatus).catch(() => {})
  }, [])
  useEffect(() => {
    const onKey = (event) => {
      if (event.key === '/' && user?.onboarded && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement?.tagName)) {
        event.preventDefault(); setView('search'); setSelectedCourse(null); setTimeout(() => document.getElementById('global-search')?.focus(), 0)
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [user])
  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
  }, [lang])

  // Service worker: production only. In dev, an old worker once served stale
  // modules from cache forever (dev URLs are unhashed), so dev actively
  // unregisters any old worker and drops its caches to always run current source.
  useEffect(() => {
    if (!('serviceWorker' in navigator)) return
    if (import.meta.env.PROD) {
      navigator.serviceWorker.register('/service-worker.js')
        .then((registration) => { registration.update().catch(() => {}) })
        .catch(() => {})
    } else {
      navigator.serviceWorker.getRegistrations()
        .then((registrations) => registrations.forEach((r) => r.unregister()))
        .catch(() => {})
      if ('caches' in window) {
        caches.keys()
          .then((keys) => keys.filter((k) => k.startsWith('studypilot-shell')).forEach((k) => caches.delete(k)))
          .catch(() => {})
      }
    }
  }, [])

  const syncOfflineAttempts = async () => {
    if (!user || !navigator.onLine) return
    const accountKey = `studypilot.offline.${user.username}`
    try {
      const pendingCountRaw = await countPendingAttempts(accountKey)
      const pending = await listPendingAttempts(accountKey)
      if (!pending.length) {
        if (pendingCountRaw > 0) setNotice('Pending offline attempts are encrypted. Unlock your offline pack to sync them.')
        return
      }
      const stored = await getOfflinePackDb(accountKey)
      const packId = stored?.pack_id || JSON.parse(localStorage.getItem(accountKey) || '{}').pack_id
      if (!packId) { setNotice('Offline attempts are waiting, but no server pack is registered. Reconnect and save the offline pack.'); return }
      const payload = { attempts: pending.map((a) => ({ pack_id: packId, client_attempt_id: a.client_attempt_id, quiz_id: a.quiz_id, answers: a.answers, payload_hash: a.payload_hash })) }
      const data = await api('/offline/sync/', { method: 'POST', body: payload })
      const failed = []
      for (const r of (data.results || [])) {
        if (!r.client_attempt_id) continue
        if (r.status === 'synced' || r.status === 'duplicate') await markAttemptSynced(r.client_attempt_id, r.status)
        else failed.push(r)
      }
      if ((data.results || []).some((r) => r.status === 'synced')) { setNotice('Offline quiz attempts synced. Server-graded results updated.'); await refresh() }
      else if (failed.length) setNotice(failed[0].message || 'Offline sync needs attention. Your answers are still saved on this device.')
    } catch {}
  }
  useEffect(() => {
    if (!user) return
    syncOfflineAttempts()
    window.addEventListener('online', syncOfflineAttempts)
    return () => window.removeEventListener('online', syncOfflineAttempts)
  }, [user])
  useEffect(() => {
    if (!selectedCourse || !['queued', 'processing'].includes(currentStatus)) return
    let active = true
    let timer
    const poll = async () => {
      try {
        const data = await api(`/courses/${selectedCourse}/status/`)
        if (!active) return
        setCourses((previous) => previous.map((course) => course.id === selectedCourse
          ? { ...course, status: data.status, progress: data.progress, total: data.total, message: data.message } : course))
        if (data.status === 'ready') {
          await refresh()
          if (active) setNotice('Your entire course is ready. You earned 20 XP!')
        } else if (data.status === 'failed') {
          setNotice(data.message || 'Analysis paused. You can retry without losing your progress.')
        } else {
          timer = setTimeout(poll, data.retry_after > 10 ? Math.min(data.retry_after * 1000, 30000) : 3000)
        }
      } catch (error) {
        if (active) timer = setTimeout(poll, 5000)
      }
    }
    poll()
    return () => { active = false; clearTimeout(timer) }
  }, [selectedCourse, currentStatus])
  const task = async (callback) => {
    setNotice(''); setBusy(true)
    try { return await callback() } catch (error) { setNotice(error.message); return null }
    finally { setBusy(false) }
  }
  const navigate = (target, options = {}) => {
    setPlanModeIntent(options.planMode || 'regular')
    setExportOfflineFocus(!!options.offlineFocus)
    setView(target); setSelectedCourse(null); setFocusCourseTitle(!!options.focusCourseTitle); setMenuOpen(false); window.scrollTo(0, 0)
  }
  const openCourse = (id, tab = 0, options = {}) => {
    setCourseToolOptions({ tutorMode: options.tutorMode || 'tutor', generatedQuiz: options.generatedQuiz || null })
    setSelectedCourse(id); setSelectedCourseTab(tab); setView('courses'); setMenuOpen(false)
    window.scrollTo(0, 0)
  }
  const openMistakes = (courseId = '', attemptId = '') => {
    setMistakeIntent({ courseId: courseId || '', attemptId: attemptId || '' })
    setSelectedCourse(null); setView('mistakes'); setMenuOpen(false); window.scrollTo(0, 0)
  }
  const openToolCourse = (tab, options = {}) => {
    const course = courses.find((item) => !item.status || item.status === 'ready') || courses[0]
    if (course) openCourse(course.id, tab, options)
    else navigate('courses')
  }
  const openCorrectiveQuiz = async (data, courseId) => {
    await refresh().catch(() => {})
    openCourse(courseId, 2, { generatedQuiz: data })
  }
  const run = (path, data) => task(() => api(path, { method: 'POST', body: data }))
  const exportPdf = (type, id) => task(() => downloadReport(type, id))
  const performSearch = (term) => task(async () => {
    const data = await api(`/search/?q=${encodeURIComponent(term)}`)
    setSearchResults(data.results)
  })
  const auth = (path, credentials) => task(async () => {
    const data = await api(path, { method: 'POST', body: credentials })
    setUser(data)
    if (data.onboarded) await refresh()
  })
  const saveOnboarding = (data) => task(async () => {
    const current = await api('/onboarding/', { method: 'POST', body: data })
    setUser(current); await refresh(); setView('dashboard')
  })
  const savePreferences = (data) => task(async () => {
    const current = await api('/onboarding/', { method: 'POST', body: data })
    setUser(current); await refresh(); setNotice('Your learning preferences have been saved.')
  })
  const upload = (body) => task(async () => {
    const data = await api('/courses/analyze/', { method: 'POST', body })
    await refresh(); openCourse(data.course_id)
    setNotice(data.status === 'failed'
      ? 'This course was saved, but its analysis needs a retry.'
      : data.status === 'queued' || data.status === 'processing'
        ? 'Your complete PDF is saved. Analysis will continue in the background.'
        : data.already_exists ? 'This course is already in your library.' : 'Course analyzed. You earned 20 XP!')
  })
  const retry = (id) => task(async () => {
    await api(`/courses/${id}/retry/`, { method: 'POST' })
    await refresh()
    setNotice('Picking up where we left off.')
  })
  const signout = () => task(async () => {
    const name = user?.username
    if (name) {
      try {
        const pending = await countPendingAttempts(`studypilot.offline.${name}`)
        if (pending > 0) {
          const ok = window.confirm(`You have ${pending} pending offline attempt(s) not synced. Sign out will remove local offline data from this session. Press OK to continue, or Cancel to stay signed in and sync first.`)
          if (!ok) return
        }
      } catch {}
    }
    await api('/auth/logout/', { method: 'POST' })
    if (name) {
      localStorage.removeItem(`studypilot.offline.${name}`)
      try { await clearAccountOfflineData(`studypilot.offline.${name}`) } catch {}
    }
    localStorage.removeItem('studypilot.offline.current')
    lockAllPacks()
    setUser(null); setCourses([]); setDashboard(null); setSelectedCourse(null); setView('dashboard')
  })
  if (user === undefined) return <div className="loading-screen" role="status"><Brand /><span className="spinner" /> Loading your space...</div>
  if (!user) return <><a className="skip-link" href="#main">Skip to main content</a><AuthScreen onAuth={auth} busy={busy} /><Notice message={studentText(notice, lang)} clear={() => setNotice('')} /></>
  if (!user.onboarded) return <><a className="skip-link" href="#main">Skip to main content</a><Onboarding user={user} save={saveOnboarding} busy={busy} /><Notice message={studentText(notice, lang)} clear={() => setNotice('')} /></>
  const currentCourse = courses.find((course) => course.id === selectedCourse)
  const readyCourses = courses.filter((course) => !course.status || course.status === 'ready')
  return <div className="app-shell">
    <a className="skip-link" href="#main">Skip to main content</a>
    <aside className={`sidebar ${menuOpen ? 'open' : ''}`} aria-label="Main navigation">
      <div className="sidebar-brand"><Brand /><button className="icon-button mobile-close" aria-label="Close menu" onClick={() => setMenuOpen(false)}><X size={20} /></button></div>
      <nav>
      <div className="sidebar-label">WORKSPACE</div>
      {navigation.filter((item) => ['dashboard', 'courses', 'search', 'progress', 'plan'].includes(item.id)).map(({ id, icon: Icon, label }) => <button key={id}
        className={`nav-item ${view === id ? 'active' : ''}`} aria-current={view === id ? 'page' : undefined}
        onClick={() => navigate(id)}><Icon size={20} strokeWidth={1.9} /><span>{t[label]}</span></button>)}
        <button className="nav-item" onClick={() => navigate('courses', { focusCourseTitle: true })}><Plus size={20} strokeWidth={1.9} /><span>{t.addCourse || 'Add a course'}</span></button>
      <div className="sidebar-label">LEARNING TOOLS</div>
        <button type="button" className={`nav-item ${currentCourse && view === 'courses' && selectedCourseTab === 4 ? 'active' : ''}`} aria-current={currentCourse && view === 'courses' && selectedCourseTab === 4 ? 'page' : undefined} onClick={() => openToolCourse(4)}><Brain size={20} strokeWidth={1.9} /><span>{t.dna}</span></button>
        <button type="button" className={`nav-item ${view === 'mistakes' || (currentCourse && view === 'courses' && selectedCourseTab === 5) ? 'active' : ''}`} aria-current={view === 'mistakes' || (currentCourse && view === 'courses' && selectedCourseTab === 5) ? 'page' : undefined} onClick={() => openMistakes()}><FileQuestion size={20} strokeWidth={1.9} /><span>{t.mistakes}</span></button>
        <button type="button" className={`nav-item ${currentCourse && view === 'courses' && selectedCourseTab === 3 && courseToolOptions.tutorMode === 'teach_back' ? 'active' : ''}`} aria-current={currentCourse && view === 'courses' && selectedCourseTab === 3 && courseToolOptions.tutorMode === 'teach_back' ? 'page' : undefined} onClick={() => openToolCourse(3, { tutorMode: 'teach_back' })}><MessageCircle size={20} strokeWidth={1.9} /><span>{t.teachback}</span></button>
        <button type="button" className={`nav-item ${view === 'plan' && planModeIntent === 'exam_rescue' ? 'active' : ''}`} aria-current={view === 'plan' && planModeIntent === 'exam_rescue' ? 'page' : undefined} onClick={() => navigate('plan', { planMode: 'exam_rescue' })}><Clock3 size={20} strokeWidth={1.9} /><span>{t.examrescue}</span></button>
        <button type="button" className={`nav-item ${view === 'exports' && exportOfflineFocus ? 'active' : ''}`} aria-current={view === 'exports' && exportOfflineFocus ? 'page' : undefined} onClick={() => navigate('exports', { offlineFocus: true })}><Download size={20} strokeWidth={1.9} /><span>{t.offlinepack}</span></button>
      {navigation.filter((item) => ['exports', 'preferences'].includes(item.id)).map(({ id, icon: Icon, label }) => <button key={id}
        className={`nav-item ${view === id ? 'active' : ''}`} aria-current={view === id ? 'page' : undefined}
        onClick={() => navigate(id)}><Icon size={20} strokeWidth={1.9} /><span>{t[label]}</span></button>)}
      </nav>
      <div className="sidebar-bottom"><div className="sidebar-promo"><div className="promo-level"><Trophy size={18} /><strong>Level {dashboard?.stats?.level || 1}</strong></div>
        <div className="promo-bar" role="progressbar" aria-label="Progress to next level" aria-valuemin={0} aria-valuemax={100} aria-valuenow={(dashboard?.stats?.xp || 0) % 100}><span style={{ width: `${(dashboard?.stats?.xp || 0) % 100}%` }} /></div>
        <p>{(dashboard?.stats?.xp || 0) % 100} / 100 XP</p></div>
        <button className="nav-item signout" onClick={signout}><LogOut size={20} />{t.signout}</button></div>
    </aside>
    {menuOpen && <button className="sidebar-backdrop" aria-label="Close menu" onClick={() => setMenuOpen(false)} />}
    <div className="main-column">
      <header className="topbar"><button className="icon-button menu-button" aria-label="Open menu" onClick={() => setMenuOpen(true)}><Menu size={22} /></button>
        <div className="breadcrumb">YOUR WORKSPACE <span>/</span> <strong>{currentCourse ? currentCourse.title : t[view]}</strong></div>
        <div className="topbar-actions"><button className="topbar-search" onClick={() => navigate('search')} aria-label="Search all learning materials">
          <Search size={18} /><span>Search anything...</span><kbd>/</kbd></button>
          <label className="topbar-lang"><span className="sr-only">Language</span>
            <select aria-label="Language" value={user?.language || 'en'} onChange={(e) => savePreferences({ goals: user.goals, subjects: user.subjects, study_minutes: user.study_minutes, language: e.target.value })}>
              <option value="en">EN</option><option value="fr">FR</option><option value="ar">AR</option>
            </select>
          </label>
          <span className="topbar-level"><Sparkles size={16} /> Lvl {dashboard?.stats?.level || 1}</span>
          <span className="avatar" aria-label={`Signed in as ${user.username}`}>{user.username.slice(0, 1).toUpperCase()}</span></div>
      </header>
      {status?.mode === 'demonstration' && <div className="mode-banner" role="status">{uiText(lang).previewBanner}</div>}
      <main id="main" tabIndex="-1" className={`main-content ${view === 'dashboard' ? 'dash-bleed' : ''}`}>
        {view === 'dashboard' && <Dashboard data={dashboard ? { ...dashboard, profile: { ...(dashboard.profile || {}), ...user } } : { profile: user, stats: {} }} onNavigate={navigate} onCourse={openCourse} onMistakes={openMistakes} onLanguageChange={(language) => savePreferences({ goals: user.goals, subjects: user.subjects, study_minutes: user.study_minutes, language })} />}
        {view === 'courses' && (currentCourse
          ? <CourseDetail key={`${currentCourse.id}-${selectedCourseTab}`} course={currentCourse} initialTab={selectedCourseTab} back={() => { setSelectedCourse(null); setSelectedCourseTab(0) }}
            run={run} busy={busy} refresh={refresh} history={conversations} results={results} notify={setNotice}
            exportPdf={exportPdf} retry={retry} user={user} stats={dashboard?.stats}
            onOpenMistakes={openMistakes} onCorrectiveGenerated={openCorrectiveQuiz}
            initialTutorMode={courseToolOptions.tutorMode} initialGeneratedQuiz={courseToolOptions.generatedQuiz} />
          : <CourseList courses={courses} open={openCourse} onUpload={upload} busy={busy} autofocus={focusCourseTitle} />)}
        {view === 'search' && <div><SearchPage query={query} setQuery={setQuery} results={searchResults}
          perform={performSearch} busy={busy} open={(item) => openCourse(item.course_id,
            item.type === 'quiz' ? 2 : item.type === 'conversation' ? 3 : item.type === 'notes' ? 1 : 0)} /></div>}
        {view === 'mistakes' && <MistakeDetectivePage key={`${mistakeIntent.courseId}-${mistakeIntent.attemptId}`} lang={user?.language || 'en'} run={run} busy={busy} notify={setNotice}
          initialCourseId={mistakeIntent.courseId} initialAttemptId={mistakeIntent.attemptId}
          onCorrectiveGenerated={openCorrectiveQuiz} onOpenCourse={openCourse} />}
        {view === 'progress' && <ProgressPage onNavigate={navigate} onOpenCourse={openCourse} onMistakes={openMistakes} courses={courses} lang={user?.language || 'en'} stats={dashboard?.stats || { xp: 0, level: 1, streak: 0, next_level_xp: 100,
          quizzes_completed: 0, correct_answers: 0, total_answers: 0, accuracy: 0, badges: [] }} results={results} />}
        {view === 'plan' && <PlanPage key={`${planModeIntent}-${readyCourses[0]?.id || 'empty'}`} initialMode={planModeIntent} courses={readyCourses} profile={user} results={results} run={run} busy={busy} />}
        {view === 'exports' && <ExportPage courses={readyCourses} exportPdf={exportPdf} busy={busy} user={user} notify={setNotice} focusOffline={exportOfflineFocus} />}
        {view === 'preferences' && <PreferencesPage profile={user} save={savePreferences} busy={busy} />}
      </main>
      <footer className="app-footer"><span>© {new Date().getFullYear()} StudyPilot AI</span><span>Made for the way you learn.</span></footer>
    </div>
    {isMobile && <nav className="mobile-bottom-nav" aria-label="Mobile navigation">
      <button type="button" className={`mnav ${view === 'dashboard' ? 'active' : ''}`} aria-current={view === 'dashboard' ? 'page' : undefined} onClick={() => navigate('dashboard')}><span className="mnav-icon"><LayoutDashboard size={20} /></span><span>{t.dashboard}</span></button>
      <button type="button" className={`mnav ${view === 'courses' ? 'active' : ''}`} aria-current={view === 'courses' ? 'page' : undefined} onClick={() => navigate('courses')}><span className="mnav-icon"><BookOpen size={20} /></span><span>{t.courses}</span></button>
      <button type="button" className="mnav" onClick={() => setMenuOpen(true)}><span className="mnav-icon"><Menu size={20} /></span><span>{t.tools}</span></button>
      <button type="button" className={`mnav ${view === 'progress' ? 'active' : ''}`} aria-current={view === 'progress' ? 'page' : undefined} onClick={() => navigate('progress')}><span className="mnav-icon"><Trophy size={20} /></span><span>{t.progress}</span></button>
      <button type="button" className={`mnav ${view === 'preferences' ? 'active' : ''}`} aria-current={view === 'preferences' ? 'page' : undefined} onClick={() => navigate('preferences')}><span className="mnav-icon"><Settings2 size={20} /></span><span>{t.preferences}</span></button>
    </nav>}
    {busy && <div className="busy-bar" role="status" aria-label="Loading" />}
    <Notice message={studentText(notice, lang)} clear={() => setNotice('')} />
  </div>
}
