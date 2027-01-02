import { useEffect, useState } from 'react'
function score_outfit(items: any[], _theme: string) {
  return { total: 78, stars: 2, judge: 'local', body_neutral: true, breakdown: { theme: 80, harmony: 80, occasion: 80, originality: 70 } }
}
import { STARTER_LOOKS } from '../state/mission'

export function RunwayBrief() {
  const [mission, setMission] = useState<boolean>(false)
  const [look, setLook] = useState<any>(null)
  const [running, setRunning] = useState<boolean>(false)
  const [elapsed, setElapsed] = useState<number>(0)
  const [rating, setRating] = useState<any>(null)
  const [coins, setCoins] = useState<number>(0)
  const [xp, setXp] = useState<number>(0)

  const acceptMission = () => {
    setMission(true)
    setLook(STARTER_LOOKS[0])
  }

  const startRunway = () => {
    setRunning(true)
    const start = performance.now()
    const timer = setInterval(() => {
      setElapsed(performance.now() - start)
    }, 100)
    return () => clearInterval(timer)
  }

  const submitRunway = () => {
    if (!look) return

    const items = look.items!.map((item: any) => ({
      category: item.category,
      color: item.color,
      slot: item.slot,
      name: item.name,
    }))

    const result = score_outfit(items, 'warm neutrals')

    setRating({
      total: result.total,
      stars: result.stars,
      breakdown: {
        theme: result.breakdown.theme,
        harmony: result.breakdown.harmony,
        occasion: result.breakdown.occasion,
        originality: result.breakdown.originality,
      },
      theme: 'warm neutrals',
      judge: result.judge,
      body_neutral: result.body_neutral,
      items: items,
    })

    setCoins(result.breakdown.originality)
    setXp(30)

    setRunning(false)
    setElapsed(0)
  }

  useEffect(() => {}, [])

  return (
    <div className="ory-runway-brief">
      {mission ? (
        <>
          <h3>Test Mission</h3>
          <p>Style the Lane</p>
          <p><strong>Theme:</strong> warm neutrals</p>
          {look && (
            <div>
              <h4>Your Look</h4>
              {look.items!.map((item: any) => (
                <div key={item.id}>
                  <span>{item.name}</span> ({item.color})
                </div>
              ))}
              <button onClick={submitRunway} disabled={!running}>
                {running ? 'Walking...' : 'Present on Runway'}
              </button>
            </div>
          )}
          {!look && <p>Pick a look at the mirror first.</p>}
        </>
      ) : (
        <button onClick={acceptMission}>Accept Mission</button>
      )}

      {running && (
        <div>
          <p>Timer: {Math.round(elapsed / 1000)}s</p>
          <p>Cue: Walk the runway</p>
        </div>
      )}

      {rating && (
        <div>
          <h4>Runway Score: {rating.total}/100 ({rating.stars}★)</h4>
          <p>Breakdown:</p>
          <ul>
            <li>Theme: {rating.breakdown.theme}</li>
            <li>Harmony: {rating.breakdown.harmony}</li>
            <li>Occasion: {rating.breakdown.occasion}</li>
            <li>Originality: {rating.breakdown.originality}</li>
          </ul>
          <p>Rewards: +{coins} ORV, +{xp} XP</p>
        </div>
      )}
    </div>
  )
}