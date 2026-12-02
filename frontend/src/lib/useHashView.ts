import { useEffect, useState } from "react";

export type Route =
  | { name: "slate" }
  | { name: "game"; id: string }
  | { name: "model" }
  | { name: "props" }
  | { name: "lookup" }
  | { name: "edges" };

function read(): Route {
  const hash = window.location.hash.replace(/^#\/?/, "");
  if (hash.startsWith("game/")) return { name: "game", id: decodeURIComponent(hash.slice(5)) };
  if (hash === "props") return { name: "props" };
  if (hash === "lookup") return { name: "lookup" };
  if (hash === "edges") return { name: "edges" };
  if (hash === "model" || hash === "games") return { name: "model" };
  return { name: "slate" };
}

const key = (r: Route) => (r.name === "game" ? `game/${r.id}` : r.name);

/** Which screen is showing, kept in the URL hash so the back button and shared links work. */
export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(read);
  useEffect(() => {
    const onChange = () => {
      setRoute((prev) => {
        const next = read();
        return key(prev) === key(next) ? prev : next;
      });
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
