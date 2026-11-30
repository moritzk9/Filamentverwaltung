const bookingKind = document.querySelector("#booking-kind");
const massField = document.querySelector("#booking-mass-field");
const massInput = document.querySelector("#booking-mass");

function validateMass() {
  massInput.setCustomValidity("");
  if (massInput.disabled) return;

  const digits = massInput.value.replaceAll(".", "");
  const grams = Number(digits);
  if (massInput.validity.valueMissing) {
    massInput.setCustomValidity("Bitte gib die Gesamtmasse je Rolle inklusive Spule ein.");
  } else if (massInput.validity.patternMismatch || digits.length > 10 || grams < 1 || grams > Number(massInput.dataset.maxGrams)) {
    massInput.setCustomValidity("Bitte gib eine positive ganze Grammzahl ein (maximal 2.147.483.647 g).");
  }
}

function updateMassField() {
  const isReceipt = bookingKind.value === "receipt";
  massField.hidden = !isReceipt;
  massInput.disabled = !isReceipt;
  massInput.required = isReceipt;
  validateMass();
}

bookingKind.addEventListener("change", updateMassField);
massInput.addEventListener("input", validateMass);
updateMassField();
