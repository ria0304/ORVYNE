/**
 * Resolve with the promise's value, or with `fallback` after `ms`.
 *
 * Used where a slow optional service must never block a core interaction:
 * the caller gets a usable fallback and the original promise is left to
 * settle on its own.
 */
export function withTimeout<T>(promise: Promise<T>, ms: number, fallback: T): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<T>(resolve => {
    timer = setTimeout(() => resolve(fallback), ms)
  })
  return Promise.race([promise, timeout]).finally(() => clearTimeout(timer))
}
