import type { AuditResult, Candidate, Course, GateState, RulesetSummary, SimulateOut, TimetableSyncResult, TimetableView } from '../types';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  });
  if (!r.ok) {
    const text = await r.text();
    throw new Error(text || `${r.status} ${r.statusText}`);
  }
  if (r.status === 204) return undefined as T;
  const ct = r.headers.get('content-type') || '';
  if (ct.includes('application/json')) return r.json() as Promise<T>;
  return (await r.text()) as unknown as T;
}

export const api = {
  listCourses: (params: Record<string, string> = {}) => {
    const q = new URLSearchParams(Object.entries(params).filter(([, v]) => v));
    const s = q.toString();
    return req<Course[]>(`/api/courses${s ? `?${s}` : ''}`);
  },
  createCourse: (body: Partial<Course>) => req<Course>('/api/courses', { method: 'POST', body: JSON.stringify(body) }),
  updateCourse: (id: number, body: Partial<Course>) => req<Course>(`/api/courses/${id}`, { method: 'PUT', body: JSON.stringify(body) }),
  patchStatus: (id: number, status: string) => req<Course>(`/api/courses/${id}/status?status=${encodeURIComponent(status)}`, { method: 'PATCH' }),
  deleteCourse: (id: number) => req<void>(`/api/courses/${id}`, { method: 'DELETE' }),

  audit: (include: string[]) => req<AuditResult>(`/api/audit?include_statuses=${encodeURIComponent(include.join(','))}`),
  simulate: (candidates: Candidate[], include: string[]) =>
    req<SimulateOut>('/api/simulate', { method: 'POST', body: JSON.stringify({ candidates, include_statuses: include }) }),

  listGates: () => req<GateState[]>('/api/gates'),
  setGate: (gateId: string, passed: boolean) => req<GateState>(`/api/gates/${encodeURIComponent(gateId)}`, { method: 'PATCH', body: JSON.stringify({ passed }) }),

  getSettings: () => req<{ active_flags: string[] }>('/api/settings'),
  putSettings: (active_flags: string[]) => req<{ active_flags: string[] }>('/api/settings', { method: 'PUT', body: JSON.stringify({ active_flags }) }),

  listRulesets: () => req<RulesetSummary[]>('/api/rulesets'),
  activateRuleset: (id: number) => req<RulesetSummary>(`/api/rulesets/${id}/activate`, { method: 'POST' }),

  getTimetable: (year: string) => req<TimetableView>(`/api/timetable?year=${encodeURIComponent(year)}`),
  syncTimetable: (year: string, courseIds?: number[]) =>
    req<TimetableSyncResult>('/api/timetable/sync', {
      method: 'POST',
      body: JSON.stringify({ year, ...(courseIds ? { course_ids: courseIds } : {}) }),
    }),
  putPlacement: (body: { year: string; course_id: number; slots?: { day: number; periods: string[] }[]; source?: 'scraped' | 'manual' }) =>
    req('/api/timetable/placements', { method: 'PUT', body: JSON.stringify(body) }),
  deletePlacement: (year: string, courseId: number) =>
    req<void>(`/api/timetable/placements/${courseId}?year=${encodeURIComponent(year)}`, { method: 'DELETE' }),
  clearPlacements: (year: string) =>
    req<{ deleted: number }>(`/api/timetable/placements?year=${encodeURIComponent(year)}`, { method: 'DELETE' }),

  exportUrl: (format: 'json' | 'csv') => `/api/export?format=${format}`,
  importJson: async (payload: unknown) => req<any>('/api/import', { method: 'POST', body: JSON.stringify(payload) }),
  importCsv: async (csv: string) => req<any>('/api/import/csv', { method: 'POST', body: JSON.stringify({ csv }) }),
};
