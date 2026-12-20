// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import {
  ALL_FIELDS,
  changesToBody,
  draftChanges,
  draftFrom,
  fieldId,
  parseSetting,
  validateDraft,
} from "@/lib/arena-settings";
import { ARENA_SETTINGS_BOUNDS, ARENA_SETTINGS_EMPTY } from "@/test/arena-settings-fixtures";

describe("reglages de l'arene", () => {
  it("couvre exactement les champs bornes par le backend", () => {
    for (const scope of ["judge", "nightly"] as const) {
      const specs = ALL_FIELDS.filter((f) => f.scope === scope).map((f) => f.key);
      expect(new Set(specs)).toEqual(new Set(Object.keys(ARENA_SETTINGS_BOUNDS[scope])));
    }
    expect(new Set(ALL_FIELDS.map(fieldId)).size).toBe(ALL_FIELDS.length);
  });

  it("lit les nombres a la francaise", () => {
    expect(parseSetting("0,15")).toBe(0.15);
    expect(parseSetting(" 1 000 ")).toBe(1000);
    expect(parseSetting("-0.5")).toBe(-0.5);
    expect(parseSetting("")).toBeNull();
    expect(parseSetting("1e3")).toBeNull();
    expect(parseSetting("abc")).toBeNull();
  });

  it("le brouillon initial est valide et sans modification", () => {
    const draft = draftFrom(ARENA_SETTINGS_EMPTY);
    expect(draft["judge.weights.dsr"]).toBe("0,3");
    expect(draft["judge.require_multi_regime"]).toBe(true);
    expect(validateDraft(draft, ARENA_SETTINGS_EMPTY)).toEqual({});
    expect(draftChanges(draft, ARENA_SETTINGS_EMPTY)).toEqual([]);
  });

  it("construit un corps partiel et repere les assouplissements", () => {
    const draft = {
      ...draftFrom(ARENA_SETTINGS_EMPTY),
      "judge.max_pbo": "0,2",
      "judge.weights.loo": "0,1",
      "judge.require_multi_regime": false,
      "nightly.size": "2000",
    };
    const changes = draftChanges(draft, ARENA_SETTINGS_EMPTY);
    expect(changes.map((c) => [fieldId(c.spec), c.loosens])).toEqual([
      ["judge.max_pbo", true],
      ["judge.weights.loo", false],
      ["judge.require_multi_regime", true],
      ["nightly.size", false],
    ]);
    expect(changesToBody(changes, "")).toEqual({
      judge: { max_pbo: 0.2, weights: { loo: 0.1 }, require_multi_regime: false },
      nightly: { size: 2000 },
      note: "",
    });
  });

  it("applique les bornes et les contraintes croisees", () => {
    const draft = {
      ...draftFrom(ARENA_SETTINGS_EMPTY),
      "nightly.hour_utc": "24",
      "nightly.size": "40",
      "judge.loo_sharpe_min": "-3",
    };
    expect(validateDraft(draft, ARENA_SETTINGS_EMPTY)).toEqual({
      "nightly.hour_utc": "Maximum 23.",
      "nightly.size": "Minimum 50.",
      "judge.loo_sharpe_min": "Minimum -2.",
    });
  });
});
