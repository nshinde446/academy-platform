"use client";

import { type ComponentProps, useRef } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

/**
 * A `<Link>` that prefetches only on intent (hover, focus, touch), never on
 * viewport entry.
 *
 * Navigation lists such as the sidebar render dozens of links. With the default
 * viewport prefetch, every hard page load fired ~60 RSC requests that saturated
 * the Next server and delayed the page's own data calls and JS chunks by
 * ~0.7–1.4 s. Prefetching the one link the user is about to click keeps
 * navigation fast without the storm.
 */
export function IntentLink({ href, onMouseEnter, onFocus, onTouchStart, ...rest }: ComponentProps<typeof Link>) {
  const router = useRouter();
  const done = useRef(false);
  const target = typeof href === "string" ? href : (href.pathname ?? "");
  const warm = () => {
    if (done.current || !target) return;
    done.current = true;
    router.prefetch(target);
  };
  return (
    <Link
      href={href}
      prefetch={false}
      onMouseEnter={(e) => {
        warm();
        onMouseEnter?.(e);
      }}
      onFocus={(e) => {
        warm();
        onFocus?.(e);
      }}
      onTouchStart={(e) => {
        warm();
        onTouchStart?.(e);
      }}
      {...rest}
    />
  );
}
