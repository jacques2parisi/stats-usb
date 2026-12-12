// Chiffre avec le code entraîneur (secret COACH_CODE) :
//  - les observations Claude      travail/<slug>-obs.json          -> docs/data/<slug>.json (champ coach)
//  - les stats individuelles      travail/stats-<slug>-prive.json  -> docs/data/stats-<slug>.json (champ prive)
//  - les analyses joueurs Claude  travail/stats-<slug>-analyses.json, ajoutées aux stats individuelles
// Rien de tout cela n'est jamais publié en clair.
import { webcrypto as c } from 'node:crypto';
import fs from 'node:fs';

const code = process.env.COACH_CODE;
if (!code) { console.log('COACH_CODE absent : rien à chiffrer.'); process.exit(0); }

const b64 = x => Buffer.from(x).toString('base64');
const lire = f => JSON.parse(fs.readFileSync(f, 'utf8'));
const iter = 310000;

async function chiffrer(obj) {
  const salt = c.getRandomValues(new Uint8Array(16)), iv = c.getRandomValues(new Uint8Array(12));
  const km = await c.subtle.importKey('raw', new TextEncoder().encode(code), 'PBKDF2', false, ['deriveKey']);
  const key = await c.subtle.deriveKey({ name: 'PBKDF2', salt, iterations: iter, hash: 'SHA-256' }, km, { name: 'AES-GCM', length: 256 }, false, ['encrypt']);
  const ct = new Uint8Array(await c.subtle.encrypt({ name: 'AES-GCM', iv }, key, new TextEncoder().encode(JSON.stringify(obj))));
  return { salt: b64(salt), iv: b64(iv), ct: b64(ct), iter, at: new Date().toISOString() };
}

// Analyses de match reçues (gardées pour les prochaines mises à jour, jamais en clair)
if (fs.existsSync('travail/analyses.json')) {
  const liste = lire('travail/analyses.json');
  fs.writeFileSync('docs/data/analyses.json', JSON.stringify(await chiffrer(liste)));
  console.log(`${liste.length} analyse(s) de match gardée(s)`);
}

for (const { slug } of lire('equipes.json')) {
  // Observations du championnat
  const obsFile = `travail/${slug}-obs.json`, dataFile = `docs/data/${slug}.json`;
  if (fs.existsSync(obsFile) && fs.existsSync(dataFile)) {
    const obs = lire(obsFile);
    if (Array.isArray(obs.items) && obs.items.length) {
      const data = lire(dataFile);
      data.coach = { ...(await chiffrer(obs)), j: data.lastPlayed };
      fs.writeFileSync(dataFile, JSON.stringify(data, null, 1));
      console.log(`${slug} : ${obs.items.length} observations chiffrées (J${data.lastPlayed})`);
    } else console.log(`${slug} : observations vides, ignorées`);
  } else console.log(`${slug} : pas de nouvelles observations`);

  // Stats individuelles
  const priveFile = `travail/stats-${slug}-prive.json`, statsFile = `docs/data/stats-${slug}.json`;
  if (fs.existsSync(priveFile) && fs.existsSync(statsFile)) {
    const prive = lire(priveFile);
    const anaFile = `travail/stats-${slug}-analyses.json`;
    if (fs.existsSync(anaFile)) {
      try { prive.analyses = lire(anaFile); } catch { console.log(`${slug} : analyses joueurs illisibles, ignorées`); }
    }
    // Pas de nouvelle analyse : on garde la précédente (déchiffrée par cache.mjs)
    const ancienFile = `travail/stats-${slug}-ancien.json`;
    if (!prive.analyses && fs.existsSync(ancienFile)) {
      try { const a = lire(ancienFile).analyses; if (a) { prive.analyses = a; console.log(`${slug} : analyses joueurs précédentes gardées`); } } catch {}
    }
    const stats = lire(statsFile);
    stats.prive = await chiffrer(prive);
    fs.writeFileSync(statsFile, JSON.stringify(stats, null, 1));
    console.log(`${slug} : stats de ${prive.joueurs.length} joueurs chiffrées`);
  }
}
