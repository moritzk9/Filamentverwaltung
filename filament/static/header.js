const header = document.querySelector(".header-bar");
const nav = document.getElementById("primary-nav");
const navToggle = document.getElementById("nav-toggle");
const profileToggle = document.getElementById("profile-toggle");
let disclosure;

function closeDisclosure(restoreFocus = false) {
  if (!disclosure) return;
  const { button, panel } = disclosure;
  disclosure = undefined;
  button.setAttribute("aria-expanded", "false");
  panel.hidden = true;
  if (restoreFocus) button.focus();
}

for (const button of [navToggle, profileToggle].filter(Boolean)) {
  const panel = document.getElementById(button.getAttribute("aria-controls"));
  button.addEventListener("click", () => {
    if (disclosure?.button === button) {
      closeDisclosure();
      return;
    }
    closeDisclosure();
    disclosure = { button, panel };
    button.setAttribute("aria-expanded", "true");
    panel.hidden = false;
    panel.querySelector("a, button").focus();
  });
}

document.addEventListener("keydown", event => {
  if (event.key === "Escape" && disclosure) {
    event.preventDefault();
    closeDisclosure(true);
  }
});

function closeOutside(event) {
  if (disclosure && !disclosure.button.contains(event.target) && !disclosure.panel.contains(event.target)) {
    closeDisclosure();
  }
}

document.addEventListener("click", closeOutside);
document.addEventListener("focusin", closeOutside);

if (nav) {
  const measurement = nav.cloneNode(true);
  measurement.removeAttribute("id");
  const measureBox = document.createElement("div");
  measureBox.className = "nav-measure";
  measureBox.setAttribute("aria-hidden", "true");
  measureBox.inert = true;
  measureBox.append(measurement);
  header.append(measureBox);

  const brand = header.querySelector(".brand");
  const name = brand.querySelector(".brand-name");
  const logo = brand.querySelector(".design-logo");
  const actions = header.querySelector(".header-actions");

  function fitNavigation() {
    const nameWidth = Math.max(name.scrollWidth, name.getBoundingClientRect().width);
    const logoWidth = logo ? logo.getBoundingClientRect().width + parseFloat(getComputedStyle(brand).columnGap) : 0;
    const gap = parseFloat(getComputedStyle(header).columnGap);
    const needed = nameWidth + logoWidth + measurement.getBoundingClientRect().width
      + actions.getBoundingClientRect().width + 2 * gap;
    const compact = needed > header.clientWidth;
    if (compact === header.hasAttribute("data-compact")) return;
    const navHadFocus = nav.contains(document.activeElement);
    const toggleHadFocus = navToggle === document.activeElement;
    if (disclosure?.button === navToggle) closeDisclosure();
    header.toggleAttribute("data-compact", compact);
    nav.hidden = compact;
    if (compact && navHadFocus) navToggle.focus();
    if (!compact && (navHadFocus || toggleHadFocus)) nav.querySelector("a").focus();
  }

  const resize = new ResizeObserver(fitNavigation);
  for (const element of [header, measurement, actions, name, logo].filter(Boolean)) resize.observe(element);
  fitNavigation();
}
