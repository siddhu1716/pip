import { useEffect, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { renderSVG } from "uqr";
import { errorMessage } from "./library";

type Phone = { id: string; name: string; paired: number };
type LinkState = { receiving: boolean; address: string; phones: Phone[] };
type Invite = { link: string; expires: number; before: number };

const pairedAt = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
const LIMIT = 3;

function qrImage(link: string) {
  return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(renderSVG(link, { ecc: "M", border: 2 }));
}

export function PhoneLink() {
  const [link, setLink] = useState<LinkState | null>(null);
  const [invite, setInvite] = useState<Invite | null>(null);
  const [removing, setRemoving] = useState("");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [now, setNow] = useState(() => Date.now());

  useEffect(() => {
    invoke<LinkState>("phone_link_state").then(setLink, cause => {
      setLink({ receiving: false, address: "", phones: [] });
      setError(errorMessage(cause, "Couldn’t check the phone connection."));
    });
  }, []);

  // While a code is showing, notice when the phone pairs and when the code expires.
  useEffect(() => {
    if (!invite) return;
    const timer = window.setInterval(async () => {
      setNow(Date.now());
      if (Date.now() >= invite.expires * 1000) {
        setInvite(null);
        setNotice("The pairing code expired. Show a new one when your phone is ready.");
        return;
      }
      try {
        const next = await invoke<LinkState>("phone_link_state");
        setLink(next);
        if (next.phones.length > invite.before) {
          setInvite(null);
          setNotice("Your phone is paired. Share a screenshot or link to Pip from it.");
        }
      } catch { /* The next tick tries again. */ }
    }, 2000);
    return () => window.clearInterval(timer);
  }, [invite]);

  async function run(action: () => Promise<void>, fallback: string) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await action();
    } catch (cause) {
      setError(errorMessage(cause, fallback));
    } finally {
      setBusy(false);
    }
  }

  const receive = (receiving: boolean) => run(async () => {
    setInvite(null);
    setLink(await invoke<LinkState>("set_phone_link", { receiving }));
  }, receiving ? "Couldn’t start receiving from phones." : "Couldn’t stop receiving.");

  const pair = () => run(async () => {
    const next = await invoke<Omit<Invite, "before">>("pair_phone");
    setNow(Date.now());
    setInvite({ ...next, before: link?.phones.length ?? 0 });
  }, "Couldn’t create a pairing code.");

  const remove = (id: string) => run(async () => {
    setRemoving("");
    setLink(await invoke<LinkState>("remove_phone", { id }));
    setNotice("Removed. That phone can no longer send to this laptop.");
  }, "Couldn’t remove that phone.");

  async function copy() {
    if (!invite) return;
    try {
      await navigator.clipboard.writeText(invite.link);
      setNotice("Link copied. Paste it in Pip on your phone.");
    } catch {
      setError("Couldn’t copy the link. Scan the code instead.");
    }
  }

  const seconds = invite ? Math.max(0, Math.ceil(invite.expires - now / 1000)) : 0;
  const full = (link?.phones?.length ?? 0) >= LIMIT;
  return (
    <section className="capture-card phone-link" aria-labelledby="phone-link-title">
      <div className="section-heading"><h2 id="phone-link-title">Send from your phone</h2></div>
      {!link ? <p className="quiet">Checking the phone connection…</p>
        : !link.receiving ? <>
          <p className="quiet">Share a screenshot or link to Pip from your iPhone or Android phone. It comes straight to this laptop over your Wi-Fi, encrypted, without passing through the internet.</p>
          <button type="button" className="choose-button" disabled={busy} onClick={() => receive(true)}>
            {busy ? "Starting…" : "Receive from phones"}
          </button>
        </>
        : <>
          <p className="quiet">Receiving on this network at {link.address}. {link.phones.length} of {LIMIT} phones paired.</p>
          {invite ? (
            <div className="pairing">
              <img src={qrImage(invite.link)} alt="Pairing code for your phone" width={240} height={240} />
              <div>
                <p><strong>Scan this with your phone’s camera.</strong> It opens Pip and pairs with this laptop.</p>
                <p className="quiet">You can also copy the link into Pip on your phone. The code works once and expires in {Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, "0")}.</p>
                <div className="actions">
                  <button type="button" className="choose-button" onClick={copy}>Copy link</button>
                  <button type="button" className="choose-button" onClick={() => setInvite(null)}>Done</button>
                </div>
              </div>
            </div>
          ) : (
            <div className="actions">
              <button type="button" className="choose-button" disabled={busy || full} onClick={pair}>Pair a phone</button>
              <button type="button" className="choose-button" disabled={busy} onClick={() => receive(false)}>Stop receiving</button>
            </div>
          )}
          {full && !invite && <p className="quiet">Remove a phone to pair another.</p>}
          {link.phones.length > 0 && (
            <ul aria-label="Paired phones">
              {link.phones.map(phone => (
                <li key={phone.id}>
                  <span>{phone.name} · paired {pairedAt.format(phone.paired * 1000)}</span>
                  {removing === phone.id ? (
                    <span className="actions">
                      <button type="button" className="choose-button" disabled={busy} onClick={() => remove(phone.id)}>Remove this phone</button>
                      <button type="button" className="choose-button" onClick={() => setRemoving("")}>Keep</button>
                    </span>
                  ) : <button type="button" className="choose-button" disabled={busy} onClick={() => setRemoving(phone.id)}>Remove</button>}
                </li>
              ))}
            </ul>
          )}
        </>}
      <p className="feedback" role="status">{notice}</p>
      {error && <p className="feedback error" role="alert">{error}</p>}
    </section>
  );
}
