"use client";

const CONFETTI = ["#ef4444", "#f59e0b", "#10b981", "#3b82f6", "#8b5cf6", "#ec4899"];

/** Falling confetti for the winner screens; hidden for reduced-motion users. */
export function Confetti() {
  return (
    <div className="pointer-events-none absolute inset-0 overflow-hidden motion-reduce:hidden" aria-hidden>
      <style>{`@keyframes mx-fall{0%{transform:translateY(-20px) rotate(0)}100%{transform:translateY(260px) rotate(540deg);opacity:0}}`}</style>
      {Array.from({ length: 36 }).map((_, i) => (
        <span
          key={i}
          className="absolute top-0 block h-2.5 w-1.5 rounded-sm"
          style={{
            left: `${(i * 37) % 100}%`,
            background: CONFETTI[i % CONFETTI.length],
            animation: `mx-fall ${2.2 + (i % 5) * 0.35}s ease-in ${(i % 9) * 0.25}s infinite`,
          }}
        />
      ))}
    </div>
  );
}
