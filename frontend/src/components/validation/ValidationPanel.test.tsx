import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import {expect, it, vi} from 'vitest';
import {useProjectStore} from '../../stores/projectStore';
import {ValidationPanel} from './ValidationPanel';
import {fetchValidation} from '../../api/client';

vi.mock('../../api/client', async importOriginal => ({
  ...await importOriginal<typeof import('../../api/client')>(), fetchValidation: vi.fn(),
}));

(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true;

it('an empty physical violation list cannot imply complete engineering approval', () => {
  const previous = useProjectStore.getState();
  useProjectStore.setState({pdm: {enclosure_width: 800, enclosure_height: 1200,
    enclosure_depth: 300, validation_results: []} as any});
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    act(() => root.render(<ValidationPanel/>));
    expect(host.textContent).toContain('Required engineering checks may remain unresolved');
    expect(host.textContent).toContain('does not authorize publication');
    expect(host.textContent).toContain('No violations reported by the implemented physical checks');
    expect(host.textContent).not.toContain('All Design Constraints Passed');
    expect(host.textContent).toContain('Thermal screening: UNRESOLVED');
    expect(host.textContent).toContain('Temperature estimate unavailable');
    expect(host.textContent).toContain('Nominal catalog lossUnavailable');
  } finally {
    act(() => root.unmount());
    useProjectStore.setState(previous, true);
  }
});

it('shows saved missing-data reasons and assumptions using the current revision only', async () => {
  const previous = useProjectStore.getState();
  useProjectStore.setState({projectId: 'p', currentRevisionId: 'rev-1', pdm: {
    enclosure_width: 800, enclosure_height: 1200, enclosure_depth: 300,
    total_heat_loss_watts: 0, validation_results: []} as any});
  vi.mocked(fetchValidation).mockResolvedValue({project_id: 'p', revision_id: 'rev-1', thermal_screen: {
    status: 'UNRESOLVED', catalog_loss_subtotal_w: null,
    unresolved: [{code: 'MISSING_LOAD', reference_id: 'breaker-1', message: 'Actual current is missing.'}],
    assumptions: ['No current-squared scaling is enabled.'],
  }} as any);
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    await act(async () => root.render(<ValidationPanel/>));
    expect(fetchValidation).toHaveBeenCalledWith('p', expect.any(AbortSignal));
    expect(host.textContent).toContain('breaker-1: Actual current is missing.');
    expect(host.textContent).toContain('No current-squared scaling');
    expect(host.textContent).toContain('Matched catalog loss subtotal: unavailable');
    expect(host.textContent).toContain('0.000000 W/L');
    expect(host.textContent).toContain('Thermal screening: UNRESOLVED');
  } finally {
    act(() => root.unmount());
    useProjectStore.setState(previous, true);
    vi.clearAllMocks();
  }
});

it.each(['different-revision', 'error'])('does not show a thermal result from %s', async kind => {
  const previous = useProjectStore.getState();
  useProjectStore.setState({projectId: 'p', currentRevisionId: 'rev-1', pdm: {
    enclosure_width: 800, enclosure_height: 1200, enclosure_depth: 300,
    validation_results: []} as any});
  if (kind === 'error') vi.mocked(fetchValidation).mockRejectedValue(new Error('network error'));
  else vi.mocked(fetchValidation).mockResolvedValue({project_id: 'p', revision_id: 'rev-other',
    thermal_screen: {assumptions: ['WRONG REVISION DATA']}} as any);
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    await act(async () => root.render(<ValidationPanel/>));
    expect(host.textContent).toContain('Thermal screening: UNRESOLVED');
    expect(host.textContent).not.toContain('WRONG REVISION DATA');
    expect(host.textContent).toContain(kind === 'error' ? 'could not be loaded' : 'displayed revision are unavailable');
  } finally {
    act(() => root.unmount());
    useProjectStore.setState(previous, true);
    vi.clearAllMocks();
  }
});

it('ignores a late response after switching projects', async () => {
  const previous = useProjectStore.getState();
  let resolveOld!: (value: any) => void;
  vi.mocked(fetchValidation).mockImplementationOnce(() => new Promise(resolve => {resolveOld = resolve;}));
  vi.mocked(fetchValidation).mockRejectedValueOnce(new Error('unavailable'));
  useProjectStore.setState({projectId: 'old', currentRevisionId: 'rev-old', pdm: {
    enclosure_width: 800, enclosure_height: 1200, enclosure_depth: 300,
    validation_results: []} as any});
  const host = document.createElement('div');
  const root = createRoot(host);
  try {
    await act(async () => root.render(<ValidationPanel/>));
    const oldSignal = vi.mocked(fetchValidation).mock.calls[0][1];
    await act(async () => {useProjectStore.setState({projectId: 'new', currentRevisionId: 'rev-new'});});
    expect(oldSignal?.aborted).toBe(true);
    await act(async () => resolveOld({project_id: 'old', revision_id: 'rev-old',
      thermal_screen: {assumptions: ['STALE THERMAL DETAILS']}}));
    expect(host.textContent).not.toContain('STALE THERMAL DETAILS');
    expect(host.textContent).toContain('Thermal screening: UNRESOLVED');
    expect(host.textContent).toContain('could not be loaded');
  } finally {
    act(() => root.unmount());
    useProjectStore.setState(previous, true);
    vi.clearAllMocks();
  }
});
