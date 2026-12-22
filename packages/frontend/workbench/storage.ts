// Keep existing preferences readable after the first upgrade without touching the old key.
export function storageKey(workspace: string, name: string) {
  return `alds:${workspace}:${name}`;
}

export function adoptLegacyKey(storage: Storage, key: string, legacy: string) {
  if (storage.getItem(key) === null) {
    const previous = storage.getItem(legacy);
    if (previous !== null) storage.setItem(key, previous);
  }
  return key;
}
