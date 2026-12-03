const examples = {
  window: [
    "What does this circled part of the sketch show?",
    "A hinge joins the lamp arm to its base. That joint lets the arm tilt.",
    "Press Ctrl+Shift+F9 and circle a detail. The local model sees only the crop. Cloud requests open a review first.",
  ],
  memory: [
    "Find the folding lamp I saved.",
    "Your workbench note mentions the brass hinge. The saved link opens the original design.",
    "Paste a link into Pip or save a screenshot with a note about why you kept it. Search the library by its contents or your note.",
  ],
  voice: [
    "Where did I leave off?",
    "Desk lamp · Measure the hinge before printing the stand.",
    "Hold Ctrl+Shift+F8 until Listening appears, speak, then release F8. Tap the same shortcut to type. Windows speech is the default, with local English Whisper available in Memory controls.",
  ],
  focus: [
    "Bring back my desk lamp project.",
    "Your checkpoint says the arm is assembled. Next up is measuring the hinge.",
    "Save a project and its next step on the Desk tab. Choose Resume project from Sprout’s menu to return to it after a break.",
  ],
};
for (const button of document.querySelectorAll("[data-example]")) {
  button.addEventListener("click", () => {
    for (const other of document.querySelectorAll("[data-example]"))
      other.setAttribute("aria-pressed", String(other === button));
    const sample = examples[button.dataset.example];
    ["question", "answer", "how"].forEach(
      (id, i) => (document.getElementById(id).textContent = sample[i]),
    );
  });
}
const pet = document.querySelector(".pet");
const caption = document.getElementById("stage-caption");
let timeout;
pet.addEventListener("click", () => {
  clearTimeout(timeout);
  pet.classList.add("wave");
  caption.textContent = "Sprout waves back.";
  timeout = setTimeout(() => {
    pet.classList.remove("wave");
    caption.textContent = "Tap Sprout to say hello.";
  }, 1800);
});
