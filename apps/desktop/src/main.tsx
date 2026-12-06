import { createRoot } from "react-dom/client";
import { CircleOverlay } from "./Circle";
import { Desk } from "./Desk";
import "./desk.css";

// The circle overlay is a second window over the display. It loads the same page.
const label = (window as { __TAURI_INTERNALS__?: { metadata?: { currentWindow?: { label?: string } } } })
  .__TAURI_INTERNALS__?.metadata?.currentWindow?.label;

createRoot(document.getElementById("root")!).render(label === "circle" ? <CircleOverlay /> : <Desk />);
