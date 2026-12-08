// Chat de la IA local. Habla con server/api.py; sin librerías externas.
import { createCat } from './cat.js';
import { renderMarkdown } from './markdown.js';

const $ = (id) => document.getElementById(id);
const log = $('log'), scroller = $('scroll'), input = $('input'), sendButton = $('send');
const mobile = matchMedia('(max-width: 760px)');
const cat = createCat();

let current = null;          // id de la conversación abierta (null = nueva)
let conversations = [];
let running = null;          // AbortController mientras la IA responde
let view = 0;                // cambia al abrir otra conversación: lo que llegue tarde se ignora
let docs = [];               // documentos de la conversación abierta
let upload = null;           // subida en curso: {cid, view, name, done, total, controller}

// ------------------------------ utilidades ------------------------------
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};
const icon = (name) => {
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  const use = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  use.setAttribute('href', `#i-${name}`);
  svg.append(use);
  return svg;
};
function button(content, onclick, className, label) {
  const node = el('button', className);
  node.type = 'button';
  if (typeof content === 'string') node.textContent = content; else node.append(content);
  if (label) node.setAttribute('aria-label', label);
  node.onclick = onclick;
  return node;
}
// "qwen3.5:4b" -> "QWEN3.5:4b": la familia en mayúsculas, el tamaño tal cual
const display = (name) => (name || '').replace(/^[a-z]+/i, (s) => s.toUpperCase());

async function api(path, method = 'GET', body = undefined) {
  const res = await fetch(path, { method, headers: { 'Content-Type': 'application/json', 'X-IA': '1' },
    body: body && JSON.stringify(body) });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `error ${res.status}`);
  return data;
}

// eventos SSE de una respuesta de fetch: llama a handle(nombre, datos)
async function readEvents(res, handle) {
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    const parts = buffer.split('\n\n');
    buffer = parts.pop();
    for (const part of parts) handle(part.match(/^event: (.*)$/m)[1], JSON.parse(part.match(/^data: (.*)$/m)[1]));
  }
}

// ------------------------------ ajustes ------------------------------
const settings = { model: null, temperature: null, cat: true, sideClosed: false };
try { Object.assign(settings, JSON.parse(localStorage.getItem('ia-local:settings') || '{}')); } catch { /* sin guardado */ }
const saveSettings = () => { try { localStorage.setItem('ia-local:settings', JSON.stringify(settings)); } catch { /* da igual */ } };

function showModel() {
  const label = $('model').selectedOptions[0]?.textContent || settings.model;
  $('model-name').textContent = display(settings.model);
  $('model-pick').title = label;
  $('hero-model').textContent = display(settings.model);
}

async function loadSettings() {
  const info = await api('/api/models');
  $('model').replaceChildren(...info.models.map((m) => new Option(m.label, m.name)));
  if (!info.models.some((m) => m.name === settings.model)) settings.model = info.default;
  if (typeof settings.temperature !== 'number') settings.temperature = info.temperature;
  $('model').value = settings.model;
  $('temp').value = settings.temperature;
  $('temp-value').textContent = settings.temperature;
  showModel();
  const health = await api('/api/health');
  if (health.unitracker_url) {
    $('unitracker').href = health.unitracker_url;
    $('unitracker').hidden = false;
  }
}

$('model').onchange = (e) => { settings.model = e.target.value; showModel(); saveSettings(); };
$('temp').oninput = (e) => { settings.temperature = Number(e.target.value); $('temp-value').textContent = e.target.value; saveSettings(); };
$('show-cat').checked = settings.cat;
$('show-cat').onchange = (e) => { settings.cat = e.target.checked; cat.setEnabled(settings.cat); saveSettings(); };
cat.setEnabled(settings.cat);

const openSettings = () => { closeSide(); $('settings').showModal(); };
$('open-settings').onclick = openSettings;
$('model-pick').onclick = openSettings;
$('close-settings').onclick = () => $('settings').close();
$('settings').onclick = (e) => { if (e.target === $('settings')) $('settings').close(); };   // clic fuera

