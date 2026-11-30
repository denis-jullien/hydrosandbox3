// The key map of the page (design 9.4: one file). The table of the actions by name with their
// words, and the table of a key to an action name. The page gives the function of each action;
// Quick find lists the rows of the tree and the tools of the ribbon (panels/find.ts).

/** Each action of the page, by its name, with the words that say what it does. */
export const ACTIONS = {
  toggle_panels:
    "Hide all cards, the ribbon and the foot line and show the view alone, or show them again",
  toggle_text:
    "Open the text card at the line of the selected thing, or close it",
  quick_find: "Find a row of the tree or a tool by its name",
} as const;

export type ActionName = keyof typeof ACTIONS;

/** The prefix of a key with the Ctrl key held. */
const CTRL = "Ctrl+";

/** The key of each action: `KeyboardEvent.key` with no modifier key, or `Ctrl+` and the key in
 *  lower case. The browsers do not use F8 and F9 with no modifier key (F7 is caret browsing,
 *  F5 reload, F11 full screen, F12 the developer tools). Ctrl+K is the search bar of the
 *  browser: the handler stops it. */
export const KEY_MAP: Readonly<Record<string, ActionName>> = {
  F8: "toggle_text",
  F9: "toggle_panels",
  "Ctrl+k": "quick_find",
};

/** The key of the action `action` in the words of a title (`F8`, `Ctrl K`), or null. */
export function keyOf(action: ActionName): string | null {
  const key = Object.entries(KEY_MAP).find(([, a]) => a === action)?.[0];
  if (key === undefined) return null;
  return key.startsWith(CTRL)
    ? `Ctrl ${key.slice(CTRL.length).toUpperCase()}`
    : key;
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

/** The action of a key press, or null. A held key runs its action one time. A key with Ctrl
 *  and no other modifier key has the name `Ctrl+<key in lower case>` (Caps Lock gives `K`). */
export function actionOfKey(event: KeyLike): ActionName | null {
  if (event.repeat) return null;
  if (event.altKey || event.metaKey || event.shiftKey) return null;
  const name = event.ctrlKey ? CTRL + event.key.toLowerCase() : event.key;
  return KEY_MAP[name] ?? null;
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
