const moments = [
  [
    "What am I looking at?",
    "An exploded drawing of a magnetic mount. It shows how the pieces fit together.",
  ],
  [
    "Remember this for Pip’s body design.",
    "Saved the drawing with your note about the magnetic mount.",
  ],
  [
    "What was that mount I liked?",
    "Here’s the magnetic mount drawing you kept for Pip’s body design.",
  ],
];
function show(index) {
  document.querySelector("#you").textContent = moments[index][0];
  document.querySelector("#pip").textContent = moments[index][1];
  for (const button of document.querySelectorAll("[data-step]"))
    button.setAttribute(
      "aria-pressed",
      String(Number(button.dataset.step) === index),
    );
}
for (const button of document.querySelectorAll("[data-step]"))
  button.addEventListener("click", () => show(Number(button.dataset.step)));
show(0);
