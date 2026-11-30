// The messages between the page and the server, protocol version 3. The field names are those
// of the server (studio/server/hydrosandbox_studio/) and of its record (src/lib/testing/cat/).
// Body axes everywhere: +x forward, +y starboard, +z down, metres.

/** The version of the protocol. */
export const PROTOCOL = 3;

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
 *  finds References, opens Parts, draws the lattice for Mesh and the mass marks for Mass by
 *  these ids. */
export const GROUP = {
  references: "references",
  parts: "parts",
  mass: "mass",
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

/** The prefix of the id of a thing that is a key of the top file: `top.values`, `top.body`.
 *  A group of the tree that is also a thing (Values) has the thing `TOP` + its id. */
export const TOP = "top.";

/** The thing of the body (the row `mass/body`): the key `body` of the top file. The view gives
 *  it to the marks of the totals (the disc of the total centre of gravity, the hollow disc of
 *  the body, the rings of gyration). */
export const BODY = `${TOP}body`;

/** A thing: a part, a servo, a shaft (its final name), a key of the top file that is a thing
 *  (`top.values`, `top.body`: the kind is the key), `frames.<name>` or `references.<name>`. A
 *  name of the core has no dot, so no id of these forms is the name of a part. */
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
  /** The name of the shaft speed signal, as `shaft_port.speed`. */
  signal: string;
};

/** A matrix: three rows of three numbers. */
export type Matrix3 = [Vector3, Vector3, Vector3];

/** The mass of the craft, from the mass matrix of the core: the rigid body, and the totals
 *  at zero joint angles (the body and each point mass). `cg_m`: the centre of gravity;
 *  `inertia_cg_kgm2`: the inertia about it. `axes`: row `k` is the unit principal axis `k`;
 *  `gyration_m[k]`: the radius of gyration about that axis. The page computes none of these. */
export type SceneMass = {
  body: { mass_kg: number; cg_m: Vector3; inertia_cg_kgm2: Matrix3 };
  total: {
    mass_kg: number;
    cg_m: Vector3;
    inertia_cg_kgm2: Matrix3;
    axes: Matrix3;
    gyration_m: Vector3;
  };
};

/** A point mass: its place at zero joint angles and the frame that moves it. It has no
 *  inertia of its own. */
export type ScenePointMass = {
  name: string;
  mass_kg: number;
  position_m: Vector3;
  frame: string;
};

/** A height radar: its place and the unit beam direction at zero joint angles, and the frame
 *  that moves it. */
export type SceneRadar = {
  name: string;
  position_m: Vector3;
  boresight: Vector3;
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
  mass: SceneMass;
  point_masses: ScenePointMass[];
  radars: SceneRadar[];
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
