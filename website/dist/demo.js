const examples = {
  window: [
    "Why is this calendar event grey?",
    "The event is marked tentative. Open the invitation to accept it.",
    "Press Ctrl + Alt + Space in a Windows app. Review the snapshot beside Pip and send your question. Each snapshot goes with one question.",
  ],
  memory: [
    "Find the little desk lamp I saved.",
    "You saved a clip about a folding lamp for your workbench, with a note about the brass hinge.",
    "Share a link or screenshot to Pip from your phone, or paste it on the desktop. Add why you kept it so you can find the original later.",
  ],
  inbox: [
    "Any application updates?",
    "Your example inbox has an interview invitation from Fern Studio. Open the original to choose a time.",
    "Connect Gmail in the desktop Inbox. Pip summarizes recent email locally and groups application updates by email thread. Pick a local time for your morning briefing.",
  ],
  focus: [
    "Where did I leave off?",
    "Workbench lamp · Measure the hinge before printing the stand.",
    "Save a project and a next step on the Desk tab. Ask where you left off at any time, even with the model offline.",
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
const picture = document.getElementById("character");
const caption = document.getElementById("stage-caption");
let timeout;
pet.addEventListener("click", () => {
  clearTimeout(timeout);
  picture.src = "assets/sprout-wave.webp";
  pet.classList.add("wave");
  caption.textContent = "Sprout waves back.";
  timeout = setTimeout(() => {
    pet.classList.remove("wave");
    picture.src = "assets/sprout-hero.webp";
    caption.textContent = "Click Sprout to say hello.";
  }, 1800);
});
