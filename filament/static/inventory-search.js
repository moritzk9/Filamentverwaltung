const searchField = document.getElementById("inventory-search");
const clearSearch = searchField.form.querySelector(".search-clear");

function updateClearButton() {
  clearSearch.hidden = searchField.value.length === 0;
  searchField.classList.toggle("clearable", !clearSearch.hidden);
}

searchField.addEventListener("input", updateClearButton);
updateClearButton();
