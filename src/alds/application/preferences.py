"""用户偏好用例。"""

from __future__ import annotations

from alds.adapters.persistence.repositories import PreferencesRepository


class PreferencesService:
    def __init__(self, repository: PreferencesRepository) -> None:
        self._repository = repository

    def get_hidden_columns(self) -> list[str]:
        data = self._repository.get()
        raw = data.get("hidden_order_columns")
        if not isinstance(raw, list):
            return []
        return [item for item in raw if isinstance(item, str)]

    def update_hidden_columns(self, columns: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for column in columns:
            value = column.strip()
            if value and value not in seen:
                seen.add(value)
                cleaned.append(value)
        self._repository.save({"hidden_order_columns": cleaned})
        return cleaned
