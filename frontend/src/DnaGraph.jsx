import { useEffect, useMemo, useRef, useState } from 'react'
import { Minus, Plus, RotateCcw, Frame, Search, X, Maximize2, Minimize2 } from 'lucide-react'

const MASTERY_COLORS = {
  consistent_recent_practice: '#22c55e',
  developing: '#eab308',
  needs_practice: '#ef4444',
  unassessed: '#64748b',
}
const MIN_SCALE = 0.35
const MAX_SCALE = 3

/**
 * Interactive Knowledge DNA graph (SVG, no extra dependencies).
 * Data: concepts [{id,title,detail,source_quote,mastery,relations:[{to,to_title,type}]}]
 * Relation direction (backend): from_concept -> to_concept means
 * from_concept is a prerequisite that must be understood before to_concept.
 * All interactions are local state — no API/AI calls are made here.
 */
export default function DnaGraph({ concepts = [], selectedId = null, onSelect, focusNonce = 0, tr3, onToggleExpand, expanded = false }) {
  const wrapRef = useRef(null)
  const [view, setView] = useState({ k: 1, x: 0, y: 0 })
  const [query, setQuery] = useState('')
  const viewRef = useRef(view)
  const tweenRef = useRef(null)
  useEffect(() => { viewRef.current = view }, [view])
  const pointersRef = useRef(new Map())
  const pinchRef = useRef(null)
  const movedRef = useRef(false)
  const containerRef = useRef(null)

  const { nodes, edges, width, height } = useMemo(() => {
    const seen = new Set()
    const list = []
    for (const c of concepts || []) {
      const id = String(c.id || c.title || '')
      if (!id || seen.has(id)) continue
      seen.add(id)
      list.push({ ...c, _id: id })
    }
    const byId = new Map(list.map((c) => [c._id, c]))
    const byTitle = new Map(list.map((c) => [c.title, c]))
    const edgeList = []
    const edgeKeys = new Set()
    for (const c of list) {
      for (const r of c.relations || []) {
        const target = byId.get(String(r.to || '')) || byTitle.get(r.to_title)
        if (!target || target._id === c._id) continue
        const key = `${c._id}->${target._id}:${r.type || 'prerequisite'}`
        if (edgeKeys.has(key)) continue
        edgeKeys.add(key)
        edgeList.push({ from: c._id, to: target._id, type: r.type || 'prerequisite' })
      }
    }
    // Longest-path depth (prerequisites first), bounded against cycles.
    const depth = new Map(list.map((c) => [c._id, 0]))
    for (let iter = 0; iter < 12; iter += 1) {
      let changed = false
      for (const e of edgeList) {
        if (depth.get(e.from) + 1 > depth.get(e.to)) { depth.set(e.to, depth.get(e.from) + 1); changed = true }
      }
      if (!changed) break
    }
    const levels = new Map()
    for (const c of list) {
      const d = depth.get(c._id) || 0
      if (!levels.has(d)) levels.set(d, [])
      levels.get(d).push(c)
    }
    const maxDepth = Math.max(0, ...levels.keys())
    const maxCol = Math.max(1, ...[...levels.values()].map((g) => g.length))
    const W = 200 + (maxDepth + 1) * 210
    const H = Math.max(320, maxCol * 118 + 90)
    const laid = []
    for (const [d, group] of [...levels.entries()].sort((a, b) => a[0] - b[0])) {
      const sorted = [...group].sort((a, b) => String(a.title).localeCompare(String(b.title)))
      const colH = sorted.length * 118
      sorted.forEach((c, i) => {
        laid.push({ c, x: 110 + d * 210, y: (H - colH) / 2 + i * 118 + 59 })
      })
    }
    return { nodes: laid, edges: edgeList, width: W, height: H }
  }, [concepts])

  const nodeById = useMemo(() => new Map(nodes.map((n) => [n.c._id, n])), [nodes])

  const fitView = () => {
    const el = containerRef.current
    const cw = el?.clientWidth || 800
    const ch = el?.clientHeight || 420
    const k = Math.min(cw / width, ch / height, 1.4)
    return { k, x: (cw - width * k) / 2, y: (ch - height * k) / 2 }
  }

  useEffect(() => { setView(fitView()) }, [width, height]) // eslint-disable-line react-hooks/exhaustive-deps

  const centerNode = (id) => {
    const node = nodeById.get(id)
    if (!node) return
    const el = containerRef.current
    const cw = el?.clientWidth || 800
    const ch = el?.clientHeight || 420
    const k = Math.max(viewRef.current.k, 0.9)
    animateTo({ k, x: cw / 2 - node.x * k, y: ch / 2 - node.y * k })
  }

  useEffect(() => {
    if (selectedId && focusNonce > 0) centerNode(selectedId)
  }, [focusNonce]) // eslint-disable-line react-hooks/exhaustive-deps

  const zoomAt = (cx, cy, factor) => {
    setView((v) => {
      const k = Math.min(MAX_SCALE, Math.max(MIN_SCALE, v.k * factor))
      const scale = k / v.k
      return { k, x: cx - (cx - v.x) * scale, y: cy - (cy - v.y) * scale }
    })
  }

  // Wheel zoom (non-passive so the page does not scroll while zooming).
  useEffect(() => {
    const el = wrapRef.current
    if (!el) return undefined
    const onWheel = (event) => {
      event.preventDefault()
      cancelTween()
      const rect = el.getBoundingClientRect()
      zoomAt(event.clientX - rect.left, event.clientY - rect.top, event.deltaY < 0 ? 1.12 : 1 / 1.12)
    }
    el.addEventListener('wheel', onWheel, { passive: false })
    return () => el.removeEventListener('wheel', onWheel)
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  const localPoint = (clientX, clientY) => {
    const rect = wrapRef.current.getBoundingClientRect()
    return { x: clientX - rect.left, y: clientY - rect.top }
  }

  const cancelTween = () => { if (tweenRef.current) cancelAnimationFrame(tweenRef.current); tweenRef.current = null }
  const animateTo = (target) => {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches
    if (reduced || !wrapRef.current) { setView(target); return }
    cancelTween()
    const from = viewRef.current
    const start = performance.now()
    const step = (now) => {
      const t = Math.min(1, (now - start) / 220)
      const e = 1 - Math.pow(1 - t, 3)
      setView({
        k: from.k + (target.k - from.k) * e,
        x: from.x + (target.x - from.x) * e,
        y: from.y + (target.y - from.y) * e,
      })
      if (t < 1) tweenRef.current = requestAnimationFrame(step)
      else tweenRef.current = null
    }
    tweenRef.current = requestAnimationFrame(step)
  }
  const onPointerDown = (event) => {
    cancelTween()
    if (event.target.closest('[data-dna-node]')) return
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
    movedRef.current = false
    try { wrapRef.current?.setPointerCapture?.(event.pointerId) } catch { /* synthetic pointers */ }
    if (pointersRef.current.size === 2) {
      const [a, b] = [...pointersRef.current.values()]
      pinchRef.current = { d: Math.hypot(a.x - b.x, a.y - b.y), k: view.k }
    }
  }
  const onPointerMove = (event) => {
    if (!pointersRef.current.has(event.pointerId)) return
    const prev = pointersRef.current.get(event.pointerId)
    pointersRef.current.set(event.pointerId, { x: event.clientX, y: event.clientY })
    if (pointersRef.current.size === 2 && pinchRef.current) {
      const [a, b] = [...pointersRef.current.values()]
      const d = Math.hypot(a.x - b.x, a.y - b.y)
      if (pinchRef.current.d > 0) {
        const mid = localPoint((a.x + b.x) / 2, (a.y + b.y) / 2)
        const targetK = Math.min(MAX_SCALE, Math.max(MIN_SCALE, pinchRef.current.k * (d / pinchRef.current.d)))
        setView((v) => {
          const scale = targetK / v.k
          return { k: targetK, x: mid.x - (mid.x - v.x) * scale, y: mid.y - (mid.y - v.y) * scale }
        })
        movedRef.current = true
      }
      return
    }
    const dx = event.clientX - prev.x
    const dy = event.clientY - prev.y
    if (Math.abs(dx) + Math.abs(dy) > 2) movedRef.current = true
    setView((v) => ({ ...v, x: v.x + dx, y: v.y + dy }))
  }
  const endPointer = (event) => {
    const wasDrag = movedRef.current
    pointersRef.current.delete(event.pointerId)
    if (pointersRef.current.size < 2) pinchRef.current = null
    if (!wasDrag && pointersRef.current.size === 0 && event.target.closest?.('[data-dna-background]')) {
      onSelect?.(null)
    }
    if (pointersRef.current.size === 0) movedRef.current = false
  }

  const selectNode = (id) => onSelect?.(selectedId === id ? null : id)

  const searchResults = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return []
    return nodes.filter(({ c }) => String(c.title || '').toLowerCase().includes(q)).slice(0, 6)
  }, [query, nodes])

  const pickSearch = (id) => {
    onSelect?.(id)
    setQuery('')
    centerNode(id)
  }

  const edgeClass = (e) => {
    if (!selectedId) return ''
    if (e.to === selectedId) return ' dna-edge--prereq'
    if (e.from === selectedId) return ' dna-edge--dependent'
    return ' dna-edge--dim'
  }

  const zoomBy = (factor) => {
    const el = wrapRef.current
    const rect = el?.getBoundingClientRect()
    const cx = (rect?.width || 800) / 2
    const cy = (rect?.height || 420) / 2
    const v = viewRef.current
    const k = Math.min(MAX_SCALE, Math.max(MIN_SCALE, v.k * factor))
    const scale = k / v.k
    animateTo({ k, x: cx - (cx - v.x) * scale, y: cy - (cy - v.y) * scale })
  }

  const truncate = (text, max = 24) => (text.length > max ? `${text.slice(0, max - 1)}…` : text)

  return (
    <div className="dna-graph-block">
      <div className="dna-toolbar">
        <div className="dna-search">
          <Search size={16} aria-hidden="true" />
          <label className="sr-only" htmlFor="dna-search-input">{tr3('Search concepts in the graph', 'Rechercher un concept dans le graphe', 'ابحث عن مفهوم في الرسم')}</label>
          <input id="dna-search-input" type="search" value={query} onChange={(e) => setQuery(e.target.value)}
            placeholder={tr3('Search a concept…', 'Rechercher un concept…', 'ابحث عن مفهوم…')} />
          {query && searchResults.length > 0 && (
            <div className="dna-search-results" role="listbox" aria-label={tr3('Concept search results', 'Résultats de recherche de concepts', 'نتائج بحث المفاهيم')}>
              {searchResults.map(({ c }) => (
                <button key={c._id} type="button" role="option" aria-selected={selectedId === c._id}
                  onClick={() => pickSearch(c._id)}>{c.title}</button>
              ))}
            </div>
          )}
          {query && searchResults.length === 0 && (
            <p className="dna-search-empty muted">{tr3('No matching concept', 'Aucun concept correspondant', 'لا مفهوم مطابق')}</p>
          )}
        </div>
        <div className="dna-zoom-controls" role="group" aria-label={tr3('Graph navigation controls', 'Contrôles de navigation du graphe', 'أدوات التحكم في الرسم')}>
          <button type="button" onClick={() => zoomBy(1.25)} aria-label={tr3('Zoom in', 'Zoomer', 'تكبير')}><Plus size={18} /></button>
          <button type="button" onClick={() => zoomBy(1 / 1.25)} aria-label={tr3('Zoom out', 'Dézoomer', 'تصغير')}><Minus size={18} /></button>
          <span className="dna-zoom-pct" aria-hidden="true">{Math.round(view.k * 100)}%</span>
          <button type="button" onClick={() => animateTo(fitView())} aria-label={tr3('Fit graph to view', 'Ajuster le graphe à la vue', 'ملاءمة الرسم للعرض')}><Frame size={18} /></button>
          <button type="button" onClick={() => animateTo(fitView())} aria-label={tr3('Reset view', 'Réinitialiser la vue', 'إعادة تعيين العرض')}><RotateCcw size={18} /></button>
          {onToggleExpand && <button type="button" onClick={onToggleExpand} aria-pressed={expanded}
            aria-label={expanded ? tr3('Exit expanded graph', 'Quitter le graphe étendu', 'الخروج من الرسم الموسع') : tr3('Expand graph', 'Étendre le graphe', 'توسيع الرسم')}>
            {expanded ? <Minimize2 size={18} /> : <Maximize2 size={18} />}</button>}
        </div>
      </div>
      <div
        ref={wrapRef}
        className="dna-graph-wrap"
        tabIndex={0}
        role="application"
        aria-label={tr3('Knowledge graph. Use Tab to reach a concept, Enter to select it, arrow keys to pan, plus and minus to zoom.', 'Graphe de connaissances. Tab pour atteindre un concept, Entrée pour le sélectionner, flèches pour déplacer, plus et moins pour zoomer.', 'رسم المعرفة. استخدم Tab للوصول إلى مفهوم، وEnter لتحديده، والأسهم للتحريك، و+ و- للتكبير.')}
        onKeyDown={(event) => {
          if (event.key === 'ArrowLeft') setView((v) => ({ ...v, x: v.x + 40 }))
          else if (event.key === 'ArrowRight') setView((v) => ({ ...v, x: v.x - 40 }))
          else if (event.key === 'ArrowUp') setView((v) => ({ ...v, y: v.y + 40 }))
          else if (event.key === 'ArrowDown') setView((v) => ({ ...v, y: v.y - 40 }))
          else if (event.key === '+' || event.key === '=') zoomBy(1.2)
          else if (event.key === '-') zoomBy(1 / 1.2)
          else return
          event.preventDefault()
        }}
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={endPointer}
        onPointerCancel={endPointer}
      >
        <div ref={containerRef} className="dna-graph-canvas">
          <svg className="dna-big-graph" role="group"
            aria-label={tr3('Knowledge DNA concept graph', 'Graphe conceptuel ADN des connaissances', 'رسم خريطة المعرفة')}>
            <g className="dna-viewport" transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
              <rect data-dna-background="true" x={-3000} y={-3000} width={8000} height={8000} fill="transparent" />
              {edges.map((e, i) => {
                const a = nodeById.get(e.from)
                const b = nodeById.get(e.to)
                if (!a || !b) return null
                const dx = b.x - a.x
                const dy = b.y - a.y
                const len = Math.hypot(dx, dy) || 1
                const ux = dx / len
                const uy = dy / len
                const tipX = b.x - ux * 30
                const tipY = b.y - uy * 30
                const baseX = tipX - ux * 11
                const baseY = tipY - uy * 11
                const px = -uy * 6
                const py = ux * 6
                const cls = `dna-edge${edgeClass(e)}${e.type === 'supporting' ? ' dna-edge--supporting' : ''}`
                return (
                  <g key={`${e.from}-${e.to}-${i}`} className={cls}>
                    <line x1={a.x} y1={a.y} x2={tipX} y2={tipY} />
                    <polygon points={`${tipX},${tipY} ${baseX + px},${baseY + py} ${baseX - px},${baseY - py}`} />
                  </g>
                )
              })}
              {nodes.map(({ c, x, y }) => {
                const selected = selectedId === c._id
                const isPrereqOfSelected = selectedId && edges.some((e) => e.from === c._id && e.to === selectedId)
                const isDependentOfSelected = selectedId && edges.some((e) => e.from === selectedId && e.to === c._id)
                return (
                  <g key={c._id} data-dna-node="true" data-testid={`dna-node-${c._id}`} data-concept-id={c._id}
                    className={`dna-node${selected ? ' selected' : ''}${isPrereqOfSelected ? ' is-prereq' : ''}${isDependentOfSelected ? ' is-dependent' : ''}`}
                    role="button" tabIndex={0} aria-pressed={selected} aria-label={c.title}
                    transform={`translate(${x} ${y})`}
                    onClick={(event) => { event.stopPropagation(); selectNode(c._id) }}
                    onKeyDown={(event) => {
                      if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); selectNode(c._id) }
                    }}>
                    {selected && <circle className="dna-node-ring" r="31" />}
                    <circle className="dna-node-circle" r="24" fill={MASTERY_COLORS[c.mastery?.category] || MASTERY_COLORS.unassessed} />
                    <text className="dna-node-initial" textAnchor="middle" dy="5" style={{ fill: c.mastery?.category === 'developing' ? '#422006' : '#ffffff' }}>{String(c.title || '?').trim().charAt(0).toUpperCase()}</text>
                    <text className="dna-node-text" textAnchor="middle" y="44">{truncate(String(c.title || ''))}</text>
                  </g>
                )
              })}
            </g>
          </svg>
        </div>
      </div>
      <div className="dna-legend" aria-label={tr3('Graph legend', 'Légende du graphe', 'دليل الرسم')}>
        <span><span className="dna-legend-dot dna-legend-selected" />{tr3('Selected concept', 'Concept sélectionné', 'المفهوم المحدد')}</span>
        <span><span className="dna-legend-line dna-legend-prereq" />{tr3('Prerequisite (understand first)', 'Prérequis (à maîtriser d’abord)', 'متطلب سابق (يُفهم أولاً)')}</span>
        <span><span className="dna-legend-line dna-legend-dependent" />{tr3('Leads to (dependent)', 'Mène à (dépendant)', 'يؤدي إلى (تابع)')}</span>
        <span><span className="dna-legend-dot dna-legend-mastery" />{tr3('Colour = mastery level', 'Couleur = niveau de maîtrise', 'اللون = مستوى الإتقان')}</span>
      </div>
      {selectedId && (
        <button type="button" className="button outline small dna-deselect" onClick={() => onSelect?.(null)}>
          <X size={15} /> {tr3('Clear selection', 'Effacer la sélection', 'مسح التحديد')}
        </button>
      )}
    </div>
  )
}
