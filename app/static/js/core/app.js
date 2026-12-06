/* Controller glue: delegated actions, render and refresh hooks. Views import this module;
   main.js provides the implementations, so views never import each other. */

const handlers = new Map();
const hooks = { render: () => {}, refresh: async () => {}, chrome: () => {} };

/** Register delegated handlers for elements with data-action="<name>". */
export function on(actions) {
  for (const [name, handler] of Object.entries(actions)) handlers.set(name, handler);
}

export function handlerFor(name) {
  return handlers.get(name);
}

export function setHooks(next) {
  Object.assign(hooks, next);
}

export const rerender = (options) => hooks.render(options);
export const refresh = (options) => hooks.refresh(options);
export const renderChrome = () => hooks.chrome();

export function go(hash) {
  if (location.hash === hash) hooks.render({ force: true });
  else location.hash = hash;
}

/** Run an async action with a busy state on its trigger button. */
export async function busy(button, task) {
  if (button?.dataset.busy === "true") return undefined;
  if (button) {
    button.dataset.busy = "true";
    button.setAttribute("aria-busy", "true");
  }
  try {
    return await task();
  } finally {
    if (button && document.contains(button)) {
      delete button.dataset.busy;
      button.removeAttribute("aria-busy");
    }
  }
}
