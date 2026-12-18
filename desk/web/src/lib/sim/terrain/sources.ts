// Free online terrain: AWS Terrarium elevation (Mapzen / AWS open data) and aerial imagery tried per
// tile among the sources covering it — SWISSIMAGE (swisstopo, Switzerland and its border regions),
// IGN orthophotos (France), then the global EOX Sentinel-2 cloudless 2016 mosaic (CC BY 4.0). All Web
// Mercator XYZ, 256 px tiles.

export const TERRARIUM_URL = 'https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png';
export const TERRARIUM_MAX_ZOOM = 15;
export const IMAGERY_MAX_LEVEL = 17;
/** [west, south, east, north] (°): where a source has imagery (a 4xx / blank outside). */
type Box = [number, number, number, number];
const IMAGERY_SOURCES: readonly { url: string; box: Box }[] = [
    { url: 'https://wmts.geo.admin.ch/1.0.0/ch.swisstopo.swissimage/default/current/3857/{z}/{x}/{y}.jpeg', box: [5.1, 45.4, 11.6, 48.3] },
    {
        url: 'https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg',
        box: [-5.6, 41.2, 9.8, 51.2],   // metropolitan France and Corsica
    },
    { url: 'https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg', box: [-180, -90, 180, 90] },
];
export const IMAGERY_CHAIN: readonly string[] = IMAGERY_SOURCES.map((s) => s.url);

/** The imagery sources worth asking for a tile: those whose area it overlaps, in chain order. */
export function imageryFor(z: number, x: number, y: number): string[] {
    const n = 2 ** z;
    const lon = (i: number) => (i / n) * 360 - 180;
    const lat = (j: number) => (Math.atan(Math.sinh(Math.PI * (1 - (2 * j) / n))) * 180) / Math.PI;
    const [w, e, north, south] = [lon(x), lon(x + 1), lat(y), lat(y + 1)];
    return IMAGERY_SOURCES.filter(({ box: [bw, bs, be, bn] }) => w <= be && e >= bw && south <= bn && north >= bs).map((s) => s.url);
}

const TILE = 256;

export function tileUrl(template: string, z: number, x: number, y: number): string {
    return template.replace(/{z}/g, String(z)).replace(/{x}/g, String(x)).replace(/{y}/g, String(y));
}

/** The Web Mercator tile holding a point, and the point's pixel position inside it. */
export function lonLatToTile(lonDeg: number, latDeg: number, z: number): { x: number; y: number; fx: number; fy: number } {
    const n = 2 ** z;
    const lat = (latDeg * Math.PI) / 180;
    const gx = ((lonDeg + 180) / 360) * n;
    const gy = ((1 - Math.log(Math.tan(lat) + 1 / Math.cos(lat)) / Math.PI) / 2) * n;
    const x = Math.floor(gx);
    const y = Math.floor(gy);
    return { x, y, fx: (gx - x) * TILE, fy: (gy - y) * TILE };
}

/** The pixels within `r` of a point in a tile (clamped to the tile), row by row. */
export function windowPixels(fx: number, fy: number, r: number): [number, number][] {
    const cx = Math.min(TILE - 1, Math.floor(fx));
    const cy = Math.min(TILE - 1, Math.floor(fy));
    const out: [number, number][] = [];
    for (let y = Math.max(0, cy - r); y <= Math.min(TILE - 1, cy + r); y++)
        for (let x = Math.max(0, cx - r); x <= Math.min(TILE - 1, cx + r); x++) out.push([x, y]);
    return out;
}

export function decodeTerrarium(r: number, g: number, b: number): number {
    return r * 256 + g + b / 256 - 32768;
}

/** The water surface from DEM heights around the location: the lowest (a lake surface next to a
 *  shore), never below sea level (bathymetry at sea). */
export function waterLevelFrom(heights: readonly number[]): number {
    return heights.length ? Math.max(0, Math.min(...heights)) : 0;
}

type Fetch = (url: string, init?: RequestInit) => Promise<Response>;

/** The first source in the chain serving an image for the tile; aborts propagate at once. */
export async function fetchChain(templates: readonly string[], z: number, x: number, y: number, fetchFn: Fetch, init?: RequestInit): Promise<Response> {
    for (const t of templates) {
        let res: Response;
        try {
            res = await fetchFn(tileUrl(t, z, x, y), init);
        } catch (e) {
            if ((e as { name?: string }).name === 'AbortError') throw e;
            continue;
        }
        if (res.ok && (res.headers.get('content-type') ?? '').startsWith('image/')) return res;
    }
    throw new Error(`no imagery for tile ${z}/${x}/${y}`);
}
