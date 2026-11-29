import { expect, test } from "vitest";
import { CLICK_PX, isClick, ViewPointer } from "./pointer.ts";

test("a press that moves 4 px or less is a click; more is a drag", () => {
  expect(CLICK_PX).toBe(4);
  expect(isClick(0)).toBe(true);
  expect(isClick(4)).toBe(true);
  expect(isClick(4.1)).toBe(false);
});

function pointer(
  type: string,
  x: number,
  y: number,
  buttons = 0,
  pointerId = 1,
  isPrimary = true,
): PointerEvent {
  return new PointerEvent(type, {
    clientX: x,
    clientY: y,
    button: 0,
    buttons,
    pointerId,
    isPrimary,
  });
}

test("the canvas gets the click; a drag that comes back to its start is not a click", () => {
  const element = document.createElement("canvas");
  const clicks: number[][] = [];
  const p = new ViewPointer(element, {
    click: (x, y) => clicks.push([x, y]),
    hover: () => {},
    leave: () => {},
  });
  element.dispatchEvent(pointer("pointerdown", 100, 100, 1));
  element.dispatchEvent(pointer("pointermove", 102, 101, 1));
  element.dispatchEvent(pointer("pointerup", 103, 100));
  expect(clicks).toEqual([[103, 100]]);
  element.dispatchEvent(pointer("pointerdown", 100, 100, 1));
  element.dispatchEvent(pointer("pointermove", 120, 100, 1));
  element.dispatchEvent(pointer("pointerup", 100, 100));
  expect(clicks.length).toBe(1);
  p.dispose();
});

test("a hover asks for one pick in each animation frame, at the last place", async () => {
  const element = document.createElement("canvas");
  const hovers: number[][] = [];
  const p = new ViewPointer(element, {
    click: () => {},
    hover: (x, y) => hovers.push([x, y]),
    leave: () => {},
  });
  for (let x = 0; x < 10; x += 1)
    element.dispatchEvent(pointer("pointermove", x, 5));
  await new Promise((resolve) => requestAnimationFrame(resolve));
  await new Promise((resolve) => setTimeout(resolve, 50));
  expect(hovers).toEqual([[9, 5]]);
  p.dispose();
});

test("only the primary pointer clicks: a second finger that lifts with no move does not select", () => {
  const element = document.createElement("canvas");
  const clicks: number[][] = [];
  const p = new ViewPointer(element, {
    click: (x, y) => clicks.push([x, y]),
    hover: () => {},
    leave: () => {},
  });
  // a pinch: finger 1 down, finger 2 down, finger 2 up with no move
  element.dispatchEvent(pointer("pointerdown", 100, 100, 1, 1, true));
  element.dispatchEvent(pointer("pointerdown", 200, 100, 1, 2, false));
  element.dispatchEvent(pointer("pointerup", 200, 100, 0, 2, false));
  expect(clicks).toEqual([]);
  // a second finger ends the click of the first one: a gesture, not a click
  element.dispatchEvent(pointer("pointerup", 100, 100, 0, 1, true));
  expect(clicks).toEqual([]);
  p.dispose();
});
