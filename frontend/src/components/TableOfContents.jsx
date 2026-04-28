import { useMemo, useEffect, useState } from 'react'

function extractHeadings(markdown) {
  if (!markdown) return []
  const lines = markdown.split('\n')
  const headings = []
  for (const line of lines) {
    const match = line.match(/^(#{1,3})\s+(.+)/)
    if (match) {
      headings.push({
        level: match[1].length,
        text: match[2].trim(),
        id: match[2].trim().toLowerCase().replace(/[^a-z0-9]+/g, '-'),
      })
    }
  }
  return headings
}

export default function TableOfContents({ content, summaryRef }) {
  const headings = useMemo(() => extractHeadings(content), [content])
  const [activeId, setActiveId] = useState(null)

  const scrollToHeading = (text) => {
    if (!summaryRef?.current) return
    const headingEls = summaryRef.current.querySelectorAll('h1, h2, h3')
    for (const el of headingEls) {
      if (el.textContent.trim().startsWith(text.slice(0, 30))) {
        el.scrollIntoView({ behavior: 'smooth', block: 'start' })
        setActiveId(text)
        break
      }
    }
  }

  if (!headings.length) return null

  return (
    <div className="toc-sidebar">
      <div className="toc-header">Contents</div>
      {headings.map((h, i) => (
        <a
          key={i}
          className={`toc-item level-${h.level} ${activeId === h.text ? 'active' : ''}`}
          onClick={() => scrollToHeading(h.text)}
          title={h.text}
        >
          {h.text.length > 36 ? h.text.slice(0, 35) + '…' : h.text}
        </a>
      ))}
    </div>
  )
}
