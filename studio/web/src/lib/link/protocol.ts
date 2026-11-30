// The messages between the page and the server, protocol version 2. The field names are those
// of the server (studio/server/hydrosandbox_studio/) and of its record (src/lib/testing/cat/).
// Body axes everywhere: +x forward, +y starboard, +z down, metres.

/** The version of the protocol. */
export const PROTOCOL = 2;

/** A point or a direction in body axes. */
export type Vector3 = [number, number, number];

/** One array of a message: its binary frame comes after the message, in this order. */
export type ArrayEntry = { name: string; dtype: "f4" | "u4"; shape: number[] };

/** The arrays of one message, by name. */
export type Arrays = Record<string, Float32Array | Uint32Array>;

/** A state of a node of the tree or of a check. */
export type State = "good" | "missing" | "error" | "waiting";

/** The mark of a row of the tree (design 7.2), the worst first: a fault, a job waits or runs,
 *  a check did not run, a check is good. The server gives it; null: nothing to say. */
export type Mark = "fault" | "busy" | "unchecked" | "checked";

/** The ids of the groups of the tree that the page names. They are the ids of `GROUPS` of
 *  the server (studio/server/hydrosandbox_studio/tree.py) and a part of the protocol: the page
 *  finds References, opens Parts and draws the lattice for Mesh by these ids. */
export const GROUP = {
  references: "references",
  parts: "parts",
  mesh: "mesh",
} as const;

// From the page

export type OpenMessage = { type: "open"; protocol: number };
export type StopMessage = { type: "stop"; job: number };
export type PageMessage = OpenMessage | StopMessage;

// From the server

type Timed = { t_s: number };

export type SessionFile = { path: string; text: string; kind: "yaml" | "csv" };

export type SessionMessage = Timed & {
  type: "session";
  protocol: number;
  /** The top file, from `folder`. */
  top: string;
  folder: string;
  files: SessionFile[];
};

/** An error of the text or of the build. `path` is the key path in the description. `group`:
 *  the id of the group of the tree that the error belongs to (the server decides it), or null
 *  for an error of no one group (a fault of a whole file). */
export type CraftError = {
  kind: string | null;
  message: string | null;
  file: string | null;
  line: number | null;
  column: number | null;
  path: (string | number)[];
  group: string | null;
};

/** A row of the tree (design 7): a section (`s/<id>`), a group, or a row below a group. The
 *  server gives each field; the page makes no key. */
export type TreeNode = {
  id: string;
  label: string;
  state: State;
  count: number | null;
  note: string | null;
  /** A key of `things`, or null. */
  thing: string | null;
  /** The kind of the row: `section`, `group`, or the kind of the thing (`foil`, `servo`,
   *  `joint`, `flap`, `gate`, ...). */
  icon: string;
  mark: Mark | null;
  /** A key path inside the thing (`flaps.<flap>`) or the group (the name of a value). */
  inside: string | null;
  /** The id of the group that the row selects: on a group, and on a row of a group with no
   *  thing (a source file, a value). */
  group: string | null;
  /** The name of the gate of a gate row below Mesh. */
  gate: string | null;
  children: TreeNode[];
};

export type ThingKey = {
  key: string;
  text: string | null;
  origin: string;
  result: number | null;
};

/** A thing: a part, a servo, a shaft (its final name), `frames.<name>` or `references.<name>`. */
export type Thing = {
  kind: string;
  file: string;
  key: (string | number)[];
  piece: string | null;
  copy: string | null;
  note: string | null;
  keys: ThingKey[];
};

/** The span of one value of the text. Lines and columns count from 1. */
export type Place = {
  file: string;
  path: (string | number)[];
  piece: string | null;
  line: number;
  column: number;
  end_line: number;
  end_column: number;
};

/** A row of `checks`. `mark`: the mark of its state; the server gives it (the page has no
 *  copy of the table of the marks), also for a good row (`checked`). */
export type Check = {
  name: string;
  state: State;
  mark: Mark;
  value: number | null;
  limit: string | null;
  thing: string | null;
  message: string | null;
};

