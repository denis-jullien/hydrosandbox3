import uPlot from 'uplot';

/** A time range kept inside the data [oldest, newest]: slid back from either end, the whole data when
 *  wider (history navigation never shows the future, nor the empty past); unchanged without data. */
export function clampToData(range: [number, number], data: [number, number] | null): [number, number] {
    if (!data || !(data[1] > data[0])) return range;
    const [t0, t1] = data;
    const width = range[1] - range[0];
    if (width >= t1 - t0) return [t0, t1];
    if (range[1] > t1) return [t1 - width, t1];
    if (range[0] < t0) return [t0, t0 + width];
    return range;
}

/** A box zoom needs this much drag (px): uPlot's default 0 turned a click's jitter into a zoom on a sliver. */
export const MIN_BOX_ZOOM_PX = 8;

/** The plotted time column's first and last values, or null. */
function dataExtent(u: uPlot): [number, number] | null {
    const t = u.data?.[0] as ArrayLike<number> | undefined;
    return t && t.length > 1 ? [t[0], t[t.length - 1]] : null;
}

/** The plots' mouse handling: the wheel zooms (while live, the live window via `onLiveZoom`; in history,
 *  the chart around the cursor), a middle-drag pans (it leaves live: 'uplot-interact') — both kept inside
 *  the data (clampToData) — a box zoom needs a real drag (MIN_BOX_ZOOM_PX), a double-click
 *  returns to live (`onResume`) instead of uPlot's reset to all the data. A plain click does nothing. */
export function wheelZoomPlugin(opts: { factor: number; live?: () => boolean; onLiveZoom?: (factor: number) => void; onResume?: () => void }) {
    const factor = opts.factor || 0.75;

    return {
        opts: (_u: uPlot, o: uPlot.Options): uPlot.Options => ({
            ...o,
            cursor: {
                ...o.cursor,
                drag: { ...o.cursor?.drag, dist: MIN_BOX_ZOOM_PX },
                bind: {
                    ...o.cursor?.bind,
                    dblclick: () => () => { opts.onResume?.(); return null; },
                },
            },
        }),
        hooks: {
            ready: (u: uPlot) => {
                const over = u.over;

                // ------------------------------------------------------
                // 1. MIDDLE CLICK DRAG (PANNING)
                // ------------------------------------------------------
                over.addEventListener("mousedown", e => {
                    if (e.button === 1) { // Middle Mouse Button
                        e.preventDefault();
                        
                        // Signal interaction to stop Live Mode immediately
                        over.dispatchEvent(new CustomEvent('uplot-interact', { bubbles: true }));

                        // Store starting positions
                        const left0 = e.clientX;
                        const scXMin0 = u.scales.x.min;
                        const scXMax0 = u.scales.x.max;

                        // Calculate scale factor: How many X units (seconds) is 1 pixel?
                        // We use u.posToVal to get the value difference between pixel 1 and 0
                        const xUnitsPerPx = u.posToVal(1, 'x') - u.posToVal(0, 'x');

                        if (scXMin0 == null || scXMax0 == null) return;

                        function onmove(e: MouseEvent) {
                            e.preventDefault();
                            
                            const left1 = e.clientX;
                            // Calculate delta in X units
                            // Note: Dragging Right (positive delta) should move window Left (decrease min/max)
                            // So we subtract dx
                            const dx = xUnitsPerPx * (left1 - left0);

                            const [min, max] = clampToData([scXMin0! - dx, scXMax0! - dx], dataExtent(u));
                            u.setScale('x', { min, max });
                        }

                        function onup() {
                            document.removeEventListener("mousemove", onmove);
                            document.removeEventListener("mouseup", onup);
                        }

                        document.addEventListener("mousemove", onmove);
                        document.addEventListener("mouseup", onup);
                    }
                });

                // ------------------------------------------------------
                // 2. WHEEL ZOOM (SCROLLING)
                // ------------------------------------------------------
                over.addEventListener("wheel", e => {
                    e.preventDefault();

                    const { left, top } = u.cursor;
                    if (left == null || top == null || left < 0 || top < 0) return;

                    // Live: zoom the live window (it keeps following the newest sample).
                    if (opts.live?.()) {
                        opts.onLiveZoom?.(e.deltaY < 0 ? factor : 1 / factor);
                        return;
                    }

                    // Signal interaction
                    over.dispatchEvent(new CustomEvent('uplot-interact', { bubbles: true }));

                    const xMin = u.scales.x.min!;
                    const xMax = u.scales.x.max!;
                    const xRange = xMax - xMin;

                    // The plot's width now (the pane may have been resized since it was created).
                    const leftPct = left / over.getBoundingClientRect().width;
                    const xVal = u.posToVal(left, "x");

                    // Calculate new range based on Scroll Direction
                    // deltaY < 0 means Scroll Up (Zoom In)
                    let nxRange = e.deltaY < 0 ? xRange * factor : xRange / factor;

                    // Clamp Zoom In (Prevent zooming infinitely close, e.g., < 10ms)
                    if (nxRange < 0.01) nxRange = 0.01;

                    // Calculate new Min/Max keeping the cursor position focal
                    const nxMin = xVal - leftPct * nxRange;
                    const [min, max] = clampToData([nxMin, nxMin + nxRange], dataExtent(u));

                    u.batch(() => {
                        u.setScale("x", { min, max });
                    });
                });
            }
        }
    };
}