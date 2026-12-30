// The nodes that the parameter sidebar shows, one group each, in this order (live desk design 7.8).
// A node not running shows no rows. An empty list is allowed.
// - hs_sea: the sea that the desk asks for (ros/src/hs_scene/hs_scene/sea_node.py): "sea", "waves.*", "swell.*".
// - hs_scene: the scene node of the desk (ros/src/hs_scene/hs_scene/scene_node.py: "craft", "params").
// Not here: the FS2 controller nodes `fcs_<vessel>_controller`: the sidebar adds each one that the
// bridge lists (vessel/controllerParams.ts `controllerNodes`).
export const PARAM_NODES: readonly string[] = ['hs_sea', 'hs_scene'];
