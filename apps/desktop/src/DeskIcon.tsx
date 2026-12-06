const paths = {
  Home: "M3 11l9-7 9 7 M5 10v10h14V10 M10 20v-6h4v6",
  "My day": "M4 6h16v14H4z M8 3v5 M16 3v5 M4 10h16 M8 15l2 2 4-4",
  Files: "M3 7V5h7l2 2h9v12H3V7z",
  Phone: "M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z M10 17h4",
  Focus: "M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16z M12 9v4l2.5 2 M9 2h6",
  Settings: "M4 6h10 M18 6h2 M4 12h4 M12 12h8 M4 18h12 M18 18h2 M14 4v4 M8 10v4 M16 16v4",
  voice: "M3 11v2 M7 7v10 M12 3v18 M17 7v10 M21 10v4"
} as const;

export function DeskIcon({name}:{name:keyof typeof paths}) {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={paths[name]}/></svg>;
}
