function attachmentName(disposition: string) {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition);
  if (encoded) return decodeURIComponent(encoded[1]);
  return /filename="?([^";]+)/i.exec(disposition)?.[1];
}

export function saveAttachment(blob: Blob, disposition: string, download?: string | boolean) {
  const link = document.createElement('a');
  link.download =
    attachmentName(disposition) || (typeof download === 'string' && download) || 'ALDS.xlsx';
  link.href = URL.createObjectURL(blob);
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
