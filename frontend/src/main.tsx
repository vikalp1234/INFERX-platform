import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./app/App";
import { composeApi } from "./app/composition";
import { loadConfig } from "./infrastructure/config";
import "./index.css";

const root = document.getElementById("root");
if (root === null) throw new Error("missing #root element");
const api = composeApi(loadConfig(import.meta.env));
createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App api={api} />
    </BrowserRouter>
  </StrictMode>,
);
