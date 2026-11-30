const form = document.querySelector("#design-settings");
const panels = document.querySelectorAll("[data-preview]");
const fields = form.elements;
const imageKinds = ["background", "logo_light", "logo_dark"];
const imageUrls = new Map();
const backgroundOptions = form.querySelectorAll('input[name="background_choice"]');
const uploadOption = form.querySelector('input[name="background_choice"][value="upload"]');

function luminance(hex) {
  const rgb = [1, 3, 5].map(start => {
    const c = parseInt(hex.slice(start, start + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return rgb[0] * 0.2126 + rgb[1] * 0.7152 + rgb[2] * 0.0722;
}

function contrast(first, second) {
  const a = luminance(first);
  const b = luminance(second);
  return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05);
}

function previewColors() {
  for (const panel of panels) {
    const mode = panel.dataset.preview;
    const colors = {};
    for (const name of ["page", "surface", "text", "accent"]) {
      colors[name] = fields[mode + "_" + name].value;
      panel.style.setProperty("--preview-" + name, colors[name]);
    }
    panel.style.setProperty("--preview-action-ink", luminance(colors.accent) > 0.179 ? "#000" : "#fff");
    panel.style.setProperty("--preview-font", fields.font.selectedOptions[0].dataset.rule);
    const rootSize = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const sizeRatio = parseFloat(fields.size.selectedOptions[0].dataset.rule) / parseFloat(form.dataset.savedSize);
    panel.style.setProperty("--preview-size", rootSize * sizeRatio + "px");

    const warning = panel.querySelector(".preview-warning");
    const combinations = [
      [colors.text, colors.page, "Text und Seitenhintergrund"],
      [colors.text, colors.surface, "Text und Fläche"],
      [colors.accent, colors.page, "Akzent und Seitenhintergrund"],
      [colors.accent, colors.surface, "Akzent und Fläche"],
    ];
    const low = combinations.filter(([a, b]) => contrast(a, b) < 4.5).map(([, , name]) => name);
    warning.hidden = low.length === 0;
    warning.textContent = low.length ? "Geringer Kontrast: " + low.join(", ") + "." : "";
  }
}

function previewImages() {
  const background = form.querySelector('input[name="background_choice"]:checked');
  for (const kind of imageKinds) {
    const remove = fields.namedItem("remove_" + kind)?.checked;
    for (const image of document.querySelectorAll('[data-preview-image="' + kind + '"]')) {
      let source = remove ? image.dataset.defaultSrc : imageUrls.get(kind) || image.dataset.savedSrc;
      if (kind === "background" && background !== uploadOption) {
        source = background?.dataset.backgroundSrc;
      }
      if (source && image.getAttribute("src") !== source) image.src = source;
      if (!source) image.removeAttribute("src");
      image.hidden = !source;
    }
  }
}

function clearImageUrl(kind) {
  if (imageUrls.has(kind)) URL.revokeObjectURL(imageUrls.get(kind));
  imageUrls.delete(kind);
}

for (const option of backgroundOptions) {
  option.addEventListener("change", () => {
    if (option !== uploadOption) {
      fields.background.value = "";
      clearImageUrl("background");
    }
    previewImages();
  });
}

for (const kind of imageKinds) {
  fields[kind].addEventListener("change", () => {
    clearImageUrl(kind);
    const file = fields[kind].files[0];
    if (file) {
      if (kind === "background") uploadOption.checked = true;
      const remove = fields.namedItem("remove_" + kind);
      if (remove) remove.checked = false;
      if (["image/png", "image/jpeg", "image/webp"].includes(file.type) && file.size <= 5 * 1024 * 1024) {
        imageUrls.set(kind, URL.createObjectURL(file));
      }
    }
    previewImages();
  });
  fields.namedItem("remove_" + kind)?.addEventListener("change", previewImages);
}

form.addEventListener("input", previewColors);
previewColors();
previewImages();
