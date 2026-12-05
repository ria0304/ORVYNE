import { useEffect, type RefObject } from 'react'

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'

export function useFocusTrap<T extends HTMLElement>(ref: RefObject<T | null>, active = true) {
  useEffect(() => {
    if (!active) return
    const node = ref.current
    if (!node) return
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null
    const focusable = () => Array.from(node.querySelectorAll<HTMLElement>(FOCUSABLE))
      .filter(element => element.offsetParent !== null || element === document.activeElement)
    const first = focusable()[0]
    ;(first ?? node).focus()
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key !== 'Tab') return
      const items = focusable()
      if (!items.length) {
        event.preventDefault()
        node.focus()
        return
      }
      const head = items[0]
      const tail = items[items.length - 1]
      const outside = !node.contains(document.activeElement)
      if (event.shiftKey && (document.activeElement === head || outside)) {
        event.preventDefault()
        tail.focus()
      } else if (!event.shiftKey && (document.activeElement === tail || outside)) {
        event.preventDefault()
        head.focus()
      }
    }
    node.addEventListener('keydown', onKeyDown)
    return () => {
      node.removeEventListener('keydown', onKeyDown)
      previous?.focus()
    }
  }, [active, ref])
}
