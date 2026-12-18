// A parameter as the sidebar shows it, whatever its source (a ROS node, a CANopen object, the
// simulator): adapters (params/adapters) turn each source's model into rows.

export type ParamKind = 'bool' | 'int' | 'float' | 'string';
export type ParamValue = number | boolean | string;

export interface ParamRow {
    /** The name written back through the bridge (`/<node>.<key>`, `/fcs_canopen.obj_…`, the sim's). */
    name: string;
    label: string;
    /** '' when the name carries none. */
    unit: string;
    /** '' for none. */
    group: string;
    kind: ParamKind;
    /** The source's value (optimistic after a write: the tracked row shows the node's). */
    value: ParamValue;
    min?: number;
    max?: number;
    step?: number;
    readOnly: boolean;
    description: string;
    /** A string's fixed values (shown as a choice), else absent. */
    options?: string[];
}

/** A trailing `[unit]` in a label is its unit: `height[m]` → height, m. */
export function parseUnit(label: string): { label: string; unit: string } {
    const m = /^(.*?)\s*\[([^\]]+)\]\s*$/.exec(label);
    return m ? { label: m[1], unit: m[2] } : { label, unit: '' };
}
