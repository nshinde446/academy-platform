import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";

const prefetch = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ prefetch, push: vi.fn(), replace: vi.fn() }) }));

import { IntentLink } from "@/components/layout/intent-link";

describe("IntentLink", () => {
  it("does not prefetch on render, prefetches once on hover/focus intent", () => {
    render(
      <IntentLink href="/students" onMouseEnter={() => undefined}>
        Students
      </IntentLink>,
    );
    expect(prefetch).not.toHaveBeenCalled();
    const a = screen.getByRole("link", { name: "Students" });
    expect(a).toHaveAttribute("href", "/students");
    fireEvent.mouseEnter(a);
    fireEvent.focus(a);
    fireEvent.mouseEnter(a);
    expect(prefetch).toHaveBeenCalledTimes(1);
    expect(prefetch).toHaveBeenCalledWith("/students");
  });
});
