const PALETTE = [
    "#0284c7", // Sky 600
    "#db2777", // Pink 600
    "#d97706", // Amber 600
    "#65a30d", // Lime 600
    "#7c3aed", // Violet 600
    "#dc2626", // Red 600
    "#059669", // Emerald 600
    "#0891b2", // Cyan 600
];

export function getColor(index: number): string {
    return PALETTE[index % PALETTE.length];
}