export type CraftMessage = Timed & {
  type: "craft";
  generation: number;
  vessel: { name: string; id: string } | null;
  /** True: this text has an error and the last good picture stays. */
  old: boolean;
  errors: CraftError[];
  tree: TreeNode[];
  things: Record<string, Thing>;
  places: Place[];
  checks: Check[];
};

export type SceneFrame = {
  name: string;
  parent: string | null;
  kind: string | null;
  pivot: Vector3;
  axis: Vector3 | null;
  limits_rad: [number, number] | null;
  signal: string | null;
};

export type Propeller = {
  name: string;
  centre_m: Vector3;
  axis: Vector3;
  diameter_m: number | null;
  frame: string;
};

export type Flap = {
  signal: string;
  hinge_a: Vector3;
  hinge_b: Vector3;
  eta: [number, number];
};

/** The record of a part. `end_faces`: for the first and the last end, the ranges
 *  `[start, stop)` of the rows of `loft_triangles` that close it. */
export type ScenePart = {
  name: string;
  kind: string;
  frame: string;
  /** The hash of the `part` message of this part. */
  hash: string;
  end_faces: [number, number][][];
  flaps: Flap[];
};

export type SceneMessage = Timed & {
  type: "scene";
  generation: number;
  plan_is_display: boolean;
  frames: SceneFrame[];
  propellers: Propeller[];
  parts: ScenePart[];
};

/** The arrays of a part: `loft_points` f4 (n, 3), `loft_triangles` u4 (k, 3), `loft_station`
 *  u4 (n), `lattice_corners` f4 (r, 4, 3) (not for a pod), `outline_points` f4 (p, 3),
 *  `outline_starts` u4 (stations + 1). */
export type PartArrays = {
  loft_points: Float32Array;
  loft_triangles: Uint32Array;
  loft_station: Uint32Array;
  lattice_corners?: Float32Array;
  outline_points: Float32Array;
  outline_starts: Uint32Array;
};

export type PartMessage = Timed & {
  type: "part";
  name: string;
  hash: string;
  arrays: ArrayEntry[];
};

/** A group of a reference file: its triangles are `first` to `first + count - 1`. */
export type ReferenceGroup = {
  name: string;
  layer: string[];
  colour: number[] | null;
  visible: boolean;
  first: number;
  count: number;
};

export type ReferenceFault = {
  kind: string | null;
  message: string;
  file: string | null;
  line: number | null;
  column: number | null;
};

/** The arrays of a reference that was read: `points` f4 (n, 3), `triangles` u4 (m, 3). */
export type ReferenceArrays = { points: Float32Array; triangles: Uint32Array };

/** The marks of the tree after a `reference` message, by node id: of the row of that
 *  reference (`references/<name>`) and of the group `references`. The server makes them. */
export type ReferenceMarks = Record<string, Mark | null>;

export type ReferenceRead = Timed & {
  type: "reference";
  name: string;
  file: string;
  hash: string;
  deflection_m: number | null;
  notes: string[];
  groups: ReferenceGroup[];
  arrays: ArrayEntry[];
  marks: ReferenceMarks;
};

export type ReferenceFailed = Timed & {
  type: "reference";
  name: string;
  file: string;
  error: ReferenceFault;
  marks: ReferenceMarks;
};

export type ReferenceMessage = ReferenceRead | ReferenceFailed;

export type JobState = "waiting" | "running" | "done" | "failed" | "stopped";

export type JobMessage = Timed & {
  type: "job";
  id: number;
  name: string;
  state: JobState;
  fraction: number | null;
  message: string | null;
  /** The key of the thing that the job works on (null for the load job). */
  thing: string | null;
  /** The keys of all things that the job works on (a mirrored pair has two). */
  things: string[];
};

export type RefusedMessage = Timed & { type: "refused"; message: string };

export type ServerMessage =
  | SessionMessage
  | CraftMessage
  | SceneMessage
  | PartMessage
  | ReferenceMessage
  | JobMessage
  | RefusedMessage;

/** The states of a job that ended. */
export const ENDED: readonly JobState[] = ["done", "failed", "stopped"];
