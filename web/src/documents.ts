export async function readDocuments(files: File[]) {
  if (files.length > 3) throw new Error("Choose up to three documents.");
  return Promise.all(
    files.map((file) => {
      if (!/\.(pdf|docx|txt)$/i.test(file.name))
        throw new Error("Choose PDF, DOCX or TXT documents.");
      if (file.size > 512 * 1024)
        throw new Error("Each document must be 512 KiB or smaller.");
      return new Promise<{ name: string; content: string }>(
        (resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () =>
            reject(new Error("Unable to read the selected document."));
          reader.onload = () =>
            resolve({
              name: file.name,
              content: String(reader.result).split(",")[1],
            });
          reader.readAsDataURL(file);
        },
      );
    }),
  );
}
