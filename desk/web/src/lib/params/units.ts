// How a node's declared unit is shown. ROS quantities are SI, angles in radians; people read degrees —
// the one display rule kept in the webgui: a unit counted in radians (rad, rad/s, rad/s²…) is shown in
// degrees. Every other unit as the node declares it.

const DEG = Math.PI / 180;

/** The displayed unit and the SI per displayed unit (SI = display × scale). */
export function displayUnit(unit: string): { unit: string; scale: number } {
    return unit === 'rad' || unit.startsWith('rad/') ? { unit: '°' + unit.slice(3), scale: DEG } : { unit, scale: 1 };
}
