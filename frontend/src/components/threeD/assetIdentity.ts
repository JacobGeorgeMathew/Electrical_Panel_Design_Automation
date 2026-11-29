import type { Object3D } from 'three';

/** Resolve glTF extras without using transient mesh/face ordinals. */
export function assetObjectId(object: Pick<Object3D, 'userData' | 'parent'>): string | null {
  let current: Pick<Object3D, 'userData' | 'parent'> | null = object;
  while (current) {
    for (const key of ['object_id', 'pdm_component_id']) {
      const value = current.userData[key];
      if (typeof value === 'string' && value.length > 0) return value;
    }
    current = current.parent;
  }
  return null;
}
