import {useEffect, useRef, useState} from 'react';
import {ApiError, fetchNativeCadCapability, fetchRevision, startCadJob, type NativeCadCapability} from '../../api/client';
import {artifactScope, fetchRevisionSchedule, fetchVerifiedArtifact, listArtifacts, managedArtifactPath, type ScheduleFormat} from '../../api/artifacts';
import {useProjectStore} from '../../stores/projectStore';
import type {Artifact, DesignPackage} from '../../types/api';
import {AssemblyHierarchy} from './AssemblyHierarchy';
import {downloadFile} from './useWorkspaceCommands';

const schedules: {format:ScheduleFormat; label:string; extension:string}[] = [
  {format:'bom.csv', label:'BOM · CSV', extension:'bom.csv'},
  {format:'parts-schedule', label:'Parts schedule · JSON', extension:'parts.json'},
  {format:'wiring-schedule', label:'Terminal & wiring schedule · JSON', extension:'wiring.json'},
  {format:'wire-cut.csv', label:'Provisional wire cuts · CSV', extension:'wire-cut.csv'},
];
const message = (error: unknown) => error instanceof ApiError ? `${error.code}: ${error.message}`
  : error instanceof Error ? error.message : String(error);

export function ArtifactPanel() {
  const {projectId, viewedRevisionId, currentRevisionId} = useProjectStore();
  const revisionId = viewedRevisionId || currentRevisionId;
  const [native, setNative] = useState<NativeCadCapability | null>(null);
  const [checking, setChecking] = useState(true);
  const [nativeError, setNativeError] = useState(false);
  const [verification, setVerification] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    void fetchNativeCadCapability(verification > 0, controller.signal)
      .then(result => {if (!controller.signal.aborted) setNative(result);})
      .catch(() => {if (!controller.signal.aborted) setNativeError(true);})
      .finally(() => {if (!controller.signal.aborted) setChecking(false);});
    return () => controller.abort();
  }, [verification]);
  const nativeStatus = <div>
    <p role="status">{checking ? 'Checking native CAD…' : nativeError
      ? 'Could not check native CAD. Retry verification.' : native?.message}
      {!checking && !nativeError && native?.action && ` ${native.action}`}</p>
    <button className="workspace-button" disabled={checking} onClick={() => {
      setChecking(true); setNativeError(false); setVerification(value => value + 1);
    }}>Verify native CAD</button>
  </div>;
  return revisionId ? <RevisionArtifacts key={`${projectId}:${revisionId}`} projectId={projectId} revisionId={revisionId}
    nativeStatus={nativeStatus} nativeAvailable={!checking && !nativeError && native?.status === 'AVAILABLE'}/>
    : <section className="documentation-view"><h1>CAD jobs & documentation</h1>{nativeStatus}<p>No published revision. Save and publish a supported design before exporting.</p></section>;
}

