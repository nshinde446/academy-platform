"use client";

import { useCallback } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { presetRange } from "../_components/shared";

/** Analysis period kept in the URL (?from=&to=) so drilling batch -> student
 *  keeps the same window. Default: last 3 months (PRD §3.3). */
export function usePeriod() {
  const params = useSearchParams();
  const router = useRouter();
  const pathname = usePathname();
  const def = presetRange(3);
  const from = params.get("from") || def.from;
  const to = params.get("to") || def.to;

  const setPeriod = useCallback(
    (r: { from: string; to: string }) => {
      const next = new URLSearchParams(params.toString());
      next.set("from", r.from);
      next.set("to", r.to);
      router.replace(`${pathname}?${next.toString()}`, { scroll: false });
    },
    [params, pathname, router],
  );

  const query = `from=${from}&to=${to}`;
  return { from, to, setPeriod, query };
}
