import { useState, useRef, useEffect } from 'react'
import FileUpload from './components/FileUpload.jsx'
import SummaryView from './components/SummaryView.jsx'
import TableOfContents from './components/TableOfContents.jsx'
import ExportButtons from './components/ExportButtons.jsx'

const SUBJECTS = [
  'Auto-detect',
  'Abstract Algebra',
  'Linear Algebra',
  'Real Analysis',
  'Complex Analysis',
  'Topology',
  'Differential Geometry',
  'Number Theory',
  'Combinatorics',
  'Probability & Statistics',
  'Calculus / Multivariable Calculus',
  'Differential Equations (ODEs/PDEs)',
  'Numerical Methods',
  'Algorithms & Data Structures',
  'Theory of Computation',
  'Operating Systems',
  'Computer Networks',
  'Database Systems',
  'Computer Architecture',
  'Machine Learning',
  'Deep Learning',
  'Physics — Classical Mechanics',
  'Physics — Electromagnetism',
  'Physics — Quantum Mechanics',
  'Physics — Statistical Mechanics',
  'Chemistry',
  'Other STEM',
]

// Per-file state shape
function makeFileState() {
  return {
    content: '',
    subject: null,
    status: 'idle',   // idle | detecting | summarizing | done | error
    error: null,
    progress: { step: 0, total: 4, message: '' },
    sections: [],
  }
}

