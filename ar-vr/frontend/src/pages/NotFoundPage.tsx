import { Link } from 'react-router-dom'

/** Shown for any address that is not a place in ORVYNE, instead of a blank screen. */
export function NotFoundPage() {
  return (
    <div className="ory-card" style={{ maxWidth: 460, margin: '15vh auto' }}>
      <h1>There is nothing at this address</h1>
      <p>Your home and everything in it are where you left them.</p>
      <Link className="ory-btn" to="/">Return to the world</Link>
    </div>
  )
}
