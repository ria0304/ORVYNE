import { useState } from 'react'
import { configuredTryOnStudioUrl } from '../../lib/tryOnEmbed'

/**
 * Embeds the standalone TryOn-main studio (garment upload, cutout library,
 * outfit builder and comparison) in the fitting drawer. It stays lazily
 * mounted so opening the ORVYNE fitting room never fetches the TryOn bundle
 * until the player asks for the full studio.
 */
export function TryOnStudioEmbed({ studioUrl = configuredTryOnStudioUrl() }: { studioUrl?: string }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="ory-tryon-embed">
      <div className="ory-row">
        <button
          type="button"
          className="ory-btn ory-btn--ghost"
          aria-expanded={open}
          aria-controls="ory-tryon-studio-frame"
          onClick={() => setOpen(value => !value)}
        >
          {open ? 'Hide full TryOn studio' : 'Open full TryOn studio'}
        </button>
        <a className="ory-btn ory-btn--ghost" href={studioUrl} target="_blank" rel="noreferrer noopener">
          Open studio in a new tab
        </a>
      </div>
      {open && (
        <iframe
          id="ory-tryon-studio-frame"
          className="ory-tryon-studio-frame"
          title="TryOn fitting studio — garment upload, cutout library and outfit builder"
          src={studioUrl}
          loading="lazy"
          referrerPolicy="no-referrer"
          sandbox="allow-scripts allow-same-origin allow-forms allow-popups allow-modals allow-downloads"
          allow="clipboard-write; fullscreen"
        />
      )}
    </div>
  )
}
