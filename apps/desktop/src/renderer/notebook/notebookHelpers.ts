import type {
  NotebookArtifactSummary,
  NotebookHistoryItem,
  NotebookTodoItem
} from '../../shared/ipc';
import { t, type I18nKey, type SupportedLocale } from '../../shared/i18n';

const ARTIFACT_KIND_KEYS: Record<string, I18nKey> = {
  web_research: 'nb.kind.web_research',
  doc_summary: 'nb.kind.doc_summary',
  clipboard_note: 'nb.kind.clipboard_note',
  file_organize: 'nb.kind.file_organize',
  system_report: 'nb.kind.system_report',
  mcp_result: 'nb.kind.mcp_result'
};

export function formatArtifactKindBadge(
  kind: string,
  locale: SupportedLocale = 'zh-CN'
): string {
  const key = ARTIFACT_KIND_KEYS[kind] ?? 'nb.kind.default';
  return t(locale, key);
}

export function formatHistorySourceChip(
  source?: string,
  locale: SupportedLocale = 'zh-CN'
): { icon: string; label: string } {
  switch (source) {
    case 'voice':
      return { icon: '🎙️', label: t(locale, 'nb.hist.src.voice') };
    case 'proactive':
    case 'screen':
      return { icon: '👁️', label: t(locale, 'nb.hist.src.screen') };
    case 'task':
    case 'bg_task':
      return { icon: '📑', label: t(locale, 'nb.hist.src.bg_task') };
    case 'text':
    default:
      return { icon: '⌨️', label: t(locale, 'nb.hist.src.text') };
  }
}

export function filterArtifactSummaries(
  artifacts: readonly NotebookArtifactSummary[],
  query: string,
  locale: SupportedLocale = 'zh-CN'
): NotebookArtifactSummary[] {
  const q = query.trim().toLowerCase();
  if (!q) return [...artifacts];
  return artifacts.filter((item) => {
    const title = (item.title || '').toLowerCase();
    const summary = (item.summary || '').toLowerCase();
    const kind = formatArtifactKindBadge(item.kind, locale).toLowerCase();
    const tags = (item.tags || []).join(' ').toLowerCase();
    return title.includes(q) || summary.includes(q) || kind.includes(q) || tags.includes(q);
  });
}

export function filterHistoryItems(
  items: readonly NotebookHistoryItem[],
  query: string,
  locale: SupportedLocale = 'zh-CN'
): NotebookHistoryItem[] {
  const q = query.trim().toLowerCase();
  if (!q) return [...items];
  return items.filter((item) => {
    const content = (item.content || '').toLowerCase();
    const userText = (item.user_text || '').toLowerCase();
    const assistantText = (item.assistant_text || '').toLowerCase();
    const chip = formatHistorySourceChip(item.source, locale).label.toLowerCase();
    return (
      content.includes(q) ||
      userText.includes(q) ||
      assistantText.includes(q) ||
      chip.includes(q)
    );
  });
}

export function sortTodoItems(todos: readonly NotebookTodoItem[]): NotebookTodoItem[] {
  return [...todos].sort((a, b) => {
    if (a.done !== b.done) return a.done ? 1 : -1;
    return (b.created_at ?? 0) - (a.created_at ?? 0);
  });
}

export function formatRemainingSeconds(totalSeconds: number): string {
  const clamped = Math.max(0, Math.floor(totalSeconds));
  const mins = Math.floor(clamped / 60);
  const secs = clamped % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export function formatTimestampShort(tsSec?: number): string {
  if (!tsSec || !Number.isFinite(tsSec)) return '';
  const d = new Date(tsSec * 1000);
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const dd = String(d.getDate()).padStart(2, '0');
  const hh = String(d.getHours()).padStart(2, '0');
  const mi = String(d.getMinutes()).padStart(2, '0');
  return `${mm}-${dd} ${hh}:${mi}`;
}
