from mokooli.access_control import WorkspaceRole
from mokooli.workspace_overview import build_role_matrix, workspace_capability_status


def test_role_matrix_matches_canonical_workspace_roles():
    rows = build_role_matrix()
    assert [row["Role"] for row in rows] == [role.value.title() for role in WorkspaceRole]
    by_role = {row["Role"]: row for row in rows}
    assert by_role["Owner"]["Delete workspace"] == "Allowed"
    assert by_role["Admin"]["Manage members"] == "Allowed"
    assert by_role["Analyst"]["Upload data"] == "Allowed"
    assert by_role["Analyst"]["Manage members"] == "—"
    assert by_role["Viewer"]["View dashboards"] == "Allowed"
    assert by_role["Viewer"]["Export data"] == "—"


def test_workspace_capabilities_are_not_misrepresented_as_live():
    statuses = workspace_capability_status()
    assert len(statuses) == 5
    assert all(item["Status"] == "Not connected" for item in statuses)
    connected = workspace_capability_status(database_connected=True)
    database = next(item for item in connected if item["Capability"] == "Workspace membership database")
    assert database["Status"] == "Connected"
    assert "not yet wired" in database["Detail"]
    assert any("email delivery" in item["Detail"] for item in statuses)
