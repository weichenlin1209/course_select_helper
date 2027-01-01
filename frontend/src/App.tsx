import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  CalendarDays, CheckCircle2, Circle, CircleDashed, CircleDot, Clock3, Filter, GraduationCap,
  Hash, LayoutGrid, MoreHorizontal, Plus, Search, SlidersHorizontal, Table2, Tag, X,
} from 'lucide-react';
import { api } from './api/client';
import type { AuditResult, Candidate, Category, Course, CourseAudit, GateState, RulesetSummary, SchedulePlacement, SimulateOut, Status, TimetableView, ViewKey } from './types';
import {
  ALL_STATUSES, CATEGORY_LABEL, DEFAULT_INCLUDE, DEFAULT_KANBAN_STATUSES, OPTIONAL_KANBAN_STATUSES,
  PERIODS, STATUS_LABEL, STATUS_LABEL_ZH, VIEW_TABS, WEEKDAYS, fmtCredits,
} from './constants';

type SortKey = 'name' | 'credits' | 'semester';

function parseList(s: string): string[] {
  return s.split(/[|,，、\s]+/).map(x => x.trim()).filter(Boolean);
}
function listToText(v: string[] | string | undefined | null): string {
  if (Array.isArray(v)) return v.join(', ');
  return String(v || '');
}
function downloadBlob(name: string, blob: Blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = name; a.click();
  URL.revokeObjectURL(url);
}

const STATUS_ICON: Record<Status, any> = {
  NO_STATUS: CircleDashed,
  PLANNED: Circle,
  IN_PROGRESS: Clock3,
  PASSED: CheckCircle2,
  FAILED: CircleDot,
  WAIVED: CircleDot,
};

function statusPillClass(s: Status) { return `pill pill-status-${s}`; }

