// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, render, screen } from "@testing-library/react";
import { PageHeader } from "./page-header";

describe("PageHeader", () => {
  it("affiche le titre et ouvre l'explication de la page", () => {
    render(<PageHeader pageId="dashboard" />);
    expect(screen.getByRole("heading", { name: "Dashboard" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "À quoi sert cette page" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Ce que montre cette page");
  });
});
