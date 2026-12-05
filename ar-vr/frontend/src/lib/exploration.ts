export interface ExplorationProgress {
  visited: number
  total: number
  percent: number
}

export function markRoomVisited(visited: readonly string[], roomId: string | null | undefined): string[] {
  if (!roomId) return [...visited]
  if (visited.includes(roomId)) return [...visited]
  return [...visited, roomId]
}

export function isRoomDiscovered(visited: readonly string[], roomId: string, currentRoomId?: string | null): boolean {
  return roomId === currentRoomId || visited.includes(roomId)
}

export function explorationProgress(roomIds: readonly string[], visited: readonly string[]): ExplorationProgress {
  const total = roomIds.length
  const visitedCount = roomIds.filter(id => visited.includes(id)).length
  return {
    visited: visitedCount,
    total,
    percent: total === 0 ? 0 : Math.round((visitedCount / total) * 100),
  }
}

export function nextRoomToExplore(
  graph: Readonly<Record<string, string[]>>,
  currentRoomId: string | null | undefined,
  visited: readonly string[],
): string | null {
  if (!currentRoomId) return null
  const queue = [currentRoomId]
  const seen = new Set([currentRoomId])
  while (queue.length) {
    const roomId = queue.shift()!
    for (const neighbour of graph[roomId] ?? []) {
      if (seen.has(neighbour)) continue
      seen.add(neighbour)
      if (!visited.includes(neighbour)) return neighbour
      queue.push(neighbour)
    }
  }
  return null
}

export function normaliseVisitedRooms(value: unknown): string[] {
  if (!Array.isArray(value)) return []
  const rooms: string[] = []
  for (const entry of value) {
    if (typeof entry !== 'string') continue
    const roomId = entry.trim().slice(0, 120)
    if (roomId && !rooms.includes(roomId)) rooms.push(roomId)
  }
  return rooms.slice(0, 200)
}
