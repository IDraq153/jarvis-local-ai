// Prueba de punta a punta: store.js y sync.js REALES de la web contra el servidor REAL de datos.
// Lo lanza tests/test_unigym_web_sync.py; variables: UNIGYM_WEB, PORT, MODE=normal|nofile|cancel|nuevo. Datos inventados.
import assert from 'node:assert/strict';
import { pathToFileURL } from 'node:url';

const PORT = process.env.PORT;
const MODE = process.env.MODE || 'normal';
const base = `http://127.0.0.1:${PORT}`;
const realFetch = globalThis.fetch;
globalThis.fetch = (u, o) => realFetch(u.startsWith('/') ? base + u : u, o);
const mem = new Map();
globalThis.localStorage = { getItem: (k) => mem.get(k) ?? null, setItem: (k, v) => mem.set(k, String(v)) };
const asked = [];
globalThis.window = { confirm: (m) => { asked.push(m); return MODE !== 'cancel'; } };
globalThis.document = { activeElement: null, hidden: false };
const toasts = [];

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const url = (f) => pathToFileURL(`${process.env.UNIGYM_WEB}/js/core/${f}`).href;
const store = await import(url('store.js'));
const { startSync } = await import(url('sync.js'));
const api = async (method, body) => {
  const r = await realFetch(`${base}/api/state`, {
    method, headers: { 'Content-Type': 'application/json', 'X-UniGym': '1' }, body: body ? JSON.stringify(body) : undefined });
  return { status: r.status, json: await r.json() };
};
const options = { toast: (m) => toasts.push(m), pollMs: 50, delayMs: 30 };
const task = (id) => ({ id, title: id, due: '', done: false });

// el navegador ya tiene sus datos actuales; el archivo, una copia vieja
store.initStore(() => ({ tasks: [task('actual')] }));

if (MODE === 'nofile') {
  assert.equal(await startSync(options), null, 'sin archivo no debe conectar');
  assert.equal(asked.length, 0);
} else if (MODE === 'cancel' || MODE === 'nuevo') {
  const before = (await api('GET')).json;
  assert.equal(await startSync({ ...options, firstRun: MODE === 'nuevo' }), null);
  assert.equal(asked.length, MODE === 'nuevo' ? 0 : 1);
  assert.equal((await api('GET')).json.revision, before.revision, 'el archivo no se toca');
  assert.equal(store.getState().tasks[0].id, 'actual', 'el navegador no se toca');
} else {
  // 1. la primera vez pregunta y gana el navegador
  const sync = await startSync(options);
  assert.ok(sync);
  assert.equal(asked.length, 1);
  let cur = (await api('GET')).json;
  assert.equal(cur.by, 'web');
  assert.deepEqual(cur.data.tasks.map((t) => t.id), ['actual']);
  assert.equal(store.getState().tasks[0].id, 'actual');

  // 2. un cambio en la web (también silencioso) llega al archivo
  store.update((s) => s.tasks.push(task('desde-web')), { silent: true });
  await sleep(300);
  cur = (await api('GET')).json;
  assert.ok(cur.data.tasks.some((t) => t.id === 'desde-web'));

  // 3. un cambio de la IA aparece en la web
  cur.data.tasks.push(task('desde-ia'));
  assert.equal((await api('PUT', { baseRevision: cur.revision, data: cur.data })).status, 200);
  await sleep(300);
  assert.ok(store.getState().tasks.some((t) => t.id === 'desde-ia'));

  // 4. si estás escribiendo, no te pisa: espera
  document.activeElement = { tagName: 'INPUT' };
  cur = (await api('GET')).json;
  cur.data.settings.externo = 2;
  await api('PUT', { baseRevision: cur.revision, data: cur.data });
  await sleep(300);
  assert.equal(store.getState().settings.externo, undefined);
  document.activeElement = null;
  await sleep(300);
  assert.equal(store.getState().settings.externo, 2);

  // 5. conflicto: la IA escribe y la web guarda sin haberlo visto -> gana el archivo y avisa
  document.hidden = true;
  cur = (await api('GET')).json;
  cur.data.settings.externo = 3;
  await api('PUT', { baseRevision: cur.revision, data: cur.data });
  store.update((s) => { s.settings.soloWeb = true; });
  await sleep(300);
  assert.equal(store.getState().settings.externo, 3);
  assert.equal(store.getState().settings.soloWeb, undefined);
  assert.equal(toasts.length, 1);
  sync.stop();
}
console.log(`OK ${MODE}`);
process.exit(0);
