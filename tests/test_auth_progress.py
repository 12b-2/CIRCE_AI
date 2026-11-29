from __future__ import annotations

import pytest

import circe_app.auth.database as database
from circe_app.auth.auth_service import AuthError, AuthService
from circe_app.auth.progress_store import ProgressStore
from circe_app.orchestrator import CIRCEOrchestrator


@pytest.fixture(autouse=True)
def isolated_db(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "circe_test.db")


def test_register_and_login_success() -> None:
    auth = AuthService()
    registered = auth.register("carla", "clave123")
    logged_in = auth.login("carla", "clave123")
    assert registered.id == logged_in.id
    assert logged_in.username == "carla"


def test_register_duplicate_username_rejected() -> None:
    auth = AuthService()
    auth.register("duplicado", "clave123")
    with pytest.raises(AuthError):
        auth.register("duplicado", "otraclave")


def test_login_wrong_password_rejected() -> None:
    auth = AuthService()
    auth.register("pedro", "clave123")
    with pytest.raises(AuthError):
        auth.login("pedro", "clave-equivocada")


def test_login_unknown_user_rejected() -> None:
    auth = AuthService()
    with pytest.raises(AuthError):
        auth.login("inexistente", "cualquiera")


def test_register_rejects_short_password_and_invalid_username() -> None:
    auth = AuthService()
    with pytest.raises(AuthError):
        auth.register("ok", "clave123")  # usuario muy corto
    with pytest.raises(AuthError):
        auth.register("usuariovalido", "123")  # contraseña muy corta


def test_progress_save_and_load_roundtrip() -> None:
    auth = AuthService()
    store = ProgressStore()
    user = auth.register("ana", "clave123")

    orchestrator = CIRCEOrchestrator(level_id="level_1")
    orchestrator.session.score = 42.0
    orchestrator.session.xp = 30
    orchestrator.session.active_node = "node_3"
    store.save_progress(user.id, orchestrator.session)

    loaded = store.load_progress(user.id, "level_1")
    assert loaded is not None
    assert loaded.score == 42.0
    assert loaded.xp == 30
    assert loaded.active_node == "node_3"

    orchestrator_2 = CIRCEOrchestrator(level_id="level_1")
    orchestrator_2.load_session(loaded)
    assert orchestrator_2.current_node == "node_3"


def test_completed_levels_tracking() -> None:
    auth = AuthService()
    store = ProgressStore()
    user = auth.register("luis", "clave123")

    orchestrator = CIRCEOrchestrator(level_id="level_1")
    orchestrator.session.scenario_completed = True
    orchestrator.session.score = 90.0
    store.save_progress(user.id, orchestrator.session)

    completed = store.get_completed_levels(user.id)
    assert completed == {"level_1": 90.0}


def test_load_progress_missing_returns_none() -> None:
    auth = AuthService()
    store = ProgressStore()
    user = auth.register("sin_progreso", "clave123")
    assert store.load_progress(user.id, "level_1") is None


def test_level_action_button_spec_labels() -> None:
    from circe_app.ui.gui_app import CIRCEGuiApp, GREEN, YELLOW

    text, bg, _, _ = CIRCEGuiApp._level_action_button_spec(is_done=False, in_progress=True)
    assert text == "CONTINUAR NIVEL"
    assert bg == YELLOW

    text, bg, _, _ = CIRCEGuiApp._level_action_button_spec(is_done=True, in_progress=False)
    assert text == "REPETIR NIVEL"
    assert bg == GREEN

    text, bg, _, _ = CIRCEGuiApp._level_action_button_spec(is_done=False, in_progress=False)
    assert text == "JUGAR NIVEL"
    assert bg == GREEN


