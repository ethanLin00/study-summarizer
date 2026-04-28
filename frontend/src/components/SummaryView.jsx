import { useState, useCallback } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'

// Wrap ## headings to add copy-section buttons
function SectionHeading({ level, children, ...props }) {
  const [copied, setCopied] = useState(false)
  const Tag = `h${level}`

  const copySection = useCallback(() => {
    const heading = typeof children === 'string' ? children :
      (Array.isArray(children) ? children.join('') : String(children))
    // We copy just the heading text as a fallback; ideally we'd extract the section
    navigator.clipboard.writeText(heading).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    })
  }, [children])

  if (level === 2) {
    return (
      <div className="section-heading-wrap">
        <Tag {...props}>{children}</Tag>
        <button className="copy-section-btn" onClick={copySection}>
          {copied ? '✓ Copied' : '⎘ Copy'}
        </button>
      </div>
    )
  }
  return <Tag {...props}>{children}</Tag>
}

const MD_COMPONENTS = {
  h1: (p) => <SectionHeading level={1} {...p} />,
  h2: (p) => <SectionHeading level={2} {...p} />,
  h3: (p) => <SectionHeading level={3} {...p} />,
}

export default function SummaryView({ content, isStreaming, error }) {
  if (error) {
    return (
      <div className="summary-area">
        <div className="error-box">⚠ {error}</div>
      </div>
    )
  }

  if (!content) {
    return (
      <div className="summary-area">
        <div className="summary-placeholder">
          <div className="summary-placeholder-icon">📝</div>
          <p style={{ fontSize: '1rem', fontWeight: 600 }}>No summary yet</p>
          <p style={{ fontSize: '0.85rem' }}>
            Upload a PDF and click <strong>Summarize</strong> to get started.
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="summary-area">
      <div className="markdown-body">
        <ReactMarkdown
          remarkPlugins={[remarkMath]}
          rehypePlugins={[rehypeKatex]}
          components={MD_COMPONENTS}
        >
          {content}
        </ReactMarkdown>
        {isStreaming && <span className="streaming-cursor" />}
      </div>
    </div>
  )
}
