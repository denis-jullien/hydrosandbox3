// A plain (non-atomic) view of an atomic u32 storage buffer: the same GPU buffer, read and written with
// ordinary loads and stores. For a kernel whose invocations each touch only their own element, run after
// the dispatches that add to the buffer atomically (a later dispatch sees their writes): the spray's
// landings are added atomically, but reading and clearing them atomically on every cell of the 1024²
// trail cost ~0.55 ms of its 0.64 ms step.
/* eslint-disable @typescript-eslint/no-explicit-any */
import { storage } from 'three/tsl';

export const plainU32View = (atomic: any): any => storage(atomic.value, 'uint', atomic.value.count);
