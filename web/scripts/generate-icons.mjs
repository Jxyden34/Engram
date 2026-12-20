// Run with node web/scripts/generate-icons.mjs after installing the web dependencies.
// Keep the opaque iOS artwork and safe-area Android foreground as the two masters.
import sharp from "sharp";
import { fileURLToPath } from "node:url";

const path = (name) => fileURLToPath(new URL("../../" + name, import.meta.url));
const art = sharp(path("mobile/assets/icon.png"));
const foreground = sharp(path("mobile/assets/android-icon-foreground.png"));
const targets = [
  ["web/public/apple-touch-icon.png", 180],
  ["web/public/icon-192.png", 192],
  ["web/public/icon-512.png", 512],
  ["web/public/favicon.png", 64],
  ["docs/favicon.png", 96],
  ["extensions/engram-capture/icon.png", 128],
  ["mobile/assets/favicon.png", 64],
];
for (const [file, size] of targets) {
  await art.clone().resize(size).png().toFile(path(file));
}
await foreground.clone().resize(512).png().toFile(path("mobile/assets/splash-icon.png"));
// Android themed icons use a single-color mask. Ignore barely visible transparency.
const alpha = await foreground.clone().extractChannel("alpha").threshold(128).raw().toBuffer();
await sharp({ create: { width: 1024, height: 1024, channels: 3, background: "#ffffff" } })
  .joinChannel(alpha, { raw: { width: 1024, height: 1024, channels: 1 } })
  .png()
  .toFile(path("mobile/assets/android-icon-monochrome.png"));
