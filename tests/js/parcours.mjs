// Parcourt des pages rendues comme un lecteur, dans un vrai navigateur : « La suite »
// jusqu'au dernier verset, les flèches sur tous les mots, l'explication repliée.
//
//     node tests/js/parcours.mjs docs/2026-12-23.html [autres pages]
//
// Sortie 0 si tout marche, 1 avec la liste des fautes, 3 sans navigateur.
// Aucune dépendance : on parle à Chrome par son protocole de débogage.
import {spawn} from 'node:child_process';
import {accessSync, constants, mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {delimiter, join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const LARGEURS = [1300, 400]; // panneau à droite, puis feuille sur téléphone
const NOMS = ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'];

function navigateur() {
  const chemins = (process.env.PATH || '').split(delimiter).flatMap((d) => NOMS.map((n) => join(d, n)));
  return [process.env.CHROME, ...chemins].filter(Boolean).find((c) => {
    try { accessSync(c, constants.X_OK); return true; } catch { return false; }
  });
}

// Exécuté dans la page. Rend la liste des fautes.
function lecteur() {
  const q = (s, x = document) => x.querySelector(s), qa = (s, x = document) => [...x.querySelectorAll(s)];
  const fautes = [], ouverte = () => q('.lecture:not(.clos)');
  const suite = q('[data-page="1"]'), lus = new Set(), noter = () => qa('.v:not(.clos)', ouverte()).forEach((v) => lus.add(v));
  noter();
  // Chaque clic doit montrer autre chose : plus de clics que de versets, c'est bloqué.
  for (let reste = qa('.v').length + qa('.lecture').length; !suite.hidden && reste; reste--) { suite.click(); noter(); }
  qa('.lecture').forEach((l) => {
    const manque = qa('.v', l).filter((v) => !lus.has(v)).map((v) => q('.s', v)?.textContent || '?');
    if (manque.length) fautes.push(`« La suite » n'atteint jamais ${l.dataset.reference}, verset(s) ${manque.join(', ')}`);
  });
  const feuille = document.getElementById('feuille'), telephone = innerWidth <= 960;
  qa('.lecture').forEach((l, i) => {
    const gloses = qa('.glose', l);
    if (!gloses.length) return;
    const onglet = q(`[data-lec="${i}"]`);
    if (onglet) onglet.click();
    if (telephone) {
      if (!qa('.mot', l).some((m) => !m.closest('.clos'))) q('[data-entier]').click();
      qa('.mot', l).find((m) => !m.closest('.clos')).click();
    } else if (!q('.panneau .pas') && gloses.length > 1) q('.panneau [data-vitre=mot] [data-mot]').click();
    const ou = telephone ? feuille : q('.panneau'), vus = new Set();
    for (const _ of gloses) {
      const compte = q('.pas span', ou)?.textContent || 'seul', sens = q('.sens', ou);
      vus.add(compte);
      const entiere = gloses[gloses.length > 1 ? parseInt(compte.split(' ')[1], 10) - 1 : 0];
      const court = sens.textContent, original = qa('.g-prose .gr', entiere)[0];
      // Le premier mot original de l'explication, s'il est dans la partie repliée, y garde sa typographie.
      const avant = original && q('.g-prose', entiere).textContent.trim().indexOf(original.textContent);
      if (original && avant + original.textContent.length <= court.trim().length && !q('.gr', sens))
        fautes.push(`${l.dataset.reference} : « ${original.textContent} » perd son italique quand l'explication est repliée`);
      q('.pas [aria-label="Mot suivant"]', ou)?.click();
    }
    if (vus.size !== gloses.length)
      fautes.push(`${l.dataset.reference} : les flèches montrent ${vus.size} mot(s) sur ${gloses.length}`);
    if (feuille.open) feuille.close();
  });
  return [...new Set(fautes)];
}

async function ouvrir(binaire, profil) {
  const chrome = spawn(binaire, ['--headless=new', '--no-sandbox', '--disable-gpu', '--disable-dev-shm-usage',
    '--remote-debugging-port=0', `--user-data-dir=${profil}`, 'about:blank'], {stdio: ['ignore', 'ignore', 'pipe'], detached: true});
  const port = await new Promise((ok, non) => {
    let journal = '';
    const garde = setTimeout(() => non(Error(`navigateur muet :\n${journal}`)), 60000);
    chrome.stderr.on('data', (d) => {
      journal += d;
      const m = journal.match(/ws:\/\/[^:]+:(\d+)\//);
      if (m) { clearTimeout(garde); ok(m[1]); }
    });
    chrome.on('error', non);
    chrome.on('exit', (c) => non(Error(`navigateur arrêté (${c}) :\n${journal}`)));
  });
  const onglets = await (await fetch(`http://127.0.0.1:${port}/json`)).json();
  const ws = new WebSocket(onglets.find((o) => o.type === 'page').webSocketDebuggerUrl);
  await new Promise((ok, non) => { ws.onopen = ok; ws.onerror = non; });
  let n = 0;
  const attente = new Map();
  ws.onmessage = (e) => { const m = JSON.parse(e.data); attente.get(m.id)?.(m); attente.delete(m.id); };
  const envoyer = (method, params = {}) => new Promise((ok, non) => {
    attente.set(++n, (m) => (m.error ? non(Error(m.error.message)) : ok(m.result)));
    ws.send(JSON.stringify({id: n, method, params}));
  });
  const evaluer = async (expression) => {
    const r = await envoyer('Runtime.evaluate', {expression, returnByValue: true, awaitPromise: true});
    if (r.exceptionDetails) throw Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  return {chrome, envoyer, evaluer};
}

async function parcourir(pages) {
  const binaire = navigateur();
  if (!binaire) { console.error('Aucun navigateur (Chrome ou Chromium) : parcours impossible.'); return 3; }
  const profil = mkdtempSync(join(tmpdir(), 'parcours-'));
  let chrome, total = 0;
  try {
    const nav = await ouvrir(binaire, profil);
    chrome = nav.chrome;
    // Rien ne sort de la machine : polices, météo et vidéos ne comptent pas ici.
    await nav.envoyer('Network.enable');
    await nav.envoyer('Network.setBlockedURLs', {urls: ['http://*', 'https://*']});
    for (const page of pages) for (const width of LARGEURS) {
      await nav.envoyer('Emulation.setDeviceMetricsOverride', {width, height: 800, deviceScaleFactor: 1, mobile: false});
      const url = pathToFileURL(resolve(page)).href;
      await nav.envoyer('Page.navigate', {url});
      const pret = `location.href===${JSON.stringify(url)}&&document.readyState!=='loading'&&!!document.querySelector('.panneau [data-vitre=mot]>div')`;
      let ok = false;
      for (let i = 0; i < 150 && !(ok = await nav.evaluer(pret)); i++) await new Promise((r) => setTimeout(r, 100));
      const fautes = ok ? await nav.evaluer(`(${lecteur})()`) : ['le script de la page ne démarre pas'];
      fautes.forEach((f) => console.error(`✗ ${page} (${width} px) : ${f}`));
      total += fautes.length;
      await nav.evaluer('localStorage.clear()').catch(() => {});
    }
  } finally {
    // Tout le groupe : les processus fils de Chrome écrivent encore dans le profil après lui.
    if (chrome && chrome.exitCode === null) {
      const fin = new Promise((r) => chrome.once('exit', r));
      process.kill(-chrome.pid, 'SIGKILL');
      await fin;
    }
    // Un reste dans le dossier temporaire n'est pas une faute de la page.
    try { rmSync(profil, {recursive: true, force: true, maxRetries: 5, retryDelay: 200}); }
    catch (e) { console.error(`Profil temporaire laissé en place : ${e.message}`); }
  }
  if (!total) console.log(`✓ ${pages.length} page(s) parcourue(s) : la suite, les flèches et les mots originaux marchent.`);
  return total ? 1 : 0;
}

process.exit(await parcourir(process.argv.slice(2)));
