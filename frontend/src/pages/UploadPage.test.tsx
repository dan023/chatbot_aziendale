import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import { page } from "../test/fixtures";
import { mockApi, renderApp, USER } from "../test/utils";
import { MAX_UPLOAD_MB, UploadPage } from "./UploadPage";

describe("UploadPage (FR-DOC-001, FR-UI-005)", () => {
  it("richiede un file prima di inviare", async () => {
    mockApi({ "GET /api/v1/auth/me": USER, "GET /api/v1/categories": page([]) });
    renderApp(<UploadPage />);
    await userEvent.click(await screen.findByRole("button", { name: "Carica" }));
    expect(screen.getByText("Seleziona un file")).toBeInTheDocument();
  });

  it("blocca subito i file oltre la dimensione massima (NFR-PERF-002)", async () => {
    mockApi({ "GET /api/v1/auth/me": USER, "GET /api/v1/categories": page([]) });
    const { container } = renderApp(<UploadPage />);
    await screen.findByRole("button", { name: "Carica" });
    const big = new File(["x"], "enorme.pdf", { type: "application/pdf" });
    Object.defineProperty(big, "size", { value: (MAX_UPLOAD_MB + 1) * 1024 * 1024 });
    await userEvent.upload(container.querySelector<HTMLInputElement>("input[type=file]")!, big);
    expect(screen.getByText("enorme.pdf")).toBeInTheDocument();
    expect(screen.getByText(/supera la dimensione massima/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Carica" })).toBeDisabled();
  });
});
