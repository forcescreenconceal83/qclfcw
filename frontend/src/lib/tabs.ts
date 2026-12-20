// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { useCallback } from "react";
import { useSearchParams } from "react-router-dom";

export const TAB_PARAM = "onglet";

/** Onglet actif lu et ecrit dans l'URL (?onglet=) ; un id inconnu retombe sur le defaut. */
export function useTabParam<T extends string>(
  ids: readonly T[],
  fallback: T,
): [T, (id: string) => void] {
  const [params, setParams] = useSearchParams();
  const raw = params.get(TAB_PARAM);
  const value = ids.includes(raw as T) ? (raw as T) : fallback;
  const setValue = useCallback(
    (id: string) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (id === fallback) next.delete(TAB_PARAM);
          else next.set(TAB_PARAM, id);
          return next;
        },
        { replace: true },
      );
    },
    [setParams, fallback],
  );
  return [value, setValue];
}