// ------------------------------ barra lateral ------------------------------
document.body.classList.toggle('side-closed', settings.sideClosed && !mobile.matches);
function closeSide() { document.body.classList.remove('side-open'); }
$('close-side').onclick = () => {
  if (mobile.matches) return closeSide();
  document.body.classList.add('side-closed');
  settings.sideClosed = true; saveSettings();
};
$('open-side').onclick = () => {
  if (mobile.matches) return document.body.classList.add('side-open');
  document.body.classList.remove('side-closed');
  settings.sideClosed = false; saveSettings();
};
$('scrim').onclick = closeSide;

async function refreshList() {
  try { conversations = await api('/api/conversations'); } catch { return; }
  drawList();
}

function groupOf(updated) {
  const day = 86400000, start = new Date().setHours(0, 0, 0, 0), t = updated * 1000;
  if (t >= start) return 'Hoy';
  if (t >= start - day) return 'Ayer';
  if (t >= start - 7 * day) return 'Últimos 7 días';
  return 'Anteriores';
}

function drawList() {
  if ($('convs').querySelector('input, .menu')) return;          // renombrando o con menú abierto
  const nodes = [];
  let group = '';
  for (const conv of conversations) {
    if (!conv.title) continue;
    const label = groupOf(conv.updated);
    if (label !== group) nodes.push(el('div', 'group', group = label));
    nodes.push(row(conv));
  }
  $('convs').replaceChildren(...nodes);
  $('title').textContent = conversations.find((c) => c.id === current)?.title || '';
}

function row(conv) {
  const node = el('div', conv.id === current ? 'conv active' : 'conv');
  const open = button(conv.title, () => openConversation(conv.id), 'open');
  open.title = conv.title;
  const more = button(icon('dots'), () => toggleMenu(node, conv, more), 'icon more', 'Opciones de la conversación');
  more.setAttribute('aria-expanded', 'false');
  node.append(open, more);
  return node;
}

