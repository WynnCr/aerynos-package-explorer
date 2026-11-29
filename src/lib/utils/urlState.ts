import type { SearchFilters } from '$lib/data/types';

export type SortKey = 'relevance' | 'name-asc' | 'name-desc' | 'recently-updated';

export interface SearchState {
  query: string;
  filters: SearchFilters;
  sort: SortKey;
}

const FILTER_KEYS = ['license', 'category', 'letter', 'toolchain', 'channel', 'stream'] as const;
const SORTS: SortKey[] = ['relevance', 'name-asc', 'name-desc', 'recently-updated'];

/** Parse "q=nano&category=Editors" (with or without a leading "?"). Unknown or empty keys are ignored. */
export function parseSearchState(qs: string): SearchState {
  const params = new URLSearchParams(qs.replace(/^\?/, ''));
  const filters: Record<string, string> = {};
  for (const key of FILTER_KEYS) {
    const v = params.get(key);
    if (v) filters[key] = v;
  }
  const sort = params.get('sort') as SortKey | null;
  return {
    query: params.get('q') ?? '',
    filters: filters as SearchFilters,
    sort: sort && SORTS.includes(sort) ? sort : 'relevance',
  };
}

/** Inverse of parseSearchState. Defaults are left out, so the plain home page has no query string. */
export function serializeSearchState(state: SearchState): string {
  const params = new URLSearchParams();
  if (state.query.trim()) params.set('q', state.query);
  for (const key of FILTER_KEYS) {
    const v = state.filters[key];
    if (v && v !== 'all') params.set(key, String(v));
  }
  if (state.sort !== 'relevance') params.set('sort', state.sort);
  return params.toString();
}
