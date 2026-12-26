import { useCallback, useEffect, useState } from 'react'
import type { VehicleSessionInfo } from '../runtime/gameGateway'
import { useGameRuntime } from '../runtime/useGameRuntime'
import {
  isAboard, isVehicleFull, normalizeFleetId, seatSlotLabel, seatSlots,
  vehicleActionLabel, vehicleStatusLabel,
} from '../../lib/sharedRides'

const DEFAULT_FLEET_ID = 'lane-shuttle'

export function SharedRidesSection({ playerPos }: { playerPos?: { x: number; z: number } }) {
  const gw = useGameRuntime().gateway
  const [vehicles, setVehicles] = useState<VehicleSessionInfo[]>([])
  const [fleetId, setFleetId] = useState(DEFAULT_FLEET_ID)
  const [busyId, setBusyId] = useState('')
  const [status, setStatus] = useState('')
  const [error, setError] = useState('')
  const [garage, setGarage] = useState<{ vehicle_id: string; nickname: string; model_type: string; primary_color: string; trim_color: string; is_active: boolean }[]>([])

  const refresh = useCallback(async () => {
    try {
      const [rows, myGarage] = await Promise.all([
        gw.vehicles.listShared(),
        gw.vehicles.getGarage().catch(() => []),
      ])
      setVehicles(rows)
      setGarage(myGarage)
      setError('')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Shared rides could not be loaded.')
    }
  }, [gw])

  useEffect(() => {
    void refresh()
    const timer = globalThis.setInterval(() => { void refresh() }, 4000)
    return () => globalThis.clearInterval(timer)
  }, [refresh])

  const act = async (vehicleId: string, action: 'enter' | 'exit', vehicle?: VehicleSessionInfo) => {
    setBusyId(vehicleId)
    setError('')
    const snap = vehicle?.position && vehicle.position.length === 3
      ? { x: vehicle.position[0], z: vehicle.position[2], yaw: vehicle.yaw ?? 0 }
      : { x: playerPos?.x ?? 0, z: playerPos?.z ?? 0, yaw: 0 }
    try {
      await gw.vehicles.postSession(action, snap, vehicleId)
      await refresh()
      setStatus(action === 'exit' ? `Stepped out of ${vehicleId}.` : `Your seat in ${vehicleId} is held.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That ride request was refused.')
    } finally {
      setBusyId('')
    }
  }

  const startOrJoin = () => {
    const id = normalizeFleetId(fleetId)
    if (!id) {
      setError('Enter a vehicle id such as lane-shuttle.')
      return
    }
    void act(id, 'enter')
  }

  return (
    <section className="ory-presence" aria-label="Shared rides">
      <h3 className="ory-mission-season">Shared rides</h3>
      <p className="ory-lead">
        Every shared car has one driver wheel and three passenger seats. The server decides who drives,
        hands the wheel to the next rider when the driver steps out, and parks the car when the last seat empties.
      </p>
      <div className="ory-row">
        <label>
          <span className="ory-note">Vehicle id </span>
          <input
            aria-label="Shared vehicle id"
            value={fleetId}
            maxLength={64}
            onChange={event => setFleetId(event.target.value)}
            onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); startOrJoin() } }}
          />
        </label>
        <button
          type="button"
          className="ory-btn ory-btn--primary"
          disabled={busyId !== ''}
          onClick={startOrJoin}
        >
          {busyId === normalizeFleetId(fleetId) ? 'Finding a seat…' : 'Start or join ride'}
        </button>
      </div>
      {status && <p className="ory-note" role="status">{status}</p>}
      {error && <p className="ory-error" role="alert">{error}</p>}
      {vehicles.length === 0 && (
        <p className="ory-note">No shared rides are out yet. Start one above and a neighbour can take the passenger seat.</p>
      )}
      {vehicles.map(vehicle => {
        const vehicleId = vehicle.vehicle_id ?? 'shared-vehicle'
        const aboard = isAboard(vehicle)
        const full = isVehicleFull(vehicle)
        const rowBusy = busyId === vehicleId
        return (
          <div className="ory-event-card" key={vehicleId} aria-label={`Shared vehicle ${vehicleId}`}>
            <strong>{vehicleId}</strong>
            <p className="ory-note">{vehicleStatusLabel(vehicle)}</p>
            <ul aria-label={`Seats in ${vehicleId}`}>
              {seatSlots(vehicle).map(slot => (
                <li key={slot.seat} className="ory-note">{seatSlotLabel(slot)}</li>
              ))}
            </ul>
            <div className="ory-row">
              {aboard ? (
                <button
                  type="button"
                  className="ory-btn ory-btn--ghost"
                  disabled={rowBusy}
                  onClick={() => void act(vehicleId, 'exit', vehicle)}
                >
                  {vehicleActionLabel(vehicle)}
                </button>
              ) : (
                <button
                  type="button"
                  className="ory-btn ory-btn--primary"
                  disabled={rowBusy || full}
                  onClick={() => void act(vehicleId, 'enter', vehicle)}
                >
                  {vehicleActionLabel(vehicle)}
                </button>
              )}
              {(vehicle.parking_zone || vehicle.park_valid === false) && (
                <span className="ory-note">
                  {vehicle.park_valid === false ? 'Parking out of zone — will snap on exit' : `Parking · ${vehicle.parking_zone}`}
                </span>
              )}
            </div>
          </div>
        )
      })}

      {garage.length > 0 && (
        <>
          <h4 className="ory-mission-season">My garage</h4>
          {garage.map(item => (
            <div key={item.vehicle_id} className="ory-row">
              <span>
                <strong>{item.nickname}</strong> ({item.model_type})
                {item.is_active ? ' · Active' : ''}
              </span>
              <input
                type="color"
                value={item.primary_color}
                aria-label={`Paint colour for ${item.nickname}`}
                onChange={e => {
                  const color = e.target.value
                  void gw.vehicles.customiseVehicle(item.vehicle_id, { primary_color: color }).then(() => refresh())
                }}
              />
              {!item.is_active && (
                <button
                  type="button"
                  className="ory-btn ory-btn--ghost"
                  onClick={() => void gw.vehicles.customiseVehicle(item.vehicle_id, { is_active: true }).then(() => refresh())}
                >
                  Set active
                </button>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  )
}
