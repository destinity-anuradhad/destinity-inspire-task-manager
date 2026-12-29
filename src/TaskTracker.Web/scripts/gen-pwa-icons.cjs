// Generates the PWA icon set from the square brand mark (destinity-inspire.svg).
// Renders the logo onto a solid white square so the teal/orange tiles stay vivid,
// and emits a maskable variant whose logo sits inside the center safe zone so the
// OS circle/squircle mask never clips it. Re-run with: npm run icons:pwa
const sharp = require('sharp');
const fs = require('fs');
const path = require('path');

const IMG = path.join(__dirname, '..', 'wwwroot', 'assets', 'img');
const SRC = path.join(IMG, 'destinity-inspire.svg');
const OUT = path.join(IMG, 'pwa');
fs.mkdirSync(OUT, { recursive: true });

const svg = fs.readFileSync(SRC);
const WHITE = { r: 255, g: 255, b: 255, alpha: 1 };

// logoFrac = fraction of the canvas the logo occupies. Maskable uses a smaller
// fraction (~0.56) to stay within the 80% safe zone once the OS mask is applied.
async function gen(size, logoFrac, file) {
  const logoSize = Math.round(size * logoFrac);
  const logo = await sharp(svg, { density: 512 })
    .resize(logoSize, logoSize, { fit: 'contain', background: { r: 0, g: 0, b: 0, alpha: 0 } })
    .png()
    .toBuffer();
  const offset = Math.round((size - logoSize) / 2);
  await sharp({ create: { width: size, height: size, channels: 4, background: WHITE } })
    .composite([{ input: logo, top: offset, left: offset }])
    .png()
    .toFile(path.join(OUT, file));
  console.log('wrote', path.relative(path.join(__dirname, '..'), path.join(OUT, file)), `(${size}px)`);
}

(async () => {
  await gen(192, 0.76, 'icon-192.png');
  await gen(512, 0.76, 'icon-512.png');
  await gen(512, 0.56, 'icon-maskable-512.png');
  await gen(180, 0.80, 'apple-touch-icon.png');
})().catch(e => { console.error(e); process.exit(1); });
