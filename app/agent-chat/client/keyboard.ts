import { type RefObject, useEffect, useState } from "react";
import { Keyboard, type KeyboardEvent, Platform, type View } from "react-native";
import { watchVisibleBottom } from "./web";

/**
 * How much of a view the on-screen keyboard covers. Paseo keeps a plugin's screen clear of the
 * header and the home bar, but not of the keyboard, and does not say where the screen sits. So
 * compare the two on the glass, which also leaves out the home bar the keyboard hides.
 *
 * Use it as padding inside that view, so that the view itself does not move.
 */
export function useKeyboardOverlap(view: RefObject<View | null>): number {
  const [overlap, setOverlap] = useState(0);
  useEffect(() => {
    let latest = 0;
    const measure = (keyboardTop: number, event?: KeyboardEvent) => {
      const turn = ++latest;
      view.current?.measureInWindow((_x, y, _width, height) => {
        if (turn !== latest) return; // the keyboard has moved again since
        if (event) Keyboard.scheduleLayoutAnimation(event);
        // A hidden screen measures 0.
        setOverlap(height ? Math.max(0, Math.round(y + height - keyboardTop)) : 0);
      });
    };
    const gone = (event: KeyboardEvent) => {
      latest++;
      Keyboard.scheduleLayoutAnimation(event);
      setOverlap(0);
    };
    const moved = (event: KeyboardEvent) => measure(event.endCoordinates.screenY, event);
    const listeners =
      Platform.OS === "ios"
        ? [
            // Also when the keyboard changes height, or an iPad's is undocked.
            Keyboard.addListener("keyboardWillChangeFrame", moved),
            Keyboard.addListener("keyboardWillHide", gone),
          ]
        : [
            Keyboard.addListener("keyboardDidShow", moved),
            Keyboard.addListener("keyboardDidHide", gone),
          ];
    const stop = watchVisibleBottom(measure);
    return () => {
      latest++;
      for (const listener of listeners) listener.remove();
      stop();
    };
  }, [view]);
  return overlap;
}
