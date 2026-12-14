import * as THREE from 'three'

/**
 * Walk-to-waypoint beacon (extracted from WorldCanvas, Priority 7): a soft
 * gold ring + light column so "Guide me" points at an actual spot in the
 * world rather than only narrating it. Hidden once the player is basically
 * standing on the target.
 */
export class WaypointBeacon {
  readonly group = new THREE.Group()
  private readonly ring: THREE.Mesh
  private readonly beam: THREE.Mesh

  constructor() {
    this.group.name = 'waypoint-beacon'
    this.ring = new THREE.Mesh(
      new THREE.TorusGeometry(0.85, 0.06, 8, 40),
      new THREE.MeshBasicMaterial({ color: 0xd8b98a, transparent: true, opacity: 0.85, depthWrite: false }),
    )
    this.ring.rotation.x = -Math.PI / 2
    this.beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.05, 0.05, 4.4, 8, 1, true),
      new THREE.MeshBasicMaterial({ color: 0xd8b98a, transparent: true, opacity: 0.32, depthWrite: false }),
    )
    this.beam.position.y = 2.2
    this.group.add(this.ring, this.beam)
    this.group.visible = false
  }

  /** Show/hide + pulse for this frame. `active` = play mode with a target. */
  update(
    active: boolean,
    target: { x: number; z: number } | null,
    player: { x: number; z: number },
    elapsed: number,
  ): void {
    if (!active || !target) {
      this.group.visible = false
      return
    }
    const distance = Math.hypot(player.x - target.x, player.z - target.z)
    this.group.visible = distance > 2.2
    if (!this.group.visible) return
    this.group.position.set(target.x, 0.06, target.z)
    const pulse = 1 + Math.sin(elapsed * 2.4) * 0.08
    this.ring.scale.setScalar(pulse)
    const beamMaterial = this.beam.material as THREE.MeshBasicMaterial
    beamMaterial.opacity = 0.22 + (Math.sin(elapsed * 2.4) * 0.5 + 0.5) * 0.18
  }

  dispose(): void {
    this.ring.geometry.dispose()
    ;(this.ring.material as THREE.Material).dispose()
    this.beam.geometry.dispose()
    ;(this.beam.material as THREE.Material).dispose()
  }
}
