const form = document.querySelector("#variant-form");

form.elements.barcode.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.isComposing) {
    event.preventDefault();
    form.elements.material.focus();
  }
});