export default function App() {
  const [files, setFiles] = useState([])
  const [activeIdx, setActiveIdx] = useState(0)
  const [fileStates, setFileStates] = useState([])
  const [subject, setSubject] = useState('Auto-detect')
  const [isDark, setIsDark] = useState(true)
  const summaryRef = useRef(null)
  const abortRef = useRef(null)

  // Apply dark/light class to body
  useEffect(() => {
    document.body.className = isDark ? '' : 'light'
  }, [isDark])

  const activeState = fileStates[activeIdx] ?? makeFileState()
  const isLoading = activeState.status === 'detecting' || activeState.status === 'summarizing'

  // ── File management ──────────────────────────────────────────────────────

  const handleFilesAdded = (newFiles) => {
    setFiles(prev => {
      const next = [...prev, ...newFiles]
      setFileStates(fs => {
        const extended = [...fs]
        for (let i = fs.length; i < next.length; i++) extended.push(makeFileState())
        return extended
      })
      setActiveIdx(next.length - 1)
      return next
    })
  }

  const handleFileRemove = (idx) => {
    setFiles(prev => prev.filter((_, i) => i !== idx))
    setFileStates(prev => prev.filter((_, i) => i !== idx))
    setActiveIdx(i => Math.min(i, Math.max(0, files.length - 2)))
  }

  const patchState = (idx, patch) => {
    setFileStates(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], ...patch }
      return next
    })
  }

  const appendContent = (idx, text) => {
    setFileStates(prev => {
      const next = [...prev]
      next[idx] = { ...next[idx], content: next[idx].content + text }
      return next
    })
  }

  // ── Summarize ────────────────────────────────────────────────────────────

  const handleSummarize = async () => {
    if (!files[activeIdx]) return

    // Abort any in-flight request
    if (abortRef.current) abortRef.current.abort()
    const controller = new AbortController()
    abortRef.current = controller

    const idx = activeIdx
    patchState(idx, { ...makeFileState(), status: 'detecting' })

    const formData = new FormData()
    formData.append('file', files[idx])
    formData.append('subject', subject)

    let response
    try {
      response = await fetch('/api/summarize', {
        method: 'POST',
        body: formData,
        signal: controller.signal,
      })
    } catch (err) {
      if (err.name === 'AbortError') return
      patchState(idx, { status: 'error', error: `Network error: ${err.message}` })
      return
    }

    if (!response.ok) {
      const text = await response.text()
      patchState(idx, { status: 'error', error: `Server error ${response.status}: ${text}` })
      return
    }

    patchState(idx, { status: 'summarizing' })

    const reader = response.body.getReader()
    const decoder = new TextDecoder()
    let buffer = ''

    try {
      while (true) {
        const { done, value } = await reader.read()
        if (done) break

        buffer += decoder.decode(value, { stream: true })
        const lines = buffer.split('\n')
        buffer = lines.pop() ?? ''

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue
          const raw = line.slice(6).trim()
          if (!raw) continue

          let evt
          try { evt = JSON.parse(raw) } catch { continue }

          switch (evt.type) {
            case 'subject':
              patchState(idx, { subject: evt.subject })
              break

            case 'progress':
              patchState(idx, {
                progress: { step: evt.step ?? 0, total: evt.total ?? 4, message: evt.message },
              })
              break

            case 'token':
              appendContent(idx, evt.text)
              break

            case 'section_start':
              patchState(idx, {
                progress: {
                  step: 3,
                  total: 4,
                  message: evt.title === 'Global Big Picture'
                    ? 'Synthesizing Big Picture…'
                    : `Summarizing: ${evt.title}`,
                },
              })
              break

            case 'done':
              patchState(idx, { status: 'done', progress: { step: 4, total: 4, message: 'Done!' } })
              break

            case 'error':
              patchState(idx, { status: 'error', error: evt.message })
              break
          }
        }
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        patchState(idx, { status: 'error', error: `Stream interrupted: ${err.message}` })
      }
    }
  }

  const progressPct = activeState.status === 'done'
    ? 100
    : Math.round((activeState.progress.step / activeState.progress.total) * 100)

  // ── Render ───────────────────────────────────────────────────────────────

  return (
    <div className={`app ${isDark ? '' : 'light'}`}>
      {/* Header */}
      <header className="app-header">
        <h1>
          <span>📚</span>
          Study Summarizer
        </h1>
        <div className="header-actions">
          {activeState.subject && (
            <span className="subject-badge">
              🔬 {activeState.subject}
            </span>
          )}
          <button className="icon-btn" onClick={() => setIsDark(d => !d)}>
            {isDark ? '☀️ Light' : '🌙 Dark'}
          </button>
        </div>
      </header>

      {/* Tab bar for multiple files */}
      {files.length > 1 && (
        <div className="tab-bar">
          {files.map((f, i) => (
            <button
              key={i}
              className={`tab ${i === activeIdx ? 'active' : ''}`}
              onClick={() => setActiveIdx(i)}
            >
              {f.name.length > 24 ? f.name.slice(0, 23) + '…' : f.name}
            </button>
          ))}
        </div>
      )}

      <div className="app-body">
        {/* Left panel */}
        <div className="left-panel">
          <FileUpload
            files={files}
            onFilesAdded={handleFilesAdded}
            onFileRemove={handleFileRemove}
            activeIndex={activeIdx}
            onFileSelect={setActiveIdx}
          />

          <div className="panel-section">
            <div className="panel-label">Subject Override</div>
            <select
              className="subject-select"
              value={subject}
              onChange={e => setSubject(e.target.value)}
            >
              {SUBJECTS.map(s => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </div>

          <div className="panel-section">
            <button
              className="btn-summarize"
              onClick={handleSummarize}
              disabled={!files[activeIdx] || isLoading}
            >
              {isLoading ? '⏳ Processing…' : '✨ Summarize'}
            </button>
          </div>

          {/* Progress */}
          {isLoading && (
            <div className="progress-area">
              <div className="progress-bar-wrap">
                <div className="progress-bar" style={{ width: `${progressPct}%` }} />
              </div>
              <div className="progress-msg">{activeState.progress.message}</div>
            </div>
          )}

          {activeState.status === 'done' && (
            <div className="progress-area">
              <div style={{ color: 'var(--success)', fontSize: '0.8rem', fontWeight: 600 }}>
                ✅ Summary complete
              </div>
            </div>
          )}
        </div>

        {/* Main content */}
        <div className="main-content">
          <TableOfContents content={activeState.content} summaryRef={summaryRef} />

          <div ref={summaryRef} style={{ flex: 1, overflow: 'auto', display: 'flex', flexDirection: 'column' }}>
            <SummaryView
              content={activeState.content}
              isStreaming={activeState.status === 'summarizing'}
              error={activeState.error}
            />

            {activeState.content && (
              <ExportButtons
                content={activeState.content}
                filename={files[activeIdx]?.name.replace('.pdf', '')}
                disabled={isLoading}
              />
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
