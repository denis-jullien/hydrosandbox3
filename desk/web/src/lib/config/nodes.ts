// The nodes that the parameter sidebar shows, one group each, in this order (live desk design 7.8).
// A node not running shows no rows. An empty list is allowed.
// - hs_scene: the scene node of the desk (ros/src/hs_scene/hs_scene/scene_node.py: "craft", "params").
// The controller nodes of HS are not in this list: the controller of the controller-node design is
// `fcs_sifly_contract` of fcs-sandbox2 (its parameters come in slice 4); `hs_trim_controller`
// (ros/src/hs_plant/hs_plant/trim_controller.py) has only its "run" file, read at start.
export const PARAM_NODES: readonly string[] = ['hs_scene'];
