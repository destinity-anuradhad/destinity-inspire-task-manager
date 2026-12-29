// Generates iOS launch (splash) images: the brand mark centered on a white field,
// one PNG per common iPhone portrait resolution. Referenced from apple-touch-startup-image
// link tags in _Layout. Re-run with: node scripts/gen-pwa-splash.cjs
const sharp = require('sharp');
const fs = require('fs');
const path = require('path');

const IMG = path.join(__dirname, '..', 'wwwroot', 'assets', 'img');
const SRC = path.join(IMG, 'destinity-inspire.svg');
const OUT = path.join(IMG, 'pwa');
fs.mkdirSync(OUT, { recursive: true });

const svg = fs.readFileSync(SRC);
const WHITE = { r: 255, g: 255, b: 255, alpha: 1 };

async function splash(w, h) {
  const logoSize = Math.round(Math.min(w, h) * 0.3);
  const logo = await sharp(svg, { density: 512 })
    .resize(logoSize, logoSize, { fit: 'contain', background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png().toBuffer();
  const file = `splash-${w}x${h}.png`;
  await sharp({ create: { width: w, height: h, channels: 4, background: WHITE } })
    .composite([{ input: logo, top: Math.round((h - logoSize) / 2), left: Math.round((w - logoSize) / 2) }])
    .png().toFile(path.join(OUT, file));
  console.log('wrote', file);
}

// Common current iPhone portrait resolutions (physical px).
const SIZES = [[1170, 2532], [1290, 2796], [828, 1792], [750, 1334]];
(async () => { for (const [w, h] of SIZES) await splash(w, h); })()
  .catch(e => { console.error(e); process.exit(1); });
