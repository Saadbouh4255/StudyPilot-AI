import katex from 'katex'
import 'katex/dist/katex.min.css'

export default function MathSpan({ tex, display }) {
  let html = null
  try {
    html = katex.renderToString(tex, { displayMode: !!display, throwOnError: false, strict: false, trust: false })
  } catch {}
  if (!html) return display ? <div className="math-block">{tex}</div> : <span className="math">{tex}</span>
  return display
    ? <div className="math-block" dangerouslySetInnerHTML={{ __html: html }} />
    : <span className="math" dangerouslySetInnerHTML={{ __html: html }} />
}
