import { useState, useRef } from 'react'

export default function FileUpload({ files, onFilesAdded, onFileRemove, activeIndex, onFileSelect }) {
  const [isDragging, setIsDragging] = useState(false)
  const inputRef = useRef(null)

  const handleDrop = (e) => {
    e.preventDefault()
    setIsDragging(false)
    const dropped = Array.from(e.dataTransfer.files).filter(f =>
      f.type === 'application/pdf' || f.name.toLowerCase().endsWith('.pdf')
    )
    if (dropped.length) onFilesAdded(dropped)
  }

  const handleChange = (e) => {
    const selected = Array.from(e.target.files)
    if (selected.length) onFilesAdded(selected)
    e.target.value = ''
  }

  return (
    <div className="panel-section">
      <div className="panel-label">PDF Files</div>

      <div
        className={`upload-zone ${isDragging ? 'dragging' : ''}`}
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true) }}
        onDragEnter={(e) => { e.preventDefault(); setIsDragging(true) }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        onClick={() => inputRef.current?.click()}
      >
        <input
          ref={inputRef}
          type="file"
          accept=".pdf,application/pdf"
          multiple
          onChange={handleChange}
          style={{ display: 'none' }}
        />
        <div className="upload-icon">📄</div>
        <div className="upload-text">Drop PDFs here or click to browse</div>
        <div className="upload-hint">Multiple files supported</div>
      </div>

      {files.length > 0 && (
        <div className="file-list">
          {files.map((file, i) => (
            <div
              key={i}
              className={`file-item ${i === activeIndex ? 'active' : ''}`}
              onClick={() => onFileSelect(i)}
            >
              <span style={{ fontSize: '0.85rem' }}>📄</span>
              <span className="file-name" title={file.name}>{file.name}</span>
              <button
                className="file-remove"
                onClick={(e) => { e.stopPropagation(); onFileRemove(i) }}
                title="Remove"
              >
                ×
              </button>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