function RevisionArtifacts({projectId, revisionId, nativeStatus, nativeAvailable}:
    {projectId:string; revisionId:string; nativeStatus:React.ReactNode; nativeAvailable:boolean}) {
  const state = useProjectStore();
  const [design, setDesign] = useState<DesignPackage | null>(null);
  const [artifacts, setArtifacts] = useState<Artifact[]>([]);
  const [refresh, setRefresh] = useState(0), [loaded, setLoaded] = useState(false);
  const [error, setError] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const lifetime = useRef<AbortController>();
  useEffect(() => {
    const controller = new AbortController(); lifetime.current = controller;
    return () => controller.abort();
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    setLoaded(false);
    void Promise.all([fetchRevision(projectId, revisionId, controller.signal), listArtifacts(projectId, controller.signal)])
      .then(([saved, rows]) => {
        if (controller.signal.aborted || !current()) return;
        if (saved.revision_id !== revisionId) throw new Error('Revision response does not match the requested output.');
        const owned = rows.filter(a => a.project_revision_id === revisionId);
        setDesign(saved); setArtifacts(owned); setLoaded(true);
        // Refresh viewer metadata only; never install generated CAD/PDM geometry.
        useProjectStore.setState({artifacts:owned});
      }).catch(e => {if (!controller.signal.aborted) setError(message(e));});
    return () => controller.abort();
  }, [projectId, revisionId, refresh, state.lockVersion]);
  useEffect(() => {
    if (!loaded || !artifacts.some(a => a.status === 'PENDING')) return;
    const timer = setTimeout(() => setRefresh(n => n + 1), 2000);
    return () => clearTimeout(timer);
  }, [loaded, artifacts]);

  // Both unmount and a store context switch fence late async downloads/jobs.
  const current = () => {
    const live = useProjectStore.getState();
    return !lifetime.current?.signal.aborted && live.projectId === projectId &&
      (live.viewedRevisionId || live.currentRevisionId) === revisionId;
  };
  const run = async (action: (signal:AbortSignal) => Promise<void>) => {
    if (busy || !current()) return;
    setBusy(true); setError(null);
    try {await action(lifetime.current!.signal);}
    catch (e) {if (current()) setError(message(e));}
    finally {if (current()) setBusy(false);}
  };
  const requestJob = (format:'GLB'|'STEP') => void run(async () => {
    const job = await startCadJob(projectId, useProjectStore.getState().lockVersion, format, revisionId);
    if (!current()) return;
    if (job.project_revision_id !== revisionId) throw new Error('CAD job returned a different revision.');
    setRefresh(n => n + 1);
  });
  const filename = (extension:string) => `panel-r${design?.revision_no}-${revisionId}-${extension}`;
  const pending = artifacts.some(a => a.status === 'PENDING');
  const assembly = artifacts.some(a => a.type === 'CAD_ASSEMBLY' && a.generator_version === 'panel-assembly-1' && managedArtifactPath(a, revisionId));
  const violations = !!design?.validation_errors.length || !!design?.pdm.validation_results?.length;
  const frozen = loaded && design?.output_status === 'COMPLETE' && !!design.output_manifest;
  const unavailable = busy || state.isLoadingProject || state.isSaving || !loaded;
  const previewAllowed = frozen && !design?.is_stale && !design?.is_version_incompatible && !violations;
  const exactAllowed = frozen && assembly && !violations;
  return <section className="documentation-view artifact-panel" aria-label="CAD jobs and documentation">
    <h1>CAD jobs & documentation</h1>
    <label>Output revision <select aria-label="Output revision" value={revisionId}
      disabled={busy || state.isLoadingProject || state.hasUnsavedChanges || !!state.pendingRecovery}
      onChange={event => void state.viewRevision(event.target.value)}>
      {!state.revisions.some(r => r.id === revisionId) && <option value={revisionId}>r{state.currentRevisionNo} · {revisionId}</option>}
      {state.revisions.map(r => <option key={r.id} value={r.id}>r{r.revision_no} · {r.id}</option>)}
    </select></label>
    <p>Saved revision <strong>r{design?.revision_no ?? state.currentRevisionNo} · {revisionId}</strong>. Downloads use frozen outputs; working edits are separate.</p>
    {state.viewedRevisionId && <button className="workspace-button" disabled={busy} onClick={() => void state.returnToDocument()}>Return to working draft</button>}
    <p>Prototype DB only. Engineering approval and manufacturing or standards certification are not established by export. Wire and cut lengths are provisional; missing sizing, manufacturer and allowance evidence remains unresolved.</p>
    {design && <p>Saved physical validation: {violations ? 'recorded violations; new CAD jobs disabled' : 'no recorded violations; not a complete engineering approval'}.</p>}
    {design?.is_version_incompatible && <p role="status">GENERATOR_VERSION_UNAVAILABLE: Historical generator compatibility differs. Original saved downloads remain available; preview regeneration is disabled. Exact STEP requires a compatible saved assembly and native worker.</p>}
    {design?.output_status === 'MISSING_OUTPUTS' && <p role="status">REVISION_OUTPUT_MISSING: Missing frozen outputs: {design.missing_outputs.join(', ')}. Explicit compatibility conversion is required; opening this panel never regenerates history.</p>}
    {error && <p role="alert">{error}</p>}
    <button className="workspace-button" disabled={busy} onClick={() => {setError(null);setRefresh(n => n + 1);}}>Refresh artifact states</button>
    {!loaded && <p role="status">Loading verified revision outputs…</p>}
    <h2>Bounded assembly hierarchy</h2>
    <p>Saved PDM objects in enclosure millimetres. Selection follows stable IDs in the displayed views; objects absent from that PDM cannot be selected.</p>
    <AssemblyHierarchy model={design?.pdm ?? null}/>
    <h2>CAD jobs</h2>
    {nativeStatus}
    <button className="workspace-button" disabled={unavailable || pending || !exactAllowed || !nativeAvailable}
      title="Requires complete frozen outputs, a verified compatible assembly, zero saved physical violations and an available native worker."
      onClick={() => requestJob('STEP')}>Request saved revision · STEP</button>
    <button className="workspace-button" disabled={unavailable || pending || !previewAllowed}
      title="Preview generation requires a current compatible revision with complete outputs and zero saved physical violations."
      onClick={() => requestJob('GLB')}>Request saved revision · GLB preview</button>
    <button className="workspace-button" disabled title="Project geometry import is unsupported. The backend accepts only catalog STEP imports into a new draft model version with a confirmed millimetre origin and explicit catalog model identity; this workspace has no catalog import capability context.">Import STEP unavailable</button>
    <h2>Managed artifacts</h2>
    {!artifacts.length && loaded && <p>No artifacts for this revision.</p>}
    <ul className="artifact-list">{artifacts.map(artifact => <li key={artifact.id}>
      <strong>{artifact.type || 'Artifact'} · {artifact.file_format} · {artifact.status}</strong>
      <p>r{design?.revision_no} · {artifact.project_revision_id} · {artifact.generator_name} {artifact.generator_version}</p>
      <p>{artifactScope(artifact)}</p>
      {artifact.error && <p role="alert">{artifact.error.code}: {artifact.error.message}</p>}
      {artifact.sha256 && <small>SHA-256 {artifact.sha256} · {artifact.byte_size} bytes</small>}
      <button className="workspace-button" disabled={unavailable || !managedArtifactPath(artifact, revisionId)}
        onClick={() => void run(async signal => {
          const blob = await fetchVerifiedArtifact(artifact, revisionId, signal);
          if (current()) downloadFile(blob, filename(`${artifact.type || artifact.id}.${artifact.file_format.toLowerCase()}`));
        })}>Download {artifact.type || 'artifact'} · {artifact.file_format}</button>
    </li>)}</ul>
    <h2>Frozen documentation exports</h2>
    <p>PDF/SVG drawings are listed as managed artifacts above. Schedules use verified frozen revision snapshots. Provisional wire cuts retain blockers and do not release a manufacturing cut list.</p>
    {schedules.map(({format, label, extension}) => <button key={format} className="workspace-button"
      disabled={unavailable || !frozen} onClick={() => void run(async signal => {
        const blob = await fetchRevisionSchedule(projectId, revisionId, format, signal);
        if (current()) downloadFile(blob, filename(extension));
      })}>{label}</button>)}
  </section>;
}
