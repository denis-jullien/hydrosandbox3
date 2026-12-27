// The reset of the HS plant (`ros2 service call /fcs/plant/reset std_srvs/srv/Trigger`,
// hs_plant/plant_node.py) over the bridge (plantCall.ts). Its reply is that of Trigger: success,
// message: the new epoch.
import { createPlantCall } from '$lib/ros/plantCall';

export { RESULT_SHOWN_MS } from '$lib/ros/plantCall';
export const RESET_SERVICE = '/fcs/plant/reset';
/** A call unanswered this long fails. */
export const RESET_TIMEOUT_MS = 10_000;

const plantCall = createPlantCall(RESET_SERVICE, RESET_TIMEOUT_MS);

export const simReset = {
    subscribe: plantCall.subscribe,
    /** Reset the simulator (ignored while a reset is pending). */
    reset: (): Promise<void> => plantCall.call({}),
};
