// The nodes that the parameter sidebar shows, one group each, in this order (live desk design 7.8).
// A node not running shows no rows. An empty list is allowed.
// - hs_scene: the scene node of the desk (ros/src/hs_scene/hs_scene/scene_node.py: "craft", "params").
// - hs_trim_controller: the controller node of HS in this repository
//   (ros/src/hs_plant/hs_plant/trim_controller.py: "run", read at start).
// Not here: the FS2 controller nodes `fcs_<vessel>_controller`: the sidebar adds each one that the
// bridge lists (vessel/controllerParams.ts `controllerNodes`). `hs_sea` does not exist yet (slice 3).
export const PARAM_NODES: readonly string[] = ['hs_scene', 'hs_trim_controller'];
