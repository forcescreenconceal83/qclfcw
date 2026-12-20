// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { GLOSSARY } from "./glossary";
import { PAGES } from "./pages";

describe("contenu", () => {
  it("chaque terme du glossaire est complet", () => {
    const entries = Object.entries(GLOSSARY);
    expect(entries.length).toBeGreaterThan(50);
    for (const [id, e] of entries) {
      expect(e.id).toBe(id);
      expect(e.label.length).toBeGreaterThan(1);
      expect(e.short.length).toBeGreaterThan(10);
      expect(e.full.length).toBeGreaterThan(40);
      expect(e.full).not.toContain(String.fromCharCode(0x2014));
    }
  });
  it("chaque page a une explication", () => {
    for (const id of [
      "dashboard",
      "positions",
      "candidates",
      "journal",
      "backtests",
      "postmortems",
      "settings",
      "guide",
      "revolutx",
    ]) {
      expect(PAGES[id]?.body.length).toBeGreaterThan(40);
    }
  });
});
