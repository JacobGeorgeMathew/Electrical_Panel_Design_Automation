import type {PhysicalComponent, Position3D} from '../../types/pdm';

/** PDM mm, XY centre pivot, local mounting-face Z. No angle normalization.
 * Mathematical support does not imply catalog permission to mount/route. */
export const supportedRotations = [-90, 0, 90, 180] as const;
export const geometryToleranceMm = 1e-6;

export function localToEnclosure(component: PhysicalComponent, point: Position3D): Position3D {
  const angle = component.rotation_deg ?? 0;
  const pairs: Record<number, [number, number]> = {'-90':[0,-1], 0:[1,0], 90:[0,1], 180:[-1,0]};
  if (!supportedRotations.includes(angle as typeof supportedRotations[number]))
    throw new Error('Unsupported orientation; expected -90, 0, 90 or 180 degrees about Z.');
  if (![...Object.values(point), ...Object.values(component.position), component.width, component.height, component.depth].every(Number.isFinite)
    || Math.min(component.width, component.height, component.depth) <= 0) throw new Error('Invalid finite device geometry.');
  const [co, si] = pairs[angle];
  const x = point.x-component.width/2, y = point.y-component.height/2;
  return {x:component.position.x+component.width/2+co*x-si*y,
    y:component.position.y+component.height/2+si*x+co*y, z:component.position.z+point.z};
}

export function transformedBox(component: PhysicalComponent, lower: Position3D, upper: Position3D): Position3D[] {
  return [lower.x,upper.x].flatMap(x => [lower.y,upper.y].flatMap(y => [lower.z,upper.z].map(z => localToEnclosure(component,{x,y,z}))));
}

export function boundsOf(points: Position3D[]) {
  return {x0:Math.min(...points.map(p=>p.x)),x1:Math.max(...points.map(p=>p.x)),
    y0:Math.min(...points.map(p=>p.y)),y1:Math.max(...points.map(p=>p.y)),
    z0:Math.min(...points.map(p=>p.z)),z1:Math.max(...points.map(p=>p.z))};
}

export function componentCorners(component: PhysicalComponent) {
  return transformedBox(component,{x:0,y:0,z:0},{x:component.width,y:component.height,z:component.depth});
}

export function componentBounds(component: PhysicalComponent) { return boundsOf(componentCorners(component)); }

export function terminalAnchor(component: PhysicalComponent, id: string) {
  const point = component.terminals.find(t=>t.id===id);
  if (!point) throw new Error('Terminal is missing.');
  return localToEnclosure(component,{x:point.x,y:point.y,z:point.z});
}
