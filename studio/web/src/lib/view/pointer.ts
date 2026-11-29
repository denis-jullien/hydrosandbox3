// The pointer on the canvas of the view (design 9.5): a click picks, a drag orbits (the orbit
// controls), a hover names the thing under the cursor.
//
// The listeners are on the canvas, not on the window: the panels are elements over the
// canvas, so a pointer event on a panel does not reach the canvas (a pick does not go through a
// panel). Only the primary pointer clicks: a second finger (a pinch) ends the press of the
// first. A press of the main button that moves more than CLICK_PX between down and up is a
// drag, not a click. A hover asks for at most one pick in each animation frame; it draws no
// frame (the name is an element of the page, not of the scene).

/** The largest move of the pointer of a click, CSS pixels. */
export const CLICK_PX = 4;

export type PointerHandlers = {
  /** A click of the main button at (x, y), CSS pixels of the window. */
  click(x: number, y: number): void;
  /** The pointer is at (x, y) with no button pressed (at most one call for each frame). */
  hover(x: number, y: number): void;
  /** No hover: the pointer left the canvas, or a press or the wheel moves the view. */
  leave(): void;
};

/** True when a press that moved at most `moved` CSS pixels is a click. */
export function isClick(moved: number): boolean {
  return moved <= CLICK_PX;
}

export class ViewPointer {
  private press: { id: number; x: number; y: number; moved: number } | null =
    null;
  private frame = 0;
  private at = { x: 0, y: 0 };

  constructor(
    private readonly element: HTMLElement,
    private readonly handlers: PointerHandlers,
  ) {
    element.addEventListener("pointerdown", this.down);
    element.addEventListener("pointermove", this.move);
    element.addEventListener("pointerup", this.up);
    element.addEventListener("pointercancel", this.cancel);
    element.addEventListener("pointerleave", this.leave);
    element.addEventListener("wheel", this.leave, { passive: true });
  }

  dispose(): void {
    const e = this.element;
    e.removeEventListener("pointerdown", this.down);
    e.removeEventListener("pointermove", this.move);
    e.removeEventListener("pointerup", this.up);
    e.removeEventListener("pointercancel", this.cancel);
    e.removeEventListener("pointerleave", this.leave);
    e.removeEventListener("wheel", this.leave);
    cancelAnimationFrame(this.frame);
    this.frame = 0;
  }

  private readonly down = (event: PointerEvent): void => {
    this.stopHover();
    // only the primary pointer clicks; a second finger makes a gesture, not a click
    if (event.button !== 0 || !event.isPrimary) {
      this.press = null;
      return;
    }
    const { pointerId: id, clientX: x, clientY: y } = event;
    this.press = { id, x, y, moved: 0 };
  };

  private readonly move = (event: PointerEvent): void => {
    const press = this.press;
    if (press !== null && press.id === event.pointerId) {
      const moved = Math.hypot(
        event.clientX - press.x,
        event.clientY - press.y,
      );
      press.moved = Math.max(press.moved, moved);
      return;
    }
    if (event.buttons !== 0) return; // a drag of another button: the orbit controls
    this.at = { x: event.clientX, y: event.clientY };
    if (this.frame !== 0) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.handlers.hover(this.at.x, this.at.y);
    });
  };

  private readonly up = (event: PointerEvent): void => {
    const press = this.press;
    if (press === null || press.id !== event.pointerId || event.button !== 0)
      return;
    this.press = null;
    const moved = Math.hypot(event.clientX - press.x, event.clientY - press.y);
    if (isClick(Math.max(press.moved, moved)))
      this.handlers.click(event.clientX, event.clientY);
  };

  private readonly cancel = (): void => {
    this.press = null;
  };

  private readonly leave = (): void => {
    this.stopHover();
  };

  private stopHover(): void {
    cancelAnimationFrame(this.frame);
    this.frame = 0;
    this.handlers.leave();
  }
}
