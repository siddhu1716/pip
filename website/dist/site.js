const LATEST = "https://github.com/siddhu1716/pip/releases/latest";
const RELEASES = "https://github.com/siddhu1716/pip/releases";
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;

// The main button fits the visitor's computer. Phones send the page on to a computer instead,
// because Pip Desk is where everything lands.
function computer() {
  const agent = navigator.userAgent;
  if (/Android|iPhone|iPad|iPod/i.test(agent) || (/Macintosh/.test(agent) && navigator.maxTouchPoints > 1)) return "phone";
  if (/Macintosh|Mac OS X/.test(agent)) return "mac";
  return "windows";
}
const note = document.getElementById("get-pip-note");
const kind = computer();
for (const link of document.querySelectorAll("[data-download]")) {
  const label = link.querySelector(".pill-label");
  if (kind === "mac") {
    label.textContent = "Follow the Mac preview";
    link.href = RELEASES;
  } else if (kind === "phone") {
    label.textContent = "Send Pip to your computer";
    link.setAttribute("role", "button");
    link.addEventListener("click", sendToComputer);
  } else {
    link.href = LATEST;
  }
}
// Light or dark: the visitor's choice if they made one, otherwise their system's.
const root = document.documentElement;
const systemDark = matchMedia("(prefers-color-scheme: dark)");
const themeToggle = document.querySelector(".theme-toggle");
function showTheme() {
  const dark = root.dataset.theme ? root.dataset.theme === "dark" : systemDark.matches;
  themeToggle.setAttribute("aria-pressed", String(dark));
  if (root.dataset.theme) {
    const paper = getComputedStyle(root).getPropertyValue("--pip-paper").trim();
    for (const meta of document.querySelectorAll('meta[name="theme-color"]')) meta.content = paper;
  }
}
themeToggle.hidden = false;
themeToggle.addEventListener("click", () => {
  root.dataset.theme = themeToggle.getAttribute("aria-pressed") === "true" ? "light" : "dark";
  try { localStorage.setItem("pip-theme", root.dataset.theme); } catch {}
  showTheme();
});
systemDark.addEventListener("change", showTheme);
showTheme();

if (kind === "mac") note.textContent = "Pip Desk for Mac is in testing. The Windows preview is ready now.";
if (kind === "phone") note.textContent = "Pip Desk runs on your computer. Send yourself the link.";

async function sendToComputer(event) {
  event.preventDefault();
  const url = location.href.split("#")[0];
  try {
    if (navigator.share) {
      await navigator.share({ title: "Pip", text: "Pip for my computer", url });
      note.textContent = "Open the link on your computer to download Pip Desk.";
    } else {
      await navigator.clipboard.writeText(url);
      note.textContent = "Link copied. Open it on your computer to download Pip Desk.";
    }
  } catch (error) {
    if (error && error.name !== "AbortError") note.textContent = "Open this page on your computer to download Pip Desk.";
  }
}

// GitHub expires workflow artifacts. The HTML always links to the build history.
for (const link of document.querySelectorAll("a[data-artifact]")) {
  if (Date.now() < Date.parse(link.dataset.until)) {
    link.href = link.dataset.artifact;
    link.textContent = link.dataset.label;
  }
}

const stage = document.querySelector(".avatar-stage");

// Pip's eyes follow the pointer, and the collage leans with it.
const hero = document.querySelector(".hero");
if (!still && matchMedia("(pointer: fine)").matches) {
  let frame = 0;
  addEventListener("pointermove", (event) => {
    if (frame) return;
    frame = requestAnimationFrame(() => {
      frame = 0;
      const box = stage.getBoundingClientRect();
      const lx = Math.max(-1, Math.min(1, (event.clientX - (box.left + box.width / 2)) / 360));
      const ly = Math.max(-1, Math.min(1, (event.clientY - (box.top + box.height / 2)) / 280));
      stage.style.setProperty("--lx", lx.toFixed(3));
      stage.style.setProperty("--ly", ly.toFixed(3));
      hero.style.setProperty("--px", (-lx).toFixed(3));
      hero.style.setProperty("--py", (-ly).toFixed(3));
    });
  }, { passive: true });
}

// Laptop asleep: what you send waits on the phone, then arrives when the laptop wakes.
const demo = document.getElementById("send-demo");
const toggle = document.getElementById("sleep-toggle");
const status = demo.querySelector(".phone-status");
const receipt = demo.querySelector(".reel .receipt");
const arrival = demo.querySelector(".arrival");
const said = document.getElementById("send-said");
demo.classList.add("asleep");
toggle.hidden = false;
toggle.addEventListener("click", () => {
  const asleep = toggle.getAttribute("aria-pressed") !== "true";
  toggle.setAttribute("aria-pressed", String(asleep));
  demo.classList.toggle("asleep", asleep);
  demo.classList.remove("flying");
  status.textContent = asleep ? "1 waiting · sends when your laptop is awake" : "Connected to your laptop";
  receipt.textContent = asleep ? "Waiting" : "Delivered ✓";
  arrival.hidden = asleep;
  said.textContent = asleep ? "Your laptop is asleep. New saves wait on your phone." : "Your laptop is awake. The reel arrived.";
  if (!asleep && !still) {
    void demo.offsetWidth;
    demo.classList.add("flying");
  }
});

// Demos play when they come into view, and the three moves take turns, as on a phone screen.
const steps = document.querySelector(".steps");
const watch = new IntersectionObserver((entries) => {
  for (const entry of entries) {
    if (entry.target === steps) {
      cycling = entry.isIntersecting;
      continue;
    }
    if (entry.isIntersecting) entry.target.classList.add("play");
  }
}, { threshold: .35 });
for (const visual of document.querySelectorAll(".circle-demo, .find")) if (!still) watch.observe(visual);
let cycling = false;
let paused = false;
if (!still) {
  let current = 0;
  const all = [...steps.querySelectorAll(".step")];
  const show = (index) => {
    current = index;
    steps.dataset.active = String(index + 1);
    all.forEach((step, i) => step.classList.toggle("active", i === index));
  };
  steps.addEventListener("pointerenter", () => { paused = true; });
  steps.addEventListener("pointerleave", () => { paused = false; });
  steps.addEventListener("focusin", (event) => {
    paused = true;
    show(all.indexOf(event.target.closest(".step")));
  });
  steps.addEventListener("focusout", () => { paused = false; });
  for (const step of all) step.addEventListener("pointerenter", () => show(all.indexOf(step)));
  watch.observe(steps);
  setInterval(() => { if (cycling && !paused && !document.hidden) show((current + 1) % all.length); }, 3600);
  show(0);
}

// Wave at Pip.
const wave = document.getElementById("wave");
const waveSaid = document.getElementById("wave-said");
const dock = document.querySelector(".dock-robot");
let waveTimer;
wave.hidden = false;
wave.addEventListener("click", () => {
  clearTimeout(waveTimer);
  dock.classList.add("happy");
  waveSaid.textContent = "Pip waves back.";
  waveTimer = setTimeout(() => {
    dock.classList.remove("happy");
    waveSaid.textContent = "Pip is ready when you are.";
  }, 2200);
});

// Blocks below the fold rise into view. Without JavaScript, or with reduced motion, they are simply shown.
if (!still) {
  const reveal = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.dataset.reveal = "in";
      reveal.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -8% 0px" });
  for (const block of document.querySelectorAll("[data-reveal]")) {
    if (block.getBoundingClientRect().top < innerHeight) continue;
    block.dataset.reveal = "pending";
    reveal.observe(block);
  }
}
