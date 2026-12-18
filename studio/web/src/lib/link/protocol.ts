// The messages between the page and the server, protocol version 6. The field names are those
// of the server (studio/server/hydrosandbox_studio/) and of its records (src/lib/testing/small/,
// src/lib/testing/minipoc/, src/lib/testing/live_minipoc/). Body axes everywhere: +x forward, +y starboard, +z down, metres.
// JSON text frames; the binary frames of a message come after it, one for each item of its
// `arrays`, little-endian.

/** The version of the protocol. */
export const PROTOCOL = 6;

/** A point or a direction in body axes. */
export type Vector3 = [number, number, number];

/** A matrix: three rows of three numbers. */
export type Matrix3 = [Vector3, Vector3, Vector3];

/** One array of a message: its binary frame comes after the message, in this order. `f8`:
 *  float64, for sim times. */
export type ArrayEntry = {
  name: string;
  dtype: "f4" | "u4" | "f8";
  shape: number[];
};

/** The arrays of one message, by name. */
export type Arrays = Record<string, Float32Array | Uint32Array | Float64Array>;

/** A state of a node of the tree or of a check. `old`: a result of an older picture. */
export type State = "good" | "missing" | "error" | "waiting" | "old";

/** The mark of a row of the tree (design 7.2), the worst first: a fault, a job waits or runs,
 *  a check did not run, a check is good. The server gives it; null: nothing to say. */
export type Mark = "fault" | "busy" | "unchecked" | "checked";

/** The ids of the groups of the tree that the page names. They are ids of the tree of the
 *  server (studio/server/hydrosandbox_studio/documents.py) and a part of the protocol: the
 *  page opens Foils at the first tree, shows the mass marks for Mass, the lattice and the
 *  checks for Mesh, and the lattice for Checks (its rows are the gates). */
export const GROUP = {
  mass: "mass",
  foils: "foils",
  mesh: "mesh",
  checks: "checks",
} as const;

/** The thing of the body (the row `mass/body`). The view gives it to the marks of the totals
 *  (the disc of the total centre of gravity, the hollow disc of the body, the rings of
 *  gyration). */
export const BODY = "body";

// From the page

/** `role`: no role is a page; the language server of an editor sends `editor`; the link to a
 *  running plant sends `tap`, with `source: "plant"`. */
export type OpenMessage = {
  type: "open";
  protocol: number;
  role?: "page" | "editor" | "tap";
  source?: "plant";
};
export type StopMessage = { type: "stop"; job: number };
/** `set`: the set in use that the page showed when the person changed the value (null: the
 *  written values, or no params file). The server writes nothing when it is no longer in use. */
export type SetParamMessage = {
  type: "set_param";
  name: string;
  value: number;
  set: string | null;
};
/** `set` null: the written values. */
export type UseSetMessage = { type: "use_set"; set: string | null };
/** A pick of the person: the shown path of the craft file, the line (from 1) of the thing, and
 *  `craft.code`. The server sends the same fields (with `t_s`) to each editor; not held. */
export type RevealMessage = {
  type: "reveal";
  file: string;
  line: number;
  code: string;
};
/** The actions of a command of the live desk, and of its reply. */
export type LiveAction = "reset" | "pause" | "resume" | "step";
/** A command to the plant (page only). `id`: a whole number that the page chooses; the reply
 *  has it. `steps`: from 1 to 2000 for `step`, else null. */
export type LiveCommandMessage = {
  type: "live_command";
  id: number;
  action: LiveAction;
  steps: number | null;
};
export type PageMessage =
  | OpenMessage
  | StopMessage
  | SetParamMessage
  | UseSetMessage
  | RevealMessage
  | LiveCommandMessage;

// From the server. "Held": the server keeps the last one and sends it to a new page.

type Timed = { t_s: number };

/** `params_file` null: the worker process ended before its first `ready`. */
export type SessionMessage = Timed & {
  type: "session";
  protocol: number;
  file: string;
  folder: string;
  params_file: string | null;
  kept: string | null;
  memory_gb: number;
  load_limit_s: number;
};

