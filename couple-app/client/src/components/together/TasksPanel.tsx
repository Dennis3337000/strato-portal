import { useCallback, useEffect, useMemo, useState } from 'react';
import { Check, ListChecks, Plus, Repeat as RepeatIcon, Undo2, X } from 'lucide-react';
import { daysFromToday, featuresApi, formatDateDe } from '../../featuresApi';
import type { Assignee, Repeat, Task } from '../../featuresApi';
import { EmptyState, ErrorState, LoadingState, Segmented, errMsg, inputCls, me, other, partnerName, partnerText, primaryBtn } from './shared';
import type { PanelProps } from './shared';

const REPEAT_LABEL: Record<Repeat, string> = { none: 'Einmalig', daily: 'Täglich', weekly: 'Wöchentlich', monthly: 'Monatlich' };

type Filter = 'all' | 'mine' | 'theirs';

function dueLabel(due: string | null): { text: string; cls: string } | null {
  if (!due) return null;
  const d = daysFromToday(due);
  if (d < 0) return { text: d === -1 ? 'seit gestern' : `${-d} Tage überfällig`, cls: 'text-rose-600 bg-rose-50' };
  if (d === 0) return { text: 'heute', cls: 'text-amber-700 bg-amber-50' };
  if (d === 1) return { text: 'morgen', cls: 'text-purple-700 bg-purple-50' };
  if (d < 7) return { text: `in ${d} Tagen`, cls: 'text-gray-600 bg-gray-100' };
  return { text: formatDateDe(due, false), cls: 'text-gray-500 bg-gray-100' };
}

