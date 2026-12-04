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