/** The steps of a picture: `loading` before the load of the craft file, `shape` when its first
 *  part is sent, `complete` when each job ended, `failed` when the load failed. Held: the last
 *  one. `files`: the shown paths of the outside files whose change started it. */
export type PictureMessage = Timed & {
  type: "picture";
  picture: number;
  state: "loading" | "shape" | "complete" | "failed";
  cause: "open" | "file" | "param" | "set" | "stop";
  files: string[];
};

/** The band. Held until a later picture has the state `shape`. `kind`: the kind of an error of
 *  the core (`HsError.kind`, as `InvalidDefinition`: an error of the load of the craft file),
 *  or a kind that the server itself makes: `LoadLimit` (the load ran past the time limit),
 *  `MemoryError` (the craft file passed the memory limit), `WorkerEnded` (the worker process
 *  ended), `InternalError` (a fault of the studio), `WorkerNotReady` (no worker process at
 *  the open), `CutStopped` (the person stopped the cut of a solid part: `file` is null, the
 *  message says what to do). A new kind of the server needs its own words in the band (panels/shell.ts
 *  `errorWords`); else the page says that the file has an error. */
export type ErrorMessage = Timed & {
  type: "error";
  picture: number;
  kind: string;
  message: string;
  file: string | null;
  line: number | null;
  /** The digest of the text of the craft file of its picture; null for an error that the
   *  server itself makes, and when there is no file. */
  code: string | null;
};

/** The things of the line of the cursor of an editor (1 to 64 keys of `things`; a key can be
 *  of an older text). Not held. */
export type SelectMessage = Timed & { type: "select"; things: string[] };

/** A row of a thing: a label and a value as a text with its unit. */
export type Row = { label: string; text: string };

/** A thing of the craft: `line` is the line of the craft file that declares it, or null. The
 *  worker makes the rows; the page computes no number. `moves`: the keys of the things that it
 *  moves (an actuator: its joint `frames.<name>`, its flaps `flaps.<name>`, a propeller by its
 *  name); empty for each other thing. */
export type Thing = {
  kind: string;
  label: string;
  line: number | null;
  rows: Row[];
  moves: string[];
};

/** An outside file of the craft: a `.foil` file, a solid file or a reference file. `shown`:
 *  its path from the folder of the craft file. `source`: the digest that the `source` message
 *  of the file has for this craft (a held `source` of another digest is not of this craft). */
export type OutsideFile = {
  path: string;
  shown: string;
  sha256: string;
  kind: "foil_file" | "solid_file" | "reference";
  parts: string[];
  references: string[];
  source: string;
};

/** The keys of `things`: `body`; the name of each part; `flaps.<name>`; `frames.<name>` (a
 *  joint or a mount); `actuators.<name>`; `references.<name>`; `files.<shown>`; `solve`. */
export type CraftMessage = Timed & {
  type: "craft";
  picture: number;
  name: string;
  set: string | null;
  /** The digest of the text of the craft file that this craft was made from. */
  code: string;
  things: Record<string, Thing>;
  files: OutsideFile[];
};

/** A row of the tree: a section (`s/<id>`), a group, or a row below a group. The server
 *  gives each field; the page makes no key. */
export type TreeNode = {
  id: string;
  label: string;
  state: State;
  note: string | null;
  count: number | null;
  /** A key of `things`, or null. */
  thing: string | null;
  /** The kind of the row: `section`, `group`, or the kind of the thing (`foil`, `joint`,
   *  `flap`, ...). */
  icon: string;
  mark: Mark | null;
  /** A place inside the thing (`flaps.<name>`). */
  inside: string | null;
  /** The id of the group that the row selects: on a group. */
  group: string | null;
  /** The name of the gate of a gate row below Checks. */
  gate: string | null;
  /** True for a source file that a part is built from. */
  built: boolean;
  /** The things that the eye of a source row shows or hides (part names and
   *  `references.<name>`), or null. */
  shows: string[] | null;
  children: TreeNode[];
};

