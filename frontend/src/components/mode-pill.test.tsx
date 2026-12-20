// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { ModePill } from "./mode-pill";

describe("ModePill", () => {
  it("affiche LIVE en rouge et PAPER en vert", () => {
    render(
      <MemoryRouter>
        <ModePill mode="live" />
        <ModePill mode="paper" />
      </MemoryRouter>,
    );
    const live = screen.getByRole("link", { name: /Mode live/ });
    expect(live).toHaveTextContent("LIVE");
    expect(live.className).toContain("bg-negative");
    const paper = screen.getByRole("link", { name: /Mode paper/ });
    expect(paper).toHaveTextContent("PAPER (dry-run)");
    expect(paper.className).toContain("text-positive");
  });
});
