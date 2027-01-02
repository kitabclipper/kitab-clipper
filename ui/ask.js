// "Are you sure?", for both windows. The built-in confirm() can't be used:
// Tauri's dialog plugin replaces it with one that answers later, so code that
// doesn't wait for it carries on as if the person had said yes.
// Use: if (!(await ask("Remove it?", "Remove"))) return;
function ask(question, yes) {
  const box = document.createElement("dialog");
  box.className = "add-dialog ask-dialog";
  box.setAttribute("aria-labelledby", "ask-text");
  const text = document.createElement("p");
  text.id = "ask-text";
  text.textContent = question;
  const form = document.createElement("form");
  form.method = "dialog";
  form.className = "dialog-actions";
  for (const [label, value, look] of [["Cancel", "", "btn"], [yes, "yes", "btn btn-primary"]]) {
    const button = document.createElement("button");
    button.className = look;
    button.value = value;
    button.textContent = label;
    form.append(button);
  }
  box.append(text, form);
  document.body.append(box);
  box.showModal(); // Cancel comes first, so it has the focus
  return new Promise((done) => {
    box.addEventListener("close", () => {
      box.remove();
      done(box.returnValue === "yes");
    }, { once: true });
  });
}
