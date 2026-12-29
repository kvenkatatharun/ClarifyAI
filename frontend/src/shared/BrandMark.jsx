import './BrandMark.css'

export function BrandMark({ size = 38, showTagline = false }) {
  return (
    <span className="brand-mark">
      <span className="brand-mark__icon-wrap" style={{ width: size, height: size }}>
        <svg
          className="brand-mark__svg"
          viewBox="0 0 64 64"
          fill="none"
          aria-hidden="true"
        >
          <defs>
            <linearGradient id="clarify-brand-bg" x1="8" y1="6" x2="58" y2="58" gradientUnits="userSpaceOnUse">
              <stop offset="0%" stopColor="#2A60A5" />
              <stop offset="56%" stopColor="#173A68" />
              <stop offset="100%" stopColor="#0E2647" />
            </linearGradient>
            <radialGradient id="clarify-brand-orb" cx="76%" cy="22%" r="52%">
              <stop offset="0%" stopColor="#F2A65A" stopOpacity="0.95" />
              <stop offset="58%" stopColor="#F2A65A" stopOpacity="0.22" />
              <stop offset="100%" stopColor="#F2A65A" stopOpacity="0" />
            </radialGradient>
          </defs>
          <rect x="3" y="3" width="58" height="58" rx="19" fill="url(#clarify-brand-bg)" />
          <rect x="3" y="3" width="58" height="58" rx="19" fill="url(#clarify-brand-orb)" />
          <rect
            x="4"
            y="4"
            width="56"
            height="56"
            rx="18"
            stroke="#FFFFFF"
            strokeOpacity="0.26"
            strokeWidth="1.5"
          />
          <path
            d="M31.5 14.5C32.8 24.4 39.1 30.7 49 32C39.1 33.3 32.8 39.6 31.5 49.5C30.2 39.6 23.9 33.3 14 32C23.9 30.7 30.2 24.4 31.5 14.5Z"
            fill="#FFFFFF"
          />
          <circle cx="46.5" cy="17.5" r="4.2" fill="#F2A65A" />
        </svg>
      </span>
      <span className="brand-mark__text">
        <span className="brand-mark__name">
          Clarify<span className="brand-mark__ai">AI</span>
        </span>
        {showTagline && (
          <span className="brand-mark__tagline">Think Clearly. Build Confidently.</span>
        )}
      </span>
    </span>
  )
}
