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

export const VIEW_TABS: { key: ViewKey; label: string; icon: 'kanban' | 'table' | 'plus' | 'calendar' }[] = [
  { key: 'REQUIRED', label: '必修', icon: 'kanban' },
  { key: 'CORE_ELECTIVE', label: '必選', icon: 'kanban' },
  { key: 'ELECTIVE', label: '選修', icon: 'kanban' },
  { key: 'EXTERNAL', label: '外系', icon: 'kanban' },
  { key: 'GEN_ED', label: '通識', icon: 'kanban' },
  { key: 'PE', label: '體育', icon: 'kanban' },
  { key: 'ALL', label: 'ALL', icon: 'table' },
  { key: 'SCHEDULE', label: '排課', icon: 'calendar' },
];

export const WEEKDAYS: { day: number; label: string }[] = [
  { day: 1, label: '週一' }, { day: 2, label: '週二' }, { day: 3, label: '週三' },
  { day: 4, label: '週四' }, { day: 5, label: '週五' }, { day: 6, label: '週六' }, { day: 7, label: '週日' },
];

export const PERIODS: { code: string; label: string; start: string; end: string }[] = [
  { code: '1', label: '第一節', start: '08:10', end: '09:00' },
  { code: '2', label: '第二節', start: '09:10', end: '10:00' },
  { code: '3', label: '第三節', start: '10:10', end: '11:00' },
  { code: '4', label: '第四節', start: '11:10', end: '12:00' },
  { code: '5', label: '第五節', start: '13:10', end: '14:00' },
  { code: '6', label: '第六節', start: '14:10', end: '15:00' },
  { code: '7', label: '第七節', start: '15:10', end: '16:00' },
  { code: '8', label: '第八節', start: '16:10', end: '17:00' },
  { code: '9', label: '第九節', start: '17:10', end: '18:00' },
  { code: 'A', label: 'A節', start: '18:20', end: '19:10' },
  { code: 'B', label: 'B節', start: '19:15', end: '20:05' },
  { code: 'C', label: 'C節', start: '20:10', end: '21:00' },
  { code: 'D', label: 'D節', start: '21:05', end: '21:55' },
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
