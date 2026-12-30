import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { App } from "./app/App";
import { composeApi } from "./app/composition";
import { createAccessKeyStore } from "./application/access-key";
import { loadConfig } from "./infrastructure/config";
import "./index.css";

const root = document.getElementById("root");
if (root === null) throw new Error("missing #root element");
const accessKey = createAccessKeyStore();
const api = composeApi(loadConfig(import.meta.env), accessKey);
createRoot(root).render(
  <StrictMode>
    <BrowserRouter>
      <App api={api} accessKey={accessKey} />
    </BrowserRouter>
  </StrictMode>,
);
