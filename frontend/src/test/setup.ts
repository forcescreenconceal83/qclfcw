// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import "@testing-library/jest-dom/vitest";

// Recharts (ResponsiveContainer) exige ResizeObserver, absent de jsdom.
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver;
}
