// Déchiffre la partie privée déjà publiée (docs/data/stats-<slug>.json, champ prive)
// vers travail/stats-<slug>-ancien.json, pour réutiliser les résumés e-Marque déjà lus.
import { webcrypto as c } from 'node:crypto';
import fs from 'node:fs';

const code = process.env.COACH_CODE;
if (!code) { console.log('COACH_CODE absent : pas de reprise des lectures précédentes.'); process.exit(0); }
const b = s => Uint8Array.from(Buffer.from(s, 'base64'));
fs.mkdirSync('travail', { recursive: true });

async function dechiffrer(p) {
  const km = await c.subtle.importKey('raw', new TextEncoder().encode(code), 'PBKDF2', false, ['deriveKey']);
  const key = await c.subtle.deriveKey({ name: 'PBKDF2', salt: b(p.salt), iterations: p.iter, hash: 'SHA-256' }, km, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
  return new TextDecoder().decode(await c.subtle.decrypt({ name: 'AES-GCM', iv: b(p.iv) }, key, b(p.ct)));
}

// Analyses de match déjà reçues (Basketball Stats Assistant)
if (fs.existsSync('docs/data/analyses.json')) {
  try {
    fs.writeFileSync('travail/analyses.json', await dechiffrer(JSON.parse(fs.readFileSync('docs/data/analyses.json', 'utf8'))));
    console.log('analyses de match précédentes reprises');
  } catch { console.log('analyses de match précédentes illisibles'); }
}

for (const { slug } of JSON.parse(fs.readFileSync('equipes.json', 'utf8'))) {
  const f = `docs/data/stats-${slug}.json`;
  if (!fs.existsSync(f)) continue;
  const p = JSON.parse(fs.readFileSync(f, 'utf8')).prive;
  if (!p) continue;
  try {
    const km = await c.subtle.importKey('raw', new TextEncoder().encode(code), 'PBKDF2', false, ['deriveKey']);
    const key = await c.subtle.deriveKey({ name: 'PBKDF2', salt: b(p.salt), iterations: p.iter, hash: 'SHA-256' }, km, { name: 'AES-GCM', length: 256 }, false, ['decrypt']);
    const txt = new TextDecoder().decode(await c.subtle.decrypt({ name: 'AES-GCM', iv: b(p.iv) }, key, b(p.ct)));
    fs.writeFileSync(`travail/stats-${slug}-ancien.json`, txt);
    console.log(`${slug} : lectures précédentes reprises`);
  } catch { console.log(`${slug} : partie privée illisible, tout sera relu`); }
}
