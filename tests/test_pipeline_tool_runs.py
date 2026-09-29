"""Small check for independent tool controls; no scanner is launched."""

from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from flask import Flask

from app.pipelines.checkpoint.state import control_run, create_run, load_state
from app.routes.programs import programs_bp


def test_tool_runs_are_independent():
    with TemporaryDirectory() as workspace:
        scope = ["example.com"]
        subfinder = [{"name": "discovery", "phase": "recon", "kind": "recon"}]
        dnsx = [{"name": "liveness", "phase": "recon", "kind": "recon"}]
        first, _, created = create_run(workspace, 1, "example.com", scope, workflow=subfinder, selected_tool="subfinder")
        assert created
        second, _, created = create_run(workspace, 1, "example.com", scope, workflow=dnsx, selected_tool="dnsx")
        assert created and first != second
        assert create_run(workspace, 1, "example.com", scope, workflow=subfinder, selected_tool="subfinder")[2] is False
        control_run(first, "skip", "discovery", single_stage=True)
        assert load_state(first)["status"] == "completed"
        assert load_state(second)["status"] == "pending"
        assert create_run(workspace, 1, "example.com", scope, workflow=subfinder, selected_tool="subfinder")[2] is True


def test_bulk_action_dispatches_each_selected_tool():
    app = Flask(__name__)
    app.secret_key = "local-check"
    app.register_blueprint(programs_bp)
    client = app.test_client()
    with client.session_transaction() as session:
        session["authenticated"] = True
    query = SimpleNamespace(get_or_404=lambda pid: SimpleNamespace(id=pid))
    with patch("app.routes.programs.Program", SimpleNamespace(query=query)), patch("app.routes.programs._control_pipeline_tool", return_value=1) as control:
        response = client.post("/programs/7/pipelines/tools/bulk/skip", data={"tools": ["subfinder", "dnsx"]})
    assert response.status_code == 302
    assert [call.args[1:] for call in control.call_args_list] == [("subfinder", "skip"), ("dnsx", "skip")]


if __name__ == "__main__":
    test_tool_runs_are_independent()
    test_bulk_action_dispatches_each_selected_tool()
