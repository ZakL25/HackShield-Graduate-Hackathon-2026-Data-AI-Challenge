import type { Model } from "./api";
export type Dimensions = { width: number; height: number };
export function validBox(box: number[] | null, dimensions: Dimensions): box is [number, number, number, number] {
  return !!box && box.length === 4 && box.every(Number.isFinite) && box[0] >= 0 && box[1] >= 0 && box[2] > box[0] && box[3] > box[1] && box[2] <= dimensions.width && box[3] <= dimensions.height;
}
export function maskIssue(mask: Model<"MaskGeometry">, dimensions: Dimensions): string | null {
  if (mask.encoding !== "rle-row-major" || mask.width !== dimensions.width || mask.height !== dimensions.height) return "Dimensions du masque différentes de la grille orientée de l’image : superposition désactivée.";
  if (!Number.isSafeInteger(mask.width) || !Number.isSafeInteger(mask.height) || mask.width <= 0 || mask.height <= 0 || mask.width * mask.height > 100_000_000 || mask.counts.length > 1_000_000) return "Masque trop volumineux pour cet aperçu.";
  if (mask.counts.some(count => !Number.isSafeInteger(count) || count < 0) || mask.counts.reduce((sum, count) => sum + count, 0) !== mask.width * mask.height) return "Encodage RLE invalide : masque non affiché.";
  return null;
}
// Geometry is decoded from background-first, row-major runs. No full-size bitmap allocation.
export function* rleRectangles(mask: Model<"MaskGeometry">): Generator<[number, number, number, number]> {
  let offset = 0, foreground = false, rectangles = 0;
  for (const count of mask.counts) {
    let remaining = count;
    if (foreground) {
      let cursor = offset;
      while (remaining > 0) {
        if (++rectangles > 250_000) throw new Error("Masque trop complexe pour l’aperçu.");
        const x = cursor % mask.width;
        const y = Math.floor(cursor / mask.width);
        if (x === 0 && remaining >= mask.width) {
          const rows = Math.floor(remaining / mask.width);
          yield [0, y, mask.width, rows]; cursor += rows * mask.width; remaining -= rows * mask.width;
        } else {
          const length = Math.min(remaining, mask.width - x);
          yield [x, y, length, 1]; cursor += length; remaining -= length;
        }
      }
    }
    offset += count; foreground = !foreground;
  }
}
