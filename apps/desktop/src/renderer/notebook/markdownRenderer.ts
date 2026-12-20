/**
 * Safe pure-DOM Markdown renderer for Amadeus Experiment Notebook.
 * NEVER uses innerHTML; all text goes through textContent / createTextNode,
 * and link protocols are strictly whitelisted to http(s) / mailto.
 */

export function isSafeLinkUrl(rawUrl: string): boolean {
  const trimmed = rawUrl.trim();
  if (!trimmed) return false;
  try {
    const parsed = new URL(trimmed);
    return (
      parsed.protocol === 'http:' ||
      parsed.protocol === 'https:' ||
      parsed.protocol === 'mailto:'
    );
  } catch {
    return false;
  }
}

function appendInlineNodes(parent: HTMLElement, text: string, doc: Document): void {
  // Tokenize inline code, bold, italic, and markdown links safely without HTML parsing
  const pattern =
    /(`[^`\n]+`|\*\*[^*\n]+\*\*|\*[^*\n]+\*|\[([^\]\n]+)\]\(([^)\s]+)\))/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;

  while ((match = pattern.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parent.appendChild(doc.createTextNode(text.slice(lastIndex, match.index)));
    }
    const token = match[0];
    if (token.startsWith('`') && token.endsWith('`')) {
      const codeEl = doc.createElement('code');
      codeEl.className = 'md-inline-code';
      codeEl.textContent = token.slice(1, -1);
      parent.appendChild(codeEl);
    } else if (token.startsWith('**') && token.endsWith('**')) {
      const strongEl = doc.createElement('strong');
      strongEl.textContent = token.slice(2, -2);
      parent.appendChild(strongEl);
    } else if (token.startsWith('*') && token.endsWith('*')) {
      const emEl = doc.createElement('em');
      emEl.textContent = token.slice(1, -1);
      parent.appendChild(emEl);
    } else if (token.startsWith('[')) {
      const label = match[2] ?? '';
      const href = match[3] ?? '';
      if (isSafeLinkUrl(href)) {
        const aEl = doc.createElement('a');
        aEl.className = 'md-link';
        aEl.setAttribute('href', href);
        aEl.setAttribute('target', '_blank');
        aEl.setAttribute('rel', 'noopener noreferrer');
        aEl.textContent = label;
        parent.appendChild(aEl);
      } else {
        // Unsafe protocol (javascript:, data:, etc.) downgraded to inert plain text
        parent.appendChild(doc.createTextNode(`${label} (${href})`));
      }
    }
    lastIndex = pattern.lastIndex;
  }

  if (lastIndex < text.length) {
    parent.appendChild(doc.createTextNode(text.slice(lastIndex)));
  }
}

function splitTableRow(line: string): string[] {
  const trimmed = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  return trimmed.split('|').map((cell) => cell.trim());
}

function isTableSeparatorLine(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes('|')) return false;
  const cells = splitTableRow(trimmed);
  return cells.length > 0 && cells.every((c) => /^:?-{3,}:?$/.test(c));
}

export function renderMarkdownToElement(
  container: HTMLElement,
  markdown: string,
  doc: Document = document
): void {
  while (container.firstChild) {
    container.removeChild(container.firstChild);
  }

  const lines = (markdown || '').replace(/\r\n?/g, '\n').split('\n');
  let i = 0;

  while (i < lines.length) {
    const line = lines[i];
    const trimmed = line.trim();

    if (!trimmed) {
      i += 1;
      continue;
    }

    // Fenced code block ```
    if (trimmed.startsWith('```')) {
      const lang = trimmed.slice(3).trim();
      const codeLines: string[] = [];
      i += 1;
      while (i < lines.length && !lines[i].trim().startsWith('```')) {
        codeLines.push(lines[i]);
        i += 1;
      }
      if (i < lines.length) i += 1; // consume closing ```
      const pre = doc.createElement('pre');
      pre.className = 'md-code-block';
      const code = doc.createElement('code');
      if (lang) {
        code.setAttribute('data-lang', lang);
      }
      code.textContent = codeLines.join('\n');
      pre.appendChild(code);
      container.appendChild(pre);
      continue;
    }

    // Horizontal rule
    if (/^(-{3,}|\*{3,}|_{3,})$/.test(trimmed)) {
      const hr = doc.createElement('hr');
      hr.className = 'md-hr';
      container.appendChild(hr);
      i += 1;
      continue;
    }

    // Headings # .. ####
    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const h = doc.createElement(`h${level}`);
      h.className = `md-h md-h${level}`;
      appendInlineNodes(h, headingMatch[2], doc);
      container.appendChild(h);
      i += 1;
      continue;
    }

    // Blockquote
    if (trimmed.startsWith('>')) {
      const quoteLines: string[] = [];
      while (i < lines.length && lines[i].trim().startsWith('>')) {
        quoteLines.push(lines[i].trim().replace(/^>\s?/, ''));
        i += 1;
      }
      const bq = doc.createElement('blockquote');
      bq.className = 'md-blockquote';
      appendInlineNodes(bq, quoteLines.join('\n'), doc);
      container.appendChild(bq);
      continue;
    }

    // Table
    if (
      trimmed.includes('|') &&
      i + 1 < lines.length &&
      isTableSeparatorLine(lines[i + 1])
    ) {
      const headers = splitTableRow(line);
      i += 2;
      const table = doc.createElement('table');
      table.className = 'md-table';
      const thead = doc.createElement('thead');
      const headTr = doc.createElement('tr');
      for (const hText of headers) {
        const th = doc.createElement('th');
        appendInlineNodes(th, hText, doc);
        headTr.appendChild(th);
      }
      thead.appendChild(headTr);
      table.appendChild(thead);

      const tbody = doc.createElement('tbody');
      while (i < lines.length && lines[i].trim().includes('|') && lines[i].trim()) {
        const rowCells = splitTableRow(lines[i]);
        const tr = doc.createElement('tr');
        for (let c = 0; c < headers.length; c += 1) {
          const td = doc.createElement('td');
          appendInlineNodes(td, rowCells[c] ?? '', doc);
          tr.appendChild(td);
        }
        tbody.appendChild(tr);
        i += 1;
      }
      table.appendChild(tbody);
      container.appendChild(table);
      continue;
    }

    // Unordered list
    if (/^[-*+]\s+/.test(trimmed)) {
      const ul = doc.createElement('ul');
      ul.className = 'md-list';
      while (i < lines.length && /^\s*[-*+]\s+/.test(lines[i])) {
        const li = doc.createElement('li');
        appendInlineNodes(li, lines[i].trim().replace(/^[-*+]\s+/, ''), doc);
        ul.appendChild(li);
        i += 1;
      }
      container.appendChild(ul);
      continue;
    }

    // Ordered list
    if (/^\d+\.\s+/.test(trimmed)) {
      const ol = doc.createElement('ol');
      ol.className = 'md-list md-olist';
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        const li = doc.createElement('li');
        appendInlineNodes(li, lines[i].trim().replace(/^\d+\.\s+/, ''), doc);
        ol.appendChild(li);
        i += 1;
      }
      container.appendChild(ol);
      continue;
    }

    // Paragraph (merge consecutive plain text lines)
    const paraLines: string[] = [trimmed];
    i += 1;
    while (i < lines.length) {
      const next = lines[i].trim();
      if (
        !next ||
        next.startsWith('```') ||
        next.startsWith('#') ||
        next.startsWith('>') ||
        /^[-*+]\s+/.test(next) ||
        /^\d+\.\s+/.test(next) ||
        /^(-{3,}|\*{3,}|_{3,})$/.test(next) ||
        (next.includes('|') && i + 1 < lines.length && isTableSeparatorLine(lines[i + 1]))
      ) {
        break;
      }
      paraLines.push(next);
      i += 1;
    }
    const p = doc.createElement('p');
    p.className = 'md-p';
    appendInlineNodes(p, paraLines.join(' '), doc);
    container.appendChild(p);
  }
}