export default function TasksPanel({ profile, role, showToast }: PanelProps) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<Filter>('all');
  const [showDone, setShowDone] = useState(false);

  const [title, setTitle] = useState('');
  const [assignee, setAssignee] = useState<Assignee>('Beide');
  const [due, setDue] = useState('');
  const [repeat, setRepeat] = useState<Repeat>('none');
  const [busy, setBusy] = useState(false);

  const myself = me(role);

  const load = useCallback(async () => {
    setError(null);
    try {
      setTasks(await featuresApi.listTasks());
    } catch (e) {
      setError(errMsg(e));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!title.trim()) return;
    setBusy(true);
    try {
      const created = await featuresApi.addTask({ title: title.trim(), assignee, due_date: due || null, repeat, created_by: myself });
      setTasks(prev => [created, ...prev]);
      setTitle('');
      setDue('');
      setRepeat('none');
      showToast('Aufgabe angelegt ✅');
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    } finally {
      setBusy(false);
    }
  };

  const toggle = async (t: Task) => {
    try {
      const res = await featuresApi.setTaskDone(t.id, !t.is_done, myself);
      setTasks(prev => {
        const updated = prev.map(x => (x.id === t.id ? res.task : x));
        return res.next_task ? [res.next_task, ...updated] : updated;
      });
      if (!t.is_done) showToast(res.next_task ? `Erledigt! Nächstes Mal: ${formatDateDe(res.next_task.due_date, false)} 🔁` : 'Erledigt! 🎉');
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const remove = async (t: Task) => {
    if (!window.confirm(`"${t.title}" löschen?`)) return;
    try {
      await featuresApi.deleteTask(t.id);
      setTasks(prev => prev.filter(x => x.id !== t.id));
    } catch (err) {
      showToast(`Fehler: ${errMsg(err)}`);
    }
  };

  const { open, done } = useMemo(() => {
    const matches = (t: Task) =>
      filter === 'all' || (filter === 'mine' ? t.assignee === myself || t.assignee === 'Beide' : t.assignee === other(myself) || t.assignee === 'Beide');
    const o = tasks.filter(t => !t.is_done && matches(t));
    o.sort((a, b) => (a.due_date ?? '9999') .localeCompare(b.due_date ?? '9999') || b.id - a.id);
    const d = tasks.filter(t => t.is_done && matches(t));
    d.sort((a, b) => (b.done_at ?? '').localeCompare(a.done_at ?? ''));
    return { open: o, done: d };
  }, [tasks, filter, myself]);

  if (loading) return <LoadingState />;
  if (error) return <ErrorState message={error} onRetry={() => { setLoading(true); load(); }} />;

  return (
    <div className="space-y-3 animate-in">
      <form onSubmit={handleAdd} className="glass-panel rounded-2xl p-3.5 space-y-2.5">
        <div className="flex gap-2">
          <input className={inputCls} placeholder="Neue Aufgabe (z.B. Bad putzen)" maxLength={120} value={title} onChange={e => setTitle(e.target.value)} required />
          <button type="submit" disabled={busy} aria-label="Aufgabe hinzufügen" className={`${primaryBtn} px-3.5 shrink-0`}>
            <Plus size={16} />
          </button>
        </div>
        <Segmented<Assignee>
          value={assignee}
          onChange={setAssignee}
          options={[
            { value: 'Partner A', label: partnerName(profile, 'Partner A') },
            { value: 'Beide', label: 'Beide' },
            { value: 'Partner B', label: partnerName(profile, 'Partner B') },
          ]}
        />
        <div className="flex gap-2">
          <input type="date" aria-label="Fällig am" className={`${inputCls} flex-1`} value={due} onChange={e => setDue(e.target.value)} />
          <select aria-label="Wiederholung" className={`${inputCls} flex-1`} value={repeat} onChange={e => setRepeat(e.target.value as Repeat)}>
            {(Object.keys(REPEAT_LABEL) as Repeat[]).map(r => (
              <option key={r} value={r}>
                {REPEAT_LABEL[r]}
              </option>
            ))}
          </select>
        </div>
      </form>

      <Segmented<Filter>
        value={filter}
        onChange={setFilter}
        options={[
          { value: 'all', label: `Alle (${tasks.filter(t => !t.is_done).length})` },
          { value: 'mine', label: 'Meine' },
          { value: 'theirs', label: partnerName(profile, other(myself)) },
        ]}
      />

      {open.length === 0 ? (
        <EmptyState icon={<ListChecks size={28} />} text="Nichts offen. Zeit füreinander! 💕" />
      ) : (
        <div className="space-y-1.5">
          {open.map(t => {
            const label = dueLabel(t.due_date);
            return (
              <div key={t.id} className="glass-panel rounded-xl p-2.5 flex items-center gap-2.5">
                <button
                  type="button"
                  onClick={() => toggle(t)}
                  aria-label={`${t.title} erledigt`}
                  className="w-5 h-5 rounded-md border-2 border-gray-300 hover:border-emerald-500 hover:bg-emerald-50 shrink-0 transition-colors"
                />
                <div className="flex-1 min-w-0">
                  <div className="text-xs font-extrabold text-gray-800 truncate">{t.title}</div>
                  <div className="flex items-center gap-1.5 text-[10px] font-bold mt-0.5 flex-wrap">
                    <span className={partnerText(t.assignee)}>{partnerName(profile, t.assignee)}</span>
                    {label && <span className={`px-1.5 py-px rounded-full ${label.cls}`}>{label.text}</span>}
                    {t.repeat !== 'none' && (
                      <span className="text-gray-400 flex items-center gap-0.5">
                        <RepeatIcon size={10} /> {REPEAT_LABEL[t.repeat]}
                      </span>
                    )}
                  </div>
                </div>
                <button type="button" aria-label="Löschen" onClick={() => remove(t)} className="text-gray-300 hover:text-rose-500 p-1 shrink-0">
                  <X size={13} />
                </button>
              </div>
            );
          })}
        </div>
      )}

      {done.length > 0 && (
        <div className="space-y-1.5">
          <button type="button" onClick={() => setShowDone(s => !s)} className="text-[11px] font-extrabold text-gray-400 hover:text-gray-700">
            {showDone ? '▾' : '▸'} Erledigt ({done.length})
          </button>
          {showDone &&
            done.slice(0, 30).map(t => (
              <div key={t.id} className="flex items-center gap-2.5 px-2.5 py-1.5 rounded-xl bg-gray-50">
                <div className="w-5 h-5 rounded-md bg-emerald-500 text-white flex items-center justify-center shrink-0">
                  <Check size={12} />
                </div>
                <div className="flex-1 min-w-0">
                  <div className="text-xs font-bold text-gray-400 line-through truncate">{t.title}</div>
                  {t.done_by && <div className="text-[10px] text-gray-400">von {partnerName(profile, t.done_by)}</div>}
                </div>
                <button type="button" aria-label="Wieder öffnen" onClick={() => toggle(t)} className="text-gray-300 hover:text-gray-700 p-1 shrink-0">
                  <Undo2 size={13} />
                </button>
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
