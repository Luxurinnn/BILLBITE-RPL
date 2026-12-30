(function () {
  const input = document.getElementById("profilePhotoInput");
  const dialog = document.getElementById("profileCropDialog");
  const canvas = document.getElementById("profileCropCanvas");
  const zoomInput = document.getElementById("profileCropZoom");
  const applyButton = document.getElementById("profileCropApply");
  let preview = document.getElementById("profilePhotoPreview");
  const error = document.getElementById("profileCropError");

  if (!input || !dialog || !canvas || !zoomInput || !applyButton || !preview || !error) return;

  const context = canvas.getContext("2d");
  const size = canvas.width;
  let image = null;
  let scale = 1;
  let zoom = 1;
  let offsetX = 0;
  let offsetY = 0;
  let drag = null;
  let acceptedFile = null;

  function draw() {
    if (!image) return;
    const width = image.naturalWidth * scale * zoom;
    const height = image.naturalHeight * scale * zoom;
    offsetX = Math.min(0, Math.max(size - width, offsetX));
    offsetY = Math.min(0, Math.max(size - height, offsetY));
    context.clearRect(0, 0, size, size);
    context.drawImage(image, offsetX, offsetY, width, height);
  }

  function restoreAcceptedFile() {
    const transfer = new DataTransfer();
    if (acceptedFile) transfer.items.add(acceptedFile);
    input.files = transfer.files;
  }

  input.addEventListener("change", () => {
    const file = input.files[0];
    if (!file) return;
    error.hidden = true;
    const objectUrl = URL.createObjectURL(file);
    const selectedImage = new Image();
    selectedImage.onload = () => {
      URL.revokeObjectURL(objectUrl);
      image = selectedImage;
      scale = size / Math.min(image.naturalWidth, image.naturalHeight);
      zoom = 1;
      zoomInput.value = "1";
      const width = image.naturalWidth * scale;
      const height = image.naturalHeight * scale;
      offsetX = (size - width) / 2;
      offsetY = (size - height) / 2;
      draw();
      dialog.showModal();
    };
    selectedImage.onerror = () => {
      URL.revokeObjectURL(objectUrl);
      error.textContent = "Foto tidak dapat dibuka. Silakan pilih file gambar lain.";
      error.hidden = false;
      restoreAcceptedFile();
    };
    selectedImage.src = objectUrl;
  });

  zoomInput.addEventListener("input", () => {
    const centerX = (size / 2 - offsetX) / (scale * zoom);
    const centerY = (size / 2 - offsetY) / (scale * zoom);
    zoom = Number(zoomInput.value);
    offsetX = size / 2 - centerX * scale * zoom;
    offsetY = size / 2 - centerY * scale * zoom;
    draw();
  });

  canvas.addEventListener("pointerdown", (event) => {
    if (!image) return;
    const bounds = canvas.getBoundingClientRect();
    drag = {
      id: event.pointerId,
      x: event.clientX,
      y: event.clientY,
      scaleX: size / bounds.width,
      scaleY: size / bounds.height
    };
    canvas.setPointerCapture(event.pointerId);
  });

  canvas.addEventListener("pointermove", (event) => {
    if (!drag || drag.id !== event.pointerId) return;
    offsetX += (event.clientX - drag.x) * drag.scaleX;
    offsetY += (event.clientY - drag.y) * drag.scaleY;
    drag.x = event.clientX;
    drag.y = event.clientY;
    draw();
  });

  canvas.addEventListener("pointerup", () => { drag = null; });
  canvas.addEventListener("pointercancel", () => { drag = null; });

  applyButton.addEventListener("click", () => {
    canvas.toBlob((blob) => {
      if (!blob) {
        error.textContent = "Foto gagal diproses. Silakan coba pilih foto lain.";
        error.hidden = false;
        return;
      }
      acceptedFile = new File([blob], "profile.png", { type: "image/png" });
      const transfer = new DataTransfer();
      transfer.items.add(acceptedFile);
      input.files = transfer.files;
      const previewUrl = URL.createObjectURL(blob);
      const previewImage = document.createElement("img");
      previewImage.className = "profile-photo";
      previewImage.id = "profilePhotoPreview";
      previewImage.alt = "Pratinjau foto profil";
      previewImage.onload = () => URL.revokeObjectURL(previewUrl);
      previewImage.src = previewUrl;
      preview.replaceWith(previewImage);
      preview = previewImage;
      dialog.close();
    }, "image/png");
  });

  dialog.addEventListener("close", () => {
    if (!acceptedFile || input.files[0] !== acceptedFile) restoreAcceptedFile();
  });

  dialog.querySelector("[data-crop-cancel]").addEventListener("click", () => dialog.close());
})();
