// A new tab starts a fresh introduction. Reloads and case switches stay in the same visit.
type Preferences = {'fern-tour':'overview'|'done'; 'fern-theme':'light'|'dark'}

export function preference(key:keyof Preferences) {
  try {return sessionStorage.getItem(key)}
  catch {return null}
}

export function remember<K extends keyof Preferences>(key:K,value:Preferences[K]) {
  try {sessionStorage.setItem(key,value)}
  catch { /* Keep the current screen usable when storage is blocked. */ }
}

export function startsDark() {
  return preference('fern-theme')!=='light'
}

// Reset only on explicit New dispute navigation. Keep the tour dismissal intact.
export function startDispute() {
  remember('fern-theme','dark')
}
