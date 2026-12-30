import type { Category, Status, ViewKey } from './types';

export const STATUS_LABEL: Record<Status, string> = {
  NO_STATUS: 'No Status',
  PLANNED: 'Todo',
  IN_PROGRESS: 'In Progress',
  PASSED: 'Done',
  FAILED: 'Failed',
  WAIVED: 'Waived',
};

export const STATUS_LABEL_ZH: Record<Status, string> = {
  NO_STATUS: '未指定',
  PLANNED: '預計選修',
  IN_PROGRESS: '修習中',
  PASSED: '已通過',
  FAILED: '不及格',
  WAIVED: '免修/抵免',
};

export const CATEGORY_LABEL: Record<Category, string> = {
  REQUIRED: '必修',
  CORE_ELECTIVE: '必選',
  ELECTIVE: '選修',
  EXTERNAL: '外系',
  GEN_ED: '通識',
  PE: '體育',
};

export const VIEW_TABS: { key: ViewKey; label: string; icon: 'kanban' | 'table' | 'plus' }[] = [
  { key: 'REQUIRED', label: '必修', icon: 'kanban' },
  { key: 'CORE_ELECTIVE', label: '必選', icon: 'kanban' },
  { key: 'ELECTIVE', label: '選修', icon: 'kanban' },
  { key: 'EXTERNAL', label: '外系', icon: 'kanban' },
  { key: 'GEN_ED', label: '通識', icon: 'kanban' },
  { key: 'PE', label: '體育', icon: 'kanban' },
  { key: 'ALL', label: 'ALL', icon: 'table' },
];

// Kanban column order (UI status lanes). Mapping to backend Status is 1:1 by key.
export const DEFAULT_KANBAN_STATUSES: Status[] = ['NO_STATUS', 'PLANNED', 'IN_PROGRESS', 'PASSED'];
export const OPTIONAL_KANBAN_STATUSES: Status[] = ['FAILED', 'WAIVED'];
export const ALL_STATUSES: Status[] = ['NO_STATUS', 'PLANNED', 'IN_PROGRESS', 'PASSED', 'FAILED', 'WAIVED'];

export const DEFAULT_INCLUDE: Status[] = ['PASSED', 'WAIVED'];

export function fmtCredits(n: number | null | undefined): string {
  if (n === null || n === undefined) return '-';
  const r = Math.round(n * 100) / 100;
  return Number.isInteger(r) ? String(r) : r.toFixed(2).replace(/0+$/, '').replace(/\.$/, '');
}
