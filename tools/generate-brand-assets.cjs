// Size and format the supplied artwork without changing its design or colors.
// Run from any directory: node tools/generate-brand-assets.cjs
const fs = require('node:fs/promises');
const path = require('node:path');
const { createRequire } = require('node:module');

const webRoot = path.resolve(__dirname, '../src/TaskTracker.Web');
const sharp = createRequire(path.join(webRoot, 'package.json'))('sharp');
const imageRoot = path.join(webRoot, 'wwwroot/assets/img');
const source = path.join(imageRoot, 'destinity-glass-source.png');
const transparent = { r: 0, g: 0, b: 0, alpha: 0 };

function icon(size, inset = 0, background = transparent) {
    return sharp(source)
        .resize(size - inset * 2, size - inset * 2, { fit: 'contain', background })
        .extend({ top: inset, bottom: inset, left: inset, right: inset, background });
}

async function generate() {
    await fs.mkdir(path.join(imageRoot, 'pwa'), { recursive: true });
    await sharp(source).resize({ height: 384 }).png({ compressionLevel: 9 })
        .toFile(path.join(imageRoot, 'destinity-glass.png'));
    await icon(32).png().toFile(path.join(imageRoot, 'destinity-glass-32.png'));
    for (const size of [192, 512]) {
        await icon(size).png().toFile(path.join(imageRoot, `pwa/glass-icon-${size}.png`));
    }
    // Opaque white backgrounds suit iOS and Android adaptive icon masks.
    await icon(180, 10, '#ffffff').flatten({ background: '#ffffff' }).png()
        .toFile(path.join(imageRoot, 'pwa/glass-apple-touch-icon.png'));
    // An inset of 96px keeps all artwork inside the maskable icon's safe circle.
    await icon(512, 96, '#ffffff').flatten({ background: '#ffffff' }).png()
        .toFile(path.join(imageRoot, 'pwa/glass-icon-maskable-512.png'));

    // ICO contains PNG entries at each standard favicon size, including 16px.
    const sizes = [16, 24, 32, 48, 64, 128, 256];
    const frames = await Promise.all(sizes.map(size => icon(size).png().toBuffer()));
    const directory = Buffer.alloc(6 + frames.length * 16);
    directory.writeUInt16LE(1, 2);
    directory.writeUInt16LE(frames.length, 4);
    let offset = directory.length;
    frames.forEach((frame, index) => {
        const entry = 6 + index * 16;
        directory[entry] = sizes[index] === 256 ? 0 : sizes[index];
        directory[entry + 1] = directory[entry];
        directory.writeUInt16LE(1, entry + 4);
        directory.writeUInt16LE(32, entry + 6);
        directory.writeUInt32LE(frame.length, entry + 8);
        directory.writeUInt32LE(offset, entry + 12);
        offset += frame.length;
    });
    const favicon = Buffer.concat([directory, ...frames]);
    await fs.writeFile(path.join(imageRoot, 'destinity-glass.ico'), favicon);
    await fs.writeFile(path.join(webRoot, 'wwwroot/favicon.ico'), favicon);

    const splashLogo = await icon(320).png().toBuffer();
    for (const [width, height] of [[750, 1334], [828, 1792], [1170, 2532], [1290, 2796]]) {
        const top = Math.round((height - 320) / 2);
        const left = Math.round((width - 320) / 2);
        await sharp({ create: { width, height, channels: 3, background: '#ffffff' } })
            .composite([{ input: splashLogo, top, left }]).png({ compressionLevel: 9 })
            .toFile(path.join(imageRoot, `pwa/glass-splash-${width}x${height}.png`));
    }
    console.log('Generated glass logo, multi-size favicon, install icons and launch screens.');
}

generate().catch(error => { console.error(error.message); process.exitCode = 1; });
