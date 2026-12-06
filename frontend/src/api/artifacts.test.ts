import {webcrypto} from 'node:crypto';
import {Blob as NodeBlob} from 'node:buffer';
import {afterEach, beforeEach, describe, expect, it, vi} from 'vitest';
import {fetchRevisionSchedule, fetchVerifiedArtifact, managedArtifactPath} from './artifacts';
import type {Artifact} from '../types/api';

const artifact: Artifact = {id:'asset-1', project_revision_id:'R1', status:'READY', type:'CAD_PREVIEW', file_format:'GLB',
  url:'/api/artifacts/asset-1/content', sha256:'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad', byte_size:3};
beforeEach(() => {vi.stubGlobal('crypto', webcrypto); vi.stubGlobal('Blob', NodeBlob);});
afterEach(() => {vi.unstubAllGlobals();});

describe('verified managed downloads', () => {
  it('fetches only managed content and checks the received digest and byte size', async () => {
    const fetch = vi.fn(async () => new Response('abc')); vi.stubGlobal('fetch', fetch);
    const blob = await fetchVerifiedArtifact(artifact, 'R1');
    expect(await blob.text()).toBe('abc');
    expect(fetch.mock.calls[0]).toMatchObject([expect.stringContaining('/api/artifacts/asset-1/content'),
      expect.objectContaining({redirect:'error', credentials:'omit', signal:expect.any(AbortSignal)})]);
  });
  it.each([
    {url:'https://hostile.example/asset.step'}, {url:'file:///private/model.step'},
    {url:'/api/artifacts/other/content'}, {status:'PENDING'}, {project_revision_id:'R2'},
    {sha256:null}, {byte_size:0},
  ])('rejects unavailable, foreign or unverified references: %j', async patch => {
    const fetch = vi.fn(); vi.stubGlobal('fetch', fetch);
    expect(managedArtifactPath({...artifact, ...patch}, 'R1')).toBeNull();
    await expect(fetchVerifiedArtifact({...artifact, ...patch}, 'R1')).rejects.toMatchObject({code:'ARTIFACT_UNAVAILABLE'});
    expect(fetch).not.toHaveBeenCalled();
  });
  it.each(['corrupt', 'abd'])('rejects mismatching content %s', async bytes => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(bytes)));
    await expect(fetchVerifiedArtifact(artifact, 'R1')).rejects.toMatchObject({code:'ARTIFACT_INTEGRITY'});
  });
  it('retains structured integrity failures from the managed endpoint', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response(JSON.stringify({error:{code:'ASSET_CORRUPT', message:'Saved file is corrupt.'}}), {status:409})));
    await expect(fetchVerifiedArtifact(artifact, 'R1')).rejects.toMatchObject({code:'ASSET_CORRUPT', status:409});
  });
  it('requests documentation from the explicit frozen revision endpoint', async () => {
    const fetch = vi.fn(async () => new Response('revision_id,connection_id')); vi.stubGlobal('fetch', fetch);
    expect(await (await fetchRevisionSchedule('P/1','R/2','wire-cut.csv')).text()).toContain('connection_id');
    expect(fetch.mock.calls[0]).toMatchObject([expect.stringContaining('/projects/P%2F1/revisions/R%2F2/wire-cut.csv'),expect.anything()]);
  });
});
