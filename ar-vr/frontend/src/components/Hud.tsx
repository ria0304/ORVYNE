import type { Dispatch, SetStateAction } from 'react'
import type { InventorySlot } from '../hooks/useHUD'

export function Hotbar({ selectedSlot, setSelectedSlot, inventory, setInventory }: {
  selectedSlot: number
  setSelectedSlot: (slot: number) => void
  inventory: InventorySlot[]
  setInventory: Dispatch<SetStateAction<InventorySlot[]>>
}) {
  return (
    <div className="ory-hotbar">
      {inventory.map((item, i) => (
        <button
          key={i}
          type="button"
          className="ory-hotbar-slot"
          data-selected={i === selectedSlot}
          aria-label={`Hotbar slot ${i + 1}${item ? `: ${item.id}` : ': empty'}`}
          aria-pressed={i === selectedSlot}
          title={item ? `${item.label} ×${item.quantity} (right-click to clear)` : `Slot ${i + 1}`}
          onClick={() => setSelectedSlot(i)}
          onContextMenu={e => {
            e.preventDefault()
            setInventory(inv => inv.map((v, j) => (j === i ? null : v)))
          }}
        >
          {item ? item.icon : '▢'}
          {item && item.quantity > 1 && <span className="ory-hotbar-qty">×{item.quantity}</span>}
          <span className="ory-hotbar-key">{i + 1}</span>
        </button>
      ))}
    </div>
  )
}

export function PerspectiveIndicator({ perspective }: { perspective: 'first' | 'third' }) {
  return (
    <div className="ory-perspective-pill">
      {perspective === 'first' ? 'First-Person' : 'Third-Person'}
    </div>
  )
}
