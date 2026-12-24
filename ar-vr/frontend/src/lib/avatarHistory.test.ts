import { describe, expect, it } from 'vitest'
import { withManualAvatarSpec } from './avatarModel'
import { emptyAvatarHistory, recordAvatarHistory, redoAvatarHistory, undoAvatarHistory } from './avatarHistory'

describe('avatar history', () => {
  const base = withManualAvatarSpec(null, {})
  const taller = withManualAvatarSpec(base, { height_m: 1.9 })
  const wider = withManualAvatarSpec(taller, { build: 1.2 })

  it('undoes and redoes edits in order', () => {
    let history = emptyAvatarHistory()
    history = recordAvatarHistory(history, base)
    history = recordAvatarHistory(history, taller)
    const undone = undoAvatarHistory(history, wider)
    expect(undone.spec.body.build).toBe(taller.body.build)
    expect(undone.spec.body.height_m).toBe(1.9)
    const undoneAgain = undoAvatarHistory(undone.history, undone.spec)
    expect(undoneAgain.spec.body.height_m).toBe(base.body.height_m)
    const redone = redoAvatarHistory(undoneAgain.history, undoneAgain.spec)
    expect(redone.spec.body.height_m).toBe(1.9)
  })

  it('drops the redo branch after a new edit', () => {
    let history = emptyAvatarHistory()
    history = recordAvatarHistory(history, base)
    const undone = undoAvatarHistory(history, taller)
    expect(undone.history.future).toHaveLength(1)
    const branched = recordAvatarHistory(undone.history, undone.spec)
    expect(branched.future).toHaveLength(0)
  })

  it('is a no-op at the ends', () => {
    const empty = emptyAvatarHistory()
    expect(undoAvatarHistory(empty, base).spec).toBe(base)
    expect(redoAvatarHistory(empty, base).spec).toBe(base)
  })
})