export function App() {
  const [view, setView] = useState<ViewKey>('REQUIRED');
  const [courses, setCourses] = useState<Course[]>([]);
  const [audit, setAudit] = useState<AuditResult | null>(null);
  const [gates, setGates] = useState<GateState[]>([]);
  const [rulesets, setRulesets] = useState<RulesetSummary[]>([]);
  const [include, setInclude] = useState<Status[]>(DEFAULT_INCLUDE);

  const [query, setQuery] = useState('');
  const [showFilter, setShowFilter] = useState(false);
  const [showSort, setShowSort] = useState(false);
  const [showMore, setShowMore] = useState(false);
  const [filterTag, setFilterTag] = useState('');
  const [filterSemester, setFilterSemester] = useState('');
  const [filterFlag, setFilterFlag] = useState<'all' | 'warn' | 'overflow' | 'split' | 'voided'>('all');
  const [sortKey, setSortKey] = useState<SortKey>('semester');
  const [sortAsc, setSortAsc] = useState(true);
  const [showFailedWaived, setShowFailedWaived] = useState(false);

  const [drawerCourse, setDrawerCourse] = useState<Course | null>(null);
  const [drawerDraft, setDrawerDraft] = useState<Partial<Course> | null>(null);
  const [newOpen, setNewOpen] = useState(false);
  const [newDraft, setNewDraft] = useState<Partial<Course> | null>(null);
  const [simulateOpen, setSimulateOpen] = useState(false);
  const [rulesOpen, setRulesOpen] = useState(false);

  const [err, setErr] = useState('');
  const [busy, setBusy] = useState('');
  const [dragId, setDragId] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<Status | null>(null);
  const moreRef = useRef<HTMLDivElement>(null);

  const load = useCallback(async (inc: Status[] = include) => {
    setErr('');
    try {
      const [cs, au, gs, rs] = await Promise.all([api.listCourses(), api.audit(inc), api.listGates(), api.listRulesets()]);
      setCourses(cs); setAudit(au); setGates(gs); setRulesets(rs);
    } catch (e: any) { setErr(e.message || String(e)); }
  }, [include]);

  useEffect(() => { load(DEFAULT_INCLUDE); /* eslint-disable-next-line */ }, []);

  useEffect(() => {
    function onDoc(e: MouseEvent) {
      if (moreRef.current && !moreRef.current.contains(e.target as Node)) { setShowMore(false); setShowSort(false); }
    }
    document.addEventListener('mousedown', onDoc);
    return () => document.removeEventListener('mousedown', onDoc);
  }, []);

  const auditById = useMemo(() => {
    const m = new Map<number, CourseAudit>();
    for (const c of audit?.courses || []) if (c.id != null) m.set(c.id, c);
    return m;
  }, [audit]);

  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name); setErr('');
    try { await fn(); await load(include); }
    catch (e: any) { setErr(e.message || String(e)); }
    finally { setBusy(''); }
  }

  function toggleInclude(s: Status) {
    const next = include.includes(s) ? include.filter(x => x !== s) : [...include, s];
    const safe = next.length ? next : [s];
    setInclude(safe);
    setBusy('recalc');
    api.audit(safe).then(setAudit).catch((e: any) => setErr(e.message || String(e))).finally(() => setBusy(''));
  }

  const visibleStatuses: Status[] = useMemo(() => {
    const base = [...DEFAULT_KANBAN_STATUSES];
    for (const s of OPTIONAL_KANBAN_STATUSES) if (showFailedWaived || courses.some(c => c.status === s)) base.push(s);
    return base;
  }, [showFailedWaived, courses]);

  const allTags = useMemo(() => Array.from(new Set(courses.flatMap(c => c.tags))).sort(), [courses]);
  const allSemesters = useMemo(() => Array.from(new Set(courses.map(c => c.semester).filter(Boolean) as string[])).sort(), [courses]);

  const filtered = useMemo(() => {
    let list = courses;
    if (view !== 'ALL') list = list.filter(c => c.category === view);
    const q = query.trim().toLowerCase();
    if (q) list = list.filter(c => c.name.toLowerCase().includes(q) || (c.course_code || '').toLowerCase().includes(q));
    if (filterTag) list = list.filter(c => c.tags.includes(filterTag));
    if (filterSemester) list = list.filter(c => c.semester === filterSemester);
    if (filterFlag !== 'all') {
      list = list.filter(c => {
        const a = auditById.get(c.id);
        if (filterFlag === 'warn') return (a?.warnings?.length || 0) > 0 || !!a?.voided;
        if (filterFlag === 'overflow') return a?.allocations?.some(x => x.kind === 'overflow');
        if (filterFlag === 'split') return !!a?.split;
        if (filterFlag === 'voided') return !!a?.voided;
        return true;
      });
    }
    const dir = sortAsc ? 1 : -1;
    list = [...list].sort((a, b) => {
      if (sortKey === 'credits') return (a.credits - b.credits) * dir;
      if (sortKey === 'semester') return String(a.semester || '').localeCompare(String(b.semester || '')) * dir;
      return a.name.localeCompare(b.name, 'zh-Hant') * dir;
    });
    return list;
  }, [courses, view, query, filterTag, filterSemester, filterFlag, sortKey, sortAsc, auditById]);

  function openNew(status: Status = 'NO_STATUS') {
    const cat: Category = view === 'ALL' || view === 'SCHEDULE' ? 'ELECTIVE' : view;
    setNewDraft({ course_code: '', name: '', credits: 0, category: cat, tags: [], status, semester: '', prerequisites: [], notes: '' });
    setNewOpen(true);
  }
  function openDrawer(c: Course) {
    setDrawerCourse(c);
    setDrawerDraft({ ...c, tags: [...c.tags], prerequisites: [...c.prerequisites] });
  }

  async function saveNew() {
    if (!newDraft) return;
    const name = (newDraft.name || '').trim();
    if (!name) { setErr('課名不可空白'); return; }
    await run('新增課程', () => api.createCourse(normalizeDraft(newDraft)).then(() => {}));
    setNewOpen(false); setNewDraft(null);
  }
  async function saveDrawer() {
    if (!drawerCourse || !drawerDraft) return;
    const name = (drawerDraft.name || '').trim();
    if (!name) { setErr('課名不可空白'); return; }
    await run('更新課程', () => api.updateCourse(drawerCourse.id, normalizeDraft(drawerDraft) as any).then(() => {}));
    setDrawerOpen(false);
  }
  function setDrawerOpen(v: boolean) { if (!v) { setDrawerCourse(null); setDrawerDraft(null); } }

  function normalizeDraft(d: Partial<Course>): Partial<Course> {
    return {
      ...d,
      name: (d.name || '').trim(),
      course_code: (d.course_code || '').trim(),
      credits: Number(d.credits || 0),
      tags: Array.isArray(d.tags) ? d.tags : parseList(String(d.tags || '')),
      prerequisites: Array.isArray(d.prerequisites) ? d.prerequisites : parseList(String(d.prerequisites || '')),
      semester: (d.semester || '').trim() || null,
      notes: (d.notes || '').trim() || null,
    };
  }

  async function onDropStatus(target: Status) {
    const id = dragId;
    setDragOver(null); setDragId(null);
    if (id == null) return;
    const course = courses.find(c => c.id === id);
    if (!course || course.status === target) return;
    await run('更新狀態', () => api.patchStatus(id, target).then(() => {}));
  }

  async function exportFile(format: 'json' | 'csv') {
    setErr('');
    try {
      const r = await fetch(api.exportUrl(format));
      if (!r.ok) throw new Error(await r.text());
      const blob = await r.blob();
      const cd = r.headers.get('content-disposition') || '';
      const m = cd.match(/filename="?([^";]+)"?/);
      downloadBlob(m?.[1] || `course-helper.${format}`, blob);
    } catch (e: any) { setErr(e.message || String(e)); }
  }
  async function importFile(file: File) {
    setErr('');
    try {
      const text = await file.text();
      const res = file.name.toLowerCase().endsWith('.csv') ? await api.importCsv(text) : await api.importJson(JSON.parse(text));
      await load(include);
      alert(`匯入完成：新增 ${res.courses_created}、更新 ${res.courses_updated}、gate 更新 ${res.gates_updated}`);
    } catch (e: any) { setErr(e.message || String(e)); }
  }

  const hasActiveFilter = !!(filterTag || filterSemester || filterFlag !== 'all' || query.trim());
  return (
    <div className="app">
      <div className="top-header">
        <h1>修課紀錄與畢業條件審計</h1>
        <div className="top-sub">
          本機自用 · 規則：{audit?.ruleset_name || '—'} · 總學分 {fmtCredits(audit?.total_valid_credits)}/{fmtCredits(audit?.effective_total_min_credits)}
          {busy ? ` · ${busy}…` : ''}
        </div>
      </div>
      {err && <div className="err-banner">{err}</div>}

      <div className="toolbar">
        <div className="tabs">
          {VIEW_TABS.map(t => {
            const Icon = t.icon === 'table' ? Table2 : t.icon === 'calendar' ? CalendarDays : LayoutGrid;
            return (
              <button key={t.key} className={`tab ${view === t.key ? 'active' : ''}`} onClick={() => setView(t.key)}>
                <Icon size={15} /> {t.label}
              </button>
            );
          })}
          <button className="tab plus-tab" title="新增自訂篩選檢視（預留）" onClick={() => setShowFilter(v => !v)}><Plus size={15} /></button>
        </div>

        {view !== 'SCHEDULE' && <div className="toolbar-right">
          <div className="search-wrap">
            <Search size={14} />
            <input value={query} onChange={e => setQuery(e.target.value)} placeholder="搜尋課名 / 課號" />
          </div>
          <button className={`icon-btn ${showFilter || hasActiveFilter ? 'active-blue' : ''}`} title="篩選" onClick={() => { setShowFilter(v => !v); setShowSort(false); setShowMore(false); }}><Filter size={16} /></button>
          <div className="popover-anchor">
            <button className={`icon-btn ${showSort ? 'active-blue' : ''}`} title="排序" onClick={() => { setShowSort(v => !v); setShowMore(false); }}><SlidersHorizontal size={16} /></button>
            {showSort && (
              <div className="menu">
                <div className="menu-title">排序</div>
                {([['semester', '學期'], ['credits', '學分'], ['name', '課名']] as [SortKey, string][]).map(([k, label]) => (
                  <button key={k} className="menu-item" onClick={() => { setSortKey(k); setShowSort(false); }}>
                    <span style={{ width: 14 }}>{sortKey === k ? '•' : ''}</span>{label}
                  </button>
                ))}
                <div className="menu-sep" />
                <button className="menu-item" onClick={() => { setSortAsc(true); setShowSort(false); }}><span style={{ width: 14 }}>{sortAsc ? '•' : ''}</span>升冪</button>
                <button className="menu-item" onClick={() => { setSortAsc(false); setShowSort(false); }}><span style={{ width: 14 }}>{!sortAsc ? '•' : ''}</span>降冪</button>
              </div>
            )}
          </div>
          <div className="popover-anchor" ref={moreRef}>
            <button className={`icon-btn ${showMore ? 'active-blue' : ''}`} title="更多" onClick={() => { setShowMore(v => !v); setShowSort(false); }}><MoreHorizontal size={16} /></button>
            {showMore && (
              <div className="menu">
                <div className="menu-title">顯示 / 工具</div>
                <label className="menu-item"><input className="menu-check" type="checkbox" checked={showFailedWaived} onChange={e => setShowFailedWaived(e.target.checked)} /> 顯示 Failed / Waived 欄位</label>
                <div className="menu-sep" />
                <div className="menu-title">審計納入狀態</div>
                {ALL_STATUSES.map(s => (
                  <label key={s} className="menu-item"><input className="menu-check" type="checkbox" checked={include.includes(s)} onChange={() => toggleInclude(s)} /> {STATUS_LABEL[s]} <span className="subtle">({STATUS_LABEL_ZH[s]})</span></label>
                ))}
                <div className="menu-sep" />
                <button className="menu-item" onClick={() => { setShowMore(false); setSimulateOpen(true); }}>What-If 試算</button>
                <button className="menu-item" onClick={() => { setShowMore(false); setRulesOpen(true); }}>規則 / 備份 / 匯入匯出</button>
                <button className="menu-item" onClick={() => { exportFile('json'); setShowMore(false); }}>匯出 JSON</button>
                <button className="menu-item" onClick={() => { exportFile('csv'); setShowMore(false); }}>匯出 CSV</button>
                <label className="menu-item" style={{ cursor: 'pointer' }}>
                  匯入 JSON/CSV
                  <input type="file" accept=".json,.csv" style={{ display: 'none' }} onChange={e => { const f = e.target.files?.[0]; if (f) importFile(f); e.target.value = ''; setShowMore(false); }} />
                </label>
              </div>
            )}
          </div>
          <button className="new-record-btn" onClick={() => openNew('NO_STATUS')}><Plus size={15} /> New Record</button>
        </div>}
      </div>

      {view === 'SCHEDULE' ? (
        <SchedulePage onReload={() => load(include)} />
      ) : <>
      {showFilter && (
        <div className="filter-bar">
          <div className="filter-group"><label>標籤</label>
            <select value={filterTag} onChange={e => setFilterTag(e.target.value)}>
              <option value="">全部</option>
              {allTags.map(t => <option key={t} value={t}>{t}</option>)}
            </select>
          </div>
          <div className="filter-group"><label>學期</label>
            <select value={filterSemester} onChange={e => setFilterSemester(e.target.value)}>
              <option value="">全部</option>
              {allSemesters.map(s => <option key={s} value={s}>{s}</option>)}
            </select>
          </div>
          <div className="filter-group"><label>狀態旗標</label>
            <select value={filterFlag} onChange={e => setFilterFlag(e.target.value as any)}>
              <option value="all">全部</option>
              <option value="warn">有警示/擋修/不計入</option>
              <option value="overflow">有溢位</option>
              <option value="split">有拆分</option>
              <option value="voided">不計學分</option>
            </select>
          </div>
          <button className="btn ghost" onClick={() => { setFilterTag(''); setFilterSemester(''); setFilterFlag('all'); setQuery(''); }}>清除</button>
          <span className="filter-note">{filtered.length} / {courses.filter(c => view === 'ALL' ? true : c.category === view).length} 筆</span>
        </div>
      )}

      {view !== 'ALL' ? (
        <div className="board" style={{ ['--col-count' as any]: visibleStatuses.length }}>
          {visibleStatuses.map(status => {
            const list = filtered.filter(c => c.status === status);
            const Icon = STATUS_ICON[status];
            return (
              <div className="board-col" key={status}
                onDragOver={e => { e.preventDefault(); setDragOver(status); }}
                onDragLeave={() => setDragOver(s => s === status ? null : s)}
                onDrop={e => { e.preventDefault(); void onDropStatus(status); }}
              >
                <div className="col-header">
                  <div className="col-left">
                    <span className={`col-dot dot-${status}`} />
                    <span className="col-name">{STATUS_LABEL[status]}</span>
                    <span className="col-count">{list.length}</span>
                  </div>
                  <div className="col-actions">
                    <button className="col-icon-btn" title="新增到此欄" onClick={() => openNew(status)}><Plus size={14} /></button>
                    <button className="col-icon-btn" title="欄位選項（可用上方 ... 顯示/隱藏欄位）" onClick={() => setShowMore(true)}><MoreHorizontal size={14} /></button>
                  </div>
                </div>
                <div className={`col-cards ${dragOver === status ? 'drag-over' : ''}`}>
                  {list.map(c => (
                    <CourseCard
                      key={c.id}
                      course={c}
                      audit={auditById.get(c.id)}
                      dragging={dragId === c.id}
                      onDragStart={() => setDragId(c.id)}
                      onDragEnd={() => { setDragId(null); setDragOver(null); }}
                      onOpen={() => openDrawer(c)}
                    />
                  ))}
                </div>
                <button className="add-card-btn" onClick={() => openNew(status)}><Plus size={14} /> Add</button>
              </div>
            );
          })}
        </div>
      ) : (
        <AllView
          courses={filtered}
          allCourses={courses}
          audit={audit}
          gates={gates}
          auditById={auditById}
          onOpenCourse={openDrawer}
          onRun={run}
          onReload={() => load(include)}
          rulesets={rulesets}
          include={include}
        />
      )}
      </>}

      {drawerCourse && drawerDraft && (
        <CourseDrawer
          course={drawerCourse}
          draft={drawerDraft}
          audit={auditById.get(drawerCourse.id)}
          setDraft={setDrawerDraft}
          onClose={() => setDrawerOpen(false)}
          onSave={saveDrawer}
          onDelete={() => { if (confirm(`刪除「${drawerCourse.name}」？`)) run('刪除課程', () => api.deleteCourse(drawerCourse.id)).then(() => setDrawerOpen(false)); }}
        />
      )}

      {newOpen && newDraft && (
        <NewCourseModal
          draft={newDraft}
          setDraft={setNewDraft}
          onClose={() => { setNewOpen(false); setNewDraft(null); }}
          onSave={saveNew}
        />
      )}

      {simulateOpen && <SimulateModal include={include} onClose={() => setSimulateOpen(false)} />}
      {rulesOpen && <RulesModal rulesets={rulesets} audit={audit} gates={gates} onRun={run} onReload={() => load(include)} onClose={() => setRulesOpen(false)} />}
    </div>
  );
}

