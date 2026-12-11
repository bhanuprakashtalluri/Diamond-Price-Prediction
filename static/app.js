const uploadForm = document.getElementById("upload-form");

if (uploadForm) {
  const zone = document.getElementById("drop-zone");
  const input = document.getElementById("csv_file");
  const fileName = document.getElementById("file-name");
  const button = document.getElementById("upload-button");
  const status = document.getElementById("upload-status");

  input.addEventListener("change", () => {
    fileName.textContent = input.files.length ? input.files[0].name : "Choose one CSV file.";
  });

  zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    zone.classList.add("dragging");
  });
  zone.addEventListener("dragleave", () => zone.classList.remove("dragging"));
  zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("dragging");
    const files = event.dataTransfer.files;
    if (files.length !== 1 || !files[0].name.toLowerCase().endsWith(".csv")) {
      input.value = "";
      fileName.textContent = "Drop exactly one .csv file.";
      return;
    }

    input.files = files;
    input.dispatchEvent(new Event("change"));
  });
  uploadForm.addEventListener("submit", (event) => {
    const mode = uploadForm.querySelector('input[name="mode"]:checked');
    if (mode && mode.value === "replace" &&
        !window.confirm("Replace all current training data? Existing prediction histories will remain.")) {
      event.preventDefault();
      return;
    }
    button.disabled = true;
    button.textContent = "Training model...";
    status.textContent = "Please wait. Large datasets can take a few minutes. Do not resubmit this form.";
  });
}

const dashboardFilterButton = document.getElementById("apply-dashboard-filters");
if (dashboardFilterButton) {
  dashboardFilterButton.addEventListener("click", () => applyFilters());
}

const analyticsFilterButton = document.getElementById("apply-date-filter");
if (analyticsFilterButton) {
  analyticsFilterButton.addEventListener("click", () => applyDateFilter());
}
