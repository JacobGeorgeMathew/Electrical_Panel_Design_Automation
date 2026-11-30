import {readFileSync} from 'node:fs';
import {test,expect,openHarness,pickComponent} from './fixtures';

test('desktop CSP renders pickable labelled geometry using only bundled fonts',async({page,projectId})=>{
  const config=JSON.parse(readFileSync(new URL('../src-tauri/tauri.conf.json',import.meta.url),'utf8'));
  const violations:Array<{directive:string;blocked:string}>=[];
  const fonts:string[]=[];
  await page.exposeFunction('recordDesktopViolation',(entry:{directive:string;blocked:string})=>violations.push(entry));
  await page.addInitScript(()=>document.addEventListener('securitypolicyviolation',e=>{
    void (window as any).recordDesktopViolation({directive:e.effectiveDirective,blocked:e.blockedURI});
  }));
  page.on('request',request=>{if(/\.ttf(?:\?|$)|fonts\.gstatic|unicode-font/i.test(request.url()))fonts.push(request.url());});
  await page.route('**/e2e/harness.html?*',async route=>{
    const response=await route.fetch();
    // Vite injects an inline React-refresh bootstrap absent from the production
    // bundle. Authorize only that development bootstrap with a nonce; retain
    // the release worker/font/connect/default directives verbatim.
    const nonce=crypto.randomUUID().replace(/-/g,'');
    const body=(await response.text()).replace(/<script/g,`<script nonce="${nonce}"`);
    await route.fulfill({response,body,headers:{...response.headers(),
      'Content-Security-Policy':`${config.app.security.csp}; script-src 'self' 'nonce-${nonce}'`}});
  });
  await openHarness(page,projectId);
  // A Suspense-stalled Text renderer leaves the whole scene unpickable even
  // though a WebGL canvas exists. Require the real model to finish loading.
  await pickComponent(page,'QF001');
  expect(fonts.some(url=>url.includes('kenpixel'))).toBe(true);
  const origin=new URL(page.url()).origin;
  expect(fonts.every(url=>new URL(url).origin===origin)).toBe(true);
  expect(violations.filter(v=>v.directive.startsWith('worker-src')||/font|ttf|blob:|unicode/i.test(v.blocked))).toEqual([]);
});
