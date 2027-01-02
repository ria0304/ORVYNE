import { describe, expect, it } from 'vitest'
import {
  ECHO_MAX_DISTANCE, EchoLayer, EchoSampler, MAX_VISIBLE_ECHOES, activityEmote,
  echoOutfitToPieces, echoPoseAt, type EchoView,
} from './echoes'

const frame = (t: number, x: number, z: number, yaw = 0) => ({ t, x, y: 0, z, yaw })

function echo(id: string, x: number, z: number, outfit: EchoView['outfit'] = []): EchoView {
  return {
    echo_id: id,
    anchor_id: 'lane:fountain',
    district: 'lane',
    activity_id: 'dance',
    pose_keyframes: [frame(0, x, z), frame(4, x + 1, z, 0.5)],
    outfit,
    age_seconds: 120,
    age_label: '2 minutes ago',
    owner_label: 'A resident',
    mine: false,
  }
}

describe('echo rendering caps and fallback', () => {
  it('caps visible ghosts to the nearest N even when more are present', () => {
    const layer = new EchoLayer(true)
    const echoes = Array.from({ length: 14 }, (_, index) => echo(`e${index}`, index * 0.5, 0))
    layer.sync(echoes)
    expect(layer.size).toBe(14)
    layer.update(0.016, 0, { x: 0, z: 0 }, 'high')
    expect(layer.visibleIds().length).toBe(MAX_VISIBLE_ECHOES)
    layer.dispose()
  })

  it('culls ghosts beyond the distance budget', () => {
    const layer = new EchoLayer(true)
    layer.sync([echo('far', ECHO_MAX_DISTANCE + 5, 0), echo('near', 2, 0)])
    layer.update(0.016, 0, { x: 0, z: 0 }, 'high')
    expect(layer.visibleIds()).toEqual(['near'])
    layer.dispose()
  })

  it('draws a marker fallback with no avatar pipeline', () => {
    const layer = new EchoLayer(true)
    layer.sync([echo('solo', 1, 1)])
    const marker = layer.group.getObjectByName('echo-marker:solo')
    expect(marker).toBeTruthy()
    layer.update(0.016, 0, { x: 0, z: 0 }, 'high')
    expect(marker?.visible).toBe(true)
    layer.dispose()
  })

  it('reports the nearest echo within interact range only', () => {
    const layer = new EchoLayer(true)
    layer.sync([echo('near', 1.5, 0), echo('mid', 8, 0)])
    expect(layer.nearest({ x: 0, z: 0 }, 3.4)?.echo_id).toBe('near')
    expect(layer.nearest({ x: 0, z: 0 }, 0.5)).toBeNull()
    layer.dispose()
  })

  it('removes ghosts that disappear from the snapshot', () => {
    const layer = new EchoLayer(true)
    layer.sync([echo('a', 1, 0), echo('b', 2, 0)])
    layer.sync([echo('a', 1, 0)])
    expect(layer.size).toBe(1)
    layer.dispose()
  })
})

describe('echo pose + outfit helpers', () => {
  it('interpolates keyframes and wraps the loop', () => {
    const frames = [frame(0, 0, 0, 0), frame(4, 4, 0, Math.PI)]
    expect(echoPoseAt(frames, 2).x).toBeCloseTo(2)
    expect(echoPoseAt(frames, 3.9).x).toBeCloseTo(3.9, 1)
    expect(echoPoseAt(frames, 6).x).toBeCloseTo(2)
  })

  it('maps recorded item ids to avatar garment pieces', () => {
    const pieces = echoOutfitToPieces({
      outfit: [
        { item_id: 'mall:a', slot: 'top', category: 'clothing', name: 'Top', color: '#123456' },
        { item_id: 'mall:b', slot: 'bottom', category: 'clothing', name: 'Jeans' },
      ],
      jewellery: [{ item_id: 'mall:c', slot: 'necklace', category: 'jewellery', name: 'Chain' }],
    })
    expect(pieces.map(piece => piece.kind)).toEqual(['top', 'bottom', 'accessory'])
    expect(pieces[0].color).toBe('#123456')
  })

  it('picks an emote from the recorded activity', () => {
    expect(activityEmote('dance')).toBe('dance')
    expect(activityEmote('high_five')).toBe('wave')
    expect(activityEmote('linger')).toBe('pose')
  })
})

describe('echo sampler contract', () => {
  it('bounds samples to the low-rate interval and max length', () => {
    const sampler = new EchoSampler(0.5, 8)
    sampler.start(10)
    for (let t = 10; t <= 22; t += 0.1) sampler.sample(t, { x: t, y: 0, z: 0, yaw: 0 })
    const frames = sampler.framesForUpload()
    expect(frames.length).toBeLessThanOrEqual(16)
    expect(frames[0].t).toBe(0)
    expect(frames[frames.length - 1].t).toBeLessThanOrEqual(8)
  })

  it('returns no frames before sampling starts', () => {
    const sampler = new EchoSampler()
    expect(sampler.framesForUpload()).toEqual([])
  })
})
