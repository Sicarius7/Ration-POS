import { useEffect } from "react";

export function useBarcodeScanner(
  onScan: (barcode: string) => void,
  enabled = true,
) {
  useEffect(() => {
    if (!enabled) return;
    let value = "";
    let lastKeyAt = 0;

    const onKeyDown = (event: KeyboardEvent) => {
      const now = performance.now();
      if (event.key === "Enter") {
        if (value.length >= 4 && now - lastKeyAt < 80) {
          event.preventDefault();
          onScan(value);
        }
        value = "";
        return;
      }
      if (event.key.length !== 1 || event.ctrlKey || event.altKey || event.metaKey) {
        value = "";
        return;
      }
      if (now - lastKeyAt > 80) value = "";
      value += event.key;
      lastKeyAt = now;
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [enabled, onScan]);
}
