// Markdown mínimo y seguro: primero se escapa TODO el texto y solo después se añaden etiquetas.
// Cubre lo que suele escribir la IA: bloques de código, títulos, listas, tablas, citas, negrita y enlaces.
const ESCAPES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
const escapeHtml = (s) => s.replace(/[&<>"']/g, (c) => ESCAPES[c]);

function inline(text) {
  const codes = [];
  let s = escapeHtml(text.replace(/\u0000/g, ''))
    .replace(/`([^`]+)`/g, (_, code) => `\u0000${codes.push(code) - 1}\u0000`);
  s = s
    .replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2" target="_blank" rel="noopener noreferrer">$1</a>')
    .replace(/\*\*(?=\S)(.+?)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^*\w])\*(?=[^\s*])([^*]*[^\s*])\*(?![*\w])/g, '$1<em>$2</em>');
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${codes[i]}</code>`);
}

const FENCE = /^\s*(```+|~~~+)\s*([\w+#.-]*)\s*$/;
const ITEM = /^(\s*)([-*+]|\d+[.)])\s+(.*)$/;
const TABLE_SEP = /^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$/;
const cells = (line) => line.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
const startsBlock = (line) => FENCE.test(line) || ITEM.test(line) || /^\s*(#{1,6}\s|>)/.test(line);

function list(lines, i) {
  const [, indent, mark] = ITEM.exec(lines[i]);
  const ordered = /\d/.test(mark);
  let html = ordered ? `<ol start="${parseInt(mark, 10)}">` : '<ul>';
  while (i < lines.length) {
    const m = ITEM.exec(lines[i]);
    if (!m || m[1].length < indent.length) break;
    if (m[1].length > indent.length) {                       // sublista
      const [sub, next] = list(lines, i);
      html = html.replace(/<\/li>$/, `${sub}</li>`);
      i = next;
      continue;
    }
    if (/\d/.test(m[2]) !== ordered) break;
    html += `<li>${inline(m[3])}</li>`;
    i++;
    if (i < lines.length && !lines[i].trim() && ITEM.test(lines[i + 1] || '')) i++;   // lista con aire
  }
  return [html + (ordered ? '</ol>' : '</ul>'), i];
}

export function renderMarkdown(source) {
  const lines = source.replace(/\r/g, '').split('\n');
  let html = '', i = 0;
  while (i < lines.length) {
    const line = lines[i];
    let m;
    if ((m = FENCE.exec(line))) {
      const [, fence, lang] = m;
      const code = [];
      for (i++; i < lines.length && !lines[i].trim().startsWith(fence); i++) code.push(lines[i]);
      i++;                                       // si aún no llegó el cierre, el bloque se muestra igual
      html += `<div class="code"><div class="code-head"><span>${escapeHtml(lang || 'código')}</span>`
        + `<button type="button" class="copy">Copiar</button></div><pre><code>${escapeHtml(code.join('\n'))}</code></pre></div>`;
    } else if (!line.trim()) {
      i++;
    } else if ((m = /^\s*(#{1,6})\s+(.*)$/.exec(line))) {
      const level = Math.min(m[1].length + 1, 6);
      html += `<h${level}>${inline(m[2])}</h${level}>`;
      i++;
    } else if (/^\s*([-*_])\s*(\1\s*){2,}$/.test(line)) {
      html += '<hr>';
      i++;
    } else if (ITEM.test(line)) {
      const [out, next] = list(lines, i);
      html += out;
      i = next;
    } else if (/^\s*>/.test(line)) {
      const quote = [];
      for (; i < lines.length && /^\s*>/.test(lines[i]); i++) quote.push(lines[i].replace(/^\s*>\s?/, ''));
      html += `<blockquote>${quote.map(inline).join('<br>')}</blockquote>`;
    } else if (line.includes('|') && TABLE_SEP.test(lines[i + 1] || '') && lines[i + 1].includes('-')) {
      const head = cells(line);
      let rows = '';
      for (i += 2; i < lines.length && lines[i].includes('|'); i++) {
        rows += `<tr>${cells(lines[i]).map((c) => `<td>${inline(c)}</td>`).join('')}</tr>`;
      }
      html += `<div class="table"><table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join('')}</tr></thead>`
        + `<tbody>${rows}</tbody></table></div>`;
    } else {
      const para = [line];
      for (i++; i < lines.length && lines[i].trim() && !startsBlock(lines[i]); i++) para.push(lines[i]);
      html += `<p>${para.map(inline).join('<br>')}</p>`;
    }
  }
  return html;
}
