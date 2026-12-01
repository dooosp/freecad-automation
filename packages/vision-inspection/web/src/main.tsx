import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { App } from "./App";
import { StudioEntry } from "./StudioEntry";
import { inStudio } from "./studio";
import "./styles.css";

const root = document.getElementById("root");

if (!root) throw new Error("Missing #root mount node");

createRoot(root).render(
  <StrictMode>
    {inStudio ? <StudioEntry /> : <App />}
  </StrictMode>,
);