def test_load_session_restores_level_and_history() -> None:
    auth = AuthService()
    store = ProgressStore()
    user = auth.register("mario", "clave123")

    orch1 = CIRCEOrchestrator(level_id="level_2")
    orch1.session.active_node = "node_3"
    orch1.session.score = 41.8
    orch1.session.xp = 40
    orch1.session.node_results = {
        "node_1": {"type": "evaluation", "level_number": 1, "node_title": "Decisión 1", "content": {"verdict": "correct"}},
        "node_2": {"type": "evaluation", "level_number": 2, "node_title": "Decisión 2", "content": {"verdict": "partial"}},
    }
    store.save_progress(user.id, orch1.session)

    loaded = store.load_progress(user.id, "level_2")
    assert loaded is not None

    orch2 = CIRCEOrchestrator(level_id="level_1")
    orch2.load_session(loaded)
    assert orch2.engine.level_scenario.id == "level_2"
    assert orch2.current_node == "node_3"
    assert len(orch2.history) == 2
    assert orch2.history[0]["level_number"] == 1
    assert orch2.history[1]["level_number"] == 2


def test_gui_resume_and_persist_guards() -> None:
    from unittest.mock import MagicMock

    from circe_app.ui.gui_app import CIRCEGuiApp

    auth = AuthService()
    store = ProgressStore()
    user = auth.register("albert_test", "clave123")

    # Guardar avance en level_2 con node_3 ya evaluado (pendiente de pulsar siguiente)
    orch_save = CIRCEOrchestrator(level_id="level_2")
    orch_save.session.active_node = "node_3"
    orch_save.session.score = 42.0
    orch_save.session.xp = 40
    orch_save.session.attempts = 3
    orch_save.session.node_results = {
        "node_1": {"type": "evaluation", "level_number": 1, "student_text": "a1", "content": {"verdict": "correct", "xp_gained": 20, "reason": "ok", "recommended_action": "rec"}},
        "node_2": {"type": "evaluation", "level_number": 2, "student_text": "a2", "content": {"verdict": "partial", "xp_gained": 10, "reason": "parcial", "recommended_action": "rec"}},
        "node_3": {"type": "evaluation", "level_number": 3, "student_text": "a3", "content": {"verdict": "correct", "xp_gained": 20, "reason": "bien", "recommended_action": "seguir"}},
    }
    store.save_progress(user.id, orch_save.session)

    # Crear instancia ligera de CIRCEGuiApp sin inicializar ventana Tk
    app = CIRCEGuiApp.__new__(CIRCEGuiApp)
    app.orchestrator = CIRCEOrchestrator(level_id="level_1")
    app.progress_store = store
    app.current_user = user
    app._sim_session_active = False
    app.awaiting_next_node = False
    app.last_spoken_feedback = ""
    app.show_screen = MagicMock()
    app.refresh_scene = MagicMock()
    app._set_feedback_banner = MagicMock()
    app.engine_badge = MagicMock()
    app.answer_box = MagicMock()
    app.voice_status_label = MagicMock()
    app.evaluate_button = MagicMock()
    app.next_button = MagicMock()

    # 1) Persistir sin haber entrado a ningún nivel (ej. al cerrar sesión desde Inicio)
    #    NO debe crear un progreso falso para level_1
    app._persist_progress()
    assert store.load_progress(user.id, "level_1") is None

    # 2) Al continuar level_2 con node_3 ya evaluado, debe activar awaiting_next_node y restaurar evaluación
    app.start_level("level_2")
    assert app._sim_session_active is True
    assert app.orchestrator.current_node == "node_3"
    assert app.awaiting_next_node is True

    app._restore_saved_evaluation()
    app.evaluate_button.config.assert_called_with(state="disabled")
    app.next_button.config.assert_called_with(text="Ir al Nivel 4 ➔", state="normal")

    # 3) Al avanzar al siguiente paso, debe persistir inmediatamente active_node="node_4"
    app.on_continue_clicked()
    reloaded = store.load_progress(user.id, "level_2")
    assert reloaded is not None
    assert reloaded.active_node == "node_4"

    # 4) Al reabrir level_2 ahora en node_4 (aún sin responder), awaiting_next_node debe ser False
    app.start_level("level_2")
    assert app.orchestrator.current_node == "node_4"
    assert app.awaiting_next_node is False
