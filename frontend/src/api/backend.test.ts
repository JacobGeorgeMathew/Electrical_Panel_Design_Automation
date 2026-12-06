import { afterEach, beforeEach, expect, it, vi } from 'vitest';

const tauri = vi.hoisted(() => ({ invoke: vi.fn(), isTauri: vi.fn(() => true) }));
vi.mock('@tauri-apps/api/core', () => tauri);
const proof = 'e'.repeat(64);

beforeEach(() => {
  vi.resetModules();
  tauri.invoke.mockReset().mockResolvedValue(proof);
});
afterEach(() => { vi.unstubAllGlobals(); vi.unstubAllEnvs(); });

it('makes no HTTP request when the desktop did not acquire the listener', async () => {
  tauri.invoke.mockRejectedValue('BACKEND_PORT_COLLISION');
  const fetch = vi.fn();
  vi.stubGlobal('fetch', fetch);
  const { waitForBackend } = await import('./backend');
  await expect(waitForBackend()).rejects.toThrow('Port 8731 is already in use');
  expect(fetch).not.toHaveBeenCalled();
});

it('rejects successful readiness from a listener without the launch proof', async () => {
  const fetch = vi.fn().mockResolvedValue(new Response('{"status":"READY"}'));
  vi.stubGlobal('fetch', fetch);
  const { waitForBackend } = await import('./backend');
  await expect(waitForBackend()).rejects.toThrow('verify ownership');
  expect(fetch).toHaveBeenCalledOnce();
});

it('allows a packaged mutation only after the owned backend has reported readiness', async () => {
  vi.stubEnv('PROD', true);
  vi.stubEnv('VITE_API_BASE', 'http://localhost:3400/api');
  tauri.invoke.mockImplementation(async (command: string) => command === 'desktop_launch' ? proof : 'a'.repeat(64));
  const fetch = vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/ready')) return new Response('{}', { headers: {'X-Panel-Desktop': proof} });
    if (url.endsWith('/local-session')) return new Response(JSON.stringify({token: 'b'.repeat(64)}));
    return new Response('{}');
  });
  vi.stubGlobal('fetch', fetch);
  const { request } = await import('./client');
  await expect(request('/projects', {method: 'POST'})).rejects.toThrow('unavailable');
  expect(fetch).not.toHaveBeenCalled();
  const { waitForBackend } = await import('./backend');
  await waitForBackend();
  await request('/projects', {method: 'POST'});
  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    'http://127.0.0.1:8731/ready', 'http://127.0.0.1:8731/api/local-session', 'http://127.0.0.1:8731/api/projects',
  ]);
});
