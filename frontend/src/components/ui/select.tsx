// 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
import * as React from "react";
import { cn } from "@/lib/utils";

/** Select natif stylise, coherent avec le reste de l'UI. */
export function Select({ className, ...props }: React.SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn(
        "h-8 rounded-md border border-border bg-card px-2 text-sm text-foreground focus:outline-none focus:ring-1 focus:ring-primary",
        className,
      )}
      {...props}
    />
  );
}
