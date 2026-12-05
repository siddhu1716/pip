const paths = {
  Screenshots: "M3 6h18v13H3z M4 17l5-5 4 4 3-3 4 4 M15.5 10h.01",
  "My day": "M4 6h16v14H4z M8 3v5 M16 3v5 M4 10h16 M8 15l2 2 4-4",
  Files: "M3 7V5h7l2 2h9v12H3V7z",
  "Phone inbox": "M7 3h10a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1z M10 17h4",
  "Project work": "M3 7h18v13H3z M8 7V4h8v3 M3 12c5 2 13 2 18 0 M11 12h2v3h-2z",
  "Profile import": "M12 3v11 M8 10l4 4 4-4 M4 15v5h16v-5",
  voice: "M3 11v2 M7 7v10 M12 3v18 M17 7v10 M21 10v4"
} as const;

export function DeskIcon({name}:{name:keyof typeof paths}) {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={paths[name]}/></svg>;
}