function closeMenus() {
  document.querySelectorAll('.menu').forEach((m) => m.remove());
  document.querySelectorAll('.more[aria-expanded="true"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
}

function toggleMenu(node, conv, more) {
  const wasOpen = node.querySelector('.menu');
  closeMenus();
  if (wasOpen) return;
  const menu = el('div', 'menu');
  const remove = button('Borrar', async () => {
    if (!remove.dataset.sure) {                                 // primer clic: pedir confirmación
      remove.dataset.sure = '1';
      remove.textContent = 'Sí, borrar';
      return;
    }
    closeMenus();
    if (conv.id === current) newConversation();
    try { await api(`/api/conversations/${conv.id}`, 'DELETE'); } catch (e) { showError(e.message); }
    refreshList();
  }, 'danger');
  menu.append(button('Renombrar', () => { closeMenus(); rename(node, conv); }), remove);
  node.append(menu);
  more.setAttribute('aria-expanded', 'true');
  menu.querySelector('button').focus();
}
document.addEventListener('click', (e) => { if (!e.target.closest('.menu, .more')) closeMenus(); });

function rename(node, conv) {
  const field = el('input');
  field.value = conv.title;
  field.maxLength = 60;
  field.setAttribute('aria-label', 'Nuevo nombre');
  let finished = false;
  const finish = async (save) => {
    if (finished) return;
    finished = true;
    const title = field.value.trim();
    field.remove();
    if (save && title && title !== conv.title) {
      try { await api(`/api/conversations/${conv.id}`, 'PATCH', { title }); } catch (e) { showError(e.message); }
    }
    await refreshList();
  };
  field.onkeydown = (e) => {
    if (e.key === 'Enter') finish(true);
    if (e.key === 'Escape') { e.stopPropagation(); finish(false); }
  };
  field.onblur = () => finish(true);
  node.replaceChildren(field);
  field.select();
}

// ------------------------------ mensajes ------------------------------
const setEmpty = (empty) => document.body.classList.toggle('is-empty', empty);

function addUser(text) {
  setEmpty(false);
  const node = el('div', 'msg user', text);
  log.append(node);
  return node;
}

function addAssistant() {
  setEmpty(false);
  const node = el('div', 'msg assistant');
  node.append(el('div', 'body'));
  log.append(node);
  return node;
}

function fill(node, text) {
  const stopped = text.endsWith('*(detenido)*');
  const clean = stopped ? text.slice(0, -'*(detenido)*'.length).trimEnd() : text;
  node.querySelector('.body').innerHTML = renderMarkdown(clean)                // renderMarkdown escapa todo el texto
    + (stopped ? '<p class="stopped">Respuesta detenida</p>' : '');
  node.dataset.raw = clean;
}

function addTools(node) {
  node.querySelector('.tools')?.remove();
  const tools = el('div', 'tools');
  const copy = button(icon('copy'), async () => {
    try { await navigator.clipboard.writeText(node.dataset.raw || ''); copy.replaceChildren('Copiado'); }
    catch { copy.replaceChildren('No se pudo'); }
    copy.classList.add('done');
    setTimeout(() => { copy.replaceChildren(icon('copy')); copy.classList.remove('done'); }, 1500);
  }, '', 'Copiar respuesta');
  copy.title = 'Copiar respuesta';
  tools.append(copy);
  node.append(tools);
}

function showError(text) { setEmpty(false); log.append(el('div', 'msg error', `Error: ${text}`)); toBottom(); }
const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 80;
const toBottom = () => { scroller.scrollTop = scroller.scrollHeight; };

function stop() { running?.abort(); }

function leave() {
  view++;
  stop();
  closeSide();
  closeMenus();
}

function newConversation() {
  leave();
  current = null;
  docs = [];
  drawDocs();
  log.replaceChildren();
  setEmpty(true);
  drawList();
  input.focus();
}

async function openConversation(id) {
  if (id === current) return closeSide();
  leave();
  const mine = view;
  current = id;
  docs = [];
  drawDocs();
  drawList();
  try {
    const conv = await api(`/api/conversations/${id}`);
    if (mine !== view) return;
    docs = conv.documents || [];
    drawDocs();
    log.replaceChildren();
    setEmpty(!conv.messages.length);
    for (const m of conv.messages) {
      if (m.role === 'user') addUser(m.content);
      else { const node = addAssistant(); fill(node, m.content); addSources(node, m); addTools(node); }
    }
    toBottom();
  } catch (e) {
    if (mine === view) showError(e.message);
  }
}

function setBusy(controller) {
  running = controller;
  sendButton.replaceChildren(icon(controller ? 'stop' : 'up'));
  sendButton.setAttribute('aria-label', controller ? 'Detener' : 'Enviar');
  updateSend();
}
// mientras se procesa un documento no se envía: la pregunta saldría sin él
const uploadingHere = () => upload && (upload.cid ? upload.cid === current : upload.view === view);
const updateSend = () => { sendButton.disabled = !running && (!input.value.trim() || uploadingHere()); };

async function send(message) {
  const mine = view;
  const controller = new AbortController();
  setBusy(controller);
  addUser(message);
  const out = addAssistant();
  out.querySelector('.body').innerHTML = '<div class="typing" aria-label="Pensando"><span></span><span></span><span></span></div>';
  toBottom();
  cat.react('think');
  let text = '', frame = 0, failed = false, finished = false;
  const paint = () => {
    frame = 0;
    const follow = nearBottom();
    fill(out, text);
    if (follow) toBottom();
  };
  try {
    const res = await fetch('/api/chat', { method: 'POST', signal: controller.signal,
      headers: { 'Content-Type': 'application/json', 'X-IA': '1' },
      body: JSON.stringify({ message, conversation_id: current, model: settings.model, temperature: settings.temperature }) });
    if (!res.ok) throw new Error((await res.json()).error);
    let result = null;
    await readEvents(res, (name, data) => {
      if (name === 'start' && mine === view) current = data.conversation_id;
      if (name === 'delta') {
        if (!text) cat.react('reply');
        text += data.text;
        frame = frame || requestAnimationFrame(paint);
      }
      // con documentos, la respuesta final trae las citas ya renumeradas
      if (name === 'done') { finished = true; result = data; text = data.doc_status ? data.reply : text || data.reply; }
      if (name === 'error') throw new Error(data.error);
    });
    if (!finished) throw new Error('se cortó la conexión con el servidor');
    cancelAnimationFrame(frame);
    paint();
    addSources(out, result);
    addTools(out);
    if (nearBottom()) toBottom();
    cat.react('done');
  } catch (error) {
    cancelAnimationFrame(frame);
    if (controller.signal.aborted) {
      text = `${text.trim()}\n\n*(detenido)*`;
      paint();
      addTools(out);
      cat.react('idle');
    } else {
      failed = true;
      if (text) { paint(); addTools(out); } else out.remove();
      if (mine === view) showError(error.message === 'Failed to fetch' ? 'no hay conexión con el servidor' : error.message);
      cat.react('error');
    }
  }
  if (running === controller) setBusy(null);
  if (failed && !input.value && mine === view) { input.value = message; grow(); updateSend(); }   // para reintentar
  await refreshList();
  if (controller.signal.aborted) setTimeout(refreshList, 2000);           // el servidor guarda al notar el corte
}

$('form').onsubmit = (e) => {
  e.preventDefault();
  if (running) return stop();
  const message = input.value.trim();
  if (!message || uploadingHere()) return;
  input.value = '';
  grow();
  updateSend();
  send(message);
};

const grow = () => { input.style.height = 'auto'; input.style.height = `${input.scrollHeight}px`; };
input.oninput = () => { grow(); updateSend(); };
input.onkeydown = (e) => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    if (!running) $('form').requestSubmit();              // Enter envía; nunca detiene sin querer
  }
};
addEventListener('keydown', (e) => {
  if (e.key === 'Escape' && !$('settings').open) { closeMenus(); stop(); }
});
$('new').onclick = newConversation;
document.querySelectorAll('.chip').forEach((chip) => {
  chip.onclick = () => { if (!running) { input.value = chip.textContent; $('form').requestSubmit(); } };
});

