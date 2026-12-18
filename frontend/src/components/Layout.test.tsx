import { screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { mockApi, renderApp, USER } from "../test/utils";
import { Layout } from "./Layout";

it("il menu parte dalla chat, poi categorie e documenti", async () => {
  mockApi({ "GET /api/v1/auth/me": USER });
  renderApp(<Layout />);
  const nav = await screen.findByRole("navigation", { name: "Menu" });
  expect(within(nav).getAllByRole("link").map((a) => a.textContent)).toEqual([
    "Chat",
    "Categorie",
    "Documenti",
    "Carica",
  ]);
});
