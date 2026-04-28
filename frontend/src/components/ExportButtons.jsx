export default function ExportButtons({ content, filename, disabled }) {
  const handleMarkdownExport = () => {
    if (!content) return
    const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = filename ? `${filename}_summary.md` : 'summary.md'
    a.click()
    URL.revokeObjectURL(url)
  }

  const handlePrintPDF = () => {
    window.print()
  }

  return (
    <div className="export-bar">
      <button
        className="icon-btn"
        onClick={handleMarkdownExport}
        disabled={disabled || !content}
        title="Export as Markdown"
      >
        ⬇ Markdown
      </button>
      <button
        className="icon-btn"
        onClick={handlePrintPDF}
        disabled={disabled || !content}
        title="Print / Save as PDF"
      >
        🖨 PDF
      </button>
    </div>
  )
}
