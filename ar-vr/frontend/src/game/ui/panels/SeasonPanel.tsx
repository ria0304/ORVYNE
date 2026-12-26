import { BreakdownBars, Swatches } from './shared'
import { useEffect, useState } from 'react'
import { itemsToLook } from '../../net/styleApi'
import type { QuizQuestion, SeasonResult } from '../../net/styleApi'
import { useGameRuntime } from '../../runtime/useGameRuntime'
import type { Look } from '../../state/types'

export function SeasonPanel({ onSay, onWearLook }: { onSay: (line: string) => void; onWearLook: (look: Look) => void }) {
  const gw = useGameRuntime().gateway
  const [saved, setSaved] = useState<SeasonResult | null>(null)
  const [questions, setQuestions] = useState<QuizQuestion[] | null>(null)
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [result, setResult] = useState<SeasonResult | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let active = true
    gw.style.getColourSeason()
      .then(next => { if (active && next.season) setSaved(next) })
      .catch(() => undefined)
    return () => { active = false }
  }, [])

  const start = async () => {
    setBusy(true); setError('')
    try {
      const quiz = await gw.style.getColourQuiz()
      setQuestions(quiz.questions)
      setAnswers({})
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Quiz unavailable.')
    } finally { setBusy(false) }
  }

  const submit = async () => {
    setBusy(true); setError('')
    try {
      const next = await gw.style.submitColourQuiz(answers)
      setResult(next)
      setSaved(next)
      onSay(next.luna_line ?? `Your season is ${next.label ?? next.season}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not score the quiz.')
    } finally { setBusy(false) }
  }

  const shown = result ?? saved
  return (
    <div className="ory-style-panel">
      <p className="ory-lead">Six questions, one palette. Luna tints wardrobe suggestions and her advice to your colour season.</p>
      {error && <p className="ory-error" role="alert">{error}</p>}
      {shown?.season && !questions && (
        <section className="ory-style-result">
          <p className="ory-eyebrow">Your season</p>
          <h3>{shown.label} — {shown.tagline}</h3>
          <p>{shown.description}</p>
          <Swatches colours={shown.palette} size={34} />
          <p className="ory-note">Avoid: {shown.avoid}</p>
          <p className="ory-note">{shown.luna_tip}</p>
          {shown.scores && (
            <BreakdownBars rows={Object.entries(shown.scores).map(([k, v]) => ({ label: k, score: Number(v), max: 12 }))} />
          )}
          {shown.suggested_looks && shown.suggested_looks.length > 0 && (
            <>
              <h3 className="ory-mission-season">Looks Luna suggests for you</h3>
              {shown.suggested_looks.map(look => (
                <div key={look.id} className="ory-style-rank-row">
                  <span><strong>{look.name}</strong> <small>{look.palette_match}% in palette</small></span>
                  <button type="button" className="ory-btn ory-btn--ghost" onClick={() => onWearLook(itemsToLook(look.id, look.name, look.note, look.items))}>Wear</button>
                </div>
              ))}
            </>
          )}
        </section>
      )}
      {questions && !result && (
        <form onSubmit={event => { event.preventDefault(); void submit() }}>
          {questions.map(question => (
            <fieldset key={question.id} className="ory-quiz-q">
              <legend>{question.question}</legend>
              {question.options.map(option => (
                <label key={option.id} className={`ory-quiz-option${answers[question.id] === option.id ? ' active' : ''}`}>
                  <input
                    type="radio" name={question.id} value={option.id}
                    checked={answers[question.id] === option.id}
                    onChange={() => setAnswers(prev => ({ ...prev, [question.id]: option.id }))}
                  />
                  <Swatches colours={option.swatches} size={18} />
                  <span>{option.label}</span>
                </label>
              ))}
            </fieldset>
          ))}
          <div className="ory-drawer-actions">
            <button type="button" className="ory-btn ory-btn--ghost" onClick={() => setQuestions(null)}>Not now</button>
            <button type="submit" className="ory-btn ory-btn--primary" disabled={busy || Object.keys(answers).length < questions.length}>
              {busy ? 'Reading your palette…' : 'Reveal my season'}
            </button>
          </div>
        </form>
      )}
      {!questions && (
        <div className="ory-drawer-actions">
          <button type="button" className="ory-btn ory-btn--primary" disabled={busy} onClick={() => void start()}>
            {saved?.season ? 'Retake the quiz' : 'Take the Colour Season Quiz'}
          </button>
        </div>
      )}
    </div>
  )
}
