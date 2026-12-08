// Michi, la mascota: un gato pixelado que pasea por la página en cualquier dirección. No bloquea clics.
// Cada cuadro es un dibujo de 32x24; las filas se separan con "|" y cada letra es un color.
// Al caminar elige el dibujo según hacia dónde va: de lado (walk), hacia abajo (de frente) o hacia arriba (de espaldas).
const W = 32, H = 24, SCALE = 2, SPEED = 40;          // píxeles por segundo
const SLEEP_AFTER = 120000;
const COLORS = { o: '#9aa3ad', d: '#6b747f', l: '#d5dbe1', k: '#1d232b', e: '#10151c', w: '#ffffff' };
const PERIOD = { walk: 1100, walk_down: 1100, walk_up: 1100, lick: 1200, think: 1200, reply: 800, sleep: 3000, error: 2000 };
const FRAMES = {
  walk: [
    '||...kk..............k.......k|..kook............kok.....kok|..kook............kookkkkkook|.koook............koooooooook|.kook..............koooooook|.kook.............koooooooook|.kook.............kooeooooeok|.kook.....kkkkkkkkoooeooooeook|.koook..kkdoodoodokoooolklook|..kookkkoodoodoodooooolllllok|..kooooooodoodoodoooooolllok|...koooooooooooooooooooookk|....kkoooooooooooooooookk|.....koooooooooooooooook|......koooooooooooooook|.......koooooooooooooddk|........kooooooooookkddk|.......kdoookkkkoookkdddk|.......kddookk.kook..kddkk|......kdddolllklllk..kddddk|......kdddklllklllk...kdddk|.......kkk.kkk.kkk.....kkk',
    '||....kk|...kook............k.......k|...kook...........kok.....kok|..koook...........kookkkkkook|.koook............koooooooook|.kook..............koooooook|.kook.............koooooooook|.kook.....kkkkkkkkkooeooooeok|.koook..kkdoodoodooooeooooeook|..kookkkoodoodoodoooooolklook|..kooooooodoodoodooooolllllok|...kooooooooooooooooooolllok|....kkoooooooooooooooooookk|.....koooooooooooooooookk|......koooooooooooooook|.......kooooooooooooodk|.......koodoooooooooddk|.......kllldkkkkkkoodddk|.......kllldk....koodddk|........kkdddk...klllkk|.........kdddk...klllk|..........kkk.....kkk',
    '||.....kk............k.......k|....kook..........kok.....kok|...koook..........kookkkkkook|...kook...........koooooooook|..koook............koooooook|.koook............koooooooook|.kook.............kooeooooeok|.kook.....kkkkkkkkoooeooooeook|.koook..kkdoodoodokoooolklook|..kookkkoodoodoodooooolllllok|..kooooooodoodoodoooooolllok|...koooooooooooooooooooookk|....kkoooooooooooooooookk|.....koooooooooooooooook|......koooooooooooooook|......koooooooooooooodk|......kookkoooooookook|.....koookkdddkkkkdoook|.....kook..kddkk.kddookk|....klllk..kddddkdddolllk|....klllk...kdddkdddklllk|.....kkk.....kkk.kkk.kkk',
    '||....kk|...kook............k.......k|...kook...........kok.....kok|..koook...........kookkkkkook|.koook............koooooooook|.kook..............koooooook|.kook.............koooooooook|.kook.....kkkkkkkkkooeooooeok|.koook..kkdoodoodooooeooooeook|..kookkkoodoodoodoooooolklook|..kooooooodoodoodooooolllllok|...kooooooooooooooooooolllok|....kkoooooooooooooooooookk|.....koooooooooooooooookk|......koooooooooooooook|.......kooooooooooooodk|.......koodoooooooooddk|.......koodddkkkkkllldk|.......koodddk...kllldk|.......klllkk.....kkdddk|.......klllk.......kdddk|........kkk.........kkk',
  ],
  lick: [
    '||...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............koooooooook|.............kookkoookkook|..............koooolklook|............kkoooolllllok|..kk.....kkkokooooollwwkkk|.kook...kooooooooloooowkllk|.kook..kooooooooolllookllllk|.kook.koooooooooollddokkllk|.kook.kooooooooolllkkkooook|.kookkooooooooooolkoooooook|.koookkoooooooooolkooookkk|..kookkoooooooooollkkkk|..kooooooooooooooolddk|...kooooooollllllokddk|....kkkkkkkllllllkkddk|...........kkkkkk..kk',
    '|||................k.......k|...............kok.....kok|...............kookkkkkook|...............koooooooook|................koooooook|...............koooooooook|...............koooooooook|..............kookkoookkook|............kkoooooolklokk|..kk.....kkkokooooollllkllk|.kook...kooooooooooollwwlllk|.kook..kooooooooolloookwllk|.kook.koooooooooollddokkook|.kook.kooooooooolllkkkooook|.kookkooooooooooolkoooooook|.koookkoooooooooolkooookkk|..kookkoooooooooollkkkk|..kooooooooooooooolddk|...kooooooollllllokddk|....kkkkkkkllllllkkddk|...........kkkkkk..kk',
    '||...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............koooooooook|.............kookkoookkook|..............koooolklook|............kkoooolllllok|...kk....kkkokooooolllok|..kook..koooooooolooook.kk|..kook.kooooooooolllookkllk|.koookkoooooooooollddokllllk|.kook.kooooooooolllkkkoollk|.kookkooooooooooolkoooooook|.koookkoooooooooolkooookkk|..kookkoooooooooollkkkk|..kooooooooooooooolddk|...kooooooollllllokddk|....kkkkkkkllllllkkddk|...........kkkkkk..kk',
    '|||................k.......k|...............kok.....kok|...............kookkkkkook|...............koooooooook|................koooooook|...............koooooooook|...............koooooooook|..............kookkoookkook|............kkoooooolklokk|...kk....kkkokooooollllkllk|..kook..kooooooooooollwwlllk|..kook.kooooooooolloookwllk|.koookkoooooooooollddokkook|.kook.kooooooooolllkkkooook|.kookkooooooooooolkoooooook|.koookkoooooooooolkooookkk|..kookkoooooooooollkkkk|..kooooooooooooooolddk|...kooooooollllllokddk|....kkkkkkkllllllkkddk|...........kkkkkk..kk',
  ],
  think: [
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|..kk.....kkkokoooooookk|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|...kk....kkkokoooooookk|..kook..koooooooolllook|..kook.kooooooooolllook|.koookkooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|....kk...kkkokoooooookk|...kook.koooooooolllook|...kookkooooooooolllook|..koookooooooooooooddok|.koookkooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|...kk....kkkokoooooookk|..kook..koooooooolllook|..kook.kooooooooolllook|.koookkooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
  ],
  reply: [
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|..kk.....kkkokoooooookk|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|..............koooolllok|............kkoooooookk|....kk...kkkokoooolook|...kook.koooooooolllook|...kookkooooooooolllook|..koookooooooooooooddok|.koookkooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............kooeooooeok|.............koooeooooeook|..............koooolklook|..............kooolllllok|............kkooooolllok|..kk.....kkkokoooooookk|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............koooooooook|.............kookkoookkook|..............koooolklook|..............kooolllllok|..............koooolllok|............kkoooooookk|....kk...kkkokoooolook|...kook.koooooooolllook|...kookkooooooooolllook|..koookooooooooooooddok|.koookkooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
  ],
  sleep: [
    '||||||||||.................k.......k|................kok.....kok|................kookkkkkook|.........kkkkkkkkoooooooook|.......kkdoodoodoooooooook|......koodoodoodooooooooook|.....kooodoodoodooooooooook|....koooooooooooookkoookkook|...kooooooooooooooooolklook|....kooooooooooooooolllllok|...kddooooooooooooooolllok|...kddddoooooooooooooookk|....kdddddddddddddokkkk|.....kkdddddddddddk',
    '||||||||||.................k.......k|................kok.....kok|................kookkkkkook|.........kkkkkkkkoooooooook|.......kkdoodoodoooooooook|......koodoodoodooooooooook|.....kooodoodoodooooooooook|....koooooooooooookkoookkook|...kooooooooooooooooolklook|....kooooooooooooooolllllok|...kddooooooooooooooolllok|...kddddoooooooooooooookk|....kdddddddddddddokkkk|.....kkdddddddddddk',
    '||||||||||.................k.......k|................kok.....kok|..........kkkkkkkookkkkkook|.......kkkooooooooooooooook|......koodoodoodoooooooook|.....kooodoodoodooooooooook|....koooodoodoodooooooooook|....koooooooooooookkoookkook|....koooooooooooooooolklook|....kooooooooooooooolllllok|...kddooooooooooooooolllok|...kddddoooooooooooooookk|....kdddddddddddddokkkk|.....kkdddddddddddk',
    '||||||||||.................k.......k|................kok.....kok|..........kkkkkkkookkkkkook|.......kkkooooooooooooooook|......koodoodoodoooooooook|.....kooodoodoodooooooooook|....koooodoodoodooooooooook|....koooooooooooookkoookkook|....koooooooooooooooolklook|....kooooooooooooooolllllok|...kddooooooooooooooolllok|...kddddoooooooooooooookk|....kdddddddddddddokkkk|.....kkdddddddddddk',
  ],
  error: [
    '|..............k.......k|.............kok.....kok|.............kookkkkkook|.............koooooooook|..............koooooook|.............koooooooook|.............kooeooooeok|............koooeooooeook|.............koooolklook|.............kooolllllok|............kkoooolllok|..kk.....kkkokoooooook|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|................k.......k|...............kok.....kok|...............kookkkkkook|...............koooooooook|................koooooook|...............koooooooook|...............kooeooooeok|..............koooeooooeook|...............koooolklook|..............koooolllllok|............kkoooooolllok|..kk.....kkkokooooloookk|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|..............k.......k|.............kok.....kok|.............kookkkkkook|.............koooooooook|..............koooooook|.............koooooooook|.............kooeooooeok|............koooeooooeook|.............koooolklook|.............kooolllllok|............kkoooolllok|..kk.....kkkokoooooook|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
    '|...............k.......k|..............kok.....kok|..............kookkkkkook|..............koooooooook|...............koooooook|..............koooooooook|..............koooooooook|.............kookkoookkook|..............koooolklook|..............kooolllllok|............kkooooolllok|..kk.....kkkokoooooookk|.kook...koooooooolllook|.kook..kooooooooolllook|.kook.kooooooooooooddok|.kook.kooooooooolooddok|.kookkoooooooooooooddok|.koookkooooooooooooddk|..kookkooooooooooooddk|..kooooooooooooooooddk|...kooooooollllllllllk|....kkkkkkkllllllllllk|...........kkkkkkkkkk',
  ],
  walk_down: [
    '|............k.......k|...........kok.....kok|...........kookkkkkook|...........koooooooook|............koooooook|...........koooooooook..kk|...........kooeoooeook.kook|..........koooeoooeoookkook|...........kooolkloook.koook|...........koolllllook..kook|............koolllook...kook|............kkoooookk..koook|...........koooooooook.kook|...........kooollloook.kook|..........kooollllloookoook|..........kooolllllooooook|..........kooollllloooook|...........kooolloooookk|..........kdooolloooodk|..........kddllloookddk|..........kddlllkookddk|..........kddkkkklllddk|..........kddk..klllddk',
    '||............k.......k|...........kok.....kok|...........kookkkkkook|...........koooooooook|............koooooook|...........koooooooook...kk|...........kooeoooeook..kook|..........koooeoooeoook.kook|...........kooolkloook..koook|...........koolllllook...kook|............koolllook....kook|............kkoooookk...koook|...........koooooooook.koook|...........kooollloookkkook|..........kooollllloooooook|..........kooolllllooooook|..........kooolllllooookk|..........kdooolloooodk|..........kdooolloooodk|..........kddooooookddk|..........kddlllklllddk|..........kddlllklllddk',
    '|............k.......k|...........kok.....kok|...........kookkkkkook|...........koooooooook|............koooooook|...........koooooooook..kk|...........kooeoooeook.kook|..........koooeoooeoookkook|...........kooolkloook.koook|...........koolllllook..kook|............koolllook...kook|............kkoooookk..koook|...........koooooooook.kook|...........kooollloook.kook|..........kooollllloookoook|..........kooolllllooooook|..........kooollllloooook|...........kooolloooookk|..........kdooolloooodk|..........kddoooolllddk|..........kddookklllddk|..........kddlllkkkkddk|..........kddlllk..kddk',
    '||............k.......k|...........kok.....kok|...........kookkkkkook|...........koooooooook|............koooooook|...........koooooooook.kk|...........kooeoooeookkook|..........koooeoooeoookook|...........kooolkloookkoook|...........koolllllook.kook|............koolllook..kook|............kkoooookk..kook|...........koooooooook.kook|...........kooollloookkkook|..........kooollllloooooook|..........kooolllllooooook|..........kooolllllooookk|..........kdooolloooodk|..........kdooolloooodk|..........kddooooookddk|..........kddlllklllddk|..........kddlllklllddk',
  ],
  walk_up: [
    '|............k.......k|...........kok.....kok|...........kookkkkkook|...........koodododook|............kodododok|...........koodododook|...........koooooooook|..........koooooooooookk|...........koooooooookook|...........koooooooookook|............koooooookkook|............kkoooookkkook|...........kodddddddokook|..........kooooooooookook|..........koodddddddkoook|.........koooooooookoook|..........kooddddkkkook|..........koooookoooook|...........koookoooook|...........kddokookkkk|...........kdddkkkkook|............kkk...kdddk|..................kdddk',
    '||............k.......k|...........kok.....kok|...........kookkkkkook|...........koodododook|............kodododok|...........koodododook|...........koooooooook|..........koooooooooookkk|...........koooooooookkook|...........koooooooookkook|............koooooookkoook|............kkoooookkkook|...........kodddddddokook|..........kooooooooookook|..........koodddddddkoook|.........koooooooookoook|..........koodddddkoook|..........koooookkooook|...........koookooookk|...........koookoookok|...........kdddkkkkdddk|...........kdddk..kdddk',
    '|............k.......k|...........kok.....kok|...........kookkkkkook|...........koodododook|............kodododok|...........koodododook|...........koooooooook|..........koooooooooookk|...........koooooooookook|...........koooooooookook|............koooooookkook|............kkoooookkkook|...........kodddddddokook|..........kooooooooookook|..........koodddddddkoook|.........koooooooookoook|..........kooddddkkkook|..........koooookoooook|...........koookoooook|...........koookookkkdk|...........kookkkkkdddk|...........kdddk...kkk|...........kdddk',
    '||............k.......k|...........kok.....kok|...........kookkkkkook|...........koodododook|............kodododok|...........koodododook|...........koooooooook|..........kooooooooookk|...........kooooooookook|...........kooooooookook|............koooooookoook|............kkoooookkkook|...........kodddddddokook|..........kooooooooookook|..........koodddddddkoook|.........koooooooookoook|..........koodddddkoook|..........koooookkooook|...........koookooookk|...........koookoookok|...........kdddkkkkdddk|...........kdddk..kdddk',
  ],
};

