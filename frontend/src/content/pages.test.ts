// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { PAGES } from "@/content/pages";

describe("explications des pages", () => {
  it("chaque page de l'arene a son entree 'A quoi sert cette page'", () => {
    const ids = [
      "arena",
      "arena-ranking",
      "arena-agent",
      "arena-generations",
      "arena-models",
      "arena-ai-engine",
      "arena-data",
      "arena-settings",
    ];
    for (const id of ids) {
      expect(PAGES[id], id).toBeDefined();
      expect(PAGES[id].id).toBe(id);
      expect(PAGES[id].summary.length).toBeGreaterThan(20);
      expect(PAGES[id].body).toMatch(/## /);
    }
  });

  it("aucun tiret cadratin dans les explications", () => {
    for (const p of Object.values(PAGES)) {
      expect(`${p.title}${p.summary}${p.body}`).not.toContain(String.fromCharCode(0x2014));
    }
  });
});
