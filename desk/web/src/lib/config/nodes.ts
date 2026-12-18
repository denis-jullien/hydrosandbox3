// The nodes that the parameter sidebar shows, one group each, in this order (live desk design 7.8).
// A node not running shows no rows. An empty list is allowed.
// - hs_scene: the scene node of the desk (ros/src/hs_scene/hs_scene/scene_node.py: "craft", "params").
// - hs_trim_controller: the controller node of HS in this repository
//   (ros/src/hs_plant/hs_plant/trim_controller.py: "run", read at start).
// Not here: `fcs_sifly_contract`, the controller of the controller-node design, is a node of
// fcs-sandbox2 (its parameters come in slice 4); `hs_sea` does not exist yet (slice 3).
export const PARAM_NODES: readonly string[] = ['hs_scene', 'hs_trim_controller'];