export function createCat() {
  const el = document.createElement('canvas');
  el.id = 'cat';
  el.width = W; el.height = H;
  el.setAttribute('aria-hidden', 'true');
  el.style.width = `${W * SCALE}px`;
  el.style.height = `${H * SCALE}px`;
  document.body.append(el);
  const ctx = el.getContext('2d');

  let x = 300, y = innerHeight - 160, flip = false, heading = 'walk';
  let mode = 'walk', until = 0, target = null, forced = null;
  let lastActivity = performance.now(), prev = lastActivity, raf = 0, drawn = '';

  const maxX = () => Math.max(0, innerWidth - W * SCALE);
  const maxY = () => Math.max(0, innerHeight - H * SCALE);
  // destinos variados: a veces recto en horizontal o vertical, a veces en diagonal
  function newTarget() {
    const r = Math.random();
    if (r < 0.3) return { x: Math.random() * maxX(), y };
    if (r < 0.6) return { x, y: Math.random() * maxY() };
    return { x: Math.random() * maxX(), y: Math.random() * maxY() };
  }

  function draw(name, now) {
    const frames = FRAMES[name];
    const i = Math.floor(now / (PERIOD[name] / frames.length)) % frames.length;
    const key = name + i;
    if (key === drawn) return;
    drawn = key;
    ctx.clearRect(0, 0, W, H);
    frames[i].split('|').forEach((row, py) => {
      for (let px = 0; px < row.length; px++) {
        if (row[px] !== '.') { ctx.fillStyle = COLORS[row[px]]; ctx.fillRect(px, py, 1, 1); }
      }
    });
  }

  function tick(now) {
    const dt = Math.min(now - prev, 100) / 1000;
    prev = now;
    if (forced && forced.until && now > forced.until) forced = null;
    let name;
    if (forced) {
      name = forced.name;
    } else if (now - lastActivity > SLEEP_AFTER) {
      name = 'sleep';
    } else {
      if (mode === 'walk') {
        target = target || newTarget();
        const dx = Math.min(target.x, maxX()) - x, dy = Math.min(target.y, maxY()) - y;
        const dist = Math.hypot(dx, dy), step = SPEED * dt;
        if (dist <= step) {                       // llegó: se lame o se sienta un rato
          mode = Math.random() < 0.6 ? 'lick' : 'think';
          until = now + 3000 + Math.random() * 5000;
          target = null;
        } else {
          x += (dx / dist) * step;
          y += (dy / dist) * step;
          if (Math.abs(dx) > 2) flip = dx < 0;
          // más vertical que horizontal: se ve de frente (baja) o de espaldas (sube)
          heading = Math.abs(dy) > Math.abs(dx) * 1.2 ? (dy > 0 ? 'walk_down' : 'walk_up') : 'walk';
        }
      } else if (now > until) {
        mode = 'walk';
      }
      name = mode === 'walk' ? heading : mode;
    }
    x = Math.min(x, maxX()); y = Math.min(y, maxY());
    el.style.transform = `translate(${Math.round(x)}px, ${Math.round(y)}px) scaleX(${flip ? -1 : 1})`;
    draw(name, now);
    raf = requestAnimationFrame(tick);
  }

  const wake = () => { lastActivity = performance.now(); };
  addEventListener('keydown', wake);
  addEventListener('pointerdown', wake);
  addEventListener('pointermove', wake);

  return {
    setEnabled(on) {
      el.hidden = !on;
      cancelAnimationFrame(raf);
      if (on) { prev = performance.now(); raf = requestAnimationFrame(tick); }
    },
    // 'think' y 'reply' duran hasta el siguiente aviso; 'done' y 'error' se pasan solos
    react(event) {
      wake();
      const now = performance.now();
      if (event === 'think' || event === 'reply') forced = { name: event };
      else if (event === 'error') forced = { name: 'error', until: now + 4000 };
      else if (event === 'done') forced = { name: 'lick', until: now + 3000 };
      else forced = null;
    },
  };
}