log.onclick = async (e) => {
  const copy = e.target.closest('.copy');
  if (!copy) return;
  try {
    await navigator.clipboard.writeText(copy.closest('.code').querySelector('code').textContent);
    copy.textContent = 'Copiado';
  } catch {
    copy.textContent = 'No se pudo';
  }
  setTimeout(() => { copy.textContent = 'Copiar'; }, 1500);
};

// ------------------------------ documentos ------------------------------
function addSources(node, data) {
  if (!data?.doc_status) return;
  if (data.doc_status === 'unverified') {
    node.append(el('p', 'unverified', 'Sin cita: no pude comprobar que esto salga de tus documentos.'));
    return;
  }
  if (data.doc_status === 'advice') {
    node.append(el('p', 'unverified', 'Son sugerencias de la IA: no salen del documento.'));
    return;
  }
  if (!data.sources.length) return;
  const box = el('div', 'sources');
  const quote = el('div', 'quote');
  quote.hidden = true;
  let open = null;
  for (const s of data.sources) {
    const chip = button(`[${s.n}] ${s.document} · ${s.label}`, () => {
      open?.setAttribute('aria-expanded', 'false');
      open = open === chip ? null : chip;
      open?.setAttribute('aria-expanded', 'true');
      quote.textContent = s.text;
      quote.hidden = !open;
    }, 'source');
    chip.setAttribute('aria-expanded', 'false');
    box.append(chip);
  }
  box.append(quote);
  node.append(box);
}

function docChip(name, info, onRemove, label) {
  const chip = el('div', 'doc');
  const title = el('span', 'name', name);
  title.title = name;
  chip.append(icon('file'), title, el('span', 'info', info), button(icon('x'), onRemove, '', label));
  return chip;
}

