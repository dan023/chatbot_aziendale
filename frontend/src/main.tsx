import "primereact/resources/themes/lara-light-indigo/theme.css";
import "primereact/resources/primereact.min.css";
import "primeicons/primeicons.css";
// Font ospitati con l'app, non da servizi esterni
import "@fontsource-variable/geist";
import "@fontsource-variable/geist-mono";
import "./styles.css";

import { PrimeReactProvider } from "primereact/api";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";

import { App } from "./App";
import { setupPrimeLocale } from "./i18n/primereact";

setupPrimeLocale();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <PrimeReactProvider value={{ locale: "it", ripple: true }}>
      <App />
    </PrimeReactProvider>
  </StrictMode>,
);
