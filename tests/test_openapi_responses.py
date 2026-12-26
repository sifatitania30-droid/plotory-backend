from app.main import app


def _response(path, method, status):
    return app.openapi()["paths"][path][method]["responses"][status]


def test_authentication_response_schemas_are_documented():
    login = _response("/auth/login", "post", "200")
    assert login["content"]["application/json"]["schema"]["$ref"].endswith(
        "/TokenOut"
    )
    assert "401" in app.openapi()["paths"]["/auth/login"]["post"]["responses"]

    register = _response("/auth/register", "post", "201")
    assert register["content"]["application/json"]["schema"]["$ref"].endswith(
        "/RegisterOut"
    )
    assert "409" in app.openapi()["paths"]["/auth/register"]["post"]["responses"]

    profile = _response("/auth/me", "get", "200")
    assert profile["content"]["application/json"]["schema"]["$ref"].endswith(
        "/UserProfileOut"
    )


def test_successful_api_responses_have_documented_schemas():
    for path, methods in app.openapi()["paths"].items():
        for operation in methods.values():
            for status, response in operation["responses"].items():
                if status not in {"200", "201"}:
                    continue

                content = response.get("content", {})
                assert content, f"Missing response content for {path}"
                assert all(
                    "schema" in media_type
                    for media_type in content.values()
                ), f"Missing response schema for {path}"


def test_chapter_comparison_keeps_the_public_from_field():
    schema = app.openapi()["components"]["schemas"]["ChapterCompareOut"]
    assert "from" in schema["properties"]
    assert "from_" not in schema["properties"]


def test_continuity_findings_and_agent_progress_are_documented():
    schema = app.openapi()
    paths = schema["paths"]
    assert "/projects/{pid}/continuity-reports/{rid}" in paths
    assert (
        "/projects/{pid}/continuity-reports/{rid}/findings/{fid}"
        in paths
    )
    assert "patch" in paths[
        "/projects/{pid}/continuity-reports/{rid}/findings/{fid}"
    ]

    approval = schema["components"]["schemas"]["ApprovalOut"]["properties"]
    assert {"proposal_id", "task_id", "task_status"} <= approval.keys()
    conversation = schema["components"]["schemas"][
        "ConversationTurnOut"
    ]["properties"]
    assert {"task_status", "steps"} <= conversation.keys()


def test_character_relationship_edit_and_delete_are_documented():
    paths = app.openapi()["paths"]
    assert "patch" in paths["/projects/{pid}/relationships/{rid}"]
    assert "delete" in paths["/projects/{pid}/relationships/{rid}"]
    relationship = app.openapi()["components"]["schemas"][
        "RelationshipOut"
    ]["properties"]
    assert "id" in relationship
