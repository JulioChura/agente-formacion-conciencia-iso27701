// Sesión del Agente G1. Clave propia (g1_pims_token) para no chocar con la sesión de revisión humana
// de la plataforma multiagente (sessionStorage['pims_token']) cuando se sirve bajo /g1-app/.
// En standalone (base '/') se lee una única vez la clave histórica 'pims_token' y se migra.
const TOKEN_KEY = 'g1_pims_token';
const USER_KEY = 'g1_pims_user';
const LEGACY_TOKEN_KEY = 'pims_token';
const LEGACY_USER_KEY = 'pims_user';
const STANDALONE = (import.meta.env.BASE_URL || '/') === '/';

function migrateLegacy() {
  if (!STANDALONE || localStorage.getItem(TOKEN_KEY)) return;
  const legacy = localStorage.getItem(LEGACY_TOKEN_KEY);
  if (!legacy) return;
  localStorage.setItem(TOKEN_KEY, legacy);
  const legacyUser = localStorage.getItem(LEGACY_USER_KEY);
  if (legacyUser) localStorage.setItem(USER_KEY, legacyUser);
  localStorage.removeItem(LEGACY_TOKEN_KEY);
  localStorage.removeItem(LEGACY_USER_KEY);
}
migrateLegacy();

export const session = {
  getToken: () => localStorage.getItem(TOKEN_KEY),
  getUserRaw: () => localStorage.getItem(USER_KEY),
  set(token, user) {
    localStorage.setItem(TOKEN_KEY, token);
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  setUser(user) {
    localStorage.setItem(USER_KEY, JSON.stringify(user));
  },
  clear() {
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
  },
};

// Ruta absoluta dentro de la app respetando la base de Vite ('/' o '/g1-app/').
export function appPath(path) {
  const base = import.meta.env.BASE_URL || '/';
  return base.replace(/\/$/, '') + (path.startsWith('/') ? path : `/${path}`);
}
