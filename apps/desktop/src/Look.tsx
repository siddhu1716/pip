import { useCallback, useEffect, useState } from "react";
import sproutWave from "../../../website/dist/assets/sprout-wave.webp";
import sproutIcon from "../../../website/dist/assets/sprout-icon.png";

const looks = { pip: "Pip", sprout: "Sprout", robot: "Robot" } as const;
export type Look = keyof typeof looks;
const key = "pip-look";

function stored(): Look {
  const value = localStorage.getItem(key);
  return value && value in looks ? value as Look : "pip";
}

/** How Pip looks on this computer. The circle overlay follows a choice made in the Desk window. */
export function useLook() {
  const [look, setLook] = useState(stored);
  useEffect(() => {
    const changed = (event: StorageEvent) => { if (event.key === key || event.key === null) setLook(stored()); };
    window.addEventListener("storage", changed);
    return () => window.removeEventListener("storage", changed);
  }, []);
  const choose = useCallback((next: Look) => {
    localStorage.setItem(key, next);
    setLook(next);
  }, []);
  return [look, choose] as const;
}

/** The website's shapes, in its 200 × 200 box. Sprout is the rendered art. */
export function Avatar({ look, size, hero }: { look: Look; size?: number; hero?: boolean }) {
  if (look === "sprout")
    return <img className="avatar" data-look="sprout" src={hero ? sproutWave : sproutIcon} alt="" width={size ?? 350} height={size ?? 350} />;
  return (
    <svg className="avatar" data-look={look} viewBox="0 0 200 200" width={size} height={size} aria-hidden="true" focusable="false">
      {look === "pip" ? <>
        <ellipse className="av-shadow" cx="100" cy="186" rx="50" ry="7" />
        <path className="av-leaf" d="M100 60C92 40 72 30 52 34c6 18 24 28 48 26z" />
        <path className="av-leaf-light" d="M101 60c7-14 23-20 39-16-6 12-20 18-39 16z" />
        <path className="av-body" d="M100 56c46 0 70 38 70 74 0 32-30 50-70 50s-70-18-70-50c0-36 24-74 70-74z" />
        <rect className="av-eye" x="70" y="102" width="20" height="30" rx="10" />
        <rect className="av-eye" x="110" y="102" width="20" height="30" rx="10" />
        <circle className="av-glint" cx="83" cy="111" r="3.4" />
        <circle className="av-glint" cx="123" cy="111" r="3.4" />
        <path className="av-mouth" d="M92 146q8 7 16 0" />
      </> : <>
        <ellipse className="av-shadow" cx="100" cy="188" rx="56" ry="6" />
        <rect className="rb-base" x="48" y="166" width="104" height="18" rx="9" />
        <rect className="rb-neck" x="90" y="146" width="20" height="24" rx="6" />
        <path className="av-leaf" d="M100 44c-6-16-22-24-38-21 5 14 19 22 38 21z" />
        <rect className="rb-head" x="30" y="40" width="140" height="112" rx="38" />
        <rect className="rb-screen" x="42" y="52" width="116" height="88" rx="28" />
        <rect className="rb-eye" x="72" y="80" width="16" height="30" rx="8" />
        <rect className="rb-eye" x="112" y="80" width="16" height="30" rx="8" />
      </>}
    </svg>
  );
}

/** Settings: one of three looks for this computer, as on the website. */
export function LookChoice({ look, choose }: { look: Look; choose: (look: Look) => void }) {
  return (
    <section className="settings-card" aria-labelledby="look-heading">
      <h2 id="look-heading">Choose your Pip</h2>
      <div className="look-picker" role="group" aria-labelledby="look-heading">
        {(Object.keys(looks) as Look[]).map(option =>
          <button key={option} type="button" aria-pressed={look === option} onClick={() => choose(option)}>
            <Avatar look={option} size={32} />{looks[option]}
          </button>)}
      </div>
      <p className="settings-note">Pip looks this way on this computer.</p>
    </section>
  );
}