function CourseCard({ course: c, audit: a, dragging, onDragStart, onDragEnd, onOpen }: {
  course: Course; audit?: CourseAudit; dragging: boolean;
  onDragStart: () => void; onDragEnd: () => void; onOpen: () => void;
}) {
  const [showLog, setShowLog] = useState(false);
  const StatusIcon = STATUS_ICON[c.status];
  const hasWarn = (a?.warnings?.length || 0) > 0;
  const hasOverflow = a?.allocations?.some(x => x.kind === 'overflow');
  const hasSplit = !!a?.split;
  const hasVoided = !!a?.voided;
  const hasNote = !!(c.notes || c.course_code || c.semester);

  return (
    <div className={`card ${dragging ? 'dragging' : ''}`} draggable onDragStart={onDragStart} onDragEnd={onDragEnd}>
      <div className="card-top">
        <div className="card-title-row">
          <button className="card-title-btn" onClick={onOpen} title="開啟詳細資料">
            <div className="card-title">{c.name}</div>
          </button>
          {c.course_code && <span className="card-code mono" title={c.course_code}>{c.course_code}</span>}
        </div>
        <button className="card-note-icon" onClick={() => setShowLog(v => !v)} title="顯示備註/審計追蹤">
          <span style={{ fontFamily: 'serif', fontSize: 13, lineHeight: 1 }}>T</span>
          {(hasOverflow || hasSplit || hasVoided || hasWarn) && (
            <span className="card-indicators">
              {hasSplit && <span title="學分拆分 (Split Allocation)">⇄</span>}
              {hasOverflow && <span title="溢位">↗</span>}
              {hasVoided && <span className="ind-void" title="不計學分 / 黑名單">⊘</span>}
              {hasWarn && <span className="ind-warn" title="擋修/警示">!</span>}
            </span>
          )}
          {!hasNote && !hasOverflow && !hasSplit && !hasVoided && !hasWarn && <span className="subtle">備註/審計</span>}
        </button>
      </div>

      <div className="card-props">
        <div className="prop-row">
          <StatusIcon className="prop-icon" />
          <span className={statusPillClass(c.status)}>{STATUS_LABEL[c.status]}</span>
        </div>
        <div className="prop-row">
          <GraduationCap className="prop-icon" />
          <span className="pill pill-muted">{CATEGORY_LABEL[c.category]}</span>
        </div>
        <div className="prop-row" style={{ alignItems: 'flex-start' }}>
          <Tag className="prop-icon" style={{ marginTop: 3 }} />
          <div className="tag-list">
            {c.tags.length > 0 ? c.tags.map(t => <span key={t} className="pill pill-muted">{t}</span>) : <span className="subtle">—</span>}
          </div>
        </div>
        <div className="prop-row">
          <Hash className="prop-icon" />
          <span className="prop-label">學分</span>
          <span className="prop-spacer" />
          <span className="prop-value">{fmtCredits(c.credits)}</span>
        </div>
      </div>

      {showLog && (
        <div className="card-log">
          {c.course_code && <div><span className="subtle">課號：</span><span className="mono">{c.course_code}</span></div>}
          {c.semester && <div><span className="subtle">學期：</span>{c.semester}</div>}
          {c.notes && <div><span className="subtle">備註：</span>{c.notes}</div>}
          {a?.allocation_log && <div style={{ marginTop: 4 }}><span className="subtle">allocation_log：</span>{a.allocation_log}</div>}
          {a?.warnings && a.warnings.length > 0 && <div className="log-warn">警示：{a.warnings.join('；')}</div>}
          {a && <div className="log-meta">計入 {fmtCredits(a.counted_credits)} / 浪費 {fmtCredits(a.wasted_credits)}{a.split ? ' / 有拆分' : ''}{a.voided ? ' / 不計入' : ''}</div>}
          {!a && <div className="subtle">尚無審計資料（此狀態可能未納入計算）。</div>}
        </div>
      )}
    </div>
  );
}

