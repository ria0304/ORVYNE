import { describe, expect, it } from 'vitest'
import { normalizeLunaCommand, parseLunaCommand } from './lunaCommands'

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
