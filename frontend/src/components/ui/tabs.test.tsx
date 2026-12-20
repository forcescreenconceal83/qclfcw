// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { Tabs } from "@/components/ui/tabs";
import { useTabParam } from "@/lib/tabs";

const IDS = ["a", "b", "c"] as const;

function Demo() {
  const [tab, setTab] = useTabParam(IDS, "a");
  const location = useLocation();
  return (
    <>
      <Tabs
        label="Demo"
        value={tab}
        onChange={setTab}
        items={[
          { id: "a", label: "Alpha" },
          { id: "b", label: "Beta", count: 3 },
          { id: "c", label: "Gamma" },
        ]}
      >
        <p>contenu {tab}</p>
      </Tabs>
      <output data-testid="search">{location.search}</output>
    </>
  );
}

function renderAt(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <Demo />
    </MemoryRouter>,
  );
}

describe("Tabs", () => {
  it("affiche l'onglet par defaut et ecrit l'onglet choisi dans l'URL", () => {
    renderAt("/page");
    expect(screen.getByRole("tab", { name: "Alpha" })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText("contenu a")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: /Beta/ }));
    expect(screen.getByText("contenu b")).toBeInTheDocument();
    expect(screen.getByTestId("search")).toHaveTextContent("?onglet=b");
    expect(screen.getByRole("tab", { name: /Beta/ })).toHaveTextContent("3");
  });

  it("ouvre l'onglet donne par ?onglet= et ignore un id inconnu", () => {
    renderAt("/page?onglet=c");
    expect(screen.getByText("contenu c")).toBeInTheDocument();
  });

  it("retombe sur l'onglet par defaut pour un id inconnu", () => {
    renderAt("/page?onglet=zzz");
    expect(screen.getByText("contenu a")).toBeInTheDocument();
  });

  it("se pilote au clavier", () => {
    renderAt("/page");
    const list = screen.getByRole("tablist", { name: "Demo" });
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(screen.getByText("contenu b")).toBeInTheDocument();
    fireEvent.keyDown(list, { key: "End" });
    expect(screen.getByText("contenu c")).toBeInTheDocument();
    fireEvent.keyDown(list, { key: "ArrowRight" });
    expect(screen.getByText("contenu a")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Alpha" })).toHaveFocus();
  });
});