function CourseDrawer({ course, draft, audit, setDraft, onClose, onSave, onDelete }: {
  course: Course; draft: Partial<Course>; audit?: CourseAudit;
  setDraft: (d: Partial<Course>) => void; onClose: () => void; onSave: () => void; onDelete: () => void;
}) {
  const tags = listToText(draft.tags);
  const prereq = listToText(draft.prerequisites);
  return (
    <div className="overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="drawer">
        <div className="drawer-header">
          <h2>{draft.name || course.name || '課程'}</h2>
          <button className="drawer-close" onClick={onClose}><X size={16} /></button>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title">課程資料</div>
          <div className="form-grid">
            <div className="field full"><label>課名 *</label><input value={draft.name || ''} onChange={e => setDraft({ ...draft, name: e.target.value })} /></div>
            <div className="field"><label>課號</label><input value={draft.course_code || ''} onChange={e => setDraft({ ...draft, course_code: e.target.value })} placeholder="重修去重用" /></div>
            <div className="field"><label>學分</label><input type="number" step="0.5" min="0" value={draft.credits ?? 0} onChange={e => setDraft({ ...draft, credits: Number(e.target.value) })} /></div>
            <div className="field"><label>類別</label>
              <select value={draft.category} onChange={e => setDraft({ ...draft, category: e.target.value as Category })}>
                {(Object.keys(CATEGORY_LABEL) as Category[]).map(c => <option key={c} value={c}>{CATEGORY_LABEL[c]} ({c})</option>)}
              </select>
            </div>
            <div className="field"><label>狀態</label>
              <select value={draft.status} onChange={e => setDraft({ ...draft, status: e.target.value as Status })}>
                {ALL_STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]} / {STATUS_LABEL_ZH[s]}</option>)}
              </select>
            </div>
            <div className="field"><label>學期</label><input value={draft.semester || ''} onChange={e => setDraft({ ...draft, semester: e.target.value })} placeholder="例如 113-1" /></div>
            <div className="field"><label>標籤（逗號分隔）</label><input value={tags} onChange={e => setDraft({ ...draft, tags: parseList(e.target.value) })} placeholder="通識-人文, 國防教育, 數學統計學群" /></div>
            <div className="field full"><label>先修課（課號/課名，逗號分隔）</label><input value={prereq} onChange={e => setDraft({ ...draft, prerequisites: parseList(e.target.value) })} /></div>
            <div className="field full"><label>備註</label><textarea value={draft.notes || ''} onChange={e => setDraft({ ...draft, notes: e.target.value })} /></div>
          </div>
        </div>

        <div className="drawer-section">
          <div className="drawer-section-title">審計追蹤（allocation_log）</div>
          <div className="audit-box">
            {audit?.allocation_log ? <div>{audit.allocation_log}</div> : <div className="subtle">此課程目前無分配紀錄（可能未納入審計狀態，或尚未計算）。</div>}
            {audit?.warnings && audit.warnings.length > 0 && <div className="warn" style={{ marginTop: 6 }}>警示：{audit.warnings.join('；')}</div>}
            {audit && <div className="meta">計入 {fmtCredits(audit.counted_credits)} 學分 · 浪費 {fmtCredits(audit.wasted_credits)} 學分 · {audit.split ? '有拆分' : '無拆分'} · {audit.voided ? '不計入' : '有效/部分有效'}</div>}
          </div>
        </div>

        <div className="drawer-actions">
          <button className="btn primary" onClick={onSave}>儲存</button>
          <button className="btn" onClick={onClose}>取消</button>
          <button className="btn danger" onClick={onDelete} style={{ marginLeft: 'auto' }}>刪除</button>
        </div>
      </div>
    </div>
  );
}

function NewCourseModal({ draft, setDraft, onClose, onSave }: {
  draft: Partial<Course>; setDraft: (d: Partial<Course>) => void; onClose: () => void; onSave: () => void;
}) {
  const tags = listToText(draft.tags);
  const prereq = listToText(draft.prerequisites);
  return (
    <div className="modal-overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal">
        <div className="modal-header">
          <h2>New Record</h2>
          <button className="drawer-close" onClick={onClose}><X size={16} /></button>
        </div>
        <div className="form-grid">
          <div className="field full"><label>課名 *</label><input value={draft.name || ''} onChange={e => setDraft({ ...draft, name: e.target.value })} placeholder="例如：微積分(一)" /></div>
          <div className="field"><label>課號</label><input value={draft.course_code || ''} onChange={e => setDraft({ ...draft, course_code: e.target.value })} /></div>
          <div className="field"><label>學分</label><input type="number" step="0.5" min="0" value={draft.credits ?? 0} onChange={e => setDraft({ ...draft, credits: Number(e.target.value) })} /></div>
          <div className="field"><label>類別</label>
            <select value={draft.category} onChange={e => setDraft({ ...draft, category: e.target.value as Category })}>
              {(Object.keys(CATEGORY_LABEL) as Category[]).map(c => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}
            </select>
          </div>
          <div className="field"><label>狀態</label>
            <select value={draft.status} onChange={e => setDraft({ ...draft, status: e.target.value as Status })}>
              {ALL_STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]} / {STATUS_LABEL_ZH[s]}</option>)}
            </select>
          </div>
          <div className="field"><label>學期</label><input value={draft.semester || ''} onChange={e => setDraft({ ...draft, semester: e.target.value })} placeholder="113-1" /></div>
          <div className="field"><label>標籤（逗號分隔）</label><input value={tags} onChange={e => setDraft({ ...draft, tags: parseList(e.target.value) })} placeholder="通識-核心, 國防教育" /></div>
          <div className="field full"><label>先修課（逗號分隔）</label><input value={prereq} onChange={e => setDraft({ ...draft, prerequisites: parseList(e.target.value) })} /></div>
          <div className="field full"><label>備註</label><textarea value={draft.notes || ''} onChange={e => setDraft({ ...draft, notes: e.target.value })} /></div>
        </div>
        <div className="drawer-actions">
          <button className="btn primary" onClick={onSave}>建立</button>
          <button className="btn" onClick={onClose}>取消</button>
        </div>
      </div>
    </div>
  );
}