export type TreeMessage = Timed & {
  type: "tree";
  picture: number;
  nodes: TreeNode[];
};

/** A parameter of the craft file: its value, its range, its written value and its line. */
export type Parameter = {
  name: string;
  value: number;
  low: number;
  high: number;
  written: number;
  line: number | null;
};

export type ParamsMessage = Timed & {
  type: "params";
  picture: number;
  file: string;
  exists: boolean;
  digest: string | null;
  use: string | null;
  sets: string[];
  parameters: Parameter[];
  refused: string | null;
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
  signal: string;
};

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

/** A flap of a part: its thing is `flaps.<name>`. */
export type Flap = {
  name: string;
  signal: string;
  hinge_a: Vector3;
  hinge_b: Vector3;
  eta: [number, number];
};

/** The record of a part. `digest`: the digest of its `part` message (each part of a scene is
 *  drawn: a stopped cut fails the picture). `end_faces`: for the first and the last end, the
 *  ranges `[start, stop)` of the rows of `loft_triangles` that close it. */
export type ScenePart = {
  name: string;
  kind: string;
  frame: string;
  digest: string;
  end_faces: [number, number][][];
  flaps: Flap[];
};

export type SceneMessage = Timed & {
  type: "scene";
  picture: number;
  solve_is_display: boolean;
  frames: SceneFrame[];
  propellers: Propeller[];
  mass: SceneMass;
  point_masses: ScenePointMass[];
  radars: SceneRadar[];
  parts: ScenePart[];
};

/** The arrays of a part: `loft_points` f4 (n, 3), `loft_triangles` u4 (k, 3), `loft_station`
 *  u4 (n), `outline_points` f4 (p, 3), `outline_starts` u4 (stations + 1). */
export type PartArrays = {
  loft_points: Float32Array;
  loft_triangles: Uint32Array;
  loft_station: Uint32Array;
  outline_points: Float32Array;
  outline_starts: Uint32Array;
};

