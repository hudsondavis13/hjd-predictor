import { useEffect, useState } from "react";

export type View = "games" | "props";

function read(): View {
  return window.location.hash === "#props" ? "props" : "games";
}

/** Which section is showing, kept in the URL hash so the back button and shared links work. */
export function useHashView(): View {
  const [view, setView] = useState<View>(read);
  useEffect(() => {
    const onChange = () => {
      setView(read());
      window.scrollTo({ top: 0 });
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return view;
}
