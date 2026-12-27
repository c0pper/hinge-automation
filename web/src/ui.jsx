import { useCallback, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'

export function Icon({ name, size = 20, className = '' }) {
  const common = {
    xmlns: 'http://www.w3.org/2000/svg',
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 2,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
    'aria-hidden': true,
    className: `icon ${className}`.trim(),
  }

  switch (name) {
    case 'insights':
      return (
        <svg {...common}>
          <path d="M4 19V5" />
          <path d="M4 19h16" />
          <path d="M8 16v-5" />
          <path d="M12 16V8" />
          <path d="M16 16v-3" />
        </svg>
      )
    case 'visibility_off':
      return (
        <svg {...common}>
          <path d="M3 3l18 18" />
          <path d="M10.6 10.6a2 2 0 002.8 2.8" />
          <path d="M9.9 5.1A10.7 10.7 0 0112 5c5 0 9 4.5 9 7a12 12 0 01-2.2 3.5" />
          <path d="M6.2 6.2C3.8 7.8 3 10.6 3 12c0 2.5 4 7 9 7 1.4 0 2.7-.3 3.9-.9" />
        </svg>
      )
    case 'dark_mode':
      return (
        <svg {...common}>
          <path d="M21 12.8A9 9 0 1111.2 3a7 7 0 009.8 9.8z" />
        </svg>
      )
    case 'light_mode':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="4" />
          <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
        </svg>
      )
    case 'shield':
      return (
        <svg {...common}>
          <path d="M12 3l7 3v6c0 4.5-3 7.5-7 9-4-1.5-7-4.5-7-9V6l7-3z" />
        </svg>
      )
    case 'favorite':
      return (
        <svg {...common}>
          <path d="M20.8 5.6a5 5 0 00-7.1 0L12 7.3l-1.7-1.7a5 5 0 00-7.1 7.1L12 21l8.8-8.3a5 5 0 000-7.1z" />
        </svg>
      )
    case 'group':
      return (
        <svg {...common}>
          <path d="M16 21v-2a4 4 0 00-4-4H6a4 4 0 00-4 4v2" />
          <circle cx="9" cy="7" r="4" />
          <path d="M22 21v-2a4 4 0 00-3-3.87" />
          <path d="M16 3.13a4 4 0 010 7.75" />
        </svg>
      )
    case 'verified':
      return (
        <svg {...common}>
          <path d="M12 3l2.1 2 2.9-.3.6 2.8 2.6 1.3-1.2 2.7 1.2 2.7-2.6 1.3-.6 2.8-2.9-.3L12 21l-2.1-2-2.9.3-.6-2.8-2.6-1.3L5 12.5 3.8 9.8l2.6-1.3.6-2.8 2.9.3L12 3z" />
          <path d="M9 12l2 2 4-4" />
        </svg>
      )
    case 'play_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M10 8l6 4-6 4V8z" />
        </svg>
      )
    case 'timer':
      return (
        <svg {...common}>
          <circle cx="12" cy="13" r="8" />
          <path d="M12 9v4l2.5 1.5" />
          <path d="M9 2h6" />
        </svg>
      )
    case 'data_check':
      return (
        <svg {...common}>
          <ellipse cx="12" cy="5" rx="7" ry="3" />
          <path d="M5 5v6c0 1.7 3.1 3 7 3s7-1.3 7-3V5" />
          <path d="M5 11v6c0 1.7 3.1 3 7 3" />
          <path d="M15 17l2 2 4-4" />
        </svg>
      )
    case 'warning':
      return (
        <svg {...common}>
          <path d="M10.3 3.9L1.8 18a2 2 0 001.7 3h17a2 2 0 001.7-3L13.7 3.9a2 2 0 00-3.4 0z" />
          <path d="M12 9v4" />
          <path d="M12 17h.01" />
        </svg>
      )
    case 'stop_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <rect x="9" y="9" width="6" height="6" rx="1" />
        </svg>
      )
    case 'fact_check':
      return (
        <svg {...common}>
          <rect x="3" y="4" width="18" height="16" rx="2" />
          <path d="M7 9h5M7 13h3" />
          <path d="M14 15l2 2 4-4" />
        </svg>
      )
    case 'location_on':
      return (
        <svg {...common}>
          <path d="M20 10c0 5-8 12-8 12S4 15 4 10a8 8 0 1116 0z" />
          <circle cx="12" cy="10" r="3" />
        </svg>
      )
    case 'chat_bubble':
      return (
        <svg {...common}>
          <path d="M21 15a2 2 0 01-2 2H8l-5 4V5a2 2 0 012-2h14a2 2 0 012 2z" />
        </svg>
      )
    case 'layers':
      return (
        <svg {...common}>
          <path d="M12 2l9 5-9 5-9-5 9-5z" />
          <path d="M3 12l9 5 9-5" />
          <path d="M3 17l9 5 9-5" />
        </svg>
      )
    case 'history':
      return (
        <svg {...common}>
          <path d="M3 12a9 9 0 109-9 9 9 0 00-7.4 3.9" />
          <path d="M3 3v5h5" />
          <path d="M12 7v5l3 2" />
        </svg>
      )
    case 'content_copy':
      return (
        <svg {...common}>
          <rect x="9" y="9" width="11" height="11" rx="2" />
          <path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1" />
        </svg>
      )
    case 'check_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M8 12l3 3 5-6" />
        </svg>
      )
    case 'arrow_back':
      return (
        <svg {...common}>
          <path d="M19 12H5" />
          <path d="M11 18l-6-6 6-6" />
        </svg>
      )
    case 'chevron_right':
      return (
        <svg {...common}>
          <path d="M9 18l6-6-6-6" />
        </svg>
      )
    case 'alert_circle':
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
          <path d="M12 8v4" />
          <path d="M12 16h.01" />
        </svg>
      )
    case 'menu':
      return (
        <svg {...common}>
          <path d="M4 6h16M4 12h16M4 18h16" />
        </svg>
      )
    case 'close':
      return (
        <svg {...common}>
          <path d="M6 6l12 12M18 6L6 18" />
        </svg>
      )
    case 'refresh':
      return (
        <svg {...common}>
          <path d="M20 11a8 8 0 10-2.3 6.3" />
          <path d="M20 4v7h-7" />
        </svg>
      )
    case 'search':
      return (
        <svg {...common}>
          <circle cx="11" cy="11" r="7" />
          <path d="M20 20l-3.5-3.5" />
        </svg>
      )
    case 'tune':
      return (
        <svg {...common}>
          <path d="M4 6h10M18 6h2M4 12h2M10 12h10M4 18h6M14 18h6" />
          <circle cx="16" cy="6" r="2" />
          <circle cx="8" cy="12" r="2" />
          <circle cx="12" cy="18" r="2" />
        </svg>
      )
    case 'filter_list':
      return (
        <svg {...common}>
          <path d="M4 5h16M7 12h10M10 19h4" />
        </svg>
      )
    case 'arrow_upward':
      return (
        <svg {...common}>
          <path d="M12 19V5" />
          <path d="M5 12l7-7 7 7" />
        </svg>
      )
    case 'arrow_downward':
      return (
        <svg {...common}>
          <path d="M12 5v14" />
          <path d="M19 12l-7 7-7-7" />
        </svg>
      )
    case 'expand_more':
      return (
        <svg {...common}>
          <path d="M6 9l6 6 6-6" />
        </svg>
      )
    case 'delete':
      return (
        <svg {...common}>
          <path d="M3 6h18" />
          <path d="M8 6V4h8v2" />
          <path d="M19 6l-1 14H6L5 6" />
          <path d="M10 11v6M14 11v6" />
        </svg>
      )
    case 'logout':
      return (
        <svg {...common}>
          <path d="M9 21H5a2 2 0 01-2-2V5a2 2 0 012-2h4" />
          <path d="M16 17l5-5-5-5" />
          <path d="M21 12H9" />
        </svg>
      )
    default:
      return (
        <svg {...common}>
          <circle cx="12" cy="12" r="9" />
        </svg>
      )
  }
}

