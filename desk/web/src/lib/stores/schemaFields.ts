// The plot fields of a topic from the schema of its advertise message, before any message (live desk
// design 6.3: the page subscribes to a topic only while a plot, a card or a layer uses it). The names
// are those that flattenMessage gives a message of the schema. The elements of an array of no fixed
// length (names / values, /tf frames, a bounded array) come only with the messages: the schema gives
// the head of their names (`lists`), and a key under a head belongs to the topic.
import { parse as parseMessageDefinition } from '@foxglove/rosmsg';
import { MAX_ARRAY, MAX_FIELDS, fieldName, type FieldPath } from './flatten';

// The types of @foxglove/message-definition (not a direct dependency), as parse gives them.
type MessageDefinition = ReturnType<typeof parseMessageDefinition>[number];
type MessageDefinitionField = MessageDefinition['definitions'][number];

export interface SchemaFields {
    /** Each field that every message of the schema has, with its path (as flattenMessage gives it). */
    fields: Map<string, FieldPath>;
    /** The head (`<prefix>_<path>_`) of the names of each array whose elements only the messages give. */
    lists: string[];
    /** False when no message of the schema is telemetry (a fixed array above MAX_ARRAY, too many fields). */
    telemetry: boolean;
}

const NUMERIC = /^(bool|byte|char|u?int(8|16|32|64)|float(32|64))$/;
const TIME = /^(time|duration)$/;
const typeKey = (type: string): string => type.replace('/msg/', '/');

/** The fields of a schema (ros2msg text) under `prefix`; null when it does not parse. */
export function schemaFields(prefix: string, schema: string): SchemaFields | null {
    let definitions: MessageDefinition[];
    try {
        definitions = parseMessageDefinition(schema, { ros2: true });
    } catch {
        return null;
    }
    const byType = new Map(definitions.slice(1).map((d) => [typeKey(d.name ?? ''), d.definitions]));
    const fields = new Map<string, FieldPath>();
    const lists: string[] = [];
    let telemetry = true;

    const put = (segments: string[], last: FieldPath['last'], elements: number[]) =>
        fields.set(fieldName(prefix, ...segments), { segments, last, elements });

    const ownFields = (defs: MessageDefinitionField[]) => defs.filter((f) => !f.isConstant);
    const isQuaternion = (defs: MessageDefinitionField[]) => {
        const own = ownFields(defs);
        return own.length === 4 && ['x', 'y', 'z', 'w'].every((k) => own.some((f) => f.name === k && NUMERIC.test(f.type)));
    };
    const euler = (segments: string[], elements: number[]) => {
        for (const angle of ['roll', 'pitch', 'yaw']) put([...segments, angle], 'euler', elements);
    };

    // One value of `type` at `segments` (what it is to its parent: `last`).
    function visitValue(type: string, segments: string[], elements: number[], last: FieldPath['last']): void {
        if (NUMERIC.test(type)) return void put(segments, last, elements);
        if (TIME.test(type)) {
            put([...segments, 'sec'], 'key', elements);
            put([...segments, 'nanosec'], 'key', elements);
            return;
        }
        const defs = byType.get(typeKey(type));
        if (!defs) return;                                          // a string, or a type not sent
        visitStruct(defs, segments, elements);
        if (isQuaternion(defs)) euler(segments, elements);
    }

    function visitStruct(defs: MessageDefinitionField[], segments: string[], elements: number[]): void {
        const own = ownFields(defs);
        own.forEach((f, i) => {
            if (f.name === 'header') return;                       // flattenMessage leaves it out
            const path = [...segments, f.name];
            if (!f.isArray) return visitValue(f.type, path, elements, 'key');
            const isNumeric = NUMERIC.test(f.type);
            const struct = byType.get(typeKey(f.type));
            if (!isNumeric && !TIME.test(f.type) && !struct) return; // an array of strings: no field
            const length = f.arrayLength;
            // flattenMessage names the elements of a numeric array by a string array before it, and the
            // elements of a message array by their first string field: then only the messages tell.
            const namedBefore = isNumeric && own.slice(0, i).some((g) => g.isArray && g.type === 'string');
            const namedByField = struct !== undefined && ownFields(struct).some((g) => !g.isArray && g.type === 'string');
            if (length === undefined || namedBefore || namedByField) {
                if (length !== undefined && length > MAX_ARRAY) telemetry = false;
                lists.push(`${fieldName(prefix, ...path)}_`);
                return;
            }
            if (length > MAX_ARRAY) {
                telemetry = false;
                return;
            }
            for (let k = 0; k < length; k++) {
                visitValue(f.type, [...path, String(k)], [...elements, path.length], 'element');
            }
            if (isNumeric && length === 4 && f.name.endsWith('xyzw')) euler(path, elements);
        });
    }

    visitStruct(definitions[0]?.definitions ?? [], [], []);
    if (fields.size > MAX_FIELDS) telemetry = false;
    return { fields, lists, telemetry };
}