function AllView({ courses, allCourses, audit, gates, auditById, onOpenCourse, onRun, onReload, rulesets, include }: {
  courses: Course[]; allCourses: Course[]; audit: AuditResult | null; gates: GateState[];
  auditById: Map<number, CourseAudit>; onOpenCourse: (c: Course) => void;
  onRun: (name: string, fn: () => Promise<void>) => Promise<void>; onReload: () => void;
  rulesets: RulesetSummary[]; include: Status[];
}) {
  return (
    <div className="all-view">
      <SummaryPanel audit={audit} gates={gates} onRun={onRun} />
      <div className="panel">
        <div className="panel-header">
          <div>
            <h3 className="panel-title">全部課程資料表</h3>
            <div className="panel-sub">顯示 {courses.length} / {allCourses.length} 筆。點課名可編輯；狀態可直接切換。</div>
          </div>
        </div>
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead>
              <tr>
                <th>課名</th><th>課號</th><th className="num">學分</th><th>類別</th><th>狀態</th><th>學期</th><th>標籤</th><th>審計</th>
              </tr>
            </thead>
            <tbody>
              {courses.map(c => {
                const a = auditById.get(c.id);
                return (
                  <tr key={c.id}>
                    <td><button className="card-title-btn" onClick={() => onOpenCourse(c)} style={{ color: '#e5e5e5' }}>{c.name}</button></td>
                    <td className="muted mono">{c.course_code || '—'}</td>
                    <td className="num">{fmtCredits(c.credits)}</td>
                    <td><span className="mini-pill">{CATEGORY_LABEL[c.category]}</span></td>
                    <td>
                      <select className="inline-select" value={c.status} onChange={e => onRun('更新狀態', () => api.patchStatus(c.id, e.target.value).then(() => {}))}>
                        {ALL_STATUSES.map(s => <option key={s} value={s}>{STATUS_LABEL[s]}</option>)}
                      </select>
                    </td>
                    <td className="muted">{c.semester || '—'}</td>
                    <td><div className="tag-list">{c.tags.map(t => <span key={t} className="mini-pill">{t}</span>)}</div></td>
                    <td className="muted" style={{ minWidth: 220 }}>
                      {a ? (
                        <div>
                          <div>{a.allocation_log || '—'}</div>
                          {(a.warnings.length > 0 || a.voided || a.split) && (
                            <div style={{ marginTop: 4, display: 'flex', gap: 4, flexWrap: 'wrap' }}>
                              {a.split && <span className="mini-pill warn">拆分</span>}
                              {a.allocations.some(x => x.kind === 'overflow') && <span className="mini-pill warn">溢位</span>}
                              {a.voided && <span className="mini-pill bad">不計入</span>}
                              {a.warnings.length > 0 && <span className="mini-pill bad">警示</span>}
                            </div>
                          )}
                        </div>
                      ) : <span className="subtle">未納入本次審計</span>}
                    </td>
                  </tr>
                );
              })}
              {courses.length === 0 && <tr><td colSpan={8} className="empty">沒有符合條件的課程。</td></tr>}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function SummaryPanel({ audit, gates, onRun }: { audit: AuditResult | null; gates: GateState[]; onRun: (name: string, fn: () => Promise<void>) => Promise<void> }) {
  if (!audit) return <div className="panel"><div className="empty">尚無審計資料。</div></div>;
  const b = (id: string) => audit.buckets.find(x => x.bucket_id === id);
  const rows: { label: string; id: string; total?: boolean }[] = [
    { label: '總學分（畢業門檻）', id: '__total__', total: true },
    { label: '系專業必修', id: 'REQUIRED' },
    { label: '必選修', id: 'CORE_ELECTIVE' },
    { label: '系專業選修', id: 'DEPT_ELECTIVE' },
    { label: '通識（總計）', id: 'GEN_ED' },
    { label: '　核心素養', id: 'GEN_CORE' },
    { label: '　語文素養', id: 'GEN_LANGUAGE' },
    { label: '　領域素養（總）', id: 'GEN_DOMAIN' },
    { label: '　　人文領域', id: 'GEN_HUMANITIES' },
    { label: '　　社會領域', id: 'GEN_SOCIAL' },
    { label: '　　自然領域', id: 'GEN_NATURAL' },
    { label: '　　統合領域', id: 'GEN_INTEGRATED' },
    { label: '體育必修（不計總學分）', id: 'PE_REQUIRED' },
    { label: '體育超修（計外系）', id: 'PE_OVERFLOW' },
    { label: '通識超修（計外系）', id: 'GEN_ED_OVERFLOW' },
    { label: '自由／外系學分', id: 'FREE_ELECTIVE' },
  ];
  const capRows = audit.buckets.filter(x => x.kind === 'constraint' && x.bucket_id !== 'BLACKLIST_INFO_LITERACY');

  return (
    <div className="panel">
      <div className="panel-header">
        <div>
          <h3 className="panel-title">已通過學分進度表（Summary）</h3>
          <div className="panel-sub">依目前審計納入狀態即時計算；未達標項目顯示缺口。</div>
        </div>
      </div>

      <div className="kpi-grid">
        <div className="kpi"><div className="kpi-label">總有效學分</div><div className={`kpi-value ${audit.passed ? 'good' : ''}`}>{fmtCredits(audit.total_valid_credits)} / {fmtCredits(audit.effective_total_min_credits)}</div></div>
        <div className="kpi"><div className="kpi-label">總缺口</div><div className={`kpi-value ${audit.total_deficit_credits > 0 ? 'bad' : 'good'}`}>{fmtCredits(audit.total_deficit_credits)}</div></div>
        <div className="kpi"><div className="kpi-label">畢業審計</div><div className={`kpi-value ${audit.passed ? 'good' : 'bad'}`}>{audit.passed ? '通過' : '未通過'}</div></div>
        <div className="kpi"><div className="kpi-label">自由學分提示</div><div className="kpi-value small">{audit.free_credit_hint != null ? `仍缺 ${fmtCredits(audit.free_credit_hint)} 學分（可由合法外系/選修補足）` : '—'}</div></div>
      </div>

      <div className="summary-layout">
        <div style={{ overflowX: 'auto' }}>
          <table className="data-table">
            <thead><tr><th>項目</th><th className="num">進度</th><th>狀態 / 缺口</th><th>進度條</th></tr></thead>
            <tbody>
              {rows.map(r => {
                if (r.total) {
                  const ok = audit.total_deficit_credits <= 0;
                  return (
                    <tr key={r.id}>
                      <td><strong>{r.label}</strong></td>
                      <td className="num"><strong>{fmtCredits(audit.total_valid_credits)}/{fmtCredits(audit.effective_total_min_credits)}</strong></td>
                      <td className={ok ? 'status-ok' : 'status-bad'}>{ok ? '達標' : `缺 ${fmtCredits(audit.total_deficit_credits)} 學分`}</td>
                      <td><Progress value={audit.total_valid_credits} max={audit.effective_total_min_credits} /></td>
                    </tr>
                  );
                }
                const br = b(r.id);
                if (!br) return null;
                return <BucketRow key={r.id} label={r.label} br={br} />;
              })}
            </tbody>
          </table>
        </div>

        <div>
          <div className="subtle" style={{ marginBottom: 8, fontWeight: 600, color: '#bdbdbd' }}>Boolean Gates（非學分門檻）</div>
          <table className="data-table" style={{ marginBottom: 16 }}>
            <thead><tr><th>門檻</th><th>狀態</th><th>來源 / 操作</th></tr></thead>
            <tbody>
              {audit.gates.map(g => {
                const state = gates.find(x => x.gate_id === g.gate_id);
                const byCourse = g.satisfied_by === 'course';
                return (
                  <tr key={g.gate_id}>
                    <td>{g.name}</td>
                    <td className={g.passed ? 'status-ok' : 'status-bad'}>{g.passed ? '通過' : '未通過'}</td>
                    <td>
                      {byCourse ? <span className="subtle">由課程紀錄滿足</span> : (
                        <label className="gate-toggle">
                          <input type="checkbox" checked={!!state?.passed} onChange={e => onRun('更新 gate', () => api.setGate(g.gate_id, e.target.checked).then(() => {}))} />
                          手動標記通過
                        </label>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>

          <div className="subtle" style={{ marginBottom: 8, fontWeight: 600, color: '#bdbdbd' }}>上限 / 黑名單使用狀況</div>
          <table className="data-table">
            <thead><tr><th>規則</th><th className="num">已計入</th><th className="num">上限</th><th>狀態</th></tr></thead>
            <tbody>
              {capRows.map(c => {
                const over = c.voided.length > 0;
                return (
                  <tr key={c.bucket_id}>
                    <td>{c.name}</td>
                    <td className="num">{c.max_courses != null ? c.kept.length : fmtCredits(c.allocated_credits)}</td>
                    <td className="num">{c.max_courses != null ? `${c.max_courses} 門` : (c.max_credits != null ? `${fmtCredits(c.max_credits)} 學分` : '—')}</td>
                    <td className={over ? 'status-bad' : 'muted'}>
                      {over ? `超限作廢：${c.voided.join('、')}` : (c.max_courses != null ? `已用 ${c.kept.length}/${c.max_courses} 門` : '正常')}
                    </td>
                  </tr>
                );
              })}
              {capRows.length === 0 && <tr><td colSpan={4} className="muted">無。</td></tr>}
            </tbody>
          </table>
          <div className="footer-note">「資訊素養：程式設計與AI應用」為黑名單：修習亦不採計（max_credits=0, overflow=NONE）。</div>
        </div>
      </div>
    </div>
  );
}

function BucketRow({ label, br }: { label: string; br: any }) {
  const hasCourseMin = br.min_courses != null && br.min_courses > 0;
  const hasCreditMin = br.min_credits != null && br.min_credits > 0;
  const parts: string[] = [];
  if (hasCreditMin) parts.push(`${fmtCredits(br.allocated_credits)}/${fmtCredits(br.min_credits)} 學分`);
  else if (br.max_credits != null) parts.push(`${fmtCredits(br.allocated_credits)}/${fmtCredits(br.max_credits)} 學分`);
  else parts.push(`${fmtCredits(br.allocated_credits)} 學分`);
  if (hasCourseMin) parts.push(`${br.allocated_courses_count}/${br.min_courses} 門`);

  const deficitParts: string[] = [];
  if (br.deficit_credits > 0) deficitParts.push(`缺 ${fmtCredits(br.deficit_credits)} 學分`);
  if (br.deficit_courses_count > 0) deficitParts.push(`缺 ${br.deficit_courses_count} 門`);
  if (br.deficit_courses?.length > 0) deficitParts.push(`缺課：${br.deficit_courses.join('、')}`);

  const ok = br.passed;
  const progressMax = hasCreditMin ? br.min_credits : (br.max_credits ?? 0);
  const progressVal = br.allocated_credits;
  return (
    <tr>
      <td>{label}{br.counts_toward_total === false && <span className="subtle">（不計總學分）</span>}</td>
      <td className="num">{parts.join(' / ')}</td>
      <td className={ok ? 'status-ok' : 'status-bad'}>
        {ok ? '達標' : (deficitParts.join('；') || '未達標')}
      </td>
      <td>{progressMax > 0 ? <Progress value={progressVal} max={progressMax} /> : <span className="subtle">—</span>}</td>
    </tr>
  );
}

function Progress({ value, max }: { value: number; max: number }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  const over = value > max && max > 0;
  const full = value >= max && max > 0;
  return <div className="progress" title={`${fmtCredits(value)} / ${fmtCredits(max)}`}><span className={over ? 'over' : (full ? 'full' : '')} style={{ width: `${pct}%` }} /></div>;
}

function SimulateModal({ include, onClose }: { include: Status[]; onClose: () => void }) {
  const [rows, setRows] = useState<Candidate[]>([{ course_code: '', name: '', credits: 3, category: 'CORE_ELECTIVE', tags: [], prerequisites: [] }]);
  const [result, setResult] = useState<SimulateOut | null>(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);

  function setRow(i: number, patch: Partial<Candidate>) { setRows(rs => rs.map((r, idx) => idx === i ? { ...r, ...patch } : r)); }
  async function run() {
    const candidates = rows.filter(r => r.name.trim()).map(r => ({ ...r, name: r.name.trim(), course_code: r.course_code.trim() }));
    if (!candidates.length) { setErr('請至少輸入一門候選課程名稱。'); return; }
    setBusy(true); setErr('');
    try { setResult(await api.simulate(candidates, include)); }
    catch (e: any) { setErr(e.message || String(e)); }
    finally { setBusy(false); }
  }

  return (
    <div className="modal-overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" style={{ width: 'min(1100px, 100%)' }}>
        <div className="modal-header">
          <h2>What-If 選課試算</h2>
          <button className="drawer-close" onClick={onClose}><X size={16} /></button>
        </div>
        <div className="subtle" style={{ marginBottom: 12 }}>不寫入資料庫；以目前納入狀態（{include.join(', ')}）為基準模擬。</div>
        <div className="sim-grid">
          <div>
            {rows.map((r, i) => (
              <div key={i} className="result-card">
                <div className="result-head">
                  <strong className="subtle">候選 {i + 1}</strong>
                  {rows.length > 1 && <button className="btn ghost" onClick={() => setRows(rs => rs.filter((_, idx) => idx !== i))}>移除</button>}
                </div>
                <div className="form-grid">
                  <div className="field full"><label>課名 *</label><input value={r.name} onChange={e => setRow(i, { name: e.target.value })} /></div>
                  <div className="field"><label>課號</label><input value={r.course_code} onChange={e => setRow(i, { course_code: e.target.value })} /></div>
                  <div className="field"><label>學分</label><input type="number" step="0.5" min="0" value={r.credits} onChange={e => setRow(i, { credits: Number(e.target.value) })} /></div>
                  <div className="field"><label>類別</label><select value={r.category} onChange={e => setRow(i, { category: e.target.value as Category })}>{(Object.keys(CATEGORY_LABEL) as Category[]).map(c => <option key={c} value={c}>{CATEGORY_LABEL[c]}</option>)}</select></div>
                  <div className="field"><label>標籤（逗號）</label><input value={r.tags.join(', ')} onChange={e => setRow(i, { tags: parseList(e.target.value) })} /></div>
                  <div className="field full"><label>先修（逗號）</label><input value={r.prerequisites.join(', ')} onChange={e => setRow(i, { prerequisites: parseList(e.target.value) })} /></div>
                </div>
              </div>
            ))}
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="btn" onClick={() => setRows(rs => [...rs, { course_code: '', name: '', credits: 3, category: 'ELECTIVE', tags: [], prerequisites: [] }])}>+ 增加一門</button>
              <button className="btn primary" onClick={run} disabled={busy}>{busy ? '計算中…' : '執行試算'}</button>
            </div>
            {err && <div className="err-banner" style={{ marginTop: 10 }}>{err}</div>}
          </div>
          <div>
            {!result && <div className="empty">尚未試算。</div>}
            {result && (
              <>
                <div className="kpi-grid" style={{ marginBottom: 12 }}>
                  <div className="kpi"><div className="kpi-label">基準總學分</div><div className="kpi-value">{fmtCredits(result.base.total_valid_credits)}</div></div>
                  <div className="kpi"><div className="kpi-label">全部納入後</div><div className="kpi-value">{fmtCredits(result.combined.total_valid_credits)}</div></div>
                  <div className="kpi"><div className="kpi-label">總缺口</div><div className="kpi-value small">{fmtCredits(result.base.total_deficit_credits)} → {fmtCredits(result.combined.total_deficit_credits)}</div></div>
                </div>
                {result.analyses.map((a, i) => (
                  <div key={i} className="result-card">
                    <div className="result-head">
                      <div><strong>{a.candidate.name || '(未命名)'}</strong> <span className="subtle">({fmtCredits(a.candidate.credits)} 學分)</span></div>
                      <span className={`label-pill label-${a.label}`}>{a.label}</span>
                    </div>
                    <div className="subtle" style={{ color: '#cfcfcf' }}>
                      <div>計入 {fmtCredits(a.counted_credits)} / 浪費 <span style={{ color: a.wasted_credits > 0 ? '#e0a0a0' : '#cfcfcf' }}>{fmtCredits(a.wasted_credits)}</span> / delta {fmtCredits(a.total_delta)}</div>
                      <div style={{ marginTop: 4 }}>分配：{a.allocation_log || '（無）'}</div>
                      {a.fills_buckets.length > 0 && <div style={{ marginTop: 4 }}>填補缺口：{a.fills_buckets.map(f => `${f.name} (${fmtCredits(f.deficit_before)}→${fmtCredits(f.deficit_after)})`).join('、')}</div>}
                      {a.warnings.length > 0 && <div style={{ marginTop: 4, color: '#e0a0a0' }}>擋修警告：{a.warnings.join('；')}</div>}
                      {a.note && <div style={{ marginTop: 4 }} className="subtle">{a.note}</div>}
                    </div>
                  </div>
                ))}
              </>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function RulesModal({ rulesets, audit, gates, onRun, onReload, onClose }: {
  rulesets: RulesetSummary[]; audit: AuditResult | null; gates: GateState[];
  onRun: (name: string, fn: () => Promise<void>) => Promise<void>; onReload: () => void; onClose: () => void;
}) {
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');
  const active = rulesets.find(r => r.is_active);
  const flags = audit?.active_flags || [];
  const knownFlags = Object.keys(active?.extra_credit_flags || { overseas_mid5_extra: 12 });

  async function toggleFlag(flag: string) {
    const next = flags.includes(flag) ? flags.filter(f => f !== flag) : [...flags, flag];
    await onRun('更新設定', () => api.putSettings(next).then(() => {}));
  }
  async function doImport(file: File) {
    setErr(''); setMsg('');
    try {
      const text = await file.text();
      const res = file.name.toLowerCase().endsWith('.csv') ? await api.importCsv(text) : await api.importJson(JSON.parse(text));
      setMsg(`匯入完成：新增 ${res.courses_created}、更新 ${res.courses_updated}、gate 更新 ${res.gates_updated}、ruleset 新建 ${res.ruleset_created}`);
      onReload();
    } catch (e: any) { setErr(e.message || String(e)); }
  }

  return (
    <div className="modal-overlay" onClick={e => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal" style={{ width: 'min(980px, 100%)' }}>
        <div className="modal-header">
          <h2>規則 / 備份 / 匯入匯出</h2>
          <button className="drawer-close" onClick={onClose}><X size={16} /></button>
        </div>
        <div className="sim-grid">
          <div>
            <div className="drawer-section-title">規則版本</div>
            <table className="data-table" style={{ marginBottom: 16 }}>
              <thead><tr><th>名稱</th><th>學年度</th><th className="num">畢業學分</th><th>狀態</th><th></th></tr></thead>
              <tbody>
                {rulesets.map(rs => (
                  <tr key={rs.id}>
                    <td>{rs.name}<div className="subtle">{rs.source_file || '（手動/匯入）'}</div></td>
                    <td>{rs.applicable_year}</td>
                    <td className="num">{fmtCredits(rs.total_min_credits)}</td>
                    <td className={rs.is_active ? 'status-ok' : 'muted'}>{rs.is_active ? '使用中' : '—'}</td>
                    <td>{!rs.is_active && <button className="btn" onClick={() => onRun('切換規則', () => api.activateRuleset(rs.id).then(() => {}))}>啟用</button>}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="drawer-section-title">額外學分旗標</div>
            {knownFlags.map(f => (
              <label key={f} className="gate-toggle" style={{ marginBottom: 8, display: 'flex' }}>
                <input type="checkbox" checked={flags.includes(f)} onChange={() => toggleFlag(f)} />
                <span className="mono">{f}</span>
                <span className="subtle">（海外中五學制等 +12）</span>
              </label>
            ))}
            <div className="footer-note">規則檔：<span className="mono">seeds/rules_113.json</span>（公開、可 commit）。啟動時冪等匯入；已存在規則不覆寫。</div>
          </div>

          <div>
            <div className="drawer-section-title">備份 / 還原（個人資料）</div>
            <div className="subtle" style={{ marginBottom: 10 }}>匯出檔含個人成績/修課紀錄，請存 <span className="mono">private/</span> 或 <span className="mono">backups/</span>（已 gitignore），勿 commit。</div>
            <div style={{ display: 'flex', gap: 8, marginBottom: 12 }}>
              <button className="btn primary" onClick={async () => { const r = await fetch(api.exportUrl('json')); const b = await r.blob(); const cd=r.headers.get('content-disposition')||''; const m=cd.match(/filename="?([^";]+)"?/); downloadBlob(m?.[1]||'course-helper.json', b); }}>匯出 JSON</button>
              <button className="btn" onClick={async () => { const r = await fetch(api.exportUrl('csv')); const b = await r.blob(); const cd=r.headers.get('content-disposition')||''; const m=cd.match(/filename="?([^";]+)"?/); downloadBlob(m?.[1]||'course-helper.csv', b); }}>匯出 CSV</button>
            </div>
            <label className="field"><span className="subtle">匯入 JSON / CSV（upsert，不清空既有）</span>
              <input type="file" accept=".json,.csv" onChange={e => { const f = e.target.files?.[0]; if (f) doImport(f); e.target.value=''; }} />
            </label>
            {msg && <div style={{ marginTop: 10, color: '#7fcb93', fontSize: 13 }}>{msg}</div>}
            {err && <div className="err-banner" style={{ marginTop: 10 }}>{err}</div>}

            <div className="drawer-section-title" style={{ marginTop: 16 }}>推送前自檢</div>
            <pre className="audit-box" style={{ margin: 0 }}>{`git status
git ls-files | grep -E '\\.env$|pgdata|private/|backups/|\\.dump$|\\.sql$' || echo OK
git check-ignore -v .env private/ pgdata/ backups/ grade/`}</pre>
          </div>
        </div>
      </div>
    </div>
  );
}

interface ScheduleBlock {
  key: string;
  placement: SchedulePlacement;
  course: Course;
  day: number;
  startIdx: number;
  span: number;
  lane: number;
  lanes: number;
  conflict: boolean;
  conflictNames: string[];
}

const TT_ROW_HEIGHT = 46;

function layoutDay(
  day: number,
  placements: SchedulePlacement[],
  coursesById: Map<number, Course>,
): ScheduleBlock[] {
  type Run = { start: number; span: number; placement: SchedulePlacement };
  const runs: Run[] = [];
  for (const placement of placements) {
    for (const slot of placement.slots) {
      if (slot.day !== day) continue;
      const indices = Array.from(new Set(slot.periods.map(p => PERIODS.findIndex(x => x.code === p))))
        .filter(i => i >= 0).sort((a, b) => a - b);
      let start = -1, prev = -1;
      for (const i of [...indices, -99]) {
        if (start >= 0 && i !== prev + 1) {
          runs.push({ start, span: prev - start + 1, placement });
          start = -1;
        }
        if (i >= 0 && start < 0) start = i;
        prev = i;
      }
    }
  }
  runs.sort((a, b) => a.start - b.start || b.span - a.span);

  const clusters: Run[][] = [];
  let current: Run[] = [];
  let clusterEnd = -1;
  for (const run of runs) {
    if (current.length && run.start >= clusterEnd) {
      clusters.push(current); current = []; clusterEnd = -1;
    }
    current.push(run);
    clusterEnd = Math.max(clusterEnd, run.start + run.span);
  }
  if (current.length) clusters.push(current);

  const blocks: ScheduleBlock[] = [];
  for (const cluster of clusters) {
    const laneEnds: number[] = [];
    for (const run of cluster) {
      let lane = laneEnds.findIndex(end => end <= run.start);
      if (lane < 0) { lane = laneEnds.length; laneEnds.push(run.start); }
      laneEnds[lane] = run.start + run.span;
      const others = cluster.filter(o => o !== run && o.start < run.start + run.span && run.start < o.start + o.span);
      const course = coursesById.get(run.placement.course_id);
      blocks.push({
        key: `${run.placement.course_id}-${run.start}-${lane}`,
        placement: run.placement,
        course: course || { id: run.placement.course_id, course_code: '', name: `#${run.placement.course_id}`, credits: 0, category: 'ELECTIVE', tags: [], status: 'NO_STATUS', semester: null, prerequisites: [], notes: null },
        day, startIdx: run.start, span: run.span, lane, lanes: laneEnds.length,
        conflict: others.length > 0,
        conflictNames: Array.from(new Set(others.map(o => coursesById.get(o.placement.course_id)?.name || `#${o.placement.course_id}`))),
      });
    }
  }
  return blocks;
}

function SchedulePage({ onReload }: { onReload: () => Promise<void> }) {
  const [year, setYear] = useState('1152');
  const [data, setData] = useState<TimetableView | null>(null);
  const [busy, setBusy] = useState('');
  const [err, setErr] = useState('');
  const [notice, setNotice] = useState('');
  const [showWeekend, setShowWeekend] = useState(false);
  const [dragCourseId, setDragCourseId] = useState<number | null>(null);
  const [dropCell, setDropCell] = useState<{ day: number; idx: number } | null>(null);

  const refresh = useCallback(async (y: string) => {
    const [view] = await Promise.all([api.getTimetable(y), onReload()]);
    setData(view);
  }, [onReload]);

  useEffect(() => {
    let cancelled = false;
    setErr('');
    api.getTimetable(year).then(v => { if (!cancelled) setData(v); })
      .catch((e: any) => { if (!cancelled) setErr(e.message || String(e)); });
    return () => { cancelled = true; };
  }, [year]);

  const coursesById = useMemo(() => {
    const m = new Map<number, Course>();
    for (const c of data?.candidates || []) m.set(c.course.id, c.course);
    return m;
  }, [data]);

  const conflictKeys = useMemo(() => new Set(
    (data?.conflicts || []).map(c => `${c.day}:${c.period}`)
  ), [data]);

  async function run(name: string, fn: () => Promise<void>) {
    setBusy(name); setErr(''); setNotice('');
    try { await fn(); }
    catch (e: any) { setErr(e.message || String(e)); }
    finally { setBusy(''); }
  }

  async function sync(courseIds?: number[]) {
    await run('sync', async () => {
      const res = await api.syncTimetable(year, courseIds);
      setNotice(`爬取完成：成功 ${res.synced.length}、查無 ${res.not_found.length}、失敗 ${res.failed.length}`);
      await refresh(year);
    });
  }

  async function place(courseId: number, slots?: { day: number; periods: string[] }[]) {
    await run('place', async () => {
      let info = coursesById.get(courseId)?.timetable_info;
      if (!slots && !info?.slots?.length) {
        const res = await api.syncTimetable(year, [courseId]);
        await refresh(year);
        if (!res.synced.length) {
          setErr(`課號查無上課時間（${res.not_found.length ? '查無資料' : '爬取失敗'}），請先確認課號與學年期。`);
          return;
        }
        info = res.synced[0] as any;
      }
      await api.putPlacement({ year, course_id: courseId, ...(slots ? { slots, source: 'manual' } : {}) });
      setNotice(slots ? '已手動放入課表。' : '已依爬取的上課時間放入課表。');
      await refresh(year);
    });
  }

  async function remove(courseId: number) {
    await run('remove', async () => {
      await api.deletePlacement(year, courseId);
      setNotice('已從課表移除。');
      await refresh(year);
    });
  }

  async function clearAll() {
    if (!confirm(`清空 ${year} 學年期的全部課表配置？`)) return;
    await run('clear', async () => {
      const r = await api.clearPlacements(year);
      setNotice(`已清空 ${r.deleted} 筆配置。`);
      await refresh(year);
    });
  }

  const days = WEEKDAYS.filter(w => showWeekend || w.day <= 5);
  const todoCount = (data?.candidates || []).filter(c => !c.placement).length;
  const yearOptions = Array.from(new Set(['1152', '1151', '1142', '1141', '1132', '1131', year])).sort().reverse();

  return (
    <div className="schedule-page">
      <div className="schedule-bar">
        <div className="schedule-bar-left">
          <label className="schedule-field">學年期
            <select value={year} onChange={e => setYear(e.target.value)}>
              {yearOptions.map(y => <option key={y} value={y}>{y}</option>)}
            </select>
          </label>
          <button className="btn primary" disabled={!!busy} onClick={() => void sync()}>
            {busy === 'sync' ? '爬取中…' : '爬取上課時間'}
          </button>
          <label className="gate-toggle"><input type="checkbox" checked={showWeekend} onChange={e => setShowWeekend(e.target.checked)} /> 顯示週末</label>
        </div>
        <div className="schedule-bar-right">
          <span className="subtle">Todo {todoCount} · 已排 {data?.placements.length || 0}{(data?.conflicts.length || 0) > 0 && ` · 衝突 ${data?.conflicts.length} 格`}{busy ? ` · ${busy}…` : ''}</span>
          <button className="btn ghost" disabled={!!busy || !data?.placements.length} onClick={() => void clearAll()}>清空課表</button>
        </div>
      </div>
      {notice && <div className="schedule-notice">{notice}</div>}
      {err && <div className="err-banner">{err}</div>}

      <div className="schedule-body">
        <aside className="schedule-sidebar">
          <div className="schedule-side-title">
            <span>Todo 課程（PLANNED）</span>
            <span className="col-count">{todoCount}</span>
          </div>
          <div className="schedule-side-hint">點選卡片依爬取時間放入；拖曳到格子可手動放置。課表配置不影響課程狀態，狀態請於 Kanban 自行調整。</div>
          <div className="schedule-side-list">
            {(data?.candidates || []).map(c => {
              const info = c.course.timetable_info;
              const placed = !!c.placement;
              return (
                <div key={c.course.id} className={`schedule-item ${placed ? 'placed' : ''}`}
                  draggable onDragStart={e => { setDragCourseId(c.course.id); e.dataTransfer.setData('text/plain', String(c.course.id)); }}
                  onDragEnd={() => { setDragCourseId(null); setDropCell(null); }}
                  onClick={() => { if (!placed) void place(c.course.id); }}>
                  <div className="schedule-item-head">
                    <strong>{c.course.name}</strong>
                    {c.course.course_code && <span className="card-code mono">{c.course.course_code}</span>}
                  </div>
                  <div className="schedule-item-meta">
                    <span className={`pill ${placed ? 'pill-status-IN_PROGRESS' : 'pill-status-PLANNED'}`}>{placed ? '已排入 · In Progress' : 'Todo'}</span>
                    <span className="subtle">{fmtCredits(c.course.credits)} 學分</span>
                  </div>
                  <div className="schedule-item-time">
                    {info?.class_time || (info?.class_time_raw ? `原始碼 ${info.class_time_raw}` : '尚未爬取上課時間')}
                  </div>
                  {(info?.classroom || placed) && (
                    <div className="schedule-item-foot">
                      {info?.classroom && <span className="subtle">{info.classroom}</span>}
                      {placed && <button className="btn ghost tiny-btn" onClick={e => { e.stopPropagation(); void remove(c.course.id); }}>移除</button>}
                    </div>
                  )}
                  {!info?.slots?.length && !placed && <button className="btn tiny-btn" onClick={e => { e.stopPropagation(); void sync([c.course.id]); }}>只爬取這門</button>}
                </div>
              );
            })}
            {!data?.candidates.length && (
              <div className="empty" style={{ padding: 16 }}>
                目前沒有 Todo（PLANNED）課程。可先將 Kanban 卡片拖到 Todo 欄，或新增課程。
              </div>
            )}
          </div>
        </aside>

        <div className="schedule-main">
          <div className="tt-grid" style={{ ['--tt-days' as any]: days.length }}>
            <div className="tt-time-col">
              <div className="tt-day-head">節次</div>
              {PERIODS.map(p => (
                <div key={p.code} className="tt-period-label">
                  <span className="mono">{p.code}</span>
                  <span>{p.start}–{p.end}</span>
                </div>
              ))}
            </div>
            {days.map(w => {
              const blocks = layoutDay(w.day, data?.placements || [], coursesById);
              const maxLanes = Math.max(1, ...blocks.map(b => b.lanes));
              return (
                <div className="tt-day-col" key={w.day}>
                  <div className="tt-day-head">{w.label}</div>
                  <div className="tt-day-body"
                    style={{ gridTemplateColumns: `repeat(${maxLanes}, 1fr)`, ['--tt-row-h' as any]: `${TT_ROW_HEIGHT}px` }}
                    onDragOver={e => {
                      if (dragCourseId == null) return;
                      e.preventDefault();
                      const rect = e.currentTarget.getBoundingClientRect();
                      const idx = Math.max(0, Math.min(PERIODS.length - 1, Math.floor((e.clientY - rect.top) / TT_ROW_HEIGHT)));
                      setDropCell({ day: w.day, idx });
                    }}
                    onDragLeave={() => setDropCell(c => c && c.day === w.day ? null : c)}
                    onDrop={e => {
                      e.preventDefault();
                      const id = dragCourseId ?? Number(e.dataTransfer.getData('text/plain'));
                      const rect = e.currentTarget.getBoundingClientRect();
                      const idx = Math.max(0, Math.min(PERIODS.length - 1, Math.floor((e.clientY - rect.top) / TT_ROW_HEIGHT)));
                      setDragCourseId(null); setDropCell(null);
                      if (id) void place(id, [{ day: w.day, periods: [PERIODS[idx].code] }]);
                    }}
                  >
                    {PERIODS.map((p, idx) => (
                      <div key={p.code} className={`tt-slot-line ${idx === 4 ? 'afternoon' : ''}`}
                        style={{ gridRow: idx + 1, gridColumn: `1 / -1` }} />
                    ))}
                    {dropCell?.day === w.day && (
                      <div className="tt-drop-marker" style={{ gridRow: dropCell.idx + 1, gridColumn: `1 / -1` }} />
                    )}
                    {blocks.map(b => {
                      const isConflict = b.conflict || b.placement.slots.some(s =>
                        s.day === b.day && s.periods.some(p => conflictKeys.has(`${b.day}:${p}`)));
                      return (
                        <div key={b.key}
                          className={`tt-block ${isConflict ? 'conflict' : ''} ${b.placement.source === 'manual' ? 'manual' : ''}`}
                          style={{ gridRow: `${b.startIdx + 1} / span ${b.span}`, gridColumn: b.lane + 1 }}
                          title={[
                            `${b.course.name} ${b.course.course_code || ''}`,
                            `${PERIODS[b.startIdx].start}–${PERIODS[b.startIdx + b.span - 1].end}`,
                            b.placement.classroom || '',
                            isConflict ? `時間衝突：${b.conflictNames.join('、') || '與其他課程重疊'}` : '',
                            '按 × 從課表移除',
                          ].filter(Boolean).join('\n')}
                        >
                          <div className="tt-block-top">
                            <strong>{b.course.name}</strong>
                            <button className="tt-block-remove" title="從課表移除"
                              onClick={() => void remove(b.placement.course_id)}>×</button>
                          </div>
                          <div className="tt-block-meta">
                            {b.course.course_code && <span className="mono">{b.course.course_code}</span>}
                            {b.placement.classroom && <span>{b.placement.classroom}</span>}
                          </div>
                          {isConflict && <div className="tt-block-warn">! 衝突</div>}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
}
