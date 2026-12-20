// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import { createContext, useContext } from "react";

/** Ouverture du dialog wallet Revolut X depuis n'importe quelle page (fourni par AppShell). */
export const WalletDialogContext = createContext<() => void>(() => {});

export function useOpenWallet(): () => void {
  return useContext(WalletDialogContext);
}
