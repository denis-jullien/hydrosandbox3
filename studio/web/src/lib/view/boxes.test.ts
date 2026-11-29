import { expect, test } from "vitest";
import { Box3, Group } from "three/webgpu";
import { Link } from "#lib/link/client.ts";
import { Session } from "#lib/link/session.svelte.ts";
import { recorded } from "#lib/testing/record.ts";
import { fakeSockets } from "#lib/testing/socket.ts";
import { boxOfThings } from "./boxes.ts";
import { CraftView } from "./craft.ts";

function drawn() {
  const sockets = fakeSockets();
  const session = new Session();
  session.connect(new Link("ws://127.0.0.1:8791/ws", sockets.make));
  sockets.made[0].open();
  sockets.made[0].play(recorded());
  const view = new CraftView();
  view.sync(session.scene, session.parts, session.references);
  const root = new Group();
  root.rotation.x = Math.PI; // as the stage: body axes shown with z up
  root.add(view.group);
  root.updateMatrixWorld();
  return { session, view, root };
}

test("the box of a part is the box of its loft in view axes", () => {
  const { session, view, root } = drawn();
  const box = boxOfThings(["rudder_port"], view, session.scene, root);
  const loft = new Box3().setFromObject(view.parts.get("rudder_port")!.loft);
  expect(box.equals(loft)).toBe(true);
  // the port rudder is at -y (body): +y in view axes
  expect(box.min.y).toBeGreaterThan(0);
});

test("the box of a frame is its pivot in view axes; the box of a reference is its meshes", () => {
  const { session, view, root } = drawn();
  const rake = session.scene!.frames.find((f) => f.name === "rake_port")!;
  const box = boxOfThings(["frames.rake_port"], view, session.scene, root);
  expect(box.min.x).toBeCloseTo(rake.pivot[0], 6);
  expect(box.min.y).toBeCloseTo(-rake.pivot[1], 6);
  expect(box.min.z).toBeCloseTo(-rake.pivot[2], 6);
  expect(box.max.equals(box.min)).toBe(true); // `fit` gives it its least extent
  const planform = boxOfThings(
    ["references.planform"],
    view,
    session.scene,
    root,
  );
  expect(planform.isEmpty()).toBe(false);
  // a servo has nothing drawn: no box
  expect(boxOfThings(["rake_port"], view, session.scene, root).isEmpty()).toBe(
    true,
  );
});
