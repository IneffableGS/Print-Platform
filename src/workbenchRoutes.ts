export const LOGIN_PATH = '/login';
export const ANALYTICS_ALIAS_PATH = '/analytics';
/** Legacy「合同文件」入口；重定向到验收台账归档文件视图。 */
export const CONTRACTS_ALIAS_PATH = '/contracts';

export type WorkbenchTab =
  | 'visual'
  | 'reconciliation'
  | 'batch'
  | 'settings'
  | 'methodology'
  | 'roadmap';

/** Resource paths for workbench views. `/` is the comparison workspace. */
export const TAB_PATH: Record<WorkbenchTab, string> = {
  visual: '/',
  reconciliation: '/verification-records',
  batch: '/batch-jobs',
  settings: '/settings',
  methodology: '/guides',
  roadmap: '/roadmap',
};

const PATH_TAB = new Map<string, WorkbenchTab>([
  ...(Object.entries(TAB_PATH) as [WorkbenchTab, string][]).map(
    ([tab, path]): [string, WorkbenchTab] => [path, tab]
  ),
  [ANALYTICS_ALIAS_PATH, 'reconciliation'],
  [CONTRACTS_ALIAS_PATH, 'reconciliation'],
]);

export function normalizePath(pathname: string): string {
  const raw = (pathname || '/').split('?')[0].split('#')[0];
  if (raw.length > 1 && raw.endsWith('/')) return raw.slice(0, -1);
  return raw || '/';
}

export function tabFromPath(pathname: string): WorkbenchTab | null {
  return PATH_TAB.get(normalizePath(pathname)) ?? null;
}

export function isAnalyticsAliasPath(pathname: string): boolean {
  return normalizePath(pathname) === ANALYTICS_ALIAS_PATH;
}

export function isContractsAliasPath(pathname: string): boolean {
  return normalizePath(pathname) === CONTRACTS_ALIAS_PATH;
}

/** Unauthenticated entry is always `/login`. Unknown paths fall back to `/` after login. */
export function initialWorkbenchPath(hasSession: boolean): string {
  if (typeof window === 'undefined') return hasSession ? '/' : LOGIN_PATH;
  const path = normalizePath(window.location.pathname);
  if (!hasSession) {
    if (path !== LOGIN_PATH) {
      window.history.replaceState({ path: LOGIN_PATH }, '', LOGIN_PATH);
    }
    return LOGIN_PATH;
  }
  if (path === LOGIN_PATH || tabFromPath(path) === null) {
    window.history.replaceState({ path: '/' }, '', '/');
    return '/';
  }
  return path;
}
