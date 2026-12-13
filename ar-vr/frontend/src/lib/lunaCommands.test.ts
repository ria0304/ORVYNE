import { describe, expect, it } from 'vitest'
import { normalizeLunaCommand, parseCompoundFollowUp, parseLunaCommand, parseLunaNavigation } from './lunaCommands'
import { DESTINATIONS } from './worldDestinations'

describe('parseLunaCommand', () => {
  it('understands polite and punctuated follow requests', () => {
    expect(parseLunaCommand('Please follow me?')).toBe('follow')
    expect(parseLunaCommand('follow')).toBe('follow')
    expect(parseLunaCommand('start following me')).toBe('follow')
  })

  it('understands polite stay requests', () => {
    expect(parseLunaCommand('stay here please')).toBe('stay')
    expect(parseLunaCommand('Can you stop following?')).toBe('stay')
    expect(parseLunaCommand('wait here')).toBe('stay')
  })

  it('maps supported questions and integrations', () => {
    expect(parseLunaCommand('where are you?')).toBe('status')
    expect(parseLunaCommand('What can you do!')).toBe('help')
    expect(parseLunaCommand('show my wardrobe')).toBe('wardrobe')
    expect(parseLunaCommand('take me to the jewellery studio')).toBe('studio')
  })

  it('maps navigation and outfit-match commands', () => {
    expect(parseLunaCommand('come home')).toBe('come_home')
    expect(parseLunaCommand('take me home please')).toBe('come_home')
    expect(parseLunaCommand('go shopping')).toBe('go_shopping')
    expect(parseLunaCommand('find a match')).toBe('find_match')
  })

  it('keeps unsupported movement requests distinct from actual commands', () => {
    expect(parseLunaCommand('can you come closer')).toBe('closer')
    expect(parseLunaCommand('gibberish')).toBe('unknown')
    expect(parseLunaCommand('')).toBe('unknown')
    expect(normalizeLunaCommand('  PLEASE   status!!  ')).toBe('status')
  })

  it('understands in-reach interaction requests', () => {
    expect(parseLunaCommand('interact')).toBe('interact')
    expect(parseLunaCommand('use that')).toBe('interact')
    expect(parseLunaCommand('open the door')).toBe('interact')
    expect(parseLunaCommand('say hello')).toBe('interact')
    expect(parseLunaCommand('please greet them')).toBe('interact')
    expect(parseLunaCommand('talk to her')).toBe('interact')
    // Navigation still wins for place requests.
    expect(parseLunaCommand('go to the museum')).toBe('navigate')
  })

  it('recognises two-step follow-ups', () => {
    expect(parseCompoundFollowUp('take me to the museum then say hello')).toBe('interact')
    expect(parseCompoundFollowUp('go to the beach and then interact')).toBe('interact')
    expect(parseCompoundFollowUp('take me to the museum')).toBeNull()
    expect(parseCompoundFollowUp('take me to the museum then follow me')).toBeNull()
    expect(parseCompoundFollowUp('interact')).toBeNull()
  })

  it('understands briefing requests', () => {
    expect(parseLunaCommand('brief me')).toBe('briefing')
    expect(parseLunaCommand("what's on today?")).toBe('briefing')
    expect(parseLunaCommand('plan my day')).toBe('briefing')
  })

  it('accepts canonical intent tokens and bare command words', () => {
    expect(parseLunaCommand('come_home')).toBe('come_home')
    expect(parseLunaCommand('go_shopping')).toBe('go_shopping')
    expect(parseLunaCommand('find_match')).toBe('find_match')
    expect(parseLunaCommand('closer')).toBe('closer')
    expect(parseLunaCommand('studio')).toBe('studio')
  })
})

describe('parseLunaNavigation', () => {
  it('classifies generic go-to requests as navigation', () => {
    expect(parseLunaCommand('go to the museum')).toBe('navigate')
    expect(parseLunaCommand('take me to the beach')).toBe('navigate')
    // Specific commands keep priority.
    expect(parseLunaCommand('go to studio')).toBe('studio')
    expect(parseLunaCommand('take me home')).toBe('come_home')
  })

  it('resolves a destination by id, prefix or word overlap', () => {
    expect(parseLunaNavigation('go to orvyne-museum', DESTINATIONS)?.destinationId).toBe('orvyne-museum')
    const beach = parseLunaNavigation('take me to the beach', DESTINATIONS)
    expect(beach?.destinationId).toBe('orvyne-beach')
    expect(parseLunaNavigation('walk to the museum', DESTINATIONS)?.destinationId).toBe('orvyne-museum')
  })

  it('returns null for unknown places and non-navigation text', () => {
    expect(parseLunaNavigation('go to atlantis', DESTINATIONS)).toBeNull()
    expect(parseLunaNavigation('follow me', DESTINATIONS)).toBeNull()
  })
})
