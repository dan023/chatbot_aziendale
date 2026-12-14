import "primereact/resources/themes/lara-light-indigo/theme.css";
import "primereact/resources/primereact.min.css";
import "primeicons/primeicons.css";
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
