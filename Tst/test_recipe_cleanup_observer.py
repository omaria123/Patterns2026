import pytest

from main import app, init_app
from Src.Core.abstract_observer import abstract_observer
from Src.Core.event_type import event_type
from Src.Core.exception import arguments_exception
from Src.Dtos.log_type_enum import log_type_enum
from Src.Logics.file_logger_observer import file_logger_observer
from Src.Logics.observe_service import observe_service
from Src.Logics.recipe_cleanup_observer import recipe_cleanup_observer
from Src.Logics.settings_manager import settings_manager
from Src.Logics.storage_manager import storage_manager
from Src.Models.log_model import log_model
from Src.Models.recipe_model import recipe_model
from Src.Models.recipe_row_model import recipe_row_model
from Src.Models.warehouse_model import warehouse_model


class capturing_observer(abstract_observer):
    """Тестовый наблюдатель для перехвата событий."""

    def __init__(self) -> None:
        self.events = []

    def handler(self, event: event_type, params=None) -> None:
        self.events.append((event, params))


@pytest.fixture
def unit_env(tmp_path):
    """Подготавливает хранилище и наблюдателей для тестов."""
    saved_handlers = observe_service.handlers()
    observe_service.clear()
    storage_manager.clear()

    storage = storage_manager()
    storage.load()

    log_file = tmp_path / "unit_cleanup.log"
    cap_obs = capturing_observer()
    observe_service.add(cap_obs)
    observe_service.add(file_logger_observer(str(log_file)))
    observe_service.add(recipe_cleanup_observer(storage))

    yield storage, cap_obs, log_file

    observe_service.clear()
    storage_manager.clear()
    for h in saved_handlers:
        observe_service.add(h)


@pytest.fixture
def api_env(tmp_path):
    """Подготавливает приложение для теста с временным лог-файлом."""
    saved_handlers = observe_service.handlers()
    observe_service.clear()
    storage_manager.clear()

    sm = settings_manager()
    sm.load()
    init_app()

    observe_service.delete(file_logger_observer("logs.log"))
    log_file = tmp_path / "api_cleanup.log"
    cap_obs = capturing_observer()
    observe_service.add(cap_obs)
    observe_service.add(file_logger_observer(str(log_file)))

    yield cap_obs, log_file

    observe_service.clear()
    storage_manager.clear()
    for h in saved_handlers:
        observe_service.add(h)


def test_success_recipe_cleanup_observer_removes_nomenclature_and_logs(unit_env):
    """Проверка очистки состава рецепта и логирования при удалении номенклатуры."""
    # Arrange
    storage, cap_obs, log_file = unit_env
    basil = next(n for n in storage.nomenclature.values() if n.name == "Базилик свежий")
    recipe = next(iter(storage.recipes.values()))
    assert len(recipe.rows) == 8

    # Act
    observe_service.create(event_type.ENTITY_DELETED, basil)

    # Assert: базилик удален из рецепта, веса пересчитались 
    assert len(recipe.rows) == 7
    assert all(row.nomenclature != basil for row in recipe.rows)
    assert recipe.brutto_weight == 386.5
    assert recipe.netto_weight == 376.5

    cleanup_logs = [
        p for ev, p in cap_obs.events
        if ev == event_type.RECIPE_CLEANUP and isinstance(p, log_model)
    ]
    assert len(cleanup_logs) == 1
    assert cleanup_logs[0].log_type == log_type_enum.INFO
    assert "Базилик свежий" in cleanup_logs[0].message

    content = log_file.read_text(encoding="utf-8")
    assert "recipe_cleanup" in content
    assert "Базилик свежий" in content


def test_success_recipe_cleanup_observer_multiple_recipes_and_ignores_other_entities(unit_env):
    """Проверка очистки нескольких рецептов и игнорирования других событий или сущностей."""
    # Arrange
    storage, cap_obs, _ = unit_env
    basil = next(n for n in storage.nomenclature.values() if n.name == "Базилик свежий")
    pizza = next(n for n in storage.nomenclature.values() if n.name == "Пицца Маргарита")
    wh = next(iter(storage.warehouses.values()))

    second_recipe = recipe_model.create(
        name="Дополнительный рецепт",
        target_item=pizza,
        rows=[recipe_row_model.create(basil, brutto=10.0, netto=8.0)]
    )
    storage.add(second_recipe)

    # Act 1: событие удаления склада не должно менять рецепты
    observe_service.create(event_type.ENTITY_DELETED, wh)
    assert len(second_recipe.rows) == 1

    # Act 2: событие удаления номенклатуры очищает оба рецепта
    observe_service.create(event_type.ENTITY_DELETED, basil)

    # Assert
    assert len(second_recipe.rows) == 0
    cleanup_events = [ev for ev, _ in cap_obs.events if ev == event_type.RECIPE_CLEANUP]
    assert len(cleanup_events) == 2


def test_throw_exception_recipe_cleanup_observer_invalid_arguments():
    """Проверка валидации аргументов конструктора и обработчика наблюдателя."""
    # Act & Assert
    with pytest.raises(arguments_exception):
        recipe_cleanup_observer("не_хранилище")

    obs = recipe_cleanup_observer()
    with pytest.raises(arguments_exception):
        obs.handler("не_событие")


def test_success_api_delete_nomenclature_cleans_recipe_and_logs(api_env):
    """Удаление ингредиента через API очищает рецепт и пишет лог."""
    # Arrange
    cap_obs, log_file = api_env
    storage = storage_manager()
    basil = next(n for n in storage.nomenclature.values() if n.name == "Базилик свежий")
    flour = next(n for n in storage.nomenclature.values() if n.name == "Мука пшеничная")
    recipe = next(iter(storage.recipes.values()))

    with app.test_client() as client:
        # Act 1: проверяем состав рецепта до удаления
        before_resp = client.post("/api/filter/recipes", json={})
        assert before_resp.status_code == 200
        assert len(before_resp.json()[0]["rows"]) == 8

        # Act 2: удаляем базилик 
        del_resp = client.delete(f"/api/entity/nomenclature/{basil.id}")
        assert del_resp.status_code == 200

        # Act 3: повторно получаем список с рецептом
        after_resp = client.post("/api/filter/recipes", json={})
        assert after_resp.status_code == 200
        updated_recipe = after_resp.json()[0]
        assert len(updated_recipe["rows"]) == 7
        assert updated_recipe["brutto_weight"] == 386.5
        assert updated_recipe["netto_weight"] == 376.5

        # Act 4: мука используется в складских транзакциях, ее удаление заблокировано
        blocked_resp = client.delete(f"/api/entity/nomenclature/{flour.id}")
        assert blocked_resp.status_code == 400
        assert len(recipe.rows) == 7

    # Assert: в логах есть очистка рецепта
    assert any(ev == event_type.RECIPE_CLEANUP for ev, _ in cap_obs.events)
    assert "recipe_cleanup" in log_file.read_text(encoding="utf-8")