function drawDocs() {
  const chips = docs.map((d) => {
    const info = d.pages ? `${d.pages} pág.${d.empty_pages ? ` (${d.empty_pages} sin texto)` : ''}` : '';
    const chip = docChip(d.name, info, async () => {
      if (!chip.dataset.sure) {                                  // primer clic: pedir confirmación
        chip.dataset.sure = '1';
        chip.querySelector('.info').textContent = '¿quitar? pulsa ✕ otra vez';
        return;
      }
      try { await api(`/api/conversations/${current}/documents/${d.id}`, 'DELETE'); } catch (e) { return showError(e.message); }
      docs = docs.filter((other) => other.id !== d.id);
      drawDocs();
    }, `Quitar ${d.name}`);
    return chip;
  });
  if (uploadingHere()) {
    const { name, done, total, controller } = upload;
    const chip = docChip(name, total ? `Procesando ${done} de ${total}` : 'Leyendo…', () => controller.abort(), 'Cancelar subida');
    const bar = el('span', 'bar');
    bar.style.width = total ? `${(100 * done) / total}%` : '4%';
    chip.append(bar);
    chips.push(chip);
  }
  $('docs').replaceChildren(...chips);
  $('docs').hidden = !chips.length;
  document.body.classList.toggle('has-docs', chips.length > 0);
  updateSend();
}

async function uploadFiles(files) {
  if (upload) return showError('espera a que termine la subida en curso');
  let cid = current;
  const startView = view;
  for (const file of files) {
    const here = () => (cid ? cid === current : startView === view);
    const controller = new AbortController();
    upload = { cid, view: startView, name: file.name, done: 0, total: 0, controller };
    drawDocs();
    let finished = false;
    const created = !cid;
    try {
      const res = await fetch(`/api/documents${cid ? `?conversation_id=${cid}` : ''}`, { method: 'POST', body: file,
        signal: controller.signal, headers: { 'Content-Type': 'application/octet-stream', 'X-IA': '1', 'X-Filename': encodeURIComponent(file.name) } });
      if (!res.ok) throw new Error((await res.json()).error);
      await readEvents(res, (name, data) => {
        if (name === 'start') {
          if (!cid && startView === view) current = data.conversation_id;
          cid = upload.cid = data.conversation_id;
        }
        if (name === 'progress') { Object.assign(upload, { done: data.done, total: data.total }); drawDocs(); }
        if (name === 'done') { finished = true; if (here()) docs.push(data.document); }
        if (name === 'error') throw new Error(data.error);
      });
      if (!finished) throw new Error('se cortó la conexión con el servidor');
    } catch (error) {
      if (!controller.signal.aborted) showError(`${file.name}: ${error.message}`);
      // si el chat se creó solo para esta subida, el servidor ya lo borró
      if (created) { if (cid === current) current = null; cid = null; }
    }
    upload = null;
    drawDocs();
    await refreshList();
    if (controller.signal.aborted) break;
  }
}

$('attach').onclick = () => $('file').click();
$('file').onchange = (e) => { const files = [...e.target.files]; e.target.value = ''; if (files.length) uploadFiles(files); };
const main = document.querySelector('main');
const hasFiles = (e) => e.dataTransfer?.types.includes('Files');
addEventListener('dragover', (e) => { if (hasFiles(e)) { e.preventDefault(); $('drop').hidden = false; } });
addEventListener('dragleave', (e) => { if (!e.relatedTarget) $('drop').hidden = true; });
addEventListener('drop', (e) => {
  if (!hasFiles(e)) return;
  e.preventDefault();                                            // que el navegador no abra el archivo
  $('drop').hidden = true;
  if (main.contains(e.target)) uploadFiles([...e.dataTransfer.files]);
});

$('shutdown').onclick = async () => {
  const node = $('shutdown');
  if (!node.dataset.sure) {                                      // primer clic: pedir confirmación
    node.dataset.sure = '1';
    node.textContent = 'Pulsa otra vez para apagar';
    return;
  }
  try {
    await api('/api/shutdown', 'POST', { confirm: true });
    node.textContent = 'Apagada. Ya puedes cerrar la pestaña.';
    node.disabled = true;
  } catch (e) {
    node.textContent = `No se pudo apagar: ${e.message}`;
  }
};

loadSettings().catch((e) => showError(e.message));
refreshList();
