import {sessionLock,sessionWrite} from "./session-write.js";
const SAFE_ERROR_KEYS = Object.freeze({
  auth_invalid_credentials: 'errors.authInvalid',
  auth_rate_limited: 'errors.authRateLimited',
  auth_registration_unavailable: 'errors.authRegistration',
  auth_verification_invalid: 'errors.codeInvalid',
  auth_verification_limited: 'errors.codeLimited',
  auth_verification_restricted: 'errors.codeRestricted',
  auth_verification_unavailable: 'errors.codeUnavailable',
  auth_request_invalid: 'errors.authValidation',
  auth_required: 'errors.authRequired',
  auth_csrf_invalid: 'errors.authCsrf',
  auth_storage_unavailable: 'errors.authUnavailable',
  auth_disabled: 'errors.authUnavailable'
});

async function safeBody(response) {
  try { return await response.json(); } catch { return {}; }
}

export function createAuthClient({fetchImpl = fetch, coordinate=false, onChange = () => {}} = {}) {
  let recovery = false, verification = null;
  let snapshot = Object.freeze({ready:false, enabled:false, session:null, errorKey:null, busy:false});
  const publish = (update, notify=true) => {
    snapshot = Object.freeze({...snapshot, ...update});
    if (notify) onChange(snapshot);
    return snapshot;
  };
  const errorKey = body => {
    const code = body?.detail?.code;
    return typeof code==='string' && Object.hasOwn(SAFE_ERROR_KEYS,code) ? SAFE_ERROR_KEYS[code] : 'errors.authUnknown';
  };
  async function bootstrap() {
    let configured = false;
    recovery = false;
    verification = null;
    try {
      const config = await fetchImpl('/auth-api/config', {headers:{Accept:'application/json'}});
      if (!config.ok) return publish({ready:true,enabled:false,session:null,errorKey:null});
      const value = await safeBody(config);
      if (!value.enabled) return publish({ready:true,enabled:false,session:null,errorKey:null});
      configured = true;
      if (['brevo','local'].includes(value.email_verification)) verification=value.email_verification;
      recovery = value.recovery === 'saved-code-v1';
      const restore = () => fetchImpl('/auth-api/session', {headers:{Accept:'application/json'},cache:'no-store'});
      const current = await (coordinate ? sessionLock(restore) : restore());
      if (current.status === 401) return publish({ready:true,enabled:true,session:null,errorKey:null});
      if (!current.ok) return publish({ready:true,enabled:true,session:null,errorKey:'errors.authUnavailable'});
      return publish({ready:true,enabled:true,session:await safeBody(current),errorKey:null});
    } catch {
      return publish({
        ready:true, enabled:configured, session:null,
        errorKey:configured ? 'errors.authUnavailable' : null
      });
    }
  }
  async function registrationCode(account, lang) {
    const failed={errorKey:'errors.codeUnavailable'};
    if (!snapshot.enabled || !verification || snapshot.busy || snapshot.session) return failed;
    try {
      const response=await fetchImpl('/auth-api/registration-code', {
        method:'POST', cache:'no-store', redirect:'error', signal:AbortSignal.timeout(30000),
        headers:{'Content-Type':'application/json', Accept:'application/json'},
        body:JSON.stringify({account,lang})
      });
      const data=await safeBody(response);
      if (!response.ok) return {errorKey:errorKey(data)};
      if (typeof data?.verification_id!=='string' || !/^[0-9a-f]{32}$/.test(data.verification_id)) return failed;
      if (verification==='brevo') return {id:data.verification_id};
      if (typeof data.preview_code!=='string' || !/^[0-9]{6}$/.test(data.preview_code)) return failed;
      return {id:data.verification_id,preview:data.preview_code};
    } catch { return failed; }
  }
  async function authenticate(mode, payload) {
    if (!snapshot.enabled || snapshot.busy) return false;
    // Keep the current form and one-time challenge in memory for correction.
    const inline=mode==='register' && !!verification;
    publish({busy:true,errorKey:null},!inline);
    try {
      const response = await fetchImpl(`/auth-api/${mode}`, {
        method:'POST', redirect:'error', headers:{'Content-Type':'application/json',Accept:'application/json'},
        body:JSON.stringify(payload)
      });
      const body = await safeBody(response);
      if (!response.ok) { publish({busy:false,errorKey:errorKey(body)},!inline); return false; }
      publish({busy:false,session:body,errorKey:null}); return true;
    } catch {
      publish({busy:false,errorKey:'errors.authUnavailable'},!inline); return false;
    }
  }
  async function logout() {
    if (!snapshot.session || snapshot.busy) return false;
    publish({busy:true,errorKey:null});
    try {
      const prior = snapshot.session;
      const init = {method:'POST', headers:{'X-CSRF-Token':prior.csrf_token}};
      const response = await (coordinate ?
        sessionWrite(prior, '/auth-api/logout', init, () => snapshot.session===prior,
          () => publish({session:null}), fetchImpl) : fetchImpl('/auth-api/logout', init));
      if (!response.ok) { publish({busy:false,errorKey:errorKey(await safeBody(response))}); return false; }
      publish({busy:false,session:null,errorKey:null}); return true;
    } catch {
      publish({busy:false,errorKey:'errors.authUnavailable'}); return false;
    }
  }
  return {
    bootstrap, authenticate, logout, registrationCode,
    get verification() { return verification; },
    get snapshot() { return snapshot; },
    get recovery() { return recovery; },
    get enabled() { return snapshot.enabled; },
    get session() { return snapshot.session; }
  };
}
