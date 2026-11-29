import {ApiError, request} from './client';
import type {Artifact} from '../types/api';

export const listArtifacts = (projectId: string, signal?: AbortSignal) =>
  request<Artifact[]>(`/projects/${encodeURIComponent(projectId)}/artifacts`, {signal});

/** Only server-owned generated assets, never arbitrary URLs or storage keys. */
export function managedArtifactPath(artifact: Artifact, revisionId: string): string | null {
  const path = `/api/artifacts/${encodeURIComponent(artifact.id)}/content`;
  return artifact.status === 'READY' && artifact.project_revision_id === revisionId &&
    artifact.url === path && /^[a-f0-9]{64}$/.test(artifact.sha256 || '') &&
    Number.isSafeInteger(artifact.byte_size) && artifact.byte_size! > 0 ? path.slice(4) : null;
}

export async function fetchVerifiedArtifact(artifact: Artifact, revisionId: string, signal?: AbortSignal) {
  const path = managedArtifactPath(artifact, revisionId);
  if (!path) throw new ApiError('A verified managed artifact for this revision is required.', 409, 'ARTIFACT_UNAVAILABLE');
  // The content endpoint verifies the managed file again. Check the received bytes
  // too, before offering a browser download; redirects are rejected by request().
  const blob = await request<Blob>(path, {signal}, 90000, 'blob');
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', await blob.arrayBuffer())))
    .map(value => value.toString(16).padStart(2, '0')).join('');
  if (blob.size !== artifact.byte_size || digest !== artifact.sha256)
    throw new ApiError('Artifact bytes do not match the saved hash and size.', 409, 'ARTIFACT_INTEGRITY');
  return blob;
}

export type ScheduleFormat = 'bom.csv'|'parts-schedule'|'wiring-schedule'|'wire-cut.csv';
export const fetchRevisionSchedule = (projectId: string, revisionId: string, format: ScheduleFormat, signal?: AbortSignal) =>
  request<Blob>(`/projects/${encodeURIComponent(projectId)}/revisions/${encodeURIComponent(revisionId)}/${format}`,
    {signal}, 90000, 'blob');

export function artifactScope(artifact: Artifact): string {
  if (artifact.file_format === 'STEP') return 'Exact bounded native geometry; engineering approval not established.';
  if (artifact.file_format === 'GLB') return 'Tessellated preview; not exact CAD or manufacturing evidence.';
  if (artifact.type === 'FREECAD_SCRIPT') return 'Saved script; native execution requires separate verification.';
  if (artifact.type === 'CAD_ASSEMBLY') return 'Bounded assembly declaration; native kernel validation is separate.';
  if (['PDF','SVG'].includes(artifact.file_format)) return 'Frozen prototype drawing; envelope dimensions, not manufacturing detail. Printed source revision may precede restore/import.';
  return 'Saved revision evidence; not manufacturing or standards certification.';
}
