// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, render, screen } from "@testing-library/react";
import { Term, TermIcon } from "./term";

describe("Term", () => {
  it("ouvre le dialogue d'explication au clic", () => {
    render(<Term id="funding">Funding</Term>);
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Explication : Funding rate/ }));
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent("Paiement periodique");
    expect(dialog).toHaveTextContent("Funding");
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
  it("ignore un identifiant inconnu", () => {
    const { container } = render(<TermIcon id="nope" />);
    expect(container).toBeEmptyDOMElement();
  });
});
