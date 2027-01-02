import { describe, expect, it } from 'vitest'
import {
  applyObjectTransforms, createEditorState, duplicateSelection, fromSceneDocument, groupSelection, makeObject, redo,
  selectInBounds, selectObject, setObjectField, snapValue, toSceneDocument, transformSelection,
  undo, ungroupSelection, deleteSelection, copySelection, pasteClipboard,
} from './editor'

const object = (x: number, z = 0) => makeObject('sofa-modern', 'Sofa', { x, y: 0, z })

describe('editor transforms and snapping', () => {
  it('snaps values to the grid', () => {
    expect(snapValue(0.37, 0.25)).toBe(0.25)
    expect(snapValue(0.38, 0.25)).toBe(0.5)
    expect(snapValue(1.2, 0)).toBe(1.2)
  })

  it('moves only the selected object and snaps its position', () => {
    const a = object(0)
    const b = object(2)
    let state = createEditorState([a, b])
    state = selectObject(state, a.id)
    state = transformSelection(state, 'position', { x: 0.37 })
    expect(state.objects[0].position.x).toBe(0.25)
    expect(state.objects[1].position.x).toBe(2)
  })

  it('never scales below the minimum', () => {
    const a = object(0)
    let state = selectObject(createEditorState([a]), a.id)
    state = transformSelection(state, 'scale', { x: -5 })
    expect(state.objects[0].scale.x).toBe(0.05)
  })

  it('does not move locked objects', () => {
    const a = { ...object(0), locked: true }
    let state = selectObject(createEditorState([a]), a.id)
    state = transformSelection(state, 'position', { x: 1 })
    expect(state.objects[0].position.x).toBe(0)
  })
})

describe('gizmo commits', () => {
  it('applies final transforms for several objects as one undo step', () => {
    const a = object(0)
    const b = object(2)
    let state = createEditorState([a, b])
    const history = state.past.length
    state = applyObjectTransforms(state, {
      [a.id]: { position: { x: 3, y: 0, z: 1 } },
      [b.id]: { rotation: { x: 0, y: 90, z: 0 } },
    })
    expect(state.past.length).toBe(history + 1)
    expect(state.objects[0].position).toEqual({ x: 3, y: 0, z: 1 })
    expect(state.objects[1].rotation.y).toBe(90)
    state = undo(state)
    expect(state.objects[0].position.x).toBe(0)
    expect(state.objects[1].rotation.y).toBe(0)
  })
})

describe('selection', () => {
  it('supports additive selection and marquee bounds', () => {
    const a = object(0)
    const b = object(5)
    let state = createEditorState([a, b])
    state = selectObject(state, a.id)
    state = selectObject(state, b.id, true)
    expect(state.selection).toEqual([a.id, b.id])
    state = selectInBounds(state, { x: -1, y: -1, z: -1 }, { x: 1, y: 1, z: 1 })
    expect(state.selection).toEqual([a.id])
  })
})

describe('history', () => {
  it('undoes and redoes a transform', () => {
    const a = object(0)
    let state = selectObject(createEditorState([a]), a.id)
    state = transformSelection(state, 'position', { x: 1 })
    const moved = state.objects[0].position.x
    state = undo(state)
    expect(state.objects[0].position.x).toBe(0)
    state = redo(state)
    expect(state.objects[0].position.x).toBe(moved)
  })

  it('caps history growth', () => {
    const a = object(0)
    let state = selectObject(createEditorState([a]), a.id)
    for (let i = 0; i < 80; i += 1) state = transformSelection(state, 'rotation', { y: 1 })
    expect(state.past.length).toBeLessThanOrEqual(50)
  })
})

describe('clipboard and groups', () => {
  it('copies, pastes and offsets the pasted objects', () => {
    const a = object(0)
    let state = copySelection(selectObject(createEditorState([a]), a.id))
    state = pasteClipboard(state)
    expect(state.objects).toHaveLength(2)
    expect(state.objects[1].position.x).toBe(1)
    expect(state.objects[1].id).not.toBe(a.id)
  })

  it('duplicates a selection', () => {
    const a = object(0)
    const state = duplicateSelection(selectObject(createEditorState([a]), a.id))
    expect(state.objects).toHaveLength(2)
    expect(state.selection).toEqual([state.objects[1].id])
  })

  it('groups and ungroups selected objects', () => {
    const a = object(0)
    const b = object(2)
    let state = createEditorState([a, b])
    state = selectObject(selectObject(state, a.id), b.id, true)
    state = groupSelection(state, 'Living set')
    expect(state.groups).toHaveLength(1)
    expect(state.objects.every(entry => entry.groupId === state.groups[0].id)).toBe(true)
    state = ungroupSelection(state)
    expect(state.groups).toHaveLength(0)
    expect(state.objects.every(entry => entry.groupId === null)).toBe(true)
  })

  it('deletes selected objects', () => {
    const a = object(0)
    const b = object(2)
    let state = selectObject(createEditorState([a, b]), a.id)
    state = deleteSelection(state)
    expect(state.objects.map(entry => entry.id)).toEqual([b.id])
  })
})

describe('scene document round trip', () => {
  it('exports the gateway scene schema and restores it', () => {
    const a = object(1.23456, 2)
    let state = selectObject(createEditorState([a]), a.id)
    state = setObjectField(state, a.id, 'name', 'Corner sofa')
    const document = toSceneDocument(state)
    expect(document.objects[0].asset_id).toBe('sofa-modern')
    expect(document.objects[0].position.x).toBe(1.235)
    expect(document.objects[0].label).toBe('Corner sofa')

    const restored = fromSceneDocument(document)
    expect(restored.objects).toHaveLength(1)
    expect(restored.objects[0].assetId).toBe('sofa-modern')
    expect(restored.objects[0].name).toBe('Corner sofa')
  })

  it('omits hidden objects from the saved document', () => {
    const a = object(0)
    const b = object(2)
    let state = createEditorState([a, b])
    state = setObjectField(state, b.id, 'visible', false)
    expect(toSceneDocument(state).objects).toHaveLength(1)
  })
})
