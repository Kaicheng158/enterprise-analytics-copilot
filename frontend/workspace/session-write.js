// The server rotates CSRF on every session restore, including a sibling tab's.
export async function sessionLock(action) {
  const locks = globalThis.navigator?.locks;
  return locks ? locks.request("eac-workspace-session", action) : action();
}

export function sessionWrite(session, path, init, valid, changed, fetchImpl=fetch) {
  if (init.method!=="POST" || !(path==="/auth-api/logout" || path==="/auth-api/recovery/manage" || path.startsWith("/product-api/"))) {
    throw Error("Unexpected write destination");
  }
  return sessionLock(async () => {
    if (!valid()) throw new DOMException("Selection changed","AbortError");
    const response = await fetchImpl("/auth-api/session", {
      credentials:"same-origin",cache:"no-store",signal:init.signal
    });
    const fresh = response.ok ? await response.json() : null;
    if (!valid()) throw new DOMException("Selection changed","AbortError");
    if (!fresh?.session_id || !fresh.user?.user_id || fresh.session_id!==session.session_id ||
        fresh.user.user_id!==session.user.user_id || !fresh.csrf_token) {
      changed();
      throw Error("Session could not be verified");
    }
    // A transport error after this point has an unknown outcome. Never replay.
    return fetchImpl(path, {...init, credentials:"same-origin",cache:"no-store",
      headers:{...init.headers,"X-CSRF-Token":fresh.csrf_token}});
  });
}
