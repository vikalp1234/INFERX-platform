import { type MouseEvent, type ReactNode, useEffect, useRef } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { BackendStatus } from "./BackendStatus";
import { DemoBanner } from "./DemoBanner";

const linkClass = ({ isActive }: { isActive: boolean }) =>
  `rounded px-3 py-2 text-sm font-medium ${isActive ? "underline underline-offset-4" : ""}`;

export function AppShell({ children }: { children: ReactNode }) {
  const main = useRef<HTMLElement>(null);
  const { pathname } = useLocation();
  const first = useRef(true);
  // Move focus to the page content after a client-side navigation (not on first load).
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    main.current?.focus();
  }, [pathname]);
  const skip = (event: MouseEvent) => {
    event.preventDefault();
    main.current?.focus();
  };
  return (
    <>
      <a href="#main" onClick={skip} className="absolute left-2 top-2 -translate-y-16 rounded px-3 py-2 focus:translate-y-0" style={{ background: "var(--surface)" }}>
        Skip to main content
      </a>
      <DemoBanner />
      <BackendStatus />
      <header className="flex flex-wrap items-center gap-4 border-b px-4 py-3" style={{ borderColor: "var(--border)" }}>
        <span className="text-lg font-bold">INFERX</span>
        <nav aria-label="Main">
          <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
            <li>
              <NavLink to="/" end className={linkClass}>
                Overview
              </NavLink>
            </li>
            <li>
              <NavLink to="/playground" className={linkClass}>
                Playground
              </NavLink>
            </li>
            <li>
              <NavLink to="/visualizer" className={linkClass}>
                Visualizer
              </NavLink>
            </li>
            <li>
              <NavLink to="/benchmarks" className={linkClass}>
                Benchmarks
              </NavLink>
            </li>
            <li>
              <NavLink to="/evaluation" className={linkClass}>
                Evaluation
              </NavLink>
            </li>
            <li>
              <NavLink to="/observability" className={linkClass}>
                Observability
              </NavLink>
            </li>
            <li>
              <NavLink to="/experiments" className={linkClass}>
                Experiments
              </NavLink>
            </li>
            <li>
              <NavLink to="/registry" className={linkClass}>
                Model registry
              </NavLink>
            </li>
          </ul>
        </nav>
      </header>
      <main id="main" ref={main} tabIndex={-1} className="mx-auto max-w-6xl px-4 py-6">
        {children}
      </main>
    </>
  );
}
