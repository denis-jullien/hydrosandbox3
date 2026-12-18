// The trail grid's toroidal addressing: buffer cell b holds world cell w ≡ b (mod n) inside
// the current window [origin, origin + n); a window move reassigns only the cells that left it.
export const wrap = (i: number, n: number): number => ((i % n) + n) % n;
export const windowOrigin = (center: number, dx: number, n: number): number => Math.floor(center / dx) - n / 2;
export const worldCell = (b: number, origin: number, n: number): number => origin + wrap(b - origin, n);
