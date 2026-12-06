const choices = document.querySelector(".choices");
const buttons = Array.from(choices.querySelectorAll("button[data-example]"));
const examples = Array.from(document.querySelectorAll(".conversation"));

function selectExample(button) {
  const selectedId = button.getAttribute("aria-controls");
  for (const example of examples) example.hidden = example.id !== selectedId;
  for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
}

for (const button of buttons) button.addEventListener("click", () => selectExample(button));
selectExample(buttons[0]);
choices.hidden = false;

const specimen = document.querySelector(".specimen");
const wave = specimen.querySelector(".wave");
const caption = document.getElementById("stage-caption");
let waveTimer;

// GitHub expires workflow artifacts. The HTML always links to the build history.
for (const link of document.querySelectorAll("a[data-artifact]")) {
  if (Date.now() < Date.parse(link.dataset.until)) {
    link.href = link.dataset.artifact;
    link.textContent = link.dataset.label;
    link.hidden = false;
  }
}

wave.hidden = false;
wave.addEventListener("click", () => {
  clearTimeout(waveTimer);
  specimen.classList.add("waving");
  caption.textContent = "Sprout waves back.";
  waveTimer = setTimeout(() => {
    specimen.classList.remove("waving");
    caption.textContent = "Pip’s desktop pet";
  }, 2000);
});

// Blocks below the fold fade in as they scroll into view. Without JavaScript,
// or when reduced motion is preferred, they are simply shown.
if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const reveal = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.dataset.reveal = "in";
      reveal.unobserve(entry.target);
    }
  }, { rootMargin: "0px 0px -10% 0px" });
  for (const block of document.querySelectorAll("[data-reveal]")) {
    if (block.getBoundingClientRect().top < innerHeight) continue;
    block.dataset.reveal = "pending";
    reveal.observe(block);
  }
}
