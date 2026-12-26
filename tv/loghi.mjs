// Crea loghi/<id>.webp: logo intero su sfondo 16:9 leggibile. Solo per i canali che non ce l'hanno.
// Serve sharp: SHARP=/cartella/con/node_modules/sharp node loghi.mjs
import { readFile, writeFile, mkdir, access } from "node:fs/promises";
import { createRequire } from "node:module";
const sharp = createRequire(import.meta.url)(process.env.SHARP || "sharp");
const qui = new URL("./", import.meta.url);
const canali = JSON.parse(await readFile(new URL("canali.json", qui)));
await mkdir(new URL("loghi/", qui), { recursive: true });
const W = 480, H = 270, senza = [];
const esc = t => t.replace(/&/g, "&amp;").replace(/</g, "&lt;");
async function uno(c) {
    const f = new URL(`loghi/${c.id}.webp`, qui);
    try { await access(f); return } catch {}
    try {
        let dati;
        if (c.logo?.startsWith("locale:")) return void await sharp(await readFile(new URL(`loghi/${c.logo.slice(7)}.png`, qui))).resize(W, H).webp({ quality: 82 }).toFile(f.pathname);
        const r = await fetch(c.logo, { signal: AbortSignal.timeout(12000) });
        if (!r.ok) throw Error(r.status);
        dati = Buffer.from(await r.arrayBuffer());
        let img = await sharp(dati, { density: 300 }).resize(600, 400, { fit: "inside" }).ensureAlpha().png().toBuffer();
        try { img = await sharp(img).trim().toBuffer() } catch {}
        const { data, info } = await sharp(img).raw().toBuffer({ resolveWithObject: true });
        let a = 0, l = 0;
        for (let i = 0; i < data.length; i += 4) { a += data[i + 3]; l += data[i + 3] * (0.21 * data[i] + 0.72 * data[i + 1] + 0.07 * data[i + 2]) / 255 }
        const pieno = a / 255 / (info.width * info.height) > 0.97;
        const fondo = pieno || l / a <= 0.72 ? "#f1f2f6" : "#1b2440";
        const logo = await sharp(img).resize(300, 170, { fit: "inside" }).toBuffer();
        await sharp({ create: { width: W, height: H, channels: 3, background: fondo } }).composite([{ input: logo }]).webp({ quality: 82 }).toFile(f.pathname);
    } catch (e) {
        senza.push(c.nome);
        const righe = c.nome.match(/.{1,16}(\s|$)|\S+/g).slice(0, 3);
        const t = righe.map((r, i) => `<text x="240" y="${148 + (i - (righe.length - 1) / 2) * 52}" font-size="44" font-family="Helvetica" font-weight="bold" fill="#fff" text-anchor="middle">${esc(r.trim())}</text>`).join("");
        await sharp(Buffer.from(`<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}"><rect width="100%" height="100%" fill="#1b2440"/>${t}</svg>`)).webp().toFile(f.pathname);
    }
}
const coda = [...canali];
await Promise.all(Array.from({ length: 24 }, async () => { while (coda.length) await uno(coda.shift()) }));
console.log(canali.length, "loghi; solo scritta:", senza.length, senza.slice(0, 30));
