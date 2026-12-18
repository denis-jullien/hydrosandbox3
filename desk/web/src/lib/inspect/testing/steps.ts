// A step of a running controller, for the component tests: what `decodeStep` gives, written out.
import type { Step } from '../stepStore';

export const step = (over: Partial<Step> = {}): Step => ({
	epoch: 7,
	step: 240,
	time: 12.5,
	document: '',
	noCommand: '',
	x: [],
	u: [],
	source: 'plan',
	status: 0,
	accepted: true,
	observer: '',
	solveTime: 0.004,
	checks: {},
	command: {},
	solved: {},
	setpoint: {},
	reference: {},
	trim: {},
	disturbance: [0, 0, 0, 0, 0, 0],
	tuning: {},
	parts: {},
	coriolis: [0, 0, 0, 0, 0, 0],
	...over
});
