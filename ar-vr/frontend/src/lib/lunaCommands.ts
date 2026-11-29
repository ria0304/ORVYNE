export type LunaCommandIntent =
  | 'follow'
  | 'stay'
  | 'closer'
  | 'wardrobe'
  | 'studio'
  | 'help'
  | 'status'
  | 'unknown'

const stripPoliteness = (value: string) => {
  let text = value
  for (let i = 0; i < 2; i += 1) {
    text = text
      .replace(/^(?:please|can you|could you|would you)\s+/, '')
      .replace(/\s+(?:please|thanks|thank you)$/, '')
  }
  return text
}

export const normalizeLunaCommand = (text: string) => stripPoliteness(
  text.toLowerCase().trim().replace(/[?!.,;:]+$/g, '').replace(/\s+/g, ' '),
)

export function parseLunaCommand(text: string): LunaCommandIntent {
  const value = normalizeLunaCommand(text)
  if (!value) return 'unknown'
  if (/^(?:follow|follow me|following|start following|start following me)$/.test(value)) return 'follow'
  if (/^(?:stay|stay here|stop|stop following|stop following me|wait here)$/.test(value)) return 'stay'
  if (value === 'come closer') return 'closer'
  if (/^(?:wardrobe|open wardrobe|open my wardrobe|show wardrobe|show my wardrobe|list wardrobe)$/.test(value)) return 'wardrobe'
  if (/^(?:go to studio|take me to studio|go to the studio|(?:go to|take me to) (?:the )?(?:jewelry|jewellery) studio)$/.test(value)) return 'studio'
  if (/^(?:help|what can you do|what are you|what do you do)$/.test(value)) return 'help'
  if (/^(?:status|where are you|what is your battery|what is your zone)$/.test(value)) return 'status'
  return 'unknown'
}
