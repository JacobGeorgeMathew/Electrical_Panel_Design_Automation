import { API_BASE } from './config';
import { invoke, isTauri } from '@tauri-apps/api/core';

const desktopErrors: Record<string, string> = {
  PROFILE_ALREADY_OPEN: 'This PanelFlow profile is already open. Close the other window, then retry.',
  PROFILE_LOCK_UNAVAILABLE: 'PanelFlow could not lock its profile. Check the application data directory permissions, then retry.',
  BACKEND_PORT_COLLISION: 'Port 8731 is already in use. Close the other PanelFlow profile, development backend, or service, then retry.',
  BACKEND_START_FAILED: 'PanelFlow could not start its packaged backend. Check the local launch log, then retry.',
  BACKEND_EXITED: 'The packaged backend stopped. Close PanelFlow and relaunch it to reconnect.',
};

export const DESKTOP_API = 'http://127.0.0.1:8731/api';
const backendIdentityError = 'PanelFlow could not verify ownership of the service on port 8731.';
let verifiedDesktop = false;

export function requireVerifiedDesktop() {
  if (!verifiedDesktop) throw new Error(backendIdentityError);
}

const setupMessages: Record<string, string> = {
  PROFILE_REQUIRED: 'Database setup is required. Open a terminal, run the AppImage with db setup, then restart PanelFlow.',
  PROFILE_INVALID: 'The desktop profile is invalid. Run the AppImage with db status to check it.',
  PROFILE_PERMISSIONS_INVALID: 'The desktop profile requires owner-only permissions. Run the AppImage with db status to check it.',
  DATABASE_PROFILE_MISMATCH: 'The connected database belongs to a different profile. Check the configured database before reopening projects.',
  DATABASE_SETUP_INCOMPLETE: 'Database setup is incomplete. Run the AppImage with db setup again.',
  DATABASE_SCHEMA_INCOMPATIBLE: 'The database schema is incompatible with this release. Check the release setup instructions.',
  DATABASE_UNAVAILABLE: 'PostgreSQL is unavailable. Check the service and the desktop profile, then retry.',
  RUNTIME_ROLE_UNSAFE: 'The PostgreSQL runtime login has administrative privileges or owns database objects. Use the restricted runtime login.',
  RUNTIME_GRANTS_INVALID: 'The PostgreSQL runtime login has incorrect grants. Check the roles and rerun packaged setup.',
  CATALOG_SETUP_INCOMPLETE: 'Required Distribution Board catalog data is missing. Rerun packaged database setup.',
  ASSET_ROOT_UNAVAILABLE: 'The profile asset directory is unavailable. Check its location and permissions.',
  ASSET_ROOT_PERMISSIONS_INVALID: 'The profile asset directory requires owner-only permissions.',
  ASSET_PROFILE_MISMATCH: 'The asset directory belongs to a different profile. Restore the matching asset directory before retrying.',
  ASSET_INTEGRITY_FAILED: 'A required catalog asset is missing or corrupt. Run the AppImage with db verify to check the profile.',
};

export async function waitForBackend(timeoutMs=30000,signal?:AbortSignal) {
  const start=Date.now();
  const desktop = isTauri();
  if (desktop) verifiedDesktop = false;
  const launch = () => invoke<string | null>('desktop_launch').catch((error: unknown) => {
    const code = typeof error === 'string' ? error : '';
    throw new Error(Object.prototype.hasOwnProperty.call(desktopErrors, code)
      ? desktopErrors[code] : desktopErrors.BACKEND_START_FAILED);
  });
  const proof = desktop ? await launch() : null;
  const healthBase=(proof ? DESKTOP_API : API_BASE).replace(/\/api\/?$/,'');
  let reachedBackend=false;
  let setupMessage: string | undefined;
  while(Date.now()-start<timeoutMs){
    if(signal?.aborted)throw new Error('Connection cancelled.');
    if (proof && await launch() !== proof) throw new Error(backendIdentityError);
    const controller=new AbortController();
    const abort=()=>controller.abort();
    signal?.addEventListener('abort',abort,{once:true});
    const timer=setTimeout(abort,1500);
    try{
      const response=await fetch(healthBase+'/ready',{signal:controller.signal, cache:'no-store', redirect:'error'});
      if (proof && response.headers.get('X-Panel-Desktop') !== proof) throw new Error(backendIdentityError);
      reachedBackend=true;
      if(response.ok){
        if (proof) verifiedDesktop = true;
        return;
      }
      const {code} = await response.json();
      setupMessage = typeof code === 'string' && Object.prototype.hasOwnProperty.call(setupMessages, code)
        ? setupMessages[code] : undefined;
      if (setupMessage && code !== 'DATABASE_UNAVAILABLE') break;
    }catch(error){
      if (error instanceof Error && error.message === backendIdentityError) throw error;
    }finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
    await new Promise(resolve=>setTimeout(resolve,300));
  }
  throw new Error(setupMessage ?? (reachedBackend?'The API is running, but PostgreSQL is unavailable or application migrations are required.':'The design API did not become available.'));
}
