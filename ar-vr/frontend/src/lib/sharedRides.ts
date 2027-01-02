export interface SharedVehicleLike {
  vehicle_id?: string
  role?: 'driver' | 'passenger' | null
  driver_user_id?: string | null
  parked?: boolean
  seats?: Record<string, number>
  occupant_count?: number
  capacity?: number
}

export interface SeatSlot {
  seat: number
  user_id: string | null
  role: 'driver' | 'passenger' | 'empty'
}

export function normalizeFleetId(raw: string): string {
  return (raw || '').trim().toLowerCase().replace(/[^a-z0-9_-]/g, '').slice(0, 64)
}

export function seatSlots(vehicle: SharedVehicleLike): SeatSlot[] {
  const capacity = Math.max(1, Math.min(8, Math.trunc(vehicle.capacity ?? 4)))
  const bySeat = new Map<number, string>()
  for (const [userId, index] of Object.entries(vehicle.seats ?? {})) {
    if (!userId || !Number.isInteger(index) || index < 0 || index >= capacity || bySeat.has(index)) continue
    bySeat.set(index, userId)
  }
  if (vehicle.driver_user_id && ![...bySeat.values()].includes(vehicle.driver_user_id)) {
    bySeat.set(0, vehicle.driver_user_id)
  }
  return Array.from({ length: capacity }, (_, seat) => {
    const userId = bySeat.get(seat) ?? null
    return {
      seat,
      user_id: userId,
      role: userId ? (seat === 0 && userId === vehicle.driver_user_id ? 'driver' : 'passenger') : 'empty',
    }
  })
}

export function isAboard(vehicle: SharedVehicleLike): boolean {
  return vehicle.role === 'driver' || vehicle.role === 'passenger'
}

export function isVehicleFull(vehicle: SharedVehicleLike): boolean {
  const capacity = Math.max(1, Math.min(8, Math.trunc(vehicle.capacity ?? 4)))
  return (vehicle.occupant_count ?? 0) >= capacity
}

export function vehicleActionLabel(vehicle: SharedVehicleLike): string {
  if (vehicle.role === 'driver') return 'Step out and hand over wheel'
  if (vehicle.role === 'passenger') return 'Leave seat'
  if (isVehicleFull(vehicle)) return 'Vehicle full'
  if (vehicle.parked || !vehicle.driver_user_id) return 'Take the wheel'
  return 'Take a passenger seat'
}

export function shortUserId(userId: string): string {
  return userId.length > 10 ? `${userId.slice(0, 10)}…` : userId
}

export function seatSlotLabel(slot: SeatSlot): string {
  if (slot.seat === 0) {
    return slot.user_id ? `Driver seat · ${shortUserId(slot.user_id)}` : 'Driver seat · open'
  }
  return slot.user_id
    ? `Passenger seat ${slot.seat} · ${shortUserId(slot.user_id)}`
    : `Passenger seat ${slot.seat} · open`
}

export function vehicleStatusLabel(vehicle: SharedVehicleLike): string {
  const capacity = Math.max(1, Math.min(8, Math.trunc(vehicle.capacity ?? 4)))
  const count = Math.max(0, Math.min(capacity, vehicle.occupant_count ?? 0))
  const motion = vehicle.parked ? 'Parked' : 'On the road'
  const role = vehicle.role === 'driver'
    ? 'you hold the wheel'
    : vehicle.role === 'passenger'
      ? 'you are riding passenger'
      : 'you are on foot'
  return `${motion} · ${count}/${capacity} seats · ${role}`
}
