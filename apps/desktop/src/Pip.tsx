/** Pip, drawn with the website's shapes in its 200 × 200 box. */
export function Pip({ size }: { size?: number }) {
  return (
    <svg className="avatar" viewBox="0 0 200 200" width={size} height={size} aria-hidden="true" focusable="false">
      <ellipse className="av-shadow" cx="100" cy="186" rx="50" ry="7" />
      <path className="av-leaf" d="M100 60C92 40 72 30 52 34c6 18 24 28 48 26z" />
      <path className="av-leaf-light" d="M101 60c7-14 23-20 39-16-6 12-20 18-39 16z" />
      <path className="av-body" d="M100 56c46 0 70 38 70 74 0 32-30 50-70 50s-70-18-70-50c0-36 24-74 70-74z" />
      <rect className="av-eye" x="70" y="102" width="20" height="30" rx="10" />
      <rect className="av-eye" x="110" y="102" width="20" height="30" rx="10" />
      <circle className="av-glint" cx="83" cy="111" r="3.4" />
      <circle className="av-glint" cx="123" cy="111" r="3.4" />
      <path className="av-mouth" d="M92 146q8 7 16 0" />
    </svg>
  );
}
