import { useCallback, useEffect, useState } from 'react';

export type PageId = 'home' | 'history' | 'insights' | 'styles' | 'library' | 'settings' | 'mobile';

export const ROUTE_PATHS: Record<PageId, string> = {
  home: '/',
  history: '/history',
  insights: '/insights',
  styles: '/styles',
  library: '/library',
  settings: '/settings',
  mobile: '/mobile',
};

function resolvePageFromLocation(): PageId {
  const hashPath = window.location.hash.replace(/^#/, '').split('?')[0];
  const candidate = (hashPath && hashPath.startsWith('/') ? hashPath : window.location.pathname)
    .replace(/\/+$/, '') || '/';

  if (candidate === '/') {
    const params = new URLSearchParams(window.location.search);
    if (params.has('pair') || params.get('companion') === '1') {
      return 'mobile';
    }
  }

  const match = (Object.entries(ROUTE_PATHS) as [PageId, string][]).find(
    ([, path]) => path === candidate,
  );
  return match ? match[0] : 'home';
}

export interface UseRouteReturn {
  page: PageId;
  navigate: (next: PageId) => void;
}

export function useRoute(): UseRouteReturn {
  const [page, setPage] = useState<PageId>(() => resolvePageFromLocation());

  useEffect(() => {
    const handlePop = () => {
      setPage(resolvePageFromLocation());
    };
    window.addEventListener('popstate', handlePop);
    window.addEventListener('hashchange', handlePop);
    return () => {
      window.removeEventListener('popstate', handlePop);
      window.removeEventListener('hashchange', handlePop);
    };
  }, []);

  const navigate = useCallback((next: PageId) => {
    const targetPath = ROUTE_PATHS[next];
    if (window.location.pathname !== targetPath || window.location.hash !== '') {
      window.history.pushState({ page: next }, '', targetPath);
    }
    setPage(next);
  }, []);

  return { page, navigate };
}
