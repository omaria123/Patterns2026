from Src.Core.abstract_class import abstract_reference
from Src.Core.abstract_observer import abstract_observer
from Src.Core.event_type import event_type
from Src.Core.exception import arguments_exception
from Src.Dtos.log_type_enum import log_type_enum
from Src.Logics.observe_service import observe_service
from Src.Logics.storage_manager import storage_manager
from Src.Models.log_model import log_model
from Src.Models.nomenclature_model import nomenclature_model


class recipe_cleanup_observer(abstract_observer):
    """Наблюдатель для очистки состава рецептов при удалении номенклатуры."""

    def __init__(self, storage: storage_manager | None = None) -> None:
        """Инициализация наблюдателя со ссылкой на хранилище данных."""
        if storage is not None and not isinstance(storage, storage_manager):
            raise arguments_exception("Хранилище должно быть объектом storage_manager", "storage")
        self._storage = storage

    @property
    def storage(self) -> storage_manager:
        """Возвращает текущее хранилище данных."""
        return self._storage if self._storage is not None else storage_manager()

    def handler(self, event: event_type, params: abstract_reference | None = None) -> None:
        """При удалении номенклатуры удаляет ее из состава всех рецептов и логирует операцию."""
        if not isinstance(event, event_type):
            raise arguments_exception("Тип события должен быть элементом event_type", "event")

        if event != event_type.ENTITY_DELETED:
            return

        if not isinstance(params, nomenclature_model):
            return

        current_storage = self.storage
        for recipe in current_storage.recipes.values():
            rows_to_remove = [
                row for row in recipe.rows
                if row.nomenclature is not None and row.nomenclature.id == params.id
            ]
            if not rows_to_remove:
                continue

            for row in rows_to_remove:
                recipe.delete_row(row)

            observe_service.create(
                event_type.RECIPE_CLEANUP,
                log_model.create(
                    subsystem="Recipe",
                    log_type=log_type_enum.INFO,
                    message=f"Из рецепта '{recipe.name}' удалена номенклатура '{params.name}' ({params.id})",
                    event=event_type.RECIPE_CLEANUP
                )
            )

    def __eq__(self, other: object) -> bool:
        """Сравнивает наблюдателей, чтобы не добавлять дубликаты в observe_service."""
        return isinstance(other, recipe_cleanup_observer)