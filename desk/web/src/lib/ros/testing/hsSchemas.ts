// The schema text of HS messages as foxglove_bridge advertises it (the message, then each type it
// uses after a line of '=' and "MSG: <type>"), made from the .msg files of `ros/src/hs_interfaces`
// and the ROS types they use, for tests (node only: it reads files).
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

/** The tests run in desk/web (`npm --prefix desk/web test`). */
const MSG_DIR = resolve(process.cwd(), '../../ros/src/hs_interfaces/msg') + '/';
const SEPARATOR = '='.repeat(80);

const ROS: Record<string, string> = {
    'builtin_interfaces/Time': 'int32 sec\nuint32 nanosec\n',
    'std_msgs/Header': 'builtin_interfaces/Time stamp\nstring frame_id\n',
    'diagnostic_msgs/KeyValue': 'string key\nstring value\n',
    'diagnostic_msgs/DiagnosticStatus':
        'byte OK=0\nbyte WARN=1\nbyte ERROR=2\nbyte STALE=3\nbyte level\nstring name\nstring message\nstring hardware_id\nKeyValue[] values\n',
    'diagnostic_msgs/DiagnosticArray': 'std_msgs/Header header\nDiagnosticStatus[] status\n',
    'tf2_msgs/TFMessage': 'geometry_msgs/TransformStamped[] transforms\n',
    'geometry_msgs/TransformStamped': 'std_msgs/Header header\nstring child_frame_id\nTransform transform\n',
    'geometry_msgs/Transform': 'Vector3 translation\nQuaternion rotation\n',
    'geometry_msgs/Vector3': 'float64 x\nfloat64 y\nfloat64 z\n',
    'geometry_msgs/Quaternion': 'float64 x\nfloat64 y\nfloat64 z\nfloat64 w\n',
};

function text(type: string): string {
    if (ROS[type]) return ROS[type];
    return readFileSync(`${MSG_DIR}${type.split('/')[1]}.msg`, 'utf8');
}

/** The types a definition uses (`pkg/Name`, or a bare `Name` of the same package). */
function uses(type: string, body: string): string[] {
    const pkg = type.split('/')[0];
    const out: string[] = [];
    for (const raw of body.split('\n')) {
        const line = raw.replace(/#.*/, '').trim();
        if (!line || line.includes('=')) continue;
        const name = line.split(/\s+/)[0].replace(/\[.*\]$/, '');
        if (/^(bool|byte|char|u?int(8|16|32|64)|float(32|64)|string|wstring)$/.test(name)) continue;
        out.push(name.includes('/') ? name : `${pkg}/${name}`);
    }
    return out;
}

/** The bridge schema of `type` (`hs_interfaces/PlantRun`, `diagnostic_msgs/DiagnosticArray`). */
export function bridgeSchema(type: string): string {
    const seen = new Set<string>([type]);
    const parts = [text(type)];
    const queue = uses(type, parts[0]);
    while (queue.length) {
        const t = queue.shift()!;
        if (seen.has(t)) continue;
        seen.add(t);
        const body = text(t);
        parts.push(`${SEPARATOR}\nMSG: ${t}\n${body}`);
        queue.push(...uses(t, body));
    }
    return parts.join('\n');
}

/** The schema name that the bridge gives `type`. */
export const bridgeName = (type: string): string => type.replace('/', '/msg/');