export type PartMessage = Timed & {
  type: "part";
  name: string;
  digest: string;
  arrays: ArrayEntry[];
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

/** A drag table that the store does not have. */
export type TableJob = {
  key: string;
  airfoil: string;
  section: string;
  parts: string[];
  text: string;
};

/** A warning on its thing: of the mesh (the text stops before the place of the declaration:
 *  the line of the thing is that of now), or of the thing `solve` (drag tables that are
 *  missing or not looked for, a mesh that the person stopped). */
export type Warning = { thing: string; text: string };

/** `mesh.state`: a mesh that the person stopped is `failed` too (its row Mesh says it: a
 *  warning, not a fault). `tables.state`: `none` (the solve reads no table), `given` (in the
 *  craft file), `kept` (the store keeps each one), `missing` (the store does not keep each
 *  one: a warning), `no store` (no store folder: not looked for, a warning), `waiting` (the
 *  check of the store waits for the mesh), `not checked` (the mesh failed or was stopped, or
 *  the check gave an error: the row `tables` of the tree says which). */
export type SolveMessage = Timed & {
  type: "solve";
  picture: number;
  display: boolean;
  mesh: {
    state: "waiting" | "current" | "failed";
    changed: string[];
    message: string | null;
  };
  checks: Check[];
  warnings: Warning[];
  tables: {
    state:
      | "none"
      | "given"
      | "kept"
      | "missing"
      | "no store"
      | "waiting"
      | "not checked";
    missing: TableJob[];
  };
};

/** The arrays of a lattice: `lattice_corners` f4 (rings, 4, 3). */
export type LatticeArrays = { lattice_corners: Float32Array };

export type LatticeMessage = Timed & {
  type: "lattice";
  name: string;
  digest: string;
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

/** The arrays of a reference that was read: `points` f4 (n, 3), `triangles` u4 (m, 3). */
export type ReferenceArrays = { points: Float32Array; triangles: Uint32Array };

export type ReferenceRead = Timed & {
  type: "reference";
  name: string;
  file: string;
  digest: string;
  deflection_m: number | null;
  notes: string[];
  groups: ReferenceGroup[];
  arrays: ArrayEntry[];
};

export type ReferenceFailed = Timed & {
  type: "reference";
  name: string;
  file: string;
  error: { kind: string; message: string };
};

export type ReferenceMessage = ReferenceRead | ReferenceFailed;

export type SourceElement = {
  name: string;
  part: string | null;
  first: number;
  count: number;
};

/** A section of a `.foil` file: its points are the rows `first` to `first + count` of
 *  `section_points`; the first `upper` of them are the upper side, the others the lower side. */
export type SourceSection = {
  name: string;
  first: number;
  count: number;
  upper: number;
};

/** A source file that the job `sources` made. Its arrays: `span_m`, `chord_m`, `sweep_m`,
 *  `twist_deg` f4 (n), `section` u4 (n), `section_points` f4 (m, 2). */
export type SourceMade = Timed & {
  type: "source";
  file: string;
  digest: string;
  kind: "foil_file" | "solid_file" | "reference";
  origin_m: Vector3;
  axes: Matrix3;
  unit: string;
  parts: string[];
  references: string[];
  elements: SourceElement[];
  sections: SourceSection[];
  note: string | null;
  arrays: ArrayEntry[];
};

/** A source file that the job `sources` did not make: the job was stopped (the kind
 *  `Stopped`) or failed for this file. */
export type SourceFailed = Timed & {
  type: "source";
  file: string;
  digest: string;
  error: { kind: string; message: string };
};

export type SourceMessage = SourceMade | SourceFailed;

/** A line of the kept results (`hs.StatusLine.document()`). */
export type StatusLine = {
  kind: string;
  label: string;
  key: string;
  state: "current" | "out of date";
  changed: string[];
  older: number;
  made_at: string;
};

/** A line of the `results` message: the line of `hs.StatusLine.document()` and `row`, the key
 *  of its row of RESULTS in the tree (`results/` and 12 hex digits made from its kind and its
 *  label: a new kept result does not change it). */
export type ResultLine = StatusLine & { row: string };

export type ResultsMessage = Timed & {
  type: "results";
  picture: number;
  state: "waiting" | "listed" | "no store" | "no solve" | "failed";
  message: string | null;
  store: string | null;
  code: string | null;
  no_device: string | null;
  lines: ResultLine[];
};

export type JobState = "waiting" | "running" | "done" | "failed" | "stopped";

export type JobMessage = Timed & {
  type: "job";
  id: number;
  picture: number;
  name: string;
  state: JobState;
  /** Always null now: the server does not tell how much of a job is done. */
  fraction: number | null;
  message: string | null;
  /** The key of the thing that the job works on, or null. */
  thing: string | null;
  /** The keys of all things that the job works on. */
  things: string[];
};

export type RefusedMessage = Timed & { type: "refused"; message: string };

// The live desk: the tap gives these messages and the server adds `t_s` (and `since_s`,
// `dropped`); the server makes `live_tree` and the state `no tap`.

/** The states of the link to a plant, in their order of precedence. */
export type LiveLinkState =
  | "no tap"
  | "no plant"
  | "waiting"
  | "running"
  | "paused"
  | "faulted"
  | "stale";

export type LiveLinkMessage = Timed & {
  type: "live_link";
  state: LiveLinkState;
  /** The notes of the plant, or the reason of the state. */
  note: string | null;
  /** The `t_s` of the server when this state started. */
  since_s: number;
  /** null: no tap. */
  source: "plant" | null;
};

export type LiveRunMessage = Timed & {
  type: "live_run";
  run_file: string;
  craft_name: string;
  /** unknown: the tap has no craft loaded yet. */
  match: "same" | "other" | "unknown";
  /** For example "the mechanism differs", "the last picture of the craft failed". */
  match_reason: string | null;
  mode: "realtime" | "lockstep";
  realtime_factor: number;
  dt_s: number;
  controller_period_s: number;
  epoch: number;
  paused: boolean;
  sensors: { name: string; period_s: number }[];
  controls: string[];
  /** The services of the plant that the tap sees on the ROS graph. */
  services: { reset: boolean; pause: boolean; step: boolean };
  /** The rows of the Plant panel, text with units. */
  rows: Row[];
};

export type LivePoseMessage = Timed & {
  type: "live_pose";
  epoch: number;
  step: number;
  /** The sim time of the record. */
  time_s: number;
  /** The frame names, in the order of the arrays. */
  frames: string[];
  /** Calm water: the plane n · x = offset_m, in body axes. */
  water: { normal: Vector3; offset_m: number };
  truth: {
    position_ned_m: Vector3;
    quaternion_wxyz: [number, number, number, number];
    velocity_body_ms: Vector3;
    rate_body_rads: Vector3;
    roll_rad: number;
    pitch_rad: number;
  };
  /** By "<thing>.angle", rad. */
  angles: Record<string, number>;
  /** By "<thing>.speed", rev/s. */
  speeds: Record<string, number>;
  /** The angle signals outside their travel. */
  outside: string[];
  /** The records lost since the last pose (step gaps). */
  lost: number;
  /** The sim time made in the last 1 s of wall time / 1 s; null before 1 s of data. */
  realtime_measured: number | null;
  /** frame_rotations f4 (n, 3, 3), frame_positions f4 (n, 3), body_rotation f4 (3, 3) (body
   *  to NED). */
  arrays: ArrayEntry[];
};

export type LiveSamplesMessage = Timed & {
  type: "live_samples";
  epoch: number;
  channels: {
    /** "<topic>:<field path>", for example "/fcs/plant/truth:position_ned_m[2]". */
    name: string;
    unit: string | null;
    /** The rows of the arrays. */
    first: number;
    count: number;
    /** 1: each sample. */
    thinned_by: number;
    /** null: the tap cannot count the losses on this topic. */
    lost: number | null;
  }[];
  /** The batches that the server dropped for this page. */
  dropped: number;
  /** time_s f8 (n), value f4 (n). */
  arrays: ArrayEntry[];
};

export type LiveDiagnosticsMessage = Timed & {
  type: "live_diagnostics";
  statuses: {
    name: string;
    hardware_id: string;
    /** DiagnosticStatus 0, 1, 2, 3. */
    level: "ok" | "warn" | "error" | "stale";
    message: string;
    values: { key: string; value: string }[];
    /** The sim time of the message. */
    stamp_s: number;
  }[];
};

export type LiveReplyMessage = Timed & {
  type: "live_reply";
  /** The id of the command of the page. */
  id: number;
  action: LiveAction;
  success: boolean;
  message: string;
};

/** The rows of the section LIVE of the tree; the server makes them. */
export type LiveTreeMessage = Timed & { type: "live_tree"; nodes: TreeNode[] };

/** The messages of the live desk. */
export type LiveMessage =
  | LiveLinkMessage
  | LiveRunMessage
  | LivePoseMessage
  | LiveSamplesMessage
  | LiveDiagnosticsMessage
  | LiveReplyMessage
  | LiveTreeMessage;

export type ServerMessage =
  | SessionMessage
  | PictureMessage
  | ErrorMessage
  | SelectMessage
  | CraftMessage
  | TreeMessage
  | ParamsMessage
  | SceneMessage
  | PartMessage
  | SolveMessage
  | LatticeMessage
  | ReferenceMessage
  | SourceMessage
  | ResultsMessage
  | JobMessage
  | RefusedMessage
  | LiveMessage;

/** The states of a job that ended. */
export const ENDED: readonly JobState[] = ["done", "failed", "stopped"];
