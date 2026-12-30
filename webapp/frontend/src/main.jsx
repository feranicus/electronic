import React from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App.jsx";
import "./styles.css";

// The link in the letter of the deep pass: /app?job=<id>. Kept over the sign-in, the page picks it up.
try {
  const j = new URLSearchParams(window.location.search).get("job") || "";
  if (/^[0-9a-f]{32}$/.test(j)) localStorage.setItem("cg_job", j);
} catch { /* private mode */ }

createRoot(document.getElementById("root")).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>
);

// PWA: register the app-shell service worker. Prod only (a SW in dev caches your own edits and
// makes you chase ghosts). Failure here must never affect the app — it is an enhancement.
if ("serviceWorker" in navigator && import.meta.env.PROD) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").catch(() => { /* not fatal */ });
  });
}
