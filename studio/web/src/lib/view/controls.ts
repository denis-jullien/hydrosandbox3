// The orbit, the pan and the zoom of the view with the mouse: the OrbitControls of the examples
// of three.js on the camera of the stage. The orbit centre is the target of the view state.
//
// The controls move the camera of three.js; after each move we read the camera back into a
// view state and give it to the stage (`setView` draws one frame). No damping and no loop:
// a frame is drawn only for a move. The cameras are in the world of the stage (z up), not in
// its turned root, so `camera.up = (0, 0, 1)` keeps z up while the person turns the view.
//
// The zoom of the orthographic camera changes `camera.zoom`; we put it into `orthoHeight`
// (orthoHeight / zoom) and set the zoom back to 1, so the view state holds all of the view.
//
// A `change` of OrbitControls comes only from the person (we never call `update`), so it
// calls `onperson`. A `setView` of the code goes through `follow`, which calls nothing.
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { Vec3 } from "./camera.ts";
import type { Stage } from "./stage.ts";

export class Controls {
  private readonly orbit: OrbitControls;
  private readonly stage: Stage;
  private readonly unwatch: () => void;
  private readonly onperson: () => void;

  /** `element`: the element that gets the pointer events (the canvas of the stage);
   *  `onperson`: called after each move of the camera by the person. */
  constructor(stage: Stage, element: HTMLElement, onperson: () => void) {
    this.stage = stage;
    this.onperson = onperson;
    this.orbit = new OrbitControls(stage.camera, element);
    this.orbit.enableDamping = false;
    this.orbit.target.set(...stage.view.target);
    this.orbit.addEventListener("change", this.moved);
    this.unwatch = stage.watchView(() => this.follow());
  }

  dispose(): void {
    this.unwatch();
    this.orbit.removeEventListener("change", this.moved);
    this.orbit.dispose();
  }

  /** A move of the controls: the camera into the view state of the stage. */
  private readonly moved = (): void => {
    const camera = this.orbit.object as typeof this.stage.camera;
    const view = this.stage.view;
    const position: Vec3 = [
      camera.position.x,
      camera.position.y,
      camera.position.z,
    ];
    const target: Vec3 = [
      this.orbit.target.x,
      this.orbit.target.y,
      this.orbit.target.z,
    ];
    const orthoHeight = view.ortho
      ? view.orthoHeight / camera.zoom
      : view.orthoHeight;
    this.stage.setView({ ...view, position, target, orthoHeight });
    this.onperson();
  };

  /** A new view state (a button, a fit, a switch of the camera): the controls follow it. */
  private follow(): void {
    this.orbit.object = this.stage.camera;
    this.orbit.target.set(...this.stage.view.target);
  }
}