export function formatDuration(seconds) {
  if (seconds == null || Number.isNaN(Number(seconds))) return '—'
  const total = Math.max(0, Math.round(Number(seconds)))
  if (total < 60) return `${total}s`
  const minutes = Math.floor(total / 60)
  const rest = total % 60
  if (minutes < 60) return rest ? `${minutes}m ${rest}s` : `${minutes}m`
  const hours = Math.floor(minutes / 60)
  const remMinutes = minutes % 60
  return remMinutes ? `${hours}h ${remMinutes}m` : `${hours}h`
}

export function formatDateTime(value) {
  if (!value) return '—'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  const datePart = date.toLocaleDateString('en-GB', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
  })
  const timePart = date.toLocaleTimeString('en-GB', {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
  return `${datePart}, ${timePart}`
}

export function formatPercent(value) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return `${Math.round(Number(value) * 1000) / 10}%`
}

export function formatNumber(value, digits = 1) {
  if (value == null || Number.isNaN(Number(value))) return '—'
  return Number(value).toFixed(digits)
}

export function formatLabel(value) {
  if (value == null) return 'unknown'
  return String(value).replaceAll('_', ' ')
}

export function capitalize(value) {
  const text = formatLabel(value)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function statusTone(value) {
  if (
    value === 'sent' ||
    value === 'in_campania' ||
    value === 'compatible' ||
    value === 'completed' ||
    value === 'ok'
  ) {
    return 'success'
  }
  if (
    value === 'skipped' ||
    value === 'not_campania' ||
    value === 'not_reached' ||
    value === 'none'
  ) {
    return 'muted'
  }
  if (
    value === 'in_progress' ||
    value === 'unclear' ||
    value === 'model'
  ) {
    return 'info'
  }
  if (value === 'incompatible' || value === 'hard_rule') {
    return 'warning'
  }
  return 'warning'
}

export async function readErrorDetail(response, fallback) {
  try {
    const body = await response.json()
    if (body && typeof body.detail === 'string') return body.detail
  } catch {
    // Ignore non-JSON error responses.
  }
  return `${fallback} (HTTP ${response.status})`
}

export function FilterMatchMarker() {
  return (
    <span className="filter-match-marker">
      <Icon name="filter_list" size={12} className="filter-match-icon" />
      <span className="sr-only"> (matches active filter)</span>
    </span>
  )
}

export function StatusPill({ value, matched = false }) {
  return (
    <span
      className={`m3-status m3-status-${statusTone(value)}${
        matched ? ' filter-match-pill' : ''
      }`}
    >
      <span className="m3-status-dot" aria-hidden="true" />
      {capitalize(value)}
      {matched && <FilterMatchMarker />}
    </span>
  )
}

function PhotoLightbox({ src, onClose }) {
  const closeButtonRef = useRef(null)

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    const focusTimer = window.setTimeout(() => {
      closeButtonRef.current?.focus()
    }, 30)
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
      } else if (event.key === 'Tab') {
        event.preventDefault()
        closeButtonRef.current?.focus()
      }
    }
    document.addEventListener('keydown', handleKeyDown)
    return () => {
      window.clearTimeout(focusTimer)
      document.body.style.overflow = previousOverflow
      document.removeEventListener('keydown', handleKeyDown)
    }
  }, [onClose])

  return createPortal(
    <div
      className="photo-lightbox"
      role="dialog"
      aria-modal="true"
      aria-label="Profile photo"
      onClick={onClose}
    >
      <button
        ref={closeButtonRef}
        type="button"
        className="m3-icon-btn photo-lightbox-close"
        aria-label="Close enlarged photo"
        title="Close enlarged photo"
        onClick={(event) => {
          event.stopPropagation()
          onClose()
        }}
      >
        <Icon name="close" size={24} />
      </button>
      <img
        className="photo-lightbox-image"
        src={src}
        alt="Enlarged profile photo"
        onClick={(event) => event.stopPropagation()}
      />
    </div>,
    document.body,
  )
}

export function ProfileThumbnail({ photoUrl }) {
  const [failed, setFailed] = useState(false)
  const [open, setOpen] = useState(false)
  const buttonRef = useRef(null)

  useEffect(() => {
    setFailed(false)
    setOpen(false)
  }, [photoUrl])

  const closeLightbox = useCallback(() => {
    setOpen(false)
    window.requestAnimationFrame(() => {
      buttonRef.current?.focus()
    })
  }, [])

  if (!photoUrl || failed) {
    return (
      <div
        className="profile-thumb profile-thumb-placeholder"
        aria-hidden="true"
      >
        <Icon name="group" size={22} />
      </div>
    )
  }

  return (
    <>
      <button
        ref={buttonRef}
        type="button"
        className="profile-thumb profile-thumb-button"
        aria-label="Open larger profile photo"
        title="View larger photo"
        onClick={() => setOpen(true)}
      >
        <img
          src={photoUrl}
          alt=""
          loading="lazy"
          onError={() => setFailed(true)}
        />
      </button>
      {open && <PhotoLightbox src={photoUrl} onClose={closeLightbox} />}
    </>
  )
}
