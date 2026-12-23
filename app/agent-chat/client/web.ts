import { Platform } from "react-native";

// This plugin typechecks without the DOM library. Declare only what this module uses.
declare const window: {
  visualViewport?: {
    height: number;
    offsetTop: number;
    addEventListener(type: string, listener: () => void): void;
    removeEventListener(type: string, listener: () => void): void;
  };
};

/**
 * Calls `moved` with where the visible page ends, whenever that changes. In a phone's browser the
 * on-screen keyboard covers the page without resizing it, and only this viewport tells.
 */
export function watchVisibleBottom(moved: (bottom: number) => void): () => void {
  const view = Platform.OS === "web" ? window.visualViewport : undefined;
  if (!view) return () => {};
  const tell = () => moved(view.offsetTop + view.height);
  view.addEventListener("resize", tell);
  view.addEventListener("scroll", tell);
  return () => {
    view.removeEventListener("resize", tell);
    view.removeEventListener("scroll", tell);
  };
}

/** A browser's text box does not grow with its text by itself, as a phone's does. */
export const growWithText: object = Platform.OS === "web" ? { fieldSizing: "content" } : {};
