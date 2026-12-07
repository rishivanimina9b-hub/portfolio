const form = document.querySelector("#upload-form");
const fileInput = document.querySelector("#pdf-file");
const fileName = document.querySelector("#file-name");
const submitButton = document.querySelector("#submit-button");
const statusMessage = document.querySelector("#status");
const errorMessage = document.querySelector("#error");

fileInput.addEventListener("change", () => {
  fileName.textContent = fileInput.files.length
    ? fileInput.files[0].name
    : "Choose a PDF to get started";
  errorMessage.hidden = true;
  statusMessage.hidden = true;
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMessage.hidden = true;
  statusMessage.hidden = true;

  const file = fileInput.files[0];
  if (!file) {
    showError("Choose a PDF file to continue.");
    return;
  }
  if (file.size > 12 * 1024 * 1024) {
    showError("The PDF must be 12 MB or smaller.");
    return;
  }
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showError("Choose a file with the .pdf extension.");
    return;
  }

  const data = new FormData();
  data.append("pdf", file);
  submitButton.disabled = true;
  submitButton.firstElementChild.textContent = "Checking your document…";
  statusMessage.textContent =
    "Processing locally. The first run may take a little longer while the grammar engine starts.";
  statusMessage.hidden = false;

  try {
    const response = await fetch("/api/correct", {
      method: "POST",
      body: data,
    });

    if (!response.ok) {
      const result = await response.json();
      throw new Error(result.error || "The PDF could not be corrected.");
    }

    const pdfBlob = await response.blob();
    const downloadUrl = URL.createObjectURL(pdfBlob);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = "corrected-document.pdf";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);

    const applied = response.headers.get("X-Corrections-Applied") || "0";
    const skipped = response.headers.get("X-Corrections-Skipped") || "0";
    const pages = response.headers.get("X-Pages-Processed") || "0";
    statusMessage.textContent =
      `Done. Corrected ${applied} issue(s) across ${pages} page(s). ` +
      `${skipped} issue(s) with ambiguous or overlapping suggestions were left unchanged. ` +
      "Your corrected PDF has been downloaded.";
  } catch (error) {
    statusMessage.hidden = true;
    showError(error.message);
  } finally {
    submitButton.disabled = false;
    submitButton.firstElementChild.textContent = "Correct my PDF";
  }
});

function showError(message) {
  errorMessage.textContent = message;
  errorMessage.hidden = false;
}
