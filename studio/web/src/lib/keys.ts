// The key map of the page (design 9.4: one file). The table of the actions by name with their
// words, and the table of a key to an action name. The page gives the function of each action;
// a later task lists the same actions in the block Command (one list of all actions, P12).

/** Each action of the page, by its name, with the words that say what it does. */
export const ACTIONS = {
  toggle_panels:
    "Hide all cards, the ribbon and the foot line and show the view alone, or show them again",
  toggle_text:
    "Open the text card at the line of the selected thing, or close it",
} as const;

export type ActionName = keyof typeof ACTIONS;

/** The key of each action (`KeyboardEvent.key`, with no modifier key). The browsers do not
 *  use F8 and F9 with no modifier key (F7 is caret browsing, F5 reload, F11 full screen, F12
 *  the developer tools). */
export const KEY_MAP: Readonly<Record<string, ActionName>> = {
  F8: "toggle_text",
  F9: "toggle_panels",
};

/** The key of the action `action` (for the title of its button), or null. */
export function keyOf(action: ActionName): string | null {
  return Object.entries(KEY_MAP).find(([, a]) => a === action)?.[0] ?? null;
}

type KeyLike = {
  key: string;
  /** True for the repeated keydown of a held key. */
  repeat?: boolean;
  ctrlKey?: boolean;
  altKey?: boolean;
  metaKey?: boolean;
  shiftKey?: boolean;
};

/** The action of a key press, or null. A held key runs its action one time. */
export function actionOfKey(event: KeyLike): ActionName | null {
  if (event.repeat) return null;
  if (event.ctrlKey || event.altKey || event.metaKey || event.shiftKey)
    return null;
  return KEY_MAP[event.key] ?? null;
}

/** A keydown listener that runs the action of the key and stops the default of the browser
 *  for it. */
export function keyHandler(
  run: Record<ActionName, () => void>,
): (event: KeyboardEvent) => void {
  return (event) => {
    const action = actionOfKey(event);
    if (action === null) return;
    event.preventDefault();
    run[action]();
  };
